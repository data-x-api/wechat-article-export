# wechat-article-export：公众号历史文章批量导出

把微信公众号的历史文章批量导出成 Markdown 和 CSV（Excel 能直接打开）。给公众号名字就能跑，**不用扫码，不用公众号后台，不用 Cookie**，所以不会碰到 `200013` 频率限制，也不用换号。

一个脚本，不用装依赖，Python 3.9 以上就能跑；也是一个技能，Claude Code、Codex、Cursor、OpenClaw 装上后直接说“导出这几个号最近 20 篇”就行。

```bash
npx skills add data-x-api/wechat-article-export     # 装成 AI 技能（Claude Code、Codex、Cursor 等）
git clone https://github.com/data-x-api/wechat-article-export && cd wechat-article-export   # 只用脚本
```

真跑需要一个 DataXAPI 的 Key：[注册](https://dataxapi.com/zh/signin/?ref=gh-wechat-article-export)（可免费试用），然后 `cp .env.example .env` 把 Key 填进去，或者 `export DATAXAPI_API_KEY=dx_...`。

```bash
python3 export.py 36氪 --limit 5 --full-text          # 先看最多花多少钱，这一步不调用
python3 export.py 36氪 --limit 5 --full-text --yes    # 确认后真跑
```

不想下载代码，装了 [uv](https://docs.astral.sh/uv/) 的直接 `uvx wechat-article-export 36氪 --limit 5 --full-text`，也可以 `pipx install wechat-article-export`，参数都一样。

## 怎么把一个公众号的所有文章下载成 Markdown？

给一个准确的号名，加 `--all`，脚本会从最新一页往前翻，保存公开文章的全文和一份按时间排序的 `index.csv`。下面把同一目录累计花费限制在 1 美元，想同时取阅读、点赞等数据就加 `--stats`。

```bash
python3 export.py 36氪 --all --max-spend 1 --yes
```

**想先知道有多少篇、全部取完要多少钱？** 先去掉 `--yes` 可以离线看上限。要数清篇数，用下面的命令只取目录。查号和翻页也占用预算，默认不取阅读量。账号标注的原创数与能导出的文章总数不同。

```bash
python3 export.py 36氪 --all --inventory --max-spend 1 --yes
```

目录读完会生成 `export/36氪/inventory.csv`，列出待处理的文章，终端显示篇数和按当前价格算出的累计费用上限。确认后去掉 `--inventory`，按需要调高 `--max-spend`。已取到的列表页直接复用。若预算只够读一部分，会报已知数量并说明后面还有未读页。

- **暂停和续跑**。每取到一项就记录。按 Ctrl+C 或预算不足时保存目录，退出码为 1。保留整个文件夹，包括隐藏的 `.pages.sqlite3`，用同一把 Key 和相同目录再跑。预算按这个目录累计，调到 2 美元表示累计最多 2 美元。请一次只跑一个进程。
- **更新**。整号走完后再跑会从最新一页开始，遇到上次已归档的文章就不再翻页。已取的正文和阅读数据直接复用。后来加 `--stats` 可以补以前没取的阅读数据。
- **格式**。每篇 Markdown 保留原文链接和接口给出的图片链接、代码块和表格。图片不下载到本地。能辨认的制表符分列会转成表格，原文若只剩连续文字，请点原文核对排版。
- **请求中断**。未确认的请求会预留单次最高费用，23 小时内重用原请求标识。超过时限先核对用量。翻页凭证失效后按提示再跑，会重新读取列表，已保存正文保留。输出含原文和凭证，请保密。

**遇到一篇取不到怎么办？** 其余文章继续存。临时没取到的正文或阅读数据会列在 `retry.csv`，终端也会给出数量。保留整个目录，原命令重跑会先补这些项目，已保存的正文不会为了补阅读数据再取一次。连续 3 篇没取到才暂停，Key、余额或预算不足则立即停。已删除、没有文字的文章仍按目录中的状态保留。

按名字查号遇到临时故障会等一会儿再试，最多重试两次。还不行就把命令里的名字换成 `gh_` 开头的原始编号，跳过查号。

### 按篇数估算全文归档费用

2026-12-23 的[公开价目](https://dataxapi.com/prices.json?ref=gh-wechat-article-export)中，查号、读一页目录、取一篇正文各 $0.02。下表按这次实测的 31 篇、3 页估算，页数向上取整。假设首次归档，按名字查号一次，不取阅读数据。

| 文章数 | 预计目录页数 | 目录费用 | 正文费用 | 含查号总计 |
|---:|---:|---:|---:|---:|
| 100 | 10 | $0.20 | $2.00 | **$2.22** |
| 1,000 | 97 | $1.94 | $20.00 | **$21.96** |

直接填原始编号可省去查号。不同号每页篇数差别很大，我们在另一个公开媒体号的第一页就读到了 37 篇。想知道自己这个号的费用，先用 `--inventory` 数清目录，再定累计上限。

### 真实运行 · 2026-12-23 北京时间

这次用公开学术论坛号“马理青年学者论坛”的原始编号，从最新一篇往前读。3 页分别有 10、10、11 篇。取到前 2 篇时按 Ctrl+C，原命令继续，最终保存 **31 篇全文和一份目录**。以下为终端节选。

```text
$ python3 export.py gh_2890e37b77f1 --all --max-spend 1 --yes
整号归档，累计上限 $1，先查目录再取正文。
每页 $0.02，每篇最多 $0.02。剩余预算最多可取 49 篇（另计后续列表）。
第 1 页，已见 10 篇，待处理 10 篇。
已存 2 篇 · 有 · 马理学科青年学者论坛第28期：研究生学术论文写作与发表
^C

$ python3 export.py gh_2890e37b77f1 --all --max-spend 1 --yes
第 2 页，已见 20 篇，待处理 10 篇。
第 3 页，已见 31 篇，待处理 11 篇。
归档完成，目录 export/gh_2890e37b77f1/index.csv
目录累计（含预留）$0.68，已存 31 篇，已知待处理 0 篇
调用 31 次，其中没取到 0 次，实际扣费 $0.6200

$ python3 export.py gh_2890e37b77f1 --all --max-spend 1 --yes
第 1 页，已见 0 篇，待处理 0 篇。
归档完成，目录 export/gh_2890e37b77f1/index.csv
目录累计（含预留）$0.70，已存 31 篇，已知待处理 0 篇
调用 1 次，其中没取到 0 次，实际扣费 $0.0200
```

首次归档连同中断前的 $0.06，共花 **$0.68**，对应 3 页目录和 31 篇正文。归档完成后原样重跑，只读了第一页，新增 0 篇，花了 **$0.02**。重跑前后比对了 31 份 Markdown 和 `index.csv`，文件内容全部相同。

## 什么时候用 / 产出什么

| 什么时候用 | 产出什么 |
|---|---|
| 要把一个号最近的文章存下来做资料库、喂给 AI 读 | 每篇一个 Markdown（标题、发布时间、原文链接、全文）+ `index.csv` 目录 |
| 盯几个同行号，看他们最近都写了什么 | 几个号各一个文件夹，`index.csv` 按发布时间排好，Excel 直接筛 |
| 看每篇有多少阅读、点赞、分享、收藏、评论，找出哪些文章受欢迎 | 加 `--stats`，`index.csv` 里多出这些数字和取数时间，Excel 直接排序 |
| 只要标题和链接，不要全文 | 用普通分页，不加 `--full-text`，按页计价 |
| 备份自己的号 | 全量 Markdown，断了重跑不重复花钱 |

装成技能后可以这样说：

- “导出 36氪 最近 20 篇全文，先告诉我最多花多少”
- “把 晚点LatePost、虎嗅APP 这两个号最近 10 篇存成 Markdown，列个表给我”
- “我只要 gh_240fbf8b33e4 最近 3 页的标题和链接，导成 CSV”

技能的步骤和固定报告格式见 [SKILL.md](SKILL.md)。

## 导出来是什么

```
export/36氪/
├── index.csv                                    # 发布时间、标题、链接、摘要、是否有全文；加 --stats 还有阅读等数据
├── 2026-11-05_41岁，他登顶江西首富.md
├── 2026-11-05_价格暴涨，山姆限购，黄牛盯上零食顶流.md
└── ...
```

每篇 Markdown 开头是标题、公众号、发布时间和原文链接，下面是正文。普通分页不加 `--full-text` 时只有摘要。

“全文”一列：`有`；`无`（没要全文，或这次没取到，加 `--full-text` 重跑会再试）；`没有文字`（文章只有图片等，没有文字）；`已删除`。后两种重跑不会再取。

加 `--stats` 后，表格末尾多出阅读、点赞、分享、收藏、评论数和数据时间。数字是“数据时间”那一刻的。超过 10 万时平台只给“10万+”；平台没给的留空，不写成 0。已经有数据的重跑不会更新，想要新的数字，换一个 `--out` 目录再导出。

## 花多少钱

2026-12-23 查号、列表、全文和阅读数据每次各 $0.02。整号模式开跑时读取[公开价目](https://dataxapi.com/prices.json?ref=gh-wechat-article-export)，普通分页按这个日期的单次上限保护。

| 做什么 | 调用次数 |
|---|---|
| 公众号名字换成编号（直接给 `gh_` 编号就省了） | 每个号 1 次 |
| 文章列表 | 每页 1 次 |
| 全文（`--full-text`） | 每篇 1 次 |
| 阅读数据（`--stats`） | 每篇 1 次 |

例：一个号导出 5 篇全文，$0.02 + $0.02 + 5 × $0.02 = **$0.14**。再加 `--stats`，多 5 × $0.02，一共 **$0.24**。跑之前会先打印最多花多少，加 `--yes` 才调用。

**余额不够取全也能跑**。只有注册送的 $0.10 时，还是这条命令：先取最新 3 篇全文，正好 $0.10。充值后原样再跑，已存的不再收费，只多花一次查号和一页列表。

**普通分页重跑**。 已经取到的全文和阅读数据不会再取。每取到一样就记一次，中途断了接着跑就行；断的那一刻正在取的那一次可能要重取，文章列表每次都要重新取。

翻很多页时花的主要是列表的钱，一个号要读多少页差别很大，见[真实读完一批号要花多少](https://dataxapi.com/zh/answers/export-wechat-history-articles/?ref=gh-wechat-article-export)。

## 普通分页的真实运行

2026-11-29（北京时间）。先导出 1 篇，再加上阅读数据导出 2 篇，最后原样重跑：

```text
$ python3 export.py gh_240fbf8b33e4 --limit 1 --full-text --yes
最多花 $0.04：1 个号，每个最多 1 页、1 篇全文，每次调用 $0.02
gh_240fbf8b33e4：新存或补全 1 篇，已有不重取 0 篇 → export/gh_240fbf8b33e4/
调用 2 次，其中没取到 0 次，实际扣费 $0.0400

$ python3 export.py gh_240fbf8b33e4 --limit 2 --full-text --stats --yes     # 第 1 篇只补阅读数据，不再取全文
最多花 $0.10：1 个号，每个最多 1 页、2 篇全文、2 篇的阅读数据，每次调用 $0.02
gh_240fbf8b33e4：新存或补全 2 篇，已有不重取 0 篇 → export/gh_240fbf8b33e4/
调用 4 次，其中没取到 0 次，实际扣费 $0.0800

$ python3 export.py gh_240fbf8b33e4 --limit 2 --full-text --stats --yes     # 再跑一遍：只取列表
最多花 $0.10：1 个号，每个最多 1 页、2 篇全文、2 篇的阅读数据，每次调用 $0.02
gh_240fbf8b33e4：新存或补全 0 篇，已有不重取 2 篇 → export/gh_240fbf8b33e4/
调用 1 次，其中没取到 0 次，实际扣费 $0.0200
```

这次导出的 `index.csv`（只列几列）：

| 发布时间 | 标题 | 阅读 | 点赞 | 分享 | 收藏 | 评论数 | 数据时间 |
|---|---|---|---|---|---|---|---|
| 2026-11-29 09:59 | 400万人参加的「挽回前任」挑战，帮这款App活下来了 | 30076 | 169 | 1112 | 240 | 8 | 2026-11-29 15:19 |
| 2026-11-29 09:59 | 始于爆款，困于爆款，北极狐不想只当「卖包的」 | 3809 | 16 | 38 | 17 | 0 | 2026-11-29 15:19 |

每篇 Markdown 的开头：

```markdown
# 大衣只卖499元，中产在山姆捡漏MaxMara平替

- 公众号：36氪
- 发布时间：2026-11-27 08:03（北京时间）
- 原文链接：http://mp.weixin.qq.com/s?__biz=MzI2NDk5NzA0Mw==&mid=2248911199&idx=2&...

---

（正文）
```

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| 公众号 | 必填 | 名字或 `gh_` 编号，可以给多个。名字要完全一样，不一样时会列出相近的，不会猜 |
| `--all` | 关 | 一个号的可见历史全文，自动续跑和增量更新，不与 `--limit`、`--pages` 混用 |
| `--max-spend USD` | 整号必填 | 此号输出目录的累计美元上限 |
| `--inventory` | 关 | 仅配合 `--all`，读取目录并计算全文费用 |
| `--pages N` | 1 | 每个号最多翻几页，从最新的开始 |
| `--limit N` | 页数 × 20 | 每个号最多导出几篇，这也是“最多花多少”的封顶 |
| `--full-text` | 关 | 每篇多调一次取全文 |
| `--stats` | 关 | 每篇多调一次，取阅读、点赞、分享、收藏、评论数 |
| `--lang en` | `zh` | 提示、表头和 Markdown 里的标签换成英文，文章内容不翻译。已有的中文导出可以直接换成英文，取过的不再取 |
| `--out DIR` | `export` | 导出目录 |
| `--yes` | 关 | 确认花费，真正运行 |

## 想让 AI 帮你读一批号

可以这样告诉 AI 助手

```text
读 https://github.com/data-x-api/wechat-article-export 的说明。
帮我导出这些公众号最近 20 篇的全文：xxx、xxx、xxx。先告诉我最多花多少钱，我确认后再跑。
```

## 说明

- 这是 [DataXAPI](https://dataxapi.com/zh/?ref=gh-wechat-article-export) 的示例项目，不是微信或腾讯的官方项目。脚本里只有调用接口的代码，没有爬虫。用到的接口：[文章列表](https://dataxapi.com/zh/apis/wechat_mp/accounts/articles/list/?ref=gh-wechat-article-export)、[文章全文](https://dataxapi.com/zh/apis/wechat_mp/articles/get/?ref=gh-wechat-article-export)、[阅读数据](https://dataxapi.com/zh/apis/wechat_mp/articles/metrics/?ref=gh-wechat-article-export)、[按名字找公众号](https://dataxapi.com/zh/apis/wechat/accounts/search/?ref=gh-wechat-article-export)。
- 只取公开发布的文章。导出的内容仅供个人研究和资料整理；转载或商用，请先取得原作者授权。
- 不联网的测试：`python3 -m unittest discover tests`。
- 问题和建议提 issue，或写信到 support@dataxapi.com。MIT 许可证。

## English

**Full instructions in English: [README.en.md](README.en.md).** Add `--lang en` for English messages, column names and Markdown labels.

Export a WeChat Official Account's past articles to Markdown files and a CSV index, by account name or `gh_` ID. No QR login, no admin account, no cookies. One Python 3.9+ script with no dependencies; it prints the most a run can cost and calls nothing until you add `--yes`. Add `--stats` for each article's reads, likes, shares, saves and comment count. Use `--all --max-spend 1 --yes` for a resumable archive, or add `--inventory` to read and price the list first. Text and counts already saved are not fetched again. Install as an agent skill with `npx skills add data-x-api/wechat-article-export`, or run the script. Needs a [DataXAPI key](https://dataxapi.com/signin/?ref=gh-wechat-article-export-en) in `DATAXAPI_API_KEY`. Unofficial; public articles only, for personal research.

## 按关键词找到的公众号文章，按号再查能补到什么？

`compare.py` 单独输出核对表，不改 `export.py` 的存档。给一个关键词和一个公众号，用 Python 3.9+ 在仓库目录先算价。无需微信登录，只有加上 `--yes` 才会请求 DataXAPI。

```sh
python3 compare.py 具身智能 --name 36氪 --pages 2 --metrics 2
python3 compare.py 具身智能 --name 36氪 --pages 2 --metrics 2 --out out/check --max-spend 0.06 --yes
python3 compare.py 具身智能 --name 36氪 --pages 2 --metrics 2 --out out/check --max-spend 0.12 --yes
```

2026-12-21 按每次 $0.02 计，按词只查文章 1 页、查号 1 次、账号历史 2 页、取有编号和链接的前两篇的互动数据，最多 $0.12。已有原始编号用 `--id` 替换 `--name` 和名字，省一次查号。默认不取互动，`--search-pages` 指定关键词页数。重名或无唯一精确匹配时停在 `candidates.csv`，核实后用编号另开目录。

| 文件 | 怎么读 |
| --- | --- |
| search.csv / account.csv | 关键词结果和该号历史分别保存。id 是文章编号，text 是摘要，url 是原文，published_at 是发布时间。 |
| both.csv / account_only.csv | 凭 id 比较。后者只表示这几页搜索里没见到。literal_match 为 True 才表示标题或摘要含该连续词串，仍需复核相关性。 |
| unmatched.csv | 该号列表缺编号，单独复核。搜索侧缺编号数量另报，可能影响交集。 |
| metrics.csv | 按 id 和 url 接回阅读、点赞等。views_lower_bound 为 True 表示阅读数只有下界，缺失字段留白。 |

**2026-12-21 Python 实跑。** 上例按词 38 篇，按号 32 + 40 篇，共同编号 0，仅按号 72 篇，其中标题或摘要含原词 0 篇，补了 2 篇互动。不能据此说漏掉 72 篇。第一次 $0.06 后暂停，第二次接着请求 3 次花 $0.06，再跑新增 0 次。公开回执只保留汇总。

## 暂停和续取

先把 [DataXAPI Key](https://dataxapi.com/zh/signin/?ref=gh-wechat-article-export) 放在环境变量 `DATAXAPI_API_KEY`。先不加 `--yes` 预览。确认后运行，按 Ctrl+C 或预算用完都可停止。保持同一账户、输入、页数与 `--out` 目录，按原命令重跑，只调高累计预算。每次请求带单价上限，未确认请求会预留该额度，23 小时内重用同一个请求标识。超时限先查用量。成功页先写入 `.pages.sqlite3`，表格按步骤生成。游标失效时保留原目录，另开目录从头取，排序可能变化。输出目录含原始数据和游标，请保密，同一时间只运行一个进程。表格里长编号按文本导入。

## Offline checks

`python3 -m unittest discover tests` uses synthetic records and a temporary folder. [Sample table](examples/account_only.csv) (synthetic). The live check used in-memory storage and retained only totals. Requests carry `X-Source: gh-wechat-article-export`. See [current prices](https://dataxapi.com/prices.json?ref=gh-wechat-article-export) and [API quickstart](https://dataxapi.com/docs/quickstart/?ref=gh-wechat-article-export).

## 换工具后，怎么知道公众号旧库漏了哪些文章？

把旧清单和新清单放在本机，就能离线核对并算出补全文的最高费用。**核对不用 Key，不联网。** “已有”表示新清单里有这篇文章，可能只有摘要。工具不会检查磁盘上每篇正文是否完整。

**核对网页导出的 CSV。** 用 pipx 安装的，先用 `pipx list` 查看版本。用 1.1.2 及以上版本，直接把[网页导出的表](https://dataxapi.com/zh/tools/wechat-article-export/?ref=gh-wechat-article-export)和同一个号、同一时段的索引放在一起。下面的命令只生成本地报告。

```sh
wechat-article-reconcile web.csv index.csv --out web-check
```

`发布时间（北京）` 和 `Published (Beijing)` 两列按北京时间读，带时区的值按所标时区换算。多列发布时间不一致时会停在对应行，请先核对来源。还在用 1.1.1 时，只在副本里把网页时间列改名为 `published_at`，不要加 `--old-utc`。下例的 `title,url,time` 是样例表头，无需照着重排网页表格。

先用[旧表](examples/old.csv)和[新表](examples/new.csv)试一次。仓库里已附这两个文件，单独下载时放进 `examples/`。也可使用安装包命令 `wechat-article-reconcile`，参数顺序相同。

```sh
python3 reconcile.py examples/old.csv examples/new.csv --out check
```

2026-12-26 离线实跑。样例从公开文章清单移除一条，另加一行重复和一条只剩标题的记录。

```text
report.csv 4 rows
旧库 4 篇（另有重复 1 行），已有 2 篇（标识 2，标题和时间 0），自己看 1 篇。
缺少 1 篇，最多 $0.02。很可能缺 0 篇，另计最多 $0.00（--include-likely）。
本批补取最多 $0.02。清单见 check/report.csv
缺少日期范围，只能按两份清单中的共同文章核对。
本次未调用接口。
```

### 从 WeWe RSS 换过来，旧订阅全是短链怎么办？

用[模拟的单号 RSS](examples/wewe.rss) 对照[带时间的新表](examples/index.csv)。两份样例只供离线演示，不要付费补取。下方是 2026-12-26 实跑输出。

```sh
python3 reconcile.py examples/wewe.rss examples/index.csv --out short-check
```

```text
report.csv 5 rows
旧库 5 篇（另有重复 0 行），已有 3 篇（标识 0，标题和时间 3），自己看 1 篇。
缺少 0 篇，最多 $0.00。很可能缺 1 篇，另计最多 $0.02（--include-likely）。
本批补取最多 $0.00。清单见 short-check/report.csv
本次未调用接口。
```

同在 9 点推送的《本周要闻》和《本周书单》靠标题分别对上。11 点的《新展预告》没有对应文章，列为“很可能缺”。12 点的《读者活动》可能改成了《周末读者活动》，留给你看。

### 旧工具里该导出哪个文件？

每次选同一个号、同一时段。2026-12-26 核对了以下导出代码或公开样例。

| 来源 | 旧清单怎么拿 | 原文链接 |
|---|---|---|
| WeWe RSS | 保存单号 RSS、Atom 或 JSON Feed | [用文章编号生成短链](https://github.com/cooderl/wewe-rss/blob/e751c64294080d83deb1610d2667bed3cfa4b393/apps/server/src/feeds/feeds.service.ts#L200-L217) |
| WeRSS（we-mp-rss） | 导出设置选“Excel列表”，解压取 `articles.csv`。三列“标题、链接、发布时间”按 UTC 读，改名后加 `--old-utc` | [微信读书来源生成短链](https://github.com/rachelos/we-mp-rss/blob/2b02560d58dde74f9ebef301a28239c8a29a1fcb/core/wx/model/weread_mp.py#L354-L365)，[导出保留库中原链接](https://github.com/rachelos/we-mp-rss/blob/2b02560d58dde74f9ebef301a28239c8a29a1fcb/core/exporter.py#L305-L311)。部分记录用采集时间，需核实发布时间 |
| wechatDownload | “导出表格”的 CSV，含 `title,url,time` | [3 份公开 CSV](https://github.com/qiye45/wechatDownload/tree/33adf7186e9fd40c1c43df8615c8bcb3d193f39c/example)共 55 行都是长链 |
| wechat-article-exporter | 导出文章 JSON，取 `微信公众号文章.json`。Excel 表可另存为 UTF-8 CSV | [原样导出](https://github.com/wechat-article/wechat-article-exporter/blob/590710b3d3cb049d0a9d31e264b6d6607b82236b/utils/exporter.ts#L44-L77)，[单篇输入](https://github.com/wechat-article/wechat-article-exporter/blob/590710b3d3cb049d0a9d31e264b6d6607b82236b/pages/dashboard/single.vue#L255-L287)可长可短 |
| Wechat2RSS | 保存[单号订阅](https://wechat2rss.xlab.app/list/all/)的 RSS XML | 本次看到的机器之心、量子位、差评、新智元共 80 条均为长链 |
| 普通 UTF-8 CSV | “标题、链接”或 `title,url`，加公众号和发布时间更好。无时区默认北京时间 | 两种都收 |

新清单优先选单号文件夹，会合并 `index.csv` 和 `inventory.csv`。也可只给一张。短链跨格式核对要用带发布时间的 `index.csv`。`inventory.csv` 可能只列待处理项且没日期。订阅文件只覆盖里面列出的文章，OPML 只有账号。两边日期完全错开会停止。

在 Excel 打开 `short-check/report.csv` 看原因和行号（从 1 起，不含表头）。长链按 `__biz + mid + idx` 匹配，短链按相同短码匹配。跨长短链只认**同号、两边各只有一篇同标题、时间相差不超过 60 秒**。标题只还原网页转义并去首尾空白。撞名、时间不明或附近有可能改名的文章都归“自己看”。

新表没号名时，用共同文章标识或至少两组唯一的标题和时间推断同号。仍无法判断时，自己确认是同一号后可加 `--same-account`，不能覆盖相互冲突的号名或编号。

为什么用 60 秒？新表只记到分钟。将上述 135 行的原时间转成分钟，最大差 59 秒。用模拟短链替代旧链接，按真实标题和时间对照，129 行匹配、错配 0 行，6 行重名留待核对。样本有重叠，未测独立导出时的时间偏差。

### 怎么补正文，最多花多少？

换成自己的路径，先看报告。“缺少”只补完整长链。“很可能缺”指旧短链落在新表时段内，找不到同标题，也没有时间相近、尚未匹配的疑似改名文章。**默认不补短链。** 确认愿意一起补才加 `--include-likely`。下面示例只允许累计花 $0.02。第二行需要设置 [DataXAPI Key](https://dataxapi.com/zh/signin/?ref=gh-wechat-article-export) 到 `DATAXAPI_API_KEY`。

```sh
python3 reconcile.py old.rss export/我的公众号 --out migration
python3 reconcile.py old.rss export/我的公众号 --out migration --include-likely --max-spend 0.02 --yes
```

按 2026-12-26 [公开价目](https://dataxapi.com/prices.json?ref=gh-wechat-article-export)每篇最高 $0.02，不重新查号或翻页。整批超预算或单价上涨就停止。短链取回后再比标题和时间，不符或缺字段会记入 `migration/filled/mismatch.csv`，不写入正文库。核对发生在请求之后，仍要计入预算。

查看 `migration/filled/index.csv` 的全文状态和同目录 Markdown。原表不变。保留同一账户、输入、输出目录和隐藏的 `.pages.sqlite3`，一次只跑一个进程。中断后原命令重跑，已处理的不重取。超过 23 小时仍未确认的请求先查用量。请妥善保管输出目录。
