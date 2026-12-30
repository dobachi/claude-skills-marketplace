#!/usr/bin/env python3
"""Tests for scripts/review_server.py and scripts/watch_comments.py. Standard library only.

Three directions:
  clean       - pages are served with the layer, comments round-trip with their history
  defect      - empty / oversized / malformed / unknown-id requests are refused; the store is never served
  precondition- a missing directory or an unwritable store exits 2
"""
import json, os, shutil, subprocess, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)
import review_server  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "site")


def req(base, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.site = os.path.join(self.tmp, "site")
        shutil.copytree(FIX, self.site)
        self.store = os.path.join(self.site, ".reviews", "comments.jsonl")
        os.makedirs(os.path.dirname(self.store))
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), review_server.make_handler(self.site, self.store))
        self.srv.RequestHandlerClass.log_message = lambda *a: None
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp)

    # clean
    def test_html_gets_layer_before_body_end(self):
        st, h, b = req(self.base, "/")
        self.assertEqual(st, 200)
        self.assertIn("no-store", h["Cache-Control"])
        self.assertIn(review_server.TAG + b"</body>", b)
        with open(os.path.join(self.site, "index.html"), "rb") as f:
            self.assertNotIn(b"/_review/", f.read(), "the file on disk must not change")

    def test_page_without_body_end_still_gets_layer(self):
        st, _, b = req(self.base, "/docs/plain.html")
        self.assertEqual(st, 200)
        self.assertTrue(b.endswith(review_server.TAG))

    def test_non_html_untouched_and_assets_served(self):
        _, _, b = req(self.base, "/data.json")
        self.assertEqual(b.strip(), b'{"not":"html"}')
        for p in ("/_review/layer.js", "/_review/layer.css", "/_review/zoom.js"):
            self.assertIn(p.encode(), review_server.TAG)
            st, _, b = req(self.base, p)
            self.assertEqual(st, 200)
            self.assertGreater(len(b), 500)

    def test_open_panel_pushes_the_page_only_on_wide_screens(self):
        css = req(self.base, "/_review/layer.css")[2].decode()
        js = req(self.base, "/_review/layer.js")[2].decode()
        wide = css[css.index("@media screen and (min-width:900px)"):]
        self.assertIn("html.rv-push{", wide)
        self.assertNotIn("html.rv-push{", css[:css.index("@media screen and (min-width:900px)")])
        self.assertIn("var(--rv-w,420px)", wide)
        self.assertIn("'rv-push'", js)

    def test_dir_without_slash_redirects(self):
        st, _, _ = req(self.base, "/docs/plain.html")
        self.assertEqual(st, 200)

    def test_comment_roundtrip_with_history_and_page_scope(self):
        st, _, b = req(self.base, "/_review/api/comments", {"page": "/", "target": "summary/li1", "label": "まとめ ／ 箇条 1", "text": "直す", "author": "x"})
        self.assertEqual(st, 200)
        c = json.loads(b)
        req(self.base, "/_review/api/comments", {"page": "/docs/plain.html", "target": "_page", "text": "other page"})
        self.assertEqual(req(self.base, "/_review/api/comments/resolve", {"id": c["id"], "resolved": True, "author": "y"})[0], 200)
        self.assertEqual(req(self.base, "/_review/api/comments/resolve", {"id": c["id"], "resolved": False, "author": "z"})[0], 200)
        _, _, b = req(self.base, "/_review/api/comments?page=/")
        got = json.loads(b)
        self.assertEqual(len(got), 1)
        self.assertFalse(got[0]["resolved"])
        self.assertEqual([h["op"] for h in got[0]["history"]], ["add", "resolve", "reopen"])
        self.assertEqual([h["by"] for h in got[0]["history"]], ["x", "y", "z"])
        self.assertEqual(len(json.loads(req(self.base, "/_review/api/comments")[2])), 2)
        with open(self.store, encoding="utf-8") as f:
            self.assertEqual(len(f.readlines()), 4, "append-only: every operation is one line")

    def test_reply_lands_on_parent_thread(self):
        _, _, b = req(self.base, "/_review/api/comments", {"page": "/", "target": "summary/li1", "label": "L1", "text": "q", "author": "r"})
        parent = json.loads(b)
        # the client sends a wrong page and target on purpose: the server must use the parent's
        st, _, b = req(self.base, "/_review/api/comments", {"parent": parent["id"], "page": "/other.html", "target": "wrong/p9", "label": "X", "text": "a", "author": "Claude"})
        self.assertEqual(st, 200)
        rep = json.loads(b)
        self.assertEqual((rep["page"], rep["target"], rep["label"], rep["parent"]), ("/", "summary/li1", "L1", parent["id"]))
        got = json.loads(req(self.base, "/_review/api/comments?page=/")[2])
        self.assertEqual(len(got), 1, "a reply is not a top-level comment")
        self.assertEqual([r["text"] for r in got[0]["replies"]], ["a"])
        self.assertEqual(req(self.base, "/_review/api/comments/resolve", {"id": rep["id"]})[0], 404, "a reply is resolved with its thread, not alone")

    def test_anchor_and_reply_at_are_kept_and_bounded(self):
        an = {"text": "x" * 999, "prev": "前", "next": None, "junk": "z"}
        c = json.loads(req(self.base, "/_review/api/comments", {"page": "/", "target": "s/li1", "text": "t", "anchor": an})[2])
        self.assertEqual(c["anchor"], {"text": "x" * 400, "prev": "前", "next": ""})
        r = json.loads(req(self.base, "/_review/api/comments", {"parent": c["id"], "text": "fixed", "at": "新しい本文", "mark": True})[2])
        self.assertEqual((r["at"], r["mark"]), ("新しい本文", True))
        d = json.loads(req(self.base, "/_review/api/comments", {"page": "/", "target": "s", "text": "t", "anchor": "bad"})[2])
        self.assertNotIn("anchor", d)

    def test_layer_js_carries_the_anchor_finder(self):
        self.assertIn(b"const RVAnchor", req(self.base, "/_review/layer.js")[2])

    def test_reply_to_unknown_parent_refused(self):
        self.assertEqual(req(self.base, "/_review/api/comments", {"parent": "nope", "text": "a"})[0], 404)
        self.assertFalse(os.path.exists(self.store) and os.path.getsize(self.store), "refused requests must not write")

    # defect
    def test_store_and_dotfiles_never_served(self):
        req(self.base, "/_review/api/comments", {"page": "/", "target": "t", "text": "secret"})
        for p in ("/.reviews/comments.jsonl", "/.reviews/", "/%2Ereviews/comments.jsonl", "/docs/../.reviews/comments.jsonl"):
            st, _, b = req(self.base, p)
            self.assertNotEqual(st, 200, p)
            self.assertNotIn(b"secret", b, p)

    def test_bad_requests_refused(self):
        self.assertEqual(req(self.base, "/_review/api/comments", {"text": "  "})[0], 400)
        self.assertEqual(req(self.base, "/_review/api/comments", raw=b"{not json")[0], 400)
        self.assertEqual(req(self.base, "/_review/api/comments", raw=b"[1,2]")[0], 400)
        self.assertEqual(req(self.base, "/_review/api/comments", raw=b"x" * 30000)[0], 413)
        self.assertEqual(req(self.base, "/_review/api/comments/resolve", {"id": "nope"})[0], 404)
        self.assertEqual(req(self.base, "/_review/api/other", {"a": 1})[0], 404)
        self.assertFalse(os.path.exists(self.store) and os.path.getsize(self.store), "refused requests must not write")

    def test_corrupt_store_line_is_skipped(self):
        with open(self.store, "a", encoding="utf-8") as f:
            f.write("garbage\n")
        req(self.base, "/_review/api/comments", {"page": "/", "target": "t", "text": "ok"})
        self.assertEqual(len(json.loads(req(self.base, "/_review/api/comments")[2])), 1)


