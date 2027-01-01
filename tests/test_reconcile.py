"""Offline checks for archive reconciliation, including the real request journal."""
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reconcile as rc
import export as ex


def link(n=1, biz="MTIz"):
    return f"http://mp.weixin.qq.com/s?__biz={biz}&mid=42&idx={n}&sn={'a'*32}"


SHORT = "https://mp.weixin.qq.com/s/This_is_a_test-token"
DAY = "2026-12-26"
ROW = ["One", link(), DAY]


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old = self.write("old.csv", [ROW, ["Two", link(2), DAY], ["Three", link(3), DAY]])
        self.new = self.write("new.csv", [ROW])
        self.out = self.root / "output"
        self.sent, self.answers = [], []
        self.log = io.StringIO()
        self.addCleanup(setattr, ex, "LANG", ex.LANG)
        ex.LANG = "zh"
        ban = patch("socket.socket", side_effect=AssertionError("unexpected network"))
        ban.start()
        self.addCleanup(ban.stop)

    def write(self, name, rows, columns=("title", "url", "time")):
        path = self.root / name
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([columns, *rows])
        return path

    def plan(self):
        return rc.reconcile(rc.load(self.old), rc.load(self.new))

    def send(self, request, timeout):
        self.assertIn("/wechat_mp/articles/get?", request.full_url)
        self.assertEqual(request.get_header("X-max-price"), "0.02")
        self.sent.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        item = answer if isinstance(answer, dict) else {"text": answer}
        return io.BytesIO(json.dumps({"data": {"item": item},
                                      "meta": {"billing": {"amount": "0.02"}}}).encode())

    def run_cli(self, *more, price="0.02"):
        argv = ["reconcile.py", str(self.old), str(self.new), "--out", str(self.out), *more]
        with patch.object(sys, "argv", argv), patch.dict(os.environ, {"DATAXAPI_API_KEY": "dummy"}), \
                patch.object(ex, "archive_prices", return_value={ex.ARTICLE: Decimal(price)}) as catalog, \
                patch.object(ex, "urlopen", self.send), patch.object(ex.time, "sleep"), \
                redirect_stdout(self.log), redirect_stderr(self.log):
            code = rc.main()
            self.catalog_called = catalog.called
            return code

    def test_wechat_download_and_inventory(self):
        url = (link() + "&scene=27#wechat_redirect").replace("&", "&amp;")
        self.old = self.write("list.csv", [["One", url, DAY, 0, 1, 2, 3]],
                              "title url time like_num read_num share_num comment_count".split())
        self.new = self.write("inventory.csv", [["MTIz_42_1", "One", link().replace("http:", "https:")]],
                              ["id", "title", "url"])
        self.assertEqual(self.plan()[2], 1)

    def test_web_export_beijing_columns(self):
        self.new = self.write("target.csv", [["One", link(), "2026-12-25T16:05:23Z"]])
        for headers in (["发布时间（北京）", "位置", "标题", "链接", "摘要"],
                        ["Published (Beijing)", "Place", "Title", "Link", "Digest"]):
            with self.subTest(header=headers[0]):
                self.old = self.write("web.csv", [[DAY + " 00:05", "1", "One", SHORT, ""]], headers)
                original = self.old.read_bytes()
                for _ in range(2):
                    self.assertEqual(self.run_cli("--same-account", "--old-utc"), 0)
                    with (self.out / "report.csv").open(encoding="utf-8-sig") as f:
                        row, = csv.DictReader(f)
                    self.assertEqual(row["published"], DAY + "T00:05:00+08:00")
                    self.assertEqual(row["status"], "已有（标题和时间）")
                self.assertEqual(self.old.read_bytes(), original)
                self.assertFalse(self.sent)

    def test_publish_dates_empty_equivalent_and_legacy(self):
        cols = ["title", "url", "发布时间（北京）", "Published (Beijing)", "published_at"]
        target = self.write("target.csv", [
            ["One", link(), " ", DAY + " 00:05", "2026-12-25T16:05:00Z"],
            ["Two", link(2), DAY + " 00:05", DAY + "T01:05:00+09:00", "2026-12-25 16:05"],
            ["Three", link(3), "", "", "2026-12-25T16:05:00"],
            ["Four", link(4), "", "", ""],
        ], cols)
        self.assertEqual([a.published for a in rc.load(target, utc=True)], [DAY + "T00:05:00+08:00"] * 3 + [""])
        self.assertEqual(rc.load(self.old)[0].published, DAY)
        no_time = self.write("plain.csv", [["One", link()]], ["title", "url"])
        self.assertEqual(rc.load(no_time)[0].published, "")
        feed = self.root / "feed.json"
        feed.write_text(json.dumps({"items": [{"url": link(), "title": "One",
                                              "date_published": DAY, "date_modified": "2026-12-27"}]}))
        self.assertEqual(rc.load(feed)[0].published, DAY)

    def test_time_conflicts_stop_before_any_fetch(self):
        for other in ("Published (Beijing)", "published_at", "发布时间", "time", "date_modified"):
            for side in ("old", "new"):
                with self.subTest(other=other, side=side):
                    bad = self.write("bad.csv", [["One", link(), DAY + " 10:00", DAY + " 10:01"]],
                                     ["title", "url", "发布时间（北京）", other])
                    with patch.object(self, side, bad):
                        self.assertEqual(self.run_cli("--yes", "--max-spend", "1"), 1)
                        self.assertIn("bad.csv #1", self.log.getvalue())
                        self.assertFalse(self.catalog_called)
                        self.assertFalse(self.sent)
                        self.assertFalse(self.out.exists())

    def test_web_short_link_with_duplicate_titles_needs_review(self):
        self.old = self.write("old.csv", [["One", SHORT, DAY + " 18:30"]],
                              ["title", "url", "Published (Beijing)"])
        self.new = self.write("new.csv", [["One", link(i), DAY + " 18:30"] for i in (1, 2)])
        self.assertEqual(self.run_cli("--yes", "--max-spend", "1", "--same-account", "--include-likely"), 0)
        self.assertFalse(self.sent)
        self.assertIn("自己看 1", self.log.getvalue())

    def test_werss_utc_and_english_index(self):
        self.old = self.write("articles.csv", [["One", link(), "2026-12-25 16:05:01"]], ["标题", "链接", "发布时间"])
        self.new = self.write("index.csv", [[DAY + " 00:05", "One", link(), "MTIz_42_1"]],
                              ["Published (Beijing time)", "Title", "URL", "ID"])
        self.assertEqual(self.plan()[2], 1)
        self.assertEqual(rc.load(self.old)[0].date, "2026-12-26T00:05+08:00")

    def test_exporter_json_ignores_unrelated_aid(self):
        self.old.write_text(json.dumps([dict(aid="42_2", link=link(), title="One",
                                             update_time=1798272000, _accountName="Media")]))
        self.assertEqual(self.plan()[2], 1)
        self.assertEqual(rc.load(self.old)[0].account, "Media")

    def test_wechat2rss_long_link(self):
        self.old.write_text("<rss><channel><title>Media</title><item><title>One</title><link>"
                            + link().replace("&", "&amp;") + "</link><pubDate>Sat, 26 Dec 2026 11:33:00 +0800"
                            "</pubDate></item></channel></rss>")
        self.assertEqual(self.plan()[2], 1)

    def test_wewe_all_formats_and_short_vs_long(self):
        for text in [f"<rss><channel><item><title>One</title><link>{SHORT}</link></item></channel></rss>",
                     f'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>One</title><link href="{SHORT}"/>'
                     '<updated>2026-12-26T02:00:00Z</updated></entry></feed>',
                     json.dumps({"items": [{"url": SHORT, "title": "One", "date_modified": DAY}]})]:
            self.old.write_text(text)
            self.new = self.write("new.csv", [["One", SHORT + "?scene=42", DAY]])
            self.assertEqual(self.plan()[2], 1)
            self.new = self.write("new.csv", [ROW])
            self.assertEqual(self.plan()[1:], ([], 0))

    def test_folder_union_overlapping_inventory_and_chinese_index(self):
        folder = self.root / "account"
        folder.mkdir()
        self.new = folder
        self.write("account/index.csv", [ROW], ["标题", "链接", "发布时间"])
        self.write("account/inventory.csv", [["MTIz_42_1", "One", link()], ["MTIz_42_2", "Two", link(2)]],
                   ["id", "title", "url"])
        report, missing, same = self.plan()
        self.assertEqual((same, len(missing), len(report)), (2, 1, 3))

    def test_invalid_lists(self):
        for text in ("", "url,title\n", "???\nx", "<opml/>", "[]", "[{}]", "url,title\nbad,extra,x"):
            self.new.write_text(text)
            self.assertEqual(self.run_cli("--yes", "--max-spend", "1"), 1)
            self.assertFalse(self.catalog_called)

    def test_dates_and_scope(self):
        self.new = self.write("new.csv", [["X", link(7), "2026-12-01"]])
        with self.assertRaisesRegex(rc.Stop, "不重叠"):
            self.plan()
        self.new = self.write("new.csv", [["X", link(7, "MTI0"), DAY]])
        self.assertEqual(self.plan()[1:], ([], 0))
        self.new = self.write("new.csv", [["One", link(), DAY], ["Other", link(7), "2026-12-27"]])
        self.old = self.write("old.csv", [ROW, ["Two", link(2), "2026-12-28"]])
        self.assertEqual(self.plan()[1:], ([], 1))

    def test_bad_target_prevents_false_gaps(self):
        for bad in (SHORT, "", "https://example.org", link() + "&mid=77"):
            self.new = self.write("new.csv", [ROW, ["Unknown", bad, DAY]])
            self.assertEqual(self.plan()[1:], ([], 1))

    def test_duplicate_conflict_and_incomplete_links(self):
        self.old = self.write("old.csv", [ROW, ROW, ["Two", link(2), DAY], ["Changed", link(2), DAY],
                                           ["Missing signature", link(3).split("&sn")[0], DAY],
                                           ["Cut", "https://mp.weixin.qq.com/s?mid=42", DAY]])
        report, missing, same = self.plan()
        self.assertEqual((len(report), len(missing), same), (4, 0, 1))

    def test_same_title_and_conflicting_id(self):
        self.old = self.write("old.csv", [["One", link(2), DAY, "other"], ["One", link(), DAY, "MTIz_42_3"]],
                              ["title", "url", "time", "id"])
        self.assertEqual(self.plan()[1:], ([], 0))

    def test_metadata_is_only_a_hint_even_when_unique(self):
        self.old = self.write("old.csv", [["Media", DAY, "One"]], ["公众号", "发布时间", "标题"])
        self.new = self.write("new.csv", [["Media", DAY, "One", link()]], ["account", "time", "title", "url"])
        report, missing, same = self.plan()
        self.assertEqual((missing, same), ([], 0))
        self.assertEqual(report[0]["target"], "new.csv #1")
        self.assertEqual(report[0]["status"], "自己看")
        self.assertEqual(self.run_cli("--yes", "--max-spend", "1"), 0)
        self.assertFalse(self.catalog_called)

    def test_unconfirmed_request_expires_without_resending(self):
        self.answers = [KeyboardInterrupt()]
        opts = ("--yes", "--max-spend", ".04")
        with patch.object(ex.time, "time", return_value=1):
            self.assertEqual(self.run_cli(*opts), 1)
        self.assertEqual(self.run_cli(*opts), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("23h", self.log.getvalue())

    def test_offline_preview_and_excel(self):
        self.old = self.write("old.csv", [ROW, ["=1+1", link(2), DAY]])
        before = self.old.read_bytes()
        with patch.object(ex, "load_env", side_effect=AssertionError("read key")):
            self.assertEqual(self.run_cli(), 0)
        self.assertFalse(self.catalog_called)
        self.assertEqual(self.old.read_bytes(), before)
        report = (self.out / "report.csv").read_bytes()
        self.assertTrue(report.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"'=1+1", report)
        self.assertIn("$0.02", self.log.getvalue())

    def test_cannot_overwrite_inputs(self):
        self.out = self.root
        self.assertEqual(self.run_cli(), 1)
        self.assertFalse((self.root / "report.csv").exists())

    def test_confirm_and_budget(self):
        with self.assertRaises(SystemExit) as error:
            self.run_cli("--yes")
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(self.run_cli("--yes", "--max-spend", ".039"), 1)
        self.assertFalse(self.catalog_called)
        self.assertEqual(self.run_cli("--yes", "--max-spend", ".5", price=".03"), 1)
        self.assertFalse(self.sent)

    def test_resume_only_confirmed_missing_and_reuse_key(self):
        self.old = self.write("old.csv", [ROW, ["Two", link(2), DAY], ["Two", link(2)+"&scene=42", DAY],
                                           ["Three", link(3), DAY], ["Review", SHORT, DAY]])
        self.answers = ["body 2", KeyboardInterrupt(), "body 3"]
        opts = ("--yes", "--max-spend", ".04")
        self.assertEqual(self.run_cli(*opts), 1)
        self.assertEqual(self.run_cli(*opts), 0)
        self.assertEqual(self.run_cli(*opts), 0)
        self.assertFalse(self.catalog_called)
        self.assertEqual(len(self.sent), 3)
        self.assertEqual(self.sent[1].get_header("Idempotency-key"), self.sent[2].get_header("Idempotency-key"))
        urls = [parse_qs(urlsplit(r.full_url).query)["url"][0] for r in self.sent]
        self.assertEqual([rc.identity(u)[0] for u in urls], ["MTIz_42_2", "MTIz_42_3", "MTIz_42_3"])
        self.assertEqual(len(ex.read_index(self.out / "filled/index.csv")), 2)

    def test_interrupt_after_response_before_file(self):
        self.answers = ["body 2", "body 3"]
        opts = ("--yes", "--max-spend", ".04")
        with patch.object(ex, "save_index", side_effect=KeyboardInterrupt):
            self.assertEqual(self.run_cli(*opts), 1)
        self.assertEqual(self.run_cli(*opts), 0)
        self.assertEqual(len(self.sent), 2)

    def short_lists(self, more_old=(), more_new=()):
        self.old = self.write("old.csv", [
            ["Start", SHORT+"1", DAY+" 08:00:59"],
            ["Gap", SHORT+"2", DAY+" 10:00:00"],
            ["End", SHORT+"3", DAY+" 12:00:00"], *more_old])
        self.new = self.write("index.csv", [
            ["Start", link(1), DAY+" 08:00"], ["End", link(3), DAY+" 12:00"], *more_new])

    def methods(self):
        return [r["method"] for r in self.plan()[0]]

    def test_unique_short_migration_and_concurrent_push(self):
        self.short_lists([["  A &amp; B ", SHORT+"4", DAY+" 08:00:30"]],
                         [["A & B", link(4), DAY+" 08:00"]])
        self.assertEqual(self.methods(), ["title_time", "likely", "title_time", "title_time"])
        self.assertEqual(self.plan()[0][3]["target"], "index.csv #3")

    def test_only_strip_edges_and_decode_entities(self):
        for other in ("a B", "A  B", "A B！"):
            self.short_lists([["A B", SHORT+"4", DAY+" 09:00"]], [[other, link(4), DAY+" 09:00"]])
            self.assertEqual(self.methods()[-1], "review")

    def test_repeated_titles_both_sides(self):
        self.short_lists([["Start", SHORT+"4", DAY+" 11:00"]])
        self.assertEqual(self.methods()[0], "review")
        self.assertEqual(self.methods()[-1], "review")
        self.short_lists(more_new=[["End", link(4), DAY+" 11:00"]])
        self.assertEqual(self.methods()[2], "review")

    def test_no_time_or_outside_target_span(self):
        for time in ("", DAY, DAY+" 07:00", DAY+" 13:00"):
            self.short_lists([["Another", SHORT+"4", time]])
            self.assertEqual(self.methods()[-1], "review")

    def test_same_account_and_one_minute_boundary(self):
        for seconds, expected in (("09:01:00", "title_time"), ("09:01:01", "review")):
            self.old = self.write("a.csv", [["One", SHORT, DAY+" "+seconds, "Media"]],
                                  ["title", "url", "time", "account"])
            self.new = self.write("b.csv", [["One", link(), DAY+" 09:00", "Media"]],
                                  ["title", "url", "time", "account"])
            self.assertEqual(self.methods(), [expected])
        self.new = self.write("new.csv", [["One", link(), DAY+" 09:01", "Other"]],
                              ["title", "url", "time", "account"])
        self.assertEqual(rc.reconcile(rc.load(self.old), rc.load(self.new), True)[2], 0)
        self.new = self.write("new.csv", [["One", link(), DAY+" 09:01"]])
        self.assertEqual(self.methods(), ["review"])
        self.assertEqual(rc.reconcile(rc.load(self.old), rc.load(self.new), True)[2], 1)

    def test_rename_or_same_push_already_paired(self):
        self.short_lists(more_new=[["New title", link(4), DAY+" 10:01"]])
        self.assertEqual(self.methods()[1], "review")
        self.short_lists([["Same push", SHORT+"4", DAY+" 10:00"]],
                         [["Same push", link(4), DAY+" 10:00"]])
        self.assertEqual(self.methods()[1], "likely")

    def test_one_unmatched_short_target_only_affects_its_neighbors(self):
        self.old = self.write("old.csv", [["Far", link(2), DAY+" 09:00"],
                                          ["Near", link(3), DAY+" 10:00"]])
        self.new = self.write("new.csv", [["Another", link(1), DAY+" 08:00"],
                                          ["Unknown", SHORT, DAY+" 10:00:34"]])
        self.assertEqual(self.methods(), ["missing", "review"])

    def test_opt_in_and_combined_cap(self):
        self.short_lists([["Long", link(4), DAY+" 11:00"]])
        self.answers = ["full text", dict(title="Gap", published_at=DAY+"T02:00:59Z", text="short body")]
        opts = ("--yes", "--max-spend", ".02")
        self.assertEqual(self.run_cli("--include-likely", *opts), 1)
        self.assertFalse(self.catalog_called)
        self.assertEqual(self.run_cli(*opts), 0)
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn(SHORT, self.sent[0].full_url)
        more = ("--yes", "--include-likely", "--max-spend", ".04")
        self.assertEqual(self.run_cli(*more), 0)
        self.assertEqual(self.run_cli(*more), 0)
        self.assertFalse(self.catalog_called)
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(parse_qs(urlsplit(self.sent[-1].full_url).query)["url"], [SHORT+"2"])
        self.assertEqual(len(ex.read_index(self.out / "filled/index.csv")), 2)

    def test_likely_default_is_offline(self):
        self.short_lists()
        self.assertEqual(self.run_cli("--yes", "--max-spend", "1"), 0)
        self.assertFalse(self.catalog_called)
        self.assertIn("很可能缺 1 篇", self.log.getvalue())
        self.assertIn("本批补取最多 $0.00", self.log.getvalue())

    def test_postcheck_rejects_wrong_title_time_and_missing_metadata(self):
        self.short_lists()
        for i, (title, stamp) in enumerate([("Wrong", DAY+" 10:00"), ("Gap", DAY+" 10:01:01"), ("Gap", "")]):
            self.out = self.root / str(i)
            self.answers = [dict(title=title, published_at=stamp, text="incorrect")]
            opts = ("--yes", "--include-likely", "--max-spend", ".02")
            self.assertEqual(self.run_cli(*opts), 1)
            self.assertEqual(self.run_cli(*opts), 1)
            self.assertEqual(len(self.sent), i+1)
            self.assertTrue((self.out / "filled/mismatch.csv").exists())
            self.assertFalse((self.out / "filled/index.csv").exists())
            self.assertFalse(list((self.out / "filled").glob("*.md")))
