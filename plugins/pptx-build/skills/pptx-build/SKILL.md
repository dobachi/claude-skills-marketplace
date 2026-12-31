---
name: pptx-build
description: >-
  Generate clean, white-based .pptx decks that don't look AI-made, and rebuild decks that
  already exist (python-pptx). Three modes, one spec: (1) default — grid-anchored
  layout, no bands, composed archetypes (cards / steps / matrix / split / statement)
  picked from the content's shape; (2) template-fill — write into a corporate .pptx/.potx's own
  layouts and placeholders; (3) refactor — `extract_deck.py` reads an EXISTING deck back into a
  spec. Figures are native and editable, never a pasted PNG, from 29 figure patterns
  (cycle, tree, venn …) that `find_pattern.py` searches by intent. Five one-pager
  shapes (brief, dashboard, timeline, decision, event report). A `lead:` line makes claim,
  support and evidence three visible levels; the validator flags buried claims,
  filler slides and AI tells and exports text for ai-tell-reducer. `preview_web.sh`
  makes a browser preview you can comment on. Use for
  "simple white deck", "テンプレに沿ったパワポ", "この資料を作り直して", "1 枚にまとめて",
  "図の文字が編集できない", "どの図にすればいい", "AIっぽい資料を直して", "ブラウザで見たい".
---

> **Language:** Respond in the user's language. If unclear, default to the language of the user's message.

# Clean PowerPoint Generator (python-pptx)

Produces an actual `.pptx` file. Three paths share one spec:

- **Default mode** — a deck that reads as human-designed: white background, quiet typography, one restrained accent, everything snapped to a shared grid. Content is written into the **standard PowerPoint layouts' real placeholders** (title / body / subtitle / picture), never free textboxes floated onto a blank slide — so the deck is master-governed even without a supplied template. The opposite of a default-template AI deck.
- **Template-fill mode** — open a **real** `.pptx`/`.potx` the user provides and write content into **its slide layouts and placeholders**, so the deck inherits the template's master, theme, fonts, and logos. This is what "use our company template" actually means.
- **Refactor mode** — the deck already exists. `extract_deck.py` reads it back into a spec (titles, bullets, tables, charts, images, speaker notes), reports everything it could not represent, and hands you a text file where the argument is cheap to fix. Rebuild through either mode above. See `references/refactor-mode.md`.

