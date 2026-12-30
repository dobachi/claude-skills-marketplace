#!/usr/bin/env python3
"""Build one folder that previews several things, with an index page that links to all of them.

Usage:
  preview_hub.py OUT [INPUT ...] [--link LABEL::URL ...] [--title TEXT] [--base-url URL]
  preview_hub.py OUT --remove SLUG [--remove SLUG ...]
  preview_hub.py OUT --list
  preview_hub.py OUT INPUT [...] --watch       build, then rebuild an entry each time its source is saved

  INPUT is a path, or LABEL::PATH to name the entry the way the user names it.

What it does:
  - Converts each INPUT into OUT/<slug>/ so a browser can open it, and writes OUT/index.html,
    the page that lists every entry. OUT is self-contained: serve it (review_server.py OUT, or
    any static server) or publish it.
  - Remembers the entries in OUT/.hub.json. A later run adds to the page or rebuilds the entries
    it is given (same source path = same entry, same link); the others stay as they are.
  - --link adds something that is already viewable elsewhere (a dev server, a PR, a release).

  Format                          Becomes                                   Needs
  .md .markdown                   HTML page                                 pandoc (else plain text in a page)
  .docx .odt .rtf                 HTML page, images kept                    pandoc (else PDF via LibreOffice)
  .pptx .ppt .odp                 one page, a JPEG per slide, #pN anchors   LibreOffice + pdftoppm (PDF only without pdftoppm)
  .xlsx .xlsm                     a page that looks like the spreadsheet    - (formulas saved without results, charts and conditional formatting:
                                                                            Excel on the Windows side of WSL; formulas also LibreOffice Calc)
                                  (sheet tabs, formula bar, every cell commentable, changed cells marked)
  .xls .xlsb .ods                 the same                                  Excel as above, or LibreOffice Calc
  .csv .tsv                       the same, one sheet                       -
  .drawio .dio                    an SVG per page of the file               the draw.io desktop CLI (drawio; xvfb-run where there is no display)
                                  else a page drawn by the draw.io viewer   then the VIEWING browser must reach the viewer script
  .html .htm                      copied as is (relative assets are not)    -
  directory with index.html       copied whole                              -
  .pdf, images, anything else     copied; the link opens the file           -

  On every page made here (not on copied HTML or sites), clicking an image shows it over the whole
  window; the script for it (image_zoom.js) is inlined. review_server.py adds it to any page it serves.

  A deck made with pptx-build has a richer preview (notes, per-slide comments): build it with
  pptx-build's preview_web.sh into a folder and pass that folder as INPUT.

Exit codes: 0 all entries built, 1 at least one input could not be converted (the index is still
written, without it), 2 usage error or an input that does not exist.
Standard library only.
"""
import argparse, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, time

import xlsx_page

