#!/usr/bin/env python3
"""公众号按词找文章，再按号核对. Python 3.9+, standard library only."""
import argparse
import csv
import json
import os
import re
import sqlite3
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class Stay(HTTPRedirectHandler):
    """Follow no redirect: urllib would take the key along to another host."""

    def redirect_request(self, *_):
        return None


urlopen = build_opener(Stay).open

SOURCE = "gh-wechat-article-export"
CALLER = "pypi-wechat-article-export" if __package__ else SOURCE
API = "https://api.dataxapi.com/v1/"


class Stop(Exception):
    pass


class Unconfirmed(Stop):
    """An old request cannot safely be sent again."""


class Journal:
    """Persist each page and reserve its maximum cost before sending the request."""

    def __init__(self, folder, inputs, limit):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / ".pages.sqlite3"
        self.db = sqlite3.connect(path)
        self.limit = limit
        signature = json.dumps(inputs, sort_keys=True, default=str)
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS job (id INTEGER PRIMARY KEY, inputs TEXT)")
            self.db.execute("INSERT OR IGNORE INTO job VALUES (1, ?)", (signature,))
            self.db.execute("""CREATE TABLE IF NOT EXISTS pages
                (request TEXT PRIMARY KEY, token TEXT, created REAL, cost TEXT, response TEXT)""")
            self.db.execute("CREATE INDEX IF NOT EXISTS pages_cost ON pages(cost)")
        if self.db.execute("SELECT inputs FROM job").fetchone()[0] != signature:
            self.db.close()
            raise Stop("Different task or inputs. Use a new --out directory.")
        self.used = set()

    @property
    def total(self):
        return sum((Decimal(cost) * count for cost, count in
                    self.db.execute("SELECT cost,count(*) FROM pages GROUP BY cost")), Decimal(0))

    def start(self, capability, params, price):
        request = json.dumps([capability, params], sort_keys=True)
        if request in self.used:
            raise Stop("Repeated request or cursor. Stopped to prevent a loop.")
        self.used.add(request)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            saved = self.db.execute("SELECT token, created, cost, response FROM pages WHERE request=?",
                                    (request,)).fetchone()
            if saved and saved[3] is not None:
                return request, None, json.loads(saved[3])
            if saved and time.time() - saved[1] > 23 * 3600:
                raise Unconfirmed("Unconfirmed request older than 23h. Check usage before starting a new run.")
            reserve = max(price, Decimal(saved[2])) if saved else price
            if self.total + reserve - (Decimal(saved[2]) if saved else 0) > self.limit:
                raise Stop("Reached --max-spend. Raise the cumulative limit to continue.")
            token = saved[0] if saved else str(uuid.uuid4())
            self.db.execute("INSERT OR REPLACE INTO pages VALUES (?, ?, ?, ?, NULL)",
                            (request, token, saved[1] if saved else time.time(), str(reserve)))
        return request, token, None

    def release(self, request):
        with self.db:
            self.db.execute("DELETE FROM pages WHERE request=? AND response IS NULL", (request,))
        self.used.discard(request)

    def finish(self, request, body):
        with self.db:
            # A replay can report zero even when the original request was billed.
            amount = None if body.get("replayed") or body["meta"].get("replayed") else body["meta"]["billing"].get("amount")
            self.db.execute("UPDATE pages SET cost=COALESCE(?,cost),response=? WHERE request=?",
                            (None if amount is None else str(amount), json.dumps(body), request))


def distinct(items, seen):
    for item in items:
        key = item.get("id")
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        yield item



class Client:
    def __init__(self, journal, key):
        self.journal, self.key = journal, key
        self.calls = 0
        self.charged = Decimal(0)

    def call(self, endpoint, **params):
        price = PRICES[endpoint]
        ref, token, saved = self.journal.start(endpoint, params, price)
        if saved is not None:
            print(endpoint, "saved page")
            return saved
        if self.calls:
            time.sleep(1.1)
        request = Request(API + endpoint.replace(".", "/") + "?" + urlencode(dict(params, view="full")),
                          headers={"Authorization": "Bearer " + self.key, "X-Source": CALLER,
                                   "User-Agent": CALLER, "X-Max-Price": str(price), "Idempotency-Key": token})
        self.calls += 1
        try:
            with urlopen(request, timeout=120) as response:
                body = json.load(response)
        except HTTPError as error:
            try:
                code = json.load(error).get("code")
            except ValueError:
                code = None
            raise Stop(f"{endpoint} HTTP {error.code} ({code or 'unknown'}). Check usage and cursor validity.")
        except (OSError, ValueError):
            raise Stop(f"{endpoint} interrupted. Retry with the same folder and account.")
        self.journal.finish(ref, body)
        amount = Decimal(str(body["meta"]["billing"]["amount"]))
        self.charged += amount
        print(f"{endpoint} USD {amount}")
        return body

    def pages(self, endpoint, count, **params):
        seen = set()
        for page in range(1, count + 1):
            body = self.call(endpoint, **params)
            items = body["data"]["items"]
            info = body.get("page") or {}
            print(f"Page {page}, received {len(items)}, more={info.get('has_more')}")
            yield from distinct(items, seen)
            if not info.get("has_more"):
                return
            if not info.get("next_cursor"):
                raise Stop("Next page requested but the cursor is missing.")
            params["cursor"] = info["next_cursor"]


