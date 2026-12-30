---
name: preview-access
description: >-
  Puts the current work in front of a user who may not be at this machine. Works out from the
  project and the conversation what to look at (a preview server, a built site,
  a dev server, a file, a release, a PR), finds or starts it the way THIS project does it, proves
  it is reachable from another device, and hands over direct, labelled links to what changed.
  For several previews at once, or files a browser cannot open (.pptx, .docx, .xlsx, Markdown, draw.io),
  preview_hub.py builds one folder with an index page. Use when the user says "preview", "show me",
  "give me the URL again", "I am on another PC / my phone",
  「プレビュー」「プレビュー再起動」「再度 URL」「他の PC から見たい」「プレビューをまとめて」
  「一覧ページ」「エクセルを見ながらコメント」, and proactively at the end of any change the user will want to look at.
  For review comments, serves a static site with a 💬 on every item, an append-only history and a
  watcher (review_server.py). Hands off driving an app for verification to run, build failures
  to auto-build, and a pptx-build deck's richer preview to pptx-build.
---

> **Language:** Respond in the user's language. If unclear, default to the language of the user's message.

# preview-access

One job: after work is done, the user can open it — from wherever they are — without asking twice.

It exists because the same four requests kept coming back in one session: "preview it", "restart
it on the tailscale address", "restart the preview" (again, after every change), and "I am on
another PC, show me the URLs again". Each was answered by re-deriving the same steps.

## What "the thing to look at" is depends on the context

Do not assume a tool. Decide from the project and the conversation, in this order:

1. **What the conversation already used.** If a preview was started earlier in this session, that
   method and that address are the answer. Reuse them; do not invent a second one.
2. **What the project says.** `README`, `HANDOFF`, `CLAUDE.md`, `Makefile`, `package.json`
   scripts, `justfile`, a `scripts/` directory. A project that documents its preview command has
   usually already hit the problems you are about to hit.
3. **What kind of output it is.**

| Output | What the user opens |
|---|---|
| Site or book built to static files | The output directory, served over HTTP |
| App with a dev server | The dev server |
| A single file a browser opens (PDF, image, HTML) | The file, served. A path on this machine is useless on another one |
| A file a browser cannot open (`.docx`, `.pptx`, `.xlsx`, `.md`, `.drawio`) | Its converted page from `preview_hub.py`, below. Not a download |
| Several of the above at once | One folder with an index page, from `preview_hub.py`, below |
| Something already published | Its real URL (release, PR, deployed page, artifact) |
| Nothing viewable (a library, a refactor) | Say so. Point at the diff or the test output instead |

## Several previews, or files a browser cannot open

When more than one thing is worth looking at (a deck, the report it summarises, the architecture
diagram), or the thing is a `.docx`, `.pptx`, `.xlsx`, `.md` or `.drawio`, build **one folder with an index
page** and hand over one address. Do not start a server per file.

```bash
python3 scripts/preview_hub.py OUT "設計書::docs/design.docx" slides/deck.pptx notes.md arch.drawio \
    --link "PR 12::https://github.com/org/repo/pull/12" --title "レビュー用" --base-url http://<addr>:<port>
python3 scripts/review_server.py OUT --addr <addr> --port <port>     # or any static server
```

| Input | Becomes | Needs |
|---|---|---|
| `.md` | HTML page, local images embedded | `pandoc` (without it, the text in a page) |
| `.docx` `.odt` `.rtf` | HTML page, images kept | `pandoc` (without it, a PDF via LibreOffice) |
| `.pptx` `.ppt` `.odp` | One page, an image per slide, `#pN` anchors, the PDF beside it | LibreOffice and `pdftoppm` |
| `.xlsx` `.xlsm` `.csv` `.tsv` | A page that looks like the spreadsheet: sheet tabs, formula bar, every cell commentable | Nothing. Excel on the Windows side of WSL, when there, computes formulas saved without results and supplies charts and conditional formatting |
| `.xls` `.xlsb` `.ods` | The same | That Excel, or LibreOffice Calc |
| `.drawio` | An SVG per page of the file, linkable as `#pN` | The draw.io desktop CLI (`drawio`). Without it, drawn by the online viewer in the **viewing** browser |
| Directory with `index.html` | Copied whole (a built site, a pptx-build preview folder) | |
| `.pdf`, images, `.html`, anything else | Copied; the link opens the file | |
| `--link LABEL::URL` | A row in the index for what is already viewable elsewhere | |

- `LABEL::PATH` names an entry the way the user names it. Without a label, a Markdown file uses its
  first heading, anything else its file name.
- **Run it again to add or refresh.** The same source path keeps its entry and its link, so an open
  tab survives a rebuild. Entries not named in the run stay. `--remove SLUG` drops one,
  `--list` prints what the folder holds without building.
