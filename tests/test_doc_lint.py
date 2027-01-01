import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

import build_docx  # noqa: E402
import doc_lint  # noqa: E402


class TestDocLint(unittest.TestCase):
    def test_gongwen_rules_and_draft_note_cutoff(self):
        text = (
            "某局文件\n"
            "某政发[2026]第12号\n"
            "（一）直接写二级标题跳过一级。\n"
            "我们要通过抓手实现闭环赋能，以上内容仅供参考。\n"
            "中文,混用半角标点。\n"
            "2026-10-01\n"
            "【起草说明】\n"
            "秘密文件示例词不应触发因为已被截断。\n"
        )
        res = doc_lint.lint_text(text, mode="gongwen", banned_words=["抓手"])
        ids = {it["id"] for it in res["issues"]}
        self.assertIn("FMT-DOCNO", ids)
        self.assertIn("FMT-HIER", ids)
        self.assertIn("AI-001", ids)
        self.assertIn("DEF-001", ids)
        self.assertIn("BAN-001", ids)
        self.assertIn("FMT-PUNCT", ids)
        self.assertIn("FMT-DATE", ids)
        self.assertNotIn("SEC-001", ids)

    def test_secrecy_detection_in_body(self):
        res = doc_lint.lint_text("本件属内部资料，请妥善保管。", mode="gongwen")
        self.assertEqual(res["summary"]["P0"], 1)
        self.assertEqual(res["issues"][0]["id"], "SEC-002")

    def test_bid_star_consistency_and_placeholders(self):
        req_text = (
            "★3.1.2 系统须支持国密 SM2/SM4 加密传输。\n"
            "▲4.1.1 免费质保期不少于 3 年。\n"
            "★5.2.1 投标人须提供本地化应急驻场响应。\n"
        )
        bid_text = (
            "项目编号：ZFCG-2026-001\n"
            "投标总报价：120万元\n"
            "工期：90日历天\n"
            "免费质保期：3年\n"
            "针对 3.1.2 条款，完全响应国密 SM2/SM4 加密传输。\n"
            "针对 4.1.1 条款，免费质保期为 2年，确保100%无故障。\n"
            "项目编号：ZFCG-2026-999\n"
            "工期：60日历天\n"
            "投标总报价：115万元\n"
            "联系人：【待补：电话】\n"
        )
        res = doc_lint.lint_text(bid_text, mode="bid", req_text=req_text)
        ids = [it["id"] for it in res["issues"]]
        self.assertIn("BID-PLACEHOLDER", ids)
        self.assertIn("BID-EXAGGERATE", ids)
        self.assertIn("BID-CONSISTENCY", ids)
        self.assertIn("BID-STAR-REQ", ids)
        # Specifically missing ★5.2.1
        star_msgs = [it["excerpt"] for it in res["issues"] if it["id"] == "BID-STAR-REQ"]
        self.assertTrue(any("5.2.1" in m for m in star_msgs))

    def test_lint_reads_docx_file(self):
        raw, _ = build_docx.build_docx_bytes(["关于抓好落实的通知", "各部门：", "要积极赋能业务。"], layout="白头")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.docx"
            p.write_bytes(raw)
            txt = doc_lint.read_document_text(p)
            res = doc_lint.lint_text(txt, mode="gongwen")
            self.assertTrue(any(it["id"] == "AI-001" for it in res["issues"]))


if __name__ == "__main__":
    unittest.main()
