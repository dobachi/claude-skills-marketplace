#!/usr/bin/env python3
"""build_deck.py — Generate a clean, white-based .pptx that does not look AI-made.

Engine: python-pptx. Two rendering paths, ONE spec format:

  1. Default (no --template): build from a blank presentation and place text on a
     single shared grid. White background, dark ink, one restrained accent, and a
     thin neutral rule whose coordinates are computed once from the grid — so
     it is identical on every slide of a family and cannot drift. This is the
     "looks human-designed" path.

  2. Template-fill (--template corporate.pptx/.potx): OPEN the real template and
     reuse its slide layouts and PLACEHOLDERS. Each spec slide is mapped to a
     layout, and its title/body/etc. are written into that layout's placeholders,
     so the deck inherits the template's master, theme, fonts, and logos. This is
     the path that actually honors a provided corporate template.

Usage:
  python3 build_deck.py SPEC.yaml -o out.pptx
  python3 build_deck.py SPEC.yaml -o out.pptx --theme themes/brand-example.json
  python3 build_deck.py SPEC.yaml -o out.pptx --template corp.pptx [--map map.json]

Inspect a template first to build/verify a map:  python3 inspect_template.py corp.pptx
"""
import argparse
import colorsys
import copy
import json
import math
import os
import re
import sys

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.oxml.ns import qn

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_THEME = os.path.join(HERE, "themes", "minimal-white.json")


# ---------------------------------------------------------------------------
# Spec / theme / map loading
# ---------------------------------------------------------------------------
def load_spec(path):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    if path.lower().endswith((".yaml", ".yml")):
        import yaml
        return yaml.safe_load(raw)
    return json.loads(raw)


