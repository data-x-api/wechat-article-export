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

## 什么时候用 / 产出什么

| 什么时候用 | 产出什么 |
|---|---|
| 要把一个号最近的文章存下来做资料库、喂给 AI 读 | 每篇一个 Markdown（标题、发布时间、原文链接、全文）+ `index.csv` 目录 |
| 盯几个同行号，看他们最近都写了什么 | 几个号各一个文件夹，`index.csv` 按发布时间排好，Excel 直接筛 |
| 看每篇有多少阅读、点赞、分享、收藏、评论，找出哪些文章受欢迎 | 加 `--stats`，`index.csv` 里多出这些数字和取数时间，Excel 直接排序 |
| 只要标题和链接，不要全文 | 不加 `--full-text`，每页 20 篇只花 $0.02 |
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

每篇 Markdown 开头是标题、公众号、发布时间和原文链接，下面是正文。不加 `--full-text` 时只有摘要。

“全文”一列：`有`；`无`（没要全文，或这次没取到，加 `--full-text` 重跑会再试）；`没有文字`（文章只有图片等，没有文字）；`已删除`。后两种重跑不会再取。

加 `--stats` 后，表格末尾多出阅读、点赞、分享、收藏、评论数和数据时间。数字是“数据时间”那一刻的。超过 10 万时平台只给“10万+”；平台没给的留空，不写成 0。已经有数据的重跑不会更新，想要新的数字，换一个 `--out` 目录再导出。

## 花多少钱

每次调用 $0.02，没查成不扣费。

| 做什么 | 调用次数 |
|---|---|
| 公众号名字换成编号（直接给 `gh_` 编号就省了） | 每个号 1 次 |
| 文章列表 | 每页 1 次 |
| 全文（`--full-text`） | 每篇 1 次 |
| 阅读数据（`--stats`） | 每篇 1 次 |

例：一个号导出 5 篇全文，$0.02 + $0.02 + 5 × $0.02 = **$0.14**。再加 `--stats`，多 5 × $0.02，一共 **$0.24**。跑之前会先打印最多花多少，加 `--yes` 才调用。

**重跑不重复花钱：** 已经取到的全文和阅读数据不会再取。每取到一样就记一次，中途断了接着跑就行；断的那一刻正在取的那一次可能要重取，文章列表每次都要重新取。

翻很多页时花的主要是列表的钱，一个号要读多少页差别很大，见[真实读完一批号要花多少](https://dataxapi.com/zh/answers/export-wechat-history-articles/?ref=gh-wechat-article-export)。

## 一次真实运行

2026-11-29（北京时间）。先导出 1 篇，再加上阅读数据导出 2 篇，最后原样重跑：

```text
$ python3 export.py gh_240fbf8b33e4 --limit 1 --full-text --yes
最多花 $0.04：1 个号，每个最多 1 页、1 篇全文，每次调用 $0.02；没查成不扣费
gh_240fbf8b33e4：新存或补全 1 篇，已有不重取 0 篇 → export/gh_240fbf8b33e4/
调用 2 次，其中没取到 0 次，实际扣费 $0.0400

$ python3 export.py gh_240fbf8b33e4 --limit 2 --full-text --stats --yes     # 第 1 篇只补阅读数据，不再取全文
最多花 $0.10：1 个号，每个最多 1 页、2 篇全文、2 篇的阅读数据，每次调用 $0.02；没查成不扣费
gh_240fbf8b33e4：新存或补全 2 篇，已有不重取 0 篇 → export/gh_240fbf8b33e4/
调用 4 次，其中没取到 0 次，实际扣费 $0.0800

$ python3 export.py gh_240fbf8b33e4 --limit 2 --full-text --stats --yes     # 再跑一遍：只取列表
最多花 $0.10：1 个号，每个最多 1 页、2 篇全文、2 篇的阅读数据，每次调用 $0.02；没查成不扣费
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
| `--pages N` | 1 | 每个号最多翻几页，从最新的开始 |
| `--limit N` | 页数 × 20 | 每个号最多导出几篇，这也是“最多花多少”的封顶 |
| `--full-text` | 关 | 每篇多调一次取全文 |
| `--stats` | 关 | 每篇多调一次，取阅读、点赞、分享、收藏、评论数 |
| `--lang en` | `zh` | 提示、表头和 Markdown 里的标签换成英文，文章内容不翻译。已有的中文导出可以直接换成英文，取过的不再取 |
| `--out DIR` | `export` | 导出目录 |
| `--yes` | 关 | 确认花费，真正运行 |

## 想让 AI 帮你读一批号

把下面这段发给 Claude Code、Codex 或 Cursor：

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

Export a WeChat Official Account's past articles to Markdown files and a CSV index, by account name or `gh_` ID. No QR login, no admin account, no cookies. One Python 3.9+ script with no dependencies; it prints the most a run can cost and calls nothing until you add `--yes`. Add `--stats` for each article's reads, likes, shares, saves and comment count. Each call is $0.02. A call that could not be completed is free. Text and counts already saved are not fetched again. Install as an agent skill with `npx skills add data-x-api/wechat-article-export`, or run the script. Needs a [DataXAPI key](https://dataxapi.com/signin/?ref=gh-wechat-article-export-en) in `DATAXAPI_API_KEY`. Unofficial; public articles only, for personal research.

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
