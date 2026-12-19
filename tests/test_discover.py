"""Offline regression cases for discovery. All inputs are fictional."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "discover.py"


def cli(mode, value, *args, fail=False):
    r = subprocess.run([sys.executable, str(SCRIPT), mode, "-", *args],
                       text=True, encoding="utf-8", capture_output=True,
                       input=value if isinstance(value, str) else json.dumps(value))
    if r.returncode != (2 if fail else 0):
        raise AssertionError(r.stderr or r.stdout)
    return r.stderr if fail else json.loads(r.stdout)


class Discovery(unittest.TestCase):
    def test_catalog_before_topic(self):
        data = {"names": ["A Example"], "companies": ["LampStone"], "handles": ["@example"],
                "start_year": 2023, "end_year": 2024, "terms": ["China"],
                "fiscal_periods": ["H1 FY2024"]}
        out = cli("plan", data)
        self.assertFalse(out["executed"])
        for year in [2023, 2024]:
            catalog = [t for t in out["tasks"] if t.get("year") == year and t["phase"] == "catalog"]
            self.assertEqual({t["channel"] for t in catalog}, {"social", "speech", "podcast", "earnings"})
            self.assertTrue(all("China" not in t["query"] for t in catalog))
        self.assertTrue(any("filter:replies" in t["query"] for t in catalog))
        self.assertEqual(len([t for t in out["tasks"] if t["phase"] == "fiscal"]), 3)
        cli("plan", dict(data, start_year=2030), fail=True)

    def test_feed_guest_only_in_notes(self):
        xml = """<rss xmlns:podcast="https://podcastindex.org/namespace/1.0"><channel>
          <item><title>Where next?</title><guid>ep1</guid><description>Guest A Example</description>
          <enclosure url="https://example.org/audio"/>
          <podcast:transcript url="https://example.org/t" language="en"/></item></channel></rss>"""
        feed = cli("feed", xml)
        ep = feed["entries"][0]
        self.assertIn("A Example", ep["notes"])
        self.assertEqual(ep["id"], "ep1")
        self.assertEqual(ep["transcripts"][0]["language"], "en")
        self.assertIsNone(feed["complete_archive"])

    def test_atom(self):
        xml = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>42</id>
        <link href="https://example.org/e"/><link rel="enclosure" href="https://example.org/a"/>
        </entry></feed>"""
        self.assertEqual(cli("feed", xml)["entries"][0]["media"], ["https://example.org/a"])

    def test_reject_unusable_feed(self):
        for xml in ["<html/>", "<!DOCTYPE rss><rss/>", "<rss"]:
            cli("feed", xml, fail=True)

    def test_question_not_answer(self):
        turns = [{"at": "15:20", "speaker": "Analyst", "text": "What about Shanghai?"},
                 {"at": "15:21", "speaker": "CFO", "text": "Sales grew there."}]
        out = cli("scan", turns)
        self.assertEqual(out["hits"][0]["speaker"], "Analyst")
        self.assertEqual(out["hits"][0]["context"][1]["speaker"], "CFO")
        self.assertFalse(out["verified"])

    def test_reply_context(self):
        post = [{"speaker": "Host", "text": "Are you leaving Greater China?"},
                {"speaker": "CEO", "text": "No, we will continue there."}]
        self.assertEqual(cli("scan", post)["hits"][0]["context"][-1]["speaker"], "CEO")

    def test_split_vtt(self):
        text = "WEBVTT\n\n00:01.000 --> 00:03.000\n<v Guest>中\n\n00:03.000 --> 00:06.000\n国"
        hit = cli("scan", text)["hits"][0]
        self.assertEqual(hit["speaker"], "Guest")
        self.assertTrue(hit["cross_boundary"])
        self.assertEqual(len(hit["context"]), 2)

    def test_srt(self):
        text = "1\n00:00:01,010 --> 00:00:02,110\nHong\n\n2\n00:00:03,000 --> 00:00:04,100\nKong"
        hit = cli("scan", text)["hits"][0]
        self.assertIn("hong kong", hit["terms"]["place"])
        self.assertTrue(hit["at"].startswith("00:00:01,010"))

    def test_script_variants(self):
        samples = ["#Ｃｈｉｎａ业务", "中國", "中国", "중국", "Chine", "chinesische",
                   "chinos", "chinês", "Китай", "الصين"]
        for text in samples:
            self.assertIn("direct", cli("scan", text)["hits"][0]["terms"])

    def test_weak_signal(self):
        out = cli("scan", "APAC-based retailers")
        self.assertEqual(out["hits"][0]["terms"], {"indirect": ["apac"]})

    def test_custom_terms(self):
        text = "Project Lantern grew."
        self.assertFalse(cli("scan", text)["hits"])
        hit = cli("scan", text, "--term", "Project Lantern")["hits"][0]
        self.assertIn("custom", hit["terms"])

    def test_input_errors(self):
        for s in ["", "WEBVTT\n\n", [{"no_text": 1}]]:
            cli("scan", s, fail=True)

    def test_unknown_denominator(self):
        data = [{"period": "2025", "channel": "social", "items": [
            {"id": "p", "status": "blocked", "gap": "login required"}]}]
        out = cli("coverage", data)
        self.assertIsNone(out["rows"][0]["review_pct"])
        self.assertIn("podcast", out["missing_channels"])

    def test_earnings_qa_and_gaps(self):
        row = {"id": "H1", "status": "full", "locator": "pp.1–12", "remarks": "checked"}
        g = {"period": "FY2025", "channel": "earnings", "expected": 2, "basis": "IR", "items": [row]}
        cli("coverage", [g], fail=True)
        row["qa"] = "checked"
        out = cli("coverage", [g])["rows"][0]
        self.assertEqual(out["review_pct"], 50)
        self.assertEqual(out["unlisted"], 1)
        g["items"].append(dict(row))
        cli("coverage", [g], fail=True)

    def test_no_invented_denominator(self):
        cli("coverage", [{"channel": "speech", "period": "2025", "expected": 4, "items": []}], fail=True)


if __name__ == "__main__":
    unittest.main()
