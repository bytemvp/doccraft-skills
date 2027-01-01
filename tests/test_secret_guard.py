import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

import build_docx  # noqa: E402
import secret_guard  # noqa: E402


class TestSecretGuard(unittest.TestCase):
    def test_scan_detects_secrecy_and_pii(self):
        sample = (
            "本件标明秘密。\n"
            "联系人张三，身份证110101199001011234，手机13800138000，邮箱test@example.com。\n"
            "信用代码91110108MA0123456X。\n"
        )
        res = secret_guard.scan_text(sample)
        self.assertTrue(res["has_secrecy"])
        kinds = {h["kind"] for h in res["hits"]}
        self.assertIn("secrecy", kinds)
        self.assertIn("id_card", kinds)
        self.assertIn("phone", kinds)
        self.assertIn("email", kinds)
        self.assertIn("uscc", kinds)

    def test_mask_and_unmask_roundtrip(self):
        orig = (
            "项目经理王小明（手机13912345678，身份证31010119880506001X）"
            "代表星辰信息科技有限公司联系abc@corp.cn。"
        )
        masked, mapping = secret_guard.mask_text(orig, names=["王小明"], orgs=["星辰信息科技有限公司"])
        self.assertNotIn("王小明", masked)
        self.assertNotIn("星辰信息科技有限公司", masked)
        self.assertNotIn("13912345678", masked)
        self.assertNotIn("31010119880506001X", masked)
        self.assertNotIn("abc@corp.cn", masked)

        restored = secret_guard.unmask_text(masked, mapping)
        self.assertEqual(restored, orig)

    def test_scan_docx(self):
        raw, _ = build_docx.build_docx_bytes(["内部资料通知", "各单位：", "联系人手机13811112222。"], layout="白头")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sec.docx"
            p.write_bytes(raw)
            txt = secret_guard.read_input_text(p)
            res = secret_guard.scan_text(txt)
            self.assertTrue(res["has_secrecy"])
            self.assertTrue(any(h["kind"] == "phone" for h in res["hits"]))


if __name__ == "__main__":
    unittest.main()
