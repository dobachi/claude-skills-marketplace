#!/usr/bin/env python3
"""The default look: marks that make a deck read as generated must not come back.

    look_check.py deck.pptx    0 = clean / 1 = a mark is present / 2 = cannot read the file

Checks: no short colored dash, no oversized bare section number, no filled or outlined box
behind cards / steps / quadrants, and no text under 12 pt in placeholders or annotations."""
import re
import sys

from pptx import Presentation
from pptx.util import Emu


def problems(path):
    out = []
    for i, slide in enumerate(Presentation(path).slides, 1):
        for sh in slide.shapes:
            name = sh.name or ""
            w, h = Emu(sh.width or 0).inches, Emu(sh.height or 0).inches
            has_text = sh.has_text_frame and sh.text_frame.text.strip()
            if not has_text and not name.startswith("part/") and 0.3 < w < 2 and 0 < h < 0.1:
                out.append("slide %d: short dash %.2f x %.3f in" % (i, w, h))
            if name in ("part/card", "part/step", "part/quadrant") and (
                    sh.fill.type == 1 or sh.line.fill.type == 1):
                out.append("slide %d: %s is a box" % (i, name))
            if not has_text:
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    pt = r.font.size.pt if r.font.size else None
                    if pt and pt < 12:
                        out.append("slide %d: %gpt text %r" % (i, pt, r.text[:20]))
                    if (pt and pt > 60 and re.match(r"^\d{1,2}$", r.text.strip())):
                        out.append("slide %d: oversized number %r" % (i, r.text))
    return out


if __name__ == "__main__":
    try:
        found = problems(sys.argv[1])
    except Exception as e:
        print("cannot read: %s" % e)
        sys.exit(2)
    print("\n".join(found) or "LOOK-OK")
    sys.exit(1 if found else 0)
