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

先用[旧表](examples/old.csv)和[新表](examples/new.csv)试一次。仓库里已附这两个文件，单独下载时放进 `examples/`。也可使用安装包命令 `wechat-article-reconcile`，参数顺序相同。

```sh
python3 reconcile.py examples/old.csv examples/new.csv --out check
```

2026-12-26 离线实跑。样例从公开文章清单移除一条，另加一行重复和一条只剩标题的记录。

```text
report.csv 4 rows
旧库 4 篇（另有重复 1 行），新库已有 2 篇，缺少 1 篇，自己看 1 篇。
本批补取最多 $0.02。清单见 check/report.csv
缺少日期范围，只能按两份清单中的共同文章核对。
本次未调用接口。
```

### 旧工具里该导出哪个文件？

以下按 2026-12-26 可见的导出代码或公开样例核对。一轮选同一个号、同一时段。用已有的文件即可。

| 来源 | 旧清单怎么拿 |
|---|---|
| WeRSS（we-mp-rss） | 文章导出设置选“Excel列表”，解压取 `articles.csv`。三列“标题、链接、发布时间”的这个文件按 UTC 读，改名后加 `--old-utc`。 |
| wechatDownload | 用“导出表格”保存的 CSV，支持公开样例的 `title,url,time` 列。 |
| wechat-article-exporter | 导出文章时选 JSON，取 `微信公众号文章.json` 文章数组。Excel 表可另存为 UTF-8 CSV。 |
| WeWe RSS / Wechat2RSS | 保存单号订阅的原始文件。前者支持 RSS、Atom、JSON Feed，后者支持 RSS XML。只核文件中列出的文章，OPML 只有订阅列表。 |
| 普通 UTF-8 CSV | 提供“标题、链接”或 `title,url`，尽量加“发布时间”或 `published_at`。无时区默认北京时间。 |

新清单优先用导出目录下的单号文件夹。会合并 `index.csv` 和 `inventory.csv`，也可直接给其中一张。`inventory.csv` 可能只列待处理项，且没有日期。没有可比日期时，至少要有同一公众号的共同文章才判缺。两边有日期却完全错开时会停止。

在 Excel 打开 `check/report.csv`。每行列出类别、原因和来源记录序号（从 1 起，不含表头）。长链按 `__biz + mid + idx` 认文章，忽略分享参数。短链只能与相同短链直接匹配。只有标题、工具内部编号、长短链混用或信息冲突时看“自己看”，同号同名同时间也不猜。没有链接时可提供公众号、发布时间和标题三列，target 列最多提示 5 条同名候选。新表有无法辨认的链接时会保守处理。清单里的差异不代表公众号历史上所有漏文。

### 怎么只补明确缺少的正文？

把下方路径换成自己的。先核对，检查表里的“缺少”行，取得 [DataXAPI Key](https://dataxapi.com/zh/signin/?ref=gh-wechat-article-export) 并设置 `DATAXAPI_API_KEY`。仅在同意金额后运行第二行。示例累计上限 $0.02，只够 1 篇。

```sh
python3 reconcile.py articles.csv export/我的公众号 --out migration
python3 reconcile.py articles.csv export/我的公众号 --out migration --max-spend 0.02 --yes
```

只用完整长链取正文，不重新查号或翻页。按 2026-12-26 [公开价目](https://dataxapi.com/prices.json?ref=gh-wechat-article-export)每篇上限 $0.02。整批超预算或单价上涨就停止。结果另存到 `migration/filled/`，查看 Markdown 和 `index.csv` 的“全文”列。旧表、新表保持原样，核对表比较的始终是原始输入。

保留同一账户、输入、输出目录和隐藏的 `.pages.sqlite3`，一次只跑一个进程。中断后原命令重跑，已处理的不再花钱。超过 23 小时仍未确认的请求请先查用量。换目录会丢失续跑依据。请妥善保管输出目录。
