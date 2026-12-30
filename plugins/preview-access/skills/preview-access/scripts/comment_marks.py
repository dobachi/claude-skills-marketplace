#!/usr/bin/env python3
"""Tie a review comment to its item for good, by writing the comment's id into the Markdown source.

Usage:
  comment_marks.py add SOURCE.md COMMENT_ID --at "phrase from the item"   write the mark
  comment_marks.py check STORE SITE_DIR                                   after a build: which comments have one

The mark is <span id="rv-COMMENT_ID"></span>: it shows nothing in HTML, on GitHub, in Word or PDF, and it
moves, survives a rewrite and disappears together with the text it stands in. The comment layer looks for it
before anything else. Mark an item when you answer a comment on it, not every item of the document.

add     finds the one line of SOURCE that holds the phrase and puts the mark where that kind of line takes it:
        after the list marker, quote sign, heading hashes or first table bar. Before (never inside) a code
        block, display math or a figure, as a paragraph of its own. Nothing else in the file changes.
        Then rebuild, and send the reply with "mark": true, so that a mark lost later is noticed.
check   prints one line per comment: marked, none, or LOST (a reply says it was marked, the page has no mark),
        and names marks that are doubled, on another page than their comment, or belong to no comment.

Exit codes: 0 done / nothing wrong, 1 the phrase is not on exactly one line or cannot take a mark there / check
found a problem, 2 usage error. Standard library only.
"""
import argparse, collections, os, re, sys
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES = (".md", ".markdown", ".qmd", ".rmd")
MARK = re.compile(r'<[a-zA-Z][^>]*\bid="rv-([0-9a-z]{8,16})"')
# what may stand before the text of an item, in the order it can occur
LEAD = re.compile(r"[ \t]*(?:>[ \t]?)*[ \t]*(?:(?:[-*+]|\(?\d{1,9}[.)]|\(?[a-zA-Z][.)]|\(@\w*\)|#\.)[ \t]+)*(?:\[[ xX]\][ \t]+)?"
                  r"(?:#{1,6}[ \t]+|:[ \t]+|\[\^[^\]]+\]:[ \t]*|\|[ \t]*)?")


class Refused(Exception):
    pass


def blocks(lines):
    """For each line: None, or (kind, first line) when it lies in something that cannot hold a mark."""
    out, fence, kind, start = [], None, None, 0
    for i, ln in enumerate(lines):
        s = re.sub(r"^[ \t]*(?:>[ \t]?)*(?:[-*+][ \t]+|\d+[.)][ \t]+)?", "", ln).rstrip()
        if kind:
            out.append((kind, start))
            if kind == "front matter" and s in ("---", "..."):
                kind = None
            elif kind == "code" and re.fullmatch(re.escape(fence[0]) + "{%d,}" % len(fence), s):
                kind = None
            elif kind == "math" and re.search(r"\$\$(?:[ \t]*\{[^}]*\})?$", s):
                kind = None
            elif kind == "comment" and "-->" in s:
                kind = None
            continue
        m = re.match(r"(`{3,}|~{3,})(?!.*`)", s)
        start = i
        if i == 0 and s == "---":
            kind = "front matter"
        elif m:
            kind, fence = "code", m.group(1)
        elif s.startswith("$$"):
            if len(s) == 2 or not re.search(r"\$\$(?:[ \t]*\{[^}]*\})?$", s[2:]):
                kind = "math"
            out.append(("math", i))
            continue
        elif s.startswith("<!--") and "-->" not in s:
            kind = "comment"
        out.append((kind, i) if kind else None)
    return out


def place(lines, at):
    """Return (line index, column, own paragraph?) for a mark on the item that holds `at`."""
    squash = lambda s: re.sub(r"\s+", "", re.sub(r"<span id=\"rv-[^>]*></span>", "", s))
    want = squash(at)
    if not want:
        raise Refused("--at is empty")
    inside = blocks(lines)
    hits = [i for i, ln in enumerate(lines) if want in squash(ln) and not (inside[i] and inside[i][0] in ("front matter", "comment"))]
    if len(hits) != 1:
        raise Refused("the phrase is on %s" % ("no line (give a piece that stands on one line of the source, as it is written there)"
                      if not hits else "%d lines: %s; give a longer piece" % (len(hits), ", ".join(str(i + 1) for i in hits[:8]))))
    i = hits[0]
    ln = lines[i]
    if inside[i]:
        i = inside[i][1]
        return i, len(re.match(r"[ \t]*(?:>[ \t]?)*", lines[i]).group()), True
    text = ln.strip()
    if re.fullmatch(r"[|+:\-= \t]+", text) or text.startswith((":::", "+-", "+=")):
        raise Refused("line %d is not text; pick a phrase from the item itself" % (i + 1))
    if re.match(r"!\[", text):  # a mark on the line of a lone image would cost it its caption
        return i, len(ln) - len(ln.lstrip()), True
    if re.match(r"</?(?!span\b|a\b|b\b|i\b|em\b|strong\b|code\b|sub\b|sup\b)[a-zA-Z]", text):
        raise Refused("line %d is raw HTML; put id=\"rv-...\" or data-cid on the element by hand" % (i + 1))
    return i, LEAD.match(ln).end(), False


