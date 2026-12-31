#!/usr/bin/env python3
"""validate_deck.py — structure / logic / narrative checks for a deck spec.

A deck can render cleanly and still fail to *argue*. This tool reviews the spec
the way a good editor reviews a draft, in two layers:

  1. Mechanical lint (deterministic): action titles present, one-message-per-slide
     density, sources on data claims, section structure, duplicate titles, and the
     same overflow estimate the renderer uses. Each is a finding with a severity.

  2. Narrative spine: prints the title-only "ghost deck" — every slide's title in
     order, grouped by section. Reading the spine end-to-end is the cross-slide
     check no linter can do: does the storyline hold, do the section titles support
     their section, does the close deliver the open's promise, do any claims
     contradict? Judge it against references/narrative-and-logic.md.

Usage:
  python3 validate_deck.py SPEC.yaml            # report + spine, exit!=0 on ERROR
  python3 validate_deck.py SPEC.yaml --strict   # WARN also fails
  python3 validate_deck.py SPEC.yaml --json      # machine-readable findings + spine

Reuses build_deck's loaders/estimators so findings match what the renderer does.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_deck as B  # noqa: E402  — reuse spec/theme/grid/estimators

# A data claim worth a source: a NUMBER carrying a unit/magnitude (percent,
# currency, points, multiples, counts) — not every stray digit like "3つ" or
# "2026年" or "Q2", which would flag prose that makes no quantitative claim.
DATA_RE = re.compile(
    r"\d+(?:\.\d+)?\s*[%％]"            # 18% / 4.2 %
    r"|[¥$＄]\s*\d|\d+\s*(?:円|ドル)"   # ¥1000 / $5 / 100円
    r"|\d+(?:\.\d+)?\s*(?:pt|ppt|ポイント|倍|割|億|万|兆|件|社|人|名|時間|日|週|ヶ月|か月)"
    r"|\d+(?:\.\d+)?\s*[x×]\b",
    re.I)
# Sentence-like cues that suggest a title asserts something (an action title)
# rather than naming a topic: punctuation, particles, or predicate endings.
ASSERT_RE = re.compile(
    r"[、。，．:：!！?？%％]|[はがをにへとでもや]|する|した|して|れる|られる|"
    r"ない|べき|だ$|である|った|increase|grow|grew|fall|fell|rose|drove|wins?|"
    r"should|will|is|are|was|were|up|down", re.I)

CONTENT_TYPES = {"bullets", "two_col", "big_number", "image", "table", "chart",
                 "cards", "steps", "matrix", "split", "lead", "panels", "figure",
                 "dashboard", "decision"}
FIGURE_KINDS = ("stacked_bar", "staircase", "flow", "chips", "diagram", "tiles", "timeline",
                "cycle", "matrix", "bands", "stack", "pyramid", "funnel", "venn", "tree", "hub",
                "swimlane", "before_after")
NODE_TONES = ("outline", "light", "accent", "dark", "none")
ROUTES = ("elbow", "hv", "vh")
# Deck-level tells: the habits that make a generated deck recognisable as one.
# None of them is wrong on a single slide; all of them are wrong as a pattern.
LABEL_COLON_RE = re.compile(r"^[^:：]{1,14}[:：]\s*\S")
ARROW_DASH_RE = re.compile(r"[→⇒➡—–]")
LEAD_WIDTH = 60
# Types that carry their own claim line (statement/quote/big_number), are a picture, or have a
# lead rule of their own (decision / lead). Everything else answers "so what?" with `lead:`.
NO_LEAD_TYPES = {"title", "section", "statement", "quote", "blank", "big_number", "image",
                 "lead", "decision"}
# `brief:` — the argument of one slide, written before it is drawn.
BRIEF_STEPS = (2, 4)          # provisional: few enough to be followed, enough to be an argument
BRIEF_CLAIM_WIDTH = 60
# Keys whose strings are not read by the audience (or are not words).
_UNSEEN_KEYS = {"notes", "source", "brief", "type", "kind", "id", "from", "to", "tone", "color",
                "label_color", "route", "image", "image_kind", "layout", "align", "shape",
                "arrows", "direction", "emphasis", "highlight", "presenter", "affiliation"}
# A picture of text cannot be edited. These extensions are what photographs and
# screenshots come as; anything else is probably a drawing and gets asked about.
PHOTO_EXT = {".jpg", ".jpeg", ".heic", ".heif"}
IMAGE_KINDS = ("photo", "screenshot", "external")
NATIVE_HINT = ("build it as a native figure instead: `type: figure` with `figure: {kind: "
               "diagram | flow | staircase | stacked_bar | chips | cycle | matrix | bands | stack | pyramid | "
               "funnel | venn | tree | hub | swimlane | before_after}`, `split` with `figure:`, "
               "or a panels figure — then every label stays editable text")


def _check_figure(fig, i, add, where):
    """A native figure spec: a known kind; for `diagram`, nodes with labels and
    edges that name real nodes."""
    if not isinstance(fig, dict) or not fig.get("kind"):
        add(ERROR, i, "%s has no `figure.kind` — one of %s" % (where, " / ".join(FIGURE_KINDS)))
        return
    if fig["kind"] not in FIGURE_KINDS:
        add(ERROR, i, "%s figure kind %r is not one of %s"
            % (where, fig["kind"], " / ".join(FIGURE_KINDS)))
        return
    if fig["kind"] == "diagram":
        nodes = fig.get("nodes") or []
        if len(nodes) < 2:
            add(ERROR, i, "%s diagram has %d node(s) — a diagram relates at least two things"
                % (where, len(nodes)))
        ids = []
        for k, n in enumerate(nodes):
            if not isinstance(n, dict) or not n.get("label"):
                add(WARN, i, "%s diagram node %d has no `label` — an unlabeled box says nothing"
                    % (where, k + 1))
            ids.append(str((n or {}).get("id", k)))
        dup = {x for x in ids if ids.count(x) > 1}
        if dup:
            add(ERROR, i, "%s diagram node ids repeat: %s" % (where, ", ".join(sorted(dup))))
        ids += [str(g["id"]) for g in fig.get("groups") or [] if isinstance(g, dict) and g.get("id")]
        for e in fig.get("edges") or []:
            if isinstance(e, dict) and e.get("route") not in (None,) + ROUTES:
                add(ERROR, i, "%s diagram edge route %r is not one of %s"
                    % (where, e.get("route"), " / ".join(ROUTES)))
            for end in ("from", "to"):
                if str((e or {}).get(end)) not in ids:
                    add(ERROR, i, "%s diagram edge names unknown node %r — ids are %s"
                        % (where, (e or {}).get(end), ", ".join(ids)))
    if fig["kind"] in ("flow", "staircase", "chips", "timeline") and len(fig.get("items") or []) < 2:
        add(WARN, i, "%s %s has fewer than 2 items" % (where, fig["kind"]))
    if fig["kind"] == "timeline":
        for k, it in enumerate(fig.get("items") or []):
            if isinstance(it, dict) and not it.get("label"):
                add(WARN, i, "%s timeline item %d has no `label`" % (where, k + 1))
    if fig["kind"] == "tiles":
        _check_tiles(fig.get("items"), i, add, where)
    if fig["kind"] == "stacked_bar" and not fig.get("segments"):
        add(ERROR, i, "%s stacked_bar has no `segments`" % where)
    if fig.get("align") not in (None, "left", "center"):
        add(ERROR, i, "%s figure align %r is not left / center" % (where, fig.get("align")))
    if fig["kind"] == "cycle":
        items = fig.get("items") or []
        if not 3 <= len(items) <= 8:
            add(ERROR, i, "%s cycle has %d step(s) — a loop needs 3 to 8 (two steps are a "
                "back-and-forth: use a diagram with two edges)" % (where, len(items)))
    if fig["kind"] == "matrix":
        cols, rows = fig.get("columns") or [], fig.get("rows") or []
        if not rows:
            add(ERROR, i, "%s matrix has no `rows`" % where)
        marks = {str(m.get("mark")) for m in fig.get("marks") or [] if isinstance(m, dict)}
        for m in fig.get("marks") or []:
            if isinstance(m, dict) and m.get("tone", "outline") not in NODE_TONES:
                add(ERROR, i, "%s matrix mark %r has tone %r — one of %s"
                    % (where, m.get("mark"), m.get("tone"), " / ".join(NODE_TONES)))
        for r, row in enumerate(rows):
            cells = (row or {}).get("cells") or [] if isinstance(row, dict) else []
            if cols and len(cells) != len(cols):
                add(ERROR, i, "%s matrix row %d (%s) has %d cell(s) for %d column(s)"
                    % (where, r + 1, (row or {}).get("label", ""), len(cells), len(cols)))
            for cell in cells:
                if (isinstance(cell, dict) and cell.get("mark") is not None and marks
                        and str(cell["mark"]) not in marks):
                    add(WARN, i, "%s matrix cell mark %r is not in `marks` — it draws plain, "
                        "and the legend will not explain it" % (where, cell["mark"]))
        if fig.get("legend") is True and not any(
                isinstance(m, dict) and m.get("label") for m in fig.get("marks") or []):
            add(WARN, i, "%s matrix `legend: true` but no mark has a `label` — nothing to show"
                % where)
    if fig["kind"] == "bands":
        bands = fig.get("bands") or []
        if len(bands) < 2:
            add(ERROR, i, "%s bands has %d band(s) — layers need at least two" % (where, len(bands)))
        for b, band in enumerate(bands):
            if not isinstance(band, dict) or not band.get("label"):
                add(WARN, i, "%s band %d has no `label` — the left cell names the layer"
                    % (where, b + 1))
    if fig["kind"] == "stack":
        parts = fig.get("parts") or []
        if len(parts) < 2:
            add(ERROR, i, "%s stack has %d part(s) — stack two or more figures" % (where, len(parts)))
        for k, p in enumerate(parts):
            if isinstance(p, dict) and p.get("kind") == "stack":
                add(ERROR, i, "%s stack part %d is itself a stack — flatten it" % (where, k + 1))
            else:
                _check_figure(p, i, add, "%s stack part %d" % (where, k + 1))
    _check_pattern_kinds(fig, i, add, where)
    _pattern_hints(fig, i, add, where)
    lg = fig.get("legend")
    if isinstance(lg, list):
        for k, it in enumerate(lg):
            if not isinstance(it, dict) or not it.get("label"):
                add(WARN, i, "%s legend item %d has no `label`" % (where, k + 1))


def _labels_of(items):
    return [it if isinstance(it, dict) else {"label": str(it)} for it in items or []]


def _check_pattern_kinds(fig, i, add, where):
    """The kinds added for the figure-pattern catalog (2.16)."""
    k = fig["kind"]
    if k in ("pyramid", "funnel"):
        items = _labels_of(fig.get("items"))
        if len(items) < 2:
            add(ERROR, i, "%s %s has %d level(s) — it needs at least two" % (where, k, len(items)))
        elif len(items) > 6:
            add(WARN, i, "%s %s has %d levels — past six the levels are too thin to read; "
                "group them" % (where, k, len(items)))
    if k == "venn":
        sets = _labels_of(fig.get("sets"))
        if len(sets) not in (2, 3):
            add(ERROR, i, "%s venn has %d set(s) — it draws 2 or 3 (more overlaps cannot be "
                "read; use a matrix)" % (where, len(sets)))
    if k == "tree":
        root = fig.get("root")
        if not isinstance(root, dict) or not root.get("label"):
            add(ERROR, i, "%s tree has no `root: {label, children}`" % where)
        elif not root.get("children"):
            add(ERROR, i, "%s tree root has no `children` — a tree breaks one thing down" % where)
        if fig.get("direction") not in (None, "right", "down", "left"):
            add(ERROR, i, "%s tree direction %r is not right / down / left"
                % (where, fig.get("direction")))
        if fig.get("arrows") not in (None, "none", "out", "in"):
            add(ERROR, i, "%s tree arrows %r is not none / out / in" % (where, fig.get("arrows")))
    if k == "hub":
        ctr = fig.get("center")
        if not ctr or (isinstance(ctr, dict) and not ctr.get("label")):
            add(ERROR, i, "%s hub has no `center` — the hub is the point of the figure" % where)
        n = len(fig.get("items") or [])
        if not 3 <= n <= 10:
            add(ERROR, i, "%s hub has %d spoke(s) — it draws 3 to 10" % (where, n))
        if fig.get("arrows") not in (None, "none", "out", "in", "both"):
            add(ERROR, i, "%s hub arrows %r is not none / out / in / both" % (where, fig.get("arrows")))
    if k == "swimlane":
        lanes = _labels_of(fig.get("lanes"))
        if len(lanes) < 2:
            add(ERROR, i, "%s swimlane has %d lane(s) — who-does-what needs two actors or more"
                % (where, len(lanes)))
        names = set()
        for n_, ln in enumerate(lanes):
            names.update({str(ln.get("id", ln.get("label", n_))), str(n_)})
        ids = []
        for n_, st in enumerate(fig.get("steps") or []):
            st = st if isinstance(st, dict) else {}
            ids.append(str(st.get("id", n_)))
            if str(st.get("lane", 0)) not in names:
                add(ERROR, i, "%s swimlane step %r names unknown lane %r"
                    % (where, st.get("id", n_), st.get("lane")))
        for e in fig.get("edges") or []:
            for end in ("from", "to"):
                if str((e or {}).get(end)) not in ids:
                    add(ERROR, i, "%s swimlane edge names unknown step %r" % (where, (e or {}).get(end)))
            if isinstance(e, dict) and e.get("route") not in (None,) + ROUTES:
                add(ERROR, i, "%s swimlane edge route %r is not one of %s"
                    % (where, e.get("route"), " / ".join(ROUTES)))
    if k == "before_after":
        b, a = fig.get("before") or {}, fig.get("after") or {}
        if not b.get("items") or not a.get("items"):
            add(ERROR, i, "%s before_after needs `before.items` and `after.items`" % where)
        elif fig.get("pairs") and len(b["items"]) != len(a["items"]):
            add(ERROR, i, "%s before_after `pairs: true` but before has %d item(s) and after %d — "
                "each row maps one to one" % (where, len(b["items"]), len(a["items"])))


HINT = "pattern hint:"


def _ring(nodes, edges):
    """The first directed cycle of 3 or more nodes in the edges, or None."""
    out = {}
    for a, b in edges:
        out.setdefault(a, []).append(b)
    best = None
    for start in nodes:
        stack = [(start, [start])]
        while stack:
            cur, path = stack.pop()
            for nx in out.get(cur, []):
                if nx == start and len(path) >= 3:
                    if best is None or len(path) > len(best):
                        best = path
                elif nx not in path and len(path) < 9:
                    stack.append((nx, path + [nx]))
        if best:
            return best
    return best


def _pattern_hints(fig, i, add, where):
    """Light hints that a diagram's shape matches a named pattern the catalog
    draws better (references/figure-patterns/). INFO, never a failure: the
    author may have a reason. Each hint names the pattern and the query to run."""
    if fig.get("kind") != "diagram":
        return
    nodes = [n for n in fig.get("nodes") or [] if isinstance(n, dict)]
    ids = [str(n.get("id", k)) for k, n in enumerate(nodes)]
    pos = {str(n.get("id", k)): (int(n.get("col", 0)), int(n.get("row", 0)))
           for k, n in enumerate(nodes)}
    edges = [(str(e.get("from")), str(e.get("to"))) for e in fig.get("edges") or []
             if isinstance(e, dict) and str(e.get("from")) in pos and str(e.get("to")) in pos]
    # 1. a loop drawn as a line
    ring = _ring(ids, edges)
    if ring:
        rows = {pos[n][1] for n in ring}
        cols = {pos[n][0] for n in ring}
        if len(rows) == 1 or len(cols) == 1:
            add(INFO, i, "%s %s the edges form a loop (%s → back) but the boxes stand in one line, "
                "so the return arrow runs across the others — a loop reads as one on a ring: "
                "`kind: cycle` (find_pattern.py \"循環\" / \"cycle\")"
                % (HINT, where, " → ".join(ring)))
    # 2. rows of boxes that repeat one column structure, with no arrows: a table
    if not edges and len(nodes) >= 6 and not fig.get("groups"):
        sig = {}
        for n in nodes:
            sig.setdefault(int(n.get("row", 0)), []).append((int(n.get("col", 0)),
                                                             int(n.get("colspan", 1))))
        shapes = [tuple(sorted(v)) for v in sig.values() if len(v) >= 3]
        common = max(set(shapes), key=shapes.count) if shapes else ()
        # a table is not ragged: lists of different lengths under column heads are
        # groups (cards), not a grid, so a short row below the head rules it out
        body = [len(v) for r, v in sorted(sig.items())][1:]
        ragged = any(k < len(common) - 1 for k in body)
        if shapes and shapes.count(common) >= 3 and not ragged:
            add(INFO, i, "%s %s %d rows of boxes repeat the same %d columns with no arrows — that "
                "is a table; `kind: matrix` gives it a header row, row labels and one look per "
                "value (find_pattern.py \"比べる\" / \"compare\")"
                % (HINT, where, shapes.count(common), len(common)))
    # 3. one node joined to everything, and nothing else joined
    if len(edges) >= 4:
        deg = {}
        for a, b in edges:
            deg[a] = deg.get(a, 0) + 1
            deg[b] = deg.get(b, 0) + 1
        top = max(deg, key=deg.get)
        if deg[top] == len(edges) and len(deg) - 1 >= 4 and len(deg) == len(ids):
            add(INFO, i, "%s %s every edge touches %r — a hub with spokes; `kind: hub` places "
                "the others around it evenly (find_pattern.py \"中心\" / \"hub\")"
                % (HINT, where, top))
    # 4. fills used as categories without a key. One accent box is emphasis, a column
    #    of dark boxes is a heading row; fills that recur scattered over the grid read
    #    as categories, and with three of them the reader has to guess what they are.
    spots = {}
    for n in nodes:
        spots.setdefault(n.get("tone", "outline"), []).append((int(n.get("col", 0)),
                                                                int(n.get("row", 0))))
    cats = [t for t in ("light", "accent", "dark") if len(spots.get(t, [])) >= 2
            and len({c for c, _ in spots[t]}) > 1 and len({r for _, r in spots[t]}) > 1]
    if len(cats) >= 3 and not fig.get("legend"):
        add(INFO, i, "%s %s three fills recur across rows and columns (%s) with no `legend` — "
            "scattered fills read as categories; add a `legend` that says what each means, or "
            "keep one accent for the point and one fill for structure"
            % (HINT, where, ", ".join("%s ×%d" % (t, len(spots[t])) for t in cats)))


def _check_tiles(items, i, add, where):
    items = items or []
    if not 2 <= len(items) <= 6:
        add(ERROR, i, "%s has %d tile(s) — 2 to 6 numbers fit one row; more is a table"
            % (where, len(items)))
    for k, it in enumerate(items):
        if not isinstance(it, dict) or it.get("number") in (None, ""):
            add(ERROR, i, "%s tile %d has no `number` — a tile is a number with its label" % (where, k + 1))
        elif not it.get("label"):
            add(WARN, i, "%s tile %d has no `label` — a number without its name" % (where, k + 1))


def _check_image(s, i, add):
    """Is this picture a photograph, or a drawing whose text is now pixels?"""
    kind = s.get("image_kind")
    path = str(s.get("image") or "")
    ext = os.path.splitext(path)[1].lower()
    if kind == "drawing":
        add(ERROR, i, "`image_kind: drawing` — a diagram pasted as a picture cannot be edited; "
            + NATIVE_HINT)
    elif kind in IMAGE_KINDS:
        return
    elif kind is not None:
        add(WARN, i, "`image_kind: %r` is not one of %s / drawing" % (kind, " / ".join(IMAGE_KINDS)))
    elif ext not in PHOTO_EXT:
        add(WARN, i, "image %r (%s) looks like a drawing, not a photograph — if you drew it, %s; "
                     "if it is a photo, screenshot or someone else's figure, say so with "
                     "`image_kind: photo | screenshot | external`"
            % (path, ext or "no extension", NATIVE_HINT))
KNOWN_TYPES = CONTENT_TYPES | {"title", "section", "quote", "blank", "statement"}
# Each composed archetype exists for ONE shape of content, and the count is part
# of that shape: cards are equivalent units, steps are a real sequence, a matrix
# has four quadrants because it has two axes. Counts outside the range mean the
# content is not that shape — the fix is a different type, not a smaller font.
PART_RANGE = {"cards": ("cards", 2, 4), "steps": ("steps", 3, 5),
              "matrix": ("quadrants", 4, 4), "lead": ("rest", 2, 3)}
# A title has to fit ONE line at the top of the type scale for the jump between
# title and body to read. Past this it wraps, the renderer steps the size down,
# and the deck flattens — so the length limit is what makes a large title
# possible, not a separate style rule.
TITLE_WIDTH = 22
TITLE_WIDTH_HARD = 26
ERROR, WARN, INFO = "ERROR", "WARN", "INFO"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _slide_title(s):
    if s.get("type") == "quote":
        return (s.get("quote") or "").strip()
    if s.get("type") == "statement":
        return (s.get("text") or s.get("title") or "").strip()
    return (s.get("title") or "").strip()


def _norm(text):
    return re.sub(r"\s+", "", str(text or "")).strip("。．.、,:：").lower()


def _visible(s):
    """(texts, ids) the audience can see on the slide. Notes, the source line and field names
    are excluded: a step that is only in the notes is not shown."""
    texts, ids = [], set()

    def walk(o, key=None):
        if isinstance(o, dict):
            if isinstance(o.get("id"), str) and key is not None:
                ids.add(o["id"])
            for k, v in o.items():
                if k not in _UNSEEN_KEYS:
                    walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key or "")
        elif isinstance(o, (str, int, float)) and not isinstance(o, bool):
            texts.append(str(o))
    walk({k: v for k, v in s.items() if k not in _UNSEEN_KEYS}, None)
    return texts, ids


def _check_lead(s, t, i, add):
    """The lead answers "so what?". Absent, or a restatement, it does not."""
    if t in NO_LEAD_TYPES:
        return
    lead = s.get("lead")
    if not (isinstance(lead, str) and lead.strip()):
        add(WARN, i, "no `lead:` — the reader asks 'so what?'. Add the one sentence that answers it "
                     "under the title")
        return
    n = _norm(lead)
    if n == _norm(_slide_title(s)):
        add(WARN, i, "`lead:` repeats the title word for word — say what follows from it")
    else:
        rest = {k: v for k, v in s.items() if k not in ("lead", "title")}
        if n in {_norm(x) for x in _visible(rest)[0] if len(_norm(x)) >= 8}:
            add(WARN, i, "`lead:` repeats text already in the body word for word — the reader reads "
                         "it twice and learns nothing")


def _check_brief(s, t, i, add, require=False):
    """`brief:` — the claim and the steps that lead to it, each tied to something visible."""
    b = s.get("brief")
    if b is None:
        if require and t in CONTENT_TYPES and t not in NO_LEAD_TYPES:
            add(ERROR, i, "no `brief:` — write the claim and the 2-4 steps that lead to it before "
                          "drawing the slide")
        return
    if not isinstance(b, dict):
        add(ERROR, i, "`brief:` is a mapping with `claim:` and `path:`")
        return
    claim = b.get("claim")
    if not (isinstance(claim, str) and claim.strip()):
        add(ERROR, i, "brief has no `claim:` — one sentence the reader should be able to repeat")
    elif B._disp_width(claim) > BRIEF_CLAIM_WIDTH:
        add(WARN, i, "brief claim is %d wide — one sentence" % B._disp_width(claim))
    path = b.get("path")
    if not isinstance(path, list) or not path:
        add(ERROR, i, "brief has no `path:` — the steps from the reader's question to the claim")
        return
    lo, hi = BRIEF_STEPS
    if not lo <= len(path) <= hi:
        add(WARN, i, "brief path has %d step(s); %d to %d can be followed" % (len(path), lo, hi))
    texts, ids = _visible(s)
    joined = [_norm(x) for x in texts]
    for k, st in enumerate(path, start=1):
        if not isinstance(st, dict) or not str(st.get("step") or "").strip():
            add(ERROR, i, "brief step %d has no `step:`" % k)
            continue
        shown = st.get("shown")
        shown = [shown] if isinstance(shown, (str, int, float)) else shown
        if not isinstance(shown, list) or not shown:
            add(ERROR, i, "brief step %d (%s) has no `shown:` — name what on the slide carries it"
                % (k, st["step"]))
            continue
        for x in shown:
            n = _norm(x)
            if not n or not (str(x) in ids or any(n in j for j in joined)):
                add(ERROR, i, "brief step %d: %r is not on the slide (text in `notes:` or `source:` "
                              "does not count) — show it, or move the step to another slide"
                    % (k, x))


def brief_sheet(spec):
    """The briefs as Markdown, for a person to confirm before anything is drawn."""
    out = ["# Briefs", ""]
    for i, s in enumerate(spec.get("slides") or [], start=1):
        b = s.get("brief")
        if not isinstance(b, dict):
            continue
        out += ["## %d. %s" % (i, _slide_title(s) or s.get("type", "")), "",
                "**%s**" % b.get("claim", ""), ""]
        for k, st in enumerate(b.get("path") or [], start=1):
            st = st if isinstance(st, dict) else {}
            sh = st.get("shown")
            sh = sh if isinstance(sh, list) else [sh]
            out.append("%d. %s  [%s]" % (k, st.get("step", ""), ", ".join(str(x) for x in sh if x)))
        out.append("")
    return "\n".join(out) + "\n"


def _part_texts(s):
    """Every string inside a composed archetype's items."""
    out = []
    for key in ("cards", "steps", "quadrants"):
        for it in s.get(key) or []:
            if isinstance(it, str):
                out.append(it)
            else:
                out.append(it.get("label", ""))
                out.append(it.get("text", ""))
    return out


