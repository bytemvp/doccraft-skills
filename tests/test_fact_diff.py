import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

import build_docx  # noqa: E402
import fact_diff  # noqa: E402


class TestFactDiff(unittest.TestCase):
    def test_identical_facts_pass(self):
        orig = "2026年10月15日，依据某政发〔2026〕12号《安全规定》，投入120万元，覆盖18家单位，完成率98.5%。"
        rev = "依据《安全规定》（某政发〔2026〕12号），截至2026年10月15日累计投入120万元，覆盖18家单位，完成率达98.5%。"
        res = fact_diff.compare_facts(orig, rev)
        self.assertTrue(res["consistent"], res)
        self.assertEqual(res["missing"], [])
        self.assertEqual(res["added"], [])

    def test_dropped_and_added_facts_caught(self):
        orig = "项目编号ZFCG-2026-001，工期90日历天，预算120万元，质保3年。"
        rev = "项目编号ZFCG-2026-001，工期60日历天，预算120万元，质保3年，新增服务团队15人。"
        res = fact_diff.compare_facts(orig, rev)
        self.assertFalse(res["consistent"])
        self.assertIn("90日历天", res["missing"])
        self.assertIn("60日历天", res["added"])
        self.assertIn("15人", res["added"])

    def test_docx_fact_diff(self):
        raw, _ = build_docx.build_docx_bytes(["关于经费的请示", "办公室：", "申请预算50万元，工期30天。"], layout="白头")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "orig.docx"
            p.write_bytes(raw)
            extracted = fact_diff.read_text_any(p)
            res = fact_diff.compare_facts(extracted, "申请预算50万元，工期30天。")
            self.assertTrue(res["consistent"])


if __name__ == "__main__":
    unittest.main()
