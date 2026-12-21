"""Synthetic offline replay. No requests to the network."""
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare as task


def page(*items, cursor=None):
    return {"data": {"items": items}, "page": {"has_more": bool(cursor), "next_cursor": cursor}}


class Task(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.sent = []
        self.log = io.StringIO()
        self.args = ['例', '--name', '样本', '--metrics', '1']
        self.answers = [
            page({"id": "1"}), page({"name": "样本", "id": "gh_test"}),
            page({"id": "1", "url": "https://example.org/1"}, cursor="next"),
            page({"id": "1"}, {"id": "2", "title": "示例"}, {"title": "=1+1"}),
            {"data": {"item": {"id": "1", "metrics": {"likes": 0}}}},
        ]

    def request(self, req, timeout):
        self.assertEqual(req.get_header("X-source"), task.SOURCE)
        self.assertTrue(req.get_header("Idempotency-key"))
        self.sent.append(req)
        body = self.answers.pop(0)
        if isinstance(body, BaseException):
            raise body
        body["meta"] = {"billing": {"amount": req.get_header("X-max-price")}}
        return io.BytesIO(json.dumps(body).encode())

    def execute(self, *extra):
        with patch.object(task, "urlopen", self.request), patch.object(task.time, "sleep"), \
                patch.dict(os.environ, {"DATAXAPI_API_KEY": "synthetic-secret"}), \
                redirect_stdout(self.log), redirect_stderr(self.log):
            return task.main(self.args + ["--out", str(self.out), *extra])

    def rows(self, name):
        with (self.out / (name + ".csv")).open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def test_resume(self):
        self.assertEqual(self.execute(), 0)
        self.assertFalse(self.sent)
        self.assertEqual(self.execute("--yes", "--max-spend", "0.02"), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.execute("--yes"), 0, self.log.getvalue())
        self.assertEqual(self.execute("--yes"), 0)
        self.assertFalse(self.answers)
        self.assertNotIn("synthetic-secret", self.log.getvalue())
        self.assertNotIn(b"synthetic-secret", (self.out / ".pages.sqlite3").read_bytes())
        self.assertEqual(len(self.rows("both")), 1)
        self.assertEqual(self.rows("account_only")[0]["literal_match"], "True")
        self.assertEqual(self.rows("unmatched")[0]["title"], "'=1+1")
        self.assertEqual(self.rows("metrics")[0]["likes"], "0")
        self.assertIn("cursor=next", self.sent[3].full_url)

    def test_ambiguous_name_never_selects_first(self):
        self.answers[1] = page({"name": "样本", "id": "one"}, {"name": "样本", "id": "two"})
        self.assertEqual(self.execute("--yes"), 1)
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(len(self.rows("candidates")), 2)

    def test_unconfirmed_request_reuses_token(self):
        self.answers.insert(1, KeyboardInterrupt())
        self.assertEqual(self.execute("--yes"), 1)
        self.assertEqual(self.execute("--yes"), 0)
        self.assertEqual(self.sent[1].get_header("Idempotency-key"), self.sent[2].get_header("Idempotency-key"))

    def test_short_duplicate_and_expired_cursor(self):
        endpoint = next(iter(task.PRICES))
        journal = task.Journal(self.out, ["test"], Decimal("1"))
        self.addCleanup(journal.db.close)
        client = task.Client(journal, "synthetic-secret")
        with patch.object(client, "call", side_effect=[page({"id": "1"}, cursor="c"),
                                                      page({"id": "1"}, cursor="d"), page()]):
            self.assertEqual(list(client.pages(endpoint, 3)), [{"id": "1"}])
        with patch.object(client, "call", side_effect=[page(cursor="expired"), task.Stop("expired")]):
            with self.assertRaises(task.Stop):
                list(client.pages(endpoint, 2))
        with self.assertRaises(task.Stop):
            task.Journal(self.out, ["changed"], Decimal("1"))
