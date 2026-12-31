# Spec Format

The deck spec is YAML or JSON (detected by file extension). Two top-level keys: `meta` and `slides`. The **same spec drives both modes** — default (`build_deck.py spec -o out.pptx`) and template-fill (`--template corp.pptx`). In template-fill mode the look comes from the template, so `meta` color/font keys are ignored (only `aspect` still has no effect there — the template sets slide size); per-slide `layout:` is honored.

## Contents

- [meta (all optional — omit to keep defaults; default mode only)](#meta-all-optional-omit-to-keep-defaults-default-mode-only) — deck-wide colors, fonts, aspect, type scale
- [meta.shape](#metashape--the-three-numbers-every-part-agrees-on) — spacing unit, corner radius, line weight
- [slides](#slides) — every slide type and its fields
- [The brief](#the-brief-optional---require-brief-makes-it-mandatory) — `brief:` on a content slide: the claim and the steps that lead to it (not drawn)
- [The lead line](#the-lead-line) — `lead:` on any content slide: the sentence that supports the title
- [Native figures](#native-figures) — `figure` slide, `split figure:`, the figure kinds (`diagram` / `flow` / `staircase` / `stacked_bar` / `chips` / `tiles` / `timeline` / `cycle` / `matrix` / `bands` / `stack` / `pyramid` / `funnel` / `venn` / `tree` / `hub` / `swimlane` / `before_after`), `legend`; which one to pick: `figure-patterns/`
- [One-pager types](#one-pager-types) — `panels` with `columns` / `arrows` / `tiles`, `dashboard`, `decision`
- [Composed archetypes](#composed-archetypes) — cards / steps / lead / matrix / split / statement
- [Contrast](#contrast--the-dark-page-and-the-tonal-chart) — the dark page, the tonal chart
- [Conventions the spec assumes](#conventions-the-spec-assumes) — action titles, one message, sources, one accent
- [Minimal JSON equivalent](#minimal-json-equivalent) — the same spec as JSON

## meta (all optional — omit to keep defaults; default mode only)

| Key | Default | Meaning |
|---|---|---|
| `aspect` | `"16:9"` | `"16:9"` or `"4:3"` — recomputes the whole grid coherently |
| `bg` | `FFFFFF` | Slide background hex (no `#` needed). `FAFAFA` for softer paper |
| `ink` | `1A1A1A` | Primary text. Avoid pure `000000` (halation) |
| `muted` | `6B7280` | Secondary text, captions, sources |
| `accent` | `2F5DA8` | The single accent, only on the thing the slide points at |
| `rule` | `true` | A thin grey rule across the text width on `title` and `section` pages. `"all"` also draws it under every content title; `false` drops it |
| `eyebrow` | `false` | `true` puts a running section label (number + section title) above each content title, from the first `section` on. Worth it only in a long deck |
| `footer` | — | Running footer text (e.g. `© 2026 Example Corp.`), written into every slide's **FOOTER placeholder**, right-aligned beside the page number. Works in template-fill mode too, when the template's layouts have a footer placeholder |
| `presenter` / `affiliation` / `date` | — | Defaults for the title slide's presenter block (`author` / `organization` are accepted as aliases) |
| `font_heading` | `Yu Gothic Medium` | Heading typeface |
| `font_body` | `Yu Gothic` | Body typeface |
| `font_number` | `Yu Gothic Medium` | Typeface for the `big_number` figure |
| `page_numbers` | `true` | Footer page numbers on content slides |
| `size` | — | Map of type-size overrides (see below). Omit to use the readable defaults |

These override the active theme JSON (`--theme`, default `themes/minimal-white.json`) for one deck in default mode. To change the look permanently, edit/copy the theme file. For an actual `.pptx`/`.potx` template, use `--template` instead — see `template-mode.md`.

Colors take a bare hex (`2F5DA8`) or `#2F5DA8`.

### meta.size — readable type scale (optional; default mode only)

Every size the default renderer uses is routed through one type scale, so text can never silently fall back to tiny. Override only what you need:

| Key | Default | Used for |
|---|---|---|
| `title_max` / `title_min` | `30` / `28` | Title auto-fit range — see below |
| `title_slide` / `title_slide_min` | `40` / `28` | Deck-title auto-fit range on the title slide (largest size that keeps it to two lines; warns past that) |
| `body` / `body_sub` | `18` / `16` | Bullets at level 0 / level 1+ |
| `caption` / `caption_note` | `18` / `18` | Figure caption label / explanation (`image` slide) |
| `body_lead` | `20` | The `lead:` sentence under the title (bold) |
| `title_min` | `28` | Floor of the title auto-fit; a title that needs a third line here is two claims |
| `tile_number` / `tile_label` / `tile_delta` | `28` / `14` / `14` | Dashboard tiles |
| `panel_label` / `panel_heading` / `panel_lead` / `panel_body` / `panel_note` | `12` / `18` / `15` / `14` / `12` | Text blocks on `panels` / `dashboard` (a page that is read, so 12 pt is the floor) |
| `panel_fig_label` / `panel_fig_sub` / `panel_fig` | `14` / `12` / `12` | Labels inside native figures |
| `big_caption` | `24` | Caption under a `big_number` |
| `statement` / `statement_min` | `40` / `30` | Statement auto-fit range (largest size that keeps the sentence to three lines) |
| `eyebrow` | `14` | Running section label above content titles |
| `subtitle` `section` `quote` `source` `page_number` … | see `SIZE_DEFAULTS` in `build_deck.py` | Other elements |

**Small print has a floor too.** `validate_deck.py` warns when an annotation size (`source`,
`eyebrow`, `chart_label`, `axis`, captions, tiles) is set under 14 pt, or `page_number` under 12.
Text shrunk until it fits is itself a sign of a generated deck: cut words or split the slide.
Text that explains the subject (`caption_note`, `part_text`) is body-sized, 18 pt.

```yaml
meta:
  size: { body: 20, title_min: 26 }   # bigger floors for a low-density deck
```

**Titles are master-governed and cannot overlap.** Each title is written into a slide-layout **title placeholder** whose geometry is configured once and **bottom-anchored**, so a two-line title grows *upward* into the top margin and never reaches the body. The renderer auto-fits the title to the **largest** size in `[title_min, title_max]` that keeps it to two lines — it never shrinks below `title_min`. If a title needs more than two lines even at the floor, the build prints a `warning:` to shorten or split it (it is **not** crammed into illegible type). The same warning fires when bullet content won't fit the body at readable sizes — split the slide instead.

### meta.shape — the three numbers every part agrees on

Composed parts (cards, steps, quadrants) are drawn, not typed, so they need a
geometry vocabulary. There are exactly three values, and everything derives from
them — every gap, padding and offset in a part is an integer multiple of `unit`.

| Key | Default | Meaning |
|---|---|---|
| `unit` | `0.0833` | The spacing scale's base, in inches (8 px at 96 dpi) |
| `radius` | `0` | The **only** corner radius; the default is square corners |
| `line` | `0.75` | The **only** line weight, in points |
| `fill` | `0` | `cards` / `steps` only. `0`: the largest label and text the columns can carry, half the body region tall, set a little below the title. `0.4`–`0.9`: the row takes at least that share of the body region and the text is centered in each part. For a projected talk or a TV slide with a few words per card, that should fill the page. A slide's own `fill:` overrides it |

```yaml
meta:
  shape: { radius: 0, line: 1 }     # a squarer, slightly firmer deck
```

Ruled lines (`rule`) are neutral grey. Four more colors come with them, and by default these are **derived from the
accent** rather than being neutral greys: `surface` (a part's ground),
`surface_hi` (a highlighted part's ground), `border` (its edge), and `invert_bg`
(the dark page). A pure grey beside a colored accent reads as a second color; the
same grey carried a few percent toward the accent reads as one hue at several
weights. Pin any of them to a literal hex in the theme JSON to opt out; `"auto"`
(the default) asks for the derived value.

The derivation works in **HSL**, not by mixing with white: white-mixing drops
saturation as it raises lightness, and the pale steps come out muddy — visibly so
behind thin Japanese strokes.

### Decoration (`decor`, theme JSON only)

Off in the plain presets. `botanical`, `cyber`, `fantasy` and `classic-frame` set it; copy one to make your own.

| Key | Values |
|---|---|
| `content`, `cover`, `section` | `frame` (double frame, double rule under titles), `ornate` (notched gold frame, jewels, glow; cover and dividers centered), `botanical` (leafy sprigs growing in from the corners), `cyber` (a processor and its traces over a grid floor; content pages as a window with title and status bars) |
| `parts` | `outline`, `chamfer` (cut-corner panel), `plaque` (notched panel), `soft` (pale panel with a colored top edge): `cards` and `steps` |
| `table` | `fill` (header row in `table_fill`) |

Colors: `decor` and `decor2` paint the ornament, `glow` the middle of an `ornate` or `cyber` ground, `grid` the lines of a `cyber` one, `head_ink`
the column and card headings, `table_fill` / `table_ink` the table header. `accent` stays the
highlight. The ornament is drawn on the layouts, behind the placeholders. `invert:` is ignored with
`ornate` and `cyber`, which are already dark grounds. `bullets: [">", "-"]` changes the
bullet glyphs of the two levels. `titleW` (content titles) and `turnW` (cover and
dividers) in `grid` narrow the title, in inches, so a long one stops short of a corner ornament.
Default mode only.

**The ground decides the direction.** A `bg` darker than mid-grey puts the deck in
dark mode: surfaces and borders become dark tints of the accent, and an `invert:`
page becomes *light* — the turn has to stand away from the ground it sits on.
Nothing else in the spec changes, so the same deck builds in either mode.

## slides

A list. Each item has a `type` and type-specific fields. Default type is `bullets`.

Any slide may also carry `layout:` (a layout name or index). It is used only in template-fill mode, to pin which template layout that slide lands on, overriding the map/heuristic. Ignored in default mode.

Any slide may also carry `notes:` — a string written into the slide's real **speaker-notes** page, in both modes. Extraction recovers it (`extract_deck.py`), so notes survive a refactor round trip; what the presenter says is half the argument and a rebuild that drops it loses that half.

```yaml
- type: bullets
  title: "解約率は3四半期連続で低下、ただし新規獲得が鈍化"
  bullets: ["…"]
  notes: "ここで欠品の実害を口頭で補足する"
```

### title
```yaml
- type: title
  title: "Deck title"
  subtitle: "optional kicker"        # optional
  presenter: "Name"                  # optional; falls back to meta.presenter / meta.author
  affiliation: "Organization"        # optional; meta.affiliation / meta.organization
  date: "2026-09-13"                 # optional; meta.date
  tagline: "One line under the title" # optional; template-fill mode only
  tagline_size: 22                   # optional, pt (default 22)
  tagline_gap: 10                    # optional, pt of space before it (default 10)
```
Composition: rule / title / subtitle, then the presenter block (name in ink,
affiliation and date muted) lower on the page. The title region holds two lines
and is middle-anchored, and the subtitle starts a fixed gap below the region, so
a two-line title never touches the subtitle; the title auto-fits from
`title_slide` down to `title_slide_min` to stay within two lines and warns when
it cannot (shorten it, or move the qualifier into `subtitle`). The block is a real BODY
placeholder (idx 13, "Presenter Placeholder") that build_deck adds to the Title
Slide layout, so it is master-governed like everything else. In template-fill
mode the lines go into the title layout's second body placeholder if it has one,
else under the subtitle.

`tagline` (template-fill mode) adds one non-bold paragraph to the title placeholder itself,
right under the title. Use it when the template's subtitle placeholder sits far from the title
and the line belongs with the title; the subtitle placeholder keeps the presenter line.

### Page furniture (default mode)
Page numbers are the layout's **SLIDE_NUMBER placeholder** (a real `slidenum`
field — reorder slides in PowerPoint and they renumber), and `meta.footer` is
the layout's **FOOTER placeholder**; both are positioned and styled once on the
layouts, and each slide gets its own instance the way PowerPoint's "Header &
Footer → Apply to All" does. The `source:` line keeps the left of the footer
line and shortens when a footer is set.

### section (divider)
```yaml
- type: section
  number: "1"                        # optional; set on the title's line as "1. Title"
  title: "Section name"
```
Composition: `1. Title` on one line, on a thin grey rule. The number is the size of the words
it numbers and is never zero-padded (`"01"` is drawn as `1.`). A short deck does not need
divider pages at all. With `meta.eyebrow: true`, every content page from here on carries
`1. Title` as its running label.

### bullets
```yaml
- type: bullets
  title: "Action title — state the conclusion"
  bullets:
    - "Top-level point"              # string => level 0 (en-dash marker)
    - text: "Sub-point"              # dict => set level
      level: 1                       #   level 1 => indented round bullet, muted
  source: "出典: …"                  # optional footnote
```
Levels: `0` = ink en-dash; `1`+ = muted, indented round bullet with a real hanging indent. Keep to two levels.

### two_col
```yaml
- type: two_col
  title: "Action title"
  left:
    heading: "Column heading"        # optional, accent-colored
    bullets: ["…", {text: "…", level: 1}]
  right:
    heading: "Column heading"
    bullets: ["…"]
  source: "…"                        # optional
```
Both columns split the same grid content width — edges align by construction.

### big_number
```yaml
- type: big_number
  title: "Action title"
  number: "94%"                      # 60pt, centered, in the accent
  caption: "what the number is"      # optional
  source: "…"                        # optional
```

### quote
```yaml
- type: quote
  quote: "The quotation text."
  attribution: "Name"                # optional
```
Set in from the margin beside a thin grey bar (`part/quote-bar`), the way
print marks a block quote. No rule: the bar is the mark. Built on "Title Only".

### image
```yaml
- type: image
  title: "Action title"              # optional; omit for full-area image
  image: "/path/to/photo.jpg"        # fit to remaining area, height-capped, centered
  image_kind: photo                  # photo | screenshot | external — what a picture may be
  caption: "図1: what the figure shows"   # optional — a BOLD, readable label (not a footnote)
  note: "One or two sentences explaining what the reader should take away."  # optional
  source: "出典: …"                  # optional footnote (smaller, muted)
```
Relative `image:` paths resolve against the **spec file's directory** first (falling back to the working directory), so a spec and its `deck_media/` folder — what `extract_deck.py` produces — can be moved together and built from anywhere.

In default mode the slide is built on the **Picture with Caption** layout: the figure is fitted (uncropped, aspect preserved) into that layout's real **PICTURE-placeholder region**, and the caption goes in its **caption placeholder** below — the image sits in the master's designated region, not free-floated on a blank slide. The caption is a real caption block, not a 10pt footnote: `caption` renders as a **bold ink label** and `note` (alias `description`) as a wrapping muted explanation, both at readable sizes (`caption` / `caption_note` in `meta.size`), so the figure and its explanation never collide. `source` remains a small footnote at the very bottom. If the image path is missing, a placeholder marker is drawn (and a `warning:` printed) so the deck still builds.

Prefer a `caption` that names the figure and a `note` that states the takeaway — a figure without an explanation makes the audience guess.

**A picture is for things that were photographed or captured, not drawn.** A diagram that was rendered to PNG/SVG cannot be edited in PowerPoint; build it as a [native figure](#native-figures) instead. `validate_deck.py` errors on `image_kind: drawing` and warns on any `image:` whose extension is not a photograph's (`.jpg` / `.jpeg` / `.heic`) unless `image_kind` says `photo`, `screenshot` or `external`.

## The brief (optional; `--require-brief` makes it mandatory)

`brief: {claim, path: [{step, shown}]}` on any content slide. Not drawn. `shown` is a node id or
words visible on the slide; `notes:` and `source:` do not count. Rules: `references/brief.md`.

## The lead line

```yaml
- type: bullets            # or table / chart / figure / two_col / cards / steps / matrix / panels …
  title: "見積の遅れは設計起因"                       # the claim, short
  lead: "3 件の遅れはすべて設計変更の後に起きており、工程側の問題ではない"   # the sentence that supports it
  bullets: ["…", "…"]
```

Title (claim) → lead (the supporting sentence, bold at `body_lead`) → body (evidence). On a
bullets slide the lead is the first paragraph of the body placeholder; on every other content
type it is a band across the top of the body region (`part/lead`) and the content is re-placed
beneath it (template mode included). `validate_deck.py` warns when a lead runs past 60 wide: it
is one sentence. A `lead` **type** slide uses `lead:` for its featured item instead; the two do
not mix.

`takeaway:` (a string) is the closing counterpart on a `table`, `two_col`, `cards` or `steps` slide in template
mode: one sentence below the body, outside the table or the columns, for what the slide leads
to (the next slide's question, what the table leaves open). The body placeholders are shortened
so the content cannot run into it, and it is drawn as `part/takeaway` in the lead's style. Keep
it to one line; a row appended to the table for the same purpose reads as one more item.

## Native figures

Figures drawn from native shapes — every label is slide text, every box and arrow a shape the
audience can move or recolor. Three places take one: the `figure` slide (full content width),
`split` (`figure:` instead of `image:`), and a `panels` block (`- figure: {...}`). All three use
the same figure object; `build_deck.py` returns the drawn height, `split` and `figure` center it
in their region and cap `diagram` / `staircase` to the room available (never stretched).

### figure (slide type)
```yaml
- type: figure
  title: "Action title"
  caption: "図1: 名前"                 # optional — bold label in the body placeholder, under the figure
  note: "読み取れること"               # optional — muted explanation under the caption
  figure: {kind: diagram, ...}        # any kind below
  source: "出典: …"
```

### Figure kinds

| Kind | Fields | Draws |
|---|---|---|
| `diagram` | `nodes`, `edges`, `groups`, `cols`, `rows`, `height`, `gap_x` (0.45), `gap_y` (0.28), `node_height` (0.62) | boxes on a grid joined by connectors — the general-purpose figure |
| `flow` | `items`, `highlight` (index, default last), `feedback` (text), `height` (0.46) | boxes left to right with arrows; the optional dashed feedback arrow returns to the first |
| `staircase` | `items` (strings or `{label, text}`), `height` (1.25), `low` (0.38) | rising levels, the last one filled accent |
| `stacked_bar` | `segments: [{label, value, tone}]`, `height` (0.30) | shares of one bar; `tone` accent / dark / light |
| `chips` | `items`, `height` (0.36) | a row of outlined tags |
| `tiles` | `items: [{number, label, delta, tone}]` (2–6), `height` (1.15) | KPI tiles: the number large, its label, an optional delta line; `tone: accent` for the headline figure |
| `timeline` | `items: [{date, label, text, tone}]`, `today` (a date / label / index), `height` (1.6) | milestones on one line, date above, name and a short line below; `today` becomes an accent ring with its date in bold |
| `cycle` | `items` (3–8), `center`, `height` (2.4), `ring_width`, `node_width`, `node_height` | steps on a ring, arrows round it; the last returns to the first |
| `matrix` | `columns`, `rows: [{label, cells}]`, `marks`, `legend`, `label_width`, `row_height`, `flow` | a comparison grid: header row, row labels, cells whose `mark` sets one look per value |
| `bands` | `bands: [{label, text, tone, items}]`, `cols`, `label_width` (1.8), `arrows`, `band_height` (0.8) | layers, each named in a cell at its left |
| `stack` | `parts` (figures, each with an optional `title`), `gap` (0.18) | figures one above the other |
| `pyramid` | `items: [{label, text, tone}]` (2–6, apex first), `height`, `shape_width` | levels widening downward; `text` goes in an aligned column to the right |
| `funnel` | `items: [{label, value, text, tone}]` (2–6), `neck` (0.34), `height` | stages narrowing downward; `value` is the second line |
| `venn` | `sets: [{label, text, tone}]` (2 or 3), `overlap`, `height` (3.2) | translucent circles; the overlap is named in the accent |
| `tree` | `root: {label, children: [...]}`, `direction` (right / down / left), `arrows`, `level_widths`, `node_height` (0.5) | a hierarchy with square brackets: logic tree, org chart, causes into an effect |
| `hub` | `center`, `items` (3–10), `arrows` (none / out / in / both), `height` (3.2) | one center, the parts evenly around it, a line to each |
| `swimlane` | `lanes`, `steps: [{id, lane, col, label}]`, `edges`, `label_width` (1.8), `lane_height` (0.86) | one band per actor, steps in their lane, square arrows between them |
| `before_after` | `before: {label, items}`, `after: {label, items}`, `change`, `pairs`, `arrow` | two columns, quiet before and accented after, one arrow (or one per row) |

A diagram box does not grow. The build estimates each node's label and `text` at the deck's sizes and prints `warning: slide N [id]: diagram: node … text overflows its box` when they cannot fit; raise `node_height` / `colspan` or shorten the text. A `note:` line flags a last line holding only one or two characters (a word broken mid-way). A `\n` in a label or text becomes a real line break (`<a:br/>`) in the file. A node may set `label_size` / `text_size` (pt) to override the deck's figure sizes for that box alone, for example a small caption under a box: a `tone: none` node with an empty `label` and only `text`, which then starts on the first line.

### diagram
```yaml
figure:
  kind: diagram
  cols: 3                             # optional; default = widest node's col + colspan
  rows: 2
  height: 2.4                         # optional; default = rows × node_height + gaps
  groups:                             # optional light panels behind a block of cells
    - {label: "当日わかったこと", col: 1, row: 0, colspan: 2, rowspan: 2}
  nodes:
    - {id: bg,  label: "背景",   col: 0, row: 0, rowspan: 2}
    - {id: f1,  label: "① 政策", text: "主題が移った", col: 1, row: 0}
    - {id: f2,  label: "② 壁",   text: "動機とお金の流れ", col: 2, row: 0}
    - {id: us,  label: "当社の貢献", col: 1, row: 1, colspan: 2, tone: accent}
    - {id: nx,  label: "次の一手", col: 3, row: 0, rowspan: 2, tone: light}
  edges:
    - {from: bg, to: f1}
    - {from: f2, to: us, label: "設計で貢献"}
    - {from: us, to: nx, dashed: true, tone: accent}
```

- `nodes[].tone`: `outline` (default: white, hairline border), `light` (surface fill), `accent`
  (accent fill, white text), `dark` (ink fill, white text). `text` adds a second, smaller line
  and left-aligns the box; a label alone is centered. `text_anchor: middle` on the figure keeps
  the text vertically centered even when boxes carry a `text` line.
- `nodes[].fill` / `nodes[].line` (hex, e.g. `"#DCEBF7"`) override the tone's colours; `groups[].fill` / `groups[].line` do the same for a group panel. Use a pale hue only when it carries meaning, and say what it means (a `legend` or the text). The label turns white on a dark fill. Works in template-fill mode too, where the tones follow the template's accent.
- `nodes[].shape`: `box` (default), `ellipse` or `pill`. Give a different outline to parts
  that are a different kind of thing from their neighbours, e.g. the steps of a cycle as
  ellipses beside the actors as boxes. Rounded parts center their label and text. Use it to
  carry meaning, never for variety. Arrows between side-by-side
  boxes run level, at the middle of the height the two boxes share.
- `edges` leave by the side that faces the target (right/left for mostly-horizontal, bottom/top
  for mostly-vertical) and carry an arrowhead unless `head: false`. `dashed: true`, `tone:
  accent`, `label` (placed above the row for horizontal edges, beside the line for vertical).
- `groups` are drawn first, behind the nodes they cover; a labelled group on row 0 reserves a
  0.3 in head for its label. The label is `panel_label` size and muted by default; when the groups
  are the figure's main points, set `group_label_size` (pt; the head grows to fit) and
  `group_label_color` (`ink` / `accent` / `muted`) on the figure.
- `validate_deck.py` requires at least two nodes, unique ids, and edges that name real nodes.

Parts are named `part/node`, `part/group`, `part/connector`, `part/text`, so `audit_pptx.py`
counts them as composed structure. `extract_deck.py` cannot read a figure back into its spec
and reports a LOSS naming the parts; keep the spec that drew it.

#### diagram options for alignment and connectors (opt-in)

```yaml
figure:
  kind: diagram
  align: left                  # every box: label and text both left (or center); also nodes[].align
  edge_label_pos: line         # horizontal edge labels sit just above the line, not above the boxes
  edges:
    - {from: hub, to: a, route: hv}          # across, then down into a's top
    - {from: hub, to: c, route: elbow}       # out, across, in: three square segments
    - {from: c, to: d, label: 毎日, label_pos: line}
```

- `align` fixes the mixed column a diagram otherwise draws (a label-only box centered next to a
  box with `text` left-aligned). Without it nothing changes.
- `route`: `elbow` (H-V-H or V-H-V by the main direction), `hv`, `vh`; `edge_route` on the
  figure sets it for all edges. A label on a routed edge goes on its longest segment.
- `label_pos: line` (or `edge_label_pos` on the figure) warns when the label is wider than the
  gap it sits in.
- `nodes[].tone: none` draws text with no fill and no border; `nodes[].label_color` colors the
  label (`accent` / `muted` / a hex).

### cycle
```yaml
figure:
  kind: cycle
  height: 2.4                  # ring_width (default ≈ 2.4 × height), node_width, node_height
  center: {label: 毎週}         # optional label in the middle
  items:                       # 3–8 steps, clockwise from the top (start: -90, direction: ccw)
    - {label: 分析, text: つないだデータで}
    - {label: 判断, text: 根拠を示す}
    - {label: 合意, text: 組織どうしで}
    - {label: 実行, text: 業務に反映する, edge: 結果が戻る}   # edge = label on the arrow to the next step
```
Steps default to `shape: ellipse`, `tone: light` (`node_shape` changes the default); arrows are
accent (`edge_tone: muted`), and the last returns to the first unless `closed: false`.

### matrix
```yaml
figure:
  kind: matrix
  corner: 項目                  # optional top-left label
  columns: [EU, 米国, 日本]      # header cells, tone `header_tone` (dark)
  marks:                       # one look per value, everywhere in the grid
    - {mark: 義務, tone: outline, color: accent, label: 法律・規則で求める}
    - {mark: 任意, tone: light, color: muted, label: 指針・任意}
    - {mark: —, tone: none, color: muted, label: 定めなし}
  legend: true                 # list the marks that have a label, under the grid
  rows:
    - label: 出どころ
      cells: [{mark: 義務, text: 記録と要約}, {mark: 義務}, {mark: 任意, text: 説明}]
    - label: 前処理
      cells: [{mark: 義務}, {mark: —}, {label: 個別の説明, tone: accent}]
```
- A cell is `{mark, label, text, tone, color}` or a plain string. Tone comes from the cell, then
  its mark, then `outline`. Every cell is left-aligned and vertically centered (`align`,
  `text_anchor` override); header cells are centered (`header_align`).
- `label_width` (0 drops the label column), `row_height` / `height`, `header_height`,
  `col_widths` (weights), `row_tone` (light), `gap_x` / `gap_y`.
- `flow: true` draws an arrow between neighbouring cells of a row (problem → mechanism → aim).
- `validate_deck.py` errors when a row's cell count differs from `columns`, and warns on a cell
  mark missing from `marks`.

### bands
```yaml
figure:
  kind: bands
  cols: 4                      # optional shared grid so the rows line up
  label_width: 1.8
  arrows: up                   # optional arrow between layers (up / down); bands[].arrow_label
  fill: false                  # true paints a panel behind each band
  bands:
    - {label: 法律, items: [{label: EU, text: AI 法}, {label: 韓国, text: AI 基本法}]}
    - {label: 規則と標準, text: 当局の審査に向けて, items: [{label: 中国, span: 2}]}
    - {label: 任意, tone: light, items: [日本, 英国]}
```
The left cell names the band (`tone`, default `label_tone` dark). Items are figure boxes
(`label`, `text`, `tone`, `shape`, `span`); `band_height` or `height`, `weight` per band.

### stack
```yaml
figure:
  kind: stack
  gap: 0.18
  parts:                       # two or more figures, top to bottom; each may have a `title`
    - {kind: cycle, title: 判断と合意のループ, height: 2.0, items: [分析, 判断, 合意, 実行]}
    - kind: bands
      title: ループを支える土台
      bands:
        - {label: 意味, tone: accent, items: [業界の共通の言葉]}
        - {label: 信頼, tone: dark, items: [身元・利用条件・記録]}
```
When the slide is short, every part is scaled by the same factor (titles and gaps keep their size).

### legend (any figure kind)
```yaml
figure:
  kind: diagram
  ...
  legend:
    - {label: 回す行い, tone: light, shape: ellipse}
    - {label: 組織, tone: outline}
    - {label: 合意の前の流れ, line: dashed}
```
A row of keys under the figure (0.34 in, counted in the figure's height): a swatch in the tone
and shape, or a short line for `line: solid | dashed`. Use it when a color or an outline carries
meaning the reader would otherwise have to guess; `matrix` builds it from `marks` with `legend: true`.

### Figure patterns (2.16): pyramid, funnel, venn, tree, hub, swimlane, before_after

Each draws one pattern of `references/figure-patterns/`; `find_pattern.py` gives a spec to
start from. Every part is a native shape (levels and stages are freeforms, circles are ovals),
named `part/node` / `part/connector` / `part/fig-text`, and every label is slide text.

```yaml
figure: {kind: pyramid, items: [{label: 洞察, text: なぜ欠品したか, tone: accent}, {label: 情報}, {label: データ}]}
figure: {kind: funnel, items: [{label: 申請, value: 1200件}, {label: 承認, value: 410件, tone: accent}]}
figure: {kind: venn, sets: [病棟, 薬剤部, 仕入先], overlap: 共有の記録}
figure:
  kind: tree
  direction: right              # right: logic / MECE tree; down: org chart; left: causes → effect
  arrows: none                  # none (default; `in` for left) / out / in
  level_widths: [1, 1, 1.6]     # right / left only: give the leaves more room
  root: {label: 納品の遅れ, children: [{label: 予測, children: [季節の山を外す]}, 発注, 輸送]}
figure: {kind: hub, center: {label: 取引所}, items: [病棟, 薬剤部, 仕入先, 経理], arrows: none}
figure:
  kind: swimlane
  lanes: [{id: w, label: 病棟}, {id: s, label: 調達課}]
  steps: [{id: r, lane: w, col: 0, label: 依頼}, {id: a, lane: s, col: 1, label: 承認, tone: accent}]
  edges: [{from: r, to: a, label: 申請}]   # an edge that changes lanes turns once (route hv)
figure:
  kind: before_after
  change: 共有の記録へ           # label under the arrow; `pairs: true` = one arrow per row
  before: {label: いま, items: [表A, 表B]}
  after: {label: これから, items: [一つの記録]}
```

- Tones are the diagram's (`outline` / `light` / `accent` / `dark` / `none`); defaults are light
  levels, an accent hub center, a dark tree root, outline leaves and steps.
- A pyramid level or funnel stage warns when its label is wider than the shape; move the words
  to `text`. A venn overlap warns when its label is wider than the overlap.
- `validate_deck.py` errors on a pyramid / funnel with one level, a venn with other than 2 or 3
  sets, a tree without children, a hub without a center or with fewer than 3 spokes, a swimlane
  step in an unknown lane, and `pairs: true` with unequal sides.
- `arrow: false` on `before_after` makes it a plain A-versus-B comparison.

### table
```yaml
- type: table
  title: "Action title — what the table proves"
  columns: ["方式", "初期費用", "年間運用", "備考"]   # optional header row
  rows:
    - ["方式A", "1.2億円", "2,400万円", "既存資産を流用"]
    - ["方式B", "0.9億円", "1,800万円", "推奨"]
  widths: [1, 1, 1, 2]              # optional relative column widths
  font_size: 14                     # optional, pt; template-fill mode only
  source: "出典: 社内試算 2026-07"
```
`rows` may also be a list of dicts keyed by the `columns` names. The table is inserted at the
**body placeholder's** region and adopts its placeholder marker, so it stays master-governed.
Default mode draws it plain — no banded template style, transparent cells, bold header with an
ink hairline under it, grey hairlines between rows; template-fill mode uses the template's
own table style, and `font_size` sets the text size of every cell (and lets rows shrink to
fit), for templates whose table style is too large for the body region. Readability ceilings the linter enforces: **6 columns, ~8 rows**. Beyond that,
split the table or move the detail to an appendix — a slide is not a spreadsheet.

### chart
```yaml
- type: chart
  title: "Action title — the conclusion the chart supports"
  chart: column          # column | bar | line | area | pie | doughnut
  categories: ["1年目", "2年目", "3年目"]
  series:
    - name: "方式B"
      values: [1800, 1800, 1800]
    - name: "方式C"
      values: [1200, 1200, 1200]
  legend: true           # optional; default = only when there is >1 series
  gridlines: false       # optional; default off (value axis)
  x_title: "距離（km）"   # optional; axis titles with the unit. x = category axis (vertical in `bar`),
  y_title: "時間（分）"    #   y = value axis. Not for pie/doughnut
  data_labels: false     # optional
  highlight: "3年目"      # optional; the category or series the title is about
  source: "出典: 社内試算 2026-07"
```
**`highlight:` puts the color where the title points.** It takes a category (`"Q3"`), a series
name, a list of either, or `{at: "Q3", style: outline}` for a heavy outline instead of a fill.
A single-series `column` / `bar` chart with no `highlight` is drawn in one neutral grey, so set it
whenever the title is about one bar. An unknown name is an ERROR in `validate_deck.py`. The value
axis stays. Default mode only.

Also inserted at the body placeholder's region with its placeholder marker. Default mode gives
one accent-led palette, no chart-area border and **no chart title** — the slide title carries
the message, so a chart title would repeat it. Template-fill mode leaves colors to the
template's theme. `series` may also be given as a mapping `{name: [values]}`. Pie/doughnut take
exactly one series and stay readable to about 6 slices; past that use `bar`.

### panels

Two side-by-side panels, each a vertical stack of text blocks and native
figures, plus an optional takeaway band across the bottom. Use it for a dense
one-page overview (two contrasting situations and what follows from them) when
the figures must stay editable in PowerPoint.

```yaml
- type: panels
  title: "Action title"
  left:
    blocks:
      - text:
          - {style: label, text: "世界の動き"}        # label / heading / lead / body / note
          - {style: lead,  text: "29%から **15%** に低下"}   # **…** = inline emphasis (large, accent)
      - figure: {kind: stacked_bar, segments: [{label: "A", value: 0.15, tone: accent},
                                               {label: "B", value: 0.70, tone: dark},
                                               {label: "他", value: 0.15, tone: light}]}
      - figure: {kind: staircase, items: ["①…", "②…", "③…", "④…"], height: 1.15}
  right:
    blocks:
      - text: ["…"]
      - figure: {kind: flow, items: ["A", "B", "C"], feedback: "C の停止が A に及ぶ"}
  takeaway: {label: "今後に向けて", text: "One sentence", note: "One supporting line"}
  source: "出典: …"
```

Every sentence is slide text: the first text block of each column goes into
that column's body placeholder (re-placed, named `part/panel-text`), later
blocks are `part/text`. Figures are drawn from native shapes (`part/bar`,
`part/step`, `part/node`, `part/connector`), never pictures, so labels and
shapes can be edited in place. Sizes come from `meta.size` keys `panel_label`,
`panel_heading`, `panel_lead`, `panel_body`, `panel_note`, `panel_emph`,
`panel_takeaway`, `panel_fig`, `panel_fig_label`. Write emphasis the Japanese
way — the number inside the sentence (`29%から **15%** に低下`), not a big
number with a small caption above it. Default mode only.

Figure kinds are `stacked_bar` (shares in one bar), `staircase` (ordered
levels; items may be `{label, text}`), `flow` (boxes joined by arrows, with an
optional dashed `feedback` arrow back to the first), `chips` (a row of
equal tags) and `diagram` (boxes on a grid joined by arrows — see
[Native figures](#native-figures)). A text block may set `box: true` to sit on a light panel, and any
block may set `gap:` (in) before the next one. `validate_deck.py` refuses any
other figure kind rather than letting the build drop it.

## One-pager types

One slide that carries the whole argument. Which shape to use, and why, is in
`references/one-pagers.md`; the samples are `assets/samples/onepager-*.yaml`.

### panels (brief / event report)
`panels` takes `columns:` (2–4) in place of `left:` / `right:`, an `arrows: true` flag that joins
the columns left to right (context → findings → next), and a `tiles:` row above the columns.

```yaml
- type: panels
  title: "鍵は動機とお金の流れの設計"
  lead: "3 名が別の領域から同じ壁を挙げた"
  tiles:                                         # optional facts row (2–6)
    - {number: "521", label: "聴講"}
    - {number: "4", label: "登壇者"}
  arrows: true                                   # chevrons between the columns; no hairlines
  columns:
    - label: "背景"
      blocks: [{text: ["…"]}]
    - label: "当日わかったこと"
      blocks: [{text: [{style: body, text: "① …"}, {style: body, text: "② …"}]}]
    - label: "次の一手"
      blocks: [{figure: {kind: flow, items: ["論文化", "検討会", "続きの場"]}}]
  takeaway: {label: "結論", text: "One sentence"}
```

### dashboard
```yaml
- type: dashboard
  title: "計画どおり。認証だけが 2 週遅れ"
  tiles:                                         # required, 2–6
    - {number: "92%", label: "店舗準備", delta: "+7pt 前月比", tone: accent}
    - {number: "14 日", label: "認証の遅れ"}
  columns:
    - {label: "状況", blocks: [{text: ["…"]}]}
    - {label: "次の 2 週", blocks: [{figure: {kind: chips, items: ["報告書", "発表日"]}}]}
  takeaway: {label: "お願い", text: "発表を 2 週ずらす承認"}
```

### decision
```yaml
- type: decision
  title: "未認証で出すより 2 週遅らせる"
  lead: "日程を守るか、2 週遅らせるか、暫定ラベルで出すか"   # the question being decided
  options:
    - {label: "日程維持", text: "計画どおり出荷"}
    - {label: "2 週延期", text: "報告書を待つ"}
    - {label: "暫定ラベル", text: "暫定表示で出荷"}
  criteria:                                       # one row per criterion; marks per option
    - {label: "法的リスク", marks: ["×", "◎", "△"]}
    - {label: "売上", marks: ["◎", "○", "○"]}
  recommend: {option: "2 週延期", reason: "2 週の売上は取り戻せるが回収は取り戻せない", owner: "COO", by: "5/20"}
  recommend_label: "推奨"                          # optional (default 推奨); options_label names the text row
```
The options and criteria are a plain table (the recommended column in bold accent) and the
recommendation sits in an accent-outlined band at the bottom. `validate_deck.py` requires 2–4
options, named criteria, and a recommendation that is one of the options.

## Composed archetypes

Five types below are **compositions**, not text containers: the renderer draws
them from the body placeholder's region. Each one exists for one shape of
content, and the item count is part of that claim — `validate_deck.py` enforces
the ranges, because a count outside them means the content is not that shape.

The composition is what carries the meaning, so pick the type from the content:
equivalent units → `cards`; a real sequence → `steps`; two meaningful axes →
`matrix`; a figure and its reading → `split`; a turn in the argument →
`statement`.

### cards
```yaml
- type: cards
  title: "Action title"
  cards:                              # 2-4 EQUIVALENT units
    - {label: "承認の直列化", text: "5部署を順に回すため平均42日"}
    - {label: "仕様の後出し", text: "着手後の変更が6割で発生"}
  emphasis: 1                         # optional, 1-based: color one label
  source: "出典: …"
```
Equivalence is the condition. Items that are not the same kind of thing are a
list; use `bullets`. The units are columns separated by thin vertical lines: no fill, no box,
no rounded corners. Label and text are set as large as the columns allow, the columns are at
least half the body region tall, and the row sits a little below the title, so a few words per
column do not leave a thin strip above an empty half page. `meta.shape.fill` (or a slide's
`fill: 0.8`) makes the row taller still.

### steps
```yaml
- type: steps
  title: "Action title"
  steps:                              # 3-5 stages, in order
    - {label: "起案", text: "現場が申請"}
    - {label: "一次審査", text: "部門長"}
    - {label: "決裁", text: "役員"}
```
The **only** archetype that draws arrows, because here the arrow encodes the
order the content actually has. Stages are numbered (1, 2, …) for the same
reason. If the items have no order, they are `cards`.

### lead
```yaml
- type: lead
  title: "Action title"
  lead: {label: "並列承認への切替", text: "規程改正だけで来月から着手できる"}
  rest:                               # 2-3 supporting items
    - {label: "帳票の統合", text: "来期に検討。効果は限定的"}
    - {label: "制度改正", text: "半年かかる。並行して準備"}
```
The one archetype whose parts are deliberately **unequal**: the lead takes 46% of
the width and the full height, the rest stack beside it. `cards` says "compare
these"; `lead` says "this one, and the others are context". Area is the argument,
so use it only when one item really does outweigh the others.

### matrix
```yaml
- type: matrix
  title: "Action title"
  x_axis: ["着手が遅い", "着手が早い"]   # [low, high]
  y_axis: ["効果が小さい", "効果が大きい"]
  quadrants:                          # exactly 4: TL, TR, BL, BR
    - {label: "制度改正", text: "効果は大きいが半年かかる"}
    - {label: "並列承認", text: "規程変更だけで来月から"}
    - {label: "帳票統合", text: "効果は限定的で工数も大きい"}
    - {label: "テンプレ整備", text: "すぐ効くが効果は小さい"}
  emphasis: 2
```
Both axes have to mean something and all four quadrants have to say something.
A matrix with an empty quadrant is four boxes wearing a matrix.

### split
```yaml
- type: split
  title: "Action title"
  figure: {kind: flow, items: ["A", "B", "C"]}   # a native figure (see Native figures) …
  # image: "media/site.jpg"           # … or a PHOTOGRAPH; a drawn diagram is never an image here
  heading: "読み取れること"            # optional, accent-colored
  bullets: ["…", "…"]                 # <= 4 — the figure is the message
  flip: true                          # optional: figure on the LEFT
  ratio: 0.32                         # optional: the TEXT column's share (0.25-0.50)
  source: "出典: …"
```
The asymmetric composition — 38% reading, 62% figure, either way round (`flip`).
`ratio` moves that split when the figure needs it: a wide figure wants more of
the slide (`0.30`), a tall one less (`0.45`). A very wide figure (about 2:1 or
wider) is usually a full-width `image` slide instead — in a side-by-side it ends
up small no matter how the columns are set. Symmetry claims the two
halves are equal; a figure and its explanation are not. The text stays in the
layout's body placeholder (re-placed into the narrow column), so the slide is
still master-governed.

### statement
```yaml
- type: statement
  text: "調達に3か月かかる限り、どの改善案も間に合わない"
  sub: "第2四半期 事業レビュー"        # optional
```
One sentence, alone — the deck's punctuation at a turn or a verdict. Keep it to
about 46 display-width characters so it lands in one breath. It is not "a slide
with little on it": emptiness here is the emphasis.

Composition: sentence / gloss, no rule. Built on its own **"Statement"** layout
(the stock "Content with Caption" layout, renamed): the sentence sits in the
TITLE placeholder, bottom-anchored so its baseline is the same whether it runs
one line or three; `sub` goes in the layout's BODY placeholder below it. The size
auto-fits down from `statement` to `statement_min` within three lines and warns
past that: a fourth line means two sentences.

#### The four large-type pages
| Type | Composition | Line |
|---|---|---|
| `title` | title / rule / subtitle, with name, affiliation and date near the foot | thin grey rule across the text width |
| `section` | `1. Title` / rule | the same rule |
| `statement` | sentence / gloss, baseline just below the middle | none |
| `quote` | indented block beside a thin grey bar | the bar |

There is no short colored dash and no oversized `01`: those two marks are what makes an
opener or a divider read as generated.

## Contrast — the dark page and the tonal chart

### invert (section / statement only)
```yaml
- type: section
  number: "2"
  title: "打ち手"
  invert: true            # deep accent-toned page, light text, lighter rule
```
A deck of white slides has no contrast at the **deck** level — every page weighs
the same. One inverted page at a turn in the argument fixes that, and it is not
the drifting band this skill refuses to draw: it is the whole page, so there is
no edge to misalign. Allowed on `section` and `statement` only, because those are
the types that mark a turn. Every color on it is the same hue at a different
lightness.

Use it two or three times in a deck. Inverted pages that repeat stop being
punctuation and become a second template.

### series_style (chart)
```yaml
- type: chart
  chart: column
  series_style: tonal     # focus (default) | tonal
```
| Style | Palette | Right when |
|---|---|---|
| `focus` | accent + greys that recede | One series carries the message and the rest are context |
| `tonal` | one hue at four lightnesses | The series are the same kind of thing and the comparison is between them |

`tonal` steps are at least 0.13 apart in lightness so they survive projection and
greyscale, but a tonal chart still needs its series **labelled at the mark**
(annotation or data labels) rather than by a legend alone — color-blind readers
and photocopiers both flatten a single hue.

### blank
```yaml
- type: blank
  title: "optional title only"
```

## Conventions the spec assumes

- **Action titles.** The `title` should be the takeaway, not a topic. "Q3 ARR grew 22%", not "Q3 Results".
- **Titles fit one line.** Keep a title to roughly 22 full-width characters. The renderer auto-fits down when a title wraps, so a long title silently costs you the size jump between title and body — the length limit is what makes a large title possible.
- **One message per slide.** Split rather than overfill. If bullets need <18 pt to fit, there are too many.
- **Sources on data.** Any slide showing a number gets a `source:`.
- **One accent.** Don't add more colors via `meta`; emphasis comes from the single accent + weight + size.

## Minimal JSON equivalent

```json
{
  "meta": {"accent": "2F5DA8"},
  "slides": [
    {"type": "title", "title": "…", "subtitle": "…"},
    {"type": "bullets", "title": "…", "bullets": ["…", {"text": "…", "level": 1}]}
  ]
}
```