def _looks_like_topic(title):
    """Heuristic: a bare topic label ('Q3 Results') rather than a takeaway.
    Deliberately conservative — emitted only as INFO, since real action-title
    judgment is part of the narrative read, not something a regex can settle."""
    t = title.strip()
    if not t:
        return False
    ascii_ratio = sum(ord(c) < 128 for c in t) / len(t)
    if ascii_ratio > 0.7:  # mostly English
        words = [w for w in re.split(r"\s+", t) if w]
        return len(words) <= 3 and not DATA_RE.search(t)
    # Japanese: short noun-ish phrase with no assertion cue
    return B._disp_width(t) <= 9 and not ASSERT_RE.search(t)


def _has_data_claim(s):
    if s.get("type") in ("big_number", "table", "chart"):
        return True
    texts = [_slide_title(s)]
    for key in ("bullets",):
        for it in B._normalize_bullets(s.get(key)):
            texts.append(it["text"])
    for col in ("left", "right"):
        c = s.get(col) or {}
        texts.append(c.get("heading", ""))
        for it in B._normalize_bullets(c.get("bullets")):
            texts.append(it["text"])
    if s.get("caption"):
        texts.append(s["caption"])
    texts.extend(_part_texts(s))
    return any(DATA_RE.search(t or "") for t in texts)