def load_theme(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# Readable type scale. Every size the default renderer uses is routed through
# here so a deck can never silently fall back to tiny text. `min_body`/`min_title`
# are floors the renderer will NOT shrink past — when content won't fit at the
# floor it warns to split the slide instead of shrinking (see _check_overflow).
SIZE_DEFAULTS = {
    "title_max": 34, "title_min": 28, "title_slide": 40, "title_slide_min": 28, "subtitle": 20,
    "section": 34,
    "body": 18, "body_sub": 16, "min_body": 16,
    "body_lead": 20,                         # the one sentence that supports the title (`lead:`)
    "tile_number": 28, "tile_label": 14, "tile_delta": 14,   # dashboard tiles
    "big_number": 60, "big_caption": 24,
    "quote": 28, "quote_attr": 18,
    "caption": 18, "caption_note": 18,     # explanation of the subject, not small print
    "table": 16, "table_header": 16, "chart_label": 14,
    "source": 14, "page_number": 12, "eyebrow": 14,   # small print: see SMALL_PRINT_MIN
    # composed parts (cards / steps / matrix) and the statement archetype
    "part_label": 20, "part_text": 18, "part_index": 16, "axis": 14,
    "statement": 40, "statement_min": 30, "statement_sub": 18,
}

# Annotations may be quieter than the body but never tiny: text shrunk until it fits is
# itself a sign of a generated deck. validate_deck.py warns below these (pt).
SMALL_PRINT_MIN = {"source": 14, "eyebrow": 14, "chart_label": 14, "axis": 14, "part_index": 14,
                   "caption": 14, "caption_note": 14, "tile_label": 14, "tile_delta": 14,
                   "page_number": 12}

# --- shape tokens -----------------------------------------------------------
# One spacing unit, one corner radius, one line weight — for the whole deck.
# "Tidy" is not a matter of adding parts; it is every part agreeing on these
# three numbers. 1 unit = 0.0833 in = 8 px at 96 dpi, and every gap, padding and
# offset below is an integer multiple of it.
SHAPE_DEFAULTS = {
    "unit": 0.0833,     # spacing scale base (in)
    "radius": 0.06,     # the only corner radius (in); 0 = square corners
    "line": 0.75,       # the only line weight (pt)
    "fill": 0,          # cards/steps: 0 = as tall as the text needs; 0.4-0.9 = at least that
                        # share of the body region, text centered in each part (talks, TV)
}


def _shape_defaults(theme, meta=None):
    sh = dict(SHAPE_DEFAULTS)
    sh.update(theme.get("shape") or {})
    for k, v in ((meta or {}).get("shape") or {}).items():
        if isinstance(v, (int, float)):
            sh[k] = v
    theme["shape"] = sh
    _SEG_WIDTH[0] = float(sh["line"])
    for k in ("surface", "surface_hi", "border", "rule", "invert_bg", "invert_ink",
              "invert_muted"):
        theme["color"].setdefault(k, "auto")
    return theme


def _u(theme, n=1):
    """n spacing units, in inches. Every gap in a composed part comes from here."""
    return theme["shape"]["unit"] * n


# --- one hue, several tones ------------------------------------------------
# Mixing a color with white drops its SATURATION as well as raising its
# lightness, so pale steps come out grey and muddy — visibly so behind thin
# Japanese strokes. These work in HSL: lightness is set to an explicit target
# and saturation is held (scaled down only enough to keep pale steps from
# looking like poster paint). Every surface, border and pale series in the deck
# is one of these, so a deck really is one hue at several weights.
# Target lightness per role, per ground. A dark deck is not "the same numbers
# with a dark background": every derived tone has to move to the other side, and
# the inverted page inverts the other way (a LIGHT page marks the turn).
TONE_LIGHT = {
    "surface": 0.965,        # a part's ground
    "surface_hi": 0.930,     # the highlighted part's ground
    "border": 0.900,         # a part's edge
    "invert": 0.120,         # the page that marks a turn
}
TONE_DARK = {
    "surface": 0.180,
    "surface_hi": 0.260,
    "border": 0.320,
    "invert": 0.955,
}
RULE_LIGHT, RULE_DARK = "A6A6A6", "5F6368"
# Series ramp for a `tonal` chart: absolute lightness steps, >= 0.13 apart, so
# the bars stay distinguishable in projection and in greyscale.
SERIES_TONES = (None, 0.58, 0.72, 0.85)     # None = the accent's own lightness
SERIES_TONES_DARK = (None, 0.60, 0.74, 0.86)


def _lightness(hex6):
    """HSL lightness of a hex color, 0..1."""
    hex6 = str(hex6).lstrip("#")
    r, g, b = (int(hex6[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)[1]


def _tone(hex6, lightness, sat_scale=None):
    """The same hue at an explicit lightness. `sat_scale=None` keeps a sensible
    amount of saturation for that lightness."""
    hex6 = str(hex6).lstrip("#")
    r, g, b = (int(hex6[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    h, _l, sat = colorsys.rgb_to_hls(r, g, b)
    lightness = max(0.0, min(1.0, lightness))
    if sat_scale is None:
        # Pale steps need less saturation to stay quiet; dark steps keep theirs.
        sat_scale = 0.35 + 0.65 * (1.0 - lightness)
    r, g, b = colorsys.hls_to_rgb(h, lightness, max(0.0, min(1.0, sat * sat_scale)))
    return "%02X%02X%02X" % tuple(int(round(v * 255)) for v in (r, g, b))


def _tint(hex6, pct):
    """Kept for callers that think in "how much color": 0 = paper, 1 = the color."""
    return _tone(hex6, 1.0 - 0.58 * max(0.0, min(1.0, pct)))


def _apply_size_defaults(theme, meta=None):
    """Ensure theme['size'] has every key, then let meta.size.* override per deck.
    Shape tokens (unit / radius / line) and the derived neutrals ride along —
    one call, one place."""
    _shape_defaults(theme, meta)
    _resolve_colors(theme)
    sz = dict(SIZE_DEFAULTS)
    sz.update(theme.get("size") or {})
    for k, v in ((meta or {}).get("size") or {}).items():
        if isinstance(v, (int, float)):
            sz[k] = v
    theme["size"] = sz
    return theme


def _inverted(theme):
    """The dark page. A deck of white slides has no contrast at the DECK level —
    every page weighs the same — so the turns in the argument get one inverted
    slide. This is not the drifting band: it is the whole page, on the two types
    that mark a turn (`section`, `statement`), so there is no edge to misalign.
    Every color is the same hue at a different lightness, not a new palette."""
    t = dict(theme)
    src, c = theme["color"], dict(theme["color"])
    dark_deck = theme.get("mode") == "dark"
    c["bg"] = src["invert_bg"]
    c["ink"] = src["invert_ink"]
    c["muted"] = src["invert_muted"]
    # On a dark turn page the rule has to lighten; on a light one it darkens.
    c["accent"] = _tone(src["accent"], 0.42 if dark_deck else 0.66)
    tones = TONE_LIGHT if dark_deck else TONE_DARK
    for key in ("surface", "surface_hi", "border"):
        c[key] = _tone(src["accent"], tones[key])
    c["rule"] = RULE_LIGHT if dark_deck else RULE_DARK
    t["color"] = c
    return t


def _resolve_colors(theme):
    """Neutrals are derived from the accent unless the theme pins them.

    A pure-grey surface next to a colored accent reads as two colors; the same
    surface carried a few percent toward the accent reads as one. `"auto"` (the
    default) asks for the derived value; a literal hex opts out.

    The ground decides which way every tone runs: `meta.bg`/theme `bg` darker
    than mid-grey puts the deck in dark mode, and the derivation flips with it."""
    c = theme["color"]
    theme["mode"] = "dark" if _lightness(c["bg"]) < 0.5 else "light"
    tones = TONE_DARK if theme["mode"] == "dark" else TONE_LIGHT
    for key in ("surface", "surface_hi", "border"):
        if str(c.get(key, "auto")).lower() in ("", "auto", "none"):
            c[key] = _tone(c["accent"], tones[key])
    # Ruled lines are neutral: the accent is for the one thing a slide points at.
    if str(c.get("rule", "auto")).lower() in ("", "auto", "none"):
        c["rule"] = RULE_DARK if theme["mode"] == "dark" else RULE_LIGHT
    if str(c.get("invert_bg", "auto")).lower() in ("", "auto", "none"):
        c["invert_bg"] = _tone(c["accent"], tones["invert"])
    if str(c.get("invert_ink", "auto")).lower() in ("", "auto", "none"):
        c["invert_ink"] = ("FFFFFF" if theme["mode"] == "light"
                           else _tone(c["accent"], 0.10))
    if str(c.get("invert_muted", "auto")).lower() in ("", "auto", "none"):
        c["invert_muted"] = _tone(c["accent"], 0.72 if theme["mode"] == "light" else 0.42,
                                  sat_scale=0.25)
    return theme


def apply_meta(theme, meta):
    """meta.* in the spec overrides individual theme values for one deck."""
    meta = meta or {}
    for k in ("bg", "ink", "muted", "accent"):
        if meta.get(k):
            theme["color"][k] = str(meta[k]).lstrip("#")
    for k, dst in (("font_heading", "heading"), ("font_body", "body"), ("font_number", "number")):
        if meta.get(k):
            theme["font"][dst] = meta[k]
    if isinstance(meta.get("rule"), bool) or meta.get("rule") in ("turns", "all"):
        theme["rule"] = meta["rule"]
    if isinstance(meta.get("page_numbers"), bool):
        theme["pageNumbers"] = meta["page_numbers"]
    if isinstance(meta.get("eyebrow"), bool):
        theme["eyebrow"] = meta["eyebrow"]
    if meta.get("footer") is not None:
        theme["footer"] = str(meta["footer"]).strip()
    if meta.get("aspect") in ("16:9", "4:3"):
        theme["aspect"] = meta["aspect"]
    return theme


# ---------------------------------------------------------------------------
# Grid — single source of truth, in inches.
# ---------------------------------------------------------------------------
def make_grid(theme):
    wide = theme.get("aspect", "16:9") != "4:3"
    over = theme.get("grid") or {}
    g = {
        "pageW": 13.33 if wide else 10.0,
        "pageH": 7.5,
        "marginX": over.get("marginX", 0.92 if wide else 0.75),
        "top": over.get("top", 0.62),
        # titleH is the fixed title REGION height — tall enough for up to two
        # lines at title_max. The title text is BOTTOM-anchored inside it and
        # shares one baseline across every slide, so a two-line title grows
        # UPWARD into the top margin and can never reach the hairline or body.
        "titleH": over.get("titleH", 1.04),
        "gap": over.get("gap", 0.22),
        "footY": over.get("footY", 7.04),
        "quoteBarW": 0.03,
    }
    g["contentW"] = g["pageW"] - 2 * g["marginX"]
    # Titles may be narrower than the body, so they stop short of a corner ornament.
    g["titleW"] = min(over.get("titleW", g["contentW"]), g["contentW"])
    g["turnW"] = min(over.get("turnW", g["contentW"]), g["contentW"])     # cover, section
    g["titleBottom"] = g["top"] + g["titleH"]
    # Body starts a gap below the title region (a content-page rule, when the
    # theme asks for one, sits in that gap).
    g["bodyTop"] = g["titleBottom"] + g["gap"]
    g["bodyH"] = g["footY"] - g["bodyTop"] - 0.1
    # The large-type pages, each fixed here once so they never drift. The only line they
    # carry is a thin grey rule across the whole text width, the way a printed report
    # separates a heading from what follows:
    #   title      title / rule / subtitle, with name, affiliation, date near the foot
    #   section    "1. Title" on one line / rule
    #   statement  sentence / gloss, no rule
    #   quote      an indented block beside a thin grey bar
    g["ruleY"] = {
        "content": g["titleBottom"] + 0.12,
        "title": 3.42,
        "section": 3.72,
    }
    # The title holds two lines and is BOTTOM-anchored onto the rule.
    g["titleSlide"] = {"title": (1.66, 1.60), "sub": (3.62, 0.80), "presenter": (5.60, 1.20)}
    g["sectionSlide"] = {"number": (1.30, 0.60), "title": (2.06, 1.50)}
    g["statementSlide"] = {"text": (1.95, 2.20), "sub": (4.35, 0.90),
                           "widthFrac": 0.84}
    g["quoteSlide"] = {"top": 2.30, "h": 2.60, "indent": 0.55}
    return g


# ---------------------------------------------------------------------------
# Overflow guard — keep type LARGE. We never auto-shrink below the floor; when
# content won't fit at readable sizes we warn so the operator splits the slide.
# ---------------------------------------------------------------------------
# Directory of the spec file. A spec that came out of extract_deck.py points at
# images next to itself (`deck_media/slide03-1.png`), so a relative path must
# resolve against the spec, not only against wherever the build was run from.
_BASE_DIR = None


def _asset(path):
    """Resolve a spec-relative asset path: as given first, then next to the spec."""
    if not path or os.path.isabs(path) or os.path.exists(path) or not _BASE_DIR:
        return path
    near = os.path.join(_BASE_DIR, path)
    return near if os.path.exists(near) else path


def _built_slides(prs, slides):
    """The slides this build added — the LAST len(slides) of the deck, since a
    template may bring slides of its own in front of them."""
    all_slides = list(prs.slides)
    return all_slides[len(all_slides) - len(slides):] if slides else []


def _apply_notes(prs, slides):
    """Carry `notes:` into the real notes slide — what the presenter says is part
    of the deck, and a refactor that drops it loses half the argument."""
    for slide, s in zip(_built_slides(prs, slides), slides):
        text = (s or {}).get("notes")
        if text:
            slide.notes_slide.notes_text_frame.text = str(text)


_WARNINGS = []


_CUR_SLIDE = [None]   # the slide being built, so a warning says where it came from


def _warn(msg):
    if _CUR_SLIDE[0] and not str(msg).startswith("slide "):
        msg = "slide %s: %s" % (_CUR_SLIDE[0], msg)
    _WARNINGS.append(msg)
    sys.stderr.write("  warning: %s\n" % msg)


def _disp_width(text):
    """Approximate display width of text in 'em' units: CJK/full-width ~1.0, ASCII ~0.55."""
    w = 0.0
    for ch in str(text):
        w += 1.0 if ord(ch) > 0x2E7F else 0.55
    return w


def _est_lines(text, size_pt, width_in):
    """Estimate how many wrapped lines `text` takes at `size_pt` in `width_in`."""
    if not text:
        return 0
    chars_per_line = max(1.0, width_in / (size_pt / 72.0))
    n = 0
    for seg in str(text).split("\n"):
        n += max(1, math.ceil(_disp_width(seg) / chars_per_line))
    return n


# ---------------------------------------------------------------------------
# Low-level text helpers (the EA-font handling is what keeps Japanese on-brand).
# ---------------------------------------------------------------------------
def _set_run_font(run, name=None, size=None, bold=None, color=None):
    f = run.font
    if size is not None:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if color is not None:
        f.color.rgb = RGBColor.from_string(color)
    if name:
        f.name = name  # inserts <a:latin> in the correct schema position
        rPr = run._r.get_or_add_rPr()
        latin = rPr.find(qn("a:latin"))
        for tag in ("a:ea", "a:cs"):
            el = rPr.find(qn(tag))
            if el is None:
                el = rPr.makeelement(qn(tag), {})
                latin.addnext(el)  # ea/cs follow latin per the schema
            el.set("typeface", name)


def _marker(theme, level):
    """Bullet glyph for a level: a dash, then a dot, unless the theme sets `bullets`."""
    first, second = theme.get("bullets") or ("–", "•")
    return first if level == 0 else second


def _bullet_para(p, marker, level, font_name, space_after=9, hang=0.24):
    """Give a paragraph a real hanging-indent bullet (no glyph flush, no tofu)."""
    p.level = level
    p.space_after = Pt(space_after)
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(int(Inches(hang + 0.24 * level))))
    pPr.set("indent", str(-int(Inches(hang))))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    pPr.append(pPr.makeelement(qn("a:buFont"), {"typeface": font_name}))
    pPr.append(pPr.makeelement(qn("a:buChar"), {"char": marker}))


def _no_bullet(p):
    pPr = p._p.get_or_add_pPr()
    for tag in ("a:buChar", "a:buAutoNum", "a:buFont"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    if pPr.find(qn("a:buNone")) is None:
        pPr.append(pPr.makeelement(qn("a:buNone"), {}))


def add_textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.TOP, name=None):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name            # `part/...` marks it as composed structure
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    return tf


def set_simple(tf, text, theme, font="body", size=18, bold=False, color="ink",
               align=PP_ALIGN.LEFT, line_spacing=None):
    p = tf.paragraphs[0]
    p.alignment = align
    if line_spacing:
        p.line_spacing = line_spacing
    _no_bullet(p)
    run = p.add_run()
    run.text = text
    _set_run_font(run, name=theme["font"][font], size=size, bold=bold,
                  color=theme["color"][color])
    return p


# ---------------------------------------------------------------------------
# DEFAULT MODE — build on the STANDARD PowerPoint layout set and write into each
# layout's real placeholders (title / body / subtitle / picture). We never
# free-float a textbox onto a blank slide: every title AND every body lives in a
# master-governed placeholder.
#
# The placeholder GEOMETRY is configured ONCE per layout (setup_layouts). Every
# slide created from a layout inherits that geometry, so both titles and body
# content are master-governed: reposition a placeholder on the layout later in
# PowerPoint and every slide built on it moves together. Title regions are
# bottom-anchored, so a long (two-line) title grows UP into the top margin and
# can never collide with the hairline or the body. Explicit run sizes (with the
# readable floors) and autofit-off keep type large — the template's own
# shrink-to-fit can never make our text tiny.
# ---------------------------------------------------------------------------
TITLE_LAYOUT = 0        # "Title Slide"          — CENTER_TITLE + SUBTITLE
CONTENT_LAYOUT = 1      # "Title and Content"    — TITLE + body (OBJECT)
SECTION_LAYOUT = 2      # "Section Header"       — TITLE + body (BODY)
TWO_CONTENT_LAYOUT = 3  # "Two Content"          — TITLE + two bodies (OBJECT)
IMAGE_LAYOUT = 8        # "Picture with Caption" — TITLE + PICTURE + caption (BODY)
QUOTE_LAYOUT = 5        # "Title Only"           — its TITLE placeholder holds the quote
BLANK_LAYOUT = 6        # "Blank"                — only for type: blank
# "Content with Caption" is repurposed and RENAMED "Statement": the stock deck
# has no layout for one sentence alone, and borrowing "Title Only" made the
# statement and the quote fight over one placeholder's anchor. TITLE holds the
# sentence, the caption BODY holds the gloss, the OBJECT placeholder is dropped.
STATEMENT_LAYOUT = 7
STATEMENT_LAYOUT_NAME = "Statement"
# The title slide's presenter block (name / affiliation / date) is a BODY
# placeholder added to the Title Slide layout at this idx — a real placeholder,
# so PowerPoint's own stock layout gains the slot the stock deck lacks.
PRESENTER_IDX = 13
FOOTER_W = 4.2          # running footer region (in), right-aligned beside the page number
PAGE_NUM_W = 0.9


def _normalize_bullets(items):
    out = []
    for it in items or []:
        if isinstance(it, str):
            out.append({"text": it, "level": 0})
        else:
            out.append({"text": it.get("text", ""), "level": it.get("level", 0)})
    return out


def _place(ph, x, y, w, h):
    ph.left, ph.top, ph.width, ph.height = Inches(x), Inches(y), Inches(w), Inches(h)


def _phs_by_role(container):
    """(title_ph, [body_ph, ...]) for a slide OR a layout. Bodies are the
    content/text/subtitle placeholders in reading order; footer/date/slide-number
    placeholders are ignored. Works on both because both expose `.placeholders`."""
    title, bodies = None, []
    # A template's annotation placeholders (source / section label / number) are
    # BODY-typed, but they are never the content slot.
    skip = set(_annot_idx_by_role(getattr(container, "slide_layout", container)).values())
    for ph in container.placeholders:
        if ph.placeholder_format.idx in skip:
            continue
        t = ph.placeholder_format.type
        if t in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
            title = ph
        elif t in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE):
            bodies.append(ph)
    bodies.sort(key=lambda p: (p.top or 0, p.left or 0))
    return title, bodies


def _picture_ph(container):
    for ph in container.placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.PICTURE:
            return ph
    return None


# --- placeholder surgery -----------------------------------------------------
# A table or a chart cannot hold text the way a body placeholder does, but it can
# still BE the placeholder: PowerPoint, when you insert a table into a content
# placeholder, keeps the <p:ph> marker on the resulting graphicFrame. We do the
# same — move the marker onto the new frame and drop the emptied placeholder — so
# the shape stays master-governed (it inherits the layout's position and moves
# with it) instead of becoming a free object floated onto the slide.
def _adopt_placeholder(ph, frame):
    """Give `frame` (table/chart graphicFrame) the placeholder identity of `ph`."""
    try:
        src = ph._element.nvSpPr.nvPr.find(qn("p:ph"))
        if src is None:
            return
        nv_pr = frame._element.nvGraphicFramePr.nvPr
        for old in nv_pr.findall(qn("p:ph")):
            nv_pr.remove(old)
        nv_pr.insert(0, src)          # <p:ph> is the first child of <p:nvPr>
        ph._element.getparent().remove(ph._element)
    except Exception:                 # never fail a build over the marker
        pass


def _drop_placeholder(ph):
    """Remove an unused placeholder so it does not sit empty on the slide."""
    if ph is None:
        return
    try:
        ph._element.getparent().remove(ph._element)
    except Exception:
        pass


def _prep_ph_tf(ph, anchor=MSO_ANCHOR.TOP, clear=True):
    """Ready a placeholder's text frame for our content while keeping it a REAL
    placeholder (inherits the layout/master; moves when the layout moves). Autofit
    is turned OFF so the template's shrink-to-fit can never override our floors."""
    tf = ph.text_frame
    if clear:
        tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.auto_size = MSO_AUTO_SIZE.NONE
    # The stock inset (0.1in) would set body text off the title's left edge.
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    return tf


# --- decoration ---------------------------------------------------------------
# A theme may ask for ornament (`decor` in the theme JSON). It is drawn ONCE, on the
# slide LAYOUTS, behind their placeholders: never per slide, so it cannot drift from page
# to page, and it can be edited or deleted in PowerPoint's Slide Master view.
#   content / cover / section : frame  (double frame, double rule under titles)
#                               ornate (game-menu frame: notched corners, diamonds, glow)
#                               cyber  (a chip and its traces over a grid floor; content
#                                       pages are a window with a title and a status bar)
#                               botanical (leafy sprigs growing in from the corners)
#   parts : chamfer (cut-corner panel) | outline | plaque (notched panel) | soft (pale panel with a colored top edge)
#   table : fill (header row in `table_fill`, or the decor color)
def _decor(theme, key):
    return (theme.get("decor") or {}).get(key)


def _turn_align(theme):
    return PP_ALIGN.CENTER if _decor(theme, "cover") == "ornate" else PP_ALIGN.LEFT


def _layout_shape(layout, prst, x, y, w, h, fill=None, line=None, pt=0.75, alpha=None,
                  adj=None, grad=None, path=None):
    """One ornament on a layout, behind its placeholders. python-pptx's LayoutShapes has
    no add_shape, so the element is written directly. `grad` is ("radial" | "right", from,
    to), where a color of None means fully transparent. `path` replaces the preset shape with
    freeform outlines: lists of (op, points) in page inches."""
    from pptx.oxml import parse_xml
    tree = layout.shapes._spTree
    ids = [int(e.get("id")) for e in tree.iter(qn("p:cNvPr")) if e.get("id")]

    def clr(v, a=None):
        return '<a:srgbClr val="%s">%s</a:srgbClr>' % (
            v, '<a:alpha val="%d"/>' % int(a * 100000) if a is not None else "")

    if grad:
        way, c1, c2 = grad
        paint = ('<a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0">%s</a:gs>'
                 '<a:gs pos="100000">%s</a:gs></a:gsLst>%s</a:gradFill>'
                 % (clr(c1), clr(c2) if c2 else clr(c1, 0.0),
                    '<a:path path="circle"><a:fillToRect l="50000" t="45000" r="50000" b="55000"/>'
                    '</a:path>' if way == "radial" else '<a:lin ang="0" scaled="0"/>'))
    else:
        paint = "<a:solidFill>%s</a:solidFill>" % clr(fill, alpha) if fill else "<a:noFill/>"
    if path:
        pts = [q for _, ps in path for q in ps]
        x, y = min(q[0] for q in pts), min(q[1] for q in pts)
        w, h = max(q[0] for q in pts) - x, max(q[1] for q in pts) - y
        tag = {"M": "moveTo", "L": "lnTo", "C": "cubicBezTo"}
        geom = ('<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>'
                '<a:rect l="0" t="0" r="r" b="b"/><a:pathLst><a:path w="%d" h="%d"%s>%s</a:path>'
                '</a:pathLst></a:custGeom>' % (
                    Inches(w), Inches(h), "" if fill else ' fill="none"',
                    "".join("<a:close/>" if op == "Z" else "<a:%s>%s</a:%s>" % (
                        tag[op], "".join('<a:pt x="%d" y="%d"/>' % (Inches(q[0] - x), Inches(q[1] - y))
                                         for q in ps), tag[op]) for op, ps in path)))
    else:
        geom = '<a:prstGeom prst="%s"><a:avLst>%s</a:avLst></a:prstGeom>' % (
            prst, '<a:gd name="adj" fmla="val %d"/>' % adj if adj is not None else "")
    el = parse_xml(
        '<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<p:nvSpPr><p:cNvPr id="%d" name="decor/%s"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '%s%s%s</p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="ja-JP"/></a:p></p:txBody></p:sp>'
        % (max(ids + [1]) + 1, prst, Inches(x), Inches(y), Inches(w), Inches(h), geom, paint,
           '<a:ln w="%d"><a:solidFill>%s</a:solidFill></a:ln>' % (int(pt * 12700), clr(line)) if line
           else "<a:ln><a:noFill/></a:ln>"))
    n = sum(1 for e in tree if e.tag == qn("p:sp")
            and (e.nvSpPr.cNvPr.get("name") or "").startswith("decor/"))
    tree.insert(2 + n, el)         # after the group properties, in drawing order


def _sprig(x, y, heading, length, bend, pairs, leaf, width, taper=0.55, spread=52, tip=True):
    """A stem with leaves, as three freeform paths: (stem, leaves, midribs).

    Starts at (x, y) and grows toward `heading` degrees (0 = right, 90 = up), turning by
    `bend` degrees over its length. `leaf` is the length of the first leaf, `width` its
    breadth as a share of that; leaves shrink to `taper` of it toward the tip."""
    stem, leaves, ribs, steps = [("M", [(x, y)])], [], [], 40

    def grow(px, py, deg, size):
        a = math.radians(deg)
        ux, uy, vx, vy = math.cos(a), -math.sin(a), math.sin(a), math.cos(a)
        at = lambda u, v: (px + size * (u * ux + v * vx), py + size * (u * uy + v * vy))
        b = width * 0.66
        leaves.extend([("M", [at(0, 0)]), ("C", [at(0.22, b), at(0.68, b * 0.9), at(1, 0)]),
                       ("C", [at(0.68, -b * 0.9), at(0.22, -b), at(0, 0)]), ("Z", [])])
        ribs.extend([("M", [at(0.02, 0)]), ("L", [at(0.80, 0)])])

    marks = {int(round(steps * (0.16 + 0.74 * k / max(pairs - 1, 1)))): k for k in range(pairs)}
    px, py = x, y
    for n in range(1, steps + 1):
        deg = heading + bend * n / steps
        px += length / steps * math.cos(math.radians(deg))
        py -= length / steps * math.sin(math.radians(deg))
        stem.append(("L", [(px, py)]))
        if n in marks:
            k = marks[n]
            size = leaf * (1 - (1 - taper) * k / max(pairs - 1, 1))
            grow(px, py, deg + spread - 3 * (k % 3), size)
            grow(px, py, deg - spread + 4 * (k % 2), size * 0.94)
    if tip:
        grow(px, py, heading + bend, leaf * taper)
    return stem, leaves, ribs


def _decorate_layouts(prs, theme, g):
    if not theme.get("decor"):
        return
    c, W, H = theme["color"], g["pageW"], g["pageH"]
    d, pale = c["decor"], c.get("decor2", c["decor"])
    mx, cw = g["marginX"], g["contentW"]

    def dia(lo, cx, cy, s, **kw):
        _layout_shape(lo, "diamond", cx - s / 2, cy - s / 2, s, s, **kw)

    def frame(lo, page):
        _layout_shape(lo, "rect", 0.20, 0.20, W - 0.40, H - 0.40, line=d, pt=2.25)
        _layout_shape(lo, "rect", 0.29, 0.29, W - 0.58, H - 0.58, line=d, pt=0.75)
        if page == "content":
            y = g["titleBottom"] + 0.08
            _layout_shape(lo, "rect", mx, y, cw, 0.035, fill=d)
            _layout_shape(lo, "rect", mx, y + 0.065, cw, 0.01, fill=d)

    def ornate(lo, page):
        _layout_shape(lo, "rect", 0, 0, W, H, grad=("radial", c["glow"], c["bg"]))
        o, q = 0.24, 0.36
        _layout_shape(lo, "plaque", o, o, W - 2 * o, H - 2 * o, line=d, pt=2, adj=5200)
        _layout_shape(lo, "plaque", q, q, W - 2 * q, H - 2 * q, line=pale, pt=0.75, adj=5200)
        for cx in (o + 0.05, W - o - 0.05):
            for cy in (o + 0.05, H - o - 0.05):
                dia(lo, cx, cy, 0.24, fill=d)
        for cy in (0.30, H - 0.30):            # a jewel at the middle of the long sides
            dia(lo, W / 2, cy, 0.34, line=d, pt=1.5, fill=c["bg"])
            dia(lo, W / 2, cy, 0.15, fill=c["accent"])
            for s in (-1, 1):
                dia(lo, W / 2 + s * 0.38, cy, 0.14, fill=d)
        if page == "content":                  # title rule: a jewel, then a line that fades
            y = g["titleBottom"] + 0.14
            _layout_shape(lo, "rect", mx + 0.16, y - 0.01, cw - 0.16, 0.02, grad=("right", d, None))
            dia(lo, mx + 0.08, y, 0.16, fill=d)
        elif page in ("cover", "section"):
            y = g["ruleY"]["title" if page == "cover" else "section"]
            half = 3.6
            _layout_shape(lo, "rect", W / 2 - half, y - 0.01, half - 0.42, 0.02, fill=d)
            _layout_shape(lo, "rect", W / 2 + 0.42, y - 0.01, half - 0.42, 0.02, fill=d)
            _layout_shape(lo, "star4", W / 2 - 0.14, y - 0.14, 0.28, 0.28, fill=d, adj=14000)
            for s in (-1, 1):
                dia(lo, W / 2 + s * half, y, 0.13, fill=d)
                dia(lo, W / 2 + s * 0.42, y, 0.10, fill=d)

    def sprig(lo, tone, *a, **kw):
        """One sprig: leaves in `tone`, a darker stem, midribs in the page color."""
        stem, leaves, ribs = _sprig(*a, **kw)
        _layout_shape(lo, "stem", 0, 0, 0, 0, line=pale if tone == c["surface_hi"] else d, pt=1.25, path=stem)
        _layout_shape(lo, "leaves", 0, 0, 0, 0, fill=tone, path=leaves)
        _layout_shape(lo, "midribs", 0, 0, 0, 0, line=c["bg"], pt=0.75, path=ribs)

    def botanical(lo, page):
        faint, soft = c["surface_hi"], pale
        if page in ("cover", "section"):
            k = 1.0 if page == "cover" else 0.80
            # back to front: a broad faint branch, a round-leaved one, a slender dark one
            sprig(lo, faint, W + 0.2, 5.6 * k, 118, 5.6 * k, 34, 6, 1.75 * k, 0.46)
            sprig(lo, soft, W - 0.1, -0.2, 214, 4.3 * k, 34, 7, 0.92 * k, 0.72, spread=60)
            sprig(lo, d, W + 0.1, 2.6 * k, 196, 3.0 * k, -44, 8, 0.86 * k, 0.24, spread=40)
            if page == "cover":
                sprig(lo, soft, W + 0.1, 6.35, 166, 2.9, -22, 7, 0.90, 0.30, spread=44)
                sprig(lo, d, W - 0.55, H + 0.2, 92, 1.75, 22, 5, 0.50, 0.60, spread=58)
        else:
            sprig(lo, faint, W + 0.1, 1.75, 128, 1.9, 40, 5, 0.70, 0.46)
            sprig(lo, soft, W + 0.05, -0.1, 206, 1.75, 30, 6, 0.42, 0.70, spread=60)
            sprig(lo, d, W + 0.05, 0.75, 172, 1.05, 18, 5, 0.32, 0.26, spread=42)
            sprig(lo, soft, 0.12, H + 0.1, 84, 1.75, -10, 6, 0.36, 0.34, spread=46)
            if page == "content":
                y = g["titleBottom"] + 0.11
                _layout_shape(lo, "rect", mx, y, cw, 0.012, fill=pale)

    def lines(lo, name, segs, color, pt):
        _layout_shape(lo, name, 0, 0, 0, 0, line=color, pt=pt,
                      path=[q for s in segs for q in [("M", [s[0]])] + [("L", [v]) for v in s[1:]]])

    def glow(lo, x, y, w):
        """A lit horizontal line: two soft halos under a thin bright core."""
        for h, a in ((0.16, 0.10), (0.07, 0.25), (0.022, None)):
            _layout_shape(lo, "rect", x, y - h / 2, w, h, fill=d, alpha=a)

    def node(lo, cx, cy, tone, dm=0.13):
        _layout_shape(lo, "ellipse", cx - dm, cy - dm, 2 * dm, 2 * dm, fill=tone, alpha=0.18)
        _layout_shape(lo, "ellipse", cx - dm / 2, cy - dm / 2, dm, dm, fill=c["bg"], line=tone, pt=1.5)

    def chip(lo, x, y, s):
        """A processor seen from above, with traces running from its pins."""
        pin, n = s * 0.10, 6
        at = [s * (0.17 + 0.66 * q / (n - 1)) for q in range(n)]
        # Traces first, so the pins and the package sit on top of them.
        up = [[(x + at[q], y), (x + at[q], y - s * (0.20 + 0.07 * q)),
               (x + at[q] - s * 0.10, y - s * (0.30 + 0.07 * q)),
               (x - s * (0.95 - 0.13 * q), y - s * (0.30 + 0.07 * q))] for q in range(3)]
        up += [[(x + at[q], y), (x + at[q], 0)] for q in (3, 4)]
        side = [[(x + s, y + at[q]), (x + s * 1.18, y + at[q]), (x + s * 1.28, y + at[q] + s * 0.10),
                 (W, y + at[q] + s * 0.10)] for q in range(n)]
        down = [[(x + at[q], y + s), (x + at[q], y + s * (1.20 + 0.10 * (q % 3)))] for q in range(n)]
        left = [[(x, y + at[q]), (x - s * (0.18 + 0.07 * (q % 2)), y + at[q])] for q in range(1, n)]
        for k, runs in enumerate((up, side, down, left)):
            lines(lo, "trace", runs, pale, 1.25)
        for k, run in enumerate(up[:3] + down + left):
            node(lo, run[-1][0], run[-1][1], c["accent"] if k in (1, 6) else d, 0.055 * s)
        for q in at:
            for bx, by, bw, bh in ((x + q - pin / 4, y - pin, pin / 2, pin), (x + q - pin / 4, y + s, pin / 2, pin),
                                   (x - pin, y + q - pin / 4, pin, pin / 2), (x + s, y + q - pin / 4, pin, pin / 2)):
                _layout_shape(lo, "rect", bx, by, bw, bh, fill=d)
        _layout_shape(lo, "rect", x - 0.08, y - 0.08, s + 0.16, s + 0.16, fill=d, alpha=0.10)
        _layout_shape(lo, "rect", x, y, s, s, fill=c["surface"], line=d, pt=1.75)
        _layout_shape(lo, "ellipse", x + s * 0.07, y + s * 0.07, s * 0.07, s * 0.07, fill=c["accent"])
        _layout_shape(lo, "rect", x + s * 0.22, y + s * 0.22, s * 0.56, s * 0.56, fill=c["surface_hi"], line=pale, pt=1)
        for a in range(4):                     # the cores, one of them busy
            for b in range(4):
                _layout_shape(lo, "rect", x + s * (0.265 + 0.125 * a), y + s * (0.265 + 0.125 * b),
                              s * 0.095, s * 0.095, fill=d if (a, b) in ((1, 1), (2, 1), (2, 2)) else pale)

    def window(lo):
        """An application window: title bar with a prompt and three buttons, status bar."""
        x, y, w, h, bar = 0.30, 0.18, W - 0.60, H - 0.36, 0.34
        foot = g["footY"] - 0.05
        _layout_shape(lo, "rect", x, y, w, bar, fill=c["table_fill"])
        _layout_shape(lo, "rect", x, foot, w, y + h - foot, fill=c["surface_hi"])
        _layout_shape(lo, "rect", x, y, w, h, line=pale, pt=1.25)
        my = y + bar / 2
        lines(lo, "prompt", [((x + 0.17, my - 0.07), (x + 0.25, my), (x + 0.17, my + 0.07)),
                             ((x + 0.29, my + 0.075), (x + 0.41, my + 0.075))], d, 1.75)
        r0, e = x + w - 0.24, 0.055
        lines(lo, "button", [((r0 - e, my - e), (r0 + e, my + e)), ((r0 - e, my + e), (r0 + e, my - e)),
                             ((r0 - 0.36 - e, my - e), (r0 - 0.36 + e, my - e), (r0 - 0.36 + e, my + e),
                              (r0 - 0.36 - e, my + e), (r0 - 0.36 - e, my - e)),
                             ((r0 - 0.72 - e, my + e), (r0 - 0.72 + e, my + e))], c["muted"], 1.25)

    def cyber(lo, page):
        dim, turn = c["grid"], page in ("cover", "section")
        if not turn:                           # a flat ground there: the floor fades into it
            _layout_shape(lo, "rect", 0, 0, W, H, grad=("radial", c["glow"], c["bg"]))
        if turn:                               # a floor grid running to the horizon
            hz, vx = (5.0 if page == "cover" else 5.3), W * 0.70
            rows = [hz + (H - hz) * (n / 9.0) ** 2 for n in range(1, 9)]
            cols = []
            for n in range(-22, 23):           # clipped to the page at its edges
                bx = vx + n * 1.25
                tx, by = vx + n * 0.16, H
                if bx < 0 or bx > W:
                    edge = 0 if bx < 0 else W
                    by = hz + (H - hz) * (edge - tx) / (bx - tx)
                    bx = edge
                cols.append(((tx, hz), (bx, by)))
            lines(lo, "grid", [((0, y), (W, y)) for y in rows] + cols, dim, 0.75)
            _layout_shape(lo, "rect", 0, hz - 0.01, W, 0.02, fill=pale)
            _layout_shape(lo, "rect", 0, hz - 0.03, W * 0.72, H - hz + 0.03,
                          grad=("right", c["bg"], None))
        else:
            step = 0.5
            lines(lo, "grid", [((n * step, 0), (n * step, H)) for n in range(1, int(W / step) + 1)]
                  + [((0, n * step), (W, n * step)) for n in range(1, int(H / step))], dim, 0.5)
        if not turn:
            window(lo)
            if page == "content":
                _layout_shape(lo, "rect", mx, g["titleBottom"] + 0.10, cw, 0.014, fill=d)
            return
        k = 1.0 if page == "cover" else 0.78
        chip(lo, W - 2.45 * k, 1.42 * k, 1.75 * k)
        o, a = 0.22, 0.42                      # viewfinder brackets at the corners
        lines(lo, "bracket", [((o, o + a), (o, o), (o + a, o)),
                              ((o, H - o - a), (o, H - o), (o + a, H - o)),
                              ((W - o - a, H - o), (W - o, H - o), (W - o, H - o - a))], d, 2)
        y = g["ruleY"]["title" if page == "cover" else "section"]
        glow(lo, mx, y, cw * 0.70)
        _layout_shape(lo, "rect", mx + cw * 0.70 + 0.10, y - 0.14, 0.15, 0.28, fill=d)   # cursor

    draw = {"frame": frame, "ornate": ornate, "botanical": botanical, "cyber": cyber}
    for n, key, page in ((CONTENT_LAYOUT, "content", "content"), (TWO_CONTENT_LAYOUT, "content", "content"),
                         (IMAGE_LAYOUT, "content", "content"), (STATEMENT_LAYOUT, "content", "words"),
                         (QUOTE_LAYOUT, "content", "words"), (TITLE_LAYOUT, "cover", "cover"),
                         (SECTION_LAYOUT, "section", "section")):
        if _decor(theme, key) in draw:
            draw[_decor(theme, key)](prs.slide_layouts[n], page)


def _dress_part(slide, theme, x, y, w, h, hot=False):
    """The ground of one card / step in a decorated theme, drawn under its text."""
    kind, c = _decor(theme, "parts"), theme["color"]
    edge = c["accent"] if hot else c["decor"]
    if kind == "outline":
        _part(slide, "decor", x, y, w, h, theme, line=edge)
    elif kind == "plaque":
        for inset, line in ((0.0, edge), (0.07, None)):
            sp = _part(slide, "decor", x + inset, y + inset, w - 2 * inset, h - 2 * inset, theme,
                       fill=c["surface_hi"] if inset else c["surface"], line=line, shape="plaque")
            sp.adjustments[0] = 0.14 / min(w, h)
    elif kind == "chamfer":
        sp = _part(slide, "decor", x, y, w, h, theme, fill=c["surface"], line=edge, shape="chamfer")
        sp.adjustments[0], sp.adjustments[1] = 0.0, 0.20 / min(w, h)
    elif kind == "soft":
        _part(slide, "decor", x, y, w, h, theme, fill=c["surface"])
        _part(slide, "decor", x, y, w, 0.06, theme, fill=edge)


def _inset_part(sp, theme):
    tf = sp.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Inches(_u(theme, 2.6))


def _head_ink(sp, theme):
    """First line of a decorated part (the label, or a step's number) in `head_ink`."""
    for run in sp.text_frame.paragraphs[0].runs:
        run.font.color.rgb = RGBColor.from_string(theme["color"].get("head_ink", theme["color"]["ink"]))


def setup_layouts(prs, theme, g):
    """Configure — ONCE, on the layouts — the geometry of every placeholder the
    default renderer writes into. Slides created from a layout INHERIT this, so
    titles AND body content are master-governed: reposition a placeholder on the
    layout in PowerPoint and every slide built on it moves together."""
    gutter = 0.5
    col_w = (g["contentW"] - gutter) / 2

    # Title and Content: bottom-anchored title region + body region on the grid.
    ct, cbodies = _phs_by_role(prs.slide_layouts[CONTENT_LAYOUT])
    _place(ct, g["marginX"], g["top"], g["titleW"], g["titleH"])
    ct.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM   # two-line titles grow upward
    if cbodies:
        _place(cbodies[0], g["marginX"], g["bodyTop"], g["contentW"], g["bodyH"])
        cbodies[0].text_frame.vertical_anchor = MSO_ANCHOR.TOP

    # Quote: its own layout ("Title Only"). The block is indented so the vertical
    # bar (drawn at the margin) reads as a blockquote; anchored TOP so the bar and
    # the first line start together.
    qt, _ = _phs_by_role(prs.slide_layouts[QUOTE_LAYOUT])
    q = g["quoteSlide"]
    if qt is not None:
        _place(qt, g["marginX"] + q["indent"], q["top"], g["contentW"] - q["indent"], q["h"])
        qt.text_frame.vertical_anchor = MSO_ANCHOR.TOP

    # Title Slide: title block on the rule, subtitle below it.
    ts, tsb = _phs_by_role(prs.slide_layouts[TITLE_LAYOUT])
    tt = g["titleSlide"]
    _place(ts, g["marginX"], tt["title"][0], g["turnW"], tt["title"][1])
    ts.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    if tsb:
        _place(tsb[0], g["marginX"], tt["sub"][0], g["turnW"], tt["sub"][1])
        tsb[0].text_frame.vertical_anchor = MSO_ANCHOR.TOP

    # Section Header: "1. Title" bottom-anchored onto the rule. The number is part of
    # that line, so the layout's body placeholder is not used by the builder.
    sc, scb = _phs_by_role(prs.slide_layouts[SECTION_LAYOUT])
    ss = g["sectionSlide"]
    _place(sc, g["marginX"], ss["title"][0], g["turnW"], ss["title"][1])
    sc.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    if scb:
        _place(scb[0], g["marginX"], ss["number"][0], g["contentW"], ss["number"][1])
        scb[0].text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM

    # Statement: sentence bottom-anchored onto the rule, gloss below it. The
    # sentence's baseline is fixed whether it runs one line or three, so every
    # statement in the deck lands in the same place.
    st_layout = prs.slide_layouts[STATEMENT_LAYOUT]
    try:
        st_layout.name = STATEMENT_LAYOUT_NAME
    except Exception:
        pass
    sm = g["statementSlide"]
    st_w = g["contentW"] * sm["widthFrac"]
    for ph in st_layout.placeholders:
        pt = ph.placeholder_format.type
        if pt in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
            _place(ph, g["marginX"], sm["text"][0], st_w, sm["text"][1])
            ph.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
        elif pt == PP_PLACEHOLDER.BODY:
            _place(ph, g["marginX"], sm["sub"][0], st_w, sm["sub"][1])
            ph.text_frame.vertical_anchor = MSO_ANCHOR.TOP

    # Title Slide: a presenter block (name / affiliation / date) below the
    # subtitle. The stock layout has no slot for it, so one BODY placeholder is
    # added to the LAYOUT (idx 13) and every title slide inherits it.
    _add_presenter_placeholder(prs.slide_layouts[TITLE_LAYOUT], g)

    # Page furniture, on every layout: the running footer sits right-aligned
    # beside the page number, both at the footer line. Formatting lives in the
    # layout's list style so the slide-level instances inherit it.
    for layout in prs.slide_layouts:
        for ph in layout.placeholders:
            pt = ph.placeholder_format.type
            if pt == PP_PLACEHOLDER.SLIDE_NUMBER:
                _place(ph, g["pageW"] - g["marginX"] - PAGE_NUM_W, g["footY"], PAGE_NUM_W, 0.3)
                _furniture_style(ph, theme, PP_ALIGN.RIGHT)
            elif pt == PP_PLACEHOLDER.FOOTER:
                _place(ph, g["pageW"] - g["marginX"] - PAGE_NUM_W - FOOTER_W, g["footY"],
                       FOOTER_W, 0.3)
                _furniture_style(ph, theme, PP_ALIGN.RIGHT)
    # Two Content: title region + two body columns on the grid.
    tc, tcb = _phs_by_role(prs.slide_layouts[TWO_CONTENT_LAYOUT])
    _place(tc, g["marginX"], g["top"], g["titleW"], g["titleH"])
    tc.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    for idx, ph in enumerate(tcb[:2]):
        _place(ph, g["marginX"] + idx * (col_w + gutter), g["bodyTop"], col_w, g["bodyH"])
        ph.text_frame.vertical_anchor = MSO_ANCHOR.TOP

    # Picture with Caption: title region, image region, caption band beneath it.
    im = prs.slide_layouts[IMAGE_LAYOUT]
    it, itb = _phs_by_role(im)
    ipic = _picture_ph(im)
    _place(it, g["marginX"], g["top"], g["titleW"], g["titleH"])
    it.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    cap_top = g["footY"] - 1.3
    if ipic is not None:
        _place(ipic, g["marginX"], g["bodyTop"], g["contentW"], cap_top - g["bodyTop"] - 0.16)
    if itb:
        _place(itb[0], g["marginX"], cap_top, g["contentW"], 1.2)
        itb[0].text_frame.vertical_anchor = MSO_ANCHOR.TOP


def _furniture_style(ph, theme, align):
    """Size, color, font and alignment of a footer-family placeholder, set once
    in the LAYOUT's list style (`a:lstStyle/a:lvl1pPr`) so the per-slide
    instances inherit them instead of carrying their own formatting."""
    tx = ph._element.find(qn("p:txBody"))
    if tx is None:
        return
    lst = tx.find(qn("a:lstStyle"))
    if lst is None:
        lst = tx.makeelement(qn("a:lstStyle"), {})
        body_pr = tx.find(qn("a:bodyPr"))
        if body_pr is not None:
            body_pr.addnext(lst)
        else:
            tx.insert(0, lst)
    for old in lst.findall(qn("a:lvl1pPr")):
        lst.remove(old)
    lvl = lst.makeelement(qn("a:lvl1pPr"), {"algn": {PP_ALIGN.RIGHT: "r", PP_ALIGN.CENTER: "ctr"}
                                            .get(align, "l")})
    d = lvl.makeelement(qn("a:defRPr"), {"sz": str(int(theme["size"]["page_number"] * 100))})
    fill = d.makeelement(qn("a:solidFill"), {})
    fill.append(fill.makeelement(qn("a:srgbClr"), {"val": theme["color"]["muted"]}))
    d.append(fill)
    for tag in ("a:latin", "a:ea"):
        d.append(d.makeelement(qn(tag), {"typeface": theme["font"]["body"]}))
    lvl.append(d)
    lst.insert(0, lvl)
    tf = ph.text_frame
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0


def _add_presenter_placeholder(layout, g):
    """Add one BODY placeholder (idx PRESENTER_IDX) to the title layout, cloned
    from its subtitle placeholder so it carries the same inheritance chain."""
    for ph in layout.placeholders:
        if ph.placeholder_format.idx == PRESENTER_IDX:
            return ph
    _, bodies = _phs_by_role(layout)
    if not bodies:
        return None
    el = copy.deepcopy(bodies[0]._element)
    ids = [int(e.get("id")) for e in layout.shapes._spTree.iter(qn("p:cNvPr")) if e.get("id")]
    el.nvSpPr.cNvPr.set("id", str(max(ids + [1]) + 1))
    el.nvSpPr.cNvPr.set("name", "Presenter Placeholder")
    ph_el = el.nvSpPr.nvPr.find(qn("p:ph"))
    ph_el.set("type", "body")
    ph_el.set("idx", str(PRESENTER_IDX))
    layout.shapes._spTree.insert_element_before(el, "p:extLst")
    for ph in layout.placeholders:
        if ph.placeholder_format.idx == PRESENTER_IDX:
            _place(ph, g["marginX"], g["titleSlide"]["presenter"][0], g["contentW"],
                   g["titleSlide"]["presenter"][1])
            ph.text_frame.vertical_anchor = MSO_ANCHOR.TOP
            return ph
    return None


def _clone_furniture(slide, ph_type):
    """Give the slide its own instance of the layout's footer-family placeholder
    (footer / slide number) — what PowerPoint does for "Apply to All". The
    copy has no geometry of its own, so it follows the layout."""
    for sh in slide.placeholders:
        if sh.placeholder_format.type == ph_type:
            return sh
    for ph in slide.slide_layout.placeholders:
        if ph.placeholder_format.type != ph_type:
            continue
        el = copy.deepcopy(ph._element)
        sp_pr = el.find(qn("p:spPr"))
        if sp_pr is not None:
            for child in list(sp_pr):
                sp_pr.remove(child)
        new_id = slide.shapes._next_shape_id
        el.nvSpPr.cNvPr.set("id", str(new_id))
        slide.shapes._spTree.insert_element_before(el, "p:extLst")
        for sh in slide.shapes:
            if sh.shape_id == new_id:
                return sh
    return None


def _apply_footer(prs, theme, slides, skip_types=()):
    """`meta.footer`: the running footer text on every slide, in the layout's
    FOOTER placeholder — master-governed, not a textbox per slide."""
    text = (theme.get("footer") or "").strip()
    if not text:
        return
    for slide, s in zip(_built_slides(prs, slides), slides):
        if (s or {}).get("type", "bullets") in skip_types:
            continue
        ph = _clone_furniture(slide, PP_PLACEHOLDER.FOOTER)
        if ph is None:
            continue
        tf = ph.text_frame
        tf.clear()
        run = tf.paragraphs[0].add_run()
        run.text = text
        _ink_furniture(run._r.get_or_add_rPr(), theme)


def _fit_title_size(text, theme, g, width=None, hi=None, lo=None):
    """Largest size in [lo, hi] (default [title_min, title_max]) that keeps the
    title to two lines. Returns (size, overflow) — overflow True means it still
    needs >2 lines at the floor, so we keep it at the floor (never tiny) and
    warn to split/shorten."""
    sz, w = theme["size"], (width or g["contentW"])
    hi = int(hi if hi is not None else sz["title_max"])
    lo = int(lo if lo is not None else sz["title_min"])
    for size in range(hi, lo - 1, -1):
        if _est_lines(text, size, w) <= 2:
            return size, False
    return lo, True


def _set_bg(slide, theme):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(theme["color"]["bg"])


def _rule_wanted(theme, family):
    """`rule` in the theme: false = never; true / "turns" = only on the pages
    that open a part (title, section); "all" = also under every
    content title. A mark on every page is wallpaper, not punctuation — which is
    why the default stops at the turns."""
    rule = theme.get("rule", True)
    if rule in (False, None, "none"):
        return False
    if family == "content":
        return rule == "all"
    return True


def _hairline(slide, theme, g, y, family="turn"):
    """A thin neutral rule across the text width. Not a short colored dash: that mark is
    the most recognisable signature of a generated deck."""
    if not _rule_wanted(theme, family):
        return
    if family == "turn" and _decor(theme, "cover") in ("ornate", "cyber"):
        return                     # the layout carries its own ornamented rule
    w = g["contentW"] * (0.58 if _decor(theme, "cover") == "botanical" else 1.0)
    ln = _seg(slide, g["marginX"], y, g["marginX"] + w, y,
              theme["color"]["rule"], 0.75, descr="rule")
    ln.name = ANNOT_PREFIX + "rule"


def _section_label(number, title):
    """"1. Title": the number at the size of the words it numbers, no zero padding."""
    title = str(title or "").strip()
    if number is None or not str(number).strip():
        return title
    n = str(number).strip().rstrip(".．、)")
    if n.isdigit():
        n = str(int(n))
    return ("%s. %s" % (n, title)).strip()


def _title(slide, theme, g, text, idx):
    """Write the title into the inherited layout title placeholder, auto-fit size."""
    text = text or ""
    size, overflow = _fit_title_size(text, theme, g, width=g["titleW"])
    if overflow:
        _warn("slide %d: title needs >2 lines even at %dpt — shorten or split: %r"
              % (idx, int(theme["size"]["title_min"]), text[:24] + ("…" if len(text) > 24 else "")))
    ph = slide.shapes.title
    tf = ph.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.BOTTOM
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    p.line_spacing = 1.12
    _no_bullet(p)
    run = p.add_run()
    run.text = text
    _set_run_font(run, name=theme["font"]["heading"], size=size, bold=True,
                  color=theme["color"]["ink"])
    _hairline(slide, theme, g, g["ruleY"]["content"], family="content")


def _lead_para(tf, theme, text, first=True):
    """The lead: one bold sentence that supports the title, set a step above the
    body. Title (claim) -> lead (the supporting sentence) -> bullets (evidence):
    three levels the eye can tell apart, instead of one claim and a list."""
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    _no_bullet(p)
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", "0")
    pPr.set("indent", "0")
    p.space_after = Pt(12)
    p.line_spacing = 1.3
    run = p.add_run()
    run.text = str(text)
    _set_run_font(run, name=theme["font"]["heading"], size=theme["size"]["body_lead"],
                  bold=True, color=theme["color"]["ink"])
    return p


def _fill_bullets(tf, theme, items, lead=None):
    sz = theme["size"]
    first = True
    if lead:
        _lead_para(tf, theme, lead)
        first = False
    for it in _normalize_bullets(items):
        lvl = it["level"]
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        _bullet_para(p, _marker(theme, lvl), lvl, theme["font"]["body"])
        run = p.add_run()
        run.text = it["text"]
        _set_run_font(run, name=theme["font"]["body"],
                      size=sz["body"] if lvl == 0 else sz["body_sub"],
                      color=theme["color"]["ink" if lvl == 0 else "muted"])


def _bullets_height(items, theme, width, heading=None, lead=None):
    """Estimate the rendered height (inches) of a bullet column at readable sizes."""
    sz = theme["size"]
    h = 0.0
    if lead:
        h += _est_lines(lead, sz["body_lead"], width) * (sz["body_lead"] * 1.3 / 72) + 12 / 72
    if heading:
        h += _est_lines(heading, sz["body"], width) * (sz["body"] * 1.32 / 72) + 8 / 72
    for it in _normalize_bullets(items):
        size = sz["body"] if it["level"] == 0 else sz["body_sub"]
        avail = width - (0.24 + 0.24 * it["level"])
        h += _est_lines(it["text"], size, avail) * (size * 1.34 / 72) + 9 / 72
    return h


def _lead_band(slide, theme, g, s, i, bodies=None):
    """`lead:` on a slide whose body is not a bullet list (table, chart, figure,
    two columns, a composed part): one bold sentence across the top of the body
    region, and every body placeholder re-placed below it so the content that
    follows reads the smaller region. Returns the height taken (in)."""
    text = s.get("lead")
    # a `lead` TYPE slide uses `lead:` for its featured item (a dict) — not this
    if not isinstance(text, str) or not text.strip():
        return 0.0
    if bodies is None:
        _, bodies = _phs_by_role(slide)
    if bodies:
        x = min(Emu(b.left).inches for b in bodies)
        y = min(Emu(b.top).inches for b in bodies)
        w = max(Emu(b.left + b.width).inches for b in bodies) - x
    else:
        x, y, w = g["marginX"], g["bodyTop"], g["contentW"]
    size = theme["size"]["body_lead"]
    lh = _est_lines(text, size, w) * size * 1.3 / 72 + 0.22
    tf = add_textbox(slide, x, y, w, lh, name="part/lead")
    _lead_para(tf, theme, text)
    for b in bodies:
        bx, by = Emu(b.left).inches, Emu(b.top).inches
        bw, bh = Emu(b.width).inches, Emu(b.height).inches
        _place(b, bx, by + lh, bw, max(0.5, bh - lh))
        if not (b.name or "").startswith("part/"):
            b.name = "part/lead-body"      # this geometry IS the composition (lead above)
    return lh


def _takeaway_room(theme, s, bodies):
    """`takeaway:` on a table, two-column, cards or steps slide: one sentence below the body,
    outside it, for what the slide leads to. Reserves a band at the bottom of the body region and
    shrinks the body placeholder so the table cannot run into it. Returns the band's
    (x, y, w, h) in inches, or None."""
    text = s.get("takeaway")
    if not isinstance(text, str) or not text.strip() or not bodies:
        return None
    x = min(Emu(b.left).inches for b in bodies)
    w = max(Emu(b.left + b.width).inches for b in bodies) - x
    bottom = max(Emu(b.top + b.height).inches for b in bodies)
    size = theme["size"]["body_lead"]
    th = _est_lines(text, size, w - 0.2) * size * 1.3 / 72 + 0.22
    for b in bodies:
        bx, by = Emu(b.left).inches, Emu(b.top).inches
        bw = Emu(b.width).inches
        _place(b, bx, by, bw, max(0.5, bottom - th - 0.15 - by))
    return (x, bottom - th, w, th)


def _takeaway_band(slide, theme, s, box):
    if not box:
        return
    x, y, w, h = box
    tf = add_textbox(slide, x, y, w, h, name="part/takeaway")
    _lead_para(tf, theme, s["takeaway"])


def _check_body_overflow(height_in, g, idx):
    if height_in > g["bodyH"] + 0.05:
        _warn("slide %d: body needs ~%.1f in but only %.1f in fits at readable sizes"
              " — split into two slides (one message per slide)" % (idx, height_in, g["bodyH"]))


def _source(slide, theme, g, text):
    if not text:
        return
    w = g["contentW"] - PAGE_NUM_W - ((FOOTER_W + 0.2) if theme.get("footer") else 0)
    # On the footer line itself (footY): the source IS footer furniture, and the
    # design checker reads "below the footer line" literally.
    tf = add_textbox(slide, g["marginX"], g["footY"], w, 0.3)
    set_simple(tf, text, theme, font="body", size=theme["size"]["source"], color="muted")


# Page furniture is named `annot/<kind>` so audit_pptx / extract_deck can tell it
# from content someone floated onto the slide. (The source line is left unnamed
# on purpose: extract_deck recovers it from the footer band as `source:`.)
ANNOT_PREFIX = "annot/"


def _page_number(slide, theme, g, n):
    """The page number as the layout's SLIDE_NUMBER placeholder — a real
    `slidenum` field, so reordering slides in PowerPoint renumbers them."""
    if not theme.get("pageNumbers"):
        return
    ph = _clone_furniture(slide, PP_PLACEHOLDER.SLIDE_NUMBER)
    if ph is None:
        return
    for t in ph._element.iter(qn("a:t")):
        t.text = str(n)             # the field's cached value; viewers recompute
    for rpr in ph._element.iter(qn("a:rPr")):
        _ink_furniture(rpr, theme)


def _ink_furniture(rpr, theme):
    """State the color on the run too: some viewers skip the list style and fall back to
    the stock master's pale tint, which makes small text faint as well."""
    for old in rpr.findall(qn("a:solidFill")):
        rpr.remove(old)
    fill = rpr.makeelement(qn("a:solidFill"), {})
    fill.append(fill.makeelement(qn("a:srgbClr"), {"val": theme["color"]["muted"]}))
    rpr.insert(0, fill)


def _eyebrow(slide, theme, g, text):
    """The running section label above a content title: where in the argument
    this page sits. It carries information (the reader's position), which is
    what lets it on the page; it is also what keeps ten content pages from
    reading as ten copies of one skeleton."""
    if not text:
        return
    tf = add_textbox(slide, g["marginX"], g["top"] - 0.34, g["contentW"], 0.26,
                     name=ANNOT_PREFIX + "eyebrow")
    set_simple(tf, text, theme, font="body", size=theme["size"]["eyebrow"], color="muted")


CONTENT_FAMILY = ("bullets", "two_col", "big_number", "image", "table", "chart",
                  "cards", "steps", "matrix", "split", "lead", "panels", "figure",
                  "dashboard", "decision")


def _apply_eyebrows(prs, theme, g, slides):
    """After the deck is built: label every content page with the section it
    belongs to. Pages before the first `section` get no label. Off unless
    `meta.eyebrow: true`: a label on every page is worth it only in a long deck."""
    if not theme.get("eyebrow", False):
        return
    current = None
    for slide, s in zip(_built_slides(prs, slides), slides):
        t = (s or {}).get("type", "bullets")
        if t == "section":
            current = _section_label(s.get("number"), s.get("title"))
        elif t in CONTENT_FAMILY and current:
            _eyebrow(slide, theme, g, current)


def _fill_col(tf, theme, col):
    """Write a column's heading (bold, marked ■) + bullets into a placeholder text frame."""
    items = _normalize_bullets(col.get("bullets"))
    first = True
    if col.get("heading"):
        p = tf.paragraphs[0]
        # The mark is a real bullet character, so the heading's text stays clean.
        _bullet_para(p, "■", 0, theme["font"]["body"], space_after=8, hang=0.32)
        run = p.add_run()
        run.text = col["heading"]
        _set_run_font(run, name=theme["font"]["heading"], size=theme["size"]["body"],
                      bold=True, color=theme["color"].get("head_ink", theme["color"]["ink"]))
        first = False
    for it in items:
        lvl = it["level"]
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        _bullet_para(p, _marker(theme, lvl), lvl, theme["font"]["body"])
        run = p.add_run()
        run.text = it["text"]
        _set_run_font(run, name=theme["font"]["body"],
                      size=theme["size"]["body"] if lvl == 0 else theme["size"]["body_sub"],
                      color=theme["color"]["ink" if lvl == 0 else "muted"])


def _trailing_para(tf, text, theme, font, size, color, space_before=6):
    """Add a non-bulleted trailing line (attribution, big-number caption)."""
    p = tf.add_paragraph()
    _no_bullet(p)
    p.space_before = Pt(space_before)
    run = p.add_run()
    run.text = text
    _set_run_font(run, name=theme["font"][font], size=size, color=theme["color"][color])
    return p


# ---------------------------------------------------------------------------
# COMPOSED PARTS — the closed vocabulary.
#
# The rule that keeps this from becoming decoration: a part is only ever drawn
# because the CONTENT has that shape (three parallel units -> cards; a real
# sequence -> steps; two meaningful axes -> matrix). Nothing here is available
# as an ornament, and every part carries a name (`part/<kind>`) so `audit_pptx.py`
# can tell a composed graphic from a textbox someone floated onto the slide.
#
# Geometry always comes from the BODY PLACEHOLDER's region: the layout still
# decides where content lives, the part just fills that region and the emptied
# placeholder is dropped (the same contract `image` slides use).
# ---------------------------------------------------------------------------
def _region(slide, theme, g, i, drop=True):
    """(x, y, w, h) of the body placeholder, in inches; the placeholder is then
    dropped so it cannot sit empty behind the part."""
    _, bodies = _phs_by_role(slide)
    if not bodies:
        _warn("slide %d: layout has no body placeholder — the part was placed on "
              "the content grid instead" % i)
        return g["marginX"], g["bodyTop"], g["contentW"], g["bodyH"]
    ph = bodies[0]
    r = (Emu(ph.left).inches, Emu(ph.top).inches,
         Emu(ph.width).inches, Emu(ph.height).inches)
    if drop:
        _drop_placeholder(ph)
    return r


def _part(slide, kind, x, y, w, h, theme, fill=None, line=None, shape=None):
    """One part of the vocabulary: a rectangle with the deck's single radius, its
    single line weight, no shadow, and a name that records what it is.
    `shape` changes the outline for a part whose kind differs from its neighbours:
    "ellipse" (a step in a cycle, an action) or "pill" (fully rounded ends)."""
    radius = theme["shape"]["radius"]
    if shape == "ellipse":
        shape_kind, radius = MSO_SHAPE.OVAL, 0
    elif shape == "plaque":
        shape_kind, radius = MSO_SHAPE.PLAQUE, 0
    elif shape == "chamfer":
        shape_kind, radius = MSO_SHAPE.SNIP_2_DIAG_RECTANGLE, 0
    elif shape == "pill":
        shape_kind, radius = MSO_SHAPE.ROUNDED_RECTANGLE, min(w, h) / 2.0
    else:
        shape_kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius > 0 else MSO_SHAPE.RECTANGLE
    sp = slide.shapes.add_shape(shape_kind, Inches(x), Inches(y), Inches(w), Inches(h))
    sp.name = "part/%s" % kind
    # The theme style's effect reference adds a soft shadow in some renderers;
    # a part never carries one.
    for ref in sp._element.findall(".//" + qn("a:effectRef")):
        ref.set("idx", "0")
    if radius > 0:
        try:    # the adjustment is the radius as a fraction of the shorter side
            sp.adjustments[0] = max(0.0, min(0.5, radius / max(0.01, min(w, h))))
        except Exception:
            pass
    if fill:
        sp.fill.solid()
        sp.fill.fore_color.rgb = RGBColor.from_string(fill)
    else:
        sp.fill.background()
    if line:
        sp.line.color.rgb = RGBColor.from_string(line)
        sp.line.width = Pt(theme["shape"]["line"])
    else:
        sp.line.fill.background()
    try:
        sp.shadow.inherit = False        # no drop shadow, ever
    except Exception:
        pass
    tf = sp.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    pad = Inches(_u(theme, 2))
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = pad
    return sp


def _part_text(sp, theme, label, text, index=None, accent=False):
    """Label (+ optional index) then explanation, inside a part. Every paragraph
    is aligned LEFT explicitly: text in an autoshape defaults to centered, and a
    deck whose cards are centered while its bullets are not reads as careless."""
    tf = sp.text_frame
    tf.clear()
    c = theme["color"]
    first = True
    if index is not None:
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        _no_bullet(p)
        p.space_after = Pt(3)
        run = p.add_run()
        run.text = str(index)
        _set_run_font(run, name=theme["font"]["heading"], size=theme["size"]["part_index"],
                      bold=True, color=c["muted"])
        first = False
    if label:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        _no_bullet(p)
        p.space_after = Pt(5)
        p.line_spacing = 1.15
        run = p.add_run()
        run.text = str(label)
        _set_run_font(run, name=theme["font"]["heading"], size=theme["size"]["part_label"],
                      bold=True, color=c["accent"] if accent else c["ink"])
        first = False
    if text:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        _no_bullet(p)
        p.line_spacing = 1.25
        run = p.add_run()
        run.text = str(text)
        _set_run_font(run, name=theme["font"]["body"], size=theme["size"]["part_text"],
                      color=c["muted"])


def _part_items(s, key):
    """[{label, text}] from a list of strings or dicts — or from a single dict,
    which is how a one-item field like `lead:` is naturally written."""
    v = s.get(key)
    if isinstance(v, dict):
        return [{"label": v.get("label", ""), "text": v.get("text", "")}]
    out = []
    for it in v or []:
        if isinstance(it, str):
            out.append({"label": it, "text": ""})
        else:
            out.append({"label": it.get("label", ""), "text": it.get("text", "")})
    return out


def _part_height(items, theme, w, min_h, max_h):
    """Tall enough for the wordiest item at readable sizes, within the region.

    The padding is counted TWICE — once for the left/right margins that narrow the
    line, once for the top/bottom margins that add height — plus the gap the label
    leaves under itself. Missing either one puts the last line on the card's edge."""
    pad = _u(theme, 4)                      # both margins, horizontally
    inner = max(0.5, w - pad)
    label_gap = 5 / 72.0                    # _part_text's space_after under the label
    need = 0.0
    for it in items:
        lines_l = _est_lines(it["label"], theme["size"]["part_label"], inner)
        lines_t = _est_lines(it["text"], theme["size"]["part_text"], inner)
        need = max(need, lines_l * theme["size"]["part_label"] * 1.3 / 72.0
                   + (label_gap if lines_l and lines_t else 0.0)
                   + lines_t * theme["size"]["part_text"] * 1.5 / 72.0)
    return max(min_h, min(max_h, need + pad))


def _fill_height(theme, s, h, ch):
    """With meta.shape.fill (or a slide's `fill:`), a row of parts takes at least that
    share of the body region. A projected talk slide holds a few words per card; hugging
    them leaves a thin strip under the title and an empty lower half."""
    f = s.get("fill", theme["shape"].get("fill", 0)) or 0
    try:
        f = float(f)
    except (TypeError, ValueError):
        f = 0.0
    if f <= 0:
        return ch, False
    return max(ch, min(h, h * min(f, 1.0))), True


def _center_part(sp, theme, w, h, items):
    """Text placed in the middle of a tall part — as a block sized for the WORDIEST part
    of the row, so the labels of every part start on one line. (Anchoring each part to
    its own middle put a one-line label higher than a two-line one beside it.) A roomier
    side margin when the part is wide enough to spare it."""
    tf = sp.text_frame
    tf.vertical_anchor = MSO_ANCHOR.TOP
    if w >= 3.5:
        tf.margin_left = tf.margin_right = Inches(_u(theme, 3))
    need = _part_height(items, theme, w, 0.0, 99.0)      # content + both paddings
    pad = _u(theme, 2)
    tf.margin_top = Inches(max(pad, (h - need) / 2.0 + pad))


def _ruled_row(theme, s, items, cw, h):
    """(theme, height, drop, tall) for a row of unboxed columns.

    A row that only hugs its words leaves a strip under the title and an empty lower half.
    So: the largest type the columns can carry, columns at least half the body region tall
    (the dividers show that height), and the rest of the slack split so the row sits a
    little below the title instead of hanging from it."""
    base = theme["size"]
    for up in (4, 2, 0):
        th = dict(theme)
        th["size"] = dict(base, part_label=base["part_label"] + up,
                          part_text=base["part_text"] + min(up, 2))
        need = _part_height(items, th, cw - (0.12 if _decor(theme, "parts") else 0.0), 0.0, 99.0) + (0.15 if _decor(theme, "parts") else 0.0)
        if need <= h * 0.55:
            break
    ch, tall = _fill_height(th, s, h, min(h, need))
    if not tall:
        ch = min(h, max(need, h * 0.5))
    return th, ch, (h - ch) * 0.22, tall


def _render_cards(slide, theme, g, s, i):
    """2-4 EQUIVALENT units, side by side. Equivalent is the condition: if the
    items are not the same kind of thing, they are a list, not cards."""
    items = _part_items(s, "cards")
    if not 2 <= len(items) <= 4:
        _warn("slide %d: cards takes 2-4 equivalent items (got %d) — use bullets, or split"
              % (i, len(items)))
        if not items:
            return
    x, y, w, h = _region(slide, theme, g, i)
    n = len(items)
    gap = _u(theme, 4)
    cw = (w - gap * (n - 1)) / n
    theme, ch, drop, tall = _ruled_row(theme, s, items, cw, h)
    y += drop
    emph = s.get("emphasis")
    c = theme["color"]
    for k, it in enumerate(items):
        hot = (emph is not None and int(emph) == k + 1)
        left = x + k * (cw + gap)
        # Columns separated by lines, not boxes. The first column's text starts on the
        # title's left edge, so the text needs no inset on that side.
        if _decor(theme, "parts"):
            _dress_part(slide, theme, left, y, cw, ch, hot)
            sp = _part(slide, "card", left, y, cw, ch, theme)
            _inset_part(sp, theme)
            _part_text(sp, theme, it["label"], it["text"], accent=hot)
            if not hot:
                _head_ink(sp, theme)
            continue
        sp = _part(slide, "card", left, y, cw, ch, theme)
        sp.text_frame.margin_left = 0
        _part_text(sp, theme, it["label"], it["text"], accent=hot)
        if tall:
            _center_part(sp, theme, cw, ch, items)
            sp.text_frame.margin_left = 0
        if k:
            _seg(slide, left - gap / 2, y + _u(theme, 2), left - gap / 2, y + ch,
                 c["rule"], 0.75, descr="rule")


def _render_steps(slide, theme, g, s, i):
    """A real sequence, 3-5 stages. This is the ONE archetype allowed to draw
    arrows, because here the arrow encodes the order that the content has."""
    items = _part_items(s, "steps")
    if not 3 <= len(items) <= 5:
        _warn("slide %d: steps takes 3-5 stages (got %d) — beyond that it is a process "
              "diagram, not a slide" % (i, len(items)))
        if not items:
            return
    x, y, w, h = _region(slide, theme, g, i)
    n = len(items)
    arrow_w, arrow_gap = _u(theme, 3), _u(theme, 1)
    span = arrow_w + arrow_gap * 2
    cw = (w - span * (n - 1)) / n
    theme, ch, drop, tall = _ruled_row(theme, s, items, cw, h)
    y += drop
    c = theme["color"]
    for k, it in enumerate(items):
        left = x + k * (cw + span)
        dressed = _decor(theme, "parts")
        if dressed:
            _dress_part(slide, theme, left, y, cw, ch)
        sp = _part(slide, "step", left, y, cw, ch, theme)
        if dressed:
            _inset_part(sp, theme)
        _part_text(sp, theme, it["label"], it["text"], index="%d" % (k + 1))
        if dressed:
            _head_ink(sp, theme)
        else:
            sp.text_frame.margin_left = 0
            if tall:
                _center_part(sp, theme, cw, ch, items)
                sp.text_frame.margin_left = 0
            _seg(slide, left, y, left + cw, y, c["rule"], 0.75, descr="rule")
        if k < n - 1:
            # A small triangle, not Office's block arrow: the mark has to say
            # "then" without becoming the loudest thing on the slide.
            tip = _u(theme, 1.6)
            ar = slide.shapes.add_shape(
                MSO_SHAPE.ISOSCELES_TRIANGLE,
                Inches(left + cw + arrow_gap + (arrow_w - tip) / 2),
                Inches(y + (ch / 2 if dressed else 0) - tip / 2), Inches(tip), Inches(tip))
            ar.rotation = 90
            ar.name = "part/arrow"
            ar.fill.solid()
            ar.fill.fore_color.rgb = RGBColor.from_string(c["muted"])
            ar.line.fill.background()
            try:
                ar.shadow.inherit = False
            except Exception:
                pass


def _render_lead(slide, theme, g, s, i):
    """One unit that matters more, beside 2-3 that support it. The only archetype
    where the parts are deliberately UNEQUAL: `cards` says "compare these", this
    says "this one, and the others are context". Area is the argument, so the
    lead gets ~46% of the width and the full height."""
    lead = _part_items(s, "lead")
    rest = _part_items(s, "rest")
    if not lead:
        _warn("slide %d: lead slide has no `lead:` item — nothing to feature" % i)
        return
    if not 2 <= len(rest) <= 3:
        _warn("slide %d: lead takes 2-3 supporting items (got %d)" % (i, len(rest)))
        if not rest:
            return
    x, y, w, h = _region(slide, theme, g, i)
    c = theme["color"]
    gap = _u(theme, 2)
    lw = (w - gap) * 0.46
    rw = (w - gap) * 0.54
    big = dict(theme, size=dict(theme["size"], part_label=theme["size"]["part_label"] + 6,
                                part_text=theme["size"]["part_text"] + 2))
    sp = _part(slide, "lead", x, y, lw, h, theme)
    sp.text_frame.margin_left = 0
    _part_text(sp, big, lead[0]["label"], lead[0]["text"], accent=True)
    _seg(slide, x + lw + gap / 2, y, x + lw + gap / 2, y + h, c["rule"], 0.75, descr="rule")
    n = len(rest)
    rh = (h - gap * (n - 1)) / n
    for k, it in enumerate(rest):
        sp = _part(slide, "rest", x + lw + gap, y + k * (rh + gap), rw, rh, theme)
        _part_text(sp, theme, it["label"], it["text"])
        if k:
            _seg(slide, x + lw + gap + _u(theme, 2), y + k * (rh + gap) - gap / 2, x + w,
                 y + k * (rh + gap) - gap / 2, c["rule"], 0.75, descr="rule")


def _render_matrix(slide, theme, g, s, i):
    """Two axes that BOTH carry meaning, and four quadrants that all say something.
    If one quadrant is empty filler, the content is a list wearing a matrix."""
    items = _part_items(s, "quadrants")
    if len(items) != 4:
        _warn("slide %d: matrix needs exactly 4 quadrants (top-left, top-right, "
              "bottom-left, bottom-right); got %d" % (i, len(items)))
        if not items:
            return
        items = (items + [{"label": "", "text": ""}] * 4)[:4]
    x, y, w, h = _region(slide, theme, g, i)
    c = theme["color"]
    xa = s.get("x_axis") or []
    ya = s.get("y_axis") or []
    gut = _u(theme, 17) if ya else 0.0     # left gutter: a real word has to fit
    foot = _u(theme, 4) if xa else 0.0     # bottom strip for the x-axis labels
    x0, y0 = x + gut, y
    w0, h0 = w - gut, h - foot
    gap = _u(theme, 1.5)
    cw, ch = (w0 - gap) / 2, (h0 - gap) / 2
    emph = s.get("emphasis")
    for k, it in enumerate(items):
        col, row = k % 2, k // 2
        hot = (emph is not None and int(emph) == k + 1)
        sp = _part(slide, "quadrant", x0 + col * (cw + gap), y0 + row * (ch + gap),
                   cw, ch, theme)
        _part_text(sp, theme, it["label"], it["text"], accent=hot)
    # Two axes crossing, the way a 2x2 is drawn by hand; no boxes.
    _seg(slide, x0 + w0 / 2, y0, x0 + w0 / 2, y0 + h0, c["rule"], 0.75, descr="rule")
    _seg(slide, x0, y0 + h0 / 2, x0 + w0, y0 + h0 / 2, c["rule"], 0.75, descr="rule")
    sz = theme["size"]["axis"]
    if len(ya) >= 2:      # vertical axis: high at the top, low at the bottom
        for text, ty in ((ya[1], y0), (ya[0], y0 + h0 - _u(theme, 3))):
            tf = add_textbox(slide, x, ty, gut - _u(theme, 2), _u(theme, 3),
                             name="part/axis")
            set_simple(tf, text, theme, font="body", size=sz, color="muted",
                       align=PP_ALIGN.RIGHT)
    if len(xa) >= 2:      # horizontal axis, in the strip under the quadrants
        for text, tx, al in ((xa[0], x0, PP_ALIGN.LEFT),
                             (xa[1], x0 + w0 / 2, PP_ALIGN.RIGHT)):
            tf = add_textbox(slide, tx, y0 + h0 + _u(theme, 0.5), w0 / 2, _u(theme, 3),
                             name="part/axis")
            set_simple(tf, text, theme, font="body", size=sz, color="muted", align=al)


# ---------------------------------------------------------------------------
# panels — two side-by-side panels, each a vertical stack of text blocks and
# native figures, with an optional takeaway band across the bottom. Every
# sentence is real slide text (the first block of a column goes into that
# column's body placeholder; later blocks are `part/text`), and every figure is
# drawn from native shapes (`part/<kind>`), so the whole slide stays editable.
# ---------------------------------------------------------------------------
# Floors for a page that is READ, not only projected: 12 pt is the smallest
# size on a one-pager, 14 pt for anything the reader must take in at a glance.
PANEL_STYLES = {   # style -> (size key, default pt, bold, color)
    "label": ("panel_label", 12, True, "muted"),
    "heading": ("panel_heading", 18, True, "ink"),
    "lead": ("panel_lead", 15, True, "ink"),
    "body": ("panel_body", 14, False, "ink"),
    "note": ("panel_note", 12, False, "muted"),
}


def _panel_size(theme, key, default):
    return theme["size"].get(key, default)


def _rich_runs(text):
    """Split `a **b** c` into [(a, False), (b, True), (c, False)]."""
    out, emph = [], False
    for k, seg in enumerate(str(text).split("**")):
        if seg:
            out.append((seg, emph))
        emph = not emph
    return out


def _panel_items(block):
    items = []
    texts = block.get("text")
    if texts is None:
        texts = []
    elif not isinstance(texts, list):
        texts = [texts]
    for it in texts:
        if isinstance(it, dict):
            items.append((it.get("style", "body"), str(it.get("text", ""))))
        else:
            items.append(("body", str(it)))
    return items


def _panel_text_height(items, theme, w):
    h = 0.0
    emph = _panel_size(theme, "panel_emph", 30)
    for style, text in items:
        key, dflt, _, _ = PANEL_STYLES.get(style, PANEL_STYLES["body"])
        size = _panel_size(theme, key, dflt)
        plain = "".join(seg for seg, _ in _rich_runs(text))
        line_pt = max(size, emph if "**" in text else size)
        gap = 8 if style in ("label", "heading") else 4
        h += _est_lines(plain, size, w) * line_pt * 1.4 / 72 + gap / 72
    return h


def _panel_fill(tf, theme, items):
    c = theme["color"]
    emph = _panel_size(theme, "panel_emph", 30)
    first = True
    for style, text in items:
        key, dflt, bold, color = PANEL_STYLES.get(style, PANEL_STYLES["body"])
        size = _panel_size(theme, key, dflt)
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        _no_bullet(p)
        pPr = p._p.get_or_add_pPr()      # no inherited hanging indent from the layout
        pPr.set("marL", "0")
        pPr.set("indent", "0")
        p.alignment = PP_ALIGN.LEFT
        p.space_after = Pt(8 if style in ("label", "heading") else 4)
        p.line_spacing = 1.3
        for seg, is_emph in _rich_runs(text):
            run = p.add_run()
            run.text = seg
            if is_emph:
                _set_run_font(run, name=theme["font"]["number"] if "number" in theme["font"]
                              else theme["font"]["heading"], size=emph, bold=True,
                              color=c["accent"])
            else:
                _set_run_font(run, name=theme["font"]["heading" if bold else "body"],
                              size=size, bold=bold, color=c[color])


_SEG_WIDTH = [None]     # set from the theme at build time: the deck's one line weight


def _arrowhead(shape):
    ln = shape.line._get_or_add_ln()
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "lg", "len": "lg"})
    ln.append(tail)


def _seg(slide, x1, y1, x2, y2, color, width_pt, dash=False, head=False, descr=None):
    """A line or arrow. `width_pt` is kept for callers but the deck has ONE line
    weight (theme.shape.line), so every segment is drawn at that weight."""
    from pptx.enum.shapes import MSO_CONNECTOR
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    ln = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                    Inches(x2), Inches(y2))
    ln.name = "part/connector"
    width_pt = _SEG_WIDTH[0] if _SEG_WIDTH[0] else width_pt
    nv = ln._element.find(".//" + qn("p:cNvPr"))
    if nv is not None:
        nv.set("descr", descr or ("arrow" if head else "line"))
    # Drop the connector's theme style reference: it carries the theme's effect
    # (a soft shadow), which makes a hairline render as a smudged band.
    for st in ln._element.findall(qn("p:style")):
        ln._element.remove(st)
    ln.line.color.rgb = RGBColor.from_string(color)
    ln.line.width = Pt(width_pt)
    if dash:
        ln.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    if head:
        _arrowhead(ln)
    return ln


def _shape_label(sp, theme, text, size, bold=True, color="ink", align=PP_ALIGN.LEFT,
                 anchor=MSO_ANCHOR.TOP):
    tf = sp.text_frame
    tf.clear()
    tf.vertical_anchor = anchor
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.06)
    tf.margin_top = tf.margin_bottom = Inches(0.04)
    p = tf.paragraphs[0]
    p.alignment = align
    _no_bullet(p)
    run = p.add_run()
    run.text = str(text)
    rgb = theme["color"].get(color, color)    # a theme role, or a bare hex
    _set_run_font(run, name=theme["font"]["heading" if bold else "body"], size=size,
                  bold=bold, color=rgb)