def add(path, cid, at):
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    if 'id="rv-%s"' % cid in text:
        print("%s: comment %s is marked already" % (path, cid))
        return 0
    lines = text.splitlines(keepends=True)
    i, col, own = place([ln.rstrip("\r\n") for ln in lines], at)
    mark = '<span id="rv-%s"></span>' % cid
    ln = lines[i]
    eol = "\r\n" if ln.endswith("\r\n") else "\n"
    if own:
        lead = ln[:col]
        if i and lines[i - 1].strip(" \t\r\n>"):  # directly under text: that block's paragraph must end first
            lines[i] = lead.rstrip() + eol + lead + mark + eol + lead.rstrip() + eol + ln
        else:
            lines[i] = lead + mark + eol + lead.rstrip() + eol + ln
    else:
        lines[i] = ln[:col] + mark + ln[col:]
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("".join(lines))
    print("%s:%d: %s" % (path, i + 1, "".join(lines).splitlines()[i][:120]))
    return 0


def page_file(site, page):
    p = os.path.join(site, unquote(page).lstrip("/"))
    return os.path.join(p, "index.html") if page.endswith("/") or os.path.isdir(p) else p


def marks_in(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            t = f.read()
    except OSError:
        return collections.Counter()
    return collections.Counter(MARK.findall(re.sub(r"(?s)<nav\b.*?</nav>", "", t)))  # a table of contents may repeat a heading


def check(store, site):
    sys.path.insert(0, HERE)
    from review_server import load
    cs, bad = load(store), 0
    on = {}
    for d, dirs, files in os.walk(site):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in files:
            if f.lower().endswith((".html", ".htm")):
                m = marks_in(os.path.join(d, f))
                if m:
                    on[os.path.realpath(os.path.join(d, f))] = m
    for c in cs:
        here = os.path.realpath(page_file(site, c.get("page", "")))
        n = on.get(here, {}).get(c["id"], 0)
        away = [os.path.relpath(p, os.path.realpath(site)) for p, m in on.items() if c["id"] in m and p != here]
        said = any(r.get("mark") for r in c["replies"])
        st = "DOUBLED" if n > 1 else "marked" if n else "ELSEWHERE" if away else "LOST" if said else "none"
        bad += st.isupper()
        print("%s\t%s\t%s\t%s\t%s%s" % (st, c["id"], "resolved" if c["resolved"] else "open", c.get("page", ""), c.get("label", "")[:60],
                                       "\ton " + ", ".join(away) if st == "ELSEWHERE" else ""))
    known = {c["id"] for c in cs}
    for p, m in on.items():
        for x in m:
            if x not in known:
                bad += 1
                print("UNKNOWN\t%s\t\t%s\tno such comment" % (x, os.path.relpath(p, os.path.realpath(site))))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("source")
    a.add_argument("id")
    a.add_argument("--at", required=True)
    c = sub.add_parser("check")
    c.add_argument("store")
    c.add_argument("site")
    o = ap.parse_args(argv)
    if o.cmd == "check":
        if not os.path.isfile(o.store) or not os.path.isdir(o.site):
            print("comment_marks: STORE must be a file and SITE_DIR a directory", file=sys.stderr)
            return 2
        return check(o.store, o.site)
    if not re.fullmatch(r"[0-9a-z]{8,16}", o.id) or not os.path.isfile(o.source) or not o.source.lower().endswith(SOURCES):
        print("comment_marks: add takes a Markdown source (%s) and a comment id" % " ".join(SOURCES), file=sys.stderr)
        return 2
    try:
        return add(o.source, o.id, o.at)
    except Refused as e:
        print("comment_marks: nothing written: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