HERE = os.path.dirname(os.path.abspath(__file__))
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
MANIFEST = ".hub.json"
CELLS = ".cells.json"  # beside a spreadsheet page: its values, to find what the next build changes
VIEWER = "https://viewer.diagrams.net/js/viewer-static.min.js"
KIND = {".md": "markdown", ".markdown": "markdown", ".docx": "word", ".odt": "word", ".rtf": "word",
        ".pptx": "slides", ".ppt": "slides", ".odp": "slides", ".drawio": "diagram", ".dio": "diagram",
        ".xlsx": "sheet", ".xlsm": "sheet", ".xls": "sheet", ".xlsb": "sheet", ".ods": "sheet", ".csv": "sheet", ".tsv": "sheet",
        ".html": "html", ".htm": "html", ".pdf": "pdf"}
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
PAGE_CSS = """
:root{color-scheme:light dark;--bg:#fafaf8;--fg:#1c1c1a;--mut:#6b6b66;--line:#dcdcd6;--card:#fff;--acc:#1f5fbf}
@media (prefers-color-scheme:dark){:root{--bg:#161616;--fg:#e8e8e4;--mut:#9a9a94;--line:#333;--card:#1f1f1f;--acc:#8ab4f8}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif}
main{max-width:860px;margin:0 auto;padding:28px 16px 64px}h1{font-size:1.5rem;margin:0 0 4px;text-wrap:balance}
.meta{color:var(--mut);font-size:.875rem;margin:0 0 24px}a{color:var(--acc)}
ul.hub{list-style:none;margin:0;padding:0;display:grid;gap:10px}
ul.hub li{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px}
ul.hub a.t{font-weight:600;font-size:1.05rem;text-decoration:none;overflow-wrap:anywhere}ul.hub a.t:hover{text-decoration:underline}
.sub{color:var(--mut);font-size:.8125rem;display:flex;flex-wrap:wrap;gap:4px 12px;margin-top:2px;overflow-wrap:anywhere}
.k{font-size:.75rem;border:1px solid var(--line);border-radius:4px;padding:0 6px;margin-right:8px;color:var(--mut);vertical-align:2px;white-space:nowrap}
.slide{margin:0 0 20px}.slide img{width:100%;height:auto;border:1px solid var(--line);display:block}
.slide img.dg{width:auto;max-width:100%;background:#fff}
.slide h2{font-size:.875rem;color:var(--mut);font-weight:400;margin:0 0 4px}
.note{color:var(--mut);font-size:.875rem}pre.raw{white-space:pre-wrap;overflow-wrap:anywhere}
.mxgraph{max-width:100%;border:1px solid var(--line);background:#fff}
"""


def zoom_script():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "image_zoom.js"), encoding="utf-8") as f:
        return "<script>\n" + f.read() + "</script>\n"


class Skip(Exception):
    """This input cannot be converted here; the message says why."""


