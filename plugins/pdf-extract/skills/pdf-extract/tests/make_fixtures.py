#!/usr/bin/env python3
"""Build the triage test PDFs (needs reportlab; Japanese cases need a CJK TTF).

    uv run --with reportlab python3 tests/make_fixtures.py OUTDIR

Writes one PDF per layout. Each is generated, not committed, so the expected
layout is known by construction. Japanese cases are skipped (with a note on
stderr) when no Japanese font is found; pass --jp-font PATH to choose one.
"""
import argparse
import subprocess
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

W, H = A4
MARGIN = 50

EN = ("The committee reviewed the annual figures and found that operating revenue "
      "rose across every region while costs held steady through the second half ")
JA = ("本年度の営業収益は全地域で増加し、下期の費用は横ばいで推移した。委員会は数値を精査し、"
      "前年度との比較で主要な指標がいずれも改善していることを確認した。")


def find_jp_font(explicit):
    if explicit:
        return explicit
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", ":lang=ja"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except OSError:
        return None
    return out if out.lower().endswith((".ttf", ".otf")) else None


def wrap(text, font, size, width):
    """Greedy wrap by character (works for both spaced and unspaced scripts)."""
    lines, cur = [], ""
    for ch in text:
        if pdfmetrics.stringWidth(cur + ch, font, size) > width:
            cut = cur.rfind(" ") if " " in cur else -1
            if cut > 0:
                lines.append(cur[:cut]); cur = cur[cut + 1:] + ch
            else:
                lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def columns_page(c, text, font, size, ncols, gutter=24, title=None):
    top = H - MARGIN
    if title:
        c.setFont(font, 16); c.drawString(MARGIN, top, title); top -= 36
    colw = (W - 2 * MARGIN - gutter * (ncols - 1)) / ncols
    lines = wrap(text * 30, font, size, colw)
    per_col = int((top - MARGIN) / (size * 1.5))
    c.setFont(font, size)
    for k in range(ncols):
        x = MARGIN + k * (colw + gutter)
        for i, ln in enumerate(lines[k * per_col:(k + 1) * per_col]):
            c.drawString(x, top - i * size * 1.5, ln)
    c.showPage()


def ruled_table_page(c, font, size, title, rows=18, cols=5, label="Item"):
    top = H - MARGIN
    c.setFont(font, 16); c.drawString(MARGIN, top, title); top -= 40
    c.setFont(font, size)
    intro = wrap((EN if font == "Helvetica" else JA) * 2, font, size, W - 2 * MARGIN)[:3]
    for i, ln in enumerate(intro):
        c.drawString(MARGIN, top - i * size * 1.5, ln)
    top -= len(intro) * size * 1.5 + 20
    colw = (W - 2 * MARGIN) / cols
    rowh = size * 2
    for r in range(rows + 1):
        y = top - r * rowh
        c.line(MARGIN, y, W - MARGIN, y)
    for k in range(cols + 1):
        x = MARGIN + k * colw
        c.line(x, top, x, top - rows * rowh)
    for r in range(rows):
        y = top - r * rowh - rowh + size * 0.6
        for k in range(cols):
            cell = f"{label} {r + 1}" if k == 0 else f"{(r + 1) * (k + 3) * 1234:,}"
            c.drawString(MARGIN + k * colw + 4, y, cell)
    c.showPage()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--jp-font")
    a = ap.parse_args()
    a.outdir.mkdir(parents=True, exist_ok=True)

    def doc(name, draw):
        c = canvas.Canvas(str(a.outdir / f"{name}.pdf"), pagesize=A4)
        draw(c); c.save()

    doc("en_1col", lambda c: columns_page(c, EN, "Helvetica", 10, 1, title="Annual Review"))
    doc("en_2col", lambda c: columns_page(c, EN, "Helvetica", 10, 2, title="Annual Review"))
    doc("en_table", lambda c: ruled_table_page(c, "Helvetica", 10, "Regional Figures"))

    jp = find_jp_font(a.jp_font)
    if not jp:
        print("note: no Japanese TTF found; Japanese fixtures skipped", file=sys.stderr)
        return
    pdfmetrics.registerFont(TTFont("JP", jp))
    doc("ja_1col", lambda c: columns_page(c, JA, "JP", 10, 1, title="年次報告"))
    doc("ja_2col", lambda c: columns_page(c, JA, "JP", 10, 2, title="年次報告"))
    doc("ja_2col_narrow", lambda c: columns_page(c, JA, "JP", 9, 2, gutter=14, title="年次報告"))
    doc("ja_table", lambda c: ruled_table_page(c, "JP", 10, "地域別の数値", label="項目"))


if __name__ == "__main__":
    main()
