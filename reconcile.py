#!/usr/bin/env python3
"""离线核对同一公众号的两份清单。默认只补明确缺少的文章。"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sqlite3
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from xml.etree import ElementTree as ET

if __package__:
    import wechat_article_export as ex
    from .compare import Journal, Stop, cell, table
else:
    import export as ex
    from compare import Journal, Stop, cell, table

say = ex.say
LONG = re.compile(r"([A-Za-z0-9+/]+={0,2})_([0-9]+)_([0-9]+)")
HOST = "mp.weixin.qq.com"
WEB_DATES = ("发布时间（北京）", "published (beijing)")
WINDOW = 60  # index.csv stores Beijing time to the minute.


def identity(link):
    """Keep the article key separate from the complete link needed for a paid request."""
    try:
        url = urlsplit(html.unescape(link))
    except ValueError:
        return "", ""
    if url.scheme not in ("http", "https") or url.netloc.lower() != HOST:
        return "", ""
    if re.fullmatch(r"/s/[a-zA-Z0-9_-]{10,}/?", url.path):
        token = url.path.rstrip("/").split("/")[-1]
        return "short:" + token, f"https://{HOST}/s/{token}"
    if url.path not in ("/s", "/mp/appmsg/show"):
        return "", ""
    fields = ["__biz", "mid", "idx"] if url.path == "/s" else ["__biz", "appmsgid", "itemidx"]
    args = parse_qs(url.query, keep_blank_values=True)
    if any(len(args.get(k, [])) != 1 for k in fields):
        return "", ""
    key = "_".join(args[k][0] for k in fields)
    if not LONG.fullmatch(key):
        return "", ""
    sn = args.get("sn", [])
    if url.path != "/s" or len(sn) != 1 or not re.fullmatch("[a-f0-9]{32}", sn[0]):
        return key, ""
    return key, f"https://{HOST}/s?" + urlencode({k: args[k][0] for k in fields + ["sn"]})


def timestamp(raw, zone):
    if not raw:
        return None
    try:
        if raw.isdigit() and len(raw) in (10, 13):
            dt = datetime.fromtimestamp(int(raw[:10]), timezone.utc)
        elif "," in raw:
            dt = parsedate_to_datetime(raw)
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00").replace("/", "-"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=zone)
        return dt.astimezone(ex.CHINA)
    except (ValueError, OverflowError, OSError, TypeError):
        return None


def title_text(value):
    return html.unescape(value or "").strip()


@dataclass
class Article:
    source: str
    title: str
    link: str
    account: str
    date: str
    key: str
    fetch: str
    problem: str = ""
    seconds: int | None = None

    @property
    def short(self):
        return self.key.startswith("short:")

    @property
    def biz(self):
        return self.key.split("_")[0] if self.key and not self.short else ""

    @property
    def published(self):
        if self.seconds is None:
            return self.date[:10]
        return datetime.fromtimestamp(self.seconds, ex.CHINA).isoformat()


def article(source, row, zone):
    def pick(*names):
        return next((str(row[k]).strip() for k in names if row.get(k)), "")

    link = pick("url", "link", "链接", "原文链接", "文章链接")
    title = title_text(pick("title", "标题", "文章标题"))
    account = pick("_accountname", "account", "公众号", "公众号名称")
    names = (*WEB_DATES, "发布时间", "published (beijing time)", "published_at", "update_time",
             "time", "publish_time", "date_published", "date_modified", "date")
    raw, dt = "", None
    for name in names:
        value = pick(name)
        if not value:
            continue
        parsed = timestamp(value, ex.CHINA if name in WEB_DATES else zone)
        if not raw:
            raw, dt = value, parsed
        # JSON Feed may include a separate modification time.
        elif name == "date_modified" and pick("date_published"):
            continue
        elif dt is None or parsed != dt:
            raise Stop(say("发布时间列冲突：", "Conflicting publication dates in ") + source)
    date = dt.isoformat(timespec="minutes") if dt else ""
    seconds = int(dt.timestamp()) if dt and (":" in raw or raw.isdigit()) else None
    key, fetch = identity(link)
    mark = pick("编号", "id", "article_id")
    problem = ""
    if LONG.fullmatch(mark):
        if key and key != mark:
            problem = say("编号与链接冲突", "ID conflicts with link")
        if not key and link:
            problem = say("编号对应的链接无法识别", "Unreadable link beside ID")
        key = key or mark
    if not key or not title:
        problem = say("缺有效文章标识或标题", "Missing article identity or title")
    elif raw and not date:
        problem = say("无法识别时间", "Unreadable date")
    return Article(source, title, link, account, date, key, fetch, problem, seconds)


def feed(text):
    if "<!DOCTYPE" in text:
        raise Stop(say("不支持含 DTD 的订阅", "Feeds containing DTDs are unsupported"))
    root = ET.fromstring(text)
    channel = root.find("channel")
    if channel is None:
        channel = root
    if channel.tag not in ("channel", "{http://www.w3.org/2005/Atom}feed", "feed"):
        raise Stop(say("请导出文章 RSS 或 Atom，OPML 只有订阅号", "Expected RSS or Atom articles, not OPML"))
    for node in channel.findall("{*}item") + channel.findall("{*}entry"):
        link = node.find("{*}link")
        yield {"title": node.findtext("{*}title"), "account": channel.findtext("{*}title"),
               "url": (link.get("href") or link.text) if link is not None else "",
               "date": node.findtext("{*}pubDate") or node.findtext("{*}published") or node.findtext("{*}updated")}


def recognized(names):
    fields = set(names)
    title = fields & {"标题", "文章标题", "title"}
    identity_fields = fields & {"url", "link", "链接", "原文链接", "文章链接", "编号", "id", "article_id"}
    account = fields & {"公众号", "公众号名称", "account", "_accountname"}
    published = fields & {*WEB_DATES, "发布时间", "published_at", "time", "date", "update_time", "publish_time"}
    return bool(title and (identity_fields or (account and published)))


def read(path, utc=False):
    with path.open(encoding="utf-8-sig", newline="") as f:
        start = f.read(4096).lstrip()
        f.seek(0)
        if start.startswith("<"):
            data = feed(f.read())
        elif start.startswith(("[", "{")):
            data = json.load(f)
            if isinstance(data, dict):
                account = data.get("title", "")
                data = data.get("items")
                if isinstance(data, list):
                    for row in data:
                        if isinstance(row, dict):
                            row.setdefault("account", account)
            if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
                raise Stop(say("需要文章 JSON 数组或 JSON Feed", "Expected article array or JSON Feed"))
        else:
            csv.field_size_limit(max(csv.field_size_limit(), 16 * 1024 * 1024))
            data = csv.DictReader(f, strict=True)
            headers = [s.strip().lower() for s in data.fieldnames or []]
            if not headers:
                return
            if len(headers) != len(set(headers)) or not recognized(headers):
                raise Stop(say("无法识别列，请提供标题和链接：", "Expected title and URL columns in ") + path.name)
            if path.name.lower() == "articles.csv" and headers == ["标题", "链接", "发布时间"]:
                utc = True
        zone = timezone.utc if utc else ex.CHINA
        for i, row in enumerate(data, 1):
            if None in row or (isinstance(data, csv.DictReader) and None in row.values()):
                raise Stop(say("列数不一致：", "Malformed row in ") + f"{path.name} #{i}")
            fields = {k.strip().lower(): v for k, v in row.items()}
            if not isinstance(data, csv.DictReader) and not recognized(fields):
                raise Stop(say("未识别文章字段", "Unknown article fields"))
            yield article(f"{path.name} #{i}", fields, zone)


def load(path, utc=False):
    paths = [path]
    if path.is_dir():
        paths = [p for p in (path / "index.csv", path / "inventory.csv") if p.is_file()]
    rows = [a for file in paths for a in read(file, utc)]
    if not rows:
        raise Stop(say("清单为空或目录里没有文章清单：", "Empty list or no index/inventory in ") + str(path))
    return rows


def group(rows):
    groups = defaultdict(list)
    for a in rows:
        groups[a.key or a.source].append(a)
    return groups


def conflict(rows):
    for attr in ("title", "account", "fetch"):
        if len({getattr(a, attr) for a in rows if getattr(a, attr)}) > 1:
            return True
    return len({a.date[:10] for a in rows if a.date}) > 1


def nearby(times, a):
    if a.seconds is None:
        return False
    i = bisect_left(times, a.seconds - WINDOW)
    return i < len(times) and times[i] <= a.seconds + WINDOW


def title_index(groups):
    result = defaultdict(list)
    for copies in groups.values():
        # Prefer the dated index row if inventory also contains this article.
        a = next((r for r in copies if r.seconds is not None), copies[0])
        for title in {r.title for r in copies}:
            result[title].append(a)
    return result


def can_pair(copies):
    times = [a.seconds for a in copies if a.seconds is not None]
    return (times and max(times) - min(times) <= WINDOW and not conflict(copies)
            and not any(a.problem for a in copies))


def title_pairs(left, right, before, after, confirmed):
    """An ID match takes precedence. Never equate different long IDs or short tokens."""
    names, businesses = set(), set()
    for groups in (left, right):
        for copies in groups.values():
            for a in copies:
                if a.account:
                    names.add(a.account)
                if a.biz:
                    businesses.add(a.biz)
    if len(names) > 1 or len(businesses) > 1:
        return {}, False
    pairs = {}
    for title in before.keys() & after.keys():
        if len(before[title]) != 1 or len(after[title]) != 1:
            continue
        a, b = before[title][0], after[title][0]
        if (not a.key or not b.key or a.short == b.short or a.key in right or b.key in left
                or a.seconds is None or b.seconds is None or abs(a.seconds - b.seconds) > WINDOW):
            continue
        if can_pair(left[a.key]) and can_pair(right[b.key]):
            pairs[a.key] = b
    # A standard index has no account column. Require two independent,
    # unique title/time matches or a shared identity for single-account lists.
    named = names and all(any(r.account for rows in g.values() for r in rows) for g in (left, right))
    shared = any(left[k][0].key and not conflict(left[k] + right[k])
                 and not any(r.problem for r in left[k] + right[k]) for k in left.keys() & right.keys())
    if confirmed or named or shared or len(pairs) >= 2:
        return pairs, True
    return {}, False


def reconcile(old, new, same_account=False):
    left, right = group(old), group(new)
    days = [sorted(a.date[:10] for a in side if a.date) for side in (old, new)]
    before, after = title_index(left), title_index(right)
    pairs, aligned = title_pairs(left, right, before, after, same_account)
    if not pairs and all(days) and (days[0][-1] < days[1][0] or days[1][-1] < days[0][0]):
        raise Stop(say("两边日期范围不重叠，请重新导出相同时段", "Date ranges do not overlap"))

    windows = defaultdict(list)
    anchors = set()
    for a in new:
        if a.biz and a.date:
            windows[a.biz].append(a.date[:10])
    for key in left.keys() & right.keys():
        peers = left[key] + right[key]
        if not conflict(peers) and not any(a.problem for a in peers):
            anchors.add(peers[0].biz)
    bounds = {k: (min(d), max(d)) for k, d in windows.items()}
    # Articles already accounted for in a multi-article push cannot be a rename.
    taken = {b.key for b in pairs.values()}
    unmatched = [a for k, rows in right.items() if k not in taken and
                 (k not in left or conflict(left[k] + rows) or any(x.problem for x in left[k] + rows))
                 for a in rows]
    target_times = [a.seconds for a in new if a.seconds is not None]
    span = (min(target_times) - WINDOW, max(target_times) + WINDOW) if target_times else None
    unresolved = sorted(a.seconds for a in unmatched if a.seconds is not None)
    short_times = sorted(a.seconds for a in unmatched if a.short and a.seconds is not None)
    short_days = {a.date[:10] for a in unmatched if a.short and a.date}
    day_only = {a.date[:10] for a in unmatched if a.short and a.date and a.seconds is None}
    ambiguous_titles = {a.title for a in old if a.problem or a.short}
    incomplete = any(a.problem for a in new)
    undated = any(not any(r.seconds is not None for r in right[key])
                  for key in {a.key for a in unmatched if a.biz})
    report, gaps = [], []
    same = 0
    for key, copies in left.items():
        matches = right.get(key, [])
        peers = copies + matches
        a = next((r for r in copies if r.seconds is not None), copies[0])
        biz = a.biz
        status, method = say("自己看", "Review"), "review"
        problem = next((r.problem for r in peers if r.problem), "")
        if problem:
            why = problem
        elif conflict(peers):
            why = say("同一标识的标题、公众号、日期或签名冲突", "Conflicting title, account, date or signature")
        elif matches:
            status, method = say("已有（标识）", "Present (ID)"), "id"
            why = say("文章标识相同", "Same article identity")
            same += 1
        elif key in pairs:
            matches = [pairs[key]]
            status, method = say("已有（标题和时间）", "Present (title and time)"), "title_time"
            seconds = abs(a.seconds - pairs[key].seconds)
            why = say(f"同号，标题两边唯一，时间相差 {seconds} 秒",
                      f"Same account, title unique on each side, {seconds}s apart")
            same += 1
        elif any(not r.fetch for r in copies):
            why = say("没有完整可用的原文链接", "No complete article link")
        elif a.title in after or (not a.short and a.title in ambiguous_titles) or len(before[a.title]) > 1:
            why = say("标题重复或与另一条记录无法核实", "Repeated title or unverified title match")
        elif a.short:
            if not aligned:
                why = say("无法确认同号，请核实两表来源", "Same account not established")
            elif not can_pair(copies) or not span or not span[0] <= a.seconds <= span[1]:
                why = say("缺准确时间或超出新表时段", "Missing timestamp or outside target time range")
            elif incomplete or undated or a.date[:10] in day_only or nearby(unresolved, a):
                why = say("新表有时间相近的未匹配文章或信息不全，可能改名",
                          "Possible rename or incomplete target metadata")
            else:
                status, method = say("很可能缺", "Likely missing"), "likely"
                why = say("同号时段内没有同标题或疑似改名文章，默认不补",
                          "No same title or possible rename in range. Opt-in only")
                gaps.append(a)
        elif (incomplete or nearby(short_times, a) or a.date[:10] in day_only
              or (a.seconds is None and a.date[:10] in short_days)):
            why = say("新表信息不全或有时间相近的短链", "Incomplete target or nearby short link")
        elif biz in bounds and (not a.date or not bounds[biz][0] <= a.date[:10] <= bounds[biz][1]):
            why = say("日期缺失或在该号新清单日期之外", "Missing date or outside this account's dates")
        elif biz not in bounds and biz not in anchors:
            why = say("无法确认两表覆盖同一个号和时段", "No shared account and date or common article")
        else:
            status, method = say("缺少", "Missing"), "missing"
            why = say("同号清单内没有该长链标识", "Article key absent from same account list")
            gaps.append(a)
        candidates = matches or after.get(a.title, [])[:5]
        if not matches and candidates:
            why += say("，同名候选见 target 列", ". See target for possible title matches")
        report.append(dict(status=status, method=method, reason=why, source=", ".join(x.source for x in copies),
                           title=a.title, url=a.link, account=a.account, published=a.published,
                           target=", ".join(x.source for x in candidates)))
    return report, gaps, same


class Mismatch(Exception):
    """The paid response is in the journal but must not enter the archive."""


class FillApi(ex.Api):
    expected = None

    def call(self, capability, **params):
        result = super().call(capability, **params)
        a = self.expected
        if a.short:
            item = result["data"]["item"]
            title = title_text(item.get("title"))
            raw = item.get("published_at") or ""
            dt = timestamp(str(raw), ex.CHINA)
            if (title != a.title or not dt or ":" not in str(raw)
                    or abs(dt.timestamp() - a.seconds) > WINDOW):
                raise Mismatch(title, raw)
        return result


def fill(args, selected, gaps, folder, rows):
    ex.load_env(Path(".env"))
    ex.load_env(Path(__file__).with_name(".env"))
    key = os.environ.get("DATAXAPI_API_KEY")
    if not key:
        print(say("缺 DATAXAPI_API_KEY", "Missing DATAXAPI_API_KEY"), file=sys.stderr)
        return 2
    api = FillApi(key)
    # Keep one journal if the user enables likely gaps after the first run.
    signature = [ex.SOURCE, "reconcile", sorted(a.fetch for a in gaps)]
    log = api.journal = Journal(folder, signature, args.max_spend)
    try:
        api.prices = ex.archive_prices()
        if api.prices[ex.ARTICLE] > ex.PRICE:
            raise Stop(say("单价超过离线报价，已停止", "Price exceeds preview, stopped"))
        index = folder / "index.csv"
        taken = {r["文件"] for r in rows.values()}
        mismatches = []
        for a in selected:
            api.expected = a
            item = dict(title=cell(a.title), url=a.fetch, published_at=a.date)
            try:
                if ex.store_article(api, a.account, item, a.key, rows, taken, folder, True, False):
                    ex.save_index(index, rows)
            except Mismatch as error:
                title, date = error.args
                mismatches.append(dict(source=a.source, url=a.fetch, expected_title=a.title,
                                       expected_time=a.published, actual_title=title, actual_time=date))
                table(folder, "mismatch", "source url expected_title expected_time actual_title actual_time", mismatches)
                print(say(f"{a.source} 标题或时间不符，未归档，请看 filled/mismatch.csv",
                          f"{a.source} title/time mismatch. Not archived. See filled/mismatch.csv"), file=sys.stderr)
        saved = sum(rows.get(a.key, {}).get("全文") == "有" for a in selected)
        print(say(f"已存全文 {saved} 篇，未取得或未通过核对 {len(selected)-saved} 篇，见 {folder}",
                  f"Full text saved: {saved}, missing or unverified: {len(selected)-saved}. See {folder}"))
        return 0 if saved == len(selected) else 1
    finally:
        log.db.close()
        print(say(f"本次调用 {api.calls} 次，实际扣费 ${api.charged:.4f}",
                  f"Calls: {api.calls}. Charged: ${api.charged:.4f}"))


def main():
    lang = argparse.ArgumentParser(add_help=False)
    lang.add_argument("--lang", choices=("zh", "en"), default="zh")
    ex.LANG = lang.parse_known_args()[0].lang
    p = argparse.ArgumentParser(description=say(__doc__, "Check a WeChat archive offline, then fill confirmed gaps."),
                                parents=[lang], allow_abbrev=False)
    p.add_argument("old", type=Path, help=say("旧文章清单", "old article list"))
    p.add_argument("new", type=Path, help=say("新清单或单号目录", "new list or account folder"))
    p.add_argument("--out", type=Path, default=Path("out/reconcile"))
    p.add_argument("--old-utc", action="store_true", help=say("旧表无时区的日期按 UTC 读", "Read naive old dates as UTC"))
    p.add_argument("--same-account", action="store_true", help=say("已人工确认两张清单来自同一公众号", "Confirm both lists cover one and the same account"))
    p.add_argument("--include-likely", action="store_true", help=say("同时补很可能缺的短链", "Include likely missing short links"))
    p.add_argument("--yes", action="store_true", help=say("确认补取缺少的全文", "Fetch missing articles"))
    p.add_argument("--max-spend", type=ex.usd_limit, help=say("累计美元上限", "Cumulative USD limit"))
    args = p.parse_args()
    if args.yes and (args.max_spend is None or args.max_spend <= 0):
        p.error(say("补取需要正数 --max-spend", "Supply a positive --max-spend with --yes"))
    try:
        out = args.out.resolve()
        folder = out / "filled"
        for path in (args.old.resolve(), args.new.resolve()):
            if path == out or out in path.parents or (path.is_dir() and path in out.parents):
                raise Stop(say("请用单独的输出目录", "Use a separate output directory"))
        if any(path.is_symlink() for path in (folder, out / "report.csv.tmp", folder / "mismatch.csv.tmp", folder / ".pages.sqlite3",
                                               folder / ".article.tmp", folder / "index.csv.tmp")):
            raise Stop(say("请勿使用符号链接输出", "Do not use symlinks for output"))
        old, new = load(args.old, args.old_utc), load(args.new)
        report, gaps, same = reconcile(old, new, args.same_account)
        out.mkdir(parents=True, exist_ok=True)
        table(out, "report", "status reason source title url account published target", report)
        count = len(report)
        totals = Counter(r["method"] for r in report)
        exact, paired = totals["id"], totals["title_time"]
        missing, likely, review = totals["missing"], totals["likely"], totals["review"]
        selected = [a for a in gaps if not a.short or args.include_likely]
        ceiling = len(selected) * ex.PRICE
        print(say(f"旧库 {count} 篇（另有重复 {len(old)-count} 行），已有 {same} 篇（标识 {exact}，标题和时间 {paired}），自己看 {review} 篇。",
                  f"Old: {count} (duplicates: {len(old)-count}). Present: {same} (ID: {exact}, title and time: {paired}). Review: {review}."))
        print(say(f"缺少 {missing} 篇，最多 ${missing*ex.PRICE:.2f}。很可能缺 {likely} 篇，另计最多 ${likely*ex.PRICE:.2f}（--include-likely）。",
                  f"Missing: {missing}, up to ${missing*ex.PRICE:.2f}. Likely: {likely}, up to ${likely*ex.PRICE:.2f} extra (--include-likely)."))
        print(say(f"本批补取最多 ${ceiling:.2f}。清单见 {args.out / 'report.csv'}",
                  f"Batch maximum ${ceiling:.2f}. Report: {args.out / 'report.csv'}"), flush=True)
        if not all(any(a.date for a in side) for side in (old, new)):
            print(say("缺少日期范围，只能按两份清单中的共同文章核对。", "Dates unavailable. Comparing lists by common articles only."))
        if not args.yes or not selected:
            print(say("本次未调用接口。", "No API calls."))
            return 0
        if ceiling > args.max_spend:
            raise Stop(say("整批超过 --max-spend，未调用接口", "Batch exceeds --max-spend. No API calls."))
        index = folder / "index.csv"
        if index.exists() and not (folder / ".pages.sqlite3").is_file():
            raise Stop(say("输出目录缺进度文件，先核实已有记录", "Missing progress file. Verify previous usage."))
        rows = ex.read_index(index)
        if all(a.key in rows and rows[a.key]["链接"] == a.fetch for a in selected):
            print(say("这批已处理，本次未调用接口。", "Already processed. No API calls."))
            return 0 if all(rows[a.key]["全文"] == "有" for a in selected) else 1
        return fill(args, selected, gaps, folder, rows)
    except (Stop, ex.ApiError, KeyboardInterrupt, OSError, ValueError, csv.Error,
            ET.ParseError, sqlite3.Error, KeyError) as error:
        print(say("已停止。", "Stopped. "), str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
