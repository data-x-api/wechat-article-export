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

Without downloading the code: `uvx wechat-article-export gh_240fbf8b33e4 --limit 3 --full-text --lang en` with [uv](https://docs.astral.sh/uv/), or `pipx install wechat-article-export`. Same options.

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

With less credit than a run needs, the newest articles that fit come first. The $0.10 of trial credit gets 4 full texts with a `gh_` ID, or 3 with a name. Add credit and run the same command again: saved articles are not charged again, only the lookup and the list.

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

**Compare a CSV from the [web exporter](https://dataxapi.com/tools/wechat-article-export/?ref=gh-wechat-article-export).** For a pipx install, check your version with `pipx list`. With 1.1.2 or later, keep the original headers. Use an index covering the same account and dates. This command only writes a local report.

```sh
wechat-article-reconcile web.csv index.csv --out web-check --lang en
```

The checker reads `Published (Beijing)` and `发布时间（北京）` in Beijing time and respects explicit offsets. If publication times disagree, it stops and identifies the row. On 1.1.1, rename the web date column to `published_at` in a **copy** and leave off `--old-utc`. The `title,url,time` headers below belong to the sample file. Your web CSV can keep its column order.

Try the bundled [old list](examples/old.csv) and [new list](examples/new.csv). Save both under `examples/` if downloading separately. The installed command `wechat-article-reconcile` takes the same arguments.

```sh
python3 reconcile.py examples/old.csv examples/new.csv --out check --lang en
```

Offline run on 2026-12-26 with one public article removed, one duplicate and one title-only record added.

```text
report.csv 4 rows
Old: 4 (duplicates: 1). Present: 2 (ID: 2, title and time: 0). Review: 1.
Missing: 1, up to $0.02. Likely: 0, up to $0.00 extra (--include-likely).
Batch maximum $0.02. Report: check/report.csv
Dates unavailable. Comparing lists by common articles only.
No API calls.
```

### Moving from WeWe RSS with only short links?

Compare this [sample feed](examples/wewe.rss) with a [dated index](examples/index.csv). Both use synthetic links for offline practice only. Do not fetch them. Actual output on 2026-12-26 follows.

```sh
python3 reconcile.py examples/wewe.rss examples/index.csv --out short-check --lang en
```

```text
report.csv 5 rows
Old: 5 (duplicates: 0). Present: 3 (ID: 0, title and time: 3). Review: 1.
Missing: 0, up to $0.00. Likely: 1, up to $0.02 extra (--include-likely).
Batch maximum $0.00. Report: short-check/report.csv
No API calls.
```

Two different titles posted at 09:00 match separately. The 11:00 article is likely missing. A different title at 12:00 could be a rename, so it stays under Review.

### Which files can I use?

Select one account and the same dates. Export code and public examples checked on 2026-12-26.

| Source | File | Link format |
|---|---|---|
| WeWe RSS | Save a single-account RSS, Atom or JSON Feed | Generates short links from article IDs |
| WeRSS (we-mp-rss) | Select “Excel列表” and unzip `articles.csv`. Its three columns 标题, 链接, 发布时间 use UTC. If renamed, add `--old-utc`. | WeRead generates short links. The CSV preserves stored URLs. Some dates reflect collection time, so verify them. |
| wechatDownload | Export table CSV with `title,url,time` | All 55 rows across three public samples used long links |
| wechat-article-exporter | Export articles to `微信公众号文章.json` or save Excel as UTF-8 CSV | Retains supplied links. Single articles can use either form. |
| Wechat2RSS | Save the RSS XML for one account | All 80 items across four sampled feeds used long links |
| UTF-8 CSV | Use `title,url` or 标题,链接. Include account and published_at where possible. Naive dates default to Beijing time. | Both |

For the new list use one account folder to combine `index.csv` and `inventory.csv`, or pass either file. For matching short to long links use a dated `index.csv`. Inventory can contain only pending entries and has no dates. A feed only covers included articles. OPML lists subscriptions only. Disjoint date ranges stop the check.

Open `short-check/report.csv` for reasons and record numbers starting at 1 after the header. Long links match by `__biz + mid + idx`, short links by identical tokens. Across formats, the title must be unique on both lists for the same account and timestamps must be within 60 seconds. Only HTML entities and surrounding whitespace are normalized. Repeated titles, missing times and possible renames need review.

If account names are missing, a shared article identifier or at least two unique title/time pairs suggest the same account. If you have independently confirmed the account, add `--same-account`. Conflicting account names or IDs still block the match.

The index drops seconds. Across 135 public rows, the largest difference after truncation was 59 seconds. Replacing old links with synthetic short links yielded 129 matches, zero incorrect matches and six repeated titles for review. The samples overlap. This does not measure clock differences between independent exports.

### Fill articles within a budget

Use your own files and check the report first. By default only confirmed gaps with complete long links are fetched. A short link is likely missing if its timestamp falls within the new list, the title is absent and no unpaired nearby entry suggests a rename. Add `--include-likely` only if you want these too. The second command requires a [DataXAPI key](https://dataxapi.com/signin/?ref=gh-wechat-article-export-en) in `DATAXAPI_API_KEY` and caps cumulative spending at $0.02.

```sh
python3 reconcile.py old.rss export/Media --out migration --lang en
python3 reconcile.py old.rss export/Media --out migration --lang en --include-likely --max-spend 0.02 --yes
```

The [public price](https://dataxapi.com/prices.json?ref=gh-wechat-article-export-en) on 2026-12-26 was at most $0.02 per article. No account lookup or list requests. A batch over budget or a price increase stops the fill. Returned short-link titles and dates are verified after the request. Missing or conflicting values go into `migration/filled/mismatch.csv` and are excluded from the archive. Include these requests in your budget.

Check `migration/filled/index.csv` and its Markdown files. Neither input changes. Keep the same account, inputs, private output folder and hidden `.pages.sqlite3`. Use one process at a time and resume with the same command. Completed requests are skipped. Check usage for unconfirmed requests older than 23 hours.
