# Anti-Band Design

Why this generator never draws full-width "bands" behind titles, and what it does instead. This applies to **default mode** (build-from-scratch); in template-fill mode the template owns all chrome.

## The problem the user reported

A common Office/AI look is a **colored band** — a full-width filled rectangle placed behind the title (or as a footer strip). It looks fine on one slide and then betrays the deck:

- **Edge drift.** The band is drawn per slide. A 1–2 px difference in left/top/width across slides — from copy-paste, manual nudging, or a slightly different layout — makes the edges fail to line up when you flip through. The eye catches the jump instantly.
- **Z-order and overlap.** Bands sit behind text but in front of the background; on a slide with an image or a long title they collide, and the fix is another manual nudge that drifts again.
- **Reflow fragility.** Change the title length or the slide size (16:9 → 4:3) and a hand-placed band no longer spans cleanly.
- **It signals low effort.** A flat color bar carries no structural information (fails the information test) — it's decoration, and decoration that's slightly misaligned reads as *worse* than none.

## The rule

**Never draw a full-width band per slide.** If a visual accent is wanted, it must come from a source that is identical on every slide by construction. This generator uses all three of these:

1. **Coordinates computed once from a shared grid, never hand-placed.** `build_deck.py` builds one `grid` dict (`make_grid`) in inches and every renderer reads from it. The rule is drawn from `grid.marginX` across `grid.contentW` at `grid.ruleY[family]`, so it is identical on every page of a family and cannot drift. `rule` in the theme / `meta`: `true` draws it on `title` and `section` pages; `"all"` also draws it under content titles; `false` drops it.

2. **A thin grey rule across the text width**, not a fill and not a short colored dash. It is the line a printed report puts under a heading. The short accent dash above or below a title was this generator's earlier default, and it became the most recognisable mark of a generated deck, as did the oversized `01` on dividers. The rule is not on every page: a mark that repeats on every slide is wallpaper.

3. **Whitespace and type hierarchy instead of fills.** Most "the title needs to stand out" problems are solved by size/weight/color contrast and margin, not a background fill. A bold 30 pt title on white with generous top margin out-reads a title on a colored band.

## Why a shared grid eliminates drift

`build_deck.py` computes one grid dict (`make_grid`) in inches: left margin, content width, title Y, body top, footer Y, column splits, and the per-family hairline Y. Every renderer reads from that dict. So:

- Title text starts at the same `(marginX, top)` on every content slide.
- The hairline sits at the same Y for every slide of a family (same computed coordinates).
- Columns split the same content width identically.
- Switching `aspect` to `4:3` recomputes `pageW`/`marginX` coherently — nothing is hand-placed, so nothing breaks.

This is the structural reason the output looks designed rather than assembled: alignment is guaranteed, not maintained by hand.

## Content lives on the layout's placeholders

Titles **and body content** are written into the standard layouts' real placeholders, not free textboxes on a blank slide. `setup_layouts()` configures each layout's placeholder geometry once (title region, body region, two columns, image + caption), and every slide created from that layout inherits it (`slide.shapes.title`, and the body/subtitle/picture placeholders resolved by type). This is the "exists once" guarantee — edit a layout in PowerPoint and every slide built on it moves together. Body placeholders also have autofit turned **off**, so the master's shrink-to-fit can't override the readable-size floors. Title placeholders are **bottom-anchored** to a shared baseline, so:

- One- and two-line titles share the same baseline and line up when you flip through.
- A two-line title grows **upward** into the top margin; it can never reach down into the hairline or body. (Overlapping titles were the original "looks careless" tell this fixes.)
- The renderer auto-fits the title size to stay within two lines and **warns** rather than shrinking to illegible type when a title is too long.

The hairline itself stays computed-from-grid rather than promoted onto the layout: python-pptx's `LayoutShapes` has no `add_shape`, so emitting it per slide from identical grid coordinates is the robust equivalent (zero drift by construction, as above). If you ever need it truly inherited, add it once in Slide Master view after generation, or ship a real template and use template-fill mode.

## If the user wants a band

Use `--theme themes/bold-band.json`: its band is drawn once on the layouts, so it is identical on
every slide. To add one to another look instead:

## If a stakeholder insists on a band

Offer the master-level route: add the strip once in PowerPoint's Slide Master view after generation (or, better, ship it on a real template and use template-fill mode). It will be identical on every slide. Decline to replicate it as a hand-nudged per-slide shape — that is the exact thing that drifts.