FIGURE_KINDS = ("stacked_bar", "staircase", "flow", "chips", "diagram", "tiles", "timeline",
                "cycle", "matrix", "bands", "stack", "pyramid", "funnel", "venn", "tree", "hub",
                "swimlane", "before_after")
SCALABLE_KINDS = ("diagram", "staircase", "cycle", "matrix", "bands", "pyramid", "funnel", "venn",
                  "tree", "hub", "swimlane", "before_after")


def _figure_height(theme, fig, w):
    """The height _panel_figure will use for `fig` at width w, without drawing it.
    `split` and `figure` need it to center the figure in its region."""
    kind = fig.get("kind")
    if fig.get("legend") and _legend_items(fig):
        inner = dict(fig)
        inner.pop("legend")
        return _figure_height(theme, inner, w) + LEGEND_H
    if kind == "cycle":
        return _cycle_geom(fig, w)["h"]
    if kind == "matrix":
        return _matrix_geom(fig, w)["h"]
    if kind == "bands":
        return _bands_geom(fig, w)["h"]
    if kind == "stack":
        parts = _stack_parts(fig)
        return (sum(_figure_height(theme, p, w) + (0.3 if p.get("title") else 0.0) for p in parts)
                + float(fig.get("gap", 0.18)) * max(0, len(parts) - 1))
    if kind in ("pyramid", "funnel"):
        return _tapered_geom(fig, w)["h"]
    if kind == "venn":
        return _venn_geom(fig, w)["h"]
    if kind == "tree":
        return _tree_geom(fig, w)["h"]
    if kind == "hub":
        return _hub_geom(fig, w)["h"]
    if kind == "swimlane":
        return _swimlane_geom(fig, w)["h"]
    if kind == "before_after":
        return _ba_geom(fig, w)["h"]
    if kind == "stacked_bar":
        return float(fig.get("height", 0.30))
    if kind == "staircase":
        return float(fig.get("height", 1.25))
    if kind == "flow":
        bh = float(fig.get("height", 0.46))
        return bh + (0.22 + 0.3 if fig.get("feedback") else 0.0)
    if kind == "chips":
        return float(fig.get("height", 0.36))
    if kind == "diagram":
        return _diagram_geom(fig, w)["h"]
    if kind == "tiles":
        return float(fig.get("height", 1.15))
    if kind == "timeline":
        return float(fig.get("height", 1.6))
    return 0.0


