"""不联网的测试：python3 -m unittest discover tests"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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

    def test_without_yes_nothing_is_called(self):
        env = {k: v for k, v in os.environ.items() if k != "DATAXAPI_API_KEY"}
        run = subprocess.run([sys.executable, str(ROOT / "export.py"), "36氪", "--limit", "5", "--full-text"], capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 0)
        self.assertIn("最多花 $0.14", run.stdout)
        self.assertIn("没有调用任何接口", run.stdout)


if __name__ == "__main__":
    unittest.main()
