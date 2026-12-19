import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import public_records  # noqa: E402


class TestPublicRecords(unittest.TestCase):
    def test_validate_public_url_rejects_credentials_and_non_http(self):
        with self.assertRaises(ValueError):
            public_records.validate_public_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            public_records.validate_public_url("https://user:pass@example.com/page")
        self.assertEqual(
            public_records.validate_public_url("https://example.com/press"),
            "https://example.com/press",
        )

    def test_query_wayback_parses_cdx_rows(self):
        sample = [
            ["timestamp", "original", "mimetype", "statuscode", "digest"],
            ["20250511093000", "https://example.com/remarks", "text/html", "200", "ABC123"],
        ]

        def fake_fetch(url, headers=None):
            self.assertIn("web.archive.org/cdx/search/cdx", url)
            return {"raw": json.dumps(sample).encode("utf-8"), "status": 200, "final_url": url}

        res = public_records.query_wayback("https://example.com/remarks", fetcher=fake_fetch)
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["snapshots"][0]["date"], "2025-05-11")
        self.assertEqual(
            res["snapshots"][0]["archive_url"],
            "https://web.archive.org/web/20250511093000/https://example.com/remarks",
        )

    def test_query_sec_builds_document_url_and_sets_user_agent(self):
        sample = {
            "hits": {
                "total": {"value": 1},
                "hits": [
                    {
                        "_id": "0001234567-25-000010:d12345d8k.htm",
                        "_source": {
                            "display_names": ["Example Corp (EXMP)"],
                            "ciks": ["0001234567"],
                            "form": "8-K",
                            "file_date": "2025-04-02",
                            "adsh": "0001234567-25-000010",
                        },
                    }
                ],
            }
        }
        seen_headers = {}

        def fake_fetch(url, headers=None):
            seen_headers.update(headers or {})
            return {"raw": json.dumps(sample).encode("utf-8"), "status": 200, "final_url": url}

        res = public_records.query_sec(
            "Example Corp",
            user_agent="TestOrg ops@example.com",
            fetcher=fake_fetch,
        )
        self.assertEqual(seen_headers.get("User-Agent"), "TestOrg ops@example.com")
        self.assertEqual(res["returned"], 1)
        self.assertEqual(
            res["filings"][0]["document_url"],
            "https://www.sec.gov/Archives/edgar/data/1234567/000123456725000010/d12345d8k.htm",
        )

    def test_query_ofac_offline_csv_matching(self):
        csv_data = (
            '1001,"DOE, John",individual,SDGT,-0-,-0-,-0-,-0-,-0-,-0-,-0-,"a.k.a. Johnny Doe"\n'
            '1002,"ACME TRADING LTD",entity,NPWMD,-0-,-0-,-0-,-0-,-0-,-0-,-0-,"-0-"\n'
        )
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as handle:
            handle.write(csv_data)
            csv_path = handle.name
        try:
            exact = public_records.query_ofac("DOE, John", csv_path=csv_path)
            self.assertEqual(exact["count"], 1)
            self.assertEqual(exact["matches"][0]["match_type"], "exact")

            overlap = public_records.query_ofac("John Doe", csv_path=csv_path)
            self.assertEqual(overlap["count"], 1)
            self.assertEqual(overlap["matches"][0]["match_type"], "token_overlap")
        finally:
            Path(csv_path).unlink(missing_ok=True)

    def test_snapshot_page_extracts_text_and_sha256(self):
        html = (
            "<html><head><title>Press Release</title><style>body{color:red}</style></head>"
            "<body><script>alert(1)</script><h1>Annual Forum</h1><p>We remain committed.</p></body></html>"
        ).encode("utf-8")

        def fake_fetch(url, headers=None):
            return {
                "status": 200,
                "final_url": url,
                "content_type": "text/html; charset=utf-8",
                "charset": "utf-8",
                "raw": html,
                "truncated": False,
            }

        res = public_records.snapshot_page("https://example.com/pr", max_chars=200, fetcher=fake_fetch)
        self.assertEqual(res["title"], "Press Release")
        self.assertIn("Annual Forum", res["excerpt"])
        self.assertNotIn("alert(1)", res["excerpt"])
        self.assertEqual(len(res["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