def _fit_figure(theme, fig, w, avail_h):
    """A copy of `fig` whose height is CAPPED at avail_h — never stretched to it.
    Only the kinds that scale cleanly (diagram / staircase) are capped; the rest
    keep their height and the caller warns if they do not fit."""
    if fig.get("legend") and _legend_items(fig):
        inner = dict(fig)
        inner.pop("legend")
        out = _fit_figure(theme, inner, w, avail_h - LEGEND_H)
        out = dict(out)
        out["legend"] = fig["legend"]
        return out
    if fig.get("kind") == "stack":
        need = _figure_height(theme, fig, w)
        if need <= avail_h:
            return fig
        parts = _stack_parts(fig)
        fixed = (sum(0.3 for p in parts if p.get("title"))
                 + float(fig.get("gap", 0.18)) * max(0, len(parts) - 1))
        flex = need - fixed
        scale = max(0.1, (avail_h - fixed) / flex) if flex > 0 else 1.0
        out = dict(fig)
        out["parts"] = [_fit_figure(theme, p, w, _figure_height(theme, p, w) * scale)
                        for p in parts]
        return out
    if fig.get("kind") not in SCALABLE_KINDS:
        return fig
    if _figure_height(theme, fig, w) <= avail_h:
        return fig
    out = dict(fig)
    out["height"] = avail_h
    return out


def _diagram_geom(fig, w):
    """Grid geometry of a `diagram` figure: nodes sit on `cols` x `rows` cells."""
    nodes = fig.get("nodes") or []
    cols = int(fig.get("cols") or max([int(n.get("col", 0)) + int(n.get("colspan", 1))
                                        for n in nodes] or [1]))
    rows = int(fig.get("rows") or max([int(n.get("row", 0)) + int(n.get("rowspan", 1))
                                        for n in nodes] or [1]))
    labelled_groups = any(gp.get("label") for gp in fig.get("groups") or [])
    gx = float(fig.get("gap_x", 0.45))
    gy = float(fig.get("gap_y", 0.36 if labelled_groups else 0.28))
    node_h = float(fig.get("node_height", 0.62))
    ghead = _group_head(fig)
    head = ghead if labelled_groups and any(
        int(gp.get("row", 0)) == 0 for gp in fig.get("groups") or [] if gp.get("label")) else 0.0
    h = float(fig.get("height") or rows * node_h + (rows - 1) * gy + head)
    node_h = (h - head - (rows - 1) * gy) / rows
    node_w = (w - (cols - 1) * gx) / cols
    return {"cols": cols, "rows": rows, "gx": gx, "gy": gy, "nw": node_w, "nh": node_h,
            "h": h, "head": head}


def _group_head(fig):
    """Height of a labelled group's heading band: 0.30 in at the default size,
    taller when `group_label_size` asks for a larger heading."""
    size = fig.get("group_label_size")
    return max(0.30, float(size) * 2.0 / 72) if size else 0.30


def _node_fit(theme, n, k, nw, nh):
    """Warn when a diagram node's label and text cannot fit its box at the deck's
    sizes (the box does not grow; the text would spill over the border), and note
    a last line that holds only one or two characters (a word broken mid-way)."""
    ls, ss = n.get("label_size") or _panel_size(theme, "panel_fig_label", 14), n.get("text_size") or _panel_size(theme, "panel_fig_sub", 12)
    inner = nw - 0.12 - 0.04
    lines_l = _est_lines(n.get("label", ""), ls, inner)
    lines_s = _est_lines(n.get("text", ""), ss, inner)
    need = 0.08 + lines_l * ls * 1.2 / 72.0 + lines_s * ss * 1.2 / 72.0
    if need > nh + 0.03:
        _warn("diagram: node %r text overflows its box (needs %.2f in, has %.2f in): "
              "raise node_height / colspan or shorten it" % (n.get("id", k), need, nh))
    for txt, size in ((n.get("label", ""), ls), (n.get("text", ""), ss)):
        cpl = max(1.0, inner / (size / 72.0))
        for seg in str(txt or "").split("\n"):
            wd = _disp_width(seg.replace("**", ""))
            rest = wd - cpl * math.floor(wd / cpl)
            if wd > cpl and 0 < rest <= 2.0:
                sys.stderr.write("  note: slide %s: diagram node %r: the last line of %r holds only "
                                 "%.0f character(s)\n" % (_CUR_SLIDE[0], n.get("id", k), seg[:20], rest))


def _diagram(slide, theme, fig, x, y, w):
    """Boxes on a grid, joined by connectors: the general-purpose native figure.
    Every label is slide text in a `part/node`; the audience can edit it."""
    c = theme["color"]
    G = _diagram_geom(fig, w)
    y0 = y + G["head"]

    def cell(col, row, colspan=1, rowspan=1):
        cx = x + col * (G["nw"] + G["gx"])
        cy = y0 + row * (G["nh"] + G["gy"])
        return (cx, cy, colspan * G["nw"] + (colspan - 1) * G["gx"],
                rowspan * G["nh"] + (rowspan - 1) * G["gy"])

    pad = 0.09
    rects = {}
    for gp in fig.get("groups") or []:
        gx_, gy_, gw, gh = cell(int(gp.get("col", 0)), int(gp.get("row", 0)),
                                int(gp.get("colspan", 1)), int(gp.get("rowspan", 1)))
        top = _group_head(fig) if gp.get("label") else pad
        sp = _part(slide, "group", gx_ - pad, gy_ - top, gw + 2 * pad, gh + top + pad, theme,
                   fill=_hex(gp.get("fill")) or c["surface"], line=_hex(gp.get("line")))
        if gp.get("label"):
            _shape_label(sp, theme, gp["label"],
                         fig.get("group_label_size") or _panel_size(theme, "panel_label", 12), True,
                         fig.get("group_label_color", "muted"))
        if gp.get("id"):
            # An edge may join whole groups (stage → stage) rather than single boxes.
            rects[str(gp["id"])] = (gx_ - pad, gy_ - top, gw + 2 * pad, gh + top + pad)

    for k, n in enumerate(fig.get("nodes") or []):
        nx, ny, nw, nh = cell(int(n.get("col", 0)), int(n.get("row", 0)),
                              int(n.get("colspan", 1)), int(n.get("rowspan", 1)))
        img = _asset(n.get("image")) if n.get("image") else None
        if img and os.path.exists(img):
            # A photograph in a cell: cropped to fill it, never stretched.
            pic = slide.shapes.add_picture(img, Inches(nx), Inches(ny), Inches(nw), Inches(nh))
            iw, ih = pic.image.size
            cell_r, img_r = nw / nh, iw / float(ih)
            if img_r > cell_r:
                cut = (1 - cell_r / img_r) / 2
                pic.crop_left = pic.crop_right = cut
            elif img_r < cell_r:
                cut = (1 - img_r / cell_r) / 2
                pic.crop_top = pic.crop_bottom = cut
            pic.name = "part/photo"
            rects[str(n.get("id", k))] = (nx, ny, nw, nh)
            continue
        elif n.get("image"):
            _warn("diagram: node %r image not found: %s" % (n.get("id", k), n.get("image")))
        _fig_node(slide, theme, fig, n, k, nx, ny, nw, nh)
        rects[str(n.get("id", k))] = (nx, ny, nw, nh)

    for e in fig.get("edges") or []:
        a, b = rects.get(str(e.get("from"))), rects.get(str(e.get("to")))
        if not a or not b:
            _warn("diagram: edge %r -> %r names an unknown node" % (e.get("from"), e.get("to")))
            continue
        _fig_edge(slide, theme, fig, e, a, b)
    return G["h"]


_NODE_TONES = ("outline", "light", "accent", "dark", "none")


def _fig_node(slide, theme, fig, n, k, nx, ny, nw, nh, kind="node", fit=True):
    """One labelled box of a native figure (diagram / cycle / matrix / bands):
    `label` bold, an optional smaller `text` line, the tone's fill and ink.
    `align` (on the node, else on the figure) forces left or center for BOTH
    lines, so a column of boxes reads with one alignment whether or not a box
    carries a `text` line. Without it the long-standing rule applies: a label
    alone is centered, a box with `text` is left-aligned."""
    c = theme["color"]
    tones = {"outline": ("FFFFFF", c["border"], "ink"),
             "light": (c["surface_hi"], None, "ink"),
             "accent": (c["accent"], None, "FFFFFF"),
             "dark": (c["ink"], None, "FFFFFF"),
             "none": (None, None, "ink")}
    fill, line, color = tones.get(n.get("tone", "outline"), tones["outline"])
    # `fill` / `line` (hex) override the tone's colours, e.g. a pale hue that carries meaning
    # (a legend should say what it means). The label stays ink unless the fill is dark.
    if _hex(n.get("fill")):
        fill = _hex(n["fill"])
        color = "FFFFFF" if _is_dark(fill) else "ink"
    if _hex(n.get("line")):
        line = _hex(n["line"])
    if fig.get("label_color") and color == "ink":
        color = fig["label_color"]        # e.g. "accent": the key phrase in the deck's hue
    if n.get("label_color") and color == "ink":
        color = n["label_color"]          # a matrix mark in its own hue (accent / muted)
    if fit:
        _node_fit(theme, n, k, nw, nh)
    shape = n.get("shape")
    if shape not in (None, "box", "ellipse", "pill"):
        _warn("diagram: node %r has unknown shape %r (box, ellipse, pill)" % (n.get("id", k), shape))
        shape = None
    round_ = shape in ("ellipse", "pill")    # a rounded part reads best centered
    sp = _part(slide, kind, nx, ny, nw, nh, theme, fill=fill, line=line,
               shape=None if shape == "box" else shape)
    sub = n.get("text")
    align = n.get("align") or fig.get("align")
    if align == "left":
        a1 = a2 = PP_ALIGN.LEFT
    elif align == "center":
        a1 = a2 = PP_ALIGN.CENTER
    else:
        a1 = PP_ALIGN.LEFT if (sub and not round_) else PP_ALIGN.CENTER
        a2 = PP_ALIGN.CENTER if round_ else PP_ALIGN.LEFT
    anchor = n.get("anchor") or fig.get("text_anchor")
    _shape_label(sp, theme, n.get("label", ""), n.get("label_size") or _panel_size(theme, "panel_fig_label", 14),
                 n.get("bold", True), color, a1,
                 MSO_ANCHOR.MIDDLE if (not sub or round_ or anchor == "middle")
                 else MSO_ANCHOR.TOP)
    if sub:
        # no label: the text takes the first line itself (a caption under a box, say)
        p2 = sp.text_frame.add_paragraph() if str(n.get("label", "")) else sp.text_frame.paragraphs[0]
        _no_bullet(p2)
        p2.alignment = a2
        base = color if color == "FFFFFF" else c["ink"]
        # `**…**` marks the key phrase: bold, in the accent (bold white on a filled box)
        for seg, emph in _rich_runs(str(sub)):
            r2 = p2.add_run()
            r2.text = seg
            _set_run_font(r2, name=theme["font"]["body"],
                          size=n.get("text_size") or _panel_size(theme, "panel_fig_sub", 12),
                          bold=emph or None,
                          color=(base if base == "FFFFFF" else c["accent"]) if emph else base)
    return sp


def _edge_label(slide, theme, text, x, y, w, align=PP_ALIGN.CENTER):
    tf = add_textbox(slide, x, y, w, 0.24, name="part/fig-text")
    set_simple(tf, text, theme, font="body", size=_panel_size(theme, "panel_note", 12),
               color="muted", align=align)


def _fig_edge(slide, theme, fig, e, a, b):
    """A connector between two boxes (x, y, w, h). The straight default leaves by
    the side that faces the target. `route` draws it orthogonally instead:
    `elbow` (out, across, in — three segments), `hv` (across, then down/up into
    the target's top/bottom) or `vh` (down/up, then across into its side).
    `label_pos: line` (on the edge, else `edge_label_pos` on the figure) sets a
    horizontal edge's label just above the line instead of above the boxes."""
    c = theme["color"]
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    acx, acy, bcx, bcy = ax + aw / 2, ay + ah / 2, bx + bw / 2, by + bh / 2
    color = c["accent"] if e.get("tone") == "accent" else c["muted"]
    dash, head = bool(e.get("dashed")), e.get("head", True)
    route = e.get("route") or fig.get("edge_route")
    label_pos = e.get("label_pos") or fig.get("edge_label_pos")
    size = _panel_size(theme, "panel_note", 12)
    horiz = abs(bcx - acx) >= abs(bcy - acy)
    if route in ("elbow", "hv", "vh"):
        if route == "hv":
            x1 = ax + aw if bcx > acx else ax
            y1 = acy
            y2 = by if bcy > acy else by + bh
            pts = [(x1, y1), (bcx, y1), (bcx, y2)]
        elif route == "vh":
            y1 = ay + ah if bcy > acy else ay
            x2 = bx if bcx > acx else bx + bw
            pts = [(acx, y1), (acx, bcy), (x2, bcy)]
        elif horiz:
            x1, x2 = (ax + aw, bx) if bcx > acx else (ax, bx + bw)
            xm = (x1 + x2) / 2
            pts = [(x1, acy), (xm, acy), (xm, bcy), (x2, bcy)]
        else:
            y1, y2 = (ay + ah, by) if bcy > acy else (ay, by + bh)
            ym = (y1 + y2) / 2
            pts = [(acx, y1), (acx, ym), (bcx, ym), (bcx, y2)]
        pts = [p for k, p in enumerate(pts)
               if k == 0 or abs(p[0] - pts[k - 1][0]) + abs(p[1] - pts[k - 1][1]) > 1e-6]
        for k in range(len(pts) - 1):
            last = k == len(pts) - 2
            _seg(slide, pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1], color, 1.25,
                 dash=dash, head=head if last else False)
        if e.get("label"):
            # on the longest segment: above it when level, beside it when upright
            k = max(range(len(pts) - 1), key=lambda j: abs(pts[j + 1][0] - pts[j][0])
                    + abs(pts[j + 1][1] - pts[j][1]))
            (p1x, p1y), (p2x, p2y) = pts[k], pts[k + 1]
            if abs(p2y - p1y) < 1e-6:
                lw = max(0.9, _disp_width(e["label"]) * size / 72.0 + 0.2)
                _edge_label(slide, theme, e["label"], (p1x + p2x) / 2 - lw / 2, p1y - 0.26, lw)
            else:
                _edge_label(slide, theme, e["label"], p1x + 0.06, (p1y + p2y) / 2 - 0.12, 1.4,
                            PP_ALIGN.LEFT)
        return
    if horiz:                                 # leave by a side edge
        x1, x2 = (ax + aw, bx) if bcx > acx else (ax, bx + bw)
        y1, y2 = acy, bcy
        lo, hi = max(ay, by), min(ay + ah, by + bh)
        if hi > lo:                           # side by side: keep the arrow level
            y1 = y2 = (lo + hi) / 2
    else:                                     # leave by top / bottom
        y1, y2 = (ay + ah, by) if bcy > acy else (ay, by + bh)
        x1, x2 = acx, bcx
    _seg(slide, x1, y1, x2, y2, color, 1.25, dash=dash, head=head)
    if e.get("label"):
        if horiz:
            lw = max(0.9, _disp_width(e["label"]) * size / 72.0 + 0.2)
            if label_pos == "line":
                # just above the line itself, so the label reads as the arrow's
                if lw > abs(x2 - x1) + 0.1:
                    _warn("diagram: edge label %r is wider than its gap (%.2f in) and runs "
                          "over the boxes; widen gap_x or shorten it" % (e["label"], abs(x2 - x1)))
                _edge_label(slide, theme, e["label"], (x1 + x2) / 2 - lw / 2,
                            min(y1, y2) - 0.27, lw)
            else:
                # above the nodes, centered on the gap — never on top of a box
                _edge_label(slide, theme, e["label"], (x1 + x2) / 2 - lw / 2,
                            min(ay, by) - 0.26, lw)
        else:
            _edge_label(slide, theme, e["label"], (x1 + x2) / 2 + 0.06, (y1 + y2) / 2 - 0.12,
                        1.4, PP_ALIGN.LEFT)


# ---------------------------------------------------------------------------
# Figure vocabulary added in 2.15: cycle, matrix, bands, stack, and a legend
# for any kind. Each is opt-in: a spec that does not name them draws as before.

LEGEND_H = 0.34


def _legend_items(fig):
    """The legend rows of a figure: an explicit list, or `legend: true` on a
    matrix, which lists its `marks` that carry a `label`."""
    lg = fig.get("legend")
    if isinstance(lg, list):
        return [it for it in lg if isinstance(it, dict)]
    if lg is True and fig.get("kind") == "matrix":
        return [{"label": m.get("label") or m.get("mark"), "tone": m.get("tone", "outline"),
                 "mark": m.get("mark"), "label_color": m.get("color")}
                for m in _matrix_marks(fig).values() if m.get("label")]
    return []


def _legend(slide, theme, items, x, y, w):
    """A row of keys under a figure: a small swatch in the item's tone / shape
    (or a short line for `line: solid | dashed`, accent with `tone: accent`)
    and its label. Says what a color or an outline means, so neither is decoration."""
    c = theme["color"]
    size = _panel_size(theme, "panel_note", 12)
    cx, top = x, y + 0.08
    sh = 0.22
    for k, it in enumerate(items):
        sw = 0.42
        if it.get("line"):
            color = c["accent"] if it.get("tone") == "accent" else c["muted"]
            _seg(slide, cx, top + sh / 2, cx + sw, top + sh / 2, color, 1.25,
                 dash=it.get("line") == "dashed", head=bool(it.get("head", True)))
        else:
            n = {"tone": it.get("tone", "outline"), "shape": it.get("shape"),
                 "label": it.get("mark") or "", "label_color": it.get("label_color")}
            mark = max(12, size - 3)    # never below the figure-label floor (12pt)
            sw = max(0.42, _disp_width(n["label"]) * mark / 72.0 + 0.2)
            sp = _fig_node(slide, theme, {"align": "center"}, n, "legend%d" % k, cx, top, sw, sh,
                           kind="legend", fit=False)
            for p in sp.text_frame.paragraphs:      # a mark in the key reads smaller
                for r in p.runs:
                    r.font.size = Pt(mark)
            sp.text_frame.margin_top = sp.text_frame.margin_bottom = 0
            sp.text_frame.word_wrap = False
        lw = _disp_width(it.get("label", "")) * size / 72.0 + 0.15
        tf = add_textbox(slide, cx + sw + 0.08, top - 0.01, lw, sh + 0.02,
                         anchor=MSO_ANCHOR.MIDDLE, name="part/legend-text")
        set_simple(tf, str(it.get("label", "")), theme, font="body", size=size, color="muted")
        cx += sw + 0.08 + lw + 0.3
    if cx - 0.3 > x + w + 0.05:
        _warn("figure legend is wider than the figure (%.2f in > %.2f in); shorten its labels"
              % (cx - 0.3 - x, w))
    return LEGEND_H


def _cycle_geom(fig, w):
    items = fig.get("items") or []
    h = float(fig.get("height", 2.4))
    rw = min(w, float(fig.get("ring_width") or max(4.5, h * 2.4)))
    nw = float(fig.get("node_width") or min(2.4, rw * 0.32))
    nh = float(fig.get("node_height") or min(0.8, h * 0.32))
    return {"n": len(items), "h": h, "rw": rw, "nw": nw, "nh": nh}


def _ring_exit(cx, cy, w, h, dx, dy, round_):
    """Where the ray from a box's center toward (dx, dy) leaves the box (or the
    ellipse inscribed in it)."""
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return cx, cy
    if round_:
        t = 1.0 / math.sqrt((dx / (w / 2)) ** 2 + (dy / (h / 2)) ** 2)
    else:
        t = min((w / 2) / abs(dx) if abs(dx) > 1e-9 else 1e9,
                (h / 2) / abs(dy) if abs(dy) > 1e-9 else 1e9)
    return cx + dx * t, cy + dy * t


def _cycle(slide, theme, fig, x, y, w):
    """Steps placed on a ring, each arrow running to the next and the last back
    to the first: a loop that reads as a loop. Steps default to ellipses (an
    action), tone light; `center` puts a label in the middle of the ring."""
    c = theme["color"]
    G = _cycle_geom(fig, w)
    items = fig.get("items") or []
    n = max(1, G["n"])
    nw, nh, h = G["nw"], G["nh"], G["h"]
    cx, cy = x + w / 2, y + h / 2
    rx, ry = (G["rw"] - nw) / 2, (h - nh) / 2
    start = math.radians(float(fig.get("start", -90)))
    step = 2 * math.pi / n * (-1 if fig.get("direction") == "ccw" else 1)
    shape0 = fig.get("node_shape", "ellipse")
    boxes = []
    for k, it in enumerate(items):
        it = it if isinstance(it, dict) else {"label": str(it)}
        th = start + step * k
        bx, by = cx + rx * math.cos(th) - nw / 2, cy + ry * math.sin(th) - nh / 2
        node = dict(it)
        node.setdefault("tone", "light")
        node.setdefault("shape", shape0)
        _fig_node(slide, theme, fig, node, k, bx, by, nw, nh)
        boxes.append((bx + nw / 2, by + nh / 2, node.get("shape") in ("ellipse", "pill")))
    closed = fig.get("closed", True)
    for k in range(len(boxes) if closed else len(boxes) - 1):
        (ax_, ay_, ra), (bx_, by_, rb) = boxes[k], boxes[(k + 1) % len(boxes)]
        dx, dy = bx_ - ax_, by_ - ay_
        x1, y1 = _ring_exit(ax_, ay_, nw, nh, dx, dy, ra)
        x2, y2 = _ring_exit(bx_, by_, nw, nh, -dx, -dy, rb)
        d = math.hypot(x2 - x1, y2 - y1) or 1.0
        gap = min(0.06, d / 4)
        x1, y1 = x1 + (x2 - x1) * gap / d, y1 + (y2 - y1) * gap / d
        x2, y2 = x2 - (x2 - x1) * gap / d, y2 - (y2 - y1) * gap / d
        it = items[k] if isinstance(items[k], dict) else {}
        tone = it.get("edge_tone") or fig.get("edge_tone", "accent")
        _seg(slide, x1, y1, x2, y2, c["accent"] if tone == "accent" else c["muted"], 1.25,
             dash=bool(it.get("edge_dashed")), head=True)
        if it.get("edge"):
            # outside the ring, beside the arrow's middle
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            ox, oy = mx - cx, my - cy
            on = math.hypot(ox, oy) or 1.0
            size = _panel_size(theme, "panel_note", 12)
            lw = max(0.8, _disp_width(it["edge"]) * size / 72.0 + 0.2)
            lx, ly = mx + ox / on * 0.22, my + oy / on * 0.16
            al = PP_ALIGN.LEFT if ox > 0.2 else PP_ALIGN.RIGHT if ox < -0.2 else PP_ALIGN.CENTER
            left = lx if al == PP_ALIGN.LEFT else lx - lw if al == PP_ALIGN.RIGHT else lx - lw / 2
            _edge_label(slide, theme, it["edge"], left, ly - 0.12, lw, al)
    ctr = fig.get("center")
    if ctr:
        ctr = ctr if isinstance(ctr, dict) else {"label": str(ctr)}
        node = dict(ctr)
        node.setdefault("tone", "none")
        cw = min(nw * 1.1, max(0.6, 2 * rx - nw - 0.2))
        ch = min(nh * 1.2, max(0.4, 2 * ry - nh + 0.1))
        _fig_node(slide, theme, {"align": "center"}, node, "center", cx - cw / 2, cy - ch / 2,
                  cw, ch)
    return h


def _matrix_marks(fig):
    marks = {}
    for m in fig.get("marks") or []:
        if isinstance(m, dict) and m.get("mark") is not None:
            marks[str(m["mark"])] = m
    return marks


def _matrix_geom(fig, w):
    cols = fig.get("columns") or []
    rows = fig.get("rows") or []
    gx = float(fig.get("gap_x", 0.32 if fig.get("flow") else 0.08))
    gy = float(fig.get("gap_y", 0.08))
    lw = float(fig.get("label_width") or max(1.4, w * 0.2))
    if fig.get("label_width") == 0:
        lw = 0.0
    hh = float(fig.get("header_height", 0.45)) if cols else 0.0
    nr = max(1, len(rows))
    h = fig.get("height")
    rh = float(fig.get("row_height", 0.55))
    if h:
        rh = (float(h) - hh - (gy if cols else 0) - (nr - 1) * gy) / nr
    total = hh + (gy if cols else 0) + nr * rh + (nr - 1) * gy
    weights = [float(v) for v in (fig.get("col_widths") or [1] * max(1, len(cols)))]
    inner = w - lw - (gx if lw else 0) - (len(weights) - 1) * gx
    unit = inner / max(1e-6, sum(weights))
    xs, cx = [], lw + (gx if lw else 0)
    for wt in weights:
        xs.append((cx, wt * unit))
        cx += wt * unit + gx
    return {"h": total, "rh": rh, "hh": hh, "gx": gx, "gy": gy, "lw": lw, "xs": xs}


def _matrix(slide, theme, fig, x, y, w):
    """A comparison grid: a header row of `columns`, a label at the head of each
    row, and cells. A cell's `mark` (e.g. 義務 / 任意 / —) takes its tone and
    color from `marks`, so the same value looks the same everywhere and
    `legend: true` can say what each look means. Every cell is aligned the same
    way (left, middle by default) whether or not it has a second line."""
    G = _matrix_geom(fig, w)
    marks = _matrix_marks(fig)
    cols, rows = fig.get("columns") or [], fig.get("rows") or []
    base = {"align": fig.get("align", "left"), "text_anchor": fig.get("text_anchor", "middle"),
            "label_color": fig.get("label_color")}
    hdr = dict(base, align=fig.get("header_align", "center"))
    if fig.get("corner"):
        _fig_node(slide, theme, base, {"label": fig["corner"], "tone": "none",
                                       "label_color": "muted"},
                  "corner", x, y, G["lw"], G["hh"], kind="cell")
    for j, col in enumerate(cols):
        col = col if isinstance(col, dict) else {"label": str(col)}
        node = dict(col)
        node.setdefault("tone", fig.get("header_tone", "dark"))
        cx, cw = G["xs"][j]
        _fig_node(slide, theme, hdr, node, "h%d" % j, x + cx, y, cw, G["hh"], kind="cell")
    top = y + G["hh"] + (G["gy"] if cols else 0)
    for r, row in enumerate(rows):
        row = row if isinstance(row, dict) else {"label": str(row)}
        ry = top + r * (G["rh"] + G["gy"])
        if G["lw"]:
            node = {"label": row.get("label", ""), "text": row.get("text"),
                    "tone": row.get("tone", fig.get("row_tone", "light"))}
            _fig_node(slide, theme, base, node, "r%d" % r, x, ry, G["lw"], G["rh"], kind="cell")
        cells = row.get("cells") or []
        if cols and len(cells) != len(cols):
            _warn("matrix: row %r has %d cell(s) for %d column(s)"
                  % (row.get("label", r), len(cells), len(cols)))
        for j, cell in enumerate(cells[:len(G["xs"])]):
            cell = cell if isinstance(cell, dict) else {"text": str(cell)}
            m = marks.get(str(cell.get("mark"))) if cell.get("mark") is not None else None
            node = {"label": cell.get("label") or (str(cell["mark"]) if cell.get("mark")
                                                   is not None else ""),
                    "text": cell.get("text") or None,
                    "tone": cell.get("tone") or (m or {}).get("tone", "outline"),
                    "label_color": cell.get("color") or (m or {}).get("color")}
            if not node["label"] and node["text"]:
                node["label"], node["text"] = node["text"], None
                node["bold"] = False
            cx, cw = G["xs"][j]
            _fig_node(slide, theme, base, node, "c%d.%d" % (r, j), x + cx, ry, cw, G["rh"],
                      kind="cell")
            if fig.get("flow") and j < len(cells) - 1:
                ax_ = x + cx + cw + 0.05
                _seg(slide, ax_, ry + G["rh"] / 2, ax_ + G["gx"] - 0.1, ry + G["rh"] / 2,
                     theme["color"]["muted"], 1.25, head=True)
    return G["h"]