- It prints one line per entry (`slug  kind  title  link`). With `--base-url` those are the links
  to hand over: fetch the index and each changed entry first (*Prove*, below).
- **Exit 1 means something is missing from the page.** Each input it could not convert is named on
  stderr with the reason (a missing converter, a file that is not what its extension says). The
  index is written without it. Tell the user which one and why; never present the page as complete.
- **draw.io.** With the draw.io desktop CLI on this machine (`drawio`; it is run under `xvfb-run`
  where there is no display), every page of the file becomes an SVG and the reader's browser
  fetches nothing. Without it, or when a page fails to export, the diagram is drawn in the
  reader's browser by a script from `viewer.diagrams.net`, and the index row says
  "needs the online viewer": on a network that blocks it the area stays empty. `--drawio svg`
  refuses that fallback (exit 1), `--drawio viewer` forces it, `--drawio-viewer URL` points at
  another copy of the viewer.
- Served with `review_server.py`, every converted page and the index itself take comments. A slide
  is the item `pN`, an index row is its slug, so comments survive a rebuild.
- **Clicking an image shows it over the whole window** on every page made here (a click on it
  enlarges and back; Esc, × or the background closes). Copied HTML and sites are left as they are,
  but `review_server.py` adds the same to every page it serves. Images inside links, icons, and pages
  with their own viewer (pptx-build's preview) are left alone; `data-zoom-skip` excludes a subtree.
- `OUT` holds copies of the inputs and `OUT/.hub.json` holds their paths on this machine.
  `review_server.py` never serves a dot-path; a plain static server does. To publish the folder
  (a Claude Artifact, an upload), leave `.hub.json` out and ask first, as in *Reach*.

## Comments while a spreadsheet is being edited

For "エクセルを編集しながらコメントしたい": whoever edits saves the file, the reviewer's open page follows.

```bash
python3 -u scripts/preview_hub.py OUT book.xlsx --watch                 # background: rebuilds on every save
python3 scripts/review_server.py OUT --addr <addr> --port <port>        # background
python3 -u scripts/watch_comments.py OUT/.reviews/comments.jsonl --ignore-author Claude   # as a Monitor
```

1. A comment arrives as `売上!D6: 1,200 | ... | id=...`. Edit that cell in the source file, save, and
   reply in its thread saying what changed. Leave *resolve* to the reviewer.
2. The page reloads by itself within a few seconds (about 10 more when Excel has to compute), keeping
   the sheet, the scroll position and the open panel. While the reviewer is typing it does not
   reload: it shows a notice, and the text survives the reload.
3. Changed cells are outlined, with the old value in the formula bar and a list above the sheet. The
   marks compare with the previous build that differed, so save once per comment, not once per cell.

- One click selects a cell, a double-click (or *Comment* in the formula bar) comments on it. Row and
  column headers take comments too.
- **A comment stays at its address.** After rows or columns are inserted, `D6` is another cell: the
  label keeps the value the reviewer saw, so go by the label. Insert rows after the open comments
  are settled, or say in the reply where the cell went.
- **Do not edit the file while the user has it open in Excel**: one save overwrites the other. Agree
  who edits. If it is the user, only watch and comment.
- Tell the user what the orange band says is missing (macros, data bars, hidden sheets and rows, a cut
  after `--max-rows` rows). Hidden content is not in the page.
- Excel runs as a separate invisible instance on a temporary copy, macros off. `--no-excel` prevents it.

## A deck made with pptx-build

A deck built from a pptx-build spec gets pptx-build's own preview, which adds speaker notes and a
review bar per slide. Any other `.pptx` goes through `preview_hub.py` above. To list a pptx-build
preview next to other things, build it into a folder and pass that folder to `preview_hub.py`.

**A slide deck (`.pptx`).** Do not hand over the `.pptx` to download. Turn it into a browser
preview with pptx-build's `assets/preview_web.sh DECK.pptx [-s deck.yaml] -o OUT`: one page that
reads on a PC (centred column, j/k keys) and on a phone. Hand over the folder `OUT`
(`index.html` + `img/`) in one of two ways:

- Publish it as a Claude Artifact (`file_path` `OUT/index.html`, `root` `OUT`, `files` the
  changed `img/s-NNN.jpg`). Inserting or deleting a slide shifts every later page number, so
  publish every image from that point on, not only the new slide.
- Where Artifacts are not reachable, serve it: `--serve ADDR:PORT` on the same command (or
  `--serve-only ADDR:PORT -o OUT`) starts a static server in the background. The Reach, Prove and
  Stopping rules below apply unchanged: bind the one address the user needs (default `127.0.0.1`),
  fetch `index.html` and an image before handing over, stop it by PID.

Link straight to a page with `#pN` (`…/index.html#p37`); reviewers answer as "p37 …". When the
reviewer should comment on the page itself, add `--comments` and publish with
`capabilities: {db: {}, downloads: {}}`: the comments are then shared with everyone who can open
the artifact (say so). On a local URL started with `--serve` they are saved on that server in
`OUT/reviews/` and shared with everyone who can reach the URL (say so; keep the bind address
private); a plain static server leaves them in the reviewer's browser until Export. Details:
pptx-build's `references/web-preview.md`.

## Comments on a static HTML page or site

When the user wants reviewers to comment on the page itself ("コメント書けるようにして",
"項目ごとにコメント", "コメントを監視して"), serve the built directory with the bundled server
instead of a plain static server. Nothing in the site is rebuilt or edited: every HTML response
gets the comment layer injected before `</body>`.

```bash
python3 scripts/review_server.py SITE_DIR --addr <addr> --port <port>       # store: SITE_DIR/.reviews/comments.jsonl
python3 -u scripts/watch_comments.py SITE_DIR/.reviews/comments.jsonl --ignore-author Claude   # as a Monitor: one line per new comment or reply, yours left out

# answer a comment in its own thread (the server copies page, item and label from the parent)
curl -s -X POST http://<addr>:<port>/_review/api/comments -H 'Content-Type: application/json' \
  -d '{"parent": "<comment id>", "text": "...", "author": "Claude", "at": "<a phrase from the item as it reads now>"}'
```

| What the reviewer gets | Detail |
|---|---|
| A 💬 on every item | Headings, paragraphs, list items, `dt`/`dd`, quotes, code blocks, table rows, images, figures, captions. A heading that opens a block with an `id` speaks for the whole block |
| A side panel | Tabs *here* (the item and everything under it) / *open* / *all*; the floating button opens on *open*, a 💬 on *here*; selected text becomes the quote; Ctrl+Enter sends; **Esc closes** (in a reply, Esc cancels the reply first). On screens 900px and wider the open panel pushes the page aside instead of covering it; drag its left edge to resize (kept per browser). Narrower screens keep the overlay |
| Threads | *Reply* under each comment writes into that comment's thread; replies are listed under it and resolved with it |
| History | Resolve and reopen are new lines, never edits: the store is append-only, and each comment shows its add → resolve → reopen trail |
| Export | Markdown grouped by item, for a reviewer who cannot reach the server (the page then keeps comments in the browser and says so) |
| Image zoom | Clicking an image shows it over the whole window; its 💬 still comments on it |
| Deep link | `page.html#rvc=<comment id>` opens the comment on its item, wherever an edit moved it. `#rv=<item id>` opens an item by id |
| Comments follow edits | A comment remembers what its item and the neighbours said, and is matched to the page again on every load. When only the position is left to go by, or the item is gone, the comment says so |

The page can steer it: `data-cid` gives an item a stable id that survives rebuilds (use it for
anything numbered, such as findings or fact ids), `data-clabel` its label, `data-rv-skip` excludes a
subtree. Without `data-cid`, ids are positional (`<anchor id>/<tag><n>`) and shift when an item is
added above. The page then finds a comment's item by its text, which works for moved and lightly
edited items. An item rewritten from scratch needs a mark in the source, or `at` in the reply (both
below), or a `data-cid`.

Rules for this mode:

- The comments are shared with everyone who can reach the address. Bind to the one address the
  user needs, as in *Reach* below; the store itself and every dot-path are never served.
- Arm the watcher as a Monitor with `--ignore-author` set to the name you write under, and re-arm it
  on expiry. Report each comment to the user; change the work only on what the comment asks, and
  leave *resolve* to the reviewer unless asked.
- Answer on the page as a **reply** (`parent` = the comment's id, from the watcher's line or the
  GET API), never as a new comment on an item you pick: positional ids shift, and a guessed target
  puts the answer under the wrong item.
- **When you change a Markdown source for a comment, write the comment's id into it.** This is what
  makes the link certain; everything else is matching.

  ```bash
  python3 scripts/comment_marks.py add doc.md <comment id> --at "<phrase on one source line of the item>"
  # rebuild, then reply with "mark": true
  python3 scripts/comment_marks.py check SITE_DIR/.reviews/comments.jsonl SITE_DIR     # exit 1: a mark was lost, doubled or strays
  ```

  It inserts `<span id="rv-<comment id>"></span>`, which shows nothing in the output. Mark only items
  that have a comment. When you later edit that text, keep the mark with it: move it along, leave it on
  the part that still answers the comment when you split the item, delete it only with the item. It
  edits the user's document, so tell them the first time, and skip it if they want the source clean.
- **Where the source cannot take a mark** (a deck, Word, HTML built by a tool), put `at` in the reply: a phrase copied from the rendered
  text of the item that now answers it, long enough to occur once. The comment's link then lands
  there even if the item was rewritten or moved to another section. Hand over
  `page.html#rvc=<comment id>`, not `#rv=` with a positional id.
- Restarting the server keeps the comments: they live in the store, not in memory.
- Decks built with pptx-build keep its own per-slide comments (`preview_web.sh --comments`).

If two answers are plausible and they differ in cost (a rebuild of several minutes versus a link
that already exists), give the cheap one first and offer the other.

## Procedure

```
1. STATE     What is already running? What does it serve, and from which address?
2. FRESH     Does it reflect the latest change? If not, rebuild by the project's method.
3. REACH     Is it reachable from where the user is? Bind accordingly.
4. PROVE     Fetch it yourself. A listening port is not a served page.
5. HAND OVER Root link, then direct links to what changed, each with its name.
```

### 1. State

Look before starting anything. A second server on a new port leaves the user with two addresses
and one of them stale.

```bash
ss -ltnp 2>/dev/null | grep -v '127.0.0.53'      # what listens, on which address, which PID
```

### 2. Fresh

If the output was built before the last edit, the link shows old content and the user will report
a bug that is not there. Rebuild first. If a live-reload server has stopped reflecting edits,
do not keep restarting it: switch to a plain build plus a static file server, and say that you did.

Deleting the output directory invalidates a server that was started inside it. Restart the server
afterwards.

### 3. Reach

`localhost` only works on this machine. When the user is, or might be, elsewhere:

- Find an address the other device can reach: a VPN/overlay address (`tailscale ip -4`), then a
  LAN address. Use what the user asked for earlier in the session if they named one.
- Bind the server to that address, not to `0.0.0.0`, unless the user asks for wider exposure.
  The preview may contain unpublished work.
- A tunnel or a public upload publishes the content. Ask first.

### 4. Prove

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://<addr>:<port>/<a page that changed>
```

Check a page that changed, not only the root. Report anything that is not a 200.

### 5. Hand over

- The root link.
- **A direct link for each thing that changed**, named the way the user names it ("Chapter 8,
  Identity"), not by file name alone. Derive the list from `git status` and the last commits, or
  from what was just edited.
- Where on the page to look, when the change is small.
- Whether what they see is committed, uncommitted, or released.

When the user only asks for the links again, do steps 1 and 4 and answer. Do not rebuild.

## Stopping and restarting

Find the PID from the listening socket and kill that PID.

```bash
ss -ltnp | grep ':<port> '        # -> pid=NNNN
kill NNNN
```

Never `pkill -f <pattern>` or `pgrep -f | xargs kill` with a pattern that also appears in your own
command line: the shell running the command matches the pattern and kills itself.

Start a server so that it outlives the command that launched it (background execution or
`nohup … &`), and do not wait on it with `sleep`.

## Rules

1. **Reuse before starting.** One address per project per session.
2. **Never hand over a link you did not fetch.**
3. **Never hand over `localhost` without saying it only works on this machine.**
4. **The project's own method wins** over the one you know best.
5. **Links are part of the report.** Any message that says "done" about something viewable ends
   with where to view it. The user should not have to ask.
6. **Keep the method.** When a project needed a workaround to preview, write it where the project
   keeps such notes, so the next session starts from it.

## Anti-patterns

| Anti-pattern | Why it fails | Instead |
|---|---|---|
| Assuming the tool from the last project | The preview command, port, and output directory differ per project | Read the project first |
| "The preview is running" with no link | The user is on another device and has no scrollback | Repeat the links every time |
| Root link only | The user hunts for the change through a 200-page site | Direct, named links to what changed |
| A new port on every restart | Bookmarks and open tabs on the other device break | Same address, same port |
| Restarting a live-reload server that keeps going stale | Same failure, a minute later | Plain build, static server |
| Binding to `0.0.0.0` by default | Unpublished work exposed to the whole network | Bind to the one address the user needs |
| One server and one port per file | The user juggles five addresses, some stale | One folder, one index page (`preview_hub.py`) |
| Handing over a `.docx` or `.drawio` to download | A phone has nothing to open it with | Convert it; link the page |
| Reporting the index as done after exit 1 | The row the user wanted is silently absent | Name what was not built and why |
| Rebuilding when asked only for the URL | Minutes of waiting for an answer that was one line | Check it is up, answer |

## Hand-offs

- Launching and driving an app to verify that a change works: `run`.
- A build that fails: `auto-build`.
- Publishing a release with downloadable files: `commit-safe`.
