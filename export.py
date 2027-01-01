#!/usr/bin/env python3
"""把微信公众号的历史文章导出成 Markdown 和 CSV。不用扫码，不用公众号后台，不用 Cookie。

    python3 export.py 36氪 --pages 1 --limit 5 --full-text          # 只算钱，不调用
    python3 export.py 36氪 --pages 1 --limit 5 --full-text --yes    # 真跑

Python 3.9+，只用标准库。Key 放在环境变量 DATAXAPI_API_KEY，或复制 .env.example 成 .env 填进去。
In English: add --lang en (README.en.md).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shlex
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class Stay(HTTPRedirectHandler):
    """不跟跳转：urllib 跳到别的域名也会带着 Key。"""

    def redirect_request(self, *_):
        return None


urlopen = build_opener(Stay).open

API = "https://api.dataxapi.com/v1/"
SOURCE = "gh-wechat-article-export"  # 也写进导出目录的进度里，换一种装法接着跑不会对不上
CALLER = "pypi-wechat-article-export" if __package__ else SOURCE  # 从 PyPI 装的，来源另记
LANG = "zh"  # --lang en 时是 "en"
PRICE = Decimal("0.02")  # 2026-12-23，普通分页的离线预览及单次保护上限
TRIAL = Decimal("0.10")  # 注册送的
SEARCH = "wechat.accounts.search"
HISTORY = "wechat_mp.accounts.articles.list"
ARTICLE = "wechat_mp.articles.get"
METRICS = "wechat_mp.articles.metrics"
DEFAULT_PER_PAGE = 20  # 没给 --limit 时，每页算 20 篇封顶，这样“最多花多少”是真的
CHINA = timezone(timedelta(hours=8))
NO_TEXT = "没有文字"  # 付费取过了，文章本身没有文字（比如只有图片），重跑也不再取
GONE = "已删除"  # 接口确认文章已经没有了，这次也收费，重跑也不再取
STATS = {"阅读": "views", "点赞": "likes", "分享": "shares", "收藏": "favorites", "评论数": "comments"}
STATS_AT = "数据时间"
COLUMNS = ["发布时间", "标题", "链接", "摘要", "全文", "文件", "编号"]
# 程序里一直用中文列名和状态，只在读写 index.csv 时换成英文。换语言重跑，取过的照样认得，不会再花钱。
ENGLISH_COLUMNS = {
    "发布时间": "Published (Beijing time)", "标题": "Title", "链接": "URL", "摘要": "Summary", "全文": "Full text", "文件": "File", "编号": "ID",
    "阅读": "Reads", "点赞": "Likes", "分享": "Shares", "收藏": "Saves", "评论数": "Comments", STATS_AT: "Counted at (Beijing time)",
}
ENGLISH_STATES = {"有": "yes", "无": "no", NO_TEXT: "no text", GONE: "deleted"}
OVER_100K = ("10万+", "100000+")
NOT_FOUND = (" 查不到", " not found")


def say(chinese: str, english: str) -> str:
    return english if LANG == "en" else chinese


def source() -> str:
    return CALLER + say("", "-en")


class CursorExpired(Exception):
    pass


FATAL = {"unauthorized", "forbidden", "account_suspended", "key_scope_denied", "key_disabled",
         "insufficient_balance", "max_price_exceeded", "key_budget_exceeded", "run_budget_exceeded",
         "cost_cap_exceeded", "uncharged_cost_limit", "idempotency_conflict", "run_expired"}


class ApiError(Exception):
    def __init__(self, message: str, gone: bool = False):
        super().__init__(message)
        self.gone = gone  # 查到了“没有这篇文章”，再查一次还是这样


class AccountError(ApiError):
    """The next item cannot succeed with this key or account either."""


class Api:
    journal = None
    generation = 0
    original_count = None

    def __init__(self, key: str):
        self.key, self.calls, self.failed, self.charged = key, 0, 0, Decimal(0)

    def call(self, capability: str, **params) -> dict:
        price, token = PRICE, str(uuid.uuid4())
        if self.journal:
            price = self.prices[capability]
            local = [self.generation, params] if capability == HISTORY else params
            ref, token, cached = self.journal.start(capability, local, price)
            if cached is not None:
                if cached.get("unavailable"):
                    raise ApiError(cached["unavailable"], True)
                return cached
            if self.calls:
                time.sleep(1.05)
        request = Request(
            API + capability.replace(".", "/") + "?" + urlencode(dict(params, view="full")),
            headers={"Authorization": f"Bearer {self.key}", "X-Source": source(), "User-Agent": source(),
                     "Idempotency-Key": token, "X-Max-Price": str(price)},
        )
        delays = (5, 12) if capability == SEARCH else (3,)
        for attempt in range(len(delays) + 1):
            self.calls += 1
            try:
                with urlopen(request, timeout=120) as response:
                    body = json.load(response)
                if self.journal:
                    self.journal.finish(ref, body)
                self.charged += Decimal(str(body.get("meta", {}).get("billing", {}).get("amount") or 0))
                return body
            except HTTPError as error:
                self.failed += 1
                try:
                    answer = json.load(error)
                except ValueError:
                    answer = {}
                finally:
                    error.close()
                code = answer.get("code")
                message = answer.get(say("message_zh", "message")) or f"HTTP {error.code}"
                terminal = code == "not_found" and capability in (ARTICLE, METRICS)
                # Only a definite refusal releases the hold. Keep ambiguous calls under the same key.
                released = answer.get("charged") is False and answer.get("retry") != "same_key" and not terminal
                if released and self.journal:
                    self.journal.release(ref)
                if code in FATAL or error.code in (401, 402, 403):
                    raise AccountError(message) from error
                if self.journal and code == "cursor_expired" and released:
                    raise CursorExpired from error
                retry = answer.get("retry") in ("yes", "once", "same_key") or error.code in (429, 500, 502, 503, 504)
                if not terminal and retry and not answer.get("charged") and attempt < len(delays):
                    time.sleep(max(delays[attempt], int(answer.get("retry_after_seconds") or 0)))
                    if released:
                        token = self.journal.start(capability, local, price)[1] if self.journal else str(uuid.uuid4())
                        request.add_header("Idempotency-Key", token)
                    continue
                if self.journal and answer.get("code") == "not_found" and capability in (ARTICLE, METRICS):
                    self.journal.finish(ref, {"unavailable": answer.get("message") or "not_found",
                                              "meta": {"billing": {"amount": answer.get("amount") or "0"}}})
                if answer.get("charged"):
                    self.charged += Decimal(str(answer.get("amount") or 0))
                raise ApiError(message, code == "not_found") from error
            except (OSError, ValueError) as error:
                self.failed += 1
                if capability == SEARCH and attempt < len(delays):
                    time.sleep(delays[attempt])
                    continue
                raise ApiError(say("连不上接口：", "could not reach the API: ") + str(error)) from error
        raise AssertionError


def load_env(path: Path) -> None:
    """读 .env（KEY=VALUE 一行一个），已经设了的环境变量优先。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))