def _bands_geom(fig, w):
    bands = fig.get("bands") or []
    gy = float(fig.get("gap_y", 0.34 if fig.get("arrows") in ("up", "down") else 0.14))
    weights = [float(b.get("weight", 1)) for b in bands] or [1.0]
    bh = float(fig.get("band_height", 0.8))
    h = fig.get("height")
    total = float(h) if h else bh * sum(weights) + gy * (len(weights) - 1)
    unit = (total - gy * (len(weights) - 1)) / max(1e-6, sum(weights))
    return {"h": total, "gy": gy, "hs": [wt * unit for wt in weights]}


def _bands(slide, theme, fig, x, y, w):
    """Layered rows, each headed by a label cell at its left: the stack of a
    reference architecture, or groups of items sorted by strength (law / rule /
    voluntary). Items in a row are spread by `span`; with `cols` the rows share
    one grid so their edges line up. `arrows: up | down` joins the layers."""
    c = theme["color"]
    G = _bands_geom(fig, w)
    bands = fig.get("bands") or []
    lw = float(fig.get("label_width", 1.8))
    gx = float(fig.get("gap_x", 0.12))
    pad = 0.08
    base = {"align": fig.get("align", "left"), "text_anchor": fig.get("text_anchor", "middle"),
            "label_color": fig.get("label_color")}
    cy = y
    item_x = x + lw + gx
    item_w = w - lw - gx
    for b, band in enumerate(bands):
        bh = G["hs"][b]
        if fig.get("fill"):
            _part(slide, "group", x - pad, cy - pad / 2, w + 2 * pad, bh + pad, theme,
                  fill=c["surface"])
        node = {"label": band.get("label", ""), "text": band.get("text"),
                "tone": band.get("tone", fig.get("label_tone", "dark"))}
        _fig_node(slide, theme, base, node, "band%d" % b, x, cy, lw, bh, kind="node")
        items = [it if isinstance(it, dict) else {"label": str(it)} for it in band.get("items") or []]
        spans = [float(it.get("span", 1)) for it in items]
        ncols = float(fig.get("cols") or sum(spans) or 1)
        unit = (item_w - gx * (ncols - 1)) / ncols
        ix = item_x
        for k, it in enumerate(items):
            iw = spans[k] * unit + (spans[k] - 1) * gx
            _fig_node(slide, theme, base, it, "b%d.%d" % (b, k), ix, cy, iw, bh)
            ix += iw + gx
        if b < len(bands) - 1 and fig.get("arrows") in ("up", "down"):
            ax_ = item_x + item_w / 2
            y1, y2 = cy + bh + 0.05, cy + bh + G["gy"] - 0.05
            if fig["arrows"] == "up":
                y1, y2 = y2, y1
            _seg(slide, ax_, y1, ax_, y2, c["muted"], 1.25, head=True)
            if band.get("arrow_label"):
                _edge_label(slide, theme, band["arrow_label"], ax_ + 0.08,
                            (y1 + y2) / 2 - 0.12, 2.4, PP_ALIGN.LEFT)
        cy += bh + G["gy"]
    return G["h"]


def _stack_parts(fig):
    return [p for p in fig.get("parts") or [] if isinstance(p, dict)]


def _stack(slide, theme, fig, x, y, w):
    """Figures one above the other, each with an optional `title` line: e.g. a
    cycle drawn on top of the layers it runs on."""
    gap = float(fig.get("gap", 0.18))
    cy = y
    parts = _stack_parts(fig)
    for k, p in enumerate(parts):
        if p.get("title"):
            tf = add_textbox(slide, x, cy, w, 0.26, name="part/fig-text")
            set_simple(tf, str(p["title"]), theme, font="heading",
                       size=fig.get("title_size") or _panel_size(theme, "panel_label", 12),
                       bold=True, color=fig.get("title_color", "muted"))
            cy += 0.3
        cy += _panel_figure(slide, theme, p, x, cy, w)
        if k < len(parts) - 1:
            cy += gap
    return cy - y

# ---------------------------------------------------------------------------
# Figure patterns added in 2.16: pyramid, funnel, venn, tree, hub, swimlane,
# before_after. Each is opt-in (a spec that does not name them draws as before),
# every part is a native shape with its words as slide text, and each one
# exists because a pattern in references/figure-patterns/ needs it.

def _style_shape(sp, kind, theme, fill=None, line=None, alpha=None):
    """The styling _part gives a rectangle, for any other native shape: the
    deck's line weight, no shadow, the part name, padded text."""
    sp.name = "part/%s" % kind
    for ref in sp._element.findall(".//" + qn("a:effectRef")):
        ref.set("idx", "0")
    if fill:
        sp.fill.solid()
        sp.fill.fore_color.rgb = RGBColor.from_string(fill)
        if alpha is not None:
            clr = sp._element.find(".//" + qn("p:spPr") + "/" + qn("a:solidFill") + "/" + qn("a:srgbClr"))
            if clr is not None:
                a = clr.makeelement(qn("a:alpha"), {"val": str(int(alpha * 100000))})
                clr.append(a)
    else:
        sp.fill.background()
    if line:
        sp.line.color.rgb = RGBColor.from_string(line)
        sp.line.width = Pt(theme["shape"]["line"])
    else:
        sp.line.fill.background()
    try:
        sp.shadow.inherit = False
    except Exception:
        pass
    tf = sp.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Inches(0.06)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    return sp


def _poly(slide, kind, pts, theme, fill=None, line=None):
    """A closed polygon part (a pyramid level, a funnel stage): a freeform, so
    it stays a shape the audience can recolor, with a text frame of its own."""
    fb = slide.shapes.build_freeform(Inches(pts[0][0]), Inches(pts[0][1]), scale=1.0)
    fb.add_line_segments([(Inches(px), Inches(py)) for px, py in pts[1:]], close=True)
    return _style_shape(fb.convert_to_shape(), kind, theme, fill, line)


def _hex(v):
    """A 6-digit hex colour from the spec ("#DCEBF7" or "DCEBF7"), else None."""
    if not v:
        return None
    v = str(v).lstrip("#")
    return v.upper() if len(v) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in v) else None


def _is_dark(hex6):
    r, g, b = (int(hex6[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 140


def _tone_colors(theme, tone):
    c = theme["color"]
    return {"outline": ("FFFFFF", c["border"], c["ink"]),
            "light": (c["surface_hi"], None, c["ink"]),
            "accent": (c["accent"], None, "FFFFFF"),
            "dark": (c["ink"], None, "FFFFFF"),
            "none": (None, None, c["ink"])}.get(tone or "light", (c["surface_hi"], None, c["ink"]))


def _label_runs(sp, theme, label, text=None, color=None, align=PP_ALIGN.CENTER, size=None):
    """Bold label and an optional second line, inside any shape."""
    c = theme["color"]
    tf = sp.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = align
    _no_bullet(p)
    r = p.add_run()
    r.text = str(label or "")
    _set_run_font(r, name=theme["font"]["heading"],
                  size=size or _panel_size(theme, "panel_fig_label", 14), bold=True,
                  color=color or c["ink"])
    if text:
        p2 = tf.add_paragraph()
        p2.alignment = align
        _no_bullet(p2)
        r2 = p2.add_run()
        r2.text = str(text)
        _set_run_font(r2, name=theme["font"]["body"], size=_panel_size(theme, "panel_fig_sub", 12),
                      color=color or c["ink"])


def _items_of(fig, key="items"):
    return [it if isinstance(it, dict) else {"label": str(it)} for it in fig.get(key) or []]


def _side_note(slide, theme, it, x, y, w, h):
    """The explanation beside a level / stage: bold label then text, left-aligned,
    vertically centered on the level it explains."""
    tf = add_textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.MIDDLE, name="part/fig-text")
    c = theme["color"]
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    _no_bullet(p)
    first = True
    if it.get("note_label"):
        r = p.add_run()
        r.text = str(it["note_label"])
        _set_run_font(r, name=theme["font"]["heading"], size=_panel_size(theme, "panel_fig_label", 14),
                      bold=True, color=c["ink"])
        first = False
    if it.get("text"):
        p2 = p if first else tf.add_paragraph()
        p2.alignment = PP_ALIGN.LEFT
        _no_bullet(p2)
        for seg, emph in _rich_runs(str(it["text"])):
            r2 = p2.add_run()
            r2.text = seg
            _set_run_font(r2, name=theme["font"]["body"], size=_panel_size(theme, "panel_fig_sub", 12),
                          bold=emph or None, color=c["accent"] if emph else c["ink"])


def _tapered_geom(fig, w, per=0.78, floor=2.3):
    items = _items_of(fig)
    n = max(1, len(items))
    h = float(fig.get("height") or max(floor, n * per))
    side = any(it.get("text") for it in items)
    sw = float(fig.get("shape_width") or (min(w * 0.46, h * 1.9) if side else min(w, h * 2.0)))
    return {"n": n, "h": h, "sw": sw, "side": side, "gap": float(fig.get("gap", 0.06))}


def _tapered(slide, theme, fig, x, y, w, kind):
    """Pyramid (narrow at the top, items[0] is the apex) or funnel (wide at the
    top, each stage narrower). Labels sit inside; an item's `text` goes in a
    column to the right, on the level it explains, joined by a hairline."""
    c = theme["color"]
    items = _items_of(fig)
    G = _tapered_geom(fig, w)
    n, h, sw, gap = G["n"], G["h"], G["sw"], G["gap"]
    lh = (h - (n - 1) * gap) / n
    cx = x + sw / 2 if G["side"] else x + w / 2
    neck = float(fig.get("neck", 0.34))
    for k, it in enumerate(items):
        t0 = k * (lh + gap)
        t1 = t0 + lh
        if kind == "pyramid":
            w0, w1 = sw * t0 / h, sw * t1 / h
        else:
            w0 = sw * (1 - (1 - neck) * k / n)
            w1 = sw * (1 - (1 - neck) * (k + 1) / n)
        pts = [(cx - w0 / 2, y + t0), (cx + w0 / 2, y + t0), (cx + w1 / 2, y + t1), (cx - w1 / 2, y + t1)]
        if w0 < 1e-3:
            pts = [(cx, y + t0), (cx + w1 / 2, y + t1), (cx - w1 / 2, y + t1)]
        fill, line, ink = _tone_colors(theme, it.get("tone", fig.get("tone", "light")))
        sp = _poly(slide, "node", pts, theme, fill, line)
        lab = it.get("label", "")
        sub = it.get("value") if kind == "funnel" else None
        _label_runs(sp, theme, lab, sub, ink)
        if kind == "pyramid" and k == 0 and n > 1:
            sp.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
        size = _panel_size(theme, "panel_fig_label", 14)
        room = (w0 + w1) / 2 if kind == "funnel" or k else w1 * 0.55
        if _disp_width(lab) * size / 72.0 + 0.12 > room:
            _warn("%s: level %r is wider than its shape (%.2f in); shorten it or move the "
                  "words to `text`" % (kind, lab, room))
        if G["side"] and it.get("text"):
            tx = x + sw + 0.35
            _seg(slide, cx + (w0 + w1) / 4 + 0.06, y + (t0 + t1) / 2, tx - 0.08, y + (t0 + t1) / 2,
                 c["border"], 0.75, descr="leader")
            _side_note(slide, theme, it, tx, y + t0, x + w - tx, lh)
    return h


def _venn_geom(fig, w):
    sets = _items_of(fig, "sets")
    n = 3 if len(sets) >= 3 else 2
    h = float(fig.get("height", 3.2))
    if n == 2:
        D = min(h, w / 1.62)
        d = D * 0.62
        return {"n": n, "h": D, "D": D, "d": d}
    D = min(h / (1 + 0.6 * 0.866), w / 1.62)
    d = D * 0.6
    return {"n": n, "h": D + d * 0.866, "D": D, "d": d}


def _venn(slide, theme, fig, x, y, w):
    """Two or three overlapping circles: each set's name in its own part of
    its circle, the overlap's name in the middle. Circles are translucent so
    the overlap shows; `tone: accent` marks the set the slide is about."""
    c = theme["color"]
    sets = _items_of(fig, "sets")
    G = _venn_geom(fig, w)
    D, d, n = G["D"], G["d"], G["n"]
    cx = x + w / 2
    if n == 2:
        centers = [(cx - d / 2, y + D / 2), (cx + d / 2, y + D / 2)]
        mid = (cx, y + D / 2)
    else:
        centers = [(cx - d / 2, y + D / 2), (cx + d / 2, y + D / 2), (cx, y + D / 2 + d * 0.866)]
        mid = (cx, y + D / 2 + d * 0.866 / 3)
    for k, (sx, sy) in enumerate(centers):
        it = sets[k] if k < len(sets) else {"label": ""}
        accent = it.get("tone") == "accent"
        sp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(sx - D / 2), Inches(sy - D / 2),
                                    Inches(D), Inches(D))
        _style_shape(sp, "node", theme, fill=c["accent"] if accent else c["surface_hi"],
                     line=c["accent"] if accent else c["border"], alpha=0.18 if accent else 0.55)
        sp.text_frame.text = ""
    for k, (sx, sy) in enumerate(centers):
        it = sets[k] if k < len(sets) else {"label": ""}
        ox, oy = sx - mid[0], sy - mid[1]
        on = math.hypot(ox, oy) or 1.0
        lx, ly = sx + ox / on * D * 0.2, sy + oy / on * D * 0.2
        bw = D * (0.55 if n == 2 else 0.6)
        tf = add_textbox(slide, lx - bw / 2, ly - 0.4, bw, 0.8, anchor=MSO_ANCHOR.MIDDLE,
                         name="part/fig-text")
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        _no_bullet(p)
        r = p.add_run()
        r.text = str(it.get("label", ""))
        _set_run_font(r, name=theme["font"]["heading"], size=_panel_size(theme, "panel_fig_label", 14),
                      bold=True, color=c["accent"] if it.get("tone") == "accent" else c["ink"])
        if it.get("text"):
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.CENTER
            _no_bullet(p2)
            r2 = p2.add_run()
            r2.text = str(it["text"])
            _set_run_font(r2, name=theme["font"]["body"], size=_panel_size(theme, "panel_fig_sub", 12),
                          color=c["ink"])
    ov = fig.get("overlap")
    if ov:
        ov = ov if isinstance(ov, dict) else {"label": str(ov)}
        ow = max(1.3, (D - d) * 1.1)
        tf = add_textbox(slide, mid[0] - ow / 2, mid[1] - 0.3, ow, 0.6, anchor=MSO_ANCHOR.MIDDLE,
                         name="part/fig-text")
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        _no_bullet(p)
        r = p.add_run()
        r.text = str(ov.get("label", ""))
        _set_run_font(r, name=theme["font"]["heading"], size=_panel_size(theme, "panel_fig_label", 14),
                      bold=True, color=c["accent"])
        size = _panel_size(theme, "panel_fig_label", 14)
        if _disp_width(ov.get("label", "")) * size / 72.0 > ow + 0.05:
            _warn("venn: overlap label %r is wider than the overlap (%.2f in); shorten it"
                  % (ov.get("label"), ow))
    return G["h"]


def _tree_layout(fig):
    root = fig.get("root") or {}
    nodes = []          # dicts: node, depth, parent, b (breadth center in leaf units)

    def walk(nd, depth, parent):
        nd = nd if isinstance(nd, dict) else {"label": str(nd)}
        idx = len(nodes)
        nodes.append({"node": nd, "depth": depth, "parent": parent, "kids": []})
        if parent is not None:
            nodes[parent]["kids"].append(idx)
        for ch in nd.get("children") or []:
            walk(ch, depth + 1, idx)
        return idx

    if root:
        walk(root, 0, None)
    leaf = [0]

    def place(i):
        e = nodes[i]
        if not e["kids"]:
            e["b"] = float(leaf[0])
            leaf[0] += 1
        else:
            for k in e["kids"]:
                place(k)
            e["b"] = (nodes[e["kids"][0]]["b"] + nodes[e["kids"][-1]]["b"]) / 2
    if nodes:
        place(0)
    levels = 1 + max([e["depth"] for e in nodes] or [0])
    return nodes, max(1, leaf[0]), levels


def _tree_geom(fig, w):
    nodes, nleaf, levels = _tree_layout(fig)
    down = fig.get("direction", "right") == "down"
    gd = float(fig.get("gap_depth", 0.5 if not down else 0.42))
    gb = float(fig.get("gap", 0.14 if not down else 0.16))
    nh = float(fig.get("node_height", 0.5))
    if down:
        h = float(fig.get("height") or levels * nh + (levels - 1) * gd)
        dlen, blen = h, w
    else:
        h = float(fig.get("height") or nleaf * nh + (nleaf - 1) * gb)
        dlen, blen = w, h
    widths = fig.get("level_widths")
    if widths and not down and len(widths) == levels:
        unit = (dlen - (levels - 1) * gd) / max(1e-6, sum(float(v) for v in widths))
        dext = [float(v) * unit for v in widths]
    else:
        dext = [(dlen - (levels - 1) * gd) / levels] * levels
    sb = (blen - (nleaf - 1) * gb) / nleaf
    return {"nodes": nodes, "nleaf": nleaf, "levels": levels, "h": h, "gd": gd, "gb": gb,
            "dext": dext, "sb": sb, "down": down}


def _tree(slide, theme, fig, x, y, w):
    """A hierarchy drawn as boxes joined by square brackets: an issue tree or a
    MECE breakdown growing to the right, an organization growing down, or causes
    converging on an effect (`direction: left`, the root on the right).
    `arrows: none | out | in` (default none; `in` for direction left)."""
    c = theme["color"]
    G = _tree_geom(fig, w)
    direction = fig.get("direction", "right")
    arrows = fig.get("arrows", "in" if direction == "left" else "none")
    nodes, gd, gb, sb, dext = G["nodes"], G["gd"], G["gb"], G["sb"], G["dext"]
    dstart = [sum(dext[:l]) + l * gd for l in range(G["levels"])]

    def rect(e):
        d0, de = dstart[e["depth"]], dext[e["depth"]]
        b0 = e["b"] * (sb + gb)
        if G["down"]:
            return (x + b0, y + d0, sb, de)
        if direction == "left":
            return (x + w - d0 - de, y + b0, de, sb)
        return (x + d0, y + b0, de, sb)

    def pt(d, b):
        if G["down"]:
            return (x + b, y + d)
        if direction == "left":
            return (x + w - d, y + b)
        return (x + d, y + b)

    base = {"align": fig.get("align"), "text_anchor": fig.get("text_anchor", "middle"),
            "label_color": fig.get("label_color")}
    for k, e in enumerate(nodes):
        nd = dict(e["node"])
        nd.pop("children", None)
        if "tone" not in nd:
            nd["tone"] = fig.get("root_tone", "dark") if e["depth"] == 0 else \
                fig.get("leaf_tone", "outline") if not e["kids"] else fig.get("branch_tone", "light")
        rx, ry, rw, rh = rect(e)
        _fig_node(slide, theme, base, nd, nd.get("id", k), rx, ry, rw, rh)
    color = c["accent"] if fig.get("edge_tone") == "accent" else c["muted"]
    for e in nodes:
        if not e["kids"]:
            continue
        d1 = dstart[e["depth"]] + dext[e["depth"]]
        dc = dstart[e["depth"] + 1]
        dm = (d1 + dc) / 2
        bp = e["b"] * (sb + gb) + sb / 2
        bs = [nodes[k]["b"] * (sb + gb) + sb / 2 for k in e["kids"]]
        if len(bs) == 1 and abs(bs[0] - bp) < 1e-6:
            a, b = (pt(d1, bp), pt(dc, bp))
            if arrows == "in":
                a, b = b, a
            _seg(slide, a[0], a[1], b[0], b[1], color, 1.25, head=arrows in ("in", "out"))
            continue
        # trunk from the parent to the bracket, the bracket, a branch to each child
        a, b = pt(d1, bp), pt(dm, bp)
        if arrows == "in":
            _seg(slide, b[0], b[1], a[0], a[1], color, 1.25, head=True)
        else:
            _seg(slide, a[0], a[1], b[0], b[1], color, 1.25)
        lo, hi = pt(dm, min(bs)), pt(dm, max(bs))
        _seg(slide, lo[0], lo[1], hi[0], hi[1], color, 1.25)
        for bc in bs:
            a, b = pt(dm, bc), pt(dc, bc)
            _seg(slide, a[0], a[1], b[0], b[1], color, 1.25, head=arrows == "out")
    return G["h"]


def _hub_geom(fig, w):
    h = float(fig.get("height", 3.2))
    rw = min(w, float(fig.get("ring_width") or max(4.8, h * 2.5)))
    nw = float(fig.get("node_width") or min(2.2, rw * 0.26))
    nh = float(fig.get("node_height") or min(0.6, h * 0.2))
    return {"h": h, "rw": rw, "nw": nw, "nh": nh}


def _hub(slide, theme, fig, x, y, w):
    """One center and the parts around it, each joined only to the center: a
    platform and its participants, a policy and the bodies it binds.
    `arrows: none | out | in | both` (default none)."""
    c = theme["color"]
    G = _hub_geom(fig, w)
    items = _items_of(fig)
    n = max(1, len(items))
    nw, nh, h = G["nw"], G["nh"], G["h"]
    cx, cy = x + w / 2, y + h / 2
    rx, ry = (G["rw"] - nw) / 2, (h - nh) / 2
    start = math.radians(float(fig.get("start", -90)))
    ctr = fig.get("center") or {}
    ctr = dict(ctr) if isinstance(ctr, dict) else {"label": str(ctr)}
    ctr.setdefault("tone", "accent")
    cw = float(fig.get("center_width") or nw * 1.05)
    ch = float(fig.get("center_height") or nh * 1.1)
    ctr_round = ctr.get("shape") in ("ellipse", "pill")
    _fig_node(slide, theme, {"align": "center"}, ctr, "center", cx - cw / 2, cy - ch / 2, cw, ch)
    arrows = fig.get("arrows", "none")
    color = c["accent"] if fig.get("edge_tone") == "accent" else c["muted"]
    for k, it in enumerate(items):
        th = start + 2 * math.pi * k / n
        bx, by = cx + rx * math.cos(th) - nw / 2, cy + ry * math.sin(th) - nh / 2
        node = dict(it)
        node.setdefault("tone", fig.get("node_tone", "outline"))
        node.setdefault("align", "center")
        _fig_node(slide, theme, fig, node, k, bx, by, nw, nh)
        sx, sy = bx + nw / 2, by + nh / 2
        dx, dy = sx - cx, sy - cy
        x1, y1 = _ring_exit(cx, cy, cw, ch, dx, dy, ctr_round)
        x2, y2 = _ring_exit(sx, sy, nw, nh, -dx, -dy, node.get("shape") in ("ellipse", "pill"))
        d = math.hypot(x2 - x1, y2 - y1) or 1.0
        g = min(0.05, d / 4)
        x1, y1, x2, y2 = (x1 + (x2 - x1) * g / d, y1 + (y2 - y1) * g / d,
                          x2 - (x2 - x1) * g / d, y2 - (y2 - y1) * g / d)
        if arrows == "in":
            x1, y1, x2, y2 = x2, y2, x1, y1
        _seg(slide, x1, y1, x2, y2, color, 1.25, dash=bool(it.get("edge_dashed")),
             head=arrows in ("in", "out", "both"))
        if arrows == "both":
            _seg(slide, x2, y2, x1, y1, color, 1.25, head=True)
        if it.get("edge"):
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            size = _panel_size(theme, "panel_note", 12)
            lw = max(0.8, _disp_width(it["edge"]) * size / 72.0 + 0.2)
            al = PP_ALIGN.LEFT if dx > 0.2 else PP_ALIGN.RIGHT if dx < -0.2 else PP_ALIGN.CENTER
            lx = mx + 0.08 if al == PP_ALIGN.LEFT else mx - lw - 0.08 if al == PP_ALIGN.RIGHT \
                else mx + 0.08
            _edge_label(slide, theme, it["edge"], lx, my - 0.12, lw,
                        PP_ALIGN.LEFT if al == PP_ALIGN.CENTER else al)
    return h


def _swimlane_parts(fig):
    lanes = _items_of(fig, "lanes")
    index = {}
    for k, ln in enumerate(lanes):
        index[str(ln.get("id", ln.get("label", k)))] = k
        index[str(k)] = k
    return lanes, index


def _swimlane_geom(fig, w):
    lanes, _ = _swimlane_parts(fig)
    nl = max(1, len(lanes))
    lane_h = float(fig.get("lane_height", 0.86))
    gap = float(fig.get("lane_gap", 0.06))
    h = float(fig.get("height") or nl * lane_h + (nl - 1) * gap)
    lane_h = (h - (nl - 1) * gap) / nl
    return {"h": h, "lane_h": lane_h, "gap": gap, "n": nl,
            "lw": float(fig.get("label_width", 1.8))}


def _swimlane(slide, theme, fig, x, y, w):
    """Who does what, in what order: one horizontal lane per actor, named at its
    left, the steps placed in their actor's lane by `col`, arrows between steps.
    An arrow that changes lanes turns once (across, then into the next lane)."""
    c = theme["color"]
    G = _swimlane_geom(fig, w)
    lanes, index = _swimlane_parts(fig)
    pad = 0.1
    lw = G["lw"]
    for k, ln in enumerate(lanes):
        ly = y + k * (G["lane_h"] + G["gap"])
        _part(slide, "group", x, ly, w, G["lane_h"], theme,
              fill=c["surface"] if fig.get("fill", True) else None,
              line=None if fig.get("fill", True) else c["border"])
        node = {"label": ln.get("label", ""), "text": ln.get("text"),
                "tone": ln.get("tone", fig.get("label_tone", "none"))}
        _fig_node(slide, theme, {"align": "left", "text_anchor": "middle"}, node, "lane%d" % k,
                  x + 0.04, ly + 0.04, lw - 0.08, G["lane_h"] - 0.08, kind="node")
    nodes = []
    for k, st in enumerate(_items_of(fig, "steps")):
        lane = index.get(str(st.get("lane", 0)))
        if lane is None:
            _warn("swimlane: step %r names unknown lane %r" % (st.get("id", k), st.get("lane")))
            continue
        nd = dict(st)
        nd["row"] = lane
        nd.setdefault("col", k)
        nd.setdefault("tone", "outline")
        nodes.append(nd)
    cols = int(fig.get("cols") or max([int(n.get("col", 0)) + 1 for n in nodes] or [1]))
    edges = []
    for e in fig.get("edges") or []:
        e = dict(e)
        a = next((n for n in nodes if str(n.get("id")) == str(e.get("from"))), None)
        b = next((n for n in nodes if str(n.get("id")) == str(e.get("to"))), None)
        if a and b and "route" not in e and a["row"] != b["row"] and a.get("col") != b.get("col"):
            e["route"] = "hv"
        edges.append(e)
    inner = {"kind": "diagram", "nodes": nodes, "edges": edges, "cols": cols, "rows": G["n"],
             "gap_x": float(fig.get("gap_x", 0.42)), "gap_y": G["gap"] + 2 * pad,
             "height": G["h"] - 2 * pad, "align": fig.get("align"),
             "text_anchor": fig.get("text_anchor", "middle"),
             "edge_label_pos": fig.get("edge_label_pos", "line")}
    _diagram(slide, theme, inner, x + lw + 0.1, y + pad, w - lw - 0.1 - pad)
    return G["h"]


def _ba_geom(fig, w):
    before, after = fig.get("before") or {}, fig.get("after") or {}
    nb = len(before.get("items") or [])
    na = len(after.get("items") or [])
    rows = max(1, nb, na)
    hh = float(fig.get("header_height", 0.42))
    rh = float(fig.get("row_height", 0.56))
    gy = float(fig.get("gap_y", 0.1))
    h = fig.get("height")
    if h:
        rh = (float(h) - hh - gy - (rows - 1) * gy) / rows
    return {"rows": rows, "hh": hh, "rh": rh, "gy": gy,
            "h": hh + gy + rows * rh + (rows - 1) * gy,
            "aw": float(fig.get("arrow_width", 1.3 if fig.get("change") else 0.8))}


def _before_after(slide, theme, fig, x, y, w):
    """Two columns, the state before and the state after, with one arrow between
    (or `pairs: true`: an arrow per row, item k becomes item k). The before side
    is quiet (light, muted heading); the after side carries the accent.
    `arrow: false` turns it into a plain A-versus-B comparison."""
    c = theme["color"]
    G = _ba_geom(fig, w)
    cw = (w - G["aw"]) / 2
    sides = (("before", fig.get("before") or {}, x, "light", "muted"),
             ("after", fig.get("after") or {}, x + cw + G["aw"], "outline", "accent"))
    for name, side, sx, tone, head in sides:
        tone = side.get("tone", tone)
        head = side.get("label_color", head) if fig.get("arrow", True) else side.get("label_color", "ink")
        tf = add_textbox(slide, sx, y, cw, G["hh"], anchor=MSO_ANCHOR.BOTTOM, name="part/fig-text")
        set_simple(tf, str(side.get("label", name.capitalize())), theme, font="heading",
                   size=_panel_size(theme, "panel_fig_label", 14) + 2, bold=True,
                   color=head, align=PP_ALIGN.LEFT)
        _seg(slide, sx, y + G["hh"] + G["gy"] / 2, sx + cw, y + G["hh"] + G["gy"] / 2,
             c["accent"] if head == "accent" else c["border"], 0.75, descr="rule")
        for k, it in enumerate(_items_of(side)):
            ry = y + G["hh"] + G["gy"] + k * (G["rh"] + G["gy"])
            node = dict(it)
            node.setdefault("tone", tone)
            node.setdefault("align", "left")
            _fig_node(slide, theme, {"text_anchor": "middle"}, node, "%s%d" % (name, k),
                      sx, ry, cw, G["rh"])
    if fig.get("arrow", True):
        ax1, ax2 = x + cw + 0.12, x + cw + G["aw"] - 0.12
        color = c["accent"]
        if fig.get("pairs"):
            for k in range(G["rows"]):
                ry = y + G["hh"] + G["gy"] + k * (G["rh"] + G["gy"]) + G["rh"] / 2
                _seg(slide, ax1, ry, ax2, ry, color, 1.25, head=True)
        else:
            my = y + G["hh"] + G["gy"] + (G["h"] - G["hh"] - G["gy"]) / 2
            arr = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(ax1), Inches(my - 0.22),
                                         Inches(ax2 - ax1), Inches(0.44))
            _style_shape(arr, "arrow", theme, fill=c["accent"])
            if fig.get("change"):
                tf = add_textbox(slide, ax1 - 0.06, my + 0.28, ax2 - ax1 + 0.12, 0.5,
                                 name="part/fig-text")
                set_simple(tf, str(fig["change"]), theme, font="body",
                           size=_panel_size(theme, "panel_note", 12), color="muted",
                           align=PP_ALIGN.CENTER)
    return G["h"]


