#!/usr/bin/env python3
"""换工具后，离线核对两份公众号清单。确认费用后只补明确缺少的文章。"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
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
        return ""
    try:
        if raw.isdigit() and len(raw) in (10, 13):
            dt = datetime.fromtimestamp(int(raw[:10]), timezone.utc)
        elif "," in raw:
            dt = parsedate_to_datetime(raw)
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00").replace("/", "-"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=zone)
        return dt.astimezone(ex.CHINA).isoformat(timespec="minutes")
    except (ValueError, OverflowError, OSError, TypeError):
        return ""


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


def article(source, row, zone):
    def pick(*names):
        return next((str(row[k]).strip() for k in names if row.get(k)), "")

    link = pick("url", "link", "链接", "原文链接", "文章链接")
    title = pick("title", "标题", "文章标题")
    account = pick("_accountname", "account", "公众号", "公众号名称")
    raw = pick("发布时间", "published (beijing time)", "published_at", "update_time",
               "time", "publish_time", "date_published", "date_modified", "date")
    date = timestamp(raw, zone)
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
    return Article(source, title, link, account, date, key, fetch, problem)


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
    published = fields & {"发布时间", "published_at", "time", "date", "update_time", "publish_time"}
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
                data = data.get("items")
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


def reconcile(old, new):
    left, right = group(old), group(new)
    days = [sorted(a.date[:10] for a in side if a.date) for side in (old, new)]
    if all(days) and (days[0][-1] < days[1][0] or days[1][-1] < days[0][0]):
        raise Stop(say("两边日期范围不重叠，请重新导出相同时段", "Date ranges do not overlap"))
    windows = defaultdict(list)
    anchors = set()
    titles = defaultdict(list)
    uncertain = any(a.problem or a.key.startswith("short:") for a in new)
    ambiguous_titles = {a.title for a in old if a.problem or a.key.startswith("short:")}
    for a in new:
        titles[a.title].append(a)
        biz = a.key.split("_")[0]
        if a.date:
            windows[biz].append(a.date[:10])
    for key in left.keys() & right.keys():
        peers = left[key] + right[key]
        if not conflict(peers) and not any(a.problem for a in peers):
            biz = key.split("_")[0]
            anchors.add(biz)
    bounds = {k: (min(d), max(d)) for k, d in windows.items()}
    report, missing = [], []
    same = 0
    for key, copies in left.items():
        matches = right.get(key, [])
        peers = copies + matches
        a = copies[0]
        biz = key.split("_")[0]
        status = say("自己看", "Review")
        problem = next((r.problem for r in peers if r.problem), "")
        if problem:
            why = problem
        elif conflict(peers):
            why = say("同一标识的标题、公众号、日期或签名冲突", "Conflicting title, account, date or signature")
        elif matches:
            status, why = say("已有", "Present"), say("文章标识相同", "Same article identity")
            same += 1
        elif not a.fetch or any(not r.fetch for r in copies):
            why = say("没有完整可用的原文链接", "No complete article link")
        elif a.title in titles or (not key.startswith("short:") and a.title in ambiguous_titles):
            why = say("同名但标识不同，可能是长短链", "Same title but different identifiers")
        elif key.startswith("short:") or uncertain:
            why = say("短链或新库不完整，无法排除同一篇", "Short link or incomplete target identity")
        elif biz in bounds and (not a.date or not bounds[biz][0] <= a.date[:10] <= bounds[biz][1]):
            why = say("日期缺失或在该号新清单日期之外", "Missing date or outside this account's dates")
        elif biz not in bounds and biz not in anchors:
            why = say("无法确认两表覆盖同一个号和时段", "No shared account and date or common article")
        else:
            status, why = say("缺少", "Missing"), say("同号清单内没有该长链标识", "Article key absent from same account list")
            missing.append(a)
        candidates = matches or titles.get(a.title, [])[:5]
        if not matches and candidates:
            why += say("，同名候选见 target 列", ". See target for possible title matches")
        report.append(dict(status=status, reason=why, source=", ".join(x.source for x in copies),
                           title=a.title, url=a.link, account=a.account, published=a.date,
                           target=", ".join(x.source for x in candidates)))
    return report, missing, same


def fill(args, missing, folder, rows):
    ex.load_env(Path(".env"))
    ex.load_env(Path(__file__).with_name(".env"))
    key = os.environ.get("DATAXAPI_API_KEY")
    if not key:
        print(say("缺 DATAXAPI_API_KEY", "Missing DATAXAPI_API_KEY"), file=sys.stderr)
        return 2
    api = ex.Api(key)
    signature = [ex.SOURCE, "reconcile", sorted(a.fetch for a in missing)]
    log = api.journal = Journal(folder, signature, args.max_spend)
    try:
        api.prices = ex.archive_prices()
        if api.prices[ex.ARTICLE] > ex.PRICE:
            raise Stop(say("单价超过离线报价，已停止", "Price exceeds preview, stopped"))
        index = folder / "index.csv"
        taken = {r["文件"] for r in rows.values()}
        for a in missing:
            item = dict(title=cell(a.title), url=a.fetch, published_at=a.date)
            if ex.store_article(api, a.account, item, a.key, rows, taken, folder, True, False):
                ex.save_index(index, rows)
        saved = sum(r["全文"] == "有" for r in rows.values())
        print(say(f"已存全文 {saved} 篇，未取得全文 {len(rows)-saved} 篇，见 {index}",
                  f"Full text saved: {saved}, without full text: {len(rows)-saved}. See {index}"))
        return 0 if saved == len(rows) else 1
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
        if any(path.is_symlink() for path in (folder, out / "report.csv.tmp", folder / ".pages.sqlite3",
                                               folder / ".article.tmp", folder / "index.csv.tmp")):
            raise Stop(say("请勿使用符号链接输出", "Do not use symlinks for output"))
        old, new = load(args.old, args.old_utc), load(args.new)
        report, missing, same = reconcile(old, new)
        out.mkdir(parents=True, exist_ok=True)
        table(out, "report", "status reason source title url account published target", report)
        count, gaps = len(report), len(missing)
        review = count - same - gaps
        ceiling = gaps * ex.PRICE
        print(say(f"旧库 {count} 篇（另有重复 {len(old)-count} 行），新库已有 {same} 篇，缺少 {gaps} 篇，自己看 {review} 篇。",
                  f"Old: {count} ({len(old)-count} duplicate rows). Present: {same}. Missing: {gaps}. Review: {review}."))
        print(say(f"本批补取最多 ${ceiling:.2f}。清单见 {args.out / 'report.csv'}",
                  f"Batch maximum ${ceiling:.2f}. Report: {args.out / 'report.csv'}"), flush=True)
        if not all(any(a.date for a in side) for side in (old, new)):
            print(say("缺少日期范围，只能按两份清单中的共同文章核对。", "Dates unavailable. Comparing lists by common articles only."))
        if not args.yes or not missing:
            print(say("本次未调用接口。", "No API calls."))
            return 0
        if ceiling > args.max_spend:
            raise Stop(say("整批超过 --max-spend，未调用接口", "Batch exceeds --max-spend. No API calls."))
        index = folder / "index.csv"
        if index.exists() and not (folder / ".pages.sqlite3").is_file():
            raise Stop(say("输出目录缺进度文件，先核实已有记录", "Missing progress file. Verify previous usage."))
        rows = ex.read_index(index)
        if all(a.key in rows and rows[a.key]["链接"] == a.fetch for a in missing):
            print(say("这批已处理，本次未调用接口。", "Already processed. No API calls."))
            return 0 if all(rows[a.key]["全文"] == "有" for a in missing) else 1
        return fill(args, missing, folder, rows)
    except (Stop, ex.ApiError, KeyboardInterrupt, OSError, ValueError, csv.Error,
            ET.ParseError, sqlite3.Error, KeyError) as error:
        print(say("已停止。", "Stopped. "), str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