def _body_overflows(s, theme, g):
    t = s.get("type", "bullets")
    if t == "two_col":
        col_w = (g["contentW"] - 0.5) / 2
        return any(
            B._bullets_height((s.get(k) or {}).get("bullets"), theme, col_w,
                              (s.get(k) or {}).get("heading")) > g["bodyH"] + 0.05
            for k in ("left", "right"))
    if t == "bullets":
        return B._bullets_height(s.get("bullets"), theme, g["contentW"]) > g["bodyH"] + 0.05
    return False


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def validate(spec, theme, g, require_brief=False):
    slides = spec.get("slides") or []
    findings = []

    def add(sev, idx, msg):
        findings.append({"severity": sev, "slide": idx, "message": msg})

    # Small print: annotations shrunk below a readable size (see SMALL_PRINT_MIN).
    for key, floor in B.SMALL_PRINT_MIN.items():
        if theme["size"].get(key, floor) < floor:
            add(WARN, 0, "size.%s is %gpt — annotations stay at %dpt or larger; cut words or "
                         "split the slide instead of shrinking" % (key, theme["size"][key], floor))

    # deck-level structure
    if not any(s.get("type") == "title" for s in slides):
        add(INFO, 0, "no title slide — add a title (with date/version) so the deck opens with its subject")
    n_sections = sum(1 for s in slides if s.get("type") == "section")
    if len(slides) >= 8 and n_sections == 0:
        add(INFO, 0, "%d slides and no section dividers — group the argument into 2–4 sections" % len(slides))

    seen_titles = {}
    section_has_content = True
    last_section_idx = None

    for i, s in enumerate(slides, start=1):
        t = s.get("type", "bullets")
        title = _slide_title(s)

        if t not in KNOWN_TYPES:
            add(ERROR, i, "unknown slide type %r — supported: %s (do NOT hand-write "
                          "python-pptx for it; a diagram is `figure`, extend the spec otherwise)"
                % (t, ", ".join(sorted(KNOWN_TYPES))))

        if t == "section":
            if last_section_idx is not None and not section_has_content:
                add(ERROR, last_section_idx, "section has no content slides before the next section — fill it or remove it")
            last_section_idx, section_has_content = i, False
            if not title:
                add(ERROR, i, "section divider has no title")
            continue
        if t in CONTENT_TYPES:
            section_has_content = True

        # title presence + quality (content slides)
        if t in CONTENT_TYPES:
            if not title:
                add(ERROR, i, "%s slide has no title — every content slide needs an action title (state the takeaway)" % t)
            else:
                key = title.lower()
                seen_titles.setdefault(key, []).append(i)
                if _looks_like_topic(title):
                    add(INFO, i, "title looks like a topic label, not a takeaway: %r — make it state the conclusion" % title)

        if t in CONTENT_TYPES:
            _check_lead(s, t, i, add)
        _check_brief(s, t, i, add, require_brief)

        # title auto-fit overflow (mirrors the renderer's warning)
        if title and t in CONTENT_TYPES:
            _, over = B._fit_title_size(title, theme, g)
            if over:
                add(WARN, i, "title needs >2 lines even at the floor size — shorten or split: %r" % title)
            elif B._disp_width(title) > TITLE_WIDTH_HARD:
                add(WARN, i, "title is %d wide — the claim is buried in a sentence. Cut the title "
                             "to the claim (about %d wide) and put the supporting sentence in "
                             "`lead:`: %r" % (B._disp_width(title), TITLE_WIDTH, title))
            elif B._disp_width(title) > TITLE_WIDTH:
                add(INFO, i, "title is %d wide — over ~%d it wraps and the renderer drops "
                             "a size, flattening the title/body contrast: %r"
                    % (B._disp_width(title), TITLE_WIDTH, title))

        # one-message-per-slide density
        if t == "bullets":
            lvl0 = sum(1 for it in B._normalize_bullets(s.get("bullets")) if it["level"] == 0)
            total = len(B._normalize_bullets(s.get("bullets")))
            if lvl0 > 6:
                add(WARN, i, "%d top-level bullets — over ~6 signals more than one message; split the slide" % lvl0)
            elif total == 0:
                add(WARN, i, "bullets slide has no bullets")
        if _body_overflows(s, theme, g):
            add(WARN, i, "body won't fit at readable sizes — split into two slides (one message per slide)")
        elif t == "bullets" and s.get("bullets"):
            used = B._bullets_height(s.get("bullets"), theme, g["contentW"], lead=s.get("lead"))
            if used < 0.35 * g["bodyH"] and not isinstance(s.get("lead"), str):
                add(WARN, i, "body fills ~%d%% of the slide — a short list under a long title reads "
                             "as filler. Add the supporting sentence as `lead:`, merge with a "
                             "neighbour, or give the content its shape (cards / statement / figure)"
                    % round(100 * used / g["bodyH"]))

        # tables and charts: the data has to actually be there and stay readable
        if t == "table":
            header, rows = B._table_rows(s)
            if not rows and not header:
                add(ERROR, i, "table slide has neither `columns` nor `rows`")
            elif not rows:
                add(WARN, i, "table has a header but no rows")
            ncols = max([len(header or [])] + [len(r) for r in rows] or [0])
            if ncols > 6:
                add(WARN, i, "%d columns — 6 is the readable maximum on a slide; split or transpose it" % ncols)
            if len(rows) > 8:
                add(WARN, i, "%d rows — over ~8 rows stops being readable from the back of a room; summarize or split" % len(rows))
            if header and any(len(r) != len(header) for r in rows):
                add(WARN, i, "some rows do not have the same number of cells as `columns` — the table will have holes")
            if s.get("widths") and len(s["widths"]) != ncols:
                add(WARN, i, "`widths` has %d entries but the table has %d columns — it will be ignored"
                    % (len(s["widths"]), ncols))
        if t == "chart":
            kind = str(s.get("chart", "column")).lower()
            _ser = s.get("series") or []
            if isinstance(_ser, dict):
                _ser = [{"name": k} for k in _ser]
            _st, _, _, _bad = B._highlight(s, [str(c) for c in (s.get("categories") or [])],
                                           [x for x in _ser if isinstance(x, dict)])
            if _bad:
                add(ERROR, i, "chart highlight %s is not one of its categories or series"
                    % ", ".join(repr(b) for b in _bad))
            if _st not in ("fill", "outline"):
                add(ERROR, i, "chart highlight style %r — use fill or outline" % _st)
            if kind not in B._CHART_TYPES:
                add(WARN, i, "unknown chart type %r — use one of %s"
                    % (kind, "/".join(sorted(B._CHART_TYPES))))
            series = s.get("series") or []
            if isinstance(series, dict):
                series = [{"name": k, "values": v} for k, v in series.items()]
            cats = s.get("categories") or []
            if not cats or not [se for se in series if se.get("values")]:
                add(ERROR, i, "chart slide needs `categories` and at least one `series` with `values`")
            for se in series:
                vals = se.get("values") or []
                if cats and vals and len(vals) != len(cats):
                    add(WARN, i, "series %r has %d values for %d categories — the chart will have gaps"
                        % (se.get("name", "?"), len(vals), len(cats)))
            if kind in ("pie", "doughnut") and len([se for se in series if se.get("values")]) > 1:
                add(WARN, i, "a pie/doughnut shows one series — use column/bar to compare several")
            if kind in ("pie", "doughnut") and len(cats) > 6:
                add(WARN, i, "%d slices — over ~6 a pie is unreadable; use a bar chart" % len(cats))

        # composed archetypes: the count IS the claim about the content's shape
        if t in PART_RANGE:
            key, lo, hi = PART_RANGE[t]
            items = s.get(key) or []
            if not items:
                add(ERROR, i, "%s slide has no `%s`" % (t, key))
            elif not lo <= len(items) <= hi:
                sev = ERROR if t == "matrix" else WARN
                add(sev, i, "%s takes %s %s (got %d) — %s"
                    % (t, ("exactly %d" % lo) if lo == hi else "%d-%d" % (lo, hi),
                       key, len(items),
                       "a matrix has four quadrants because it has two axes"
                       if t == "matrix" else
                       "if the content is not that shape, use bullets or split the slide"))
            for it in items:
                label = it if isinstance(it, str) else it.get("label", "")
                body = "" if isinstance(it, str) else it.get("text", "")
                if not str(label).strip():
                    add(WARN, i, "an item has no `label` — the label is what the reader scans")
                if B._disp_width(body) > 70:
                    add(INFO, i, "an item's `text` is long (%d) — a part is a summary, "
                                 "put the detail in the notes" % B._disp_width(body))
            emph = s.get("emphasis")
            if emph is not None and not (isinstance(emph, int) and 1 <= emph <= len(items)):
                add(WARN, i, "`emphasis: %r` is not one of the %d items — nothing will be "
                             "highlighted" % (emph, len(items)))
        if t == "lead" and not (s.get("lead") or []):
            add(ERROR, i, "lead slide has no `lead:` item — the featured unit is the point")
        if t == "steps":
            add(INFO, i, "steps draws arrows — keep it only if the stages are a real "
                         "sequence (order or dependency); equivalent items are `cards`")
        if t == "matrix":
            for axis in ("x_axis", "y_axis"):
                if len(s.get(axis) or []) != 2:
                    add(WARN, i, "`%s` needs two labels (low, high) — a matrix without "
                                 "named axes is four boxes" % axis)
        if t == "image":
            _check_image(s, i, add)
        if t == "figure":
            if not s.get("figure"):
                add(ERROR, i, "figure slide has no `figure:` — give it a kind "
                              "(%s)" % " / ".join(FIGURE_KINDS))
            else:
                _check_figure(s["figure"], i, add, "figure slide")
        if t == "split":
            if not s.get("image") and not s.get("figure"):
                add(ERROR, i, "split is a figure beside its reading — it needs `figure:` "
                              "(native, editable) or `image:` (a photograph)")
            if s.get("image") and s.get("figure"):
                add(WARN, i, "split has both `image:` and `figure:` — the figure is drawn, "
                             "the image ignored")
            if s.get("image") and not s.get("figure"):
                _check_image(s, i, add)
            if s.get("figure"):
                _check_figure(s["figure"], i, add, "split")
            if len(B._normalize_bullets(s.get("bullets"))) > 4:
                add(WARN, i, "more than 4 bullets in the narrow column — the figure is "
                             "the message here; move the detail to notes or another slide")
        if isinstance(s.get("lead"), str) and B._disp_width(s["lead"]) > LEAD_WIDTH:
            add(WARN, i, "`lead:` runs %d wide — it is the ONE sentence that supports the title; "
                         "move the rest into the body" % B._disp_width(str(s["lead"])))
        if t in ("panels", "dashboard"):
            cols = B._panel_columns(s) if (s.get("columns") or s.get("left") or s.get("right")) else []
            if not cols:
                add(ERROR, i, "%s slide has no `columns:` (2-4) and no `left:` / `right:`" % t)
            elif not 2 <= len(cols) <= 4:
                add(ERROR, i, "%s has %d columns — 2 to 4 read on one page" % (t, len(cols)))
            if t == "dashboard" and not s.get("tiles"):
                add(ERROR, i, "dashboard has no `tiles:` — the numbers row is what makes it one")
            if s.get("tiles"):
                _check_tiles(s["tiles"], i, add, t)
            for col in cols:
                for blk in col.get("blocks") or []:
                    fig = blk.get("figure")
                    if fig is not None:
                        _check_figure(fig, i, add, "panels")
        if t == "decision":
            opts = s.get("options") or []
            labels = [(o.get("label") if isinstance(o, dict) else str(o)) for o in opts]
            if not 2 <= len(opts) <= 4:
                add(ERROR, i, "decision has %d options — 2 to 4 can be compared on one page" % len(opts))
            if not s.get("criteria"):
                add(ERROR, i, "decision has no `criteria:` — without named criteria the comparison is taste")
            for cr in s.get("criteria") or []:
                if len(cr.get("marks") or []) != len(opts):
                    add(WARN, i, "criterion %r has %d marks for %d options"
                        % (cr.get("label"), len(cr.get("marks") or []), len(opts)))
            rec = s.get("recommend")
            rec_opt = rec.get("option") if isinstance(rec, dict) else rec
            if not rec_opt:
                add(ERROR, i, "decision has no `recommend:` — a memo that does not recommend asks the reader to do the work")
            elif rec_opt not in labels:
                add(ERROR, i, "recommend.option %r is not one of the options %s" % (rec_opt, labels))
            if isinstance(rec, dict) and not rec.get("reason"):
                add(WARN, i, "recommend has no `reason` — state why in one sentence")
            if not s.get("lead"):
                add(WARN, i, "decision has no `lead:` (the question being decided) — put the ask above the table")
        if t == "section" and s.get("number") is not None \
                and B._disp_width(str(s["number"])) > 4:
            add(WARN, i, "section number %r is set as the page's figure (large) — keep it "
                         "to a digit or two" % str(s["number"]))
        if t == "statement":
            if not (s.get("text") or "").strip():
                add(ERROR, i, "statement slide has no `text`")
            elif B._disp_width(s["text"]) > 46:
                add(WARN, i, "the statement runs %d wide — it is punctuation for the deck, "
                             "so it has to land in one breath" % B._disp_width(s["text"]))
            if s.get("bullets"):
                add(WARN, i, "a statement is one sentence alone — bullets belong on a "
                             "`bullets` slide")

        # sources on data claims
        if t in CONTENT_TYPES and _has_data_claim(s) and not s.get("source"):
            sev = WARN if t in ("big_number", "table", "chart") else INFO
            add(sev, i, "shows a number/figure but has no source: — cite it (a data claim without a source is unverifiable)")

    if last_section_idx is not None and not section_has_content:
        add(ERROR, last_section_idx, "final section has no content slides — fill it or remove it")

    _deck_tells(slides, add)

    for key, idxs in seen_titles.items():
        if len(idxs) > 1:
            add(WARN, idxs[-1], "duplicate title on slides %s — titles should be unique (screen readers and TOCs navigate by title)"
                % ", ".join(map(str, idxs)))

    findings.sort(key=lambda f: (f["slide"], {ERROR: 0, WARN: 1, INFO: 2}[f["severity"]]))
    return findings


