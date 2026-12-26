#!/usr/bin/env python3
"""Print one line per new comment operation in a review_server.py store, for a Monitor / tail loop.

Usage:
  watch_comments.py STORE            e.g. SITE/.reviews/comments.jsonl
  watch_comments.py STORE --once     print what is already there and exit (no waiting)
  watch_comments.py STORE --ignore-author NAME [--ignore-author NAME2]
                                     leave out comments, replies and resolutions made by NAME
                                     (exact match). Use it for your own name, so your replies
                                     do not come back to you as new comments.

Lines written before the watcher starts are skipped (except with --once).
Output:
  [comment] /page.html | label | author: text | quote: ... | id=<comment id>   (the id a reply names as parent)
  [reply] /page.html | label | author: text | to=<parent id>
  [resolved] id=... by=...      [reopened] id=... by=...
Exit codes: 0 normal, 2 usage error (STORE's directory missing).
"""
import json, os, sys, time


def fmt(e):
    if e.get("op") == "add":
        c = e.get("c", {})
        if c.get("parent"):
            return ("[reply] %s | %s | %s: %s | to=%s" % (c.get("page", ""), c.get("label", "")[:60],
                    c.get("author") or "anonymous", c.get("text", "")[:300], c["parent"])).replace("\n", " ")
        q = (" | quote: " + c["quote"][:80]) if c.get("quote") else ""
        return ("[comment] %s | %s | %s: %s%s | id=%s" % (c.get("page", ""), c.get("label", "")[:60],
                c.get("author") or "anonymous", c.get("text", "")[:300], q, c.get("id", ""))).replace("\n", " ")
    if e.get("op") == "resolve":
        return "[%s] id=%s by=%s" % ("resolved" if e.get("resolved") else "reopened", e.get("id"), e.get("by", ""))
    return None


def who(e):
    return (e.get("c") or {}).get("author", "") if e.get("op") == "add" else e.get("by", "")


def main(argv):
    ignore, args, once, i = set(), [], False, 0
    while i < len(argv):
        a = argv[i]
        if a == "--once":
            once = True
        elif a == "--ignore-author":
            if i + 1 >= len(argv):
                print(__doc__, file=sys.stderr)
                return 2
            ignore.add(argv[i + 1])
            i += 1
        elif a.startswith("--"):
            print(__doc__, file=sys.stderr)
            return 2
        else:
            args.append(a)
        i += 1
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
                    e = json.loads(line)
                    s = None if who(e) in ignore else fmt(e)
                except Exception:
                    continue
                if s:
                    print(s, flush=True)
        if once:
            return 0
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
