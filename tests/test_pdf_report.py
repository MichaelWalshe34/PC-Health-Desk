"""Synthetic desktop export checks. The core-only suite imports no Qt modules."""
from importlib.util import find_spec
import os
import re
import unittest
from unittest.mock import patch

from report import DEMO, EMPTY
from results import Check, Table
from tests.demo import examples, SCAN

HAS_GUI = find_spec("PySide6") is not None and os.name == "nt"
if HAS_GUI:
    from PySide6.QtWidgets import QApplication
    from desktop import pdf_report


@unittest.skipUnless(HAS_GUI, "Requires Windows and requirements-gui.txt")
class PdfExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def render(self, checks, demo=True):
        """Record the rendered strings before Qt replaces them with font glyphs."""
        entries = []
        report = pdf_report._Report
        original_text, original_line = report.text, report.draw_line

        def text(doc, x, y, value, *args):
            entries.append((doc.page, value))
            original_text(doc, x, y, value, *args)

        def draw_line(doc, layout, index, x, y, color):
            self.assertLessEqual(y + 22, doc.bottom)
            line = layout.lineAt(index)
            # Test inputs here use only single-unit UTF-16 characters.
            first = line.textStart()
            entries.append((doc.page, layout.text()[first:first + line.textLength()]))
            original_line(doc, layout, index, x, y, color)

        with patch.object(report, "text", text), patch.object(report, "draw_line", draw_line):
            content = pdf_report.render(checks, SCAN, 4.5, demo)
        self.assertTrue(content.startswith(b"%PDF-"))
        self.assertTrue(content.rstrip().endswith(b"%%EOF"))
        self.assertNotIn(b"/JavaScript", content)
        self.assertNotIn(b"/URI", content)
        pages = len(re.findall(rb"/Type\s*/Page\b", content))
        self.assertEqual(pages, entries[-1][0])
        return [" ".join(value for page, value in entries if page == n)
                for n in range(1, pages + 1)]

    def test_demo_findings_coverage_readings_and_labels(self):
        checks = examples()
        pages = self.render(checks)
        self.assertGreater(len(pages), 1)
        for number, page in enumerate(pages, 1):
            self.assertIn(DEMO, page)
            self.assertIn(f"Page  {number:02d}", page)
        text = " ".join(pages)
        self.assertLess(text.index("Repeated Windows stop errors"), text.index("Low free space"))
        for value in ["0x0000009F", "Step 1", "Verify", "Confidence", "Evidence gap", "www.google.com"]:
            self.assertIn(value, text)
        for check in checks:
            self.assertIn(check.name, text)
            for table in check.tables:
                self.assertIn(table.title, text)

    def test_unavailable_check_without_invented_severity(self):
        check = Check("System information", "Unavailable.", "Could not check", gaps=["Access denied."])
        page, = self.render([check], demo=False)
        for value in (EMPTY, "4.5 seconds", "Could not check", "Access denied.", "1 skipped"):
            self.assertIn(value, page)
        self.assertNotIn(DEMO, page)
        self.assertNotIn("OK", page)

    def test_redaction_in_both_paragraphs_and_tables(self):
        secret = r"192.0.2.8 someone@example.invalid C:\Users\Alice\notes"
        checks = [Check("Test", secret, "Complete", tables=[
            Table("Devices", ["Name"], [[secret], ["<script>literal</script>"]])])]
        page, = self.render(checks)
        for value in ("192.0.2.8", "someone@", "Alice"):
            self.assertNotIn(value, page)
        self.assertEqual(page.count("[path]"), 2)
        self.assertIn("<script>literal</script>", page)

    def test_long_cell_and_rows_repeat_context(self):
        rows = [["A", "X" * 7000], *[[str(i), "Reading"] for i in range(90)], ["END", "Final result"]]
        pages = self.render([Check("History", "All entries", "Complete",
                                   tables=[Table("Events", ["Event", "Result"], rows)])])
        self.assertGreater(len(pages), 3)
        self.assertEqual(sum(page.count("X") for page in pages), 7000)
        for page in pages:
            self.assertIn("Events", page)
            self.assertIn("Result", page)
        self.assertIn("Final result", pages[-1])

    def test_malformed_table_is_rejected(self):
        with self.assertRaises(ValueError):
            pdf_report.render([Check("Test", "Invalid", "Partial",
                                     tables=[Table("Data", ["Item"], [["A", "B"]])])], SCAN, 1)
