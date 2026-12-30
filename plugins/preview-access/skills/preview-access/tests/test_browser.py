#!/usr/bin/env python3
"""The review loop on a spreadsheet, in a real browser: comment on a cell, save the file, see the page follow.
Needs Playwright with Chromium; skipped without it."""
import json, os, shutil, subprocess, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path[:0] = [SCRIPTS, HERE]
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
import review_server  # noqa: E402
from test_xlsx_page import BOOK, workbook  # noqa: E402

HUB = os.path.join(SCRIPTS, "preview_hub.py")


class Quiet(ThreadingHTTPServer):
    def handle_error(self, *a):
        pass  # the browser drops connections when the page reloads


@unittest.skipUnless(sync_playwright, "Playwright is not installed")
class Loop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out, self.src = os.path.join(self.tmp, "hub"), os.path.join(self.tmp, "b.xlsx")
        self.build(1)
        self.store = os.path.join(self.tmp, "comments.jsonl")
        handler = review_server.make_handler(self.out, self.store)
        handler.log_message = lambda *a: None
        self.srv = Quiet(("127.0.0.1", 0), handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/" % self.srv.server_address[1]
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch()
        self.page = self.browser.new_page(viewport={"width": 1280, "height": 800})
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))

    def tearDown(self):
        self.browser.close()
        self.pw.stop()
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp)

    def build(self, a1, src=None):
        if not src:
            workbook(self.src, "<row r='1'><c r='A1'><v>%s</v></c></row><row r='2'><c r='B2'><v>7</v></c></row>" % a1)
        subprocess.run([sys.executable, HUB, self.out, src or self.src, "--no-excel"], check=True, capture_output=True, timeout=60)

    def panel(self):
        return self.page.locator("#rv-panel.rv-open").count() == 1

    def test_comment_edit_follow(self):
        g = self.page
        g.goto(self.url + "b-xlsx/")
        b2 = '[data-cid="S1/B2"]'
        g.click(b2)
        self.assertFalse(self.panel(), "one click selects, it does not open the panel")
        g.dblclick(b2)
        g.fill("#rv-text", "単位は？")
        g.click("#rv-send")
        g.wait_for_selector(b2 + ".rv-mark")
        with open(self.store, encoding="utf-8") as f:
            c = json.loads(f.readline())["c"]
        self.assertEqual((c["target"], c["label"], c["page"]), ("S1/B2", "S1!B2: 7", "/b-xlsx/"))
        w = subprocess.run([sys.executable, os.path.join(SCRIPTS, "watch_comments.py"), self.store, "--once"], capture_output=True, text=True)
        self.assertIn("S1!B2: 7", w.stdout)
        # the file is saved: the page follows by itself, with the panel still on the cell
        self.build(2)
        g.wait_for_selector('[data-cid="S1/A1"].ch', timeout=8000)
        g.wait_for_selector("#rv-panel.rv-open")
        self.assertIn("S1!B2", g.inner_text("#rv-lab"))
        # while a comment is being written the page waits and says so; reloading keeps the text
        g.fill("#rv-text", "書きかけ")
        self.build(3)
        g.wait_for_selector("#rv-stale:not([hidden])", timeout=8000)
        self.assertEqual(g.input_value("#rv-text"), "書きかけ")
        g.click("#rv-stale a")
        g.wait_for_function("document.querySelector('[data-cid=\"S1/A1\"]').textContent === '3' && document.querySelector('#rv-text').value === '書きかけ'")
        self.assertEqual(self.errors, [])

    def test_comment_follows_its_item_and_image_opens_full_window(self):
        d = os.path.join(self.out, "p")
        os.makedirs(d)
        svg = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 2 1'%3E%3Crect width='2' height='1'/%3E%3C/svg%3E"

        def write(*lis):
            with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
                f.write('<html><body><section id="s"><h2>H</h2><ul>%s</ul><img width="200" src="%s" alt="fig"></section></body></html>'
                        % ("".join("<li>%s</li>" % x for x in lis), svg))
        write("最初の項目", "費用を入れていない")
        g = self.page
        g.goto(self.url + "p/")
        g.locator("li .rv-i").nth(1).click()
        g.fill("#rv-text", "なぜ？")
        g.click("#rv-send")
        g.wait_for_selector(".rv-c")
        with open(self.store, encoding="utf-8") as f:
            cid = json.loads(f.readline())["c"]["id"]
        write("足した項目", "最初の項目", "費用を入れていない")
        g.goto(self.url + "p/?2#rvc=" + cid)
        g.wait_for_selector("li.rv-on")
        self.assertIn("費用を入れていない", g.inner_text("li.rv-on"))
        g.click("img")
        self.assertEqual(g.locator("#pz[open]").count(), 1)
        g.keyboard.press("Escape")
        self.assertEqual(g.locator("#pz[open]").count(), 0)
        self.assertTrue(self.panel(), "Esc closes the image, not the panel behind it")
        self.assertEqual(self.errors, [])

    def test_mark_in_the_text_beats_the_position_and_reaches_the_next_block(self):
        d = os.path.join(self.out, "m")
        os.makedirs(d)

        def write(body):
            with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
                f.write('<html><body><section id="s"><h2>H</h2>%s</section></body></html>' % body)
        write("<p>始めの文</p><p>直す前の文</p>")
        g, ids = self.page, []
        with open(self.store, "w", encoding="utf-8") as f:
            for n, target in enumerate(("s/p2", "s/pre1")):
                ids.append("abcdef000%d" % n)
                f.write(json.dumps({"op": "add", "id": ids[n], "c": {"id": ids[n], "ts": str(n), "page": "/m/", "target": target, "label": "H ／ 始めの文", "text": "t"}}) + "\n")
        write('<p>始めの文</p><p>別の文</p><ul><li>a</li><li><p><span id="rv-%s"></span>まるごと書き直した</p></li></ul>'
              '<p><span id="rv-%s"></span></p><pre>code</pre>' % tuple(ids))
        for cid, want in zip(ids, ("まるごと書き直した", "code")):
            g.goto(self.url + "m/?%s#rvc=%s" % (cid, cid))
            g.wait_for_selector(".rv-on")
            self.assertIn(want, g.inner_text(".rv-on"))
        self.assertEqual(self.errors, [])

    def test_opening_and_closing_the_panel_keeps_the_place(self):
        d = os.path.join(self.out, "t")
        os.makedirs(d)
        text = "読んでいる場所が動かないことを確かめる長い段落である。" * 14
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:  # a side bar that stays and is hidden when it gets tight
            f.write('<html class="x"><head><style>#quarto-sidebar{position:fixed;left:0;top:0;width:180px}main{margin-left:200px}</style></head><body>'
                    '<div id="quarto-sidebar"><ul><li>目次の行</li><li>二つ目</li></ul></div><main>%s</main></body></html>'
                    % "".join('<p id="p%d">%s</p>' % (i, text) for i in range(40)))
        g = self.page
        for w in (1280, 1000, 600):
            g.set_viewport_size({"width": w, "height": 800})
            g.goto(self.url + "t/")
            g.wait_for_selector("#rv-fab")
            g.evaluate("scrollTo(0, document.documentElement.scrollHeight / 2)")
            g.evaluate("""() => { const c = document.caretRangeFromPoint(400, 800 / 3); const r = document.createRange();
                r.setStart(c.startContainer, c.startOffset); r.setEnd(c.startContainer, c.startOffset + 1); window.r = r; }""")
            y = g.evaluate("r.getBoundingClientRect().top")
            for b in ("#rv-fab", "#rv-close"):
                g.click(b)
                g.wait_for_timeout(700)
                self.assertAlmostEqual(g.evaluate("r.getBoundingClientRect().top"), y, delta=40, msg="%s at %dpx" % (b, w))
        self.assertEqual(self.errors, [])

    def test_place_is_kept_inside_a_long_item_with_a_figure_in_view(self):
        d = os.path.join(self.out, "l")
        os.makedirs(d)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write('<html><body><ul><li>%s<div id="fig" style="height:420px;background:#ccc"></div><p>%s</p></li></ul></body></html>'
                    % ("<p>%s</p>" % ("折り返しの変わる長い文章。" * 40) * 30, "後ろの文章。" * 900))
        g = self.page
        g.goto(self.url + "l/")
        g.wait_for_selector("#rv-fab")
        g.evaluate("scrollBy(0, document.querySelector('#fig').getBoundingClientRect().top - 60)")
        top = lambda: g.evaluate("document.querySelector('#fig').getBoundingClientRect().top")
        y = top()
        for b in ("#rv-fab", "#rv-close"):
            g.click(b)
            g.wait_for_timeout(700)
            self.assertAlmostEqual(top(), y, delta=40, msg=b)

    def test_link_to_an_item_taller_than_the_window_shows_its_beginning(self):
        d = os.path.join(self.out, "j")
        os.makedirs(d)
        ids = ["abcdef100%d" % i for i in range(2)]
        long = "画面に収まらない長い項目の文章。" * 300
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write('<html><body>%s<ul><li><span id="rv-%s"></span>長い項目。%s</li><li><span id="rv-%s"></span>短い項目</li></ul>%s</body></html>'
                    % ("<p>前の段落</p>" * 60, ids[0], long, ids[1], "<p>後の段落</p>" * 60))
        with open(self.store, "w", encoding="utf-8") as f:
            for i in ids:
                f.write(json.dumps({"op": "add", "id": i, "c": {"id": i, "ts": "1", "page": "/j/", "target": "s/li1", "label": "x", "text": "t"}}) + "\n")
        g = self.page
        for w in (1400, 1000, 390):
            g.set_viewport_size({"width": w, "height": 800})
            for i, (lo, hi) in zip(ids, ((60, 200), (300, 500))):
                g.goto(self.url + "j/?%d%s#rvc=%s" % (w, i, i))
                g.wait_for_selector(".rv-on")
                g.wait_for_timeout(700)
                y = g.evaluate("document.querySelector('.rv-on').getBoundingClientRect().top")
                self.assertTrue(lo <= y <= hi, "%s at %dpx: top at %d" % (i, w, y))
        self.assertEqual(self.errors, [])

    def test_place_is_held_until_a_slow_page_has_come_to_rest(self):
        d = os.path.join(self.out, "w")
        os.makedirs(d)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:  # the padding goes on changing for 1.2 s, as on a busy machine
            f.write('<html><head><style>html.rv-host{transition:padding-right 1.2s linear!important}</style></head><body>%s</body></html>'
                    % "".join('<p id="p%d">%s</p>' % (i, "幅が変わると折り返しも変わる段落。" * 40) for i in range(60)))
        g = self.page
        g.set_viewport_size({"width": 1000, "height": 800})
        g.goto(self.url + "w/#rv=p45")
        g.wait_for_selector(".rv-on")
        y = g.evaluate("document.querySelector('.rv-on').getBoundingClientRect().top")
        g.wait_for_timeout(2000)
        self.assertAlmostEqual(g.evaluate("document.querySelector('.rv-on').getBoundingClientRect().top"), y, delta=40)

    def test_sheets_frozen_cells_and_links(self):
        self.build(0, BOOK)
        g = self.page
        g.goto(self.url + "book-xlsx/#rv=" + "課題一覧/B40")
        g.wait_for_selector("#rv-panel.rv-open")
        self.assertTrue(g.is_visible('[data-cid="課題一覧/B40"]'), "a link to a cell opens its sheet")
        g.click("#rv-close")
        g.click("#tabs button:first-child")
        top = lambda: g.locator('[data-cid="売上計画/C3"]').bounding_box()["y"]
        before = top()
        g.eval_on_selector_all(".sh", "s => s[0].scrollTo(0, 150)")
        self.assertAlmostEqual(top(), before, delta=1, msg="a frozen row stays")
        g.click('[data-cid="売上計画/E4"]')
        self.assertIn("=C4+D4", g.inner_text("#fx"))
        g.keyboard.press("ArrowDown")
        self.assertEqual(g.inner_text("#ad"), "E5")
        g.click("#cm")
        self.assertTrue(self.panel())
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
