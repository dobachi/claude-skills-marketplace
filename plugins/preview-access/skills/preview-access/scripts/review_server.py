#!/usr/bin/env python3
"""Serve a directory of static HTML and let reviewers comment on any item of any page.

Usage:
  review_server.py DIR [--addr 127.0.0.1] [--port 8790] [--store PATH]

What it does:
  - Serves DIR like `python3 -m http.server`, with Cache-Control: no-store
    (so a reload always shows the latest build).
  - Every HTML page it serves gets the comment layer injected before </body>
    (/_review/layer.css and /_review/layer.js). The files on disk are not changed.
  - The same injection adds /_review/zoom.js: clicking an image shows it over the whole window.
  - Comments are stored append-only in STORE (default DIR/.reviews/comments.jsonl):
    one JSON line per operation (add, resolve, reopen). Nothing is ever deleted,
    so the file is the history.
  - A reply names its parent comment's id. The server copies page, target and label
    from the parent, so a reply cannot land on the wrong item. Replies belong to the
    parent's thread: they are listed under it and resolved with it.
  - HTML responses carry an ETag made from the file's time and size. The layer polls it and offers
    a reload when the page was rebuilt; a page with data-rv-live on <html> reloads by itself,
    unless a comment is being written.
  - A comment may carry "anchor" {text, prev, next}: what the item and its neighbours said when it
    was written. The layer uses it to find the item again after the page is edited. A reply may carry
    "at", a piece of the item's new text: the thread then points there. "mark": true says the
    comment's id was written into the source (comment_marks.py): a mark in the page beats all else.
  - Any path segment starting with "." (the store included) is never served.

API (JSON):
  GET  /_review/api/comments[?page=/path.html]   current state, oldest first, each with "history" and "replies"
  POST /_review/api/comments           {page, target, label, quote, text, author[, anchor]}
  POST /_review/api/comments           {parent: <comment id>, text, author[, at, mark]}     a reply (404 if no such comment)
  POST /_review/api/comments/resolve   {id, resolved: true|false, author}

Exit codes: 0 normal stop, 2 usage error (DIR missing, store not writable).
Standard library only.
"""
import argparse, json, os, sys, threading, time, uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = {"/_review/layer.js": (("review_anchor.js", "review_layer.js"), "application/javascript; charset=utf-8"),
          "/_review/zoom.js": (("image_zoom.js",), "application/javascript; charset=utf-8"),
          "/_review/layer.css": (("review_layer.css",), "text/css; charset=utf-8")}
TAG = (b'<link rel="stylesheet" href="/_review/layer.css"><script src="/_review/layer.js" defer></script>'
       b'<script src="/_review/zoom.js" defer></script>')