def _all_bullets(s):
    out = []
    out += [it["text"] for it in B._normalize_bullets(s.get("bullets"))]
    for k in ("left", "right"):
        out += [it["text"] for it in B._normalize_bullets((s.get(k) or {}).get("bullets"))]
    return [str(b) for b in out if b]


def _item_count(s):
    """How many parallel items the slide shows, or None when it has no list."""
    t = s.get("type", "bullets")
    if t == "bullets":
        n = sum(1 for it in B._normalize_bullets(s.get("bullets")) if it["level"] == 0)
        return n or None
    for key in ("cards", "steps", "quadrants", "columns", "tiles", "options"):
        if s.get(key):
            return len(s[key])
    return None


def _deck_tells(slides, add):
    """Patterns that mark a deck as generated. Each is fine once; as a habit
    across the deck it is the tell. Reported on slide 0 (deck level)."""
    content = [s for s in slides if s.get("type", "bullets") in CONTENT_TYPES]
    bullets = [b for s in content for b in _all_bullets(s)]
    # 1. every bullet is "label: text"
    if len(bullets) >= 6:
        n = sum(1 for b in bullets if LABEL_COLON_RE.match(b))
        if n / len(bullets) >= 0.6:
            add(WARN, 0, "%d of %d bullets are 'label: text' — one scaffold repeated is a tell. "
                         "Keep it where the label IS the content (a speaker, a region); elsewhere "
                         "write the sentence, or give the pairs their shape (table / cards)"
                % (n, len(bullets)))
    # 2. the same number of bullets on four slides in a row
    counts = [_item_count(s) for s in content]
    run, prev = 1, None
    for k, c in enumerate(counts):
        run = run + 1 if (c is not None and c == prev) else 1
        if run == 4:
            add(WARN, 0, "four consecutive slides each show %d items — the rhythm of a "
                         "template, not of the content. Vary the count or the shape" % c)
            break
        prev = c
    # 3. rule of three as a reflex
    threes = [c for c in counts if c is not None]
    if len(threes) >= 5 and sum(1 for c in threes if c == 3) / len(threes) >= 0.8:
        add(INFO, 0, "%d of %d listed slides have exactly 3 items — if the content does not "
                     "come in threes, do not make it" % (sum(1 for c in threes if c == 3), len(threes)))
    # 4. arrows and dashes doing the work of words
    texts = bullets + [str(s.get("title") or "") for s in content] + \
            [str(s.get("lead") or "") for s in content]
    n_arrow = sum(len(ARROW_DASH_RE.findall(t)) for t in texts)
    if n_arrow >= 3:
        add(INFO, 0, "%d arrows or em-dashes in slide text — a relation written as a symbol is a "
                     "tell; say it (へ移った / の結果 / つまり), or draw it as a figure" % n_arrow)


