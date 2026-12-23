import unittest

from backend.app.services.DocumentExtractor import TextBlock
from backend.app.services.jd_analyzer import _build_sources, _tag_passages


class JDSectionTests(unittest.TestCase):
    def test_page_break_does_not_reset_requirements(self):
        blocks = [TextBlock("YÊU CẦU NĂNG LỰC & KINH NGHIỆM\nPython.", page_number=1),
                  TextBlock("English.\nĐIỂM CỘNG (ƯU TIÊN)\nDocker.", page_number=2)]
        sources = _build_sources(blocks)
        rows = _tag_passages(sources)
        self.assertEqual([r["section"] for r in rows], ["required", "required", "preferred"])
        self.assertEqual(sources[rows[1]["source_id"]].page_number, 2)
        self.assertEqual(rows[1]["text"], "English.")

    def test_only_routine_duties_removed(self):
        text = ("Engineer\nResponsibilities:\nBuild APIs. Must know SQL.\n"
                "Requirements:\nPython\nPreferred skills:\nGo")
        sources = _build_sources([TextBlock(text)])
        rows = _tag_passages(sources)
        self.assertEqual([r["section"] for r in rows],
                         ["unknown", "duties", "required", "preferred"])
        self.assertEqual(rows[1]["text"], "Must know SQL.")
        self.assertEqual(rows[1]["source_id"], "S3")
        for row in rows:
            self.assertEqual(row["text"], sources[row["source_id"]].text)

    def test_no_required_section_retains_all_passages(self):
        sources = _build_sources([TextBlock("Responsibilities\nBuild APIs. Maintain services.")])
        self.assertEqual([r["source_id"] for r in _tag_passages(sources)], list(sources))