def _tiles(slide, theme, fig, x, y, w):
    """KPI tiles in a row: the number large, its label under it, an optional
    delta line. 2-6 tiles; `tone: accent` fills one as the headline figure."""
    c = theme["color"]
    items = fig.get("items") or []
    n = max(1, len(items))
    gap = _u(theme, 6)                     # the column gutter, so tiles sit on the column grid
    tw = (w - gap * (n - 1)) / n
    th = float(fig.get("height", 1.15))
    sz = theme["size"]
    for k, it in enumerate(items):
        it = it if isinstance(it, dict) else {"number": str(it)}
        tone = it.get("tone", "light")
        fill = {"accent": c["accent"], "light": c["surface"], "outline": "FFFFFF"}.get(tone, c["surface"])
        line = c["border"] if tone == "outline" else None
        on_accent = tone == "accent"
        sp = _part(slide, "tile", x + k * (tw + gap), y, tw, th, theme, fill=fill, line=line)
        tf = sp.text_frame
        tf.margin_top = tf.margin_bottom = Inches(0.04)    # three lines have to fit
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        _no_bullet(p)
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = str(it.get("number", ""))
        _set_run_font(r, name=theme["font"].get("number", theme["font"]["heading"]),
                      size=sz.get("tile_number", 32), bold=True,
                      color="FFFFFF" if on_accent else c["ink"])
        if it.get("label"):
            p2 = tf.add_paragraph()
            _no_bullet(p2)
            p2.alignment = PP_ALIGN.LEFT
            r2 = p2.add_run()
            r2.text = str(it["label"])
            _set_run_font(r2, name=theme["font"]["heading"], size=sz.get("tile_label", 12),
                          bold=True, color="FFFFFF" if on_accent else c["ink"])
        if it.get("delta"):
            p3 = tf.add_paragraph()
            _no_bullet(p3)
            p3.alignment = PP_ALIGN.LEFT
            r3 = p3.add_run()
            r3.text = str(it["delta"])
            # 12 pt regular muted on the tile's surface fill is under 4.5:1; use ink
            _set_run_font(r3, name=theme["font"]["body"], size=sz.get("tile_delta", 12),
                          color="FFFFFF" if on_accent else c["ink"])
    return th


def _timeline(slide, theme, fig, x, y, w):
    """Milestones on one horizontal line: date above the marker, name and a
    short line below, all left-aligned from the marker so the figure keeps the
    slide's one alignment. `today` (an item's date or label, or an index) is
    the accent-filled marker with its date in bold accent."""
    from pptx.enum.shapes import MSO_SHAPE as _SH
    c = theme["color"]
    items = [it if isinstance(it, dict) else {"label": str(it)} for it in fig.get("items") or []]
    n = max(1, len(items))
    th = float(fig.get("height", 1.6))
    line_y = y + 0.42
    slot = w / n
    _seg(slide, x, line_y, x + w, line_y, c["border"], 0.75, descr="timeline")
    today = fig.get("today")
    d = 0.16
    for k, it in enumerate(items):
        cx = x + slot * k + d / 2
        is_today = today is not None and str(today) in (str(it.get("date")), str(it.get("label")), str(k))
        dot = slide.shapes.add_shape(_SH.OVAL, Inches(cx - d / 2), Inches(line_y - d / 2),
                                     Inches(d), Inches(d))
        dot.name = "part/marker"
        nv = dot._element.find(".//" + qn("p:cNvPr"))
        if nv is not None:
            nv.set("descr", "milestone %s" % (it.get("label") or k + 1))
        dot.fill.solid()
        dot.fill.fore_color.rgb = RGBColor.from_string(c["accent"] if is_today else c["muted"])
        dot.line.fill.background()
        try:
            dot.shadow.inherit = False
        except Exception:
            pass
        bx, bw = cx - d / 2, slot - 0.12
        if it.get("date"):
            tf = add_textbox(slide, bx, y, bw, 0.26, name="part/fig-text")
            set_simple(tf, str(it["date"]), theme, font="heading" if is_today else "body",
                       size=_panel_size(theme, "panel_note", 12), bold=is_today,
                       color="accent" if is_today else "muted", align=PP_ALIGN.LEFT)
        tf = add_textbox(slide, bx, line_y + 0.16, bw, th - 0.6, name="part/fig-text")
        p = tf.paragraphs[0]
        _no_bullet(p)
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = str(it.get("label", ""))
        _set_run_font(r, name=theme["font"]["heading"], size=_panel_size(theme, "panel_fig_label", 14),
                      bold=True, color=c["ink"])
        if it.get("text"):
            p2 = tf.add_paragraph()
            _no_bullet(p2)
            p2.alignment = PP_ALIGN.LEFT
            r2 = p2.add_run()
            r2.text = str(it["text"])
            _set_run_font(r2, name=theme["font"]["body"], size=_panel_size(theme, "panel_fig_sub", 12),
                          color=c["muted"])
    return th


def _render_decision(slide, theme, g, s, i):
    """The decision memo on one page: the options against the criteria as a
    plain table (the recommended column emphasized), and the recommendation
    with its reason in a band at the bottom. `ask:` goes in `lead:`'s place."""
    c = theme["color"]
    _, bodies = _phs_by_role(slide)
    if not bodies:
        _warn("slide %d: layout has no body placeholder — decision not drawn" % i)
        return
    ph = bodies[0]
    x, y = Emu(ph.left).inches, Emu(ph.top).inches
    w, h = Emu(ph.width).inches, Emu(ph.height).inches
    options = [o if isinstance(o, dict) else {"label": str(o)} for o in s.get("options") or []]
    labels = [o.get("label", "") for o in options]
    rec = s.get("recommend") or {}
    rec_label = rec.get("option") if isinstance(rec, dict) else rec
    header = [s.get("criteria_label", "")] + labels
    rows = []
    for cr in s.get("criteria") or []:
        marks = list(cr.get("marks") or [])
        marks += [""] * (len(labels) - len(marks))
        rows.append([cr.get("label", "")] + [str(m) for m in marks[:len(labels)]])
    if any(o.get("text") for o in options):
        rows.insert(0, [s.get("options_label", "")] + [str(o.get("text", "")) for o in options])
    band_h = 0.0
    has_rec = bool(rec_label) or (isinstance(rec, dict) and bool(rec.get("reason")))
    if has_rec:
        reason = rec.get("reason", "") if isinstance(rec, dict) else ""
        size = theme["size"]["body"]
        band_h = _est_lines(reason, size, w - 1.6) * size * 1.3 / 72 + 0.5
    table_h = h - band_h - (0.25 if band_h else 0.0)
    # the table goes where the placeholder was, shortened so the band fits
    _place(ph, x, y, w, table_h)
    widths = [1.2] + [max(1.0, (w - 1.2) / max(1, len(labels)))] * len(labels)
    _render_table(slide, theme, g, {"columns": header, "rows": rows, "widths": widths}, i)
    frames = [sh for sh in slide.shapes if getattr(sh, "has_table", False)]
    if frames and rec_label in labels:
        tbl = frames[-1].table
        col = labels.index(rec_label) + 1
        for r in range(len(rows) + 1):
            cell = tbl.cell(r, col)
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.bold = True
                    run.font.color.rgb = RGBColor.from_string(c["accent"])
    if band_h:
        by = y + h - band_h
        sp = _part(slide, "recommend", x, by, w, band_h, theme, fill="FFFFFF", line=c["accent"])
        tf = sp.text_frame
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = tf.margin_right = Inches(0.18)
        p = tf.paragraphs[0]
        _no_bullet(p)
        p.alignment = PP_ALIGN.LEFT
        r1 = p.add_run()
        r1.text = "%s %s" % (s.get("recommend_label", "推奨"), rec_label or "")
        _set_run_font(r1, name=theme["font"]["heading"], size=theme["size"]["body_lead"],
                      bold=True, color=c["accent"])
        reason = rec.get("reason", "") if isinstance(rec, dict) else ""
        if reason:
            r2 = p.add_run()
            r2.text = "　" + reason
            _set_run_font(r2, name=theme["font"]["body"], size=theme["size"]["body"],
                          color=c["ink"])
        tail = [t for t in (rec.get("owner") if isinstance(rec, dict) else None,
                            rec.get("by") if isinstance(rec, dict) else None) if t]
        if tail:
            p2 = tf.add_paragraph()
            _no_bullet(p2)
            r3 = p2.add_run()
            r3.text = " / ".join(str(t) for t in tail)
            _set_run_font(r3, name=theme["font"]["body"], size=theme["size"]["body_sub"],
                          color=c["muted"])


def _render_figure(slide, theme, g, s, i):
    """A native figure on its own, full content width, with an optional caption
    and note in the body placeholder: the editable counterpart of `image`."""
    _, bodies = _phs_by_role(slide)
    fig = s.get("figure") or {}
    if bodies:
        ph = bodies[0]
        x, y = Emu(ph.left).inches, Emu(ph.top).inches
        w, h = Emu(ph.width).inches, Emu(ph.height).inches
    else:
        ph = None
        x, y, w, h = g["marginX"], g["bodyTop"], g["contentW"], g["bodyH"]
    label, note = s.get("caption"), (s.get("note") or s.get("description"))
    sz = theme["size"]
    cap_h = 0.0
    if label:
        cap_h += sz.get("caption", 15) * 1.4 / 72
    if note:
        cap_h += _est_lines(note, sz.get("caption_note", 14), w) * sz.get("caption_note", 14) * 1.4 / 72
    if cap_h:
        cap_h += 0.2
    avail = h - cap_h
    fig = _fit_figure(theme, fig, w, avail)
    fh = _figure_height(theme, fig, w)
    if fh > avail + 0.05:
        _warn("slide %d: figure needs ~%.2f in more than fits — reduce `height` or split it"
              % (i, fh - avail))
    _panel_figure(slide, theme, fig, x, y + max(0.0, (avail - fh) / 2), w)
    if ph is None:
        return
    if not (label or note):
        _drop_placeholder(ph)
        return
    _place(ph, x, y + h - cap_h, w, cap_h)
    ph.name = "part/figure-caption"
    tf = _prep_ph_tf(ph, anchor=MSO_ANCHOR.BOTTOM)
    tf.word_wrap = True
    c = theme["color"]
    first = True
    if label:
        p = tf.paragraphs[0]
        _no_bullet(p)
        p.alignment = PP_ALIGN.LEFT
        run = p.add_run()
        run.text = str(label)
        _set_run_font(run, name=theme["font"]["heading"], size=sz.get("caption", 15),
                      bold=True, color=c["ink"])
        first = False
    if note:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        _no_bullet(p)
        p.alignment = PP_ALIGN.LEFT
        run = p.add_run()
        run.text = str(note)
        _set_run_font(run, name=theme["font"]["body"], size=sz.get("caption_note", 14),
                      color=c["muted"])
    for para in tf.paragraphs:
        # The body placeholder's level-0 style has a hanging indent for bullets;
        # a caption has no bullet, so its second line must start at the margin.
        para._p.get_or_add_pPr().set("marL", "0")
        para._p.get_or_add_pPr().set("indent", "0")
    for extra in bodies[1:]:
        _drop_placeholder(extra)


