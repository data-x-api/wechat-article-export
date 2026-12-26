# Export WeChat Official Account articles to Markdown and CSV

Export a WeChat Official Account's past articles without logging in, by the account's exact name or its `gh_` ID. No QR code, no Official Account of your own, no cookies. You get one Markdown file per article and a CSV index that opens in Excel, with read and like counts if you want them.

Use Python 3.9 or later. Keep the repository files together. No additional packages are required. Articles stay in their original language; everything the script writes around them is in English with `--lang en`.

[中文说明](README.md)

## Start

```bash
git clone https://github.com/data-x-api/wechat-article-export && cd wechat-article-export
python3 export.py gh_240fbf8b33e4 --limit 3 --full-text --lang en          # prints the most it can cost, calls nothing
```

To run it you need a DataXAPI key: [sign up](https://dataxapi.com/signin/?ref=gh-wechat-article-export-en) (free to try), then `cp .env.example .env` and put the key in it, or `export DATAXAPI_API_KEY=dx_...`. Add `--yes` to run:

```bash
python3 export.py gh_240fbf8b33e4 --limit 3 --full-text --lang en --yes
```

As an agent skill: `npx skills add data-x-api/wechat-article-export`, then ask for example "Export the last 3 articles of gh_240fbf8b33e4 in English, and tell me the most it can cost first".

## Archive an entire account

```bash
python3 export.py 36氪 --all --max-spend 1 --lang en --yes
```

This reads the live catalog and saves every available article until the cumulative USD cap is reached. Add `--inventory` to fetch only the list and quote the rest first. Keep the directory including `.pages.sqlite3` private and rerun with the same key to resume. Raise the total cap as needed. Once complete, rerunning reads new articles up to the previous archive. Add `--stats` for counts. A paused run exits with code 1. Retry uncertain requests within 23 hours. An expired cursor requires reading list pages again.

If an article or its counts cannot be fetched, the archive continues and records it in `retry.csv`. Rerun with the same folder and options to retry those items first. Three consecutive misses pause the batch. Account and spending limits stop it immediately. Name lookup retries up to twice on temporary errors. To skip lookup, pass the original `gh_` ID.

## What you get

```text
export/gh_240fbf8b33e4/
├── index.csv      # published, title, URL, summary, full text (yes / no / no text / deleted), file, ID
└── 2026-11-29_….md
```

Each Markdown file starts with the title, the account, when it was published (Beijing time) and the original link, followed by the text. Images are not downloaded.

With `--stats`, `index.csv` also has reads, likes, shares, saves, the comment count and when they were counted. WeChat shows no exact number above 100,000 reads, so the file says `100000+`. A count that is not given is left empty, never written as 0.

## A real run

29 November 2026, 1 page of the list and 3 full texts:

```text
$ python3 export.py gh_240fbf8b33e4 --limit 3 --full-text --lang en --yes
At most $0.08: accounts 1; for each, list pages up to 1, full texts up to 3. $0.02 a call.
gh_240fbf8b33e4: 3 saved or completed, 0 already there and not fetched again -> export/gh_240fbf8b33e4/
Calls: 4, of which not answered with data: 0. Charged: $0.0800
```

## What it costs

On 2026-12-23 each call was $0.02. [Current prices](https://dataxapi.com/prices.json?ref=gh-wechat-article-export-en)

| What | Calls |
|---|---|
| Find the `gh_` ID from a name (give the ID and it is skipped) | 1 per account |
| List of articles | 1 per page; a page usually has about 10 articles, sometimes more |
| Full text (`--full-text`) | 1 per article |
| Counts (`--stats`) | 1 per article |



For example, up to 20 full texts over 2 pages of the list cost at most **$0.44** with a `gh_` ID or **$0.46** with a name. Counts for the same 20 articles add at most $0.40. The script prints the most a run can cost before it calls anything.

**Running the page-limited mode again** — text and counts you already have are not fetched again, and each is recorded as soon as it arrives. If a run is stopped, run the same command again: only the call that was under way may be paid for twice, and the list is always read again. You can also switch an earlier export between Chinese and English; the column names change and nothing you have is fetched again.

## Options

| Option | Default | |
|---|---|---|
| accounts | required | Exact names or `gh_` IDs, one or more. If no name matches exactly, the script lists close ones and does not guess |
| `--pages N` | 1 | Most pages of the list to read per account, newest first |
| `--limit N` | pages × 20 | Most articles per account |
| `--full-text` | off | Get the full text, one more call per article |
| `--stats` | off | Get reads, likes, shares, saves and the comment count, one more call per article. Counts already saved are not updated; for new ones, export to another `--out` folder |
| `--out DIR` | `export` | Where to save |
| `--lang en` | `zh` | Write the messages, column names and Markdown labels in English |
| `--yes` | off | Accept the cost and run |

## Questions

**How do I export a WeChat Official Account's articles without logging in?** Give the script the account's exact name or `gh_` ID. It gets the articles through an API with your DataXAPI key, so it needs no WeChat login, QR code or Official Account of yours.

**How far back can I go?** Articles are listed from newest to oldest. Use `--all` to archive the account, or raise `--pages` to go further back in page-limited mode. The script stops at `--limit`, or when there are no more pages.

**Can I get the full text of one article from its URL?** This script exports by account. For a single URL, call the [article API](https://dataxapi.com/apis/wechat_mp/articles/get/?ref=gh-wechat-article-export-en) directly.

**Can I use the API instead of the script?** Yes: [list an account's articles](https://dataxapi.com/apis/wechat_mp/accounts/articles/list/?ref=gh-wechat-article-export-en), [get an article's text](https://dataxapi.com/apis/wechat_mp/articles/get/?ref=gh-wechat-article-export-en), [get its counts](https://dataxapi.com/apis/wechat_mp/articles/metrics/?ref=gh-wechat-article-export-en), and [find an account by name](https://dataxapi.com/apis/wechat/accounts/search/?ref=gh-wechat-article-export-en).

## Notes

- This is an example project by [DataXAPI](https://dataxapi.com/?ref=gh-wechat-article-export-en). It is not affiliated with WeChat or Tencent.
- Public articles only, for personal research and reference. Ask the author before republishing an article or using it commercially.
- Offline tests: `python3 -m unittest discover tests`
- Questions: open an issue or write to support@dataxapi.com. MIT License.

## Check a keyword against an account's history

Preview `python3 compare.py "具身智能" --name "36氪" --metrics 2` before adding `--yes`. Up to $0.12 for search, exact account lookup, two history pages and two engagement checks. Keep the same `--out` folder to resume. Compare article IDs in `both.csv` and `account_only.csv`. An account-only row can be unrelated. See the [field guide and run totals](README.md).

## Which WeChat articles did I miss when moving an archive?

Compare two local lists without a key or a network connection. “Present” means the entry appears on the new list, even if you saved only a summary. The check covers the supplied lists and does not inspect every Markdown file.

Try the bundled [old list](examples/old.csv) and [new list](examples/new.csv). Save both under `examples/` if downloading separately. The installed command `wechat-article-reconcile` takes the same arguments.

```sh
python3 reconcile.py examples/old.csv examples/new.csv --out check --lang en
```

Offline run on 2026-12-26 with one public article removed, one duplicate and one title-only record added.

```text
report.csv 4 rows
Old: 4 (1 duplicate rows). Present: 2. Missing: 1. Review: 1.
Batch maximum $0.02. Report: check/report.csv
Dates unavailable. Comparing lists by common articles only.
No API calls.
```

### Which files can I use?

Formats checked against public examples or export code on 2026-12-26. Select the same account and date range.

| Source | File to save |
|---|---|
| WeRSS (we-mp-rss) | In export settings select “Excel列表” and unzip `articles.csv`. Its three columns 标题, 链接, 发布时间 use UTC. Add `--old-utc` if renamed. |
| wechatDownload | Table export CSV with `title,url,time` as in the public samples. |
| wechat-article-exporter | Choose JSON for articles and use the array in `微信公众号文章.json`. Save spreadsheets as UTF-8 CSV first. |
| WeWe RSS / Wechat2RSS | Save a single account’s feed. Use RSS, Atom or JSON Feed for WeWe RSS, RSS XML for Wechat2RSS. Only included entries count. OPML lists subscriptions only. |
| UTF-8 CSV | Use `title,url` or 标题,链接. Include `published_at` or 发布时间 where possible. Naive dates default to Beijing time. |

Use the new account folder to combine `index.csv` and `inventory.csv`, or pass either file. An inventory can contain only pending entries and has no dates. Without comparable dates, a shared article from that account is needed to identify gaps. Disjoint date ranges stop the check.

Open `check/report.csv` in Excel for decisions, reasons and record numbers (starting at 1 after the header). Long links match by `__biz + mid + idx`, regardless of tracking parameters. Short links match identical tokens only. Review conflicting records, mixed short and long links, and rows with only a local ID or title. A matching account, title and time cannot prove identity. If only those fields remain, the target column shows up to five same-title candidates for review. Unclear entries in the new list can prevent automatic fills.

### Fill only confirmed gaps

Replace the paths below, review the report, then set `DATAXAPI_API_KEY` with a [DataXAPI key](https://dataxapi.com/signin/?ref=gh-wechat-article-export-en). Run the second command only after accepting the cumulative limit. Here it covers one article.

```sh
python3 reconcile.py articles.csv export/Media --out migration --lang en
python3 reconcile.py articles.csv export/Media --out migration --lang en --max-spend 0.02 --yes
```

Only complete long links are submitted for full text. No account lookup or list requests. The [public price](https://dataxapi.com/prices.json?ref=gh-wechat-article-export-en) on 2026-12-26 was at most $0.02 per article. A batch over budget or a price increase stops the fill. Find Markdown and the full text status in `migration/filled/index.csv` and its folder. Neither input changes, so the report still describes the original lists.

Resume with the same account, files, output folder and hidden `.pages.sqlite3`. Keep that folder private. Run one process at a time. Completed entries will be skipped. Check usage before handling unconfirmed requests older than 23 hours. A fresh directory has no record of past charges.
