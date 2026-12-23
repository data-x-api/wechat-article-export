"""Offline end-to-end tests for the cumulative archive."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import export as app


def page(*keys, cursor=None):
    items = [{"id": key, "title": key, "url": "https://example.org/" + key,
              "published_at": "2026-12-21T08:00:00Z", "text": "摘要"} for key in keys]
    return {"data": {"items": items}, "page": {"has_more": bool(cursor), "next_cursor": cursor}}


def article(text="正文"):
    return {"data": {"item": {"text": "plain", "ext": {"markdown": text}}}}


def error(code, charged=False):
    body = {"code": code, "charged": charged, "amount": "0.02" if charged else "0"}
    return app.HTTPError("u", 404, "", {}, io.BytesIO(json.dumps(body).encode()))


class Archive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.folder = self.out / "媒体"
        self.sent = []
        self.log = io.StringIO()
        self.answers = [{"data": {"items": [{"id": "gh_demo", "name": "媒体", "ext": {"original_articles": 15}}]}}]

    def request(self, req, timeout):
        if "/catalog/" in req.full_url:
            entries = [{"id": endpoint, "pricing": {"max_charge": "0.02"}}
                       for endpoint in (app.HISTORY, app.SEARCH, app.ARTICLE, app.METRICS)]
            return io.BytesIO(json.dumps({"data": {"capabilities": entries}}).encode())
        self.sent.append(req)
        self.assertEqual(req.get_header("X-source"), app.SOURCE)
        self.assertEqual(req.get_header("X-max-price"), "0.02")
        self.assertTrue(req.get_header("Idempotency-key"))
        reply = self.answers.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        reply.setdefault("meta", {"billing": {"amount": "0.02"}})
        return io.BytesIO(json.dumps(reply).encode())

    def execute(self, limit, *options):
        args = ["export.py", "媒体", "--all", "--yes", "--out", str(self.out), "--max-spend", limit, *options]
        with patch.object(app, "urlopen", self.request), patch.object(app.time, "sleep"), \
                patch.dict("os.environ", {"DATAXAPI_API_KEY": "synthetic-only"}), patch.object(sys, "argv", args), \
                redirect_stdout(self.log), redirect_stderr(self.log):
            return app.main()

    def rows(self):
        return app.read_index(self.folder / "index.csv")

    def test_budget_interrupt_and_incremental_after_full_walk(self):
        self.answers += [page("2", "1", cursor="b"), article(), KeyboardInterrupt(), article(),
                         page("1", "0"), article(), page("3", "2", cursor="c"), article(), page("3", cursor="d")]
        self.assertEqual(self.execute(".06"), 1)
        self.assertEqual(len(self.sent), 3)
        self.assertIn("已知待处理 1 篇", self.log.getvalue())
        self.assertEqual(self.execute(".06"), 1)
        self.assertEqual(len(self.sent), 3)
        self.assertEqual(self.execute(".20"), 1)
        self.assertEqual(set(self.rows()), {"2"})
        self.assertEqual(self.execute(".20"), 0)
        self.assertEqual(self.sent[3].get_header("Idempotency-key"), self.sent[4].get_header("Idempotency-key"))
        self.assertEqual(set(self.rows()), {"2", "1", "0"})
        self.assertEqual(self.execute(".20"), 0)
        self.assertEqual(self.execute(".20"), 0)
        self.assertEqual(len(self.sent), 10)
        self.assertEqual(set(self.rows()), {"3", "2", "1", "0"})
        self.assertNotIn(b"synthetic-only", (self.folder / ".pages.sqlite3").read_bytes())

    def test_inventory_reused_and_stats_only_paid_once(self):
        self.answers += [page("a", cursor="b"), page("b"), article(), {"data": {"item": {"metrics": {"views": 9}}}},
                         error("not_found", True), page("a", "b")]
        self.assertEqual(self.execute(".08", "--inventory", "--stats"), 0)
        self.assertIn("最多 $0.14", self.log.getvalue())
        self.assertEqual(len(self.sent), 3)
        self.assertFalse(list(self.folder.glob("*.md")))
        self.assertEqual(self.execute(".08", "--stats"), 1)
        self.assertEqual(self.rows()["a"]["全文"], "有")
        self.assertEqual(self.execute(".14", "--stats"), 0)
        self.assertEqual(self.rows()["b"]["全文"], "已删除")
        self.assertEqual(self.rows()["a"]["阅读"], "9")
        self.assertEqual(self.execute(".14", "--stats"), 0)
        self.assertEqual(len(self.sent), 7)

    def test_images_code_tables_and_deleted(self):
        markdown = "![](https://example.org/img)\n\n```py\nx = 1\n```\n\n|A|B|\n|---|---|\n|1|2|"
        self.answers += [page("图文", "已删"), article(markdown), error("not_found", True), page("图文", "已删")]
        self.assertEqual(self.execute(".08"), 0)
        self.assertIn(markdown, (self.folder / self.rows()["图文"]["文件"]).read_text())
        self.assertEqual(self.execute(".10"), 0)
        self.assertEqual(len(self.sent), 5)
        self.assertEqual(self.rows()["已删"]["全文"], "已删除")
        self.assertIn("| --- | --- |", app.article_body({"text": "A\tB\n1\t2"}))
        self.assertIn("```", app.article_body({"text": "def run():\n    pass"}))

    def test_expired_cursor_keeps_saved_articles(self):
        self.answers += [page("a", cursor="expired"), article(), error("cursor_expired"),
                         page("a", "b"), article()]
        self.assertEqual(self.execute(".10"), 1)
        self.assertEqual(self.execute(".10"), 0)
        self.assertEqual(len(self.sent), 6)
        self.assertEqual(set(self.rows()), {"a", "b"})

    def test_unknown_error_is_not_a_deleted_article(self):
        self.answers += [page("a"), error("temporary"), article()]
        self.assertEqual(self.execute(".06"), 1)
        self.assertNotIn("a", self.rows())
        self.assertEqual(self.execute(".06"), 0)
        self.assertEqual(self.rows()["a"]["全文"], "有")

    def test_meta_replayed_keeps_initial_hold(self):
        replay = article()
        replay["meta"] = {"replayed": True, "billing": {"amount": "0"}}
        self.answers += [page("a", "b"), KeyboardInterrupt(), replay]
        self.assertEqual(self.execute(".06"), 1)
        self.assertEqual(self.execute(".06"), 1)
        self.assertEqual(len(self.sent), 4)
        self.assertEqual(set(self.rows()), {"a"})
