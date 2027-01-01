import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_prompts  # noqa: E402
import install  # noqa: E402
import security_audit  # noqa: E402


class TestTools(unittest.TestCase):
    def test_security_audit_passes_with_loopback_whitelist(self):
        res = security_audit.audit_repo(ROOT)
        self.assertTrue(res["clean"], res["violations"])
        self.assertGreaterEqual(res["files_checked"], 10)
        self.assertEqual(len(res["whitelist_notes"]), 1)

    def test_security_audit_blocks_forbidden_imports_in_toolbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "toolbox.py"
            bad.write_text('import http.client\nHOST = "0.0.0.0"\n', encoding="utf-8")
            violations = security_audit.audit_file(bad, rel_path="offline/toolbox.py")
            reasons = "\n".join(str(v["reason"]) for v in violations)
            self.assertIn("http.client", reasons)
            self.assertIn("0.0.0.0", reasons)

    def test_build_prompts_in_temp_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dist"
            res = build_prompts.build_prompts(ROOT, out_dir=out)
            self.assertEqual(len(res["prompts"]), 6)
            self.assertEqual(len(res["bundles"]), 2)
            for p_str in res["prompts"] + res["bundles"]:
                p = Path(p_str)
                self.assertTrue(p.is_file())
                content = p.read_text(encoding="utf-8")
                self.assertNotIn("<!-- local-only -->", content)
                self.assertNotIn("<!-- /local-only -->", content)
                self.assertIn("零编造原则", content)

    def test_install_incremental_backup_and_uninstall_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills"

            # Dry run creates nothing
            dry = install.install_skills(dest, dry_run=True, root=ROOT)
            self.assertEqual(dry["counts"]["installed"], 6)
            self.assertFalse(dest.exists())

            # First install
            inst1 = install.install_skills(dest, root=ROOT)
            self.assertEqual(inst1["counts"]["installed"], 6)
            self.assertEqual(inst1["counts"]["updated"], 0)
            self.assertEqual(inst1["backup_dir"], "")
            self.assertTrue((dest / "doc-format" / "scripts" / "build_docx.py").is_file())
            self.assertTrue((dest / "doc-format" / "scripts" / "audit_clean_docx.py").is_file())
            self.assertTrue((dest / "doc-format" / "references" / "_shared" / "guardrails.md").is_file())

            # Second identical install -> all up_to_date, no backup
            inst2 = install.install_skills(dest, root=ROOT)
            self.assertEqual(inst2["counts"]["up_to_date"], 6)
            self.assertEqual(inst2["backup_dir"], "")

            # Modify one installed skill file -> third install backs up old copy & updates only that skill
            modified_file = dest / "doc-draft" / "CUSTOM_NOTE.txt"
            modified_file.write_text("user note", encoding="utf-8")
            inst3 = install.install_skills(dest, root=ROOT, timestamp="20270101-213500")
            self.assertEqual(inst3["counts"]["updated"], 1)
            self.assertEqual(inst3["counts"]["up_to_date"], 5)
            self.assertTrue((base / "doccraft-backups" / "20270101-213500" / "doc-draft" / "CUSTOM_NOTE.txt").is_file())
            self.assertFalse(modified_file.exists())

            # Doctor report executes cleanly
            doc_rep = install.doctor_report(ROOT)
            self.assertTrue(doc_rep["python_ok"])

            # Uninstall removes all 6
            uninst = install.uninstall_skills(dest, root=ROOT)
            self.assertEqual(len(uninst["removed"]), 6)
            for name in install.available_skills(ROOT):
                self.assertFalse((dest / name).exists())


if __name__ == "__main__":
    unittest.main()