LOCK = threading.Lock()
MAXLEN = 4000


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load(store, page=None):
    items = {}
    if os.path.exists(store):
        with open(store, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                if e.get("op") == "add" and isinstance(e.get("c"), dict):
                    c = e["c"]
                    if c.get("parent"):
                        if c["parent"] in items:
                            items[c["parent"]]["replies"].append(c)
                        continue
                    items[c["id"]] = {**c, "resolved": False, "replies": [],
                                      "history": [{"op": "add", "ts": c["ts"], "by": c.get("author", "")}]}
                elif e.get("op") == "resolve" and e.get("id") in items:
                    it = items[e["id"]]
                    it["resolved"] = bool(e.get("resolved"))
                    it["history"].append({"op": "resolve" if it["resolved"] else "reopen",
                                          "ts": e.get("ts", ""), "by": e.get("by", "")})
    out = sorted(items.values(), key=lambda c: c["ts"])
    if page is not None:
        out = [c for c in out if c.get("page", "") == page]
    return out


def append(store, e):
    with LOCK, open(store, "a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")


def make_handler(root, store):
    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=root, **k)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def _send(self, code, body, ctype, extra=None):
            self.send_response(code)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _hidden(self, path):
            return any(seg.startswith(".") for seg in unquote(path).split("/") if seg)

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            u = urlsplit(self.path)
            p = u.path
            if p == "/_review/api/comments":
                q = parse_qs(u.query)
                return self._json(200, load(store, q["page"][0] if "page" in q else None))
            if p in ASSETS:
                names, ctype = ASSETS[p]
                body = b""
                for name in names:
                    with open(os.path.join(HERE, name), "rb") as f:
                        body += f.read()
                return self._send(200, body, ctype)
            if self._hidden(p):
                return self._json(404, {"error": "not found"})
            fs = self.translate_path(p)
            if os.path.isdir(fs):
                if not p.endswith("/"):
                    self.send_response(301)
                    self.send_header("Location", p + "/" + (("?" + u.query) if u.query else ""))
                    self.end_headers()
                    return
                fs = os.path.join(fs, "index.html")
            if fs.lower().endswith((".html", ".htm")) and os.path.isfile(fs):
                with open(fs, "rb") as f:
                    b = f.read()
                i = b.lower().rfind(b"</body>")
                b = (b[:i] + TAG + b[i:]) if i >= 0 else (b + TAG)
                st = os.stat(fs)
                return self._send(200, b, "text/html; charset=utf-8", {"ETag": '"%x-%x"' % (st.st_mtime_ns, st.st_size)})
            return super().do_GET()

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 20000:
                return self._json(413, {"error": "too large"})
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
                assert isinstance(d, dict)
            except Exception:
                return self._json(400, {"error": "bad json"})
            p = urlsplit(self.path).path
            if p == "/_review/api/comments":
                text = str(d.get("text", "")).strip()
                if not text:
                    return self._json(400, {"error": "empty"})
                parent = str(d.get("parent", "") or "")
                c = {"id": uuid.uuid4().hex[:10], "ts": now(), "page": str(d.get("page", ""))[:300],
                     "target": str(d.get("target", ""))[:120], "label": str(d.get("label", ""))[:200],
                     "quote": str(d.get("quote", ""))[:600], "text": text[:MAXLEN],
                     "author": str(d.get("author", ""))[:40]}
                if parent:
                    top = {x["id"]: x for x in load(store)}
                    if parent not in top:
                        return self._json(404, {"error": "no such comment"})
                    # a reply sits where its parent sits, whatever the client sent
                    c.update(parent=parent, page=top[parent].get("page", ""), target=top[parent].get("target", ""),
                             label=top[parent].get("label", ""), quote="")
                    if d.get("at"):
                        c["at"] = str(d["at"])[:300]
                    if d.get("mark") is True:
                        c["mark"] = True
                    append(store, {"op": "add", "id": c["id"], "c": c})
                    return self._json(200, c)
                an = d.get("anchor")
                if isinstance(an, dict):
                    c["anchor"] = {k: str(an.get(k) or "")[:n] for k, n in (("text", 400), ("prev", 200), ("next", 200))}
                append(store, {"op": "add", "id": c["id"], "c": c})
                return self._json(200, {**c, "resolved": False, "replies": [],
                                        "history": [{"op": "add", "ts": c["ts"], "by": c["author"]}]})
            if p == "/_review/api/comments/resolve":
                cid = str(d.get("id", ""))
                if cid not in {c["id"] for c in load(store)}:
                    return self._json(404, {"error": "no such comment"})
                append(store, {"op": "resolve", "id": cid, "resolved": bool(d.get("resolved", True)),
                               "ts": now(), "by": str(d.get("author", ""))[:40]})
                return self._json(200, {"ok": True})
            return self._json(404, {"error": "not found"})

        def log_message(self, fmt, *a):
            sys.stderr.write("%s %s %s\n" % (self.log_date_time_string(), self.client_address[0], fmt % a))

    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dir")
    ap.add_argument("--addr", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--store", help="comments file (default DIR/.reviews/comments.jsonl)")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.dir)
    if not os.path.isdir(root):
        print(f"review_server: not a directory: {a.dir}", file=sys.stderr)
        return 2
    store = os.path.abspath(a.store or os.path.join(root, ".reviews", "comments.jsonl"))
    try:
        os.makedirs(os.path.dirname(store), exist_ok=True)
        open(store, "a").close()
    except OSError as e:
        print(f"review_server: cannot write the store {store}: {e}", file=sys.stderr)
        return 2
    srv = ThreadingHTTPServer((a.addr, a.port), make_handler(root, store))
    print(f"serving {root} on http://{a.addr}:{srv.server_address[1]}/  comments -> {store}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
