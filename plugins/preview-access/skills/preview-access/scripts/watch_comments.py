#!/usr/bin/env python3
"""Print one line per new comment operation in a review_server.py store, for a Monitor / tail loop.

Usage:
  watch_comments.py STORE            e.g. SITE/.reviews/comments.jsonl
  watch_comments.py STORE --once     print what is already there and exit (no waiting)

Lines written before the watcher starts are skipped (except with --once).
Output:
  [comment] /page.html | label | author: text | quote: ...
  [resolved] id=... by=...      [reopened] id=... by=...
Exit codes: 0 normal, 2 usage error (STORE's directory missing).
"""
import json, os, sys, time


def fmt(e):
    if e.get("op") == "add":
        c = e.get("c", {})
        q = (" | quote: " + c["quote"][:80]) if c.get("quote") else ""
        return ("[comment] %s | %s | %s: %s%s" % (c.get("page", ""), c.get("label", "")[:60],
                c.get("author") or "anonymous", c.get("text", "")[:300], q)).replace("\n", " ")
    if e.get("op") == "resolve":
        return "[%s] id=%s by=%s" % ("resolved" if e.get("resolved") else "reopened", e.get("id"), e.get("by", ""))
    return None


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    once = "--once" in argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    store = args[0]
    if not os.path.isdir(os.path.dirname(os.path.abspath(store))):
        print(f"watch_comments: directory does not exist for {store}", file=sys.stderr)
        return 2
    open(store, "a").close()
    pos = 0 if once else os.path.getsize(store)
    while True:
        size = os.path.getsize(store)
        if size < pos:
            pos = 0
        if size > pos:
            with open(store, encoding="utf-8") as f:
                f.seek(pos)
                data = f.read()
                pos = f.tell()
            for line in data.splitlines():
                try:
                    s = fmt(json.loads(line))
                except Exception:
                    continue
                if s:
                    print(s, flush=True)
        if once:
            return 0
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
