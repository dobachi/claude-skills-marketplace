"""Turn a workbook (.xlsx/.xlsm, or .csv/.tsv) into one HTML page that looks like the spreadsheet.

Used by preview_hub.py; not a command. Standard library only.

  read_xlsx(path) / read_csv(path)   -> Book
  render(book, title, out, ...)      -> (html, cells)   cells = {"Sheet/B3": [shown text, formula]}

Kept: number formats, fonts, fills, borders, gridlines, alignment, merged cells, column widths, row
heights, frozen panes, table styles (approximate), pictures, cell notes, formulas (in the formula bar).
Not kept, and said on the page: macros, data bars and icon sets; charts (a box marks the place) and the
colours of conditional formatting, unless Excel supplies them (Book.add_charts, Book.add_colours).
Hidden sheets, rows and columns are left out of the page and counted on it.
"""
import colorsys, csv, datetime, html, io, os, posixpath, re, zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, ROUND_HALF_UP

MAX_ROWS, MAX_COLS, MAX_CELLS = 2000, 200, 100000
JA = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


class BadBook(Exception):
    pass


class Cell:
    __slots__ = ("text", "num", "xf", "f", "rich", "color", "missing", "fill", "bold")

    def __init__(self, text="", num=False, xf=0, f="", rich="", color="", missing=False):
        self.text, self.num, self.xf, self.f = text, num, xf, f
        self.rich, self.color, self.missing = rich, color, missing
        self.fill, self.bold = "", None  # what conditional formatting makes of the cell


class Sheet:
    def __init__(self, name):
        self.name, self.cells, self.merges, self.widths, self.heights = name, {}, [], {}, {}
        self.hidden_rows, self.hidden_cols, self.colxf, self.rowxf = set(), set(), {}, {}
        self.freeze, self.grid, self.tab = (0, 0), True, ""
        self.notes, self.floats, self.tables, self.warn = {}, [], [], []
        self.defw = self.defh = None
        self.no, self.cf = 0, ""  # cf: "colours", "marks" (data bars, icons), or "" for no conditional formatting left to draw


class Book:
    def __init__(self):
        self.sheets, self.styles, self.hidden, self.warn = [], None, 0, []

    def missing(self):
        return any(c.missing for s in self.sheets for c in s.cells.values())

    def add_charts(self, pngs):
        """pngs: {(sheet number in the file, chart number on it): PNG bytes}"""
        for s in self.sheets:
            k = 0
            for i, (box, kind, _) in enumerate(s.floats):
                if kind == "chart":
                    k += 1
                    if (s.no, k) in pngs:
                        s.floats[i] = (box, "image", ("chart.png", pngs[s.no, k]))

    def add_colours(self, rows):
        """rows: [sheet number, row, column, fill, font colour, bold], as Excel shows the cells with conditional formatting"""
        by = {str(s.no): s for s in self.sheets}
        for s in self.sheets:
            if s.cf == "colours" and any(q[0] == str(s.no) for q in rows) and [str(s.no), "more"] not in rows:
                s.cf = ""
        for q in rows:
            if q[0] in by and len(q) == 6:
                s, k = by[q[0]], (int(q[1]), int(q[2]))
                x = s.cells.get(k)
                if x is None:
                    x = s.cells[k] = Cell(xf=s.rowxf.get(k[0], s.colxf.get(k[1], 0)))
                x.fill, x.color, x.bold = q[3] and "#" + q[3], "#" + q[4], q[5] == "1"


