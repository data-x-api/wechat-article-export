"""不联网的测试：python3 -m unittest discover tests"""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import export  # noqa: E402


class ExportTest(unittest.TestCase):
    def test_file_names_do_not_collide(self):
        taken: set[str] = set()
        first = export.file_name("标题/有:斜杠", "2026-11-27 08:03", taken)
        second = export.file_name("标题/有:斜杠", "2026-11-27 08:03", taken)
        self.assertEqual(first, "2026-11-27_标题 有 斜杠.md")
        self.assertEqual(second, "2026-11-27_标题 有 斜杠_2.md")

    def test_markdown_has_source_and_body(self):
        text = export.markdown({"title": "T", "published_at": "2026-11-27T00:03:00Z", "url": "https://mp.weixin.qq.com/s/x"}, "36氪", "正文")
        self.assertIn("2026-11-27 08:03（北京时间）", text)
        self.assertIn("https://mp.weixin.qq.com/s/x", text)
        self.assertIn("正文", text)

    def test_env_file_does_not_override_the_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text("# 注释\nWAE_TEST_A='from-file'\nWAE_TEST_B=from-file\n", encoding="utf-8")
            os.environ["WAE_TEST_B"] = "already"
            export.load_env(path)
            self.assertEqual(os.environ["WAE_TEST_A"], "from-file")
            self.assertEqual(os.environ["WAE_TEST_B"], "already")

    def test_an_interrupted_run_does_not_pay_again_for_what_it_saved(self):
        class Fake:
            def __init__(self, stop=None):
                self.full, self.stop = 0, stop

            def call(self, capability, **params):
                if capability == "wechat_mp.accounts.articles.list":
                    return {"data": {"items": [{"id": str(n), "title": f"第 {n} 篇", "url": f"https://mp.weixin.qq.com/s/{n}", "published_at": "2026-11-27T00:03:00Z"} for n in range(5)]}, "page": {}}
                if self.full == self.stop:
                    raise KeyboardInterrupt
                self.full += 1
                return {"data": {"item": {"text": "正文"}}}

        with tempfile.TemporaryDirectory() as folder:
            first, second = Fake(stop=3), Fake()
            with self.assertRaises(KeyboardInterrupt):
                export.export(first, "gh_test", 1, 5, True, Path(folder))
            export.export(second, "gh_test", 1, 5, True, Path(folder))
            self.assertEqual((first.full, second.full), (3, 2))
            self.assertEqual(len(list((Path(folder) / "gh_test").glob("*.md"))), 5)
            self.assertFalse((Path(folder) / "gh_test" / "index.csv.tmp").exists())

    def test_an_article_without_text_is_paid_for_once_and_a_failed_one_is_tried_again(self):
        class Fake:
            def __init__(self, fail=False):
                self.asked, self.fail = [], fail

            def call(self, capability, **params):
                if capability == "wechat_mp.accounts.articles.list":
                    return {"data": {"items": [{"id": n, "title": n, "url": n, "published_at": "2026-11-27T00:03:00Z"} for n in ("text", "pictures", "fails")]}, "page": {}}
                self.asked.append(params["url"])
                if params["url"] == "fails" and self.fail:
                    raise export.ApiError("没取到")
                return {"data": {"item": {"text": "" if params["url"] == "pictures" else "正文"}}}

        with tempfile.TemporaryDirectory() as folder:
            first, second, third = Fake(fail=True), Fake(), Fake()
            for api in (first, second, third):
                export.export(api, "gh_test", 1, 3, True, Path(folder))
            self.assertEqual((first.asked, second.asked, third.asked), (["text", "pictures", "fails"], ["fails"], []))

    def test_stats_are_added_to_an_old_export_without_paying_for_its_text_again(self):
        class Fake:
            def __init__(self):
                self.asked = []

            def call(self, capability, **params):
                if capability == "wechat_mp.accounts.articles.list":
                    return {"data": {"items": [{"id": n, "title": n, "url": n, "published_at": "2026-11-27T00:03:00Z"} for n in ("small", "big", "gone")]}, "page": {}}
                self.asked.append((capability.rsplit(".", 1)[1], params["url"]))
                if params["url"] == "gone":
                    raise export.ApiError("文章已删除", gone=True)
                if capability == "wechat_mp.articles.get":
                    return {"data": {"item": {"text": "正文"}}}
                if params["url"] == "big":
                    return {"data": {"item": {"metrics": {"views": 100001, "likes": 9}, "approximate": [{"field": "metrics.views", "kind": "lower_bound"}]}}}
                return {"data": {"item": {"metrics": {"views": 0, "likes": 3, "shares": None, "comments": 1}}}}

        with tempfile.TemporaryDirectory() as folder:
            index = Path(folder) / "gh_test" / "index.csv"
            first, second, third = Fake(), Fake(), Fake()
            export.export(first, "gh_test", 1, 3, True, Path(folder))
            self.assertEqual(index.read_text(encoding="utf-8-sig").splitlines()[0], ",".join(export.COLUMNS))
            article = (Path(folder) / "gh_test" / "2026-11-27_small.md").read_text(encoding="utf-8")
            export.export(second, "gh_test", 1, 3, True, Path(folder), True)
            export.export(third, "gh_test", 1, 3, True, Path(folder), True)
            self.assertEqual(first.asked, [("get", "small"), ("get", "big"), ("get", "gone")])
            self.assertEqual(second.asked, [("metrics", "small"), ("metrics", "big")])
            self.assertEqual(third.asked, [])
            self.assertEqual((Path(folder) / "gh_test" / "2026-11-27_small.md").read_text(encoding="utf-8"), article)
            with index.open(encoding="utf-8-sig", newline="") as saved:
                rows = {row["编号"]: row for row in export.csv.DictReader(saved)}
            self.assertEqual(list(rows["small"])[:7], export.COLUMNS)
            self.assertEqual([rows["small"][n] for n in export.STATS], ["0", "3", "", "", "1"])
            self.assertEqual((rows["big"]["阅读"], rows["big"]["全文"], rows["gone"]["全文"], rows["gone"]["阅读"]), ("10万+", "有", "已删除", ""))

    def test_an_answer_that_says_gone_and_charges_is_counted(self):
        body = io.BytesIO(b'{"code": "not_found", "charged": true, "amount": "0.02", "message_zh": "gone"}')
        api = export.Api("key")
        with mock.patch.object(export, "urlopen", side_effect=export.HTTPError("u", 404, "", {}, body)):
            with self.assertRaises(export.ApiError) as raised:
                api.call("wechat_mp.articles.get", url="x")
        self.assertTrue(raised.exception.gone)
        self.assertEqual((str(api.charged), api.calls), ("0.02", 1))

    def test_stats_are_in_the_most_a_run_can_cost(self):
        env = {k: v for k, v in os.environ.items() if k != "DATAXAPI_API_KEY"}
        run = subprocess.run([sys.executable, str(ROOT / "export.py"), "gh_x", "--limit", "5", "--full-text", "--stats"], capture_output=True, text=True, env=env)
        self.assertIn("最多花 $0.22", run.stdout)

    def test_without_yes_nothing_is_called(self):
        env = {k: v for k, v in os.environ.items() if k != "DATAXAPI_API_KEY"}
        run = subprocess.run([sys.executable, str(ROOT / "export.py"), "36氪", "--limit", "5", "--full-text"], capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 0)
        self.assertIn("最多花 $0.14", run.stdout)
        self.assertIn("没有调用任何接口", run.stdout)


if __name__ == "__main__":
    unittest.main()
