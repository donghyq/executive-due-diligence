import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import audit  # noqa: E402


def base_full_payload():
    return {
        "cutoff_date": "2026-12-19",
        "subject": {
            "id": "P1",
            "name": "Alex Chen",
            "anchors": ["Example Holdings Ltd. CEO (2021-2026)", "HKEX 09999 2024 年报董事名录"],
        },
        "coverage": [
            {
                "dimension": "6 涉华公开事件",
                "scope": "2021-2026 英文/中文官网实录、主办方视频与主流媒体",
                "status": "已查有记录",
            },
            {
                "dimension": "4 司法、监管与制裁",
                "scope": "裁判文书网（因验证码受限，已改查港交所公告与最高法公报）",
                "status": "受限",
                "note": "裁判文书网需登录验证码，已改查交易所诉讼披露",
            },
        ],
        "sources": [
            {
                "id": "S1",
                "publisher": "虚构论坛主办方",
                "url": "https://forum.example.com/2025/panel?utm_source=x&id=42",
                "locator": "问答第 4 段",
                "event_date": "2025-05-10",
                "published": "2025-05-11",
                "accessed": "2025-05-15",
                "origin": "G1",
                "kind": "original",
            },
            {
                "id": "S2",
                "publisher": "虚构财经报",
                "url": "https://news.example.com/story/99",
                "locator": "第 3 段，译自论坛实录",
                "published": "2025-05-12",
                "accessed": "2025-05-15",
                "upstream": "S1",
                "origin": "G1",
                "kind": "report",
            },
        ],
        "claims": [
            {
                "id": "C1",
                "event_id": "E1",
                "subject_id": "P1",
                "text": "发言人明确反对全面禁令",
                "status": "verified",
                "identity": "confirmed",
                "support": ["S1", "S2"],
                "countercheck": "已核对当日完整问答及会后新闻稿，无撤回或更正",
                "quote": "I do not support a blanket ban.",
                "quote_source": "S1",
                "language": "en",
                "translation": "我不支持全面禁令。",
                "context_note": "回应主持人关于是否主张全面禁止供应的提问",
                "mode": "transcript",
            },
            {
                "id": "C2",
                "event_id": "E1",
                "subject_id": "P1",
                "text": "这段话表达了对全面禁令的支持",
                "status": "excluded",
                "identity": "confirmed",
                "against": ["S1"],
                "countercheck": "核对原件完整否定句与紧邻追问",
                "resolution": "原句含明确否定词，流传标题删去否定语境",
                "quote": "I do not support a blanket ban.",
                "quote_source": "S1",
                "language": "en",
                "translation": "我不支持全面禁令。",
                "context_note": "原件直接证伪流传解读",
                "mode": "transcript",
            },
        ],
    }


