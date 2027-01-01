import base64
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "offline"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

import audit_clean_docx  # noqa: E402
import build_docx  # noqa: E402
import build_offline  # noqa: E402
import toolbox  # noqa: E402


class TestOfflineToolboxAndPackage(unittest.TestCase):
    def test_loopback_only_server_enforcement(self):
        with self.assertRaises(ValueError):
            toolbox.create_server("0.0.0.0", 0, root=ROOT)

        srv = toolbox.create_server("127.0.0.1", 0, root=ROOT)
        try:
            self.assertEqual(srv.server_address[0], "127.0.0.1")
            self.assertGreater(srv.server_address[1], 0)
        finally:
            srv.server_close()

    def test_toolbox_api_endpoints(self):
        # 1. /api/prompts
        code, res = toolbox.handle_api("/api/prompts", {}, root=ROOT)
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(len(res["items"]), 8)

        # 2. /api/secret/scan + mask + unmask
        raw_text = "项目经理张伟（手机13800138000，身份证110101199001011234）代表星海公司。"
        code, scan_res = toolbox.handle_api("/api/secret/scan", {"text": raw_text}, root=ROOT)
        self.assertEqual(code, 200)
        self.assertFalse(scan_res["has_secrecy"])
        self.assertEqual(scan_res["total"], 2)

        code, mask_res = toolbox.handle_api("/api/secret/mask", {"text": raw_text, "names": "张伟", "orgs": "星海公司"}, root=ROOT)
        self.assertEqual(code, 200)
        self.assertNotIn("张伟", mask_res["masked"])
        self.assertNotIn("13800138000", mask_res["masked"])

        code, unmask_res = toolbox.handle_api("/api/secret/unmask", {"text": mask_res["masked"], "mapping": mask_res["mapping"]}, root=ROOT)
        self.assertEqual(code, 200)
        self.assertEqual(unmask_res["restored"], raw_text)

        # 3. /api/lint (bid mode)
        code, lint_res = toolbox.handle_api("/api/lint", {
            "text": "针对 3.1 条款完全响应。\n工期：30天\n工期：45天\n",
            "mode": "bid",
            "req_text": "★3.1 支持国密算法\n★4.2 提供原厂授权\n",
        }, root=ROOT)
        self.assertEqual(code, 200)
        ids = {it["id"] for it in lint_res["issues"]}
        self.assertIn("BID-CONSISTENCY", ids)
        self.assertIn("BID-STAR-REQ", ids)

        # 4. /api/fact_diff
        code, diff_res = toolbox.handle_api("/api/fact_diff", {
            "original": "工期60天，预算80万元。",
            "revised": "工期60天，预算80万元。",
        }, root=ROOT)
        self.assertEqual(code, 200)
        self.assertTrue(diff_res["consistent"])

        # 5. /api/format_docx + /api/extract + /api/audit_docx
        code, fmt_res = toolbox.handle_api("/api/format_docx", {
            "text": "关于做好演练工作的通知\n\n各部门：\n一、具体要求\n请于2026年10月15日前完成。\n\n某单位\n2026年10月1日\n",
            "layout": "白头",
        }, root=ROOT)
        self.assertEqual(code, 200)
        self.assertTrue(fmt_res["ok"])
        self.assertTrue(fmt_res["audit"]["clean"])

        code, ext_res = toolbox.handle_api("/api/extract", {
            "filename": "test.docx",
            "data_b64": fmt_res["docx_b64"],
        }, root=ROOT)
        self.assertEqual(code, 200)
        self.assertIn("关于做好演练工作的通知", ext_res["text"])

        code, au_res = toolbox.handle_api("/api/audit_docx", {
            "filename": "test.docx",
            "data_b64": fmt_res["docx_b64"],
        }, root=ROOT)
        self.assertEqual(code, 200)
        self.assertTrue(au_res["audit"]["clean"])

        # Tainted docx audit via API
        raw_clean = base64.b64decode(fmt_res["docx_b64"])
        tainted = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw_clean), "r") as zin, zipfile.ZipFile(tainted, "w") as zout:
            for item in zin.infolist():
                zout.writestr(item.filename, zin.read(item.filename))
            zout.writestr("docProps/core.xml", b"<coreProperties/>")
        code, bad_au = toolbox.handle_api("/api/audit_docx", {
            "filename": "bad.docx",
            "data_b64": base64.b64encode(tainted.getvalue()).decode("ascii"),
        }, root=ROOT)
        self.assertEqual(code, 200)
        self.assertFalse(bad_au["audit"]["clean"])

    def test_generate_templates_zero_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpl_dir = Path(tmp) / "templates"
            written = build_offline.generate_templates(tpl_dir)
            self.assertEqual(len(written), 4)
            self.assertTrue((tpl_dir / "README.md").is_file())
            for p in written:
                res = audit_clean_docx.audit_docx(p)
                self.assertTrue(res["clean"], f"{p.name} violations: {res['violations']}")

    def test_build_offline_zip_and_sha256_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_zip = Path(tmp) / "offline.zip"
            rep = build_offline.build_offline_package(ROOT, out_zip=out_zip)
            self.assertTrue(out_zip.is_file())
            self.assertGreater(rep["files_count"], 30)

            ext_dir = Path(tmp) / "extracted"
            with zipfile.ZipFile(out_zip, "r") as zf:
                zf.extractall(ext_dir)

            pkg_root = ext_dir / build_offline.ARCHIVE_TOP
            sha_file = pkg_root / "SHA256SUMS.txt"
            self.assertTrue(sha_file.is_file())
            self.assertTrue((pkg_root / "安全自查说明.md").is_file())
            self.assertTrue((pkg_root / "离线使用指南.md").is_file())
            self.assertTrue((pkg_root / "一键安装.bat").is_file())
            self.assertTrue((pkg_root / "offline" / "toolbox.py").is_file())

            lines = [ln for ln in sha_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertGreater(len(lines), 25)
            for ln in lines:
                expected_hash, rel = ln.split("  ", 1)
                target = pkg_root / rel
                self.assertTrue(target.is_file(), f"Missing file in archive: {rel}")
                actual_hash = hashlib.sha256(target.read_bytes()).hexdigest()
                self.assertEqual(actual_hash, expected_hash, f"SHA256 mismatch for {rel}")


if __name__ == "__main__":
    unittest.main()
