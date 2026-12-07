# Fonts: what the preview substitutes, and how to read it

The default theme sets `Yu Gothic` / `Yu Gothic Medium`, and so do most decks made on Windows.
Linux does not have them. LibreOffice, which renders `render_preview.sh` and `preview_web.sh`,
draws with whatever fontconfig resolves the name to. Which font that is depends on the machine,
so the preview's look is a property of the host as much as of the deck.

## Check what the names resolve to

```bash
fc-match "Yu Gothic"; fc-match "Yu Gothic Medium"; fc-match "Meiryo"; fc-match "Yu Mincho"
pdffonts preview/deck.pdf        # the fonts LibreOffice actually embedded
```

Run it once on a new host before judging any preview. On a stock Ubuntu with the usual Japanese
packages every Windows Japanese name lands on **Takao P Gothic**, including `Yu Mincho`: a serif
deck previews in a sans face, and nothing in the PNG says so.

## Substitutes worth setting up on the host

| Windows name | Closest free face | Same widths? |
|---|---|---|
| Yu Gothic, Meiryo, MS PGothic | BIZ UDPGothic, then Noto Sans CJK JP | No |
| MS Gothic | BIZ UDGothic | Close (both fixed-width) |
| Yu Mincho, MS PMincho / MS Mincho | BIZ UDPMincho / BIZ UDMincho, then Noto Serif CJK JP | No |
| Calibri / Cambria | Carlito / Caladea | Yes |
| Arial / Times New Roman / Courier New | Liberation Sans / Serif / Mono | Yes |
| Consolas | Inconsolata | No |

BIZ UD is Morisawa's face that Windows 10 and later ship, released under the OFL
(`fonts-morisawa-bizud-gothic`, `fonts-morisawa-bizud-mincho` on Debian/Ubuntu). The Latin faces
in the lower rows are mapped by fontconfig's stock `30-metric-aliases.conf` once installed; the
Japanese rows need an alias file that is read **before** `30-cjk-aliases.conf` and the
`65-fonts-takao-*` files, for example `/etc/fonts/conf.d/29-windows-font-substitutes.conf`:

```xml
<alias binding="same">
  <family>Yu Gothic</family>
  <prefer><family>BIZ UDPGothic</family><family>Noto Sans CJK JP</family></prefer>
</alias>
```

One block per name (`Yu Gothic`, `游ゴシック`, `Meiryo`, `メイリオ`, …), then `fc-cache -f`.
A substitute is a host setting: do not try to fix it from the spec.

## What a substituted preview can and cannot tell you

| Trust it for | Do not trust it for |
|---|---|
| Alignment, grid, placeholder fills, no drifting bands | Where a line wraps, how many lines a bullet takes |
| Which slide is dense, which is empty | Whether text overflows its box in PowerPoint |
| Serif vs. sans, weight contrast (once the host maps them right) | Exact letterforms and spacing |

No free font has Yu Gothic's or Meiryo's widths. When a slide is close to its limit, the final
check is the real thing: PowerPoint, or PowerPoint for the web from SharePoint/OneDrive. Say so
when you report a preview; "it does not overflow" from a LibreOffice render is not a guarantee.

## When the deck must look the same on Windows and Linux

Set the faces to one that both have, in the spec or the theme:

```yaml
meta:
  font_heading: BIZ UDPGothic   # headings are drawn bold; BIZ UD has Regular and Bold only
  font_body: BIZ UDPGothic
  font_number: BIZ UDPGothic
```

Then the preview and PowerPoint on Windows use the same font file, and wrapping comes close.
LibreOffice and PowerPoint still lay text out with different engines, so a line at the very edge
can still break differently.
Check the other machines the deck will be opened on (a Mac, a phone) before relying on it.
In template-fill mode the template owns the fonts; this does not apply there.