class TestAudit(unittest.TestCase):
    def test_full_valid_payload_passes(self):
        result = audit.audit(base_full_payload())
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["subjects"], 1)
        self.assertEqual(result["coverage_items"], 2)
        self.assertEqual(result["claims"][0]["eligible_groups"], 1)
        self.assertEqual(result["claims"][0]["event_id"], "E1")
        self.assertEqual(result["claims"][0]["subject_id"], "P1")

    def test_minimal_payload_backward_compatible_with_warnings(self):
        payload = {
            "sources": [
                {
                    "id": "S1",
                    "publisher": "主办方",
                    "artifact": "附件1",
                    "locator": "第1页",
                    "accessed": "2026-01-10",
                    "origin": "G1",
                    "kind": "original",
                }
            ],
            "claims": [
                {
                    "id": "C1",
                    "text": "出席该活动",
                    "status": "verified",
                    "identity": "confirmed",
                    "support": ["S1"],
                    "countercheck": "已核活动议程与现场名单",
                }
            ],
        }
        result = audit.audit(payload)
        self.assertEqual(result["errors"], [])
        self.assertTrue(any("subject" in w for w in result["warnings"]))
        self.assertTrue(any("coverage" in w for w in result["warnings"]))

    def test_chinese_quote_allows_omitting_translation(self):
        payload = base_full_payload()
        payload["claims"] = [
            {
                "id": "C1",
                "subject_id": "P1",
                "text": "高管称将继续投入中国区研发",
                "status": "verified",
                "identity": "confirmed",
                "support": ["S1"],
                "countercheck": "核对主办方完整中文文字实录",
                "quote": "我们会继续投入中国区研发。",
                "quote_source": "S1",
                "language": "zh",
                "context_note": "回答记者关于研发预算的提问",
                "mode": "transcript",
            }
        ]
        result = audit.audit(payload)
        self.assertEqual(result["errors"], [])

    def test_non_chinese_quote_requires_translation(self):
        payload = base_full_payload()
        del payload["claims"][0]["translation"]
        result = audit.audit(payload)
        self.assertIn("C1 缺少 translation", result["errors"])

    def test_video_and_audio_quote_require_time_range(self):
        payload = base_full_payload()
        payload["claims"][0]["mode"] = "video"
        result = audit.audit(payload)
        self.assertIn("C1 缺少 time_range", result["errors"])
        payload["claims"][0]["time_range"] = "12:04-12:19"
        result_ok = audit.audit(payload)
        self.assertEqual(result_ok["errors"], [])

    def test_mismatch_can_be_excluded_by_two_independent_reports(self):
        payload = base_full_payload()
        payload["sources"] = [
            {
                "id": "S1",
                "publisher": "媒体甲",
                "url": "https://a.example.com/1",
                "locator": "第2段",
                "accessed": "2026-12-19",
                "origin": "G1",
                "kind": "report",
            },
            {
                "id": "S2",
                "publisher": "媒体乙",
                "url": "https://b.example.com/2",
                "locator": "第4段",
                "accessed": "2026-12-19",
                "origin": "G2",
                "kind": "report",
            },
        ]
        payload["claims"] = [
            {
                "id": "C1",
                "subject_id": "P1",
                "text": "网传目标人物涉某民事纠纷",
                "status": "excluded",
                "identity": "mismatch",
                "against": ["S1", "S2"],
                "countercheck": "交叉核对涉案人所在公司、年龄与任职年份均与 P1 不符",
                "resolution": "两家独立媒体均写明涉案人为另一家公司高管",
            }
        ]
        result = audit.audit(payload)
        self.assertEqual(result["errors"], [])
        self.assertTrue(any("多组报道排除同名" in w for w in result["warnings"]))

    def test_confirmed_excluded_still_requires_original(self):
        payload = base_full_payload()
        payload["sources"] = [
            {
                "id": "S1",
                "publisher": "媒体甲",
                "url": "https://a.example.com/1",
                "locator": "第1段",
                "accessed": "2026-12-19",
                "origin": "G1",
                "kind": "report",
            },
            {
                "id": "S2",
                "publisher": "媒体乙",
                "url": "https://b.example.com/2",
                "locator": "第2段",
                "accessed": "2026-12-19",
                "origin": "G2",
                "kind": "report",
            },
        ]
        payload["claims"] = [
            {
                "id": "C1",
                "subject_id": "P1",
                "text": "本人在访谈中说出某争议原句",
                "status": "excluded",
                "identity": "confirmed",
                "against": ["S1", "S2"],
                "countercheck": "仅查了两篇媒体转述，未找到原视频",
                "resolution": "两篇转述未提该句",
            }
        ]
        result = audit.audit(payload)
        self.assertTrue(any("排除须有直接反证" in e for e in result["errors"]))

    def test_upstream_origin_mismatch_and_cycle_detected(self):
        payload = base_full_payload()
        payload["sources"][1]["origin"] = "G2"
        result = audit.audit(payload)
        self.assertIn("S2 上游指向 S1，但 origin 分组不一致", result["errors"])

        payload_cycle = base_full_payload()
        payload_cycle["sources"][0]["upstream"] = "S2"
        result_cycle = audit.audit(payload_cycle)
        self.assertTrue(any("循环引用" in e for e in result_cycle["errors"]))

    def test_date_order_validation(self):
        payload = base_full_payload()
        payload["sources"][0]["published"] = "2025-05-20"
        result = audit.audit(payload)
        self.assertIn("S1 发表日晚于查阅日", result["errors"])

        payload_warn = base_full_payload()
        payload_warn["sources"][0]["event_date"] = "2025-05-14"
        payload_warn["sources"][0]["published"] = "2025-05-11"
        result_warn = audit.audit(payload_warn)
        self.assertEqual(result_warn["errors"], [])
        self.assertTrue(any("事件日晚于发表日" in w for w in result_warn["warnings"]))

    def test_subject_requires_two_anchors_when_attributed(self):
        payload = base_full_payload()
        payload["subject"]["anchors"] = ["仅有一条履历锚点"]
        result = audit.audit(payload)
        self.assertIn("P1 已归属有效主张，但身份锚点不足 2 条", result["errors"])

    def test_unknown_subject_id_rejected(self):
        payload = base_full_payload()
        payload["claims"][0]["subject_id"] = "P99"
        result = audit.audit(payload)
        self.assertIn("C1 引用未知人物 P99", result["errors"])

    def test_url_normalization_strips_tracking_and_catches_split_origin(self):
        payload = base_full_payload()
        payload["sources"].append(
            {
                "id": "S3",
                "publisher": "同一链接不同参数",
                "url": "http://FORUM.example.com:80/2025/panel/?id=42&spm=a1b2&fbclid=xyz",
                "locator": "第4段",
                "accessed": "2025-05-15",
                "origin": "G9",
                "kind": "original",
            }
        )
        result = audit.audit(payload)
        self.assertIn("S3 同一 URL 被拆为不同来源组，请核查", result["errors"])

    def test_cli_stdin_exit_codes(self):
        ok = subprocess.run(
            [sys.executable, str(ROOT / "scripts/audit.py"), "-"],
            input=json.dumps(base_full_payload()),
            text=True,
            capture_output=True,
        )
        self.assertEqual(ok.returncode, 0)

        bad_json = subprocess.run(
            [sys.executable, str(ROOT / "scripts/audit.py"), "-"],
            input="{not json",
            text=True,
            capture_output=True,
        )
        self.assertEqual(bad_json.returncode, 2)


if __name__ == "__main__":
    unittest.main()