**Engine: python-pptx.** Chosen specifically because it can *open* an existing binary template and address its placeholders — the thing PptxGenJS could not do. **Scope = file generation.** For pure design critique, storyboard, or chart-selection advice without producing a file, use the **design-for-agents** skill (this skill's principles are drawn from it). Use **marp-slides** when the user wants Markdown-authored slides.

## Rule zero: never hand-write python-pptx for a deck

Generate every deck through `build_deck.py` with a spec. Do not write an ad-hoc script, do
not "just add one slide" with `python-pptx` afterwards, and do not "just fix" an existing
deck by patching its shapes with `python-pptx` — extract it and rebuild (`extract_deck.py`). Hand-written generation reaches
for `slide_layouts[6]` ("Blank") + `add_textbox()`, and the result is the failure this skill
exists to prevent: **nothing lands in a placeholder, so the slide master governs nothing** —
titles drift, the template's fonts and logos are ignored, and a rebrand means editing every
slide by hand.

When the spec seems not to cover what you need:

| Situation | Do this — not a hand-rolled script |
|---|---|
| A table is needed | `type: table` (rows/columns land in the body placeholder's region) |
| A chart is needed | `type: chart` (column / bar / line / area / pie / doughnut) |
| A diagram is needed | First say its logic and run `find_pattern.py` (below); then a **native figure**: `type: figure` (full width), `split` with `figure:` (beside its reading), or a figure block in `panels`. Never a rendered PNG/SVG |
| A photograph, a screenshot, someone else's figure | `type: image` with `image_kind: photo \| screenshot \| external` — the only things that belong in a picture |
| Something genuinely unsupported | Extend `build_deck.py` and `references/spec-format.md` — the generator is the artifact, not the deck |

`validate_deck.py` errors on an unknown `type:`, and `audit_pptx.py` (below) fails any deck
whose text ended up in free textboxes. If either fires, fix the generator or the spec.

## Rule one: a drawn diagram is never a picture

A diagram rendered to PNG or SVG and pasted onto a slide is the second failure this skill
exists to prevent. The audience cannot fix a typo in it, the template's fonts do not reach it,
it blurs when projected, and the next revision means redrawing it from scratch. **Every word on
a slide is editable slide text**, including the words inside boxes and on arrows.

So a figure is built from the native vocabulary, and the shape of the content picks the kind:

| The figure shows | Kind | Where it goes |
|---|---|---|
| Things related by arrows, in any arrangement (actors, systems, a one-page overview) | `diagram` — nodes on a `cols` × `rows` grid, edges between ids, optional `groups` | `type: figure`, `split figure:`, or `panels` |
| One left-to-right sequence, optionally with a feedback loop | `flow` | same |
| Ordered levels, maturity, escalation | `staircase` | same |
| Shares of one whole | `stacked_bar` (or `type: chart`) | same |
| A set of equal tags | `chips` | same |
| Steps that repeat as a loop (plan → act → check → back) | `cycle` — steps on a ring, arrows round it | same |
| A comparison grid: options × criteria, values like required / voluntary / — | `matrix` — header row, row labels, cells; `marks` give each value one look and `legend: true` says what it means | same |
| Layers or strength groups, each named at its left (a reference stack; law / rule / voluntary) | `bands` — one row per layer, items spread by `span` | same |
| Two of the above, one over the other (a loop on top of the layers it runs on) | `stack` — `parts:` of figures, each with an optional `title` | same |
| Levels resting on a wider base / counts shrinking through stages | `pyramid` / `funnel` — labels inside, `text` in a column beside | same |
| What two or three groups share | `venn` — translucent circles, the overlap named | same |
| A breakdown (MECE / issue tree), an org chart, causes converging on an effect | `tree` — `direction: right / down / left`, square brackets | same |
| One center related to each of the others | `hub` — the parts evenly around it | same |
| Who does what, in what order | `swimlane` — a lane per actor, steps by `col` | same |
| The state before and after a change (or A vs B with `arrow: false`) | `before_after` | same |
| A real 3–5 stage process with its own text per stage | `type: steps` | its own slide |
| 2×2 with named axes | `type: matrix` | its own slide |

`validate_deck.py` refuses `image_kind: drawing`, and warns on any `image:` that is not a
photograph (`.jpg` / `.heic`) unless the spec declares `image_kind: photo | screenshot |
external`. `document-figures` is for pulling figures *out of* existing documents and for
targets that are not PowerPoint; it is not how a deck gets a diagram. If the content needs a
shape the vocabulary lacks, extend `_diagram` in `build_deck.py` — the generator is the
artifact.

## Rule two: the reader must find the claim in one glance

The flattest failure a generated deck has is a long assertion title at 24 pt over a list of
equal bullets at 18 pt: everything is a sentence, nothing is the point. Three levels, each a
visible step apart, and the claim always at the top:

| Level | What it is | Size (default) | Written as |
|---|---|---|---|
| **Title** | the claim, short enough to read as one unit | 28–34 pt | a short assertion, about 20 characters in Japanese; not the whole argument |
| **`lead:`** | the one sentence that supports the title | 20 pt bold | the sentence you would otherwise have crammed into the title |
| **Body** | the evidence | 18 / 16 pt | bullets, a table, a figure, a composed part |

`lead:` works on every content type: a bullets slide writes it as the first paragraph; a table,
chart, figure, two-column or composed slide gets it as a band across the top of the body region
(the content below is re-placed under it). The title floor is **28 pt** (was 24): a title that
needs a third line at 28 pt is two claims, and `validate_deck.py` says so. It also warns when a
title runs past ~26 characters (the claim is buried in a sentence), and when a short list under a
title fills under a third of the body (filler: add the `lead:`, merge, or give the content its
shape). One-pager text has its own floors — 12 pt for notes, 14 pt for anything read at a glance —
because a one-pager is read on paper, not projected.

## The three guarantees this skill is built around

1. **White-based and quiet (default mode).** `#FFFFFF`/`#FAFAFA` paper, near-black ink (`#222222`), neutral grey rules, and one accent that appears only on the thing the slide points at (`emphasis:`, a chart's `highlight:`, a `big_number`). No gradients, shadows, WordArt, or clipart.
2. **No drifting bands (default mode).** The classic ugly AI/Office tell is a full-width colored rectangle behind each title that ends up a few pixels off from slide to slide. This skill **never draws per-slide bands.** The only line is a thin grey rule across the text width on `title` and `section` pages, computed once from the shared grid (`meta.rule: "all"` adds it under content titles, `false` drops it). See `references/anti-band-design.md`.
3. **Honors a real template (template-fill mode).** Pass `--template corp.pptx`. python-pptx opens it, and each spec slide is mapped to one of the template's **layouts** and written into its **placeholders** (title, body, subtitle, picture). The template's own master/theme/fonts/logos come through untouched. See `references/template-mode.md`. A template that names placeholders for the source line, the section label and the section number, and ships a figure-and-text layout, gets those filled too — then nothing but the composed parts is drawn per slide.

## Three more things the default mode guarantees

These target the failure modes that make generated decks look careless. All are automatic — you don't configure them.

4. **Master-governed placeholders that never overlap.** Default mode builds every slide on a **standard PowerPoint layout** (Title Slide / Section Header / Title and Content / Two Content / Picture with Caption / Blank, plus "Content with Caption" renamed **Statement** for the one-sentence page) and writes titles **and body content** into that layout's real **placeholders** — never free textboxes on a blank page. Each placeholder's geometry is set once on the layout (the "use the slide master" property — edit a layout later in PowerPoint and every slide built on it moves together). Title boxes are **bottom-anchored**, so a long two-line title grows *upward* into the top margin and can never collide with the body. The title size **auto-fits** to the largest value that stays within two lines; body placeholders have autofit turned **off** so the template's shrink-to-fit can never override the readable-size floors (#5).
5. **Text stays readable — it is never shrunk to fit.** Every size flows through one type scale with floors (`title_min` 24pt, `body`/`body_sub` 18/16pt). When a title or body genuinely won't fit at those sizes, the build prints a `warning:` telling you to **split or shorten** that slide — it does not silently shrink text to an unreadable size. One message per slide; split rather than cram. Tune floors with `meta.size` (see `references/spec-format.md`).
6. **Figures get a real caption, not a footnote.** An `image` slide's `caption` is a **bold, readable label** and its `note` (alias `description`) is a wrapping explanation at a readable size; the image height is reduced automatically to reserve room for them, so figure and explanation never collide. Give every figure a `caption` that names it and a `note` that states the takeaway.

## How to use it

Everything lives in `assets/`. Run the commands from there.

### 0. Install deps (once)

```bash
cd assets && pip install -r requirements.txt   # python-pptx + PyYAML
```

### 0b. Refactoring an existing deck? Extract it first

```bash
python3 extract_deck.py old.pptx -o deck.yaml   # + deck_media/ for its images
```

This recovers titles, bullets (with levels), two-column headings, tables,
charts, figures, sources and speaker notes into a spec, and prints a report of
what it could **not** carry (SmartArt, grouped drawings, decoration, animations).
Exit `1` means there are `LOSS` lines to decide on; `2` means the file is not a
`.pptx`. Then continue from step 1b below — the spec is content, not a finished
deck: rewrite topic titles into action titles and split multi-message slides
before rebuilding. Full procedure: `references/refactor-mode.md`. What to fix and
in what order: **design-for-agents**'s `playbooks/pptx-mode-refactor.md`.

Never patch an existing deck's shapes with hand-written python-pptx. If the deck
is already master-governed (`audit_pptx.py old.pptx` reports no errors) and only
a few slides need edits, patch it **in PowerPoint** instead of rebuilding.

### 1. Write a spec

Author a small YAML (or JSON) spec describing slides. Start from `assets/deck.example.yaml`. Full field reference: `references/spec-format.md`.

- Use **action titles** — state the conclusion ("解約率は3四半期連続で低下、ただし新規獲得が鈍化"), not a topic label ("解約率").
- One message per slide. If a slide carries two arguments, split it.
- The **same spec** drives both modes — you don't rewrite it to switch.
- **Start from a sample if the argument shape is known.** `assets/samples/` has argument-shaped specs — `recommendation-scqa` ("we should do X"), `progress-review` ("on track except Y"), `analysis-decision` ("choose B") — each a clean SCQA + Pyramid-Principle skeleton you adapt rather than inventing structure from scratch. See `assets/samples/README.md`.

### 1-0. Before any drawing: write the brief and have it confirmed

Each content slide gets a `brief:`: its `claim` (one sentence the reader should be able to
repeat) and a `path` of 2-4 steps, each naming what on the slide shows it. Then
`validate_deck.py deck.yaml --require-brief --brief briefs.md`, show the sheet to whoever owns the
argument (with the slide image beside each claim), and draw only when they agree. Every content
slide also carries a `lead:` that answers "so what?". Details: `references/brief.md`.

### 1a. Before drawing a figure: state its logic, then pick a pattern

A figure is chosen by what it has to show, not by what looks interesting. For every figure:

1. **Say its logic in one line** — 「3つの方式を同じ軸で比べる」, 「繰り返す」, "who does what".
   If that line will not come, the slide needs a sentence, not a figure.
2. **Search the catalog**: `python3 find_pattern.py "3つを比べる"` (Japanese or English). It
   ranks patterns from `references/figure-patterns/patterns.yaml`, says why each matched, when
   to use it and when not, what makes it look good, the image of it, and a spec to adapt.
   `--show ID` prints one in full; `--list` all 29. Exit 0 found, 1 nothing matched, 2 usage.
3. **Pick one and adapt its spec**, keeping its design notes (one accent, one shape per kind of
   thing, labels inside, everything on the grid). Only when no pattern fits, compose a `diagram`.

The index with images: `references/figure-patterns/README.md`; every pattern rendered in one
deck: `assets/samples/figure-patterns.yaml`.

### 1b. Validate the structure and narrative (before you render)

```bash
python3 validate_deck.py deck.yaml          # lint + print the title-only "spine"
```

This does two things a renderer can't: it **lints** the spec (action titles present, one-message density, sources on data, section structure, duplicate titles, overflow — each a finding with a severity, nonzero exit on ERROR) and it prints the **narrative spine** — every title in order, grouped by section. Read that spine end-to-end against `references/narrative-and-logic.md`: one governing thought? MECE sections? does the close deliver the open? Fix the argument here, where edits are cheap, before generating the file.

It also prints `pattern hint:` lines (INFO, never a failure) when a diagram's shape matches a pattern that draws it better: a loop laid out as a line, a table built from loose boxes, every edge through one node, three scattered fills with no legend.

### 2a. Generate — default white-minimal look

```bash
python3 build_deck.py deck.yaml -o out.pptx
python3 build_deck.py deck.yaml -o out.pptx --theme themes/brand-example.json   # transcribed brand palette
```

Set `meta.accent` to the brand color; leave the rest of `meta` unless asked.

### 2b. Generate — fill the user's real template

```bash
# 1. INSPECT the template first — this is the step that prevents "the title placeholder
#    isn't being filled": it prints each layout's index and each placeholder's idx/type.
python3 inspect_template.py corp.pptx

# 2. (Optional) write a starter role->placeholder map, edit any wrong guess, and pass it.
python3 inspect_template.py corp.pptx --map > map.json

# 3. Build into the template. Without --map, layouts/placeholders are auto-detected.
python3 build_deck.py deck.yaml -o out.pptx --template corp.pptx
python3 build_deck.py deck.yaml -o out.pptx --template corp.pptx --map map.json
```

The command prints which layout each slide landed on. If a slide picked the wrong layout, pin it in `map.json` (or per-slide via `layout:` in the spec) and rerun. See `references/template-mode.md`.

### 3. Audit the produced file (mechanical, do not skip)

```bash
python3 audit_pptx.py out.pptx      # nonzero exit on ERROR
```

`validate_deck.py` lints the *spec*; this lints the *artifact*. It reports, per slide, the
layout used and whether content sits in placeholders, and it **errors** when a slide's text
is in free textboxes instead — the signature of a hand-rolled deck or a template-fill that
landed on the wrong layout. It also warns on placeholders that pin their own geometry
(they stop following the layout), empty placeholders, and mixed slide masters.

### 4. Preview and QA

```bash
bash render_preview.sh out.pptx        # -> preview/slide-*.png via LibreOffice
```

Read the PNGs back and run the checklist below. LibreOffice may substitute fonts, but it faithfully shows alignment, placeholder fills, and the no-drift property.

**Before judging a preview on a new host, run `fc-match "Yu Gothic"`.** Linux has no Yu Gothic; a stock Ubuntu draws every Windows Japanese face, Yu Mincho included, in Takao P Gothic. Line wrapping and overflow never match PowerPoint, because no free font has Yu Gothic's widths. What to install, how to map the names, and how to make a deck look the same on both sides (BIZ UDPGothic): `references/fonts.md`.

### 5. Preview in a browser (PC or phone)

```bash
bash assets/preview_web.sh out.pptx -s deck.yaml -o preview-web      # pptx -> PDF -> JPEG -> index.html
bash assets/preview_web.sh out.pptx -o preview-web --serve 8765      # ... and serve it on 127.0.0.1:8765
```

The deck as one web page, so nobody has to download and open the `.pptx`. On a PC, open the local
URL or the Artifact and read the whole deck in a browser tab; on a phone, review from anywhere.

One self-contained folder (`index.html` + `img/s-NNN.jpg`, inline CSS/JS, no external requests): one
column of slides with `p.N` and the title (centred, at most ~1070 px wide on a PC, full width on a
phone), a sticky header with section chips, a page-number box, the current page, `index.html#p37`
links, and on a PC the keys j/→ next, k/← previous, g for the page box. Titles and sections come
from the spec (`type: section`) or, without `-s`, from the deck itself. Options: `-r` DPI (110),
`-q` JPEG quality (78), `--title`, `--subtitle`, `--lang`, `--serve [ADDR:]PORT`,
`--serve-only [ADDR:]PORT`. A count mismatch between images and slides stops with exit 1 instead
of writing a shorter page.

Two ways to hand it over, in `references/web-preview.md`:

- **Artifact**: publish `index.html` with the folder as `root` and the changed `img/s-NNN.jpg` as
  `files`. **Inserting or deleting a slide shifts every later page number**: publish every image
  from that point on, not only the new one. A text fix needs only its own image.
- **Local URL** (where Artifacts are not reachable): `--serve` starts `python3 -m http.server` in
  the background, bound to `127.0.0.1` by default (this PC only). For another PC or a phone, bind
  an address it can reach (`--serve "$(tailscale ip -4):8765"` or a LAN address), never `0.0.0.0`
  by default: the deck may be unpublished. Stop it by the PID from `ss -ltnp | grep ':8765 '`,
  never `pkill -f`.

Reviewers write comments as "p37 …"; the page-number box and `#pN` links are what make those
numbers cheap to follow, so keep the page numbers in step with the deck.

**Speaker notes on the page (`--notes show|hide`, opt-in).** Each slide carries its notes (the
spec's `notes:`, else the `.pptx` notes page) under the image, with a **Notes** switch in the header
(key `n`); `show`/`hide` is how a first visit opens, and a reader's choice is kept per browser.
Without `--notes` no note text is written into the page, so a shared preview never leaks notes. For
a talk, turn it on: reviewers judge what will be said as much as what is shown.

**Comments on the page (`--comments`, opt-in).** Each slide gets status buttons (`OK / 要修正 /
質問`, or `--review-labels`) and a comment box with 確定 (Enter saves, Ctrl+Enter adds a line) and
完了, which moves the comment into a small-text history under the box; the header a filter, a
counter and Export.
Published as an Artifact with `capabilities: {db: {}, downloads: {}}`, comments save live to the
artifact's db (collection `reviews`, one document per slide keyed by the spec's slide `id`,
else by its title, so inserting slides moves no comment) and everyone the artifact is shared with
sees them. On a local URL started with `--serve` they are saved on the server as
`OUT/reviews/<key>.json` and shared the same way (`assets/preview_server.py`); anywhere else they
stay in that browser's localStorage, and the page says so. Export copies or downloads them as
`p12 [slide-id] 要修正: …` lines from any environment. Read them back with ArtifactData `list`
(collection `reviews`, `out_dir`) — or, from the server, `OUT` itself — and `assets/preview_comments.py`, which re-maps slide ids to the
current pages (`--spec`) and writes them into a review-roundtrip sheet (`--sheet`). After handling
one, mark it resolved with `assets/preview_resolve.py OUT --page N --note "…"` so the reviewer
sees what was done under the box. Without the
flag the page is byte-for-byte what it was. Details in `references/web-preview.md`.

## One-pagers: five shapes, all native

A one-pager carries the whole argument on one slide, and its shape follows from what the reader
must do with it. Pick from these; never paste a drawn picture (Rule one). Each has a sample in
`assets/samples/onepager-*.yaml` and the reading rules are in `references/one-pagers.md`.

| The reader should… | Shape | Type | Sample |
|---|---|---|---|
| understand what happened and what follows | **brief** — context → findings → implications → next, left to right with arrows, takeaway band | `panels` with `columns:` (2–4) and `arrows: true` | `onepager-brief.yaml` |
| see status at a glance and approve one thing | **dashboard** — a row of number tiles, then status / next columns, takeaway = the ask | `dashboard` (`tiles:` + `columns:`) | `onepager-dashboard.yaml` |
| see when things happen and where we stand | **timeline** — milestones on one line, today marked | `figure` with `kind: timeline` (+ `lead:`) | `onepager-timeline.yaml` |
| choose | **decision memo** — the question, options × criteria, the recommendation with its reason | `decision` | `onepager-decision.yaml` |
| get the debrief of an event | **event report** — facts row (attendance, speakers), highlights / our angle / next steps, takeaway | `panels` with `tiles:` + 3 `columns:` | `onepager-event.yaml` |

## AI tells: the deck-level habits, and the de-AI pass

A deck reads as generated for reasons a single slide never shows: every bullet is `ラベル: 説明`,
every slide has three items, every title is a sentence of the same length, arrows do the work of
verbs. `validate_deck.py` reports these at deck level (label-colon bullets, same item count on four
consecutive slides, rule-of-three reflex, arrows and em-dashes in text, buried claims, filler
slides) — the full list with fixes is `references/deck-ai-tells.md`. For the words themselves:

```bash
python3 validate_deck.py deck.yaml --text /tmp/deck-text.md   # every sentence, as Markdown
```

then run **ai-tell-reducer** on that file and carry its edits back into the spec before building.
The deck text is short; the pass takes a minute and removes the tells a layout cannot.

## Slide types

Text containers: `title`, `section`, `bullets`, `two_col`, `big_number`, `quote`,
`image`, `table`, `chart`, `blank`.

`figure` is a native, editable figure on its own — `diagram` / `flow` / `staircase` /
`stacked_bar` / `chips` / `tiles` / `timeline` / `cycle` / `matrix` / `bands` / `stack` at full content width, with `caption` and
`note` in the body placeholder — the counterpart of `image` for anything that was drawn rather
than photographed. `split` takes the same `figure:` in place of `image:`. `dashboard` (tiles
row + columns) and `decision` (options × criteria + recommendation) are the one-pager types;
`panels` takes `columns:` (2–4), `arrows:` and `tiles:`.

`panels` is the dense one-page overview: two to four columns of text blocks and
native, editable figures (bar / staircase / flow / chips / diagram / timeline) with an
optional tiles row above and a takeaway band underneath. Every sentence stays slide text, never baked into a picture. See
`references/spec-format.md`.

**The four large-type pages are four compositions, not one layout with four
names.** `title` = rule / title / subtitle; `section` = large muted number / rule /
title (the number is the figure); `statement` = sentence / rule / gloss on its own
"Statement" layout; `quote` = an indented block beside a vertical bar, no rule.
Content pages carry a running section label (`number  title`, from the first
`section` on) above the title, so the reader always knows where in the argument
they are. The title slide has a presenter block (`presenter` / `affiliation` /
`date`), and `meta.footer` puts a running footer beside the page number — both
are real placeholders (page numbers are `slidenum` fields), never textboxes.
Table and rationale: `references/spec-format.md`.

**Composed archetypes** — `cards`, `steps`, `lead`, `matrix`, `split`, `statement` — are
drawn from the body placeholder's region rather than filled with text. Each one
exists for one shape of content, and picking the type IS the design decision:

| The content is | Type | The condition that earns it |
|---|---|---|
| 2-4 equivalent units | `cards` | They are the same kind of thing (not a ranking, not a list) |
| One unit that outweighs the rest | `lead` | The lead takes 46% of the width — area is the argument |
| A real sequence, 3-5 stages | `steps` | Order or dependency actually exists — the only type that draws arrows |
| Two meaningful axes | `matrix` | Both axes are named and all four quadrants say something |
| A figure and its reading | `split` | 38/62 asymmetry: the figure is the message, the text is the reading; `figure:` native, `image:` only for a photograph |
| A turn in the argument | `statement` | One sentence alone under the rule — the deck's punctuation |

Contrast is deck-level as well as slide-level: `section` and `statement` accept
`invert: true` (a deep, accent-toned page with light text) for the turns, and a
`chart` accepts `series_style: tonal` when its series are the same kind of thing.
All neutrals — part fills, borders, the dark page — are derived in HSL from the
accent, so a deck is one hue at several lightnesses rather than a color plus greys.

The vocabulary is **closed on purpose**. Parts are available because the content
has that structure, never as ornament — the information test applies to a card
exactly as it applies to a box someone drew by hand. `validate_deck.py` enforces
the counts, and every part is named `part/<kind>` in the file so `audit_pptx.py`
can tell a composed graphic from a floated textbox.

`table` and `chart` exist so that a deck needing one never has to leave the generator. Both
are inserted at the **body placeholder's** region and adopt its placeholder marker — the same
thing PowerPoint does when you insert a table into a content placeholder — so they stay
master-governed instead of becoming free objects. In default mode the table is drawn plain
(no banded template style): header row bold with an ink hairline under it, body rows
separated by a light hairline, transparent cells. Charts get one accent-led series palette,
no chart-area border, no chart title (the slide title carries the message), and a legend only
when there is more than one series. In template-fill mode both inherit the template's own
table style and theme colors.

In default mode each type maps to a standard PowerPoint layout and writes that layout's placeholders — titles share one bottom-anchored baseline, body/columns go in the layout's body placeholder(s), and `image` fits the figure into a real PICTURE-placeholder region with its `caption` + `note` in the caption placeholder. In template-fill mode each maps to the *supplied* template's layout and placeholders instead. Detail in `references/spec-format.md`.

Any slide may also carry `notes:` — the speaker notes, written into the real
notes slide in both modes. They survive an extract → rebuild round trip, because
what the presenter says is half the argument.

## Themes vs. templates — pick the right one

| The user has… | Use | What carries the look |
|---|---|---|
| no template, wants a clean deck | default mode | `themes/minimal-white.json` |
| a taste in mind but no brand | default mode + `--theme themes/<preset>.json` | one of the shipped presets below |
| a brand palette/fonts but no file | default mode + `--theme` | a JSON theme you transcribe |
| an actual `.pptx`/`.potx` template | `--template` | the template's own master/layouts/placeholders |

### Shipped presets

Same spec, same archetypes, different taste. Every preset sets only tokens —
colors, fonts, grid, and the three shape values — so the composition rules do not
change with the look.

| Preset | Taste | What it changes |
|---|---|---|
| `minimal-white` | Quiet, neutral, the default | White paper, grey rules, blue for the one highlight |
| `mono` | Print, formal documents | White paper, black only; emphasis is weight and tone |
| `navy` | Corporate, board papers | White paper, navy ink, dark red for the one highlight |
| `editorial` | Serif, printed-page | Mincho faces, wide margins, larger title |
| `warm` | Approachable | Cream paper, terracotta highlight, heavier line |
| `slate-dark` | Screen-first, dark rooms | Charcoal ground, amber highlight; every derived tone flips with it |

Five more are **deliberately decorated**, for a kickoff, a recruiting talk, a ceremony, or an
audience that expects a designed template. Use them only when the user asks for something
showier; the plain presets stay the default.

| Preset | Taste | What it draws |
|---|---|---|
| `botanical` | Clean, natural | White paper with leafy sprigs in soft greens growing in from the corners; pale panels with a green top edge |
| `cyber` | Cyber, dark | Near-black ground with a grid, a grid floor on the cover, glowing cyan lines, circuit traces, corner brackets, cut-corner panels, magenta highlight |
| `cyber-light` | Cyber, light | The same grid, traces and brackets on white, in deep cyan with a magenta highlight; the one to print or show in a bright room |
| `fantasy` | Western role-playing game | Near-black ground with a glow, gold notched frame and jewels, centered cover, notched panels, Mincho |
| `classic-frame` | Formal, traditional | Mincho, a double frame round the page, a double rule under titles, deep green |

Their ornament sits on the slide **layouts**, not on each slide, so it cannot drift between pages
and can be edited or removed in PowerPoint's Slide Master view. `decor` in the theme JSON turns it
on (see `spec-format.md`).

**A dark preset is a whole-deck decision, not a slide effect.** Set a dark `bg`
and the derivation flips: surfaces and borders become dark tints of the accent,
and `invert: true` produces a *light* page, since the turn has to contrast with
the ground it sits on. Do not mix light and dark decks; `invert` is the only
place a deck changes ground, and only on `section` / `statement`.

Design judgement — which taste suits which audience — belongs to
**design-for-agents**, not here. This skill owns the values, that one owns the
choice.

`meta.*` in the spec overrides individual theme values in default mode (see `spec-format.md`). In template-fill mode the look comes from the template, so `meta` color/font keys are ignored by design.

## Pre-delivery checklist

- [ ] **The deck came out of `build_deck.py`** — no slide was added or patched by hand-written python-pptx.
- [ ] **`validate_deck.py` run, 0 errors** — findings triaged; the printed spine read against `references/narrative-and-logic.md` (one governing thought, MECE sections, close delivers the open).
- [ ] **`audit_pptx.py` run, 0 errors** — every slide is built on a layout and writes into its placeholders; warnings triaged (pinned geometry, empty placeholders, mixed masters).
- [ ] Every title is an **action title** (states the takeaway), not a topic label.
- [ ] One message per slide; no wall of text (split if it won't fit).
- [ ] **Brief:** `--require-brief` passes; each claim was confirmed in words before drawing; every slide has a `lead:` that says "so what?".
- [ ] **No build `warning:` left unaddressed** — each one means a title or body overflows at readable sizes; split or shorten that slide rather than ignoring it.
- [ ] **Titles:** none collide with the body; titles share one baseline across slides (flip the PNGs). Each is a short claim; the supporting sentence is in `lead:`, not in the title; no slide is a short list floating under a long title.
- [ ] **Tells:** `validate_deck.py` reports no deck-level tells (label-colon bullets, same count four slides running, arrows for verbs); the `--text` export went through ai-tell-reducer.
- [ ] **Figures:** every `image` is a photograph, screenshot or external figure (declared `image_kind`); every drawn diagram is a native `figure` / `split figure:` / `panels` figure whose words can be selected in PowerPoint. Each has a `caption` that names it and a `note` that gives the takeaway; the caption is clearly readable, not a tiny footnote.
- [ ] **Default mode:** background white/near-white; ink `#1A1A1A`, not pure black; exactly **one** accent (rule + emphasis only); **no full-width band**; the rule appears only on turn pages unless `meta.rule: "all"`, and lines up across them (flip the PNGs — the accent should never jump); the four large-type pages (`title` / `section` / `statement` / `quote`) do not look like one another.
- [ ] **Template mode:** every intended placeholder is actually filled (read the build log + a PNG); no slide fell back to the wrong layout; the deck still looks like the template, not like us.
- [ ] Data slides carry a `source:` footnote.
- [ ] **Archetypes:** each composed slide passes its condition — cards are equivalent, steps have real order, both matrix axes are named, `split` has a figure worth 62% of the slide.
- [ ] **Rhythm:** no more than about three consecutive slides share the same skeleton; turns are marked (`section` / `statement`), not just implied — `audit_pptx.py` reports runs of identical skeletons.
- [ ] **Contrast:** at least one dark page (`invert`) at a turn; titles ≤ ~22 full-width characters so they keep the large size; no saturated fill covering more than ~10% of a slide (`audit_pptx.py` measures it).
- [ ] **Refactor:** every `LOSS` line from `extract_deck.py` was decided on (redrawn, split, or accepted) — not skimmed.
- [ ] **Refactor:** no claim was changed while cleaning up; contradictions and unsupported numbers were reported back, not quietly fixed.
- [ ] **Refactor:** speaker notes survived (`notes:`), and extracted figures still resolve from the spec's directory.
- [ ] Sub-bullets use a real hanging indent (no glyph flush against text, no tofu boxes).

## Anti-patterns to refuse (carried from design-for-agents)

Apply the **information test** before adding any shape: if deleting it changes no meaning, it's decoration — remove it. Reject decorated bullets (boxes around list items), SmartArt-as-theater, arrows that don't represent real flow, filler hexagons/clouds, and verbatim stock themes. These are the patterns that make a deck read as AI-generated. Full catalog: design-for-agents's `antipatterns/pptx.md`.

## References

- `references/spec-format.md` — every spec field and slide type, including the composed archetypes and `meta.shape`
- `references/figure-patterns/` — the figure-pattern catalog (`patterns.yaml`, `README.md` index with images): logic, when to use / not, mistakes, design notes, keywords, a spec per pattern
- `assets/find_pattern.py` — searches that catalog by intent (Japanese or English); `--gallery` regenerates `assets/samples/figure-patterns.yaml`
- `references/brief.md` — the message and the path of each slide, written and confirmed before it is drawn
- `references/one-pagers.md` — the five one-pager shapes: which to pick, reading order, density and size floors
- `references/deck-ai-tells.md` — the habits that mark a deck as generated, how the validator catches them, and the de-AI pass
- `references/refactor-mode.md` — rebuilding a deck that already exists: extract → fix the argument as text → rebuild → audit, what extraction recovers and what it cannot carry
- `references/narrative-and-logic.md` — the cross-slide argument check (Pyramid Principle, SCQA, MECE, action titles, summary consistency) that `validate_deck.py` sets up but can't decide for you
- `references/template-mode.md` — filling a real `.pptx`/`.potx`: inspect → map → fill, and how foreign layouts/placeholders are resolved
- `references/anti-band-design.md` — why bands drift and the computed-grid alternative this generator uses
- `assets/samples/` — argument-shaped example decks (recommendation / review / decision) + `README.md` mapping each to its structure
- `assets/validate_deck.py` — spec linter (structure, logic, table/chart sanity) and narrative-spine printer; run before rendering
- `assets/audit_pptx.py` — artifact auditor: fails a deck whose content is not in layout placeholders; run after rendering
- `assets/extract_deck.py` — reads an existing `.pptx` back into a spec (+ its images) and reports what it could not represent; the entry point for refactoring
- `references/fonts.md` — what the LibreOffice preview substitutes for Yu Gothic and other Windows faces, how to check and fix it on the host, what a substituted preview can and cannot show, and BIZ UDPGothic for decks that must match on Windows and Linux
- `references/web-preview.md` — the browser preview (PC or phone): what it shows, publishing it as an Artifact (which images to send after an insertion), serving it on a local URL, stopping the server, and `--comments` (where comments are saved, publishing with `db`, reading them back)
- `assets/preview_web.sh` / `assets/preview_web.py` — `.pptx` → browser preview in one command (zoom buttons, multi-column overview, tap a slide to open it full-window and zoom); the `.py` alone writes `index.html` for JPEGs already rendered; `--comments` adds the review bar (`assets/preview_review.py`)
- `assets/preview_server.py` — what `--serve` starts: static files plus the comments' store in `OUT/reviews/` (`GET _reviews`, `PUT` / `DELETE _reviews/<id>`)
- `assets/preview_comments.py` — exported comments or the Artifact's `reviews` collection → `pN [id] status: comment` lines, or into a review-roundtrip sheet
- `assets/preview_resolve.py` — move handled comments on the preview server into each slide's history, with a note on how they were handled (`--page`, `--id`, `--all`, `--list`)
- `tests/run_tests.sh` — three-directional check of the extractor and the round-trip comparator (clean → 0, defect-injected → 1, not a deck → 2)
