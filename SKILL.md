---
name: wechat-article-export
description: 公众号历史文章批量导出：给公众号名字或 gh_ 编号，把最近的文章导出成 Markdown 全文和 CSV 目录，不用扫码、不用公众号后台、不用 Cookie。用户说“导出公众号文章”“下载某个公众号的历史文章”“把这几个号最近 20 篇存下来”“公众号文章转 Markdown”“备份公众号”时用。Export a WeChat Official Account's past articles to Markdown and CSV.
---

# 公众号历史文章批量导出

## 什么时候用

- 要把一个或几个公众号最近的文章存成文件：做资料库、喂给 AI 读、写竞品分析、备份自己的号。
- 只要标题和链接（不要全文）也用它，去掉 `--full-text` 更便宜。
- 不用于：私信、朋友圈、没公开发布的草稿；要实时盯新文章用 RSS（data-x-api/wechat-rss）。

## 用哪个接口

脚本 `export.py` 只调这三个，都是每次 $0.02，失败不扣费：

| 步骤 | 接口 | 次数 |
|---|---|---|
| 公众号名字换成 gh_ 编号（给了编号就跳过） | `wechat.accounts.search` | 每个号 1 次 |
| 文章列表 | `wechat_mp.accounts.articles.list` | 每页 1 次（约 20 篇一页） |
| 全文 | `wechat_mp.articles.get` | 每篇 1 次 |

## 步骤

1. 确认 Key：环境变量 `DATAXAPI_API_KEY`，或脚本旁边的 `.env`（从 `.env.example` 复制）。没有就让用户到 https://dataxapi.com/zh/signin/?ref=gh-wechat-article-export 注册（可免费试用），不要替用户编 Key。
2. 先不加 `--yes` 跑一遍，拿到“最多花多少”，原样告诉用户，等用户同意：
   `python3 export.py 号A 号B --pages 1 --limit 20 --full-text`
3. 用户同意后加 `--yes` 真跑。名字对不上时脚本会列出相近的号和编号：把列表给用户选，不要自己猜。
4. 中途断了直接重跑同一条命令：已经有全文的文章不会再取，不重复花钱。
5. 读 `export/<号>/index.csv` 和 Markdown，按下面的格式报告。

## 报告格式（固定）

```text
导出完成：<号名>（<gh_ 编号>），新存 <N> 篇、已有 <M> 篇，目录 export/<号名>/
时间范围：<最早发布时间> ～ <最新发布时间>（北京时间）
实际扣费：$<金额>（调用 <次数> 次，失败 <次数> 次不扣费）

| 发布时间 | 标题 | 全文 |
|---|---|---|
| 2026-11-27 08:03 | …… | 有 |

没取到的：<标题和原因；没有就写“无”>
```

用户要分析内容时，在表格后面另起一节写分析，不要混进表格。

## 注意

- 只取公开发布的文章；导出的内容供个人研究和资料整理，转载或商用请先取得原作者授权。
- 价格以 https://dataxapi.com/prices.json 为准。
