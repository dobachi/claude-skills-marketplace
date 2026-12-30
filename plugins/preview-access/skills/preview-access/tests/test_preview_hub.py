#!/usr/bin/env python3
"""Tests for scripts/preview_hub.py. Standard library only.

Three directions:
  clean        - every format becomes an entry, the index links to all of them, a second run adds
                 and rebuilds without losing the others
  defect       - an input that cannot be converted exits 1 and stays out of the index;
                 a missing converter degrades or is reported, never a broken link
  precondition - no arguments, a missing input, a bad --link, an unknown --remove exit 2

Conversions that need pandoc or LibreOffice are skipped where the tool is absent.
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HUB = os.path.join(os.path.dirname(HERE), "scripts", "preview_hub.py")
FIX = os.path.join(HERE, "fixtures", "hub")
SITE = os.path.join(HERE, "fixtures", "site")
PANDOC = shutil.which("pandoc")
OFFICE = shutil.which("soffice") or shutil.which("libreoffice")
PDFTOPPM = shutil.which("pdftoppm")
DRAWIO = shutil.which("drawio") or shutil.which("draw.io")


def fx(name):
    return os.path.join(FIX, name)


class Hub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "hub")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def hub(self, *args, path=None):
        env = dict(os.environ)
        if path is not None:
            env["PATH"] = path
        return subprocess.run([sys.executable, HUB, self.out, *args], capture_output=True, text=True, timeout=300, env=env)

    def read(self, rel):
        with open(os.path.join(self.out, rel), encoding="utf-8") as f:
            return f.read()

    def entries(self):
        return json.loads(self.read(".hub.json"))["entries"]

    def assert_links_resolve(self):
        for e in self.entries():
            if e["kind"] == "link":
                continue
            target = os.path.join(self.out, e["href"])
            if e["href"].endswith("/"):
                target = os.path.join(target, "index.html")
            self.assertTrue(os.path.isfile(target), "index links to a missing file: " + e["href"])
            self.assertIn('href="%s"' % e["href"], self.read("index.html"))

    # clean
    def test_markdown_drawio_site_and_link(self):
        r = self.hub("設計メモ（改訂）::" + fx("memo.md"), fx("arch.drawio"), SITE,
                     "--link", "PR 12::https://example.com/pr/12", "--title", "レビュー用", "--base-url", "http://h:1/")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([e["kind"] for e in self.entries()], ["markdown", "diagram", "site", "link"])
        self.assert_links_resolve()
        index = self.read("index.html")
        for want in ("レビュー用", "設計メモ（改訂）", "https://example.com/pr/12", 'data-cid="memo-md"', "4 件"):
            self.assertIn(want, index)
        self.assertNotIn(FIX, index, "the index must not show absolute paths of this machine")
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "index\thttp://h:1/index.html")
        self.assertIn("memo-md\tmarkdown\t設計メモ（改訂）\thttp://h:1/memo-md/", lines)
        self.assertIn("../index.html", self.read("memo-md/index.html"), "every page links back to the index")

    def test_drawio_page_carries_the_diagram_escaped(self):
        self.assertEqual(self.hub(fx("arch.drawio"), "--drawio", "viewer", "--drawio-viewer", "https://v.example/viewer.js").returncode, 0)
        page = self.read("arch-drawio/index.html")
        self.assertIn('<script src="https://v.example/viewer.js">', page)
        self.assertIn("2 page(s)", page)
        attr = page.split('data-mxgraph="', 1)[1].split('"', 1)[0]
        import html
        cfg = json.loads(html.unescape(attr))
        with open(fx("arch.drawio"), encoding="utf-8") as f:
            self.assertEqual(cfg["xml"], f.read(), "the XML must survive the attribute unchanged")
        self.assertTrue(os.path.isfile(os.path.join(self.out, "arch-drawio", "source.drawio")))

    def test_second_run_adds_and_rebuilds_in_place(self):
        src = os.path.join(self.tmp, "note.md")
        with open(src, "w", encoding="utf-8") as f:
            f.write("# First\n")
        self.assertEqual(self.hub("ノート::" + src, fx("arch.drawio")).returncode, 0)
        with open(src, "w", encoding="utf-8") as f:
            f.write("# Second\n\nchanged body\n")
        self.assertEqual(self.hub(src, SITE).returncode, 0)
        es = self.entries()
        self.assertEqual([e["slug"] for e in es], ["note-md", "arch-drawio", "site"], "same source keeps its slug and place")
        self.assertEqual(es[0]["title"], "ノート", "a label given once is kept")
        self.assertIn("changed body", self.read("note-md/index.html"))
        self.assert_links_resolve()
        r = self.hub("--list")
        self.assertEqual(len(r.stdout.splitlines()), 4)

    def test_same_file_name_in_two_places_gets_two_entries(self):
        other = os.path.join(self.tmp, "x")
        os.makedirs(other)
        shutil.copy(fx("memo.md"), other)
        self.assertEqual(self.hub(fx("memo.md"), os.path.join(other, "memo.md")).returncode, 0)
        slugs = [e["slug"] for e in self.entries()]
        self.assertEqual(len(set(slugs)), 2)
        self.assert_links_resolve()

    def test_remove_drops_entry_and_its_folder(self):
        self.hub(fx("memo.md"), fx("arch.drawio"))
        self.assertEqual(self.hub("--remove", "memo-md").returncode, 0)
        self.assertEqual([e["slug"] for e in self.entries()], ["arch-drawio"])
        self.assertFalse(os.path.exists(os.path.join(self.out, "memo-md")))
        self.assertNotIn("memo-md", self.read("index.html"))

    def test_plain_files_are_copied_and_linked(self):
        pdf = os.path.join(self.tmp, "資料 v2.pdf")
        with open(pdf, "wb") as f:
            f.write(b"%PDF-1.4\n")
        self.assertEqual(self.hub(pdf).returncode, 0)
        e = self.entries()[0]
        self.assertEqual(e["kind"], "pdf")
        self.assertRegex(e["href"], r"^[A-Za-z0-9._/-]+$", "links stay ASCII whatever the file is called")
        self.assert_links_resolve()

    @unittest.skipUnless(PANDOC, "pandoc not installed")
    def test_docx_becomes_html(self):
        self.assertEqual(self.hub(fx("report.docx")).returncode, 0)
        page = self.read("report-docx/index.html")
        self.assertIn("本文の段落", page)
        self.assertIn("../index.html", page)

    @unittest.skipUnless(OFFICE and PDFTOPPM, "LibreOffice or pdftoppm not installed")
    def test_pptx_becomes_one_image_per_slide(self):
        r = self.hub(fx("deck.pptx"))
        self.assertEqual(r.returncode, 0, r.stderr)
        page = self.read("deck-pptx/index.html")
        self.assertIn('id="p1"', page)
        self.assertIn('id="p2"', page)
        self.assertNotIn('id="p3"', page)
        for f in ("img/s-001.jpg", "img/s-002.jpg", "deck.pdf"):
            self.assertTrue(os.path.getsize(os.path.join(self.out, "deck-pptx", f)) > 0, f)

    @unittest.skipUnless(DRAWIO, "draw.io desktop CLI not installed")
    def test_drawio_cli_writes_one_svg_per_page_and_no_online_script(self):
        r = self.hub(fx("arch.drawio"), "--drawio", "svg")
        self.assertEqual(r.returncode, 0, r.stderr)
        page = self.read("arch-drawio/index.html")
        self.assertNotIn("<script src", page, "an exported diagram must not depend on the network")
        for n, name in ((1, "全体"), (2, "詳細")):
            self.assertIn('id="p%d"' % n, page)
            self.assertIn(name, page)
            with open(os.path.join(self.out, "arch-drawio", "page-%d.svg" % n), encoding="utf-8") as f:
                self.assertIn("<svg", f.read(500))
        self.assertNotIn("online viewer", self.entries()[0]["note"])

    def test_drawio_svg_mode_without_cli_is_reported_and_auto_falls_back(self):
        r = self.hub(fx("arch.drawio"), "--drawio", "svg", path="")
        self.assertEqual(r.returncode, 1)
        self.assertIn("drawio", r.stderr)
        r = self.hub(fx("arch.drawio"), path="")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("data-mxgraph=", self.read("arch-drawio/index.html"))
        self.assertIn("online viewer", self.entries()[0]["note"])

    def test_made_pages_carry_image_zoom_and_copied_ones_are_untouched(self):
        self.assertEqual(self.hub(fx("memo.md"), fx("arch.drawio"), SITE, "--drawio", "viewer").returncode, 0)
        for rel in ("memo-md/index.html", "arch-drawio/index.html"):
            self.assertEqual(self.read(rel).count("window.__pzLoaded = true"), 1, rel)
        self.assertNotIn("__pzLoaded", self.read("site/index.html"))
        self.assertNotIn("__pzLoaded", self.read("index.html"))
        self.assertEqual([f for f in os.listdir(os.path.join(self.out, "memo-md")) if f.startswith(".")], [])

    # defect
    def test_unconvertible_input_exits_1_and_stays_out(self):
        r = self.hub(fx("memo.md"), fx("broken.drawio"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("NOT built", r.stderr)
        self.assertIn("broken.drawio", r.stderr)
        self.assertEqual([e["slug"] for e in self.entries()], ["memo-md"])
        self.assertNotIn("broken", self.read("index.html"))
        self.assertEqual([d for d in os.listdir(self.out) if d.startswith(".build-")], [], "no half-built folder left")

    def test_failed_rebuild_keeps_the_previous_build(self):
        src = os.path.join(self.tmp, "d.drawio")
        shutil.copy(fx("arch.drawio"), src)
        self.assertEqual(self.hub(src).returncode, 0)
        shutil.copy(fx("broken.drawio"), src)
        self.assertEqual(self.hub(src).returncode, 1)
        self.assertEqual(len(self.entries()), 1)
        self.assert_links_resolve()

    def test_without_converters_markdown_degrades_and_office_is_reported(self):
        r = self.hub(fx("plain.markdown"), fx("report.docx"), fx("deck.pptx"), path="")
        self.assertEqual(r.returncode, 1)
        self.assertEqual([e["slug"] for e in self.entries()], ["plain-markdown"])
        page = self.read("plain-markdown/index.html")
        self.assertIn("&lt;b&gt;angle&lt;/b&gt;", page, "text must be escaped, not run as HTML")
        self.assertEqual(r.stderr.count("NOT built"), 2)
        self.assertIn("LibreOffice", r.stderr)

    def test_directory_without_index_is_refused(self):
        self.assertEqual(self.hub(FIX).returncode, 1)
        self.assertEqual(self.entries(), [])

    # precondition
    def test_usage_errors_exit_2_and_write_nothing(self):
        for args in ([], [os.path.join(self.tmp, "nope.md")], ["--link", "no-url"], ["--link", "::https://x"],
                     ["--link", "L::ftp://x"], ["--remove", "nope"], [self.tmp]):
            r = self.hub(*args)
            self.assertEqual(r.returncode, 2, args)
            self.assertFalse(os.path.exists(os.path.join(self.out, "index.html")), args)


if __name__ == "__main__":
    unittest.main(verbosity=1)
