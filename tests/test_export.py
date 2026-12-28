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

    def run_main(self, *arguments, balance="0.10", yes=True):
        """用假接口跑一遍命令：返回退出码、说了什么、取了几篇全文。"""
        texts = []

        class Fake(export.Api):
            def call(self, capability, **params):
                self.calls += 1
                self.charged += export.PRICE
                if capability == export.SEARCH:
                    return {"data": {"items": [{"id": "gh_test", "name": params["query"]}]}}
                if capability == export.ARTICLE:
                    texts.append(params["url"])
                    return {"data": {"item": {"text": "正文"}}}
                return {"data": {"items": [{"id": str(n), "title": f"第 {n} 篇", "url": f"https://mp.weixin.qq.com/s/{n}", "published_at": "2026-11-27T00:03:00Z"} for n in range(10)]}, "page": {}}

        money = None if balance is None else export.Decimal(balance)
        said = io.StringIO()
        with mock.patch.object(export, "Api", Fake), mock.patch.object(export, "balance_of", return_value=money), \
                mock.patch.dict(os.environ, {"DATAXAPI_API_KEY": "dx_test"}), mock.patch("sys.stdout", said), \
                mock.patch.object(sys, "argv", ["export.py", *arguments, *(["--yes"] if yes else [])]):
            code = export.main()
        return code, said.getvalue(), len(texts)

    def test_the_trial_credit_finishes_a_smaller_export_and_the_rest_follows(self):
        with tempfile.TemporaryDirectory() as folder:
            command = ("某个号", "--limit", "5", "--full-text", "--out", folder)
            code, said, texts = self.run_main(*command, balance="0.10")
            self.assertEqual((code, texts), (0, 3))
            self.assertIn("余额 $0.10 不够取全，这次先取每个号最新的 3 篇", said)
            self.assertIn("充值后再跑同一条命令", said)
            self.assertIn("实际扣费 $0.1000", said)
            code, said, texts = self.run_main(*command, balance="5")
            self.assertEqual((code, texts), (0, 2))
            self.assertNotIn("不够取全", said)

    def test_the_quote_without_a_key_says_what_the_trial_credit_gets(self):
        self.assertIn("注册送的 $0.10 不够取全，会先取每个号最新的 3 篇", self.run_main("某个号", "--limit", "5", "--full-text", yes=False)[1])
        self.assertNotIn("注册送的", self.run_main("某个号", "--limit", "3", "--full-text", yes=False)[1])

    def test_an_unknown_or_empty_balance_changes_nothing(self):
        for balance in (None, "0"):
            with tempfile.TemporaryDirectory() as folder:
                code, said, texts = self.run_main("gh_test", "--limit", "5", "--full-text", "--out", folder, balance=balance)
                self.assertEqual((code, texts), (0, 5))
                self.assertNotIn("不够取全", said)

    def test_how_much_fits(self):
        self.assertEqual(export.within(export.Decimal("1"), ["gh_a"], 5, 100, 1), (5, 45))
        self.assertEqual(export.within(export.Decimal("0.10"), ["gh_a"], 5, 100, 1), (1, 4))
        self.assertIsNone(export.within(export.Decimal("0.05"), ["号"], 1, 5, 1))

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

    def test_changing_the_language_pays_for_nothing_again_and_changes_back(self):
        class Fake:
            def __init__(self):
                self.asked = []

            def call(self, capability, **params):
                if capability == "wechat_mp.accounts.articles.list":
                    return {"data": {"items": [{"id": n, "title": n, "url": n, "published_at": "2026-11-27T00:03:00Z"} for n in ("text", "pictures", "gone", "big", "lost")]}, "page": {}}
                self.asked.append((capability.rsplit(".", 1)[1], params["url"]))
                if params["url"] == "gone" or (params["url"] == "lost" and capability == "wechat_mp.articles.metrics"):
                    raise export.ApiError("gone", gone=True)
                if capability == "wechat_mp.articles.get":
                    return {"data": {"item": {"text": "" if params["url"] == "pictures" else "正文"}}}
                if params["url"] == "big":
                    return {"data": {"item": {"metrics": {"views": 100001}, "approximate": [{"field": "metrics.views", "kind": "lower_bound"}]}}}
                return {"data": {"item": {"metrics": {"views": 5}}}}

        with tempfile.TemporaryDirectory() as folder:
            index, files = Path(folder) / "gh_test" / "index.csv", lambda: sorted(p.name for p in (Path(folder) / "gh_test").iterdir())
            first, english, back = Fake(), Fake(), Fake()
            export.export(first, "gh_test", 1, 5, True, Path(folder), True)
            chinese, names = index.read_text(encoding="utf-8-sig"), files()
            with mock.patch.object(export, "LANG", "en"):
                export.export(english, "gh_test", 1, 5, True, Path(folder), True)
                with index.open(encoding="utf-8-sig", newline="") as saved:
                    rows = {row["ID"]: row for row in export.csv.DictReader(saved)}
            self.assertEqual(index.read_text(encoding="utf-8-sig").splitlines()[0], ",".join(export.ENGLISH_COLUMNS.values()))
            self.assertEqual([rows[n]["Full text"] for n in ("text", "pictures", "gone")], ["yes", "no text", "deleted"])
            self.assertEqual(rows["big"]["Reads"], "100000+")
            self.assertTrue(rows["lost"]["Counted at (Beijing time)"].endswith(" not found"))
            self.assertNotRegex(index.read_text(encoding="utf-8-sig"), "[\u4e00-\u9fff]")
            export.export(back, "gh_test", 1, 5, True, Path(folder), True)
            self.assertEqual(index.read_text(encoding="utf-8-sig"), chinese)
            self.assertEqual((len(first.asked), english.asked, back.asked, files()), (9, [], [], names))

    def test_english_calls_carry_their_own_source_and_english_errors(self):
        sent = []

        def answer(request, timeout):
            sent.append(request.get_header("X-source"))
            raise export.HTTPError("u", 404, "", {}, io.BytesIO(b'{"code": "unknown", "charged": false, "message": "in English", "message_zh": "zh"}'))

        for lang, label, message in (("zh", "gh-wechat-article-export", "zh"), ("en", "gh-wechat-article-export-en", "in English")):
            with mock.patch.object(export, "LANG", lang), mock.patch.object(export, "urlopen", answer):
                with self.assertRaises(export.ApiError) as raised:
                    export.Api("key").call("wechat_mp.articles.get", url="x")
            self.assertEqual((sent[-1], str(raised.exception)), (label, message))

    def test_everything_an_english_run_prints_is_in_english(self):
        env = {k: v for k, v in os.environ.items() if k != "DATAXAPI_API_KEY"}
        with tempfile.TemporaryDirectory() as folder:
            alone = Path(folder) / "export.py"  # 旁边没有 .env
            alone.write_text((ROOT / "export.py").read_text(encoding="utf-8"), encoding="utf-8")
            for extra, code, words in (([], 0, "At most $0.08"), (["--yes"], 2, "signin/?ref=gh-wechat-article-export-en"), (["--limit", "0"], 2, "must be at least 1")):
                run = subprocess.run([sys.executable, str(alone), "gh_x", "--limit", "3", "--full-text", "--lang", "en", *extra], capture_output=True, text=True, env=env)
                self.assertEqual(run.returncode, code)
                self.assertIn(words, run.stdout + run.stderr)
                self.assertNotRegex(run.stdout + run.stderr, "[\u4e00-\u9fff]")
        article = {"title": None, "url": "u", "published_at": "2026-11-27T00:03:00Z"}
        with mock.patch.object(export, "LANG", "en"):
            self.assertNotRegex(export.markdown(article, "gh_x", "body") + export.file_name(None, "", set()), "[\u4e00-\u9fff]")

    def test_a_name_that_is_not_exact_is_not_guessed(self):
        class Fake:
            def call(self, capability, **params):
                return {"data": {"items": [{"name": "Near", "id": "gh_1"}]}}

        for lang, words in (("zh", "相近的：Near（gh_1）。"), ("en", "Close ones: Near (gh_1).")):
            with mock.patch.object(export, "LANG", lang), self.assertRaises(export.ApiError) as raised:
                export.resolve(Fake(), "Nea")
            self.assertIn(words, str(raised.exception))

    def test_without_yes_nothing_is_called(self):
        env = {k: v for k, v in os.environ.items() if k != "DATAXAPI_API_KEY"}
        run = subprocess.run([sys.executable, str(ROOT / "export.py"), "36氪", "--limit", "5", "--full-text"], capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 0)
        self.assertIn("最多花 $0.14", run.stdout)
        self.assertIn("没有调用任何接口", run.stdout)


if __name__ == "__main__":
    unittest.main()