def cell(value):
    if isinstance(value, str) and value.strip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def table(folder, name, columns, rows):
    path = folder / (name + ".csv")
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(columns.split())
        for row in rows:
            writer.writerow([cell(row.get(k)) for k in columns.split()])
    tmp.replace(path)
    print(f"{name}.csv {len(rows)} rows")


def positive(value):
    if not value.isdecimal() or int(value) < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return int(value)


SEARCH = "wechat.posts.search"
LOOKUP = "wechat.accounts.search"
HISTORY = "wechat_mp.accounts.articles.list"
METRICS = "wechat_mp.articles.metrics"
PRICES = dict.fromkeys([SEARCH, LOOKUP, HISTORY, METRICS], Decimal("0.02"))  # 2026-12-23


def options(parser, argv):
    parser.add_argument("query")
    account = parser.add_mutually_exclusive_group(required=True)
    account.add_argument("--name", help="exact Official Account name")
    account.add_argument("--id", help="original account ID")
    parser.add_argument("--search-pages", type=positive, default=1)
    parser.add_argument("--pages", type=positive, default=2)
    parser.add_argument("--metrics", type=int, choices=[0, 1, 2], default=0)
    args = parser.parse_args(argv)
    if not args.query.strip() or not (args.name or args.id or "").strip():
        parser.error("provide both query and account")
    return args, {SEARCH: args.search_pages, LOOKUP: int(bool(args.name)), HISTORY: args.pages, METRICS: args.metrics}


def run(client, args):
    columns = "id title text url published_at"
    search = list(client.pages(SEARCH, args.search_pages, query=args.query, type="article"))
    table(args.out, "search", columns, search)
    account = args.id
    if args.name:
        results = client.call(LOOKUP, query=args.name)["data"]["items"]
        exact = {item["id"] for item in results if item.get("name") == args.name and item.get("id")}
        if len(exact) != 1:
            table(args.out, "candidates", "name id", results)
            raise Stop("No unique exact match. Check candidates.csv and use --id in a new folder.")
        account = exact.pop()
    history = list(client.pages(HISTORY, args.pages, id=account))
    if any((item.get("author") or {}).get("id") not in (None, account) for item in history):
        raise Stop("Account mismatch.")
    table(args.out, "account", columns, history)
    ids = {row["id"] for row in search if row.get("id")}
    overlap, only, unknown = [], [], []
    for row in history:
        if not row.get("id"):
            unknown.append(row)
        elif row["id"] in ids:
            overlap.append(row)
        else:
            fields = [row.get("title") or "", row.get("text") or ""]
            match = any(args.query.strip().casefold() in f.casefold() for f in fields)
            only.append(dict(row, literal_match=match))
    table(args.out, "both", columns, overlap)
    table(args.out, "account_only", columns + " literal_match", only)
    table(args.out, "unmatched", columns, unknown)
    print("Search rows without ID:", sum(not item.get("id") for item in search))
    print("Account-only literal matches:", sum(item["literal_match"] for item in only))
    stats = []
    for row in [item for item in history if item.get("url") and item.get("id")][:args.metrics]:
        item = client.call(METRICS, url=row["url"])["data"]["item"]
        if item.get("id") and item["id"] != row["id"]:
            raise Stop("Metrics belong to a different article.")
        bounds = item.get("approximate") or []
        lower = any(a["field"] == "metrics.views" and a["kind"] == "lower_bound" for a in bounds)
        stats.append(dict(item.get("metrics") or {}, id=row["id"], url=row["url"], views_lower_bound=lower))
    if args.metrics:
        table(args.out, "metrics", "id url views views_lower_bound likes comments shares favorites", stats)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--yes", action="store_true", help="authorize requests and resume this folder")
    parser.add_argument("--max-spend", type=Decimal, help="cumulative USD ceiling including saved pages")
    args, plan = options(parser, argv)
    maximum = sum(PRICES[e] * count for e, count in plan.items())
    limit = args.max_spend if args.max_spend is not None else maximum
    if not limit.is_finite() or limit <= 0:
        parser.error("use a positive, finite USD ceiling")
    for endpoint, count in plan.items():
        print(f"{count} x {endpoint} @ USD {PRICES[endpoint]}")
    print(f"Plan up to USD {maximum}. Budget USD {limit}.")
    if not args.yes:
        print("Offline preview. Add --yes to run.")
        return 0
    key = os.environ.get("DATAXAPI_API_KEY", "").strip()
    if not key:
        parser.error("set DATAXAPI_API_KEY in your environment")
    inputs = {k: v for k, v in vars(args).items() if k not in ("out", "max_spend", "yes")}
    journal = None
    try:
        journal = Journal(args.out, [SOURCE, inputs], limit)
        client = Client(journal, key)
        run(client, args)
        return 0
    except (Stop, KeyboardInterrupt, OSError, sqlite3.Error, KeyError, ValueError) as exc:
        print("Stopped.", str(exc) if isinstance(exc, Stop) else type(exc).__name__, file=sys.stderr)
        return 1
    finally:
        if journal:
            print(f"Requests {client.calls}, confirmed USD {client.charged}, including reserves USD {journal.total}")
            journal.db.close()


if __name__ == "__main__":
    sys.exit(main())