def page(title, body, back=True):
    nav = '<p class="meta"><a href="../index.html">&larr; index</a></p>' if back else ""
    return ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>{PAGE_CSS}</style></head>"
            f"<body><main>{nav}{body}</main>{zoom_script() if back else ""}</body></html>\n")


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def run(cmd, cwd=None, timeout=300):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Skip(f"{os.path.basename(cmd[0])} timed out after {timeout}s")
    if r.returncode != 0:
        raise Skip(f"{os.path.basename(cmd[0])} failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def office():
    return shutil.which("soffice") or shutil.which("libreoffice")


def to_pdf(src, outdir, ext="pdf"):
    so = office()
    if not so:
        raise Skip("LibreOffice (soffice) is not installed")
    with tempfile.TemporaryDirectory() as prof:  # own profile: does not collide with an open LibreOffice
        run([so, f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", ext, "--outdir", outdir, src])
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + "." + ext)
    if not os.path.isfile(pdf):
        raise Skip("LibreOffice wrote no " + ext.upper())
    return pdf


BACK = '<p style="font-size:.875rem"><a href="../index.html">&larr; index</a></p>\n'


def pandoc_page(args, out, title, cwd=None):
    """Run pandoc into out/index.html, with the link back to the index above the body and image zoom below."""
    back, zoom = os.path.join(out, ".back.html"), os.path.join(out, ".zoom.html")
    write(back, BACK)
    write(zoom, zoom_script())
    try:
        run([shutil.which("pandoc"), *args, "-t", "html5", "--standalone", "-B", back, "-A", zoom,
             "--metadata", "pagetitle=" + title, "-o", os.path.join(out, "index.html")], cwd=cwd)
    finally:
        os.remove(back)
        os.remove(zoom)


def md_title(src):
    try:
        with open(src, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"#\s+(.+?)\s*#*\s*$", line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def conv_markdown(src, out, title):
    if shutil.which("pandoc"):
        pandoc_page([src, "-f", "markdown", "--embed-resources", "--resource-path", os.path.dirname(src) or "."],
                    out, title)
        return "index.html", ""
    with open(src, encoding="utf-8", errors="replace") as f:
        body = f'<p class="note">pandoc is not installed: shown as plain text.</p><pre class="raw">{html.escape(f.read())}</pre>'
    write(os.path.join(out, "index.html"), page(title, body))
    return "index.html", "plain text (no pandoc)"


def conv_word(src, out, title):
    if shutil.which("pandoc") and src.lower().endswith((".docx", ".odt", ".rtf")):
        pandoc_page([os.path.abspath(src), "--extract-media", "media"], out, title, cwd=out)
        return "index.html", ""
    pdf = to_pdf(src, out)
    os.replace(pdf, os.path.join(out, "document.pdf"))
    return "document.pdf", "PDF (no pandoc)"


def conv_slides(src, out, title):
    with tempfile.TemporaryDirectory() as tmp:
        pdf = to_pdf(src, tmp)
        shutil.copyfile(pdf, os.path.join(out, "deck.pdf"))
        pdftoppm = shutil.which("pdftoppm")
        if not pdftoppm:
            return "deck.pdf", "PDF (no pdftoppm)"
        os.makedirs(os.path.join(out, "img"), exist_ok=True)
        run([pdftoppm, "-jpeg", "-jpegopt", "quality=78", "-r", "110", pdf, os.path.join(tmp, "s")])
        shots = sorted(f for f in os.listdir(tmp) if f.startswith("s-") and f.endswith(".jpg"))
        if not shots:
            raise Skip("pdftoppm wrote no images")
        body = [f"<h1>{html.escape(title)}</h1>",
                f'<p class="meta">{len(shots)} slides &middot; <a href="deck.pdf">PDF</a></p>']
        for n, f in enumerate(shots, 1):
            name = "s-%03d.jpg" % n
            shutil.copyfile(os.path.join(tmp, f), os.path.join(out, "img", name))
            body.append(f'<section class="slide" id="p{n}" data-cid="p{n}" data-clabel="p{n}">'
                        f'<h2><a href="#p{n}">p{n}</a></h2><img src="img/{name}" alt="slide {n}" loading="lazy"></section>')
    write(os.path.join(out, "index.html"), page(title, "\n".join(body)))
    return "index.html", f"{len(shots)} slides"


def excel_calc(src, tmp):
    """On WSL with Excel on the Windows side: (computed copy, {(sheet number, chart number): png}, conditional colours). None without Excel."""
    ps = shutil.which("powershell.exe") or POWERSHELL  # Windows folders are not always on PATH
    if not os.path.isfile(ps) or not shutil.which("wslpath") or not any(
            os.path.isfile(f"/mnt/c/{d}/Microsoft Office/root/Office16/EXCEL.EXE") for d in ("Program Files", "Program Files (x86)")):
        return None
    ask = [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    win = lambda p: run(["wslpath", "-w", p]).stdout.strip()
    base = run([*ask, "-Command", "[IO.Path]::GetTempPath()"], timeout=60).stdout.strip()
    work = tempfile.mkdtemp(prefix="preview-hub-", dir=run(["wslpath", "-u", base]).stdout.strip())
    try:  # Excel gets a copy on the Windows disk under a plain name
        for a, b in ((src, "in" + os.path.splitext(src)[1].lower()), (os.path.join(HERE, "excel_calc.ps1"), "calc.ps1")):
            shutil.copyfile(a, os.path.join(work, b))
        w = win(work)
        run([*ask, "-File", w + "\\calc.ps1", "-In", w + "\\in" + os.path.splitext(src)[1].lower(), "-Dir", w], timeout=120)
        shutil.copyfile(os.path.join(work, "calc.xlsx"), os.path.join(tmp, "calc.xlsx"))
        charts = {}
        for f in os.listdir(work):
            m = re.fullmatch(r"chart-(\d+)-(\d+)\.png", f)
            if m:
                with open(os.path.join(work, f), "rb") as fh:
                    charts[int(m.group(1)), int(m.group(2))] = fh.read()
        with open(os.path.join(work, "cf.tsv"), encoding="utf-8") as fh:
            return os.path.join(tmp, "calc.xlsx"), charts, [ln.rstrip("\r\n").split("\t") for ln in fh if ln.strip()]
    finally:
        shutil.rmtree(work, ignore_errors=True)


def compute(src, tmp, excel):
    """A copy of the workbook with every formula computed, by Excel or LibreOffice, and the charts Excel drew."""
    why = ""
    if excel:
        try:
            got = excel_calc(src, tmp)
            if got:
                return got
        except (Skip, OSError) as e:
            why = f" (Excel: {e})"
    try:
        return to_pdf(src, tmp, "xlsx"), {}, []
    except Skip as e:
        raise Skip(str(e) + why)


def conv_sheet(src, out, title, prev, max_rows, excel):
    """prev: the folder of the previous build, whose cell values tell what changed since."""
    low = src.lower()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            if low.endswith((".csv", ".tsv")):
                book = xlsx_page.read_csv(src)
            elif low.endswith((".xlsx", ".xlsm")):
                book = xlsx_page.read_xlsx(src)
                # saved by a library: formulas are there, their results are not. Charts need Excel to draw them
                if book.missing() or (excel and any(s.cf or any(k == "chart" for _, k, _ in s.floats) for s in book.sheets)):
                    calc, drawn = {}, ({}, [])
                    try:
                        path, charts, colours = compute(src, tmp, excel)
                        calc = {s.name: s for s in xlsx_page.read_xlsx(path).sheets}
                        drawn = (charts, colours)
                    except (Skip, xlsx_page.BadBook) as e:  # the page then shows the formulas and says so
                        print(f"preview_hub: formulas not computed: {e}", file=sys.stderr)
                    for s in book.sheets:
                        for k, c in s.cells.items():
                            v = calc[s.name].cells.get(k) if c.f and s.name in calc else None
                            if v is not None:
                                c.text, c.num, c.color, c.missing = v.text, v.num, v.color, v.missing
                    book.add_charts(drawn[0])
                    book.add_colours(drawn[1])
            else:
                path, charts, colours = compute(src, tmp, excel)
                book = xlsx_page.read_xlsx(path)
                book.add_charts(charts)
                book.add_colours(colours)
    except xlsx_page.BadBook as e:
        raise Skip(str(e))
    state = os.path.join(prev, CELLS)
    try:
        with open(state, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    text, cells, warn = xlsx_page.render(book, title, out, max_rows, stamp=stamp)
    changes, since = xlsx_page.diff(old["cells"], cells) if old else [], stamp
    if old and not changes:  # nothing new in the cells: keep pointing at the last real change
        changes, since = old["changes"], old["since"]
    if changes:
        text = xlsx_page.render(book, title, out, max_rows, changes=changes, stamp=since)[0]
    head, end, rest = text.rpartition("</body>")
    write(os.path.join(out, "index.html"), head + zoom_script() + end + rest)
    write(os.path.join(out, CELLS), json.dumps({"cells": cells, "changes": changes, "since": since}, ensure_ascii=False))
    return "index.html", "; ".join([f"{len(book.sheets)} sheet(s)"] + warn)


def drawio_cli():
    exe = shutil.which("drawio") or shutil.which("draw.io")
    if not exe:
        return None
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        xvfb = shutil.which("xvfb-run")  # the desktop app needs a display even to export
        if xvfb:
            return [xvfb, "-a", exe]
    return [exe]


def diagram_svgs(cli, src, out, names):
    """Export every page with the draw.io desktop CLI. Returns the pages written, as (n, name, file)."""
    done = []
    for n, name in enumerate(names, 1):
        f = "page-%d.svg" % n
        try:
            run([*cli, "-x", "-f", "svg", "-p", str(n), "-o", os.path.join(out, f), src], timeout=120)
        except Skip:
            continue
        if os.path.isfile(os.path.join(out, f)) and os.path.getsize(os.path.join(out, f)):
            done.append((n, name, f))
    return done


def conv_diagram(src, out, title, viewer, mode):
    with open(src, encoding="utf-8", errors="replace") as f:
        xml = f.read()
    if "<mxfile" not in xml and "<mxGraphModel" not in xml:
        raise Skip("not a draw.io file (no <mxfile> or <mxGraphModel>)")
    names = [html.unescape(m) for m in re.findall(r'<diagram\b[^>]*?\bname="([^"]*)"', xml)]
    names += ["" for _ in range(len(re.findall(r"<diagram\b", xml)) - len(names))]
    names = names or [""]
    shutil.copyfile(src, os.path.join(out, "source.drawio"))
    head = (f"<h1>{html.escape(title)}</h1>"
            f'<p class="meta">{len(names)} page(s) &middot; <a href="source.drawio" download>.drawio</a></p>')
    cli = drawio_cli() if mode != "viewer" else None
    if mode == "svg" and not cli:
        raise Skip("the draw.io desktop CLI (drawio) is not installed")
    svgs = diagram_svgs(cli, src, out, names) if cli else []
    if mode == "svg" and len(svgs) < len(names):
        raise Skip(f"draw.io exported {len(svgs)} of {len(names)} page(s)")
    if len(svgs) == len(names):  # every page as a file: nothing is fetched when the page is read
        body = [head]
        for n, name, f in svgs:
            label = name or "page %d" % n
            body.append(f'<section class="slide" id="p{n}" data-cid="p{n}" data-clabel="{html.escape(label, quote=True)}">'
                        f'<h2><a href="#p{n}">{html.escape(label)}</a> &middot; <a href="{f}">SVG</a></h2>'
                        f'<img class="dg" src="{f}" alt="{html.escape(label, quote=True)}"></section>')
        write(os.path.join(out, "index.html"), page(title, "\n".join(body)))
        return "index.html", f"{len(names)} page(s)"
    for _, _, f in svgs:  # a partial export would show a diagram with pages missing: draw all of it online
        os.remove(os.path.join(out, f))
    cfg = {"highlight": "#1f5fbf", "nav": True, "resize": True, "lightbox": False,
           "toolbar": "pages zoom layers lightbox", "xml": xml}
    body = (head + f'<div class="mxgraph" data-mxgraph="{html.escape(json.dumps(cfg), quote=True)}"></div>'
            f'<noscript><p class="note">The diagram is drawn by a script.</p></noscript>'
            f'<p class="note">Drawn by the draw.io viewer loaded from {html.escape(viewer)}. '
            f'If the area above stays empty, this browser cannot reach it.</p>'
            f'<script src="{html.escape(viewer, quote=True)}"></script>')
    write(os.path.join(out, "index.html"), page(title, body))
    return "index.html", f"{len(names)} page(s), needs the online viewer"


def kind_of(src):
    if os.path.isdir(src):
        return "site"
    low = src.lower()
    if low.endswith((".drawio.svg", ".drawio.png")):
        return "image"
    ext = os.path.splitext(low)[1]
    return KIND.get(ext) or ("image" if ext in IMAGES else "file")


def convert(src, out, title, viewer, mode="auto", prev="", max_rows=xlsx_page.MAX_ROWS, excel=True):
    """Fill the empty directory `out`; return (file to link inside it, note)."""
    k = kind_of(src)
    if k == "site":
        if not os.path.isfile(os.path.join(src, "index.html")):
            raise Skip("the directory has no index.html")
        shutil.copytree(src, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".*"))
        return "index.html", ""
    if k == "markdown":
        return conv_markdown(src, out, title)
    if k == "word":
        return conv_word(src, out, title)
    if k == "slides":
        return conv_slides(src, out, title)
    if k == "sheet":
        return conv_sheet(src, out, title, prev, max_rows, excel)
    if k == "diagram":
        return conv_diagram(src, out, title, viewer, mode)
    name = "index.html" if k == "html" else re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(src)).lstrip(".") or "file"
    shutil.copyfile(src, os.path.join(out, name))
    return name, ""


def slug_for(src, taken):
    stem, ext = os.path.splitext(os.path.basename(src.rstrip("/")))
    base = re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-").lower()[:40] or "item"
    s = base + ("-" + ext[1:].lower() if ext else "")
    if s in taken:
        s += "-" + hashlib.sha1(src.encode()).hexdigest()[:6]
    return s


def load(out):
    try:
        with open(os.path.join(out, MANIFEST), encoding="utf-8") as f:
            d = json.load(f)
        assert isinstance(d.get("entries"), list)
        return d
    except (OSError, ValueError, AssertionError, AttributeError):
        return {"title": "", "entries": []}


def write_index(out, man):
    ja = re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", man["title"] + "".join(e["title"] for e in man["entries"]))
    words = ("件", "更新", "元") if ja else ("items", "updated", "from")
    rows = []
    for e in man["entries"]:
        sub = [f'<span>{words[2]} {html.escape(e["source"])}</span>' if e.get("source") else "",
               f'<span>{words[1]} {html.escape(e["built"])}</span>',
               f'<span>{html.escape(e["note"])}</span>' if e.get("note") else ""]
        ext = ' rel="noopener"' if e["kind"] == "link" else ""
        rows.append(f'<li data-cid="{html.escape(e["slug"], quote=True)}" data-clabel="{html.escape(e["title"], quote=True)}">'
                    f'<span class="k">{html.escape(e["kind"])}</span>'
                    f'<a class="t" href="{html.escape(e["href"], quote=True)}"{ext}>{html.escape(e["title"])}</a>'
                    f'<div class="sub">{"".join(sub)}</div></li>')
    title = man["title"] or ("プレビュー一覧" if ja else "Previews")
    body = (f"<h1>{html.escape(title)}</h1>"
            f'<p class="meta">{len(rows)} {words[0]} &middot; {words[1]} {html.escape(man["updated"])}</p>'
            f'<ul class="hub">{"".join(rows)}</ul>')
    write(os.path.join(out, "index.html"), page(title, body, back=False))


def split_label(arg):
    if "::" in arg:
        label, rest = arg.split("::", 1)
        return label.strip(), rest
    return "", arg


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("inputs", nargs="*")
    ap.add_argument("--link", action="append", default=[], metavar="LABEL::URL")
    ap.add_argument("--remove", action="append", default=[], metavar="SLUG")
    ap.add_argument("--title")
    ap.add_argument("--base-url", help="prefix for the printed links, e.g. http://100.64.0.5:8790")
    ap.add_argument("--drawio-viewer", default=VIEWER, help="URL of the draw.io viewer script")
    ap.add_argument("--drawio", choices=("auto", "svg", "viewer"), default="auto",
                    help="auto: SVG when the drawio CLI is installed, else the online viewer")
    ap.add_argument("--max-rows", type=int, default=xlsx_page.MAX_ROWS, help="rows drawn per sheet (default %(default)s)")
    ap.add_argument("--no-excel", action="store_true", help="on WSL: do not start Excel on the Windows side")
    ap.add_argument("--watch", action="store_true", help="keep running; rebuild an entry when its source file is saved")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)

    out = os.path.abspath(a.out)
    man = load(out)
    if a.list:
        return report(man, a.base_url)
    if not (a.inputs or a.link or a.remove or a.title is not None):
        print("preview_hub: nothing to do: give an INPUT, --link, --remove or --list", file=sys.stderr)
        return 2
    if a.watch and not a.inputs:
        print("preview_hub: --watch needs an INPUT to watch", file=sys.stderr)
        return 2
    if a.max_rows < 1:
        print("preview_hub: --max-rows wants a positive number", file=sys.stderr)
        return 2
    jobs = []
    for raw in a.inputs:
        label, p = split_label(raw)
        if not os.path.exists(p):
            print(f"preview_hub: no such file or directory: {p}", file=sys.stderr)
            return 2
        src = os.path.abspath(p)
        if src == out or out.startswith(src + os.sep):
            print(f"preview_hub: OUT is inside the input {p}", file=sys.stderr)
            return 2
        jobs.append((label, src))
    links = []
    for raw in a.link:
        label, url = split_label(raw)
        if not label or not re.match(r"https?://", url):
            print(f"preview_hub: --link wants LABEL::http(s)://..., got {raw!r}", file=sys.stderr)
            return 2
        links.append((label, url))
    known = {e["slug"] for e in man["entries"]}
    for s in a.remove:
        if s not in known:
            print(f"preview_hub: no entry with slug {s!r} (see --list)", file=sys.stderr)
            return 2

    os.makedirs(out, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M")
    entries = [e for e in man["entries"] if e["slug"] not in a.remove]
    for s in a.remove:
        d = os.path.join(out, s)
        if os.path.isdir(d) and os.path.dirname(d) == out:
            shutil.rmtree(d)
    failed = []
    for label, src in jobs:
        old = next((e for e in entries if e.get("path") == src), None)
        slug = old["slug"] if old else slug_for(src, {e["slug"] for e in entries} | {"index.html"})
        title = label or (old or {}).get("label") or (md_title(src) if kind_of(src) == "markdown" else None) \
            or os.path.basename(src.rstrip("/"))
        tmp = tempfile.mkdtemp(prefix=".build-", dir=out)
        try:
            name, note = convert(src, tmp, title, a.drawio_viewer, a.drawio, os.path.join(out, slug), a.max_rows, not a.no_excel)
        except (Skip, OSError) as e:
            shutil.rmtree(tmp, ignore_errors=True)
            failed.append((src, str(e)))
            continue
        dest = os.path.join(out, slug)
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.replace(tmp, dest)
        os.chmod(dest, 0o755)
        e = {"slug": slug, "title": title, "label": label or (old or {}).get("label", ""), "kind": kind_of(src),
             "source": os.path.basename(src.rstrip("/")), "path": src,
             "href": slug + "/" + ("" if name == "index.html" else name), "built": stamp, "note": note}
        if old:
            entries[entries.index(old)] = e
        else:
            entries.append(e)
    for label, url in links:
        old = next((e for e in entries if e["kind"] == "link" and e["href"] == url), None)
        e = {"slug": old["slug"] if old else "link-" + hashlib.sha1(url.encode()).hexdigest()[:8],
             "title": label, "label": label, "kind": "link", "source": "", "path": "", "href": url,
             "built": stamp, "note": ""}
        if old:
            entries[entries.index(old)] = e
        else:
            entries.append(e)

    man = {"title": a.title if a.title is not None else man.get("title", ""), "updated": stamp, "entries": entries}
    write(os.path.join(out, MANIFEST), json.dumps(man, ensure_ascii=False, indent=1) + "\n")
    write_index(out, man)
    report(man, a.base_url)
    for src, why in failed:
        print(f"preview_hub: NOT built: {src}: {why}", file=sys.stderr)
    code = 1 if failed else 0
    if a.watch:
        return watch(out, [src for _, src in jobs], ["--drawio", a.drawio, "--drawio-viewer", a.drawio_viewer,
                                                     "--max-rows", str(a.max_rows)] + ["--no-excel"] * a.no_excel + (["--base-url", a.base_url] if a.base_url else []))
    return code


def watch(out, sources, flags):
    """Rebuild an entry once its source has changed and then stayed the same for one look (a save is over)."""
    def look(p):
        try:
            st = os.stat(p)
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None  # an editor swaps files while saving
    built = {p: look(p) for p in sources}
    last = dict(built)
    print("watching " + ", ".join(sources), flush=True)
    try:
        while True:
            time.sleep(1)
            for p in sources:
                now = look(p)
                if now and now != built[p] and now == last[p]:
                    built[p] = now
                    main([out, p, *flags])
                    sys.stdout.flush()
                last[p] = now
    except KeyboardInterrupt:
        return 0


def report(man, base):
    base = (base.rstrip("/") + "/") if base else ""
    print(f"index\t{base}index.html" if base else "index\tindex.html")
    for e in man["entries"]:
        href = e["href"] if e["kind"] == "link" else base + e["href"]
        print(f'{e["slug"]}\t{e["kind"]}\t{e["title"]}\t{href}')
    return 0


if __name__ == "__main__":
    sys.exit(main())
