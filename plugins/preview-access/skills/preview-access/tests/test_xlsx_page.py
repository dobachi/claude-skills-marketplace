#!/usr/bin/env python3
"""Tests for scripts/xlsx_page.py and the spreadsheet side of preview_hub.py. Standard library only.

fixtures/hub/book.xlsx was written by a library: ruled form, merged cells, frozen panes, chart, picture, table, note,
conditional formatting, a hidden sheet, formulas without results. The other workbooks are written here as raw XML, to
hold what that library never writes (shared formulas, furigana, stored results, dates in the 1904 system).
PREVIEW_TEST_EXCEL=1 also runs the real Excel on the Windows side of WSL (about 10 s).
"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)
import xlsx_page as X  # noqa: E402

HUB = os.path.join(SCRIPTS, "preview_hub.py")
BOOK = os.path.join(HERE, "fixtures", "hub", "book.xlsx")
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


def workbook(path, rows, shared="", styles="", name="S1", before="", after="", pr=""):
    rel = lambda *t: '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>' % "".join(
        '<Relationship Id="rId%d" Type="%s" Target="%s"/>' % (i, REL + k, v) for i, (k, v) in enumerate(t, 1))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("_rels/.rels", rel(("officeDocument", "xl/workbook.xml")))
        z.writestr("xl/workbook.xml", '<workbook %s>%s<sheets><sheet name="%s" sheetId="1" r:id="rId1"/></sheets></workbook>' % (NS, pr, name))
        z.writestr("xl/_rels/workbook.xml.rels", rel(("worksheet", "worksheets/sheet1.xml"), ("sharedStrings", "sharedStrings.xml"), ("styles", "styles.xml")))
        z.writestr("xl/sharedStrings.xml", "<sst %s>%s</sst>" % (NS, shared))
        z.writestr("xl/styles.xml", "<styleSheet %s>%s</styleSheet>" % (NS, styles))
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet %s>%s<sheetData>%s</sheetData>%s</worksheet>" % (NS, before, rows, after))


class Formats(unittest.TestCase):
    def test_numbers_read_as_in_excel(self):
        for v, code, want in [
            (1234567.891, "#,##0", "1,234,568"), (0.5, "0%", "50%"), (0.12345, "0.0%", "12.3%"), (-1234, "#,##0;[Red]▲#,##0", "▲1,234"),
            (0, '#,##0;-#,##0;"-"', "-"), (2.5, "0", "3"), (1.005, "0.00", "1.01"), (5, "000", "005"), (0.1 + 0.2, "General", "0.3"),
            (12345678, "#,##0,", "12,346"), (-5, "¥#,##0", "-¥5"), (3, '0"件"', "3件"), (1.5, "0.##", "1.5"), (1234.5, "0.00E+00", "1.23E+03"),
            (-0.4, "0", "0"), (1e20, "General", "1E+20"), (7, "[>=5]\"多\"0;0", "多7"), (3, "", "3"), (5, '0" 円";;', "5 円"), (0, "0;0;", ""),
            (1234, "[$¥-411]#,##0", "¥1,234"), (100, "General\"%\"", "100%")]:
            self.assertEqual(X.show(v, code)[0], want, (v, code))
        self.assertEqual(X.show(-1, "0;[Red]0"), ("1", "#ff0000"))

    def test_dates(self):
        for v, code, want in [
            (46384, "yyyy/m/d", "2026/12/28"), (46384, '[$-411]ggge"年"m"月"d"日"', "令和8年12月28日"), (46384, "yyyy-mm-dd(aaa)", "2026-12-28(月)"),
            (46384.75, "h:mm AM/PM", "6:00 PM"), (46384.5208333333, "yyyy/m/d h:mm", "2026/12/28 12:30"), (1.5, "[h]:mm", "36:00"),
            (0.0006944444, "mm:ss", "01:00"), (46384, "d-mmm-yy", "28-Dec-26"), (43585, "ge.m.d", "H31.4.30"), (43586, "ggge", "令和1"), (1, "yyyy/m/d", "1900/1/1"), (46384, "YYYY/MM/DD", "2026/12/28")]:
            self.assertEqual(X.show(v, code)[0], want, (v, code))
        self.assertEqual(X.show(0, "yyyy/m/d", True)[0], "1904/1/1")

    def test_shared_formula_moves_only_relative_references(self):
        self.assertEqual(X.shift('SUM(A1:$B$2)&"A1"&LOG10(C3)&Sheet2!D4', 1, 1), 'SUM(B2:$B$2)&"A1"&LOG10(D4)&Sheet2!E5')
        self.assertEqual(X.shift("A1", -1, 0), "#REF!")

    def test_the_heavier_of_two_neighbouring_rules_wins(self):
        self.assertEqual(X.stronger("1px dotted #000", "3px double #000"), "3px double #000")
        self.assertEqual(X.stronger("1px solid #000", None), "1px solid #000")
        self.assertIsNone(X.stronger(None, None))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "hub")
        self.src = os.path.join(self.tmp, "b.xlsx")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def hub(self, *args):
        return subprocess.run([sys.executable, HUB, self.out, *args], capture_output=True, text=True, timeout=120)

    def page(self, slug="b-xlsx"):
        with open(os.path.join(self.out, slug, "index.html"), encoding="utf-8") as f:
            return f.read()

    def cell(self, page, cid):
        m = re.search(r'<td[^>]*data-cid="%s"[^>]*>.*?</td>' % re.escape(cid), page, re.S)
        self.assertTrue(m, "no cell " + cid)
        return m.group(0)


class Pages(Base):
    def test_library_book(self):
        r = self.hub(BOOK, "--no-excel")
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.page("book-xlsx")
        self.assertNotIn("secret-hidden", p, "a hidden sheet must not leak into the page")
        self.assertIn("シート 1", p)
        self.assertNotIn("<script>alert", p)
        self.assertIn("&lt;script&gt;alert(1)", p)
        self.assertIn('rowspan="2"', self.cell(p, "売上計画/A4"))
        self.assertIn("▲1,250,000", self.cell(p, "売上計画/D6"))
        self.assertIn('data-f="=C4+D4"', self.cell(p, "売上計画/E4"))
        self.assertIn("昨年実績", self.cell(p, "売上計画/C4"))
        self.assertIn("条件付き書式", p)
        self.assertNotIn('data-cid="課題一覧/A5"', p, "a hidden row is left out")
        k = re.search(r"\bs\d+", self.cell(p, "売上計画/B7")).group(0)
        self.assertRegex(p, r"td\.%s\{[^}]*border-bottom:3px double" % k)
        self.assertIn('class="sh ng" data-name="課題一覧"', p, "gridlines switched off in the file stay off")
        self.assertTrue(os.path.isfile(os.path.join(self.out, "book-xlsx", "img-1.png")))

    def test_what_only_excel_writes(self):
        shared = "<si><t>東京</t><rPh sb='0' eb='2'><t>トウキョウ</t></rPh></si><si><r><t>普通</t></r><r><rPr><b/><color rgb='FFFF0000'/></rPr><t>赤</t></r></si>"
        rows = ("<row r='1'><c r='A1' t='s'><v>0</v></c><c r='B1' t='s'><v>1</v></c><c r='C1' t='b'><v>1</v></c><c r='D1' t='e'><v>#N/A</v></c></row>"
                "<row r='2'><c r='A2'><v>2</v></c><c r='B2'><f t='shared' ref='B2:B3' si='0'>A2*$A$2</f><v>4</v></c></row>"
                "<row r='3'><c r='A3'><v>3</v></c><c r='B3'><f t='shared' si='0'/><v>6</v></c><c r='C3' t='str'><f>\"\"</f><v></v></c></row>")
        workbook(self.src, rows, shared)
        self.assertEqual(self.hub(self.src).returncode, 0)
        p = self.page()
        self.assertNotIn("トウキョウ", p, "furigana is not cell text")
        self.assertIn("color:#FF0000", self.cell(p, "S1/B1"))
        self.assertIn('data-f="=A3*$A$2"', self.cell(p, "S1/B3"))
        self.assertIn(">6<", self.cell(p, "S1/B3"))
        self.assertNotIn("数式の計算結果", p)
        self.assertNotIn("no stored result", p, "a formula that returns an empty text has its result")

    def test_rebuild_marks_what_changed_and_keeps_the_mark(self):
        one = lambda a, b: "<row r='1'><c r='A1'><v>%s</v></c><c r='B1'><v>%s</v></c></row>" % (a, b)
        workbook(self.src, one(1, 5))
        self.hub(self.src)
        self.assertNotIn('id="chg"', self.page())
        workbook(self.src, one(2, 5))
        self.hub(self.src)
        for _ in range(2):  # a rebuild without a change keeps pointing at the last one
            p = self.page()
            self.assertIn('data-old="was: 1"', self.cell(p, "S1/A1"))
            self.assertNotIn("data-old", self.cell(p, "S1/B1"))
            self.assertIn("S1!A1: 1 → 2", p)
            self.hub(self.src)

    def test_long_sheet_is_cut_and_says_so(self):
        workbook(self.src, "".join("<row r='%d'><c r='A%d'><v>%d</v></c></row>" % (i, i, i) for i in range(1, 301)))
        self.hub(self.src, "--max-rows", "100")
        p = self.page()
        self.assertIn("only the first 100 rows", p)
        self.assertNotIn('data-cid="S1/A101"', p)

    def test_csv_in_the_encoding_excel_writes(self):
        src = os.path.join(self.tmp, "一覧.csv")
        with open(src, "wb") as f:
            f.write('品目,数\r\n"りんご\n青",12\r\n'.encode("cp932"))
        self.assertEqual(self.hub(src).returncode, 0)
        with open(os.path.join(self.out, ".hub.json"), encoding="utf-8") as f:
            slug = json.load(f)["entries"][0]["slug"]
        self.assertIn("りんご", self.cell(self.page(slug), "一覧/A2"))

    # defect
    def test_not_a_workbook_exits_1(self):
        for data in (b"plain text", b"\xd0\xcf\x11\xe0 encrypted"):
            with open(self.src, "wb") as f:
                f.write(data)
            r = self.hub(self.src)
            self.assertEqual(r.returncode, 1)
            self.assertIn("password", r.stderr)

    def test_broken_xml_exits_1(self):
        workbook(self.src, "<row r='1'><c></row>")
        r = self.hub(self.src)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)

    # precondition
    def test_watch_and_max_rows_usage(self):
        self.assertEqual(self.hub("--watch", "--title", "x").returncode, 2)
        self.assertEqual(self.hub(BOOK, "--max-rows", "0").returncode, 2)

    def test_watch_rebuilds_after_a_save(self):
        workbook(self.src, "<row r='1'><c r='A1'><v>1</v></c></row>")
        w = subprocess.Popen([sys.executable, HUB, self.out, self.src, "--watch"], stdout=subprocess.PIPE, text=True)
        try:
            for line in w.stdout:
                if line.startswith("watching"):
                    break
            workbook(self.src, "<row r='1'><c r='A1'><v>42</v></c></row>")
            end = time.time() + 15
            while time.time() < end and "1 → 42" not in self.page():
                time.sleep(.3)
            self.assertIn("1 → 42", self.page())
        finally:
            w.terminate()
            w.wait()
            w.stdout.close()

    @unittest.skipUnless(os.environ.get("PREVIEW_TEST_EXCEL"), "PREVIEW_TEST_EXCEL is not set")
    def test_real_excel_computes_draws_and_colours(self):
        r = self.hub(BOOK)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        p = self.page("book-xlsx")
        self.assertIn("27,500,000", self.cell(p, "売上計画/E4"))
        k = re.search(r"\bs\d+", self.cell(p, "売上計画/F4")).group(0)
        self.assertRegex(p, r"td\.%s\{[^}]*background-color:#FFC7CE" % k)
        self.assertNotIn("再現しないもの", p)
        self.assertEqual(p.count("<img "), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
