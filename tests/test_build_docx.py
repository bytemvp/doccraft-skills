import io
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

import audit_clean_docx  # noqa: E402
import build_docx  # noqa: E402


class TestBuildAndAuditDocx(unittest.TestCase):
    SAMPLE_GONGWEN = [
        "关于开展2026年安全生产检查的通知",
        "",
        "各部门：",
        "一、检查时间",
        "（一）自查阶段。10月10日前完成自查。",
        "1. 重点检查用电安全。",
        "（1）做好台账记录。",
        "",
        "| 序号 | 区域 | 负责人 |",
        "| --- | --- | --- |",
        "| 1 | 研发中心 | 张某 |",
        "",
        "附件：安全检查评分表",
        "",
        "某公司办公室",
        "2026年10月1日",
        "",
        "【起草说明】",
        "待补：具体联系人电话。",
    ]

    SAMPLE_BID = [
        "# 1 投标函与响应概要",
        "项目名称：智慧办公平台建设",
        "项目编号：ZFCG-2026-088",
        "## 1.1 技术规格偏离表",
        "| 序号 | 条款 | 要求 | 响应 | 偏离 |",
        "| --- | --- | --- | --- | --- |",
        "| 1 | ★3.1 | 支持国密算法 | 完全响应 | 无偏离 |",
        "### 1.1.1 架构说明",
        "系统采用微服务分层设计。",
    ]

    def test_all_layouts_clean(self):
        cases = [
            ("红头", self.SAMPLE_GONGWEN, {"发文机关标志": "某公司文件", "发文字号": "某司发〔2026〕12号", "签发人": "李某", "抄送": "总经理室", "印发机关": "某公司办公室", "印发日期": "2026年10月1日"}, None, False),
            ("白头", self.SAMPLE_GONGWEN, {}, "fangzheng-gbk", False),
            ("材料", self.SAMPLE_GONGWEN, {}, "standard", False),
            ("纪要", ["某公司办公会议纪要", "〔2026〕第5期", "一、议定事项", "会议原则同意方案。", "出席：张某、李某。"], {}, None, False),
            ("信函", self.SAMPLE_GONGWEN, {"发文机关标志": "某局", "发文字号": "某函〔2026〕3号"}, None, False),
            ("标书", self.SAMPLE_BID, {"项目名称": "智慧办公平台建设", "项目编号": "ZFCG-2026-088", "投标人": "示例公司", "日期": "2026年10月15日", "页眉": "智慧办公平台建设投标文件"}, "bid-yahei", True),
        ]
        for layout, lines, meta, preset, cover in cases:
            with self.subTest(layout=layout):
                raw, report = build_docx.build_docx_bytes(lines, layout=layout, meta=meta, font_preset=preset, cover=cover)
                self.assertEqual(report["layout"], layout)
                audit = audit_clean_docx.audit_docx(raw)
                self.assertTrue(audit["clean"], f"{layout} failed clean audit: {audit['violations']}")
                self.assertEqual(audit["violations"], [])

                with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
                    doc_xml = zf.read("word/document.xml").decode("utf-8")
                    self.assertNotIn("【起草说明】", doc_xml)
                    self.assertNotIn("具体联系人电话", doc_xml)

    def test_zero_width_and_control_chars_stripped(self):
        dirty_lines = [
            "关于\u200b通知\u200c的\u200d说明\u2060\ufeff",
            "各部门：",
            "正文\u200b内容\x07在此。",
        ]
        raw, _ = build_docx.build_docx_bytes(dirty_lines, layout="白头")
        audit = audit_clean_docx.audit_docx(raw)
        self.assertTrue(audit["clean"], audit["violations"])

    def test_auditor_catches_tainted_docx(self):
        raw, _ = build_docx.build_docx_bytes(["测试标题", "正文段落。"], layout="白头")
        # Inject docProps/core.xml and tblCaption into a copy
        tainted = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(tainted, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "word/document.xml":
                    s = data.decode("utf-8").replace("</w:body>", '<w:p><w:r><w:t>\u200b</w:t></w:r></w:p></w:body>')
                    data = s.encode("utf-8")
                zout.writestr(item.filename, data)
            zout.writestr("docProps/core.xml", b"<coreProperties><dc:creator>python-docx</dc:creator></coreProperties>")
        res = audit_clean_docx.audit_docx(tainted.getvalue())
        self.assertFalse(res["clean"])
        joined = "\n".join(res["violations"])
        self.assertIn("docProps/core.xml", joined)
        self.assertIn("U+200B", joined)


if __name__ == "__main__":
    unittest.main()