def balance_of(api: Api) -> Decimal | None:
    """账户余额，查它不收费。查不到就当不知道，照原计划跑。"""
    try:
        with urlopen(Request(API + "account", headers={"Authorization": f"Bearer {api.key}", "User-Agent": source()}), timeout=20) as response:
            return Decimal(json.load(response)["data"]["balance"])
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
        return None


def within(money: Decimal, accounts: list[str], pages: int, articles: int, each: int) -> tuple[int, int] | None:
    """钱不够取全时，每个号最多翻几页、取最新的几篇。一篇都放不下返回 None。"""
    lookups = sum(not a.startswith("gh_") for a in accounts)
    for turns in (pages, 1):
        left = money - PRICE * (lookups + len(accounts) * turns)
        fit = int(left // (PRICE * each * len(accounts))) if left > 0 else 0
        if fit:
            return turns, min(articles, fit)
    return None


def resolve(api: Api, account: str) -> tuple[str, str]:
    """公众号名字换成原始编号。名字不完全一样时不猜，免得导出错的号。"""
    if account.startswith("gh_"):
        return account, account
    try:
        items = api.call(SEARCH, query=account)["data"]["items"]
    except AccountError:
        raise
    except ApiError as error:
        raise ApiError(str(error) + say("。可直接把号名换成 gh_ 开头的原始编号再跑，跳过查号。",
                                        ". Use the original gh_ ID instead of the name to skip lookup.")) from error
    matches = [item for item in items if item.get("name") == account and item.get("id")]
    if len(matches) == 1:
        api.original_count = (matches[0].get("ext") or {}).get("original_articles")
        return matches[0]["id"], account
    if matches:
        raise ApiError(say("有多个同名公众号，请指定 gh_ 编号", "Multiple exact matches, specify the gh_ ID"))
    near = say("、", ", ").join(say(f"{i.get('name')}（{i.get('id')}）", f"{i.get('name')} ({i.get('id')})") for i in items[:5]) or say("没有", "none")
    raise ApiError(say(f"没有名字完全是“{account}”的公众号。相近的：{near}。换成准确的名字或 gh_ 编号再跑",
                       f'no account is named exactly "{account}". Close ones: {near}. Run again with the exact name or the gh_ ID'))


def china_time(value: str | None) -> str:
    if not value:
        return ""
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(CHINA).strftime("%Y-%m-%d %H:%M")


def file_name(title: str | None, published: str, taken: set[str]) -> str:
    untitled, day = say("无标题", "untitled"), published[:10] or say("无日期", "no-date")
    safe = re.sub(r'[\\/:*?"<>|\s]+', " ", title or untitled).strip()[:60] or untitled
    name, n = f"{day}_{safe}.md", 1
    while name in taken:
        n += 1
        name = f"{day}_{safe}_{n}.md"
    taken.add(name)
    return name


def format_blocks(body):
    """Keep Markdown intact; restore unambiguous tabular rows and plain code blocks."""
    if "```" in body or "~~~" in body:
        return body
    blocks = []
    for block in body.split("\n\n"):
        lines = block.splitlines()
        if len(lines) > 1 and "\t" in lines[0] and all(
                line.count("\t") == lines[0].count("\t") and not line.startswith("\t") for line in lines):
            table = ["| " + " | ".join(line.replace("|", r"\|").split("\t")) + " |" for line in lines]
            table.insert(1, "|" + " --- |" * (lines[0].count("\t") + 1))
            block = "\n".join(table)
        elif len(lines) > 1 and re.match(r"^(def \w+\(.*\):|(?:async )?function \w+\(.*\)\s*\{|#include [<\"])", lines[0]):
            block = "```\n" + block + "\n```"
        blocks.append(block)
    return "\n\n".join(blocks)


def article_body(detail):
    """Prefer the article's own Markdown. Keep code fences, tables and image links intact."""
    body = (detail.get("ext") or {}).get("markdown") or detail.get("text") or ""
    images = [f"![]({url})" for url in detail.get("images") or []
              if isinstance(url, str) and url.startswith(("https://", "http://")) and url not in body]
    return "\n\n".join([format_blocks(body), *images]).strip("\n")


def markdown(item: dict, account: str, body: str | None) -> str:
    return "\n".join([
        f"# {item.get('title') or say('无标题', 'untitled')}",
        "",
        say("- 公众号：", "- Account: ") + account,
        say(f"- 发布时间：{china_time(item.get('published_at'))}（北京时间）", f"- Published: {china_time(item.get('published_at'))} (Beijing time)"),
        say("- 原文链接：", "- Original: ") + (item.get("url") or ""),
        "",
        "---",
        "",
        body or item.get("text") or "",
        "",
        say("> 仅供个人研究和资料整理；转载或商用请取得原作者授权。", "> For personal research and reference. Ask the author before republishing it or using it commercially."),
        "",
    ])


def read_index(index: Path) -> dict[str, dict]:
    if not index.exists():
        return {}
    with index.open(encoding="utf-8-sig", newline="") as saved:
        rows = list(csv.DictReader(saved))
    if rows and ENGLISH_COLUMNS["编号"] in rows[0]:
        names, states = ({english: chinese for chinese, english in each.items()} for each in (ENGLISH_COLUMNS, ENGLISH_STATES))
        rows = [{names.get(name, name): value for name, value in row.items()} for row in rows]
        for row in rows:
            row["全文"] = states.get(row["全文"], row["全文"])
            for column, (chinese, english) in (("阅读", OVER_100K), (STATS_AT, NOT_FOUND)):
                if row.get(column):
                    row[column] = row[column].replace(english, chinese)
    return {row["编号"]: row for row in rows}


def in_english(row: dict) -> dict:
    row = {**row, "全文": ENGLISH_STATES.get(row["全文"], row["全文"])}
    for column, (chinese, english) in (("阅读", OVER_100K), (STATS_AT, NOT_FOUND)):
        if row.get(column):
            row[column] = row[column].replace(chinese, english)
    return {ENGLISH_COLUMNS.get(name, name): value for name, value in row.items()}


def save_index(index: Path, rows: dict[str, dict]) -> None:
    """先写临时文件再换上去，写到一半断了也不会弄坏原来的目录。"""
    draft = index.with_name(index.name + ".tmp")
    with draft.open("w", encoding="utf-8-sig", newline="") as saved:  # 带 BOM，Excel 打开中文不乱码
        # 没取过数据的目录，列和以前一样。
        extra = [*STATS, STATS_AT] if any(row.get(STATS_AT) for row in rows.values()) else []
        columns, lines = COLUMNS + extra, sorted(rows.values(), key=lambda row: row["发布时间"], reverse=True)
        if LANG == "en":
            columns, lines = [ENGLISH_COLUMNS[name] for name in columns], [in_english(row) for row in lines]
        writer = csv.DictWriter(saved, columns, restval="", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(lines)
    os.replace(draft, index)


def read_stats(api: Api, url: str) -> dict[str, str]:
    """取这一刻的阅读、点赞等。平台没给的留空，不写成 0。"""
    now = datetime.now(CHINA).strftime("%Y-%m-%d %H:%M")
    try:
        item = api.call("wechat_mp.articles.metrics", url=url)["data"]["item"]
    except ApiError as error:
        if not error.gone:
            raise
        return {**dict.fromkeys(STATS, ""), STATS_AT: now + NOT_FOUND[0]}
    counts = item.get("metrics") or {}
    stats = {name: "" if counts.get(field) is None else str(counts[field]) for name, field in STATS.items()}
    if any(a.get("field") == "metrics.views" and a.get("kind") == "lower_bound" for a in item.get("approximate") or []):
        stats["阅读"] = OVER_100K[0]  # 超过 10 万，平台只给“10万+”
    return {**stats, STATS_AT: now}


def store_article(api, name, item, mark, rows, taken, folder, full_text, stats, index=None):
    old = rows.get(mark)
    state = old["全文"] if old else "无"
    # 重跑不重复花钱：全文和数据各看各的，取过的不再取。没有文字的、已删除的也算取过。
    want_text = full_text and bool(item.get("url")) and state not in ("有", NO_TEXT, GONE)
    want_stats = stats and bool(item.get("url")) and state != GONE and not (old or {}).get(STATS_AT)
    if old and not want_text and not want_stats:
        return False
    published = china_time(item.get("published_at"))
    if not old or want_text:
        body = None
        if want_text:
            try:
                body = article_body(api.call(ARTICLE, url=item["url"])["data"]["item"])
                state = "有" if body else NO_TEXT
            except ApiError as error:
                if not index and not error.gone:
                    raise
                state = GONE if error.gone else state
                want_stats = want_stats and not error.gone
                print(say(f"  《{item.get('title')}》没取到全文，先存摘要：{error}", f'  No full text for "{item.get("title")}", its summary is saved: {error}'), file=sys.stderr)
        target = old["文件"] if old else file_name(item.get("title"), published, taken)
        if Path(target).name != target:
            raise ApiError("Invalid index filename")
        draft = folder / ".article.tmp"
        draft.write_text(markdown(item, name, body), encoding="utf-8")
        draft.replace(folder / target)
        rows[mark] = {**(old or {}), "发布时间": published, "标题": item.get("title") or "", "链接": item.get("url") or "", "摘要": item.get("text") or "", "全文": state, "文件": target, "编号": mark}
        if index:
            save_index(index, rows)
    if want_stats:
        try:
            rows[mark].update(read_stats(api, item["url"]))
            if index:
                save_index(index, rows)
        except ApiError as error:
            if not index:
                raise
            print(say(f"  《{item.get('title')}》没取到阅读数据：{error}", f'  No counts for "{item.get("title")}": {error}'), file=sys.stderr)
    return True


def export(api: Api, account: str, pages: int, limit: int, full_text: bool, out: Path, stats: bool = False) -> None:
    account_id, name = resolve(api, account)
    folder = out / re.sub(r'[\\/:*?"<>|\s]+', "_", name)
    folder.mkdir(parents=True, exist_ok=True)
    index = folder / "index.csv"
    rows = read_index(index)
    taken = {row["文件"] for row in rows.values()}

    cursor, fresh, kept = None, 0, 0
    for _ in range(pages):
        params = {"id": account_id, **({"cursor": cursor} if cursor else {})}
        try:
            answer = api.call("wechat_mp.accounts.articles.list", **params)
        except ApiError as error:
            print(say(f"  第 {_ + 1} 页没取到：{error}（已取到的照常保存）", f"  Page {_ + 1} was not fetched: {error} (what was fetched before it is kept)"), file=sys.stderr)
            break
        for item in answer["data"]["items"]:
            if fresh + kept >= limit:
                break
            # 同一篇文章每次返回的链接可能不同，认文章编号。
            mark = str(item.get("id") or item.get("url"))
            if store_article(api, name, item, mark, rows, taken, folder, full_text, stats, index):
                fresh += 1
            else:
                kept += 1
        page = answer.get("page") or {}
        cursor = page.get("next_cursor")
        if fresh + kept >= limit or not page.get("has_more") or not cursor:
            break

    save_index(index, rows)
    label = name if name == account_id else say(f"{name}（{account_id}）", f"{name} ({account_id})")
    print(say(f"{label}：新存或补全 {fresh} 篇，已有不重取 {kept} 篇 → {folder}/", f"{label}: {fresh} saved or completed, {kept} already there and not fetched again -> {folder}/"))


def archive_prices():
    req = Request(API + "catalog/capabilities", headers={"User-Agent": source(), "X-Source": source()})
    with urlopen(req, timeout=60) as response:
        entries = json.load(response)["data"]["capabilities"]
    prices = {c["id"]: Decimal(c["pricing"]["max_charge"]) for c in entries
              if c["id"] in (SEARCH, HISTORY, ARTICLE, METRICS)}
    if len(prices) != 4:
        raise ApiError(say("未读到完整价目", "Incomplete catalog"))
    return prices


def archive(api, args):
    if __package__:
        from .compare import Journal, Stop, Unconfirmed, cell
    else:
        from compare import Journal, Stop, Unconfirmed, cell

    account = args.accounts[0]
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", account)
    if safe in ("", ".", ".."):
        raise Stop("Invalid account")
    folder = args.out / safe
    index = folder / "index.csv"
    rows = read_index(index)
    taken = {row["文件"] for row in rows.values()}
    api.prices = archive_prices()
    log = api.journal = Journal(folder, [SOURCE, account], args.max_spend)
    db = log.db
    pending, seen, more, page_no = {}, set(), True, 0
    per_article = api.prices[ARTICLE] + (api.prices[METRICS] if args.stats else 0)
    attempted = set()
    consecutive = 0

    def fetch_one(mark, item, stats_only=False):
        nonlocal consecutive
        attempted.add(mark)
        try:
            if stats_only and mark in rows:
                rows[mark].update(read_stats(api, item["url"]))
            else:
                store_article(api, account, item, mark, rows, taken, folder, True, args.stats)
        except AccountError:
            raise
        except (ApiError, Unconfirmed) as error:
            # A saved body can be missing just its counts. Never ask for the body twice.
            stats_only = stats_only or rows.get(mark, {}).get("全文") in ("有", NO_TEXT)
            with db:
                db.execute("INSERT OR REPLACE INTO missed VALUES (?,?,?)", (mark, json.dumps(item), int(stats_only)))
            consecutive += 1
            print(say(f"《{item.get('title')}》这次没取到：{error}",
                      f"Could not fetch {item.get('title')} this time: {error}"), file=sys.stderr)
            if consecutive >= 3:
                raise Stop(say("连续 3 篇没取到，稍后重跑。", "Three consecutive failures. Retry later."))
            return
        consecutive = 0
        with db:
            db.execute("DELETE FROM missed WHERE id=?", (mark,))
        print(say(f"已存 {len(rows)} 篇 · {rows[mark]['全文']} · {rows[mark]['标题']}",
                  f"Saved {len(rows)} · {rows[mark]['标题']}"), flush=True)

    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS missed (id TEXT PRIMARY KEY, item TEXT, stats_only INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS repair (generation INTEGER PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS archive (generation INTEGER PRIMARY KEY, first_ids TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS inventory (generation INTEGER PRIMARY KEY)")
        previous = db.execute("SELECT generation,first_ids FROM archive ORDER BY generation DESC LIMIT 1").fetchone()
        api.generation = previous[0] + 1 if previous else 1
        boundary = set(json.loads(previous[1])) if previous else set()
        counted = db.execute("SELECT 1 FROM inventory WHERE generation=?", (api.generation,)).fetchone()
        account_id, _ = resolve(api, account)
        if not args.inventory:
            for mark, encoded, stats_only in db.execute("SELECT id,item,stats_only FROM missed ORDER BY rowid").fetchall():
                if not stats_only or args.stats:
                    fetch_one(mark, json.loads(encoded), stats_only)
        if not args.inventory and previous and db.execute("SELECT 1 FROM repair WHERE generation=?", (previous[0],)).fetchone():
            # The entire list was already scanned. A successful repair needs no new list.
            # A persistently missing article must not prevent discovering newer posts.
            repaired = attempted and not db.execute("SELECT 1 FROM missed").fetchone()
            if repaired:
                save_index(index, rows)
            with db:
                db.execute("DELETE FROM repair")
            if repaired:
                more = False
                print(say(f"归档完成，目录 {index}", f"Archive complete: {index}"))
                return account_id, index, rows
        cursor, first_ids = None, []
        while more:
            try:
                answer = api.call(HISTORY, id=account_id, **({"cursor": cursor} if cursor else {}))
            except CursorExpired:
                with db:
                    db.execute("INSERT INTO archive VALUES (?,?)", (api.generation, json.dumps(list(boundary))))
                raise Stop(say("翻页凭证已过期，重跑将重新读取列表，已存正文保留。",
                               "Cursor expired. Rerun to refresh lists while keeping articles."))
            page_no += 1
            items = answer["data"]["items"]
            info = answer.get("page") or {}
            more = bool(info.get("has_more"))
            cursor = info.get("next_cursor")
            for item in items:
                mark = str(item.get("id") or item.get("url") or "")
                if not mark:
                    raise Stop(say("文章缺少编号和链接", "Missing article ID and URL"))
                if page_no == 1:
                    first_ids.append(mark)
                if mark in boundary:
                    more = False
                    continue
                if mark in seen or mark in attempted:
                    continue
                seen.add(mark)
                old = rows.get(mark, {})
                if not old or old.get("全文") == "无" or (args.stats and not old.get(STATS_AT) and old.get("全文") != GONE):
                    pending[mark] = item
            if page_no == 1:
                if api.original_count is not None and not previous:
                    print(say(f"账号标注原创 {api.original_count} 篇，历史总数以目录为准。",
                              f"Account reports {api.original_count} originals. History size comes from the list."))
                capacity = max(0, int((args.max_spend - log.total) // per_article))
                print(say(f"每页 ${api.prices[HISTORY]}，每篇最多 ${per_article}。剩余预算最多可取 {capacity} 篇（另计后续列表）。",
                          f"${api.prices[HISTORY]} per page, up to ${per_article} per article. Room for {capacity} articles before further pages."))
            print(say(f"第 {page_no} 页，已见 {len(seen)} 篇，待处理 {len(pending)} 篇。",
                      f"Page {page_no}, seen {len(seen)}, pending {len(pending)}."), flush=True)
            if more and not cursor:
                raise Stop(say("下一页缺少游标", "Missing cursor"))
            if args.inventory or (counted and more):
                continue
            for mark, item in list(pending.items()):
                fetch_one(mark, item)
                del pending[mark]
            if more:
                save_index(index, rows)
        if args.inventory:
            with db:
                db.execute("INSERT OR IGNORE INTO inventory VALUES (?)", (api.generation,))
            path = folder / "inventory.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["id", "title", "url"])
                for mark, item in pending.items():
                    writer.writerow([cell(mark), cell(item.get("title")), cell(item.get("url"))])
            maximum = log.total + sum(api.prices[ARTICLE] for key, item in pending.items()
                                      if item.get("url") and rows.get(key, {}).get("全文", "无") == "无")
            if args.stats:
                due = {key for key, row in rows.items() if row["链接"] and row["全文"] != GONE and not row.get(STATS_AT)}
                due.update(key for key, item in pending.items() if item.get("url") and not rows.get(key, {}).get(STATS_AT))
                maximum += len(due) * api.prices[METRICS]
            print(say(f"待处理 {len(pending)} 篇，含已花费在内最多 ${maximum}。去掉 --inventory 继续。",
                      f"{len(pending)} pending, at most ${maximum} including spend so far. Remove --inventory to continue."))
            return
        if args.stats:
            for mark, row in rows.items():
                if mark not in attempted and row["链接"] and row["全文"] != GONE and not row.get(STATS_AT):
                    fetch_one(mark, {"url": row["链接"], "title": row["标题"]}, stats_only=True)
        save_index(index, rows)
        gaps = db.execute("SELECT 1 FROM missed WHERE stats_only=0 OR ?", (args.stats,)).fetchone()
        with db:
            db.execute("INSERT INTO archive VALUES (?,?)", (api.generation, json.dumps(first_ids)))
            if gaps:
                db.execute("INSERT INTO repair VALUES (?)", (api.generation,))
        if gaps:
            raise Stop(say("已处理到目录末尾，仍有待补项目。", "Reached the end with missing items."))
        print(say(f"归档完成，目录 {index}", f"Archive complete: {index}"))
        return account_id, index, rows
    finally:
        if not args.inventory and sys.exc_info()[0] is not None:
            save_index(index, rows)
        missed = db.execute("SELECT item,stats_only FROM missed ORDER BY rowid").fetchall()
        if missed or (folder / "retry.csv").exists():
            with (folder / "retry.csv").open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["title", "url", "step", "status"])
                for encoded, stats_only in missed:
                    item = json.loads(encoded)
                    writer.writerow([cell(item.get("title")), cell(item.get("url")), "stats" if stats_only else "text",
                                     say("这次没取到", "Not fetched this time")])
        if missed:
            print(say(f"这次没取到 {len(missed)} 篇，详见 retry.csv。原命令重跑优先补取，补阅读数据请保留 --stats。",
                      f"{len(missed)} missing; see retry.csv. Rerun to retry first. Keep --stats for counts."))
        tail = say("，后续列表未读，总数未知", ", more pages not yet counted") if more else ""
        print(say(f"目录累计（含预留）${log.total}，已存 {len(rows)} 篇，已知待处理 {len(pending)} 篇",
                  f"Cumulative including holds ${log.total}, saved {len(rows)}, pending {len(pending)}") + tail)
        if args.stats:
            missing = sum(bool(r["链接"]) and r["全文"] != GONE and not r.get(STATS_AT) for r in rows.values())
            print(say(f"已存文章待补阅读数据 {missing} 篇", f"Saved articles missing counts: {missing}"))
        db.close()


def next_check(account_id, index, rows, page_price):
    """只接续成功归档的目录。不复制 Key，也不写名单。"""
    if not re.fullmatch(r"gh_[a-zA-Z0-9_]+", account_id) or not rows or not all(row.get("发布时间") for row in rows.values()):
        return
    path = shlex.quote(str(index.resolve())) if os.name != "nt" else '"' + str(index.resolve()) + '"'
    command = f"uvx social-media-monitor@1.1.1 only-new --from-export {path} {account_id} --yes"
    print(say("下次只取新增文章目录（在这里运行）：", "Next time, get new article listings only (run here): ") + command)
    print(say(f"一个号每天查一次，每次一页，30 天约 ${30 * page_price}。没有新文章也查一页 ${page_price}，多翻一页另计 ${page_price}。",
              f"One account checked once daily for 30 days at one page per check: ${30 * page_price}. "
              f"Each page costs ${page_price}, even on days without new posts."))


def usd_limit(value):
    if not re.fullmatch(r"(?:\d+\.?\d*|\.\d+)", value):
        raise argparse.ArgumentTypeError("Expected a USD amount")
    return Decimal(value)


def main() -> int:
    global LANG
    language = argparse.ArgumentParser(add_help=False)
    language.add_argument("--lang", choices=("zh", "en"), default="zh", help="输出用中文还是英文 / language of the output (zh, en; default zh)")
    LANG = language.parse_known_args()[0].lang

    parser = argparse.ArgumentParser(parents=[language], description=say("把微信公众号的历史文章导出成 Markdown 和 CSV", "Export a WeChat Official Account's past articles to Markdown and CSV"))
    parser.add_argument("accounts", nargs="+", help=say("公众号名字或 gh_ 编号，可以给多个", "exact account names or gh_ IDs, one or more"))
    parser.add_argument("--all", action="store_true", help=say("整号归档全文，完成后重跑只补新文章", "Archive all articles, then update on rerun"))
    parser.add_argument("--inventory", action="store_true", help=say("只盘点目录并报价，配合 --all", "List and quote only, with --all"))
    parser.add_argument("--max-spend", type=usd_limit, help=say("整号归档目录累计美元上限", "Cumulative USD cap for --all"))
    parser.add_argument("--pages", type=int, help=say("每个号最多翻几页，从最新的开始（默认 1）", "most pages of the list to read per account, newest first (default 1)"))
    parser.add_argument("--limit", type=int, help=say("每个号最多导出几篇（默认 页数 × 20）", "most articles to export per account (default: pages x 20)"))
    parser.add_argument("--full-text", action="store_true", help=say("每篇多调一次取全文；不加只有摘要", "one more call per article for its full text; without it, summaries only"))
    parser.add_argument("--stats", action="store_true", help=say("每篇多调一次，取阅读、点赞、分享、收藏、评论数", "one more call per article for its reads, likes, shares, saves and comment count"))
    parser.add_argument("--out", type=Path, default=Path("export"), help=say("导出目录（默认 export）", "folder to export to (default: export)"))
    parser.add_argument("--yes", action="store_true", help=say("确认花费，真正运行", "accept the cost and run"))
    args = parser.parse_args()
    if args.all:
        if len(args.accounts) != 1 or args.limit is not None or args.pages is not None:
            parser.error(say("--all 每次一个号，不加 --limit 或 --pages", "--all needs one account and no --limit or --pages"))
        if args.max_spend is None or not args.max_spend.is_finite() or args.max_spend <= 0:
            parser.error(say("--all 请指定正数 --max-spend", "--all requires a positive --max-spend"))
        print(say(f"整号归档，累计上限 ${args.max_spend}，先查目录再取正文。", f"Archive, cumulative cap ${args.max_spend}. Read lists before text."))
    elif args.inventory or args.max_spend is not None:
        parser.error(say("--inventory 和 --max-spend 配合 --all 使用", "--inventory and --max-spend require --all"))
    args.pages = args.pages if args.pages is not None else 1
    if args.pages < 1 or (args.limit is not None and args.limit < 1):
        parser.error(say("--pages 和 --limit 至少是 1", "--pages and --limit must be at least 1"))

    if not args.all:
        articles = args.limit or args.pages * DEFAULT_PER_PAGE
        lookups = sum(not a.startswith("gh_") for a in args.accounts)
        most = PRICE * (lookups + len(args.accounts) * (args.pages + articles * (args.full_text + args.stats)))
        print(say(
            f"最多花 ${most:.2f}：{len(args.accounts)} 个号，每个最多 {args.pages} 页"
            + (f"、{articles} 篇全文" if args.full_text else "") + (f"、{articles} 篇的阅读数据" if args.stats else "")
            + f"，每次调用 ${PRICE}（2026-12-23）",
            f"At most ${most:.2f}: accounts {len(args.accounts)}; for each, list pages up to {args.pages}"
            + (f", full texts up to {articles}" if args.full_text else "") + (f", counts for up to {articles}" if args.stats else "")
            + f". ${PRICE} a call. (2026-12-23).",
        ))
    each = args.full_text + args.stats
    if not args.yes:
        if not args.all and each and most > TRIAL and (fit := within(TRIAL, args.accounts, args.pages, articles, each)):
            print(say(f"注册送的 ${TRIAL} 不够取全，会先取每个号最新的 {fit[1]} 篇；充值后再跑同一条命令，接着取剩下的。",
                      f"The ${TRIAL} of free trial credit is not enough for all of it: the newest {fit[1]} of each account come first. Add credit and run the same command again for the rest."))
        print(say("这次没有调用任何接口。确认后加 --yes 再跑。", "Nothing was called. To run it, add --yes."))
        return 0

    for file in (Path(".env"), Path(__file__).with_name(".env")):  # 当前文件夹的先，再是脚本旁边的
        load_env(file)
    key = os.environ.get("DATAXAPI_API_KEY")
    if not key:
        sign_up = f"https://dataxapi.com/{say('zh/', '')}signin/?ref={source()}"
        print(say(f"缺 DATAXAPI_API_KEY。到这里注册领 Key，可免费试用：{sign_up}", f"DATAXAPI_API_KEY is missing. Sign up for a key here (free to try): {sign_up}"), file=sys.stderr)
        return 2

    api, failed, finished = Api(key), False, None
    if args.all:
        if __package__:
            from .compare import Stop
        else:
            from compare import Stop
        try:
            finished = archive(api, args)
        except (Stop, ApiError, KeyboardInterrupt, OSError, ValueError) as error:
            message = str(error)
            if "Reached --max-spend" in message:
                message = say("已到累计预算上限，提高 --max-spend 后续跑。", message)
            print(say("已暂停，请在同一目录继续。", "Paused. Resume in the same directory."), message, file=sys.stderr)
            failed = True
    short = False
    if not args.all and each and (money := balance_of(api)) is not None and money < most:
        if fit := within(money, args.accounts, args.pages, articles, each):
            args.pages, articles, short = *fit, True
            print(say(f"余额 ${money:.2f} 不够取全，这次先取每个号最新的 {articles} 篇。",
                      f"The balance of ${money:.2f} is not enough for all of it. This run gets the newest {articles} of each account."))
    for account in ([] if args.all else args.accounts):
        try:
            export(api, account, args.pages, articles, args.full_text, args.out, args.stats)
        except ApiError as error:
            print(f"{account}{say('：', ': ')}{error}", file=sys.stderr)
            failed = True
    print(say(f"调用 {api.calls} 次，其中没取到 {api.failed} 次，实际扣费 ${api.charged:.4f}", f"Calls: {api.calls}, of which not answered with data: {api.failed}. Charged: ${api.charged:.4f}"))
    if finished:
        next_check(*finished, api.prices[HISTORY])
    if short and not failed:
        print(say("要剩下的：充值后再跑同一条命令，会重新读一次目录，已存的文章不再收费。https://dataxapi.com/zh/console/billing/",
                  "For the rest: add credit and run the same command again. It reads the list once more; articles already saved are not charged again. https://dataxapi.com/console/billing/"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