def _panel_figure(slide, theme, fig, x, y, w):
    """Draw one native figure at (x, y) with width w; return its height (in)."""
    c = theme["color"]
    kind = fig.get("kind")
    if fig.get("legend") and _legend_items(fig):
        inner = dict(fig)
        inner.pop("legend")
        h = _panel_figure(slide, theme, inner, x, y, w)
        return h + _legend(slide, theme, _legend_items(fig), x, y + h, w)
    if kind == "diagram":
        return _diagram(slide, theme, fig, x, y, w)
    if kind == "cycle":
        return _cycle(slide, theme, fig, x, y, w)
    if kind == "matrix":
        return _matrix(slide, theme, fig, x, y, w)
    if kind == "bands":
        return _bands(slide, theme, fig, x, y, w)
    if kind == "stack":
        return _stack(slide, theme, fig, x, y, w)
    if kind in ("pyramid", "funnel"):
        return _tapered(slide, theme, fig, x, y, w, kind)
    if kind == "venn":
        return _venn(slide, theme, fig, x, y, w)
    if kind == "tree":
        return _tree(slide, theme, fig, x, y, w)
    if kind == "hub":
        return _hub(slide, theme, fig, x, y, w)
    if kind == "swimlane":
        return _swimlane(slide, theme, fig, x, y, w)
    if kind == "before_after":
        return _before_after(slide, theme, fig, x, y, w)
    if kind == "tiles":
        return _tiles(slide, theme, fig, x, y, w)
    if kind == "timeline":
        return _timeline(slide, theme, fig, x, y, w)
    if kind == "stacked_bar":
        h = fig.get("height", 0.30)
        cx = x
        for seg in fig.get("segments", []):
            sw = w * float(seg.get("value", 0))
            tone = seg.get("tone", "light")
            fill = {"accent": c["accent"], "dark": "4B5563", "light": c["surface"]}[tone]
            sp = _part(slide, "bar", cx, y, sw, h, theme, fill=fill)
            sp.text_frame.margin_top = sp.text_frame.margin_bottom = 0
            _shape_label(sp, theme, seg.get("label", ""), _panel_size(theme, "panel_fig", 12),
                         True, "FFFFFF" if tone != "light" else "muted",
                         PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
            cx += sw
        return h
    if kind == "staircase":
        items = fig.get("items", [])
        n = max(1, len(items))
        gap = 0.08
        sw = (w - gap * (n - 1)) / n
        top_h = fig.get("height", 1.25)
        low_h = top_h * fig.get("low", 0.38)
        for k, it in enumerate(items):
            label, sub = (it, None) if isinstance(it, str) else (it.get("label", ""), it.get("text"))
            hk = low_h + (top_h - low_h) * k / max(1, n - 1)
            last = k == n - 1
            sp = _part(slide, "step", x + k * (sw + gap), y + top_h - hk, sw, hk, theme,
                       fill=c["accent"] if last else c["surface_hi"])
            _shape_label(sp, theme, label, _panel_size(theme, "panel_fig_label", 14), True,
                         "FFFFFF" if last else "ink")
            if sub:
                p2 = sp.text_frame.add_paragraph()
                _no_bullet(p2)
                p2.alignment = PP_ALIGN.LEFT
                r2 = p2.add_run()
                r2.text = sub
                _set_run_font(r2, name=theme["font"]["body"],
                              size=_panel_size(theme, "panel_fig_sub", 12),
                              color="FFFFFF" if last else c["ink"])
        return top_h
    if kind == "flow":
        items = fig.get("items", [])
        n = max(1, len(items))
        gap = 0.42
        bw = (w - gap * (n - 1)) / n
        bh = fig.get("height", 0.46)
        hot = fig.get("highlight", n - 1)
        for k, label in enumerate(items):
            bx = x + k * (bw + gap)
            sp = _part(slide, "node", bx, y, bw, bh, theme, fill=c["accent"] if k == hot else "FFFFFF",
                       line=None if k == hot else c["border"])
            _shape_label(sp, theme, label, _panel_size(theme, "panel_fig_label", 14), True,
                         "FFFFFF" if k == hot else "ink", PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
            if k < n - 1:
                _seg(slide, bx + bw + 0.05, y + bh / 2, bx + bw + gap - 0.05, y + bh / 2,
                     c["muted"], 1.25, head=True)
        total = bh
        back = fig.get("feedback")
        if back:
            drop = 0.22
            x_from = x + (n - 1) * (bw + gap) + bw / 2
            x_to = x + bw / 2
            yb = y + bh + drop
            _seg(slide, x_from, y + bh, x_from, yb, c["accent"], 1.25, dash=True)
            _seg(slide, x_from, yb, x_to, yb, c["accent"], 1.25, dash=True)
            _seg(slide, x_to, yb, x_to, y + bh + 0.02, c["accent"], 1.25, dash=True, head=True)
            tf = add_textbox(slide, x_to + 0.1, yb + 0.04, x_from - x_to - 0.2, 0.25,
                             name="part/fig-text")
            set_simple(tf, back, theme, font="heading", size=_panel_size(theme, "panel_note", 12),
                       bold=True, color="muted", align=PP_ALIGN.CENTER)
            total = bh + drop + 0.3
        return total
    if kind == "chips":
        size = _panel_size(theme, "panel_fig_label", 14)
        ch = fig.get("height", 0.36)
        cx = x
        for label in fig.get("items", []):
            cw = 0.3 + _disp_width(label) * size / 72.0
            sp = _part(slide, "chip", cx, y, cw, ch, theme, fill="FFFFFF", line=c["accent"])
            _shape_label(sp, theme, label, size, True, "ink", PP_ALIGN.CENTER,
                         MSO_ANCHOR.MIDDLE)
            cx += cw + 0.1
        return ch
    _warn("figure: unknown kind %r (one of %s)" % (kind, " / ".join(FIGURE_KINDS)))
    return 0.0


def _panel_columns(s):
    """[{label?, blocks}] — `columns:` (2-4) or the legacy `left:` / `right:`."""
    cols = s.get("columns")
    if isinstance(cols, list) and cols:
        return [c or {} for c in cols]
    return [s.get(k) or {} for k in ("left", "right") if s.get(k) is not None] or [{}, {}]


def _render_panels(slide, theme, g, s, i, region=None):
    _, bodies = _phs_by_role(slide)
    c = theme["color"]
    x0, y0, w0, h0 = region or (g["marginX"], g["bodyTop"], g["contentW"], g["bodyH"])
    tk = s.get("takeaway")
    tk_h = 0.95 if tk else 0.0
    cols = _panel_columns(s)
    n = max(1, len(cols))
    arrows = bool(s.get("arrows"))
    gutter = _u(theme, 6) if n > 1 else 0.0      # the token gutter (0.5 in), whatever the count
    col_w = (w0 - gutter * (n - 1)) / n
    if s.get("tiles"):
        th = _panel_figure(slide, theme, {"kind": "tiles", "items": s["tiles"]}, x0, y0, w0)
        y0 += th + 0.22
        h0 -= th + 0.22
    bottom_limit = y0 + h0 - tk_h
    for idx, col in enumerate(cols):
        cx = x0 + idx * (col_w + gutter)
        cy = y0
        placed_ph = False
        blocks = list(col.get("blocks", []))
        if col.get("label"):
            blocks.insert(0, {"text": [{"style": "label", "text": col["label"]}]})
        if idx > 0 and arrows:
            ax1 = cx - gutter + 0.05
            _seg(slide, ax1, y0 + 0.17, cx - 0.05, y0 + 0.17, c["accent"], 1.5, head=True)
        for block in blocks:
            if "figure" in block:
                cy += 0.06
                cy += (_panel_figure(slide, theme, block["figure"], cx, cy, col_w)
                       + block.get("gap", 0.14))
                continue
            items = _panel_items(block)
            if block.get("box"):
                pad = 0.1
                bh = _panel_text_height(items, theme, col_w - 2 * pad)
                _part(slide, "box", cx, cy, col_w, bh + 2 * pad, theme, fill=c["surface"])
                tf = add_textbox(slide, cx + pad, cy + pad, col_w - 2 * pad, bh, name="part/text")
                _panel_fill(tf, theme, items)
                cy += bh + 2 * pad + block.get("gap", 0.12)
                continue
            bh = _panel_text_height(items, theme, col_w)
            if not placed_ph and idx < len(bodies):
                ph = bodies[idx]
                _place(ph, cx, cy, col_w, bh)
                ph.name = "part/panel-text"
                tf = _prep_ph_tf(ph)
                tf.word_wrap = True
                tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
                _panel_fill(tf, theme, items)
                placed_ph = True
            else:
                tf = add_textbox(slide, cx, cy, col_w, bh, name="part/text")
                _panel_fill(tf, theme, items)
            cy += bh + block.get("gap", 0.12)
        if cy > bottom_limit + 0.05:
            _warn("slide %d: panel %d needs ~%.2f in more than fits — shorten it"
                  % (i, idx + 1, cy - bottom_limit))
    # hairlines between the columns (not when arrows already join them)
    if not arrows:
        for k in range(1, n):
            xk = x0 + k * (col_w + gutter) - gutter / 2
            _seg(slide, xk, y0, xk, bottom_limit - 0.15, c["border"], 0.75)
    if tk:
        yb = bottom_limit
        _seg(slide, x0, yb, x0 + w0, yb, c["border"], 0.75)
        tf = add_textbox(slide, x0, yb + 0.1, w0, tk_h - 0.1, name="part/takeaway")
        p = tf.paragraphs[0]
        _no_bullet(p)
        run = p.add_run()
        run.text = tk.get("label", "")
        _set_run_font(run, name=theme["font"]["heading"],
                      size=_panel_size(theme, "panel_label", 12), bold=True, color=c["muted"])
        p2 = tf.add_paragraph()
        _no_bullet(p2)
        p2.alignment = PP_ALIGN.LEFT
        r2 = p2.add_run()
        r2.text = tk.get("text", "")
        _set_run_font(r2, name=theme["font"]["heading"],
                      size=_panel_size(theme, "panel_takeaway", 20), bold=True, color=c["ink"])
        if tk.get("note"):
            p3 = tf.add_paragraph()
            _no_bullet(p3)
            p3.alignment = PP_ALIGN.LEFT
            p3.space_before = Pt(4)
            r3 = p3.add_run()
            r3.text = tk["note"]
            _set_run_font(r3, name=theme["font"]["body"],
                          size=_panel_size(theme, "panel_takeaway_note",
                                           _panel_size(theme, "panel_note", 12)),
                          color=c[tk.get("note_color", "muted")])
    for ph in bodies[2:]:
        _drop_placeholder(ph)


def _render_split(slide, theme, g, s, i):
    """The asymmetric composition: figure and its reading, 62/38. Symmetry says
    'these are equal'; most figure-plus-explanation slides are not."""
    img = _asset(s.get("image"))
    _, bodies = _phs_by_role(slide)
    if not bodies:
        _warn("slide %d: layout has no body placeholder — split not drawn" % i)
        return
    ph = bodies[0]
    x, y = Emu(ph.left).inches, Emu(ph.top).inches
    w, h = Emu(ph.width).inches, Emu(ph.height).inches
    # 38/62 by default. A WIDE figure wants more of the slide (0.3), a tall one
    # less (0.45) — `ratio` is the text column's share, clamped to a range that
    # keeps both halves usable.
    ratio = s.get("ratio", 0.38)
    try:
        ratio = max(0.25, min(0.50, float(ratio)))
    except (TypeError, ValueError):
        ratio = 0.38
    gap = _u(theme, 4)
    text_w = (w - gap) * ratio
    fig_w = (w - gap) * (1.0 - ratio)
    flip = bool(s.get("flip"))
    text_x = x if not flip else x + fig_w + gap
    fig_x = x + text_w + gap if not flip else x
    _place(ph, text_x, y, text_w, h)
    ph.name = "part/split-text"      # records that this geometry IS the composition
    _fill_col(_prep_ph_tf(ph), theme, {"heading": s.get("heading"),
                                       "bullets": s.get("bullets")})
    if s.get("figure"):
        # A native figure beside its reading: every label stays editable text.
        fig = _fit_figure(theme, s["figure"], fig_w, h)
        fh = _figure_height(theme, fig, fig_w)
        if fh > h + 0.05:
            _warn("slide %d: figure needs ~%.2f in more than the split allows — reduce "
                  "`height`" % (i, fh - h))
        _panel_figure(slide, theme, fig, fig_x, y + max(0.0, (h - fh) / 2), fig_w)
    elif img and os.path.exists(img):
        pic = slide.shapes.add_picture(img, Inches(fig_x), Inches(y), height=Inches(h))
        if pic.width > Inches(fig_w):
            pic.height = int(pic.height * Inches(fig_w) / pic.width)
            pic.width = Inches(fig_w)
        pic.left = Inches(fig_x + (fig_w - Emu(pic.width).inches) / 2)
        pic.top = Inches(y + (h - Emu(pic.height).inches) / 2)
    else:
        _warn("slide %d: image not found (%r) — the figure half is empty"
              % (i, s.get("image")))
        sp = _part(slide, "figure-missing", fig_x, y, fig_w, h, theme,
                   fill=theme["color"]["surface"], line=theme["color"]["border"])
        _part_text(sp, theme, "", "[ image: %s ]" % (s.get("image") or "missing"))


def _fit_statement_size(text, theme, width):
    """Largest size in [statement_min, statement] that keeps the sentence to three
    lines. At the floor it still warns — a statement that needs a fourth line is
    two sentences."""
    sz = theme["size"]
    hi, lo = int(sz["statement"]), int(sz.get("statement_min", sz["statement"]))
    for size in range(hi, lo - 1, -1):
        if _est_lines(text, size, width) <= 3:
            return size, False
    return lo, True


def _render_statement(slide, theme, g, s, i):
    """One sentence, alone. The deck's punctuation: a turn, a verdict, a stake in
    the ground. Never a slide that merely has little on it.

    Built on the "Statement" layout: the sentence sits in its TITLE placeholder
    (bottom-anchored onto the rule), the gloss in its BODY placeholder below the
    rule. The layout fixes both, so nothing here overrides geometry."""
    text = s.get("text") or s.get("title") or ""
    title_ph, sub_ph = None, None
    for ph in list(slide.placeholders):
        pt = ph.placeholder_format.type
        if pt in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
            title_ph = ph
        elif pt == PP_PLACEHOLDER.BODY:
            sub_ph = ph
        elif pt == PP_PLACEHOLDER.OBJECT:
            _drop_placeholder(ph)          # the layout's content slot: unused here
    if title_ph is None:
        return
    width = g["contentW"] * g["statementSlide"]["widthFrac"]
    size, overflow = _fit_statement_size(text, theme, width)
    if overflow:
        _warn("slide %d: statement needs >3 lines even at %dpt — it is two sentences; "
              "split it: %r" % (i, size, text[:24] + ("…" if len(text) > 24 else "")))
    tf = _prep_ph_tf(title_ph, anchor=MSO_ANCHOR.BOTTOM)
    set_simple(tf, text, theme, font="heading", size=size, bold=True, color="ink",
               align=PP_ALIGN.LEFT, line_spacing=1.2)
    if s.get("sub") and sub_ph is not None:
        tf2 = _prep_ph_tf(sub_ph, anchor=MSO_ANCHOR.TOP)
        set_simple(tf2, s["sub"], theme, font="body", size=theme["size"]["statement_sub"],
                   color="muted", align=PP_ALIGN.LEFT)
    else:
        _drop_placeholder(sub_ph)


# ---------------------------------------------------------------------------
# Tables and charts. Both exist so a deck that needs one does NOT have to fall
# back to hand-written python-pptx (which is how decks end up as free textboxes
# on blank slides). Both are inserted at the BODY PLACEHOLDER's geometry and
# adopt its placeholder marker, so they stay master-governed.
# ---------------------------------------------------------------------------
ROW_H = 0.42            # table row height (in): 16pt text with air above and below
PLAIN_TABLE_STYLE = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"   # "No Style, No Grid"
_LN_ORDER = ("a:lnL", "a:lnR", "a:lnT", "a:lnB", "a:lnTlToBr", "a:lnBlToTr")


def _cell_border(cell, edge, color, pt):
    """Draw one hairline edge on a table cell (python-pptx has no border API)."""
    tag = "a:" + edge
    tcPr = cell._tc.get_or_add_tcPr()
    for el in tcPr.findall(qn(tag)):
        tcPr.remove(el)
    ln = tcPr.makeelement(qn(tag), {"w": str(int(pt * 12700)), "cap": "flat",
                                    "cmpd": "sng", "algn": "ctr"})
    fill = ln.makeelement(qn("a:solidFill"), {})
    fill.append(ln.makeelement(qn("a:srgbClr"), {"val": color}))
    ln.append(fill)
    want = _LN_ORDER.index(tag)
    for child in list(tcPr):
        name = "a:" + child.tag.split("}")[-1]
        if name not in _LN_ORDER or _LN_ORDER.index(name) > want:
            child.addprevious(ln)
            return
    tcPr.append(ln)


def _table_rows(s):
    """Normalize the spec into (header list or None, [row, ...]) of plain strings."""
    header = s.get("columns") or s.get("header")
    header = [str(c) for c in header] if header else None
    rows = []
    for r in s.get("rows") or []:
        if isinstance(r, dict) and header:
            rows.append([str(r.get(c, "")) for c in header])
        elif isinstance(r, (list, tuple)):
            rows.append([str(c) for c in r])
        else:
            rows.append([str(r)])
    return header, rows


def _render_table(slide, theme, g, s, i):
    header, rows = _table_rows(s)
    if not header and not rows:
        _warn("slide %d: table has no columns and no rows — nothing to draw" % i)
        return
    ncols = max([len(header or [])] + [len(r) for r in rows] or [1]) or 1
    nrows = len(rows) + (1 if header else 0)
    if ncols > 6:
        _warn("slide %d: table has %d columns — 6 is the readable maximum, split it"
              % (i, ncols))
    _, bodies = _phs_by_role(slide)
    if not bodies:
        _warn("slide %d: layout has no body placeholder — table not drawn" % i)
        return
    ph = bodies[0]
    left, top, width = ph.left, ph.top, ph.width
    height = min(ph.height, Inches(max(ROW_H * nrows, 0.4)))
    if Emu(int(height)).inches > g["bodyH"] + 0.05:
        _warn("slide %d: table needs ~%.1f in but only %.1f in fits at readable sizes"
              " — split the table across slides" % (i, Emu(int(height)).inches, g["bodyH"]))
    frame = slide.shapes.add_table(nrows, ncols, left, top, width, height)
    _adopt_placeholder(ph, frame)
    tbl = frame.table

    widths = s.get("widths")
    if widths and len(widths) == ncols and sum(widths) > 0:
        total = float(sum(widths))
        for c, w in enumerate(widths):
            tbl.columns[c].width = Emu(int(width * (w / total)))

    tbl.first_row = bool(header)
    tbl.horz_banding = False
    tblPr = tbl._tbl.find(qn("a:tblPr"))
    if tblPr is not None:
        for el in tblPr.findall(qn("a:tableStyleId")):
            tblPr.remove(el)
        sid = tblPr.makeelement(qn("a:tableStyleId"), {})
        sid.text = PLAIN_TABLE_STYLE
        tblPr.append(sid)

    sz = theme["size"]
    body_rows = ([header] if header else []) + rows
    for r, data in enumerate(body_rows):
        is_head = bool(header) and r == 0
        tbl.rows[r].height = Emu(int(Inches(ROW_H)))
        for c in range(ncols):
            cell = tbl.cell(r, c)
            cell.fill.background()
            filled = is_head and _decor(theme, "table") == "fill"
            if filled:
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor.from_string(
                    theme["color"].get("table_fill", theme["color"]["decor"]))
            cell.margin_left = cell.margin_right = Inches(0.08)
            if c == 0 and _decor(theme, "table") != "fill":
                cell.margin_left = 0        # first column on the title's left edge
            cell.margin_top = cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            _no_bullet(p)
            run = p.add_run()
            run.text = data[c] if c < len(data) else ""
            _set_run_font(run, name=theme["font"]["heading" if is_head else "body"],
                          size=sz["table_header"] if is_head else sz["table"],
                          bold=is_head,
                          color=(theme["color"].get("table_ink", "FFFFFF") if filled
                                 else theme["color"]["ink"]))
            # header: ink rule under it; body rows: hairline separator
            _cell_border(cell, "lnB", theme["color"]["ink" if is_head else "rule"],
                         1.25 if is_head else 0.5)


_CHART_TYPES = {
    "column": "COLUMN_CLUSTERED", "bar": "BAR_CLUSTERED",
    "line": "LINE_MARKERS", "area": "AREA", "pie": "PIE", "doughnut": "DOUGHNUT",
}


def _chart_no_border(chart):
    """Drop the chart-area frame (the default box around the plot) and its fill."""
    try:
        cs = chart._chartSpace
        for el in cs.findall(qn("c:spPr")):
            cs.remove(el)
        spPr = cs.makeelement(qn("c:spPr"), {})
        spPr.append(spPr.makeelement(qn("a:noFill"), {}))
        ln = spPr.makeelement(qn("a:ln"), {})
        ln.append(ln.makeelement(qn("a:noFill"), {}))
        spPr.append(ln)
        txPr = cs.find(qn("c:txPr"))
        (txPr.addprevious(spPr) if txPr is not None else cs.append(spPr))
    except Exception:
        pass


def _series_colors(theme, style="focus"):
    """focus: the series that carries the message in accent, the rest in greys
    that recede (light to dark, so they never compete with each other).
    tonal: one hue at four lightnesses — right when the series are the SAME kind
    of thing and the comparison is between them, not against one of them."""
    pal = theme.get("series")
    if pal:
        return [str(c).lstrip("#") for c in pal]
    accent = theme["color"]["accent"]
    if str(style).lower() == "tonal":
        tones = SERIES_TONES if theme.get("mode") != "dark" else SERIES_TONES_DARK
        return [accent if t is None else _tone(accent, t) for t in tones]
    if theme.get("mode") == "dark":       # greys that recede on a dark ground
        return [accent, "5B6472", "78818F", "97A0AD", "B6BDC8"]
    return [accent, "B6BDC8", "8A93A1", "5B6472", "343B45"]


# A single-series bar with nothing highlighted: a mid grey, not the accent.
NEUTRAL_BAR = {"light": "8C8C8C", "dark": "8A9099"}


def _highlight(s, cats, series):
    """`highlight:` on a chart -> (style, {category indexes}, {series indexes}, [unknown]).

    A category or series name, a list of them, or {at: ..., style: fill | outline}."""
    h = s.get("highlight")
    if h is None or h == "":
        return "fill", set(), set(), []
    style = "fill"
    if isinstance(h, dict):
        style = str(h.get("style", "fill")).lower()
        h = h.get("at")
    names = [str(se.get("name", "")) for se in series]
    hc, hs, bad = set(), set(), []
    for v in (h if isinstance(h, list) else [h]):
        v = str(v)
        if v in cats:
            hc.add(cats.index(v))
        elif v in names:
            hs.add(names.index(v))
        else:
            bad.append(v)
    return style, hc, hs, bad


def _mark(fmt, theme, base, on, style):
    """One bar or slice: neutral, or the highlighted one (accent fill, or a heavy accent
    outline round the neutral fill)."""
    fmt.fill.solid()
    fmt.fill.fore_color.rgb = RGBColor.from_string(
        theme["color"]["accent"] if on and style != "outline" else base)
    if on and style == "outline":
        fmt.line.color.rgb = RGBColor.from_string(theme["color"]["accent"])
        fmt.line.width = Pt(3)
    else:
        fmt.line.fill.background()


def _render_chart(slide, theme, g, s, i):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION

    kind = str(s.get("chart", "column")).lower()
    if kind not in _CHART_TYPES:
        _warn("slide %d: unknown chart type %r — using 'column' "
              "(column/bar/line/area/pie/doughnut)" % (i, kind))
        kind = "column"
    cats = [str(c) for c in (s.get("categories") or [])]
    series = s.get("series") or []
    if isinstance(series, dict):          # {name: [values]} shorthand
        series = [{"name": k, "values": v} for k, v in series.items()]
    series = [se for se in series if se.get("values")]
    if not cats or not series:
        _warn("slide %d: chart needs `categories` and at least one `series` — skipped" % i)
        return
    _, bodies = _phs_by_role(slide)
    if not bodies:
        _warn("slide %d: layout has no body placeholder — chart not drawn" % i)
        return
    ph = bodies[0]

    data = CategoryChartData()
    data.categories = cats
    for se in series:
        vals = list(se.get("values") or [])
        vals += [None] * (len(cats) - len(vals))
        data.add_series(str(se.get("name", "")), vals[:len(cats)])

    frame = slide.shapes.add_chart(getattr(XL_CHART_TYPE, _CHART_TYPES[kind]),
                                   ph.left, ph.top, ph.width, ph.height, data)
    _adopt_placeholder(ph, frame)
    chart = frame.chart
    _chart_no_border(chart)
    chart.has_title = False     # the SLIDE title states the message; a chart title repeats it
    sz = theme["size"]
    chart.font.size = Pt(sz["chart_label"])
    chart.font.color.rgb = RGBColor.from_string(theme["color"]["muted"])
    chart.font.name = theme["font"]["body"]

    legend = s.get("legend")
    show_legend = (len(series) > 1) if legend is None else bool(legend)
    chart.has_legend = show_legend
    if show_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False

    pal = _series_colors(theme, s.get("series_style", theme.get("series_style", "focus")))
    style, hot_c, hot_s, unknown = _highlight(s, cats, series)
    if unknown:
        _warn("slide %d: chart highlight %s is not a category or a series"
              % (i, ", ".join(repr(u) for u in unknown)))
    quiet = NEUTRAL_BAR[theme.get("mode", "light")]
    greys = _series_colors(dict(theme, series=None), "focus")[1:]
    plot = chart.plots[0]
    plot.gap_width = 60
    if kind in ("pie", "doughnut"):
        plot.vary_by_categories = True
        pts = list(plot.series[0].points)
        for idx, pt in enumerate(pts):
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = RGBColor.from_string(pal[idx % len(pal)])
            if hot_c:
                _mark(pt.format, theme, greys[idx % len(greys)], idx in hot_c, style)
        chart.has_legend = True if legend is None else bool(legend)
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.RIGHT
            chart.legend.include_in_layout = False
    else:
        plot.vary_by_categories = False
        for idx, ser in enumerate(plot.series):
            base = pal[idx % len(pal)]
            if hot_s:
                base = theme["color"]["accent"] if idx in hot_s else greys[idx % len(greys)]
            elif len(series) == 1 and kind in ("column", "bar") and not theme.get("series"):
                base = quiet          # color appears only where something is pointed at
            color = RGBColor.from_string(base)
            if kind in ("line",):
                ser.format.line.color.rgb = color
                ser.format.line.width = Pt(2.25)
            else:
                ser.format.fill.solid()
                ser.format.fill.fore_color.rgb = color
                ser.format.line.fill.background()
                if kind in ("column", "bar"):
                    for k in sorted(hot_c):
                        if not hot_s or idx in hot_s:
                            _mark(ser.points[k].format, theme, base, True, style)
        try:                                   # quiet axes: no gridlines, hairline base
            va = chart.value_axis
            va.has_major_gridlines = bool(s.get("gridlines", False))
            if va.has_major_gridlines:
                va.major_gridlines.format.line.color.rgb = \
                    RGBColor.from_string(theme["color"]["muted"])
                va.major_gridlines.format.line.width = Pt(0.5)
            va.format.line.color.rgb = RGBColor.from_string(theme["color"]["muted"])
            ca = chart.category_axis
            ca.format.line.color.rgb = RGBColor.from_string(theme["color"]["muted"])
            ca.has_major_gridlines = False
            # negative values: keep category labels at the bottom, not on the zero line
            if any((v or 0) < 0 for ser in plot.series for v in ser.values):
                from pptx.enum.chart import XL_TICK_LABEL_POSITION
                ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
            # axis titles: what each axis measures, with its unit ("距離（km）")
            for axis, key in ((ca, "x_title"), (va, "y_title")):
                text = s.get(key)
                if not text:
                    continue
                axis.has_title = True
                tf = axis.axis_title.text_frame
                tf.text = str(text)
                run = tf.paragraphs[0].runs[0]
                run.font.size = Pt(sz["chart_label"])
                run.font.bold = False
                run.font.color.rgb = RGBColor.from_string(theme["color"]["ink"])
        except Exception:
            pass
    if s.get("data_labels"):
        plot.has_data_labels = True
        plot.data_labels.font.size = Pt(sz["chart_label"])
        plot.data_labels.font.color.rgb = RGBColor.from_string(theme["color"]["ink"])


def _presenter_lines(s, meta):
    """(presenter, affiliation, date) for a title slide: the slide's own fields,
    falling back to `meta`. `author` / `organization` are accepted as aliases."""
    meta = meta or {}
    def pick(*keys):
        for src in (s, meta):
            for k in keys:
                v = src.get(k)
                if v:
                    return str(v).strip()
        return ""
    return pick("presenter", "author"), pick("affiliation", "organization"), pick("date")


def _turned(theme, s, i):
    """The theme for a page that may ask for `invert`."""
    if not s.get("invert"):
        return theme
    if _decor(theme, "content") in ("ornate", "cyber"):
        _warn("slide %d: invert is ignored, this theme paints its own dark ground" % i)
        return theme
    return _inverted(theme)


def _render_presenter(ph, theme, s, meta):
    """Name (ink) / affiliation and date (muted) in the title layout's presenter
    placeholder. Dropped when the deck names nobody."""
    if ph is None:
        return
    who, org, when = _presenter_lines(s, meta)
    if not (who or org or when):
        _drop_placeholder(ph)
        return
    tf = _prep_ph_tf(ph, anchor=MSO_ANCHOR.TOP)
    sz = theme["size"]
    first = True
    for text, color, size in ((who, "ink", sz["body"]), (org, "muted", sz["body_sub"]),
                              (when, "muted", sz["body_sub"])):
        if not text:
            continue
        if first:
            set_simple(tf, text, theme, font="body", size=size, color=color,
                       align=_turn_align(theme))
            first = False
        else:
            p = _trailing_para(tf, text, theme, "body", size, color, space_before=2)
            p.alignment = _turn_align(theme)


def render_default(prs, theme, g, slides, meta=None):
    """Every slide is built on a STANDARD layout and its content is written into
    that layout's real placeholders — no free textboxes floated onto blank pages.
    (Peripheral footnotes — source line, page number — remain small annotations.)"""
    setup_layouts(prs, theme, g)
    _decorate_layouts(prs, theme, g)
    for i, s in enumerate(slides, start=1):
        _CUR_SLIDE[0] = "%d [%s]" % (i, s.get("id", "")) if s.get("id") else i
        t = s.get("type", "bullets")

        if t == "title":
            slide = prs.slides.add_slide(prs.slide_layouts[TITLE_LAYOUT])
            _set_bg(slide, theme)
            _hairline(slide, theme, g, g["ruleY"]["title"])
            title_ph, bodies = _phs_by_role(slide)
            _prep_ph_tf(title_ph, anchor=MSO_ANCHOR.BOTTOM)
            size, overflow = _fit_title_size(s.get("title", ""), theme, g, width=g["turnW"],
                                             hi=theme["size"]["title_slide"],
                                             lo=theme["size"]["title_slide_min"])
            if overflow:
                _warn("slide %d: deck title needs >2 lines even at %dpt — shorten it or move "
                      "the qualifier into `subtitle`" % (i, size))
            set_simple(title_ph.text_frame, s.get("title", ""), theme, font="heading",
                       size=size, bold=True, color="ink", line_spacing=1.1, align=_turn_align(theme))
            pres_ph = next((ph for ph in slide.placeholders
                            if ph.placeholder_format.idx == PRESENTER_IDX), None)
            bodies = [b for b in bodies if b.placeholder_format.idx != PRESENTER_IDX]
            if s.get("subtitle") and bodies:
                _prep_ph_tf(bodies[0])
                set_simple(bodies[0].text_frame, s["subtitle"], theme,
                           font="body", size=theme["size"]["subtitle"], color="muted",
                           align=_turn_align(theme))
            elif bodies:
                _drop_placeholder(bodies[0])
            _render_presenter(pres_ph, theme, s, meta)
            continue

        if t == "section":
            th = _turned(theme, s, i)
            slide = prs.slides.add_slide(prs.slide_layouts[SECTION_LAYOUT])
            _set_bg(slide, th)
            _hairline(slide, th, g, g["ruleY"]["section"])
            title_ph, bodies = _phs_by_role(slide)
            for b in bodies:
                _drop_placeholder(b)
            _prep_ph_tf(title_ph, anchor=MSO_ANCHOR.BOTTOM)
            set_simple(title_ph.text_frame, _section_label(s.get("number"), s.get("title")), th, font="heading",
                       size=th["size"]["section"], bold=True, color="ink", line_spacing=1.1,
                       align=_turn_align(theme))
            continue

        if t == "quote":
            # "Title Only" — the quote lives in that layout's TITLE placeholder, whose
            # geometry was set once in setup_layouts (no slide-level override).
            slide = prs.slides.add_slide(prs.slide_layouts[QUOTE_LAYOUT])
            _set_bg(slide, theme)
            quote_ph, _ = _phs_by_role(slide)
            if quote_ph is not None:
                # No hairline here: a quote is marked the way print marks it — set
                # in from the margin beside a vertical bar. The bar's height is
                # computed from the text, so it spans the words and no more.
                q = g["quoteSlide"]
                text = "“" + s.get("quote", "") + "”"
                sz = theme["size"]
                lines = _est_lines(text, sz["quote"], g["contentW"] - q["indent"])
                bar_h = lines * sz["quote"] * 1.25 / 72
                if s.get("attribution"):
                    bar_h += (10 + sz["quote_attr"] * 1.2) / 72
                bar_h = min(bar_h, q["h"])
                _part(slide, "quote-bar", g["marginX"], q["top"] + 0.04,
                      g["quoteBarW"], bar_h, theme, fill=theme["color"]["rule"])
                tf = _prep_ph_tf(quote_ph, anchor=MSO_ANCHOR.TOP)
                set_simple(tf, text, theme, font="heading",
                           size=sz["quote"], color="ink", line_spacing=1.25)
                if s.get("attribution"):
                    p = _trailing_para(tf, "— " + s["attribution"], theme, "body",
                                       sz["quote_attr"], "muted", space_before=10)
                    p.alignment = PP_ALIGN.LEFT
            continue

        if t in ("panels", "dashboard"):
            slide = prs.slides.add_slide(prs.slide_layouts[TWO_CONTENT_LAYOUT])
            _set_bg(slide, theme)
            _title(slide, theme, g, s.get("title", ""), i)
            lh = _lead_band(slide, theme, g, s, i)
            region = (g["marginX"], g["bodyTop"] + lh, g["contentW"], g["bodyH"] - lh)
            _render_panels(slide, theme, g, s, i, region=region)
            _source(slide, theme, g, s.get("source"))
            _page_number(slide, theme, g, i)
            continue

        if t == "two_col":
            slide = prs.slides.add_slide(prs.slide_layouts[TWO_CONTENT_LAYOUT])
            _set_bg(slide, theme)
            _title(slide, theme, g, s.get("title", ""), i)
            _, bodies = _phs_by_role(slide)
            _lead_band(slide, theme, g, s, i, bodies)
            gutter = 0.5
            col_w = (g["contentW"] - gutter) / 2
            for idx, key in enumerate(("left", "right")):
                if idx >= len(bodies):
                    break
                col = s.get(key) or {}
                _check_body_overflow(
                    _bullets_height(col.get("bullets"), theme, col_w, col.get("heading")), g, i)
                _fill_col(_prep_ph_tf(bodies[idx]), theme, col)
            _source(slide, theme, g, s.get("source"))
            _page_number(slide, theme, g, i)
            continue

        if t == "image":
            slide = prs.slides.add_slide(prs.slide_layouts[IMAGE_LAYOUT])
            _set_bg(slide, theme)
            _title(slide, theme, g, s.get("title", ""), i)
            _render_image(slide, theme, g, s, i)
            continue

        if t == "statement":
            th = _turned(theme, s, i)
            slide = prs.slides.add_slide(prs.slide_layouts[STATEMENT_LAYOUT])
            _set_bg(slide, th)
            _render_statement(slide, th, g, s, i)
            _page_number(slide, th, g, i)
            continue

        if t in ("cards", "steps", "matrix", "split", "lead", "figure", "decision"):
            slide = prs.slides.add_slide(prs.slide_layouts[CONTENT_LAYOUT])
            _set_bg(slide, theme)
            _title(slide, theme, g, s.get("title", ""), i)
            _lead_band(slide, theme, g, s, i)
            {"decision": _render_decision, "cards": _render_cards, "steps": _render_steps, "lead": _render_lead,
             "matrix": _render_matrix, "split": _render_split,
             "figure": _render_figure}[t](slide, theme, g, s, i)
            _source(slide, theme, g, s.get("source"))
            _page_number(slide, theme, g, i)
            continue

        if t == "big_number":
            slide = prs.slides.add_slide(prs.slide_layouts[CONTENT_LAYOUT])
            _set_bg(slide, theme)
            _title(slide, theme, g, s.get("title", ""), i)
            _, bodies = _phs_by_role(slide)
            if bodies:
                tf = _prep_ph_tf(bodies[0], anchor=MSO_ANCHOR.MIDDLE)
                set_simple(tf, str(s.get("number", "")), theme, font="number",
                           size=theme["size"]["big_number"], bold=True, color="accent",
                           align=PP_ALIGN.CENTER)
                if s.get("caption"):
                    p = _trailing_para(tf, s["caption"], theme, "body",
                                       theme["size"]["big_caption"], "ink")
                    p.alignment = PP_ALIGN.CENTER
            _source(slide, theme, g, s.get("source"))
            _page_number(slide, theme, g, i)
            continue

        if t in ("table", "chart"):
            slide = prs.slides.add_slide(prs.slide_layouts[CONTENT_LAYOUT])
            _set_bg(slide, theme)
            _title(slide, theme, g, s.get("title", ""), i)
            _lead_band(slide, theme, g, s, i)
            (_render_table if t == "table" else _render_chart)(slide, theme, g, s, i)
            _source(slide, theme, g, s.get("source"))
            _page_number(slide, theme, g, i)
            continue

        if t == "blank":
            slide = _blank_with_bg(prs, theme)
            _page_number(slide, theme, g, i)
            continue

        # bullets (default)
        slide = prs.slides.add_slide(prs.slide_layouts[CONTENT_LAYOUT])
        _set_bg(slide, theme)
        _title(slide, theme, g, s.get("title", ""), i)
        _, bodies = _phs_by_role(slide)
        _check_body_overflow(_bullets_height(s.get("bullets"), theme, g["contentW"],
                                             lead=s.get("lead")), g, i)
        if bodies:
            _fill_bullets(_prep_ph_tf(bodies[0]), theme, s.get("bullets"), lead=s.get("lead"))
        _source(slide, theme, g, s.get("source"))
        _page_number(slide, theme, g, i)


def _blank_with_bg(prs, theme):
    slide = prs.slides.add_slide(prs.slide_layouts[BLANK_LAYOUT])
    _set_bg(slide, theme)
    return slide


def _render_image(slide, theme, g, s, i):
    """Fit the picture inside the layout's PICTURE placeholder region (uncropped,
    aspect preserved) and write the caption into its BODY caption placeholder — the
    figure sits in the master's designated region, not free-floated on a blank slide."""
    pic_ph = _picture_ph(slide)
    _, bodies = _phs_by_role(slide)
    cap_ph = bodies[0] if bodies else None
    label, note = s.get("caption"), (s.get("note") or s.get("description"))
    img = _asset(s.get("image"))

    # The picture placeholder defines the (master-governed) image region. Read it,
    # then drop the empty placeholder so it never lingers behind the fitted picture.
    if pic_ph is not None:
        rx, ry = Emu(pic_ph.left).inches, Emu(pic_ph.top).inches
        rw, rh = Emu(pic_ph.width).inches, Emu(pic_ph.height).inches
    else:
        rx, ry, rw, rh = g["marginX"], g["bodyTop"], g["contentW"], g["bodyH"] * 0.7

    # No caption and no note: the caption region would stay empty, so give it to
    # the figure and drop the empty caption placeholder.
    if cap_ph is not None and not (label or note):
        rh = Emu(cap_ph.top + cap_ph.height).inches - ry
        _drop_placeholder(cap_ph)
        cap_ph = None

    if img and os.path.exists(img):
        _drop_placeholder(pic_ph)   # only once the real picture takes its region
        pic = slide.shapes.add_picture(img, Inches(rx), Inches(ry), height=Inches(rh))
        if pic.width > Inches(rw):                  # too wide: refit by width, keep aspect
            pic.height = int(pic.height * Inches(rw) / pic.width)
            pic.width = Inches(rw)
        pic.left = Inches(rx + (rw - Emu(pic.width).inches) / 2)
        pic.top = Inches(ry + (rh - Emu(pic.height).inches) / 2)
    else:
        _warn("slide %d: image not found (%r) — caption kept, image region left empty"
              % (i, img))
        marker = "[ image: %s ]" % (img or "missing")
        try:    # keep the marker INSIDE the picture placeholder, not floating over it
            tf = _prep_ph_tf(pic_ph, anchor=MSO_ANCHOR.MIDDLE)
        except Exception:
            tf = add_textbox(slide, rx, ry, rw, rh, anchor=MSO_ANCHOR.MIDDLE)
        set_simple(tf, marker, theme, font="body", size=16, color="muted",
                   align=PP_ALIGN.CENTER)

    if cap_ph is not None and (label or note):
        tf = _prep_ph_tf(cap_ph)
        first = True
        if label:
            p = tf.paragraphs[0]
            _no_bullet(p)
            run = p.add_run()
            run.text = label
            _set_run_font(run, name=theme["font"]["heading"], size=theme["size"]["caption"],
                          bold=True, color=theme["color"]["ink"])
            first = False
        if note:
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            _no_bullet(p)
            if not first:
                p.space_before = Pt(4)
            p.line_spacing = 1.15
            run = p.add_run()
            run.text = note
            _set_run_font(run, name=theme["font"]["body"], size=theme["size"]["caption_note"],
                          color=theme["color"]["muted"])
    _source(slide, theme, g, s.get("source"))
    _page_number(slide, theme, g, i)


# ---------------------------------------------------------------------------
# TEMPLATE-FILL MODE — open a real template, fill its placeholders.
# ---------------------------------------------------------------------------
def _ph_type_name(ph):
    try:
        return str(ph.placeholder_format.type).split(".")[-1].split(" ")[0]
    except Exception:
        return "?"


# Layout-name words per role, English and Japanese (the stock Office names in
# both languages, plus the names corporate templates commonly use for the
# one-message page). Matching is substring, case-insensitive, first layout wins.
# inspect_template.py reads the same table so `--map` and the auto-pick agree.
LAYOUT_WORDS = {
    "title": ("title slide", "タイトル スライド", "タイトルスライド", "表紙"),
    "content": ("title and content", "content", "タイトルとコンテンツ", "コンテンツ", "本文"),
    "section": ("section", "セクション", "中扉", "章扉", "扉"),
    "two_col": ("two content", "comparison", "two-col", "2 content",
                "2 つのコンテンツ", "２つのコンテンツ", "2つのコンテンツ", "比較"),
    "statement": ("title only", "statement", "message", "タイトルのみ",
                  "メッセージ", "キーメッセージ", "主張"),
    "image": ("picture", "image", "caption", "図", "画像", "写真"),
    "split": ("figure and text", "picture and text", "図と説明", "図と本文"),
    "blank": ("blank", "白紙"),
    # The dark variant of a turn page: `invert: true` on a section / statement
    # picks the layout that carries BOTH these words and the type's own.
    "invert": ("invert", "dark", "濃色", "反転", "ダーク"),
}

# Annotation placeholders a template may offer, recognised by the NAME the
# template's author gave the placeholder on the layout. They are how the small
# print of a slide — the source line, the running section label, the section
# number — becomes master-governed instead of a textbox per slide: move the
# placeholder on the layout and every slide follows.
ANNOT_WORDS = {
    "source": ("source", "出典"),
    "eyebrow": ("eyebrow", "section label", "セクション名", "章名"),
    "number": ("section number", "章番号", "セクション番号"),
}


def _annot_idx_by_role(layout):
    """{role: placeholder idx} for the layout's annotation placeholders."""
    out = {}
    for ph in layout.placeholders:
        nm = (ph.name or "").lower()
        for role, words in ANNOT_WORDS.items():
            if role not in out and any(w in nm for w in words):
                out[role] = ph.placeholder_format.idx
    return out


def _layout_index_by_role(prs):
    """Heuristic: pick a sensible layout index per slide type from layout names
    and placeholder types. Used when the spec/map does not pin layouts."""
    layouts = list(prs.slide_layouts)

    def find(pred, default=0):
        for i, lo in enumerate(layouts):
            if pred(lo):
                return i
        return default

    def has_types(lo, types):
        present = {ph.placeholder_format.type for ph in lo.placeholders}
        return any(t in present for t in types)

    def name_match(lo, *words):
        nm = (lo.name or "").lower()
        if any(w in nm for w in LAYOUT_WORDS["invert"]):
            return False            # the dark variant is opt-in (`invert: true`)
        return any(w in nm for w in words)

    # A layout NAMED as the content layout wins; only when no name matches do we
    # fall back to "the first layout with a body" — which, taken first, would land
    # on a title slide that merely has a presenter block.
    content = find(lambda lo: name_match(lo, *LAYOUT_WORDS["content"]), -1)
    if content < 0:
        content = find(lambda lo: has_types(lo, (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)), 1)
    # image: a layout with a real PICTURE placeholder wins over any "...caption" name.
    img = find(lambda lo: has_types(lo, (PP_PLACEHOLDER.PICTURE,)), -1)
    if img < 0:
        img = find(lambda lo: name_match(lo, *LAYOUT_WORDS["image"]), content)
    return {
        "title": find(lambda lo: name_match(lo, *LAYOUT_WORDS["title"])
                      or has_types(lo, (PP_PLACEHOLDER.SUBTITLE,)), 0),
        "section": find(lambda lo: name_match(lo, *LAYOUT_WORDS["section"]), content),
        "two_col": find(lambda lo: name_match(lo, *LAYOUT_WORDS["two_col"]), content),
        "bullets": content, "big_number": content, "quote": content,
        "table": content, "chart": content,
        # Composed archetypes are drawn into the body placeholder's region, so
        # they want the same layout a bullets slide would use.
        "cards": content, "steps": content, "matrix": content,
        "lead": content, "figure": content, "decision": content,
        "panels": find(lambda lo: name_match(lo, *LAYOUT_WORDS["two_col"]), content),
        "dashboard": find(lambda lo: name_match(lo, *LAYOUT_WORDS["two_col"]), content),
        # A split wants the template's figure-and-text layout when it has one
        # (a PICTURE placeholder beside a body): then the figure lands in a real
        # placeholder and the 38/62 is the LAYOUT's, not drawn per slide.
        "split": find(lambda lo: name_match(lo, *LAYOUT_WORDS["split"])
                      and has_types(lo, (PP_PLACEHOLDER.PICTURE,))
                      and has_types(lo, (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)), content),
        # A statement is one sentence alone: the template's message / title-only
        # layout if it has one, else the section divider, else content.
        "statement": find(lambda lo: name_match(lo, *LAYOUT_WORDS["statement"]),
                          find(lambda lo: name_match(lo, *LAYOUT_WORDS["section"]), content)),
        "image": img,
        "blank": find(lambda lo: name_match(lo, *LAYOUT_WORDS["blank"]), content),
    }


def _placeholders_by_role(slide, skip_idx=()):
    """Group a slide's placeholders into title / body[] / subtitle / picture by type.
    `skip_idx`: annotation placeholders (source / eyebrow / number) — they are
    BODY-typed too, and must never be mistaken for the slide's content slot."""
    roles = {"title": None, "subtitle": None, "body": [], "picture": None}
    for ph in slide.placeholders:
        if ph.placeholder_format.idx in skip_idx:
            continue
        t = ph.placeholder_format.type
        if t in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
            roles["title"] = ph
        elif t == PP_PLACEHOLDER.SUBTITLE:
            roles["subtitle"] = ph
        elif t in (PP_PLACEHOLDER.PICTURE, PP_PLACEHOLDER.OBJECT) and roles["picture"] is None \
                and t == PP_PLACEHOLDER.PICTURE:
            roles["picture"] = ph
        elif t in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE):
            roles["body"].append(ph)
    # body keeps left-to-right reading order
    roles["body"].sort(key=lambda p: (p.top or 0, p.left or 0))
    return roles


def _ph_by_idx(slide, idx):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def _set_ph_text(ph, text):
    """Write plain text into a placeholder, preserving its template formatting."""
    if ph is None or text is None:
        return
    ph.text_frame.text = str(text)


def _append_ph_lines(ph, lines):
    """Add plain paragraphs to a placeholder (after whatever it already holds)."""
    tf = ph.text_frame
    for line in lines:
        p = tf.paragraphs[0] if not tf.text.strip() and len(tf.paragraphs) == 1 else tf.add_paragraph()
        p.text = line


_EMPH_RGB = None   # accent for `**…**` in template-mode bullets; set per build


def _set_ph_bullets(ph, items, lead=None):
    """Write multi-level bullets into a placeholder; the template styles them.
    `lead` goes first as a bold, unbulleted level-0 paragraph."""
    if ph is None:
        return
    tf = ph.text_frame
    tf.clear()
    norm = _normalize_bullets(items)
    if not norm and not lead:
        return
    first = True
    if lead:
        p = tf.paragraphs[0]
        p.text = str(lead)
        p.level = 0
        _no_bullet(p)
        p.space_after = Pt(10)
        for r in p.runs:
            r.font.bold = True
        first = False
    for it in norm:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.level = min(it["level"], 8)
        if "**" not in it["text"]:
            p.text = it["text"]
            continue
        # `**…**` marks the key phrase: bold, in the accent, the rest as the template styles it
        for seg, emph in _rich_runs(it["text"]):
            r = p.add_run()
            r.text = seg
            if emph:
                r.font.bold = True
                if _EMPH_RGB:
                    r.font.color.rgb = RGBColor.from_string(_EMPH_RGB)


def _tpl_need(ph, idx, layout_name, role, content):
    """Template mode must never drop content silently: warn when the chosen layout
    has no placeholder for a role the spec actually filled."""
    if ph is None and content not in (None, "", [], {}):
        _warn("slide %d: layout %r has no %s placeholder — that content was NOT written."
              " Pin a layout with `layout:` or map the role in --map." % (idx, layout_name, role))
    return ph


def _fit_picture(ph, img):
    """Put `img` into a PICTURE placeholder WHOLE. `insert_picture` crops to fill
    the box, which is right for a photograph and wrong for a diagram — a cropped
    figure has lost labels. Undo the crop and scale the picture to fit inside the
    placeholder's box, centred; the box itself stays the layout's."""
    bx, by, bw, bh = ph.left, ph.top, ph.width, ph.height
    pic = ph.insert_picture(img)
    pic.crop_left = pic.crop_right = pic.crop_top = pic.crop_bottom = 0
    iw, ih = pic.image.size
    k = min(bw / float(iw), bh / float(ih))
    w, h = int(iw * k), int(ih * k)
    pic.left, pic.top = int(bx + (bw - w) / 2), int(by + (bh - h) / 2)
    pic.width, pic.height = w, h
    return pic


_TABLE_STYLES_REL = ("http://schemas.openxmlformats.org/officeDocument/"
                     "2006/relationships/tableStyles")


def _default_table_style_id(prs):
    """The template's DEFAULT table style (`<a:tblStyleLst def="{GUID}">`).
    python-pptx stamps every new table with Office's 'Medium Style 2 - Accent 1';
    a template that declares its own default should get its own."""
    try:
        part = prs.part.part_related_by(_TABLE_STYLES_REL)
        m = re.search(r'<a:tblStyleLst[^>]*\bdef="(\{[0-9A-Fa-f-]+\})"',
                      part.blob.decode("utf-8", "ignore"))
        return m.group(1) if m else None
    except Exception:
        return None


def _render_table_template(slide, s, i, layout_name, roles=None, style_id=None):
    """Table in template mode: the template's own table style and theme fonts."""
    header, rows = _table_rows(s)
    if not header and not rows:
        return
    ncols = max([len(header or [])] + [len(r) for r in rows] or [1]) or 1
    nrows = len(rows) + (1 if header else 0)
    roles = roles or _placeholders_by_role(slide)
    ph = roles["body"][0] if roles["body"] else None
    if _tpl_need(ph, i, layout_name, "body (for the table)", rows or header) is None:
        return
    total_w = ph.width
    frame = slide.shapes.add_table(nrows, ncols, ph.left, ph.top, total_w,
                                   min(ph.height, Emu(int(Inches(max(ROW_H * nrows, 0.4))))))
    _adopt_placeholder(ph, frame)
    tbl = frame.table
    tbl.first_row = bool(header)
    if style_id:
        sid = tbl._tbl.tblPr.find(qn("a:tableStyleId"))
        if sid is not None:
            sid.text = style_id
    # `widths`: relative column widths, as in default mode.
    ws = s.get("widths")
    if isinstance(ws, (list, tuple)) and len(ws) == ncols and all(
            isinstance(x, (int, float)) and x > 0 for x in ws):
        tot = float(sum(ws))
        for c, x in enumerate(ws):
            tbl.columns[c].width = int(total_w * x / tot)
    # `font_size` (pt, optional): the template's table style sets no size, so cells fall back
    # to the theme's 18 pt; a dense table can ask for a smaller, uniform size.
    fsz = s.get("font_size")
    for r, data in enumerate(([header] if header else []) + rows):
        if fsz:
            tbl.rows[r].height = Emu(int(Inches(0.3)))
        for c in range(ncols):
            tf = tbl.cell(r, c).text_frame
            tf.text = data[c] if c < len(data) else ""
            if fsz:
                for p in tf.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(float(fsz))


def _render_chart_template(slide, s, i, layout_name):
    """Chart in template mode: colors come from the template's theme."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION

    kind = str(s.get("chart", "column")).lower()
    kind = kind if kind in _CHART_TYPES else "column"
    cats = [str(c) for c in (s.get("categories") or [])]
    series = s.get("series") or []
    if isinstance(series, dict):
        series = [{"name": k, "values": v} for k, v in series.items()]
    series = [se for se in series if se.get("values")]
    if not cats or not series:
        _warn("slide %d: chart needs `categories` and at least one `series` — skipped" % i)
        return
    roles = _placeholders_by_role(slide)
    ph = roles["body"][0] if roles["body"] else None
    if _tpl_need(ph, i, layout_name, "body (for the chart)", series) is None:
        return
    data = CategoryChartData()
    data.categories = cats
    for se in series:
        vals = list(se.get("values") or [])
        vals += [None] * (len(cats) - len(vals))
        data.add_series(str(se.get("name", "")), vals[:len(cats)])
    frame = slide.shapes.add_chart(getattr(XL_CHART_TYPE, _CHART_TYPES[kind]),
                                   ph.left, ph.top, ph.width, ph.height, data)
    _adopt_placeholder(ph, frame)
    chart = frame.chart
    chart.has_title = False
    show = (len(series) > 1) if s.get("legend") is None else bool(s.get("legend"))
    chart.has_legend = show
    if show:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False


_THEME_REL = ("http://schemas.openxmlformats.org/officeDocument/"
              "2006/relationships/theme")


def _theme_of_template(prs, theme_path=DEFAULT_THEME):
    """Composed parts need colors, sizes and shape tokens, and in template-fill
    mode there is no theme JSON in play. Take the template's OWN accent and fonts
    where they can be read, and fall back to the readable defaults for the rest —
    so a card drawn into a corporate deck still looks like that deck."""
    theme = _apply_size_defaults(load_theme(theme_path))
    try:
        part = prs.slide_masters[0].part.part_related_by(_THEME_REL)
        xml = part.blob.decode("utf-8", "ignore")
    except Exception:
        return theme
    m = re.search(r'<a:accent1>.*?val="([0-9A-Fa-f]{6})"', xml, re.S)
    if m:
        theme["color"]["accent"] = m.group(1).upper()
    for tag, key in (("majorFont", "heading"), ("minorFont", "body")):
        f = re.search(r'<a:%s>\s*<a:latin typeface="([^"]+)"' % tag, xml)
        if f and f.group(1):
            theme["font"][key] = f.group(1)
    theme["font"].setdefault("number", theme["font"]["heading"])
    return theme


def _line_breaks(prs):
    """A newline typed inside a spec string (e.g. a diagram label) would be written
    as a raw LF inside <a:t>, which PowerPoint does not show as a break. Split such
    runs and put a real line break (<a:br/>) between the pieces, keeping the run's
    formatting."""
    import copy
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for slide in prs.slides:
        for r in list(slide.shapes._spTree.iter(A + "r")):
            t = r.find(A + "t")
            if t is None or not t.text or "\n" not in t.text:
                continue
            parts = t.text.split("\n")
            rpr = r.find(A + "rPr")
            t.text = parts[0]
            anchor = r
            for part in parts[1:]:
                br = r.makeelement(A + "br", {})
                if rpr is not None:
                    br.append(copy.deepcopy(rpr))
                anchor.addnext(br)
                nr = copy.deepcopy(r)
                nr.find(A + "t").text = part
                br.addnext(nr)
                anchor = nr


def render_template(prs, spec, map_cfg):
    slides = spec.get("slides") or []
    role_layout = _layout_index_by_role(prs)
    chosen = []
    del _WARNINGS[:]
    # Composed archetypes are drawn, not filled, so they need tokens even here.
    part_theme = _theme_of_template(prs)
    # meta.size still tunes the drawn parts (labels, figure text) in template mode;
    # colors and fonts stay the template's.
    for k, v in (((spec.get("meta") or {}).get("size")) or {}).items():
        if isinstance(v, (int, float)):
            part_theme["size"][k] = v
    # meta.shape too (unit, radius, line, fill): the parts are drawn here as well.
    for k, v in (((spec.get("meta") or {}).get("shape")) or {}).items():
        if isinstance(v, (int, float)):
            part_theme["shape"][k] = v
    # The neutrals were derived before the template's accent was read; derive them
    # again from the accent in use (meta.accent picks one when the template's
    # accent1 is too dark to tint, e.g. a near-black brand navy).
    meta_accent = (spec.get("meta") or {}).get("accent")
    if meta_accent:
        part_theme["color"]["accent"] = str(meta_accent).lstrip("#").upper()
    for key in ("surface", "surface_hi", "border", "invert_bg", "invert_ink", "invert_muted"):
        part_theme["color"][key] = "auto"
    _resolve_colors(part_theme)
    global _EMPH_RGB
    _EMPH_RGB = part_theme["color"]["accent"]
    part_theme["aspect"] = ("4:3" if (prs.slide_height or 0) /
                            max(1, prs.slide_width or 1) > 0.7 else "16:9")
    part_g = make_grid(part_theme)
    table_style = _default_table_style_id(prs)
    nest = bool((spec.get("meta") or {}).get("nest_under_heading"))
    section_label = None

    for i, s in enumerate(slides, start=1):
        _CUR_SLIDE[0] = "%d [%s]" % (i, s.get("id", "")) if s.get("id") else i
        t = s.get("type", "bullets")
        m = (map_cfg or {}).get(t, {})
        # layout: explicit per-slide > map > heuristic
        li = s.get("layout", m.get("layout", role_layout.get(t, 0)))
        layout = _resolve_layout(prs, li)
        if s.get("invert") and "layout" not in s and "layout" not in m:
            layout = _invert_layout(prs, t) or layout
        slide = prs.slides.add_slide(layout)
        annot = _annot_idx_by_role(layout)
        roles = _placeholders_by_role(slide, set(annot.values()))
        chosen.append((t, layout.name))

        def pick(role, default_ph):
            if role in m:  # explicit placeholder idx from the map wins
                return _ph_by_idx(slide, m[role])
            return default_ph

        def annot_ph(role):
            if role in m:
                return _ph_by_idx(slide, m[role])
            return _ph_by_idx(slide, annot[role]) if role in annot else None

        # The running section label, in the layout's own placeholder.
        if t == "section":
            num, ttl = s.get("number"), (s.get("title") or "").strip()
            section_label = ("%s  %s" % (num, ttl)).strip() if num is not None else ttl
        eb = annot_ph("eyebrow")
        if eb is not None:
            if t in CONTENT_FAMILY and section_label:
                _set_ph_text(eb, section_label)
            else:
                _drop_placeholder(eb)
        nb = annot_ph("number")
        if nb is not None:
            if t == "section" and s.get("number") is not None:
                _set_ph_text(nb, s.get("number"))
            else:
                _drop_placeholder(nb)

        title_text = s.get("title")
        if t == "quote":
            title_text = None  # quote has no title field
        elif t == "statement":
            title_text = s.get("text") or s.get("title")
        _set_ph_text(_tpl_need(pick("title", roles["title"]), i, layout.name,
                               "title", title_text), title_text)
        if t == "quote":
            _drop_placeholder(roles["title"])   # no title text — don't leave it empty

        if t == "title" and s.get("tagline"):
            # `tagline` (optional): a smaller line kept right under the title, in the title
            # placeholder itself, for templates whose subtitle box sits far below the title.
            tph = pick("title", roles["title"])
            if tph is not None:
                p = tph.text_frame.add_paragraph()
                p.space_before = Pt(float(s.get("tagline_gap", 10)))
                r = p.add_run()
                r.text = str(s["tagline"])
                r.font.size = Pt(float(s.get("tagline_size", 22)))
                r.font.bold = False
        if t == "title":
            sub_ph = _tpl_need(pick("subtitle", roles["subtitle"]
                                    or (roles["body"][0] if roles["body"] else None)),
                               i, layout.name, "subtitle", s.get("subtitle"))
            _set_ph_text(sub_ph, s.get("subtitle"))
            # Presenter / affiliation / date: a second body placeholder if the
            # template's title layout has one, else lines under the subtitle.
            lines = [x for x in _presenter_lines(s, spec.get("meta")) if x]
            if lines:
                others = [b for b in roles["body"] if sub_ph is None or b.shape_id != sub_ph.shape_id]
                target = others[0] if others else sub_ph
                if target is not None:
                    _append_ph_lines(target, lines)
                else:
                    _warn("slide %d: layout %r has no placeholder for the presenter block"
                          % (i, layout.name))
        elif t == "section":
            pass  # title placeholder already filled
        elif t == "table":
            _lead_band(slide, part_theme, part_g, s, i, roles["body"])
            tk_box = _takeaway_room(part_theme, s, roles["body"])
            _render_table_template(slide, s, i, layout.name, roles, table_style)
            _takeaway_band(slide, part_theme, s, tk_box)
        elif t == "chart":
            _lead_band(slide, part_theme, part_g, s, i, roles["body"])
            _render_chart_template(slide, s, i, layout.name)
        elif t == "two_col":
            bodies = roles["body"]
            _lead_band(slide, part_theme, part_g, s, i, bodies)
            _takeaway_band(slide, part_theme, s, _takeaway_room(part_theme, s, bodies))
            left = _tpl_need(pick("left", bodies[0] if len(bodies) > 0 else None),
                             i, layout.name, "body", s.get("left"))
            right = pick("right", bodies[1] if len(bodies) > 1 else None)
            _fill_col_placeholder(left, s.get("left") or {}, nest)
            if right is not None:
                _fill_col_placeholder(right, s.get("right") or {}, nest)
            elif left is not None:  # no second body: merge into one
                _append_col_placeholder(left, s.get("right") or {})
        elif t == "big_number":
            body = _tpl_need(pick("body", roles["body"][0] if roles["body"] else None),
                             i, layout.name, "body", s.get("number"))
            parts = [str(s.get("number", ""))]
            if s.get("caption"):
                parts.append(s["caption"])
            _set_ph_bullets(body, parts)
        elif t == "quote":
            body = _tpl_need(pick("body", roles["body"][0] if roles["body"] else None),
                             i, layout.name, "body", s.get("quote"))
            lines = ["“" + s.get("quote", "") + "”"]
            if s.get("attribution"):
                lines.append("— " + s["attribution"])
            _set_ph_bullets(body, lines)
        elif t == "image":
            pic = pick("image", roles["picture"])
            img = _asset(s.get("image"))
            if pic is not None and img and os.path.exists(img):
                try:
                    if str(s.get("fit", "cover")).lower() == "contain":
                        _fit_picture(pic, img)
                    else:
                        pic.insert_picture(img)
                except Exception:
                    slide.shapes.add_picture(img, pic.left, pic.top, height=pic.height)
            elif img and os.path.exists(img):
                _warn("slide %d: layout %r has no picture placeholder — the image was placed"
                      " free-floating. Pin a layout with a PICTURE placeholder via `layout:`."
                      % (i, layout.name))
                slide.shapes.add_picture(img, Inches(1), Inches(1.5))
            _set_ph_text(pick("caption", None), s.get("caption"))
        elif t == "statement":
            if s.get("sub"):
                _set_ph_text(pick("subtitle", roles["subtitle"]
                                  or (roles["body"][0] if roles["body"] else None)),
                             s["sub"])
        elif t == "split" and s.get("image") and roles["picture"] is not None and roles["body"]:
            # The template has a figure-and-text layout: the figure goes into its
            # PICTURE placeholder (whole, never cropped) and the reading into its
            # body placeholder as plain levels — heading at level 0, bullets one
            # level down — so the LAYOUT owns the proportions and the type.
            # Level 0 is the layout's HEADING style, so the bullets sit at level 1
            # whether or not this slide has a heading.
            items = [{"text": s["heading"], "level": 0}] if s.get("heading") else []
            items += [{"text": b["text"], "level": b["level"] + 1}
                      for b in _normalize_bullets(s.get("bullets"))]
            _set_ph_bullets(roles["body"][0], items)
            img = _asset(s.get("image"))
            if img and os.path.exists(img):
                try:
                    _fit_picture(roles["picture"], img)
                except Exception:
                    slide.shapes.add_picture(img, roles["picture"].left, roles["picture"].top,
                                             height=roles["picture"].height)
            else:
                _warn("slide %d: image not found (%r) — the figure half is empty"
                      % (i, s.get("image")))
        elif t in ("panels", "dashboard"):
            # Default-mode composition drawn into the union of the template's
            # body placeholders, so the template still decides the region.
            bodies = roles["body"]
            lh = _lead_band(slide, part_theme, part_g, s, i, bodies)
            if bodies:
                x = min(Emu(b.left).inches for b in bodies)
                y = min(Emu(b.top).inches for b in bodies)
                w = max(Emu(b.left + b.width).inches for b in bodies) - x
                h = max(Emu(b.top + b.height).inches for b in bodies) - y
                region = (x, y, w, h)
            else:
                region = (part_g["marginX"], part_g["bodyTop"] + lh, part_g["contentW"],
                          part_g["bodyH"] - lh)
            _render_panels(slide, part_theme, part_g, s, i, region=region)
        elif t in ("cards", "steps", "matrix", "split", "lead", "figure", "decision"):
            # The template decides WHERE (its body placeholder's region); the
            # archetype decides WHAT gets drawn there.
            _lead_band(slide, part_theme, part_g, s, i, roles["body"])
            tk_box = _takeaway_room(part_theme, s, roles["body"]) if t in ("cards", "steps") else None
            {"cards": _render_cards, "steps": _render_steps, "lead": _render_lead,
             "matrix": _render_matrix, "split": _render_split,
             "figure": _render_figure, "decision": _render_decision}[t](
                slide, part_theme, part_g, s, i)
            _takeaway_band(slide, part_theme, s, tk_box)
        elif t == "blank":
            pass
        else:  # bullets
            _set_ph_bullets(_tpl_need(pick("body", roles["body"][0] if roles["body"] else None),
                                      i, layout.name, "body", s.get("bullets")),
                            s.get("bullets"), lead=s.get("lead"))

        # The source line: every slide type may carry one. It goes into the
        # layout's source placeholder (named so on the layout, or mapped); a
        # source the layout has no place for is reported, never dropped quietly.
        src = annot_ph("source")
        if s.get("source"):
            if src is not None:
                _set_ph_text(src, s.get("source"))
            else:
                _warn("slide %d: layout %r has no source placeholder — the source line was"
                      " NOT written. Name a placeholder 'Source' on the layout or map the"
                      " `source` role in --map." % (i, layout.name))
        elif src is not None:
            _drop_placeholder(src)

    return chosen


def _fill_col_placeholder(ph, col, nest=False):
    """Heading + bullets into one placeholder. `nest`: put the bullets one level
    below the heading, so the template can style a heading (level 0) and its
    bullets (level 1) differently. Off by default — existing templates were
    filled with both at level 0."""
    if ph is None:
        return
    items = []
    bullets = _normalize_bullets(col.get("bullets"))
    if col.get("heading"):
        items.append({"text": col["heading"], "level": 0})
        if nest:
            bullets = [{"text": b["text"], "level": b["level"] + 1} for b in bullets]
    items += bullets
    _set_ph_bullets(ph, items)


def _append_col_placeholder(ph, col):
    if ph is None or not (col.get("heading") or col.get("bullets")):
        return
    tf = ph.text_frame
    if col.get("heading"):
        tf.add_paragraph().text = col["heading"]
    for it in _normalize_bullets(col.get("bullets")):
        p = tf.add_paragraph()
        p.text = it["text"]
        p.level = min(it["level"], 8)


def _invert_layout(prs, slide_type):
    """The template's dark variant for this turn page, if it ships one. The dark
    page is then a LAYOUT (background, colors and all), not a per-slide repaint."""
    words = LAYOUT_WORDS.get(slide_type)
    if not words:
        return None
    for lo in prs.slide_layouts:
        nm = (lo.name or "").lower()
        if any(w in nm for w in LAYOUT_WORDS["invert"]) and any(w in nm for w in words):
            return lo
    return None


def _resolve_layout(prs, ref):
    layouts = list(prs.slide_layouts)
    if isinstance(ref, int):
        return layouts[ref] if 0 <= ref < len(layouts) else layouts[0]
    if isinstance(ref, str):
        for lo in layouts:
            if (lo.name or "").lower() == ref.lower():
                return lo
        for lo in layouts:
            if ref.lower() in (lo.name or "").lower():
                return lo
    return layouts[0]


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def build(spec, out, theme_path=DEFAULT_THEME, template=None, map_path=None, base_dir=None):
    global _BASE_DIR
    _BASE_DIR = base_dir
    slides = spec.get("slides") or []
    if template:
        prs = Presentation(template)
        map_cfg = None
        if map_path:
            with open(map_path, encoding="utf-8") as f:
                map_cfg = json.load(f)
        chosen = render_template(prs, spec, map_cfg)
        meta = spec.get("meta") or {}
        furniture = {"footer": meta.get("footer"), "pageNumbers": bool(meta.get("page_numbers"))}
        _apply_footer(prs, furniture, slides)
        if furniture["pageNumbers"]:
            for n, (slide, s) in enumerate(zip(_built_slides(prs, slides), slides), start=1):
                if (s or {}).get("type") == "title":
                    continue                # the cover carries no page number
                _page_number(slide, furniture, None, n)
        _apply_notes(prs, slides)
        _line_breaks(prs)
        prs.save(out)
        print("wrote %s  (template-fill: %s)" % (out, os.path.basename(template)))
        for t, name in chosen:
            print("  %-11s -> layout %r" % (t, name))
        if _WARNINGS:
            print("  %d template warning(s) above — content may be missing from the deck."
                  % len(_WARNINGS))
    else:
        meta = spec.get("meta")
        theme = _apply_size_defaults(apply_meta(load_theme(theme_path), meta), meta)
        g = make_grid(theme)
        prs = Presentation()
        prs.slide_width = Inches(g["pageW"])
        prs.slide_height = Inches(g["pageH"])
        del _WARNINGS[:]
        render_default(prs, theme, g, slides, spec.get("meta"))
        _apply_eyebrows(prs, theme, g, slides)
        _apply_footer(prs, theme, slides)
        _apply_notes(prs, slides)
        _line_breaks(prs)
        prs.save(out)
        print("wrote %s  (default theme: %s)" % (out, theme.get("name", "?")))
        if _WARNINGS:
            print("  %d layout warning(s) above — consider splitting/shortening those slides."
                  % len(_WARNINGS))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Clean white-based .pptx generator (python-pptx).")
    ap.add_argument("spec", help="deck spec (.yaml/.yml/.json)")
    ap.add_argument("-o", "--out", required=True, help="output .pptx path")
    ap.add_argument("--theme", default=DEFAULT_THEME, help="theme JSON (default-mode only)")
    ap.add_argument("--template", help="open a real .pptx/.potx and fill its placeholders")
    ap.add_argument("--map", dest="map_path", help="role->placeholder map JSON (template mode)")
    a = ap.parse_args(argv)
    build(load_spec(a.spec), a.out, a.theme, a.template, a.map_path,
          base_dir=os.path.dirname(os.path.abspath(a.spec)))


if __name__ == "__main__":
    main()