class Cli(unittest.TestCase):
    def run_py(self, *args):
        return subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=20)

    def test_missing_dir_exits_2(self):
        r = self.run_py(os.path.join(SCRIPTS, "review_server.py"), "/nonexistent/dir/xyz", "--port", "0")
        self.assertEqual(r.returncode, 2)

    def test_unwritable_store_exits_2(self):
        r = self.run_py(os.path.join(SCRIPTS, "review_server.py"), FIX, "--port", "0", "--store", "/proc/nope/comments.jsonl")
        self.assertEqual(r.returncode, 2)

    def test_watch_once_prints_events(self):
        tmp = tempfile.mkdtemp()
        try:
            s = os.path.join(tmp, "c.jsonl")
            with open(s, "w", encoding="utf-8") as f:
                f.write(json.dumps({"op": "add", "id": "a1", "c": {"id": "a1", "page": "/", "label": "L", "text": "hello\nworld", "author": ""}}) + "\n")
                f.write(json.dumps({"op": "resolve", "id": "a1", "resolved": True, "by": "y"}) + "\n")
            r = self.run_py(os.path.join(SCRIPTS, "watch_comments.py"), s, "--once")
            self.assertEqual(r.returncode, 0)
            lines = r.stdout.splitlines()
            self.assertEqual(lines[0], "[comment] / | L | anonymous: hello world | id=a1")
            self.assertEqual(lines[1], "[resolved] id=a1 by=y")
        finally:
            shutil.rmtree(tmp)

    def test_watch_ignores_named_author_and_shows_replies(self):
        tmp = tempfile.mkdtemp()
        try:
            s = os.path.join(tmp, "c.jsonl")
            with open(s, "w", encoding="utf-8") as f:
                for e in ({"op": "add", "id": "a1", "c": {"id": "a1", "page": "/", "label": "L", "text": "q", "author": ""}},
                          {"op": "add", "id": "b1", "c": {"id": "b1", "parent": "a1", "page": "/", "label": "L", "text": "mine", "author": "Claude"}},
                          {"op": "add", "id": "b2", "c": {"id": "b2", "parent": "a1", "page": "/", "label": "L", "text": "theirs", "author": "r"}},
                          {"op": "resolve", "id": "a1", "resolved": True, "by": "Claude"}):
                    f.write(json.dumps(e) + "\n")
            r = self.run_py(os.path.join(SCRIPTS, "watch_comments.py"), s, "--once", "--ignore-author", "Claude")
            self.assertEqual(r.returncode, 0)
            self.assertEqual(r.stdout.splitlines(), ["[comment] / | L | anonymous: q | id=a1", "[reply] / | L | r: theirs | to=a1"])
            self.assertEqual(self.run_py(os.path.join(SCRIPTS, "watch_comments.py"), s, "--once", "--ignore-author").returncode, 2)
            self.assertEqual(self.run_py(os.path.join(SCRIPTS, "watch_comments.py"), s, "--bogus").returncode, 2)
        finally:
            shutil.rmtree(tmp)

    def test_watch_missing_dir_exits_2(self):
        r = self.run_py(os.path.join(SCRIPTS, "watch_comments.py"), "/nonexistent/dir/c.jsonl", "--once")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
