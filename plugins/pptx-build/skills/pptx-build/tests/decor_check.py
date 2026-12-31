#!/usr/bin/env python3
"""Ornament lives on the layouts, never on the slides.

    decor_check.py deck.pptx    0 = decorated, and only on layouts / 1 = not so / 2 = unreadable

Also checks that no ornament sits above a placeholder and that filled pages carry no footer."""
import sys

from pptx import Presentation
from pptx.oxml.ns import qn


def problems(path):
    prs, out, seen = Presentation(path), [], 0
    for lo in prs.slide_layouts:
        names = [e.nvSpPr.cNvPr.get("name") or "" for e in lo.shapes._spTree if e.tag == qn("p:sp")]
        deco = [k for k, n in enumerate(names) if n.startswith("decor/")]
        seen += len(deco)
        if deco and deco != list(range(len(deco))):
            out.append("layout %r: ornament above a placeholder" % lo.name)
    if not seen:
        out.append("no ornament on any layout")
    for i, sl in enumerate(prs.slides, 1):
        if any((s.name or "").startswith("decor/") for s in sl.shapes):
            out.append("slide %d: ornament drawn on the slide" % i)
        foot = any(s.is_placeholder and "FOOTER" in str(s.placeholder_format.type) for s in sl.shapes)
        filled = str(sl.background.fill.fore_color.rgb) in ("1F3A6E", "0F6B66")
        if foot and filled:
            out.append("slide %d: footer on a filled page" % i)
        if not foot and not filled:        # deck.example.yaml sets meta.footer
            out.append("slide %d: footer missing" % i)
    return out


if __name__ == "__main__":
    try:
        found = problems(sys.argv[1])
    except Exception as e:
        print("cannot read: %s" % e)
        sys.exit(2)
    print("\n".join(found) or "DECOR-OK")
    sys.exit(1 if found else 0)