def deck_text(spec):
    """Every sentence the audience will read, as Markdown — for a de-AI pass
    (ai-tell-reducer) before the deck is rendered."""
    out = []
    for i, s in enumerate(spec.get("slides") or [], start=1):
        t = s.get("type", "bullets")
        title = _slide_title(s)
        out.append("## %d. %s" % (i, title or "(%s)" % t))
        if s.get("subtitle"):
            out.append(str(s["subtitle"]))
        if isinstance(s.get("lead"), str):
            out.append("**%s**" % s["lead"])
        for b in _all_bullets(s):
            out.append("- " + b)
        for k in ("left", "right"):
            if (s.get(k) or {}).get("heading"):
                out.append("- " + str(s[k]["heading"]))
        for txt in _part_texts(s):
            if txt:
                out.append("- " + str(txt))
        for col in (s.get("columns") or []):
            if isinstance(col, dict):
                if col.get("label"):
                    out.append("- " + str(col["label"]))
                for blk in col.get("blocks") or []:
                    for st, tx in B._panel_items(blk):
                        out.append("- " + tx)
        for k in ("caption", "note", "sub", "text", "quote", "attribution", "source", "notes"):
            if s.get(k) and k != "text" or (k == "text" and t == "statement" and s.get(k)):
                out.append(str(s[k]))
        if s.get("takeaway"):
            tk = s["takeaway"]
            out.append(str(tk.get("text", tk) if isinstance(tk, dict) else tk))
        out.append("")
    return "\n".join(out)


