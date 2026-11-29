#!/usr/bin/env python3
"""preview_resolve.py — mark comments in a served `--comments` preview as resolved.

Moves a slide's open comment (status + text) into the slide's `history` in OUT/reviews/<id>.json,
the files preview_server.py serves. Open pages pick the change up on their next poll (5 s) and
show it in small text under the comment box, so the reviewer sees what was handled and how.

  preview_resolve.py OUT --page 8 --note "2 章から C7 を外した"   # one slide, by page number
  preview_resolve.py OUT --id t-c41b572536                       # one slide, by document id
  preview_resolve.py OUT --all --note "第 2 版で反映"             # every slide with an open comment
  preview_resolve.py OUT --list                                  # open comments and history, read-only

The page number is the one stored with the comment (the page it was written on). A record is
changed only when it has an open comment; resolving twice does nothing. The same history is what
the page's 完了 button writes, so both routes agree.
"""
import argparse
import datetime
import json
import os
import sys
import tempfile

HIST_FIELDS = ("comment", "status", "updated", "resolved", "note")


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def write(path, data):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def is_open(v):
    return bool(v.get("status") or str(v.get("comment") or "").strip())


def resolve(v, note, now):
    h = [x for x in (v.get("history") or []) if isinstance(x, dict)]
    e = {"comment": str(v.get("comment") or "").strip(), "status": str(v.get("status") or ""),
         "updated": str(v.get("updated") or ""), "resolved": now}
    if note:
        e["note"] = note
    h.append({k: e[k] for k in HIST_FIELDS if e.get(k)})
    v["history"], v["status"], v["comment"], v["updated"] = h, "", "", now
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", help="the preview folder (has reviews/)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--page", type=int, help="the page the comment was written on")
    g.add_argument("--id", help="the document id (reviews/<id>.json)")
    g.add_argument("--all", action="store_true", help="every slide with an open comment")
    g.add_argument("--list", action="store_true", help="print open comments and history; change nothing")
    ap.add_argument("--note", default="", help="how it was handled, shown under the resolved comment")
    a = ap.parse_args(argv)
    d = os.path.join(a.out, "reviews")
    if not os.path.isdir(d):
        print(f"preview_resolve: {d} does not exist (no comments yet)", file=sys.stderr)
        return 2
    recs = []
    for name in sorted(os.listdir(d)):
        if name.endswith(".json") and not name.startswith("."):
            v = load(os.path.join(d, name))
            if v is not None:
                recs.append((name[:-5], os.path.join(d, name), v))
    recs.sort(key=lambda r: (r[2].get("page") or 0, r[0]))
    if a.list:
        for i, _, v in recs:
            for h in v.get("history") or []:
                print(f"p{v.get('page', '?')} [{i}] resolved {h.get('resolved', '')[:16]}: "
                      f"{h.get('status', '')} {h.get('comment', '')}".rstrip()
                      + (f"  -> {h['note']}" if h.get("note") else ""))
            if is_open(v):
                print(f"p{v.get('page', '?')} [{i}] OPEN {v.get('status', '')}: {v.get('comment', '')}")
        return 0
    pick = [r for r in recs if is_open(r[2]) and (a.all or (a.id and r[0] == a.id)
                                                   or (a.page and r[2].get("page") == a.page))]
    if not pick:
        print("preview_resolve: no open comment matched", file=sys.stderr)
        return 1
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    for i, path, v in pick:
        write(path, resolve(v, a.note.strip(), now))
        print(f"resolved p{v.get('page', '?')} [{i}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