# ---------------------------------------------------------------- addresses
def col_name(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def col_no(s):
    n = 0
    for ch in s:
        n = n * 26 + ord(ch) - 64
    return n


def addr(ref):
    m = re.match(r"\$?([A-Z]+)\$?(\d+)$", ref)
    return (int(m.group(2)), col_no(m.group(1))) if m else None


def area(ref):
    a, _, b = ref.partition(":")
    p, q = addr(a), addr(b or a)
    return (*p, *q) if p and q else None


REF = re.compile(r"(\"[^\"]*\"|'[^']*')|(?<![A-Za-z0-9_.$])(\$?)([A-Z]{1,3})(\$?)(\d{1,7})(?![A-Za-z0-9_(.])")


def shift(f, dr, dc):
    """A shared formula as it reads dr rows and dc columns away from the cell that holds it."""
    def one(m):
        if m.group(1):
            return m.group(0)
        c, r = col_no(m.group(3)), int(m.group(5))
        c, r = c if m.group(2) else c + dc, r if m.group(4) else r + dr
        return "%s%s%s%d" % (m.group(2), col_name(c), m.group(4), r) if c > 0 and r > 0 else "#REF!"
    return REF.sub(one, f)


# ---------------------------------------------------------------- number formats
BUILTIN = {0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 5: "¥#,##0;¥-#,##0", 6: "¥#,##0;[Red]¥-#,##0",
           7: "¥#,##0.00;¥-#,##0.00", 8: "¥#,##0.00;[Red]¥-#,##0.00", 9: "0%", 10: "0.00%", 11: "0.00E+00",
           14: "yyyy/m/d", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy", 18: "h:mm AM/PM", 19: "h:mm:ss AM/PM", 20: "h:mm",
           21: "h:mm:ss", 22: "yyyy/m/d h:mm", 37: "#,##0;-#,##0", 38: "#,##0;[Red]-#,##0", 39: "#,##0.00;-#,##0.00",
           40: "#,##0.00;[Red]-#,##0.00", 41: '#,##0;-#,##0;"-"', 42: '¥#,##0;¥-#,##0;¥"-"', 43: '#,##0.00;-#,##0.00;"-"',
           44: '¥#,##0.00;¥-#,##0.00;¥"-"', 45: "mm:ss", 46: "[h]:mm:ss", 47: "mm:ss.0", 48: "##0.0E+0", 49: "@",
           27: "ge.m.d", 28: 'ggge"年"m"月"d"日"', 29: 'ggge"年"m"月"d"日"', 30: "m/d/yy", 31: 'yyyy"年"m"月"d"日"',
           32: 'h"時"mm"分"', 33: 'h"時"mm"分"ss"秒"', 34: 'yyyy"年"m"月"', 35: 'm"月"d"日"', 36: "ge.m.d", 50: "ge.m.d",
           51: 'ggge"年"m"月"d"日"', 52: 'yyyy"年"m"月"', 53: 'm"月"d"日"', 54: 'ggge"年"m"月"d"日"', 55: 'yyyy"年"m"月"',
           56: 'm"月"d"日"', 57: "ge.m.d", 58: 'ggge"年"m"月"d"日"'}
COLORS = {"red": "#ff0000", "blue": "#0000ff", "green": "#00ff00", "black": "#000000", "white": "#ffffff",
          "yellow": "#ffff00", "magenta": "#ff00ff", "cyan": "#00ffff"}
TOKEN = re.compile(r'"([^"]*)"|\\(.)|_(.)|\*(.)|\[([^\]]*)\]|(AM/PM|A/P|am/pm)|(General)|(y+|m+|d+|h+|s+|g+|e+(?![+-])|a{3,4})'
                   r'|(\.0+(?=[^0#?]|$))|(.)', re.S)
MON = "January February March April May June July August September October November December".split()
DAY = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
ERA = [((2019, 5, 1), "令和", "R"), ((1989, 1, 8), "平成", "H"), ((1926, 12, 25), "昭和", "S"),
       ((1912, 7, 30), "大正", "T"), ((1868, 1, 25), "明治", "M")]


def general(v):
    if v == int(v) and abs(v) < 1e15:
        return str(int(v))
    s = "%.10g" % v
    if "e" in s:
        m, _, e = s.partition("e")
        s = "%sE%s%02d" % (m, e[0], int(e[1:]))
    return s


def split_sections(code):
    out, cur, quoted, i = [], "", False, 0
    while i < len(code):
        ch = code[i]
        if ch == "\\" and not quoted:
            cur += code[i:i + 2]
            i += 2
            continue
        if ch == '"':
            quoted = not quoted
        if ch == ";" and not quoted:
            out.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    return out + [cur]


def to_date(v, d1904):
    base = datetime.datetime(1904, 1, 1) if d1904 else datetime.datetime(1899, 12, 30)
    if not d1904 and v < 60:  # Excel counts a 29 February 1900 that never was
        base += datetime.timedelta(days=1)
    return base + datetime.timedelta(seconds=round(v * 86400, 3))


def fmt_date(v, toks, d1904):
    whole = [t for t in toks if t[0] == "d"]
    frac = max([len(t[1]) - 1 for t in toks if t[0] == "frac"] or [0])
    secs = Decimal(repr(v)) * 86400
    secs = secs.quantize(Decimal(1).scaleb(-frac), ROUND_HALF_UP)
    dt = to_date(float(secs) / 86400, d1904)
    ampm = any(t[0] == "ampm" for t in toks)
    out = []
    for i, (k, s) in enumerate(toks):
        if k == "lit":
            out.append(s)
        elif k == "ampm":
            out.append("AM" if dt.hour < 12 else "PM")
        elif k == "frac":
            out.append("." + str(secs % 1)[2:].ljust(frac, "0")[:len(s) - 1])
        elif k == "elapsed":
            n = int(secs // {"h": 3600, "m": 60, "s": 1}[s[0]])
            out.append(str(n).zfill(len(s)))
        elif k == "d":
            c, n = s[0], len(s)
            if c == "m":  # minutes when next to hours or seconds, else months
                near = [t[1][0] for t in toks if t[0] in ("d", "elapsed")]
                at = sum(1 for t in toks[:i] if t[0] in ("d", "elapsed"))
                if n <= 2 and ((at and near[at - 1] == "h") or (at + 1 < len(near) and near[at + 1] == "s")):
                    c = "min"
            if c == "y":
                out.append(str(dt.year) if n > 2 else "%02d" % (dt.year % 100))
            elif c == "m":
                out.append(str(dt.month) if n == 1 else "%02d" % dt.month if n == 2 else MON[dt.month - 1][:3] if n == 3
                           else MON[dt.month - 1] if n == 4 else MON[dt.month - 1][:1])
            elif c == "d":
                w = DAY[dt.weekday()]
                out.append(str(dt.day) if n == 1 else "%02d" % dt.day if n == 2 else w[:3] if n == 3 else w)
            elif c == "a":
                out.append("月火水木金土日"[dt.weekday()] + ("曜日" if n == 4 else ""))
            elif c in "ge":
                era = next((e for e in ERA if (dt.year, dt.month, dt.day) >= e[0]), None)
                if c == "g":
                    out.append("" if not era else era[2] if n == 1 else era[1][0] if n == 2 else era[1])
                else:
                    y = dt.year - era[0][0] + 1 if era else dt.year
                    out.append(str(y).zfill(2) if n > 1 else str(y))
            else:
                x = {"h": (dt.hour % 12 or 12) if ampm else dt.hour, "min": dt.minute, "s": dt.second}[c]
                out.append(str(x) if n == 1 else "%02d" % x)
    return "".join(out) if whole or toks else general(v)


def fmt_number(v, toks):
    mask = "".join(s for k, s in toks if k == "ch" and s in "0#?.,%E")
    if not any(ch in mask for ch in "0#?"):
        return "".join(s if k != "gen" else general(v) for k, s in toks if k in ("lit", "gen", "ch"))
    if any(k == "ch" and s == "/" for k, s in toks):  # fractions
        return general(v)
    v = Decimal(repr(float(v))).normalize() * (100 ** mask.count("%"))
    mask = mask.replace("%", "")
    exp = ""
    if "E" in mask:
        mask, _, e = mask.partition("E")
        n = v.adjusted() if v else 0
        v = v.scaleb(-n)
        if len(str(abs(v).quantize(Decimal(1).scaleb(-len(mask.partition(".")[2])), ROUND_HALF_UP)).partition(".")[0]) > 1:
            v, n = v / 10, n + 1
        exp = "E%s%s" % ("-" if n < 0 else "+", str(abs(n)).zfill(len(e)))
    whole, _, dec = mask.partition(".")
    tail = len(whole) - len(whole.rstrip(","))
    if not dec or dec.endswith(","):
        tail += len(dec) - len(dec.rstrip(","))
    v = v / (1000 ** tail)
    group = "," in whole.rstrip(",")
    whole, dec = whole.replace(",", ""), dec.replace(",", "")
    s = format(abs(v).quantize(Decimal(1).scaleb(-len(dec)), ROUND_HALF_UP), "f")
    i, _, d = s.partition(".")
    i = i.lstrip("0").rjust(whole.count("0"), "0")
    while d and dec[len(d) - 1] == "#" and d[-1] == "0":
        d = d[:-1]
    if group:
        i = re.sub(r"(?<=\d)(?=(\d{3})+$)", ",", i)
    body = i + ("." + d if "." in mask and (d or "0" in dec or not dec) else "") + exp
    if v < 0 and any(ch.isdigit() and ch != "0" for ch in body):
        body = "-" + body
    out, done, inexp = [], False, False
    for k, t in toks:
        if k == "lit":
            out.append(t)
        elif k == "ch" and t in "0#?.,E":
            inexp = inexp or t == "E"
            if not done:
                out.append(body)
                done = True
        elif k == "ch" and not (inexp and t in "+-"):
            out.append(t)
    s = "".join(out)
    if "-" in body[:1] and s.find(body) > 0:  # the sign leads the literals: -¥5, not ¥-5
        s = "-" + s.replace(body, body[1:], 1)
    return s


def show(v, code, d1904=False):
    """(text, colour) of the number v under an Excel format code."""
    v = float(v)
    secs = split_sections(code or "General")
    conds = [re.search(r"\[(<=|>=|<>|<|>|=)(-?[\d.]+)\]", s) for s in secs]
    idx, absolute = 0, False
    if any(conds):
        ops = {"<": v.__lt__, ">": v.__gt__, "=": v.__eq__, "<=": v.__le__, ">=": v.__ge__, "<>": v.__ne__}
        idx = next((i for i, m in enumerate(conds) if (not m) or ops[m.group(1)](float(m.group(2)))), len(secs) - 1)
    elif v < 0 and len(secs) > 1:
        idx, absolute = 1, True
    elif v == 0 and len(secs) > 2:
        idx = 2
    toks, color, date = [], "", False
    for m in TOKEN.finditer(secs[idx]):
        q, esc, pad, fill, br, ap, gen, dt, frac, ch = m.groups()
        if q is not None or esc:
            toks.append(("lit", q if q is not None else esc))
        elif pad:
            toks.append(("lit", " "))
        elif fill:
            pass
        elif br is not None:
            low = br.lower()
            if low in COLORS:
                color = COLORS[low]
            elif re.fullmatch(r"h+|m+|s+", low):
                toks.append(("elapsed", low))
                date = True
            elif br.startswith("$"):
                toks.append(("lit", br[1:].split("-")[0]))
        elif ap:
            toks.append(("ampm", ap))
        elif gen:
            toks.append(("gen", gen))
        elif dt:
            toks.append(("d", dt.lower()))
            date = True
        elif frac:
            toks += [("frac", frac)] if date else [("ch", x) for x in frac]
        else:
            if ch in "YMDHS":
                toks.append(("d", ch.lower()))
                date = True
            else:
                toks.append(("ch", ch))
    if secs[idx] == "" and len(secs) > 1:
        return "", color
    if date:
        toks = [("lit", s) if k == "ch" else (k, s) for k, s in toks]
        merged = []
        for t in toks:  # upper-case letters arrive one by one
            if merged and t[0] == "d" and merged[-1][0] == "d" and merged[-1][1][0] == t[1][0]:
                merged[-1] = ("d", merged[-1][1] + t[1])
            else:
                merged.append(t)
        if v < 0:
            return "#######", color
        return fmt_date(v, merged, d1904), color
    if any(k == "ch" and s == "@" for k, s in toks):
        return general(v), color
    return fmt_number(abs(v) if absolute else v, toks), color


# ---------------------------------------------------------------- styles
INDEXED = ("000000 FFFFFF FF0000 00FF00 0000FF FFFF00 FF00FF 00FFFF " * 2 +
           "800000 008000 000080 808000 800080 008080 C0C0C0 808080 9999FF 993366 FFFFCC CCFFFF 660066 FF8080 0066CC CCCCFF "
           "000080 FF00FF FFFF00 00FFFF 800080 800000 008080 0000FF 00CCFF CCFFFF CCFFCC FFFF99 99CCFF FF99CC CC99FF FFCC99 "
           "3366FF 33CCCC 99CC00 FFCC00 FF9900 FF6600 666699 969696 003366 339966 003300 333300 993300 993366 333399 333333").split()
THEME = ["FFFFFF", "000000", "E7E6E6", "44546A", "4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47", "0563C1", "954F72"]
LINE = {"thin": "1px solid", "hair": "1px dotted", "dotted": "1px dotted", "dashed": "1px dashed", "dashDot": "1px dashed",
        "dashDotDot": "1px dashed", "medium": "2px solid", "mediumDashed": "2px dashed", "mediumDashDot": "2px dashed",
        "mediumDashDotDot": "2px dashed", "slantDashDot": "2px dashed", "thick": "3px solid", "double": "3px double"}


def tint(hexa, t):
    if not t:
        return hexa
    h, l, s = colorsys.rgb_to_hls(*(int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    l = l * (1 + t) if t < 0 else l * (1 - t) + t
    return "".join("%02X" % round(max(0, min(1, x)) * 255) for x in colorsys.hls_to_rgb(h, l, s))


def parse(data):
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise BadBook("broken XML inside the workbook: %s" % e)
    for el in root.iter():  # transitional and strict files differ only in the namespaces
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
        for k in [k for k in el.attrib if "}" in k]:
            el.attrib.setdefault(k.split("}", 1)[1] if k.split("}", 1)[1] != "id" else "rid", el.attrib[k])
    return root


def on(el):
    return el is not None and el.get("val", "1") not in ("0", "false", "none")


class Styles:
    def __init__(self, root=None, theme=None):
        self.theme, self.fonts, self.fills, self.borders, self.xfs, self.codes = list(THEME), [{}], [""], [{}], [{}], dict(BUILTIN)
        if theme is not None:
            sch = theme.find(".//clrScheme")
            got = [(k[0].get("lastClr") or k[0].get("val") or "000000") for k in (sch if sch is not None else []) if len(k)]
            if len(got) >= 12:
                self.theme = [got[1], got[0], got[3], got[2]] + got[4:12]
        if root is None:
            return
        for n in root.findall("numFmts/numFmt"):
            self.codes[int(n.get("numFmtId"))] = n.get("formatCode", "General")
        self.fonts = [self.font(f) for f in root.findall("fonts/font")] or [{}]
        self.fills = [self.fill(f) for f in root.findall("fills/fill")] or [""]
        self.borders = [self.border(b) for b in root.findall("borders/border")] or [{}]
        self.xfs = []
        for x in root.findall("cellXfs/xf"):
            a = x.find("alignment")
            self.xfs.append({"font": int(x.get("fontId", 0)), "fill": int(x.get("fillId", 0)), "border": int(x.get("borderId", 0)),
                             "fmt": int(x.get("numFmtId", 0)), "al": dict(a.attrib) if a is not None else {}})
        self.xfs = self.xfs or [{}]

    def color(self, el):
        if el is None:
            return ""
        t = float(el.get("tint", 0))
        if el.get("rgb"):
            c = el.get("rgb")[-6:]
        elif el.get("theme") is not None:
            i = int(el.get("theme"))
            c = self.theme[i] if i < len(self.theme) else "000000"
        elif el.get("indexed") is not None:
            i = int(el.get("indexed"))
            if i >= len(INDEXED):
                return ""
            c = INDEXED[i]
        else:
            return ""
        return "#" + tint(c, t) if re.fullmatch("[0-9A-Fa-f]{6}", c) else ""

    def font(self, f):
        name = f.find("name") if f.find("name") is not None else f.find("rFont")
        size = f.find("sz")
        return {"b": on(f.find("b")), "i": on(f.find("i")), "u": on(f.find("u")), "s": on(f.find("strike")),
                "color": self.color(f.find("color")), "name": name.get("val", "") if name is not None else "",
                "size": float(size.get("val")) if size is not None else 0,
                "va": f.find("vertAlign").get("val", "") if f.find("vertAlign") is not None else ""}

    def fill(self, f):
        p = f.find("patternFill")
        if p is None:
            g = f.findall("gradientFill/stop/color")
            return self.color(g[0]) if g else ""
        kind = p.get("patternType", "none")
        if kind == "none":
            return ""
        if kind == "solid":
            return self.color(p.find("fgColor"))
        return self.color(p.find("bgColor")) or "#E0E0E0"

    def border(self, b):
        out = {}
        for side, alt in (("left", "start"), ("right", "end"), ("top", "top"), ("bottom", "bottom")):
            e = b.find(side) if b.find(side) is not None else b.find(alt)
            if e is not None and LINE.get(e.get("style", "")):
                out[side] = LINE[e.get("style")] + " " + (self.color(e.find("color")) or "#000")
        return out

    def xf(self, i):
        return self.xfs[i] if 0 <= i < len(self.xfs) else self.xfs[0]

    def code(self, i):
        return self.codes.get(self.xf(i).get("fmt", 0), "General")

    def border_of(self, i):
        b = self.xf(i).get("border", 0)
        return self.borders[b] if b < len(self.borders) else {}

    def fill_of(self, i):
        b = self.xf(i).get("fill", 0)
        return self.fills[b] if b < len(self.fills) else ""

    def font_of(self, i):
        b = self.xf(i).get("font", 0)
        return self.fonts[b] if b < len(self.fonts) else {}


def stronger(a, b):
    """Two neighbours may each rule the edge they share: the heavier line shows."""
    weight = lambda s: (int(s[0]), "double" in s, "solid" in s) if s else (0,)
    return a if weight(a) >= weight(b) else b


def font_css(f, base=None):
    base = base or {}
    out = []
    if f.get("b"):
        out.append("font-weight:700")
    if f.get("i"):
        out.append("font-style:italic")
    deco = " ".join(n for k, n in (("u", "underline"), ("s", "line-through")) if f.get(k))
    if deco:
        out.append("text-decoration:" + deco)
    if f.get("color"):
        out.append("color:" + f["color"])
    if f.get("size") and f["size"] != base.get("size"):
        out.append("font-size:%gpt" % f["size"])
    if f.get("name") and f["name"] != base.get("name"):
        out.append("font-family:" + family(f["name"]))
    if f.get("va") in ("superscript", "subscript"):
        out.append("vertical-align:%s;font-size:.7em" % f["va"][:-6])
    return ";".join(out)


def family(name):
    name = re.sub(r"[^\w .-]", "", name)
    serif = re.search(r"明朝|Mincho|Times|Serif|Cambria|Georgia", name, re.I) and "Sans" not in name
    alias = {"游ゴシック": "'Yu Gothic',YuGothic,", "メイリオ": "Meiryo,", "ＭＳ Ｐゴシック": "'MS PGothic',", "ＭＳ ゴシック": "'MS Gothic',",
             "游明朝": "'Yu Mincho',YuMincho,", "Calibri": "Carlito,"}.get(name, "")
    return "'%s',%s%s" % (name, alias, "'Hiragino Mincho ProN','Noto Serif CJK JP',serif" if serif
                          else "'Yu Gothic','Hiragino Sans','Noto Sans JP','Noto Sans CJK JP',sans-serif")


# ---------------------------------------------------------------- reading
def rels(z, part):
    d, b = posixpath.split(part)
    p = posixpath.join(d, "_rels", b + ".rels")
    out = {}
    if p in z.namelist():
        for r in parse(z.read(p)):
            t = r.get("Target", "")
            ext = r.get("TargetMode") == "External"
            out[r.get("Id")] = (r.get("Type", "").rsplit("/", 1)[-1],
                                t if ext else posixpath.normpath(t.lstrip("/") if t.startswith("/") else posixpath.join(d, t)))
    return out


def string_item(si, st):
    """(plain text, html with run fonts or "") of a shared or inline string; furigana is not part of it."""
    plain, rich, styled = "", "", False
    for ch in si:
        if ch.tag == "t":
            plain += ch.text or ""
            rich += html.escape(ch.text or "")
        elif ch.tag == "r":
            t = "".join(x.text or "" for x in ch.findall("t"))
            plain += t
            css = font_css(st.font(ch.find("rPr"))) if ch.find("rPr") is not None else ""
            styled = styled or bool(css)
            rich += '<span style="%s">%s</span>' % (html.escape(css, quote=True), html.escape(t)) if css else html.escape(t)
    return plain, rich if styled else ""


def read_xlsx(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise BadBook("not an .xlsx file, or protected with a password")
    with z:
        names = set(z.namelist())
        root_rels = rels(z, "")
        wbpart = next((t for k, t in root_rels.values() if k == "officeDocument"), "xl/workbook.xml")
        if wbpart not in names or wbpart.endswith(".bin"):
            raise BadBook("no readable workbook inside the file")
        wb, wr = parse(z.read(wbpart)), rels(z, wbpart)
        part = lambda kind: next((t for k, t in wr.values() if k == kind and t in names), None)
        th, sp, ss = part("theme"), part("styles"), part("sharedStrings")
        st = Styles(parse(z.read(sp)) if sp else None, parse(z.read(th)) if th else None)
        strings = [string_item(si, st) for si in parse(z.read(ss)).findall("si")] if ss else []
        pr = wb.find("workbookPr")
        d1904 = pr is not None and pr.get("date1904") in ("1", "true")
        book = Book()
        book.styles = st
        if any(n.endswith("vbaProject.bin") for n in names):
            book.warn.append("macros")
        no = 0  # counts worksheets, hidden ones too, as Excel's Worksheets does
        for s in wb.findall("sheets/sheet"):
            kind, target = wr.get(s.get("rid"), ("", ""))
            no += kind == "worksheet"
            if s.get("state", "visible") != "visible":
                book.hidden += 1
            elif kind == "worksheet" and target in names:
                book.sheets.append(read_sheet(z, names, target, s.get("name", ""), st, strings, d1904))
                book.sheets[-1].no = no
            else:
                book.warn.append("chart sheet: " + s.get("name", ""))
        if not book.sheets:
            raise BadBook("the workbook has no visible worksheet")
        return book


def read_sheet(z, names, target, name, st, strings, d1904):
    root, sh = parse(z.read(target)), Sheet(name)
    sr = rels(z, target)
    fp = root.find("sheetFormatPr")
    if fp is not None:
        sh.defw = float(fp.get("defaultColWidth")) if fp.get("defaultColWidth") else None
        sh.defh = float(fp.get("defaultRowHeight")) if fp.get("defaultRowHeight") else None
    v = root.find("sheetViews/sheetView")
    if v is not None:
        sh.grid = v.get("showGridLines", "1") not in ("0", "false")
        p = v.find("pane")
        if p is not None and p.get("state", "").startswith("frozen"):
            sh.freeze = (int(float(p.get("ySplit", 0))), int(float(p.get("xSplit", 0))))
    sh.tab = st.color(root.find("sheetPr/tabColor"))
    for c in root.findall("cols/col"):
        lo, hi = int(c.get("min")), min(int(c.get("max")), 16384)
        for i in range(lo, min(hi, lo + 1000) + 1):
            if c.get("hidden") in ("1", "true"):
                sh.hidden_cols.add(i)
            if c.get("width"):
                sh.widths[i] = float(c.get("width"))
            if c.get("style"):
                sh.colxf[i] = int(c.get("style"))
    shared, r = {}, 0
    for row in root.findall("sheetData/row"):
        r = int(row.get("r", r + 1))
        if row.get("hidden") in ("1", "true"):
            sh.hidden_rows.add(r)
        if row.get("ht"):
            sh.heights[r] = float(row.get("ht"))
        if row.get("s") and row.get("customFormat") in ("1", "true"):
            sh.rowxf[r] = int(row.get("s"))
        c = 0
        for e in row.findall("c"):
            c = addr(e.get("r"))[1] if e.get("r") else c + 1
            xf, t = int(e.get("s", 0)), e.get("t", "n")
            ve, fe = e.find("v"), e.find("f")
            raw = (ve.text or "") if ve is not None else ""
            cell = Cell(xf=xf)
            if fe is not None:
                f = fe.text or ""
                if fe.get("t") == "shared":
                    if f:
                        shared[fe.get("si")] = (f, r, c)
                    elif fe.get("si") in shared:
                        b = shared[fe.get("si")]
                        f = shift(b[0], r - b[1], c - b[2])
                f = re.sub(r"_xlfn\.(_xlws\.)?|_xlpm\.", "", f)
                cell.f = ("{=%s}" if fe.get("t") == "array" else "=%s") % f if f else ""
                cell.missing = bool(f) and raw == "" and t != "str"
            if t == "s" and raw:
                i = int(raw)
                cell.text, cell.rich = strings[i] if i < len(strings) else ("", "")
            elif t == "inlineStr":
                cell.text, cell.rich = string_item(e.find("is"), st) if e.find("is") is not None else ("", "")
            elif t == "b":
                cell.text = "TRUE" if raw == "1" else "FALSE" if raw else ""
            elif t in ("str", "e"):
                cell.text = raw
            elif t == "d":
                cell.text = raw.replace("T00:00:00", "")
            elif raw:
                try:
                    n = float(raw)
                    cell.num = True
                    cell.text, cell.color = show(n, st.code(xf), d1904)
                except (ValueError, OverflowError, ArithmeticError):
                    cell.text = raw
            if t in ("s", "str", "inlineStr") and cell.text:
                secs = split_sections(st.code(xf))
                sec = secs[3] if len(secs) > 3 else secs[0] if "@" in secs[0] and secs[0] != "@" else ""
                if sec and "@" in sec:
                    cell.rich = ""
                    cell.text = re.sub(r'"([^"]*)"|\\(.)|_.|\*.|\[[^\]]*\]|(@)', lambda m: cell.text if m.group(3) else m.group(1) or m.group(2) or "", sec)
            sh.cells[(r, c)] = cell
    for m in root.findall("mergeCells/mergeCell"):
        a = area(m.get("ref", ""))
        if a:
            sh.merges.append(a)
    if root.find("conditionalFormatting") is not None or root.find(".//conditionalFormattings") is not None:
        sh.cf = "marks" if next((e for e in root.iter() if e.tag in ("dataBar", "iconSet")), None) is not None else "colours"
    for kind, t in sr.values():
        if t not in names:
            continue
        if kind == "comments":
            for c in parse(z.read(t)).findall("commentList/comment"):
                a = addr(c.get("ref", ""))
                if a and c.find("text") is not None:
                    sh.notes[a] = string_item(c.find("text"), st)[0].strip()
        elif kind == "table":
            tb = parse(z.read(t))
            info, a = tb.find("tableStyleInfo"), area(tb.get("ref", ""))
            m = re.match(r"TableStyle(Light|Medium|Dark)(\d+)$", info.get("name", "") if info is not None else "")
            if m and a:
                sh.tables.append((a, m.group(1), int(m.group(2)), tb.get("headerRowCount", "1") != "0", info.get("showRowStripes") == "1"))
        elif kind == "drawing":
            read_drawing(z, names, t, sh)
    return sh


def read_drawing(z, names, target, sh):
    dr = rels(z, target)
    n = lambda e, k: int(float(e.findtext(k) or 0))
    for a in parse(z.read(target)):
        f = a.find("from")
        if f is None:
            continue
        to, ext = a.find("to"), a.find("ext")
        box = [n(f, "row") + 1, n(f, "col") + 1, n(f, "rowOff") // 9525, n(f, "colOff") // 9525]
        if to is not None:
            box += [n(to, "row") + 1, n(to, "col") + 1, n(to, "rowOff") // 9525, n(to, "colOff") // 9525]
        elif ext is not None:
            box += [0, 0, int(ext.get("cy", 0)) // 9525, int(ext.get("cx", 0)) // 9525]
        else:
            continue
        blip = a.find(".//pic/blipFill/blip")
        if blip is not None:
            kind, t = dr.get(blip.get("embed"), ("", ""))
            good = t in names and os.path.splitext(t)[1].lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
            sh.floats.append((box, "image", (t, z.read(t)) if good else None))
        elif a.find(".//graphicFrame//chart") is not None:
            sh.floats.append((box, "chart", None))
        elif a.find(".//sp") is not None or a.find(".//grpSp") is not None:
            sh.floats.append((box, "shape", "\n".join("".join(t.text or "" for t in p.iter("t")) for p in a.iter("p")).strip()))


def read_csv(path):
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp932", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    delim = "\t" if path.lower().endswith(".tsv") else ","
    if delim == "," and text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(","):
        delim = ";"
    book, sh = Book(), Sheet(os.path.splitext(os.path.basename(path))[0])
    book.styles = Styles()
    widest = {}
    csv.field_size_limit(10 ** 9)
    for r, row in enumerate(csv.reader(io.StringIO(text, newline=""), delimiter=delim), 1):
        for c, v in enumerate(row, 1):
            if v != "":
                sh.cells[(r, c)] = Cell(text=v, num=bool(re.fullmatch(r"-?[\d,]*\.?\d+%?", v)))
                if r <= MAX_ROWS:
                    n = max(sum(2 if ord(ch) > 0x2e80 else 1 for ch in ln) for ln in v.split("\n"))
                    widest[c] = max(widest.get(c, 0), n)
    sh.widths = {c: min(max(n + 2, 9), 50) for c, n in widest.items()}
    book.sheets.append(sh)
    return book


# ---------------------------------------------------------------- the page
CSS = """
*{box-sizing:border-box}html,body{height:100%}body{margin:0;display:flex;flex-direction:column;height:100dvh;background:#fff;color:#000;color-scheme:light;font:13px/1.5 system-ui,"Hiragino Sans","Noto Sans JP",sans-serif}
#top{display:flex;flex-wrap:wrap;gap:2px 14px;align-items:baseline;padding:6px 12px;background:#217346;color:#fff}#top a{color:#fff}#top b{font-size:14px;overflow-wrap:anywhere}#top .m{font-size:12px;opacity:.9}
#warn{background:#fff4e5;color:#7a4300;font-size:12px;padding:3px 12px}
#chg{font-size:12px;padding:3px 12px;background:#fffbe6;border-bottom:1px solid #e6e6e6}#chg div{max-height:28vh;overflow:auto}#chg button{display:block;border:0;background:none;padding:2px 0;font:inherit;color:#1757ac;cursor:pointer;text-align:left}
#bar{display:flex;align-items:stretch;border-bottom:1px solid #d4d4d4;background:#fff;min-height:28px}#bar>*{padding:4px 8px}#ad{min-width:90px;border-right:1px solid #d4d4d4;text-align:center;overflow-wrap:anywhere}
#fx{flex:1;white-space:pre-wrap;overflow-wrap:anywhere;max-height:7.5em;overflow:auto}#fx i{color:#7a4300;font-style:normal;display:block}#bar button{border:0;border-left:1px solid #d4d4d4;background:#eef3fa;color:#1757ac;font:inherit;cursor:pointer;white-space:nowrap}
#tabs{display:flex;overflow-x:auto;background:#f0f0f0;border-top:1px solid #c6c6c6;padding:0 170px 0 8px;flex:none}#tabs button{border:0;border-right:1px solid #d4d4d4;border-bottom:3px solid transparent;background:none;padding:6px 14px 4px;font:inherit;cursor:pointer;white-space:nowrap}#tabs button.on{background:#fff;color:#217346;font-weight:700}
.sh{flex:1;min-height:0;overflow:auto;position:relative;background:#fff}.sh[hidden]{display:none}.in{position:relative;width:max-content;padding:0 80px 80px 0}
table{border-collapse:separate;border-spacing:0;table-layout:fixed;width:0}
th{position:sticky;background:#f3f3f3;color:#555;font:12px/1.2 system-ui,sans-serif;border-right:1px solid #cfcfcf;border-bottom:1px solid #cfcfcf;padding:0;text-align:center;vertical-align:middle;cursor:pointer;user-select:none;z-index:7}
thead th{top:0;height:22px;z-index:8}tbody th{left:0}thead th:first-child{left:0;z-index:9}
td{padding:0 3px;vertical-align:bottom;white-space:pre;border-right:1px solid #e1e1e1;border-bottom:1px solid #e1e1e1;cursor:cell;line-height:1.3}
.ng td{border-color:transparent}.n{text-align:right}.c{overflow:hidden}.w{white-space:pre-wrap;overflow-wrap:anywhere}.w>div,.c>div{overflow:hidden}
.fz{position:sticky;z-index:2}.fz.w0{background:#fff}.fy{border-bottom-color:#8c8c8c!important}.fxx{border-right-color:#8c8c8c!important}
.ch{box-shadow:inset 0 0 0 2px #f59e0b}.nt{background-image:linear-gradient(225deg,#d00 5px,transparent 5px)!important;background-repeat:no-repeat!important}
.sel{outline:2px solid #217346;outline-offset:-2px}th.sel{background:#d2e6da}
.fl{position:absolute;z-index:1;pointer-events:none}.fl img{width:100%;height:100%;display:block}.fl.x{border:1px dashed #999;background:rgba(245,245,245,.85);color:#555;display:flex;align-items:center;justify-content:center;text-align:center;white-space:pre-wrap;overflow:hidden;font-size:12px}
"""
JS = r"""
(()=>{const $=s=>document.querySelector(s),S=[...document.querySelectorAll('.sh')],T=[...document.querySelectorAll('#tabs button')],K='sheet:'+location.pathname;
let at=0,sel=null;const A=c=>c.dataset.cid.replace('/','!');
function lay(s){if(s._w===s.offsetWidth&&s._l)return;s._l=1;s._w=s.offsetWidth;
 const col={},row={};s.querySelectorAll('thead th[data-c]').forEach(h=>col[h.dataset.c]=h);s.querySelectorAll('tbody th').forEach(h=>row[h.dataset.r]=h);
 s.querySelectorAll('.fz').forEach(c=>{if(c.dataset.fy)c.style.top=row[c.dataset.fy].parentElement.offsetTop+'px';if(c.dataset.fx)c.style.left=col[c.dataset.fx].offsetLeft+'px'});
 const X=(c,o)=>{while(c>0&&!col[c])c--,o=0;return col[c]?col[c].offsetLeft+o:46+o},Y=(r,o)=>{while(r>0&&!row[r])r--,o=0;return row[r]?row[r].parentElement.offsetTop+o:22+o};
 s.querySelectorAll('.fl').forEach(f=>{const b=JSON.parse(f.dataset.b),x=X(b[1],b[3]),y=Y(b[0],b[2]);f.style.left=x+'px';f.style.top=y+'px';f.style.width=(b[5]?X(b[5],b[7])-x:b[7])+'px';f.style.height=(b[4]?Y(b[4],b[6])-y:b[6])+'px'})}
function tab(i){at=i;S.forEach((s,k)=>s.hidden=k!==i);T.forEach((t,k)=>t.classList.toggle('on',k===i));lay(S[i])}
function pick(c){if(sel)sel.classList.remove('sel');sel=c;c.classList.add('sel');const r=c.dataset;$('#ad').textContent=c.tagName==='TH'?A(c):r.cid.split('/').pop();
 $('#fx').textContent=c.tagName==='TH'?'':r.f||c.textContent;if(r.f&&c.textContent){const i=document.createElement('i');i.textContent='→ '+c.textContent;$('#fx').append(i)}
 if(r.old){const i=document.createElement('i');i.textContent=r.old;$('#fx').append(i)}if(r.note){const i=document.createElement('i');i.textContent='📝 '+r.note;$('#fx').append(i)}$('#cm').dataset.rvFor=r.cid}
function reveal(c){const i=S.indexOf(c.closest('.sh'));if(i>=0&&i!==at)tab(i);pick(c)}
T.forEach((t,i)=>t.onclick=()=>tab(i));
S.forEach(s=>s.addEventListener('click',e=>{const c=e.target.closest('[data-cid]');if(c)pick(c)}));
document.addEventListener('rv-show',e=>{const c=e.target.closest('.sh [data-cid]');if(c)reveal(c)});
document.querySelectorAll('#chg button').forEach(b=>b.onclick=()=>{const c=document.querySelector('.sh [data-cid="'+CSS.escape(b.dataset.go)+'"]');if(c){reveal(c);c.scrollIntoView({block:'center',inline:'center'})}});
document.addEventListener('keydown',e=>{const d={ArrowUp:[-1,0],ArrowDown:[1,0],ArrowLeft:[0,-1],ArrowRight:[0,1]}[e.key];if(!d||!sel||sel.tagName!=='TD'||e.target.closest('input,textarea,#rv-panel'))return;
 let n;if(d[1])n=d[1]>0?sel.nextElementSibling:sel.previousElementSibling;else{const l=sel.offsetLeft,r=d[0]>0?sel.parentElement.nextElementSibling:sel.parentElement.previousElementSibling;n=r&&[...r.querySelectorAll('td')].filter(x=>x.offsetLeft<=l).pop()}
 if(n&&n.tagName==='TD'){e.preventDefault();pick(n);n.scrollIntoView({block:'nearest',inline:'nearest'})}});
addEventListener('pagehide',()=>sessionStorage.setItem(K,JSON.stringify({s:S[at].dataset.name,x:S[at].scrollLeft,y:S[at].scrollTop,c:sel&&sel.dataset.cid})));
let o=null;try{o=JSON.parse(sessionStorage.getItem(K))}catch(e){}
const i=o?S.findIndex(s=>s.dataset.name===o.s):-1;tab(Math.max(0,i));if(i>=0){const c=o.c&&document.querySelector('.sh [data-cid="'+CSS.escape(o.c)+'"]');if(c)pick(c);S[i].scrollTo(o.x,o.y)}
addEventListener('load',()=>{S.forEach(s=>s._l=0);lay(S[at])})})();
"""
WORDS = {True: {"rows": "先頭 {0} 行 × {1} 列だけを表示（全体は {2} 行 × {3} 列）", "hidden": "非表示のため載せていないもの: ", "hs": "シート {0}", "hr": "行 {0}", "hc": "列 {0}",
                "lost": "この画面では再現しないもの: ", "macros": "マクロ", "conditional formatting": "条件付き書式", "chart": "グラフ", "chart sheet": "グラフシート",
                "shape": "図形", "image": "画像（表示できない形式）", "nocalc": "数式の計算結果がファイルに無いため、数式をそのまま表示しているセルがある",
                "changed": "前回からの変更 {0} 件", "more": "ほか {0} 件", "empty": "（空）", "was": "変更前: ", "comment": "💬 コメント", "sheets": "{0} シート", "index": "一覧"},
         False: {"rows": "only the first {0} rows × {1} columns are shown (of {2} × {3})", "hidden": "hidden in the file, left out here: ", "hs": "{0} sheet(s)", "hr": "{0} row(s)", "hc": "{0} column(s)",
                 "lost": "not reproduced here: ", "macros": "macros", "conditional formatting": "conditional formatting", "chart": "chart", "chart sheet": "chart sheet",
                 "shape": "shape", "image": "picture (format a browser cannot show)", "nocalc": "some formulas have no stored result; the formula itself is shown",
                 "changed": "{0} change(s) since the last build", "more": "{0} more", "empty": "(empty)", "was": "was: ", "comment": "💬 Comment", "sheets": "{0} sheet(s)", "index": "index"}}


def extent(sh, st, max_rows):
    """(rows, columns) to draw, and the size of what the sheet holds."""
    full = [k for k, c in sh.cells.items() if c.text or c.f] + list(sh.notes)
    full += [(m[2], m[3]) for m in sh.merges if (sh.cells.get((m[0], m[1])) or Cell()).text]
    r, c = max([k[0] for k in full] or [0]), max([k[1] for k in full] or [0])
    for k, x in sh.cells.items():  # ruled or filled cells near the content belong to the form
        if k[0] <= r + 100 and k[1] <= c + 20 and (st.border_of(x.xf) or st.fill_of(x.xf)):
            r, c = max(r, k[0]), max(c, k[1])
    for box, _, _ in sh.floats:
        r, c = max(r, box[4] or box[0]), max(c, box[5] or box[1])
    cols = min(max(c + 1, 12), MAX_COLS)
    return min(max(r + 1, 25), max_rows, max(MAX_CELLS // cols, 1)), cols, r, c


def render(book, title, out, max_rows=MAX_ROWS, back=True, changes=None, stamp=""):
    st, base = book.styles, book.styles.font_of(0)
    ja = bool(JA.search(title + "".join(s.name for s in book.sheets) + "".join(c.text for s in book.sheets for c in list(s.cells.values())[:200])))
    W, classes, cells, body, warn = WORDS[ja], {}, {}, [], []
    esc = lambda s: html.escape(str(s), quote=True)
    old = {k: b for k, b, _ in changes or []}
    mdw = 8 if re.search("游|Yu Gothic|ゴシック|Meiryo|メイリオ", base.get("name", "")) else 7

    def cls(css):
        return classes.setdefault(css, "s%d" % len(classes)) if css else ""

    lost, nocalc = {}, False
    for w in book.warn:
        k, _, n = w.partition(": ")
        lost[k] = lost.get(k, []) + ([n] if n else [])
    if book.hidden:
        warn.append(W["hidden"] + W["hs"].format(book.hidden))
    media = 0
    for n, sh in enumerate(book.sheets):
        rows, cols, allr, allc = extent(sh, st, max_rows)
        if rows < allr or cols < allc:
            warn.append(sh.name + ": " + W["rows"].format(rows, cols, allr, allc))
        hr, hc = len([r for r in sh.hidden_rows if r <= allr]), len([c for c in sh.hidden_cols if c <= allc])
        if hr or hc:
            warn.append(W["hidden"] + sh.name + " " + ", ".join(W[k].format(v) for k, v in (("hr", hr), ("hc", hc)) if v))
        for w in sh.warn + (["conditional formatting"] if sh.cf else []):
            lost.setdefault(w, []).append(sh.name)
        vis = [c for c in range(1, cols + 1) if c not in sh.hidden_cols]
        head, cover = {}, set()
        for a in sh.merges:
            if a[0] > rows or a[1] > cols or (a[2] - a[0] + 1) * (a[3] - a[1] + 1) > MAX_CELLS * 4:
                continue
            a = (a[0], a[1], min(a[2], rows), min(a[3], cols))
            inside = [(r, c) for r in range(a[0], a[2] + 1) if r not in sh.hidden_rows for c in range(a[1], a[3] + 1) if c not in sh.hidden_cols]
            if inside:
                head[inside[0]] = (a, len({r for r, _ in inside}), len({c for _, c in inside}))
                cover.update(inside[1:])

        def xf(r, c):
            x = sh.cells.get((r, c))
            return x.xf if x else sh.rowxf.get(r, sh.colxf.get(c, 0))

        def table_css(r, c):
            for (r1, c1, r2, c2), kind, num, header, stripes in sh.tables:
                if r1 <= r <= r2 and c1 <= c <= c2:
                    k = (num - 1) % 7
                    accent = st.theme[3 + k] if k else st.theme[1]
                    if header and r == r1:
                        return ("#" + accent, "color:#fff;font-weight:700") if kind != "Light" else ("", "font-weight:700;border-bottom:1px solid #" + accent)
                    if stripes and (r - r1 - header) % 2 == 0:
                        return "#" + (tint(accent, .8) if k else "D9D9D9"), ""
            return "", ""

        px = lambda c: max(4, round((sh.widths.get(c) or (sh.defw or (8.43 + 5 / mdw))) * mdw))
        fr, fc = min(sh.freeze[0], rows), min(sh.freeze[1], cols)
        lastfr = max([r for r in range(1, fr + 1) if r not in sh.hidden_rows] or [0])
        lastfc = max([c for c in vis if c <= fc] or [0])
        o = ['<div class="sh%s" data-name="%s" hidden><div class="in"><table data-rv-click style="font:%gpt %s"><colgroup><col style="width:46px">' % (
             "" if sh.grid else " ng", esc(sh.name), base.get("size") or 11, esc(family(base.get("name") or "Yu Gothic")))]
        o += ['<col style="width:%dpx">' % px(c) for c in vis]
        o.append('</colgroup><thead><tr><th data-cid="%s"></th>' % esc(sh.name))
        for c in vis:
            f = c <= fc
            o.append('<th data-c="%d" data-cid="%s/%s"%s>%s</th>' % (c, esc(sh.name), col_name(c), ' class="fz" data-fx="%d" style="z-index:9"' % c if f else "", col_name(c)))
        o.append("</tr></thead><tbody>")
        for r in range(1, rows + 1):
            if r in sh.hidden_rows:
                continue
            h = round((sh.heights.get(r) or sh.defh or (18.75 if mdw == 8 else 15)) * 4 / 3)
            o.append('<tr style="height:%dpx"><th data-r="%d" data-cid="%s/%d"%s>%d</th>' % (
                h, r, esc(sh.name), r, ' class="fz" data-fy="%d" style="z-index:8"' % r if r <= fr else "", r))
            for i, c in enumerate(vis):
                if (r, c) in cover:
                    continue
                (r1, c1, r2, c2), rs, cs = head.get((r, c), ((r, c, r, c), 1, 1))
                x = sh.cells.get((r1, c1)) or Cell(xf=xf(r, c))
                f, al = st.font_of(x.xf), st.xf(x.xf).get("al", {})
                fill, extra = x.fill or st.fill_of(x.xf), ""
                if sh.tables and not fill:
                    fill, extra = table_css(r, c)
                css = [extra] if extra else []
                fc_css = font_css(f, base)
                if fc_css:
                    css.append(fc_css if not ("color:#fff" in extra and f.get("color") in ("", "#000000", "#" + st.theme[1]))
                               else re.sub(r"(^|;)color:#\w+", "", fc_css))
                if x.bold is not None and x.bold != bool(f.get("b")):
                    css.append("font-weight:%d" % (700 if x.bold else 400))
                if x.color:
                    css.append("color:" + x.color)
                if fill:
                    css.append("background-color:%s;border-color:transparent" % fill)
                # an edge is drawn once, by the cell on its left or above
                bl, bt = st.border_of(xf(r1, c1)).get("left"), st.border_of(xf(r1, c1)).get("top")
                br = stronger(st.border_of(xf(r1, c2)).get("right"), st.border_of(xf(r1, c2 + 1)).get("left"))
                bb = stronger(st.border_of(xf(r2, c1)).get("bottom"), st.border_of(xf(r2 + 1, c1)).get("top"))
                css += ["border-%s:%s" % (k, v) for k, v in (("right", br), ("bottom", bb), ("left", bl if c == vis[0] else None),
                                                             ("top", bt if r == 1 else None)) if v]
                ho = al.get("horizontal", "")
                if ho in ("center", "centerContinuous", "distributed"):
                    css.append("text-align:center")
                elif ho in ("left", "right", "justify"):
                    css.append("text-align:" + ho)
                elif x.text in ("TRUE", "FALSE") or re.fullmatch(r"#[A-Z/0!?]+[!?A]", x.text):
                    css.append("text-align:center")
                if al.get("indent", "0") != "0":
                    css.append("padding-%s:%dpx" % ("right" if ho == "right" else "left", 3 + 9 * int(al["indent"])))
                if al.get("vertical") in ("top", "center"):
                    css.append("vertical-align:" + {"top": "top", "center": "middle"}[al["vertical"]])
                rot = al.get("textRotation", "0")
                if rot == "255":
                    css.append("writing-mode:vertical-rl;text-orientation:upright")
                elif rot not in ("0", ""):
                    css.append("writing-mode:vertical-rl" + (";transform:rotate(180deg)" if int(rot) <= 90 else ""))
                k = [cls(";".join(css))]
                text, inner = x.text, x.rich or html.escape(x.text)
                if x.missing and not text:
                    text, inner, nocalc = x.f, html.escape(x.f), True
                key = "%s/%s%d" % (sh.name, col_name(c1), r1)
                if text or x.f:
                    cells[key] = [text, x.f]
                if x.num and not ho:
                    k.append("n")
                wrap = al.get("wrapText") in ("1", "true") or ho in ("justify", "distributed")
                if text:
                    room = sum(px(q) for q in range(c1, c2 + 1) if q not in sh.hidden_cols)
                    size = (f.get("size") or 11) * 4 / 3
                    if x.num and len(text) * size * .5 > room + 4 and not wrap:
                        inner = "#" * max(1, int((room - 6) / (size * .6)))
                    nxt = sh.cells.get((r, vis[i + cs])) if i + cs < len(vis) else None
                    prv = sh.cells.get((r, vis[i - 1])) if i else None
                    blocked = (nxt is not None and nxt.text) or cs > 1 or (ho in ("center", "right") and prv is not None and prv.text)
                    if wrap:
                        k.append("w")
                        if r in sh.heights and rs == 1:
                            inner = '<div style="max-height:%dpx">%s</div>' % (h, inner)
                    elif blocked or "\n" in text:
                        k.append("c")
                        inner = inner.replace("\n", "") if not wrap else inner
                attrs = ' data-cid="%s"' % esc(key)
                if x.f:
                    attrs += ' data-f="%s"' % esc(x.f)
                elif inner != html.escape(text) and not x.rich:
                    attrs += ' data-f="%s"' % esc(text)
                if (r1, c1) in sh.notes:
                    k.append("nt")
                    attrs += ' data-note="%s"' % esc(sh.notes[(r1, c1)])
                if key in old:
                    k.append("ch")
                    attrs += ' data-old="%s"' % esc(W["was"] + (old[key] or W["empty"]))
                if r <= fr or c <= fc:
                    k.append("fz" + ("" if fill else " w0") + (" fy" if r == lastfr else "") + (" fxx" if c == lastfc else ""))
                    attrs += (' data-fy="%d"' % r if r <= fr else "") + (' data-fx="%d"' % c if c <= fc else "")
                    spill = bool(text) and not ({"w", "c"} & set(k))  # its text runs over the empty cells beside it
                    attrs += ' style="z-index:%d"' % (2 + 2 * (r <= fr and c <= fc) + spill)
                k = " ".join(q for q in k if q)
                o.append("<td%s%s%s%s>%s</td>" % (' class="%s"' % k if k else "", ' rowspan="%d"' % rs if rs > 1 else "",
                                                 ' colspan="%d"' % cs if cs > 1 else "", attrs, inner))
            o.append("</tr>")
        o.append("</tbody></table>")
        for box, kind, data in sh.floats:
            up = ' style="z-index:6"' if box[0] <= fr or box[1] <= fc else ""
            if kind == "image" and data:
                media += 1
                name = "img-%d%s" % (media, os.path.splitext(data[0])[1].lower())
                with open(os.path.join(out, name), "wb") as fh:
                    fh.write(data[1])
                o.append('<div class="fl"%s data-b="%s" data-rv-skip><img src="%s" alt=""></div>' % (up, box, name))
            else:
                if kind != "shape" or not data:
                    lost.setdefault(kind, []).append(sh.name)
                o.append('<div class="fl x"%s data-b="%s" data-rv-skip>%s</div>' % (up, box, esc(data if kind == "shape" and data else W[kind])))
        o.append("</div></div>")
        body.append("".join(o))
    if lost:
        warn.append(W["lost"] + ", ".join(W.get(k, k) + (" (%s)" % ", ".join(dict.fromkeys(v)) if v else "") for k, v in lost.items()))
    if nocalc:
        warn.append(W["nocalc"])
    chg = ""
    if changes:
        items = "".join('<button type="button" data-go="%s">%s: %s → %s</button>' % (esc(k), esc(k.replace("/", "!", 1)), esc(b or W["empty"]), esc(a or W["empty"]))
                        for k, b, a in changes[:200])
        more = "<span>%s</span>" % W["more"].format(len(changes) - 200) if len(changes) > 200 else ""
        chg = '<details id="chg" data-rv-skip><summary>%s（%s）</summary><div>%s%s</div></details>' % (W["changed"].format(len(changes)), esc(stamp), items, more)
        if not ja:
            chg = chg.replace("（", " (").replace("）", ")")
    tabs = "".join('<button type="button"%s>%s</button>' % (' style="border-bottom-color:%s"' % s.tab if s.tab else "", esc(s.name)) for s in book.sheets)
    css = CSS + "".join("td.%s{%s}" % (v, k) for k, v in classes.items())
    page = ('<!DOCTYPE html>\n<html lang="%s" data-rv-live><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>%s</title><style>%s</style></head><body>'
            '<div id="top" data-rv-skip>%s<b>%s</b><span class="m">%s</span><span class="m">%s</span></div>%s%s'
            '<div id="bar" data-rv-skip><div id="ad"></div><div id="fx"></div><button type="button" id="cm" data-rv-for="" hidden>%s</button></div>'
            '%s<div id="tabs" data-rv-skip>%s</div><script>%s</script></body></html>\n') % (
        "ja" if ja else "en", esc(title), css.replace("</", "<\\/"), '<a href="../index.html">&larr; %s</a>' % W["index"] if back else "", esc(title),
        W["sheets"].format(len(book.sheets)), esc(stamp), '<div id="warn" data-rv-skip>%s</div>' % "<br>".join(map(esc, warn)) if warn else "", chg,
        W["comment"], "".join(body), tabs, JS)
    return page, cells, warn


def diff(before, after):
    """[(key, before, after)] for the cells whose shown text or formula changed."""
    out = []
    for k in list(after) + [k for k in before if k not in after]:
        b, a = before.get(k, ["", ""]), after.get(k, ["", ""])
        if list(b) != list(a):
            out.append((k, b[0], a[0]) if b[0] != a[0] else (k, b[1] or b[0], a[1] or a[0]))
    return out