def build_spine(spec):
    """The title-only ghost deck, grouped by section — the cross-slide read."""
    spine = []
    section = None
    for i, s in enumerate(spec.get("slides") or [], start=1):
        t = s.get("type", "bullets")
        if t == "title":
            spine.append({"slide": i, "kind": "title", "section": None,
                          "text": _slide_title(s), "subtitle": s.get("subtitle")})
        elif t == "section":
            section = ("%s " % s.get("number") if s.get("number") is not None else "") + _slide_title(s)
            spine.append({"slide": i, "kind": "section", "section": section.strip(),
                          "text": _slide_title(s)})
        else:
            spine.append({"slide": i, "kind": t, "section": section,
                          "text": _slide_title(s) or "[no title]"})
    return spine


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def print_report(spine, findings):
    print("Narrative spine (title-only walkthrough)")
    print("  Read top to bottom: does this argue a single, coherent case?\n")
    for e in spine:
        if e["kind"] == "title":
            line = "  %2d  ▸ TITLE   %s" % (e["slide"], e["text"])
            if e.get("subtitle"):
                line += "  — %s" % e["subtitle"]
            print(line)
        elif e["kind"] == "section":
            print("  %2d  § %s" % (e["slide"], e["section"]))
        else:
            print("  %2d      %-10s %s" % (e["slide"], e["kind"], e["text"]))

    print("\nMechanical findings")
    if not findings:
        print("  none — clean.")
    else:
        for f in findings:
            where = "deck" if f["slide"] == 0 else "slide %d" % f["slide"]
            print("  %-5s %-8s %s" % (f["severity"], where, f["message"]))

    n_err = sum(f["severity"] == ERROR for f in findings)
    n_warn = sum(f["severity"] == WARN for f in findings)
    n_info = sum(f["severity"] == INFO for f in findings)
    print("\nSummary: %d error, %d warn, %d info" % (n_err, n_warn, n_info))
    print("Then read the spine above against references/narrative-and-logic.md:")
    print("  - Is there ONE governing thought the whole deck supports?")
    print("  - Does each section's titles add up to that section's claim (MECE, no gaps/overlaps)?")
    print("  - Does the closing deliver the opening's promise? Any claim contradicted later?")
    return n_err, n_warn


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate a deck spec's structure, logic, and narrative.")
    ap.add_argument("spec", help="deck spec (.yaml/.yml/.json)")
    ap.add_argument("--strict", action="store_true", help="exit nonzero on WARN too, not just ERROR")
    ap.add_argument("--json", action="store_true", help="emit JSON (findings + spine) instead of text")
    ap.add_argument("--theme", default=B.DEFAULT_THEME, help="theme JSON (affects size/overflow checks)")
    ap.add_argument("--text", metavar="FILE", help="also write every sentence of the deck as Markdown "
                                                  "(for ai-tell-reducer) to FILE")
    ap.add_argument("--require-brief", action="store_true", help="error on a content slide without `brief:`")
    ap.add_argument("--brief", metavar="FILE", help="write every slide's brief as Markdown to FILE, "
                                                   "for a person to confirm before drawing")
    a = ap.parse_args(argv)

    spec = B.load_spec(a.spec)
    meta = spec.get("meta")
    theme = B._apply_size_defaults(B.apply_meta(B.load_theme(a.theme), meta), meta)
    g = B.make_grid(theme)

    findings = validate(spec, theme, g, a.require_brief)
    spine = build_spine(spec)
    if a.brief:
        with open(a.brief, "w", encoding="utf-8") as f:
            f.write(brief_sheet(spec))
        print("briefs -> %s  (confirm before drawing)" % a.brief, file=sys.stderr)
    if a.text:
        with open(a.text, "w", encoding="utf-8") as f:
            f.write(deck_text(spec))
        print("deck text -> %s  (run ai-tell-reducer on it before rendering)" % a.text, file=sys.stderr)

    if a.json:
        print(json.dumps({"findings": findings, "spine": spine}, ensure_ascii=False, indent=2))
        n_err = sum(f["severity"] == ERROR for f in findings)
        n_warn = sum(f["severity"] == WARN for f in findings)
    else:
        n_err, n_warn = print_report(spine, findings)

    sys.exit(1 if (n_err or (a.strict and n_warn)) else 0)


if __name__ == "__main__":
    main()
