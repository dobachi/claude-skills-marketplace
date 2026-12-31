[English](README.md) | [日本語](README_ja.md)

# dobachi-skills

Personal skills marketplace for Claude Code — and, via `install.sh`, for other coding
agents (OpenAI Codex CLI, Gemini CLI, Google Antigravity) that read the same
[Agent Skills](https://agentskills.io) `SKILL.md` format.

## Available Plugins

### Development Tools

| Plugin | Description |
|---|---|
| **build** | Detects and runs the appropriate build command for your project. Supports Node.js, Rust, Python, Go, Makefile, and more. |
| **checkpoint** | Checkpoint management for AI instruction systems. Tracks task start, progress, and completion, and manages instruction usage state. |
| **commit-and-report** | Commits changes, pushes to remote, and reports progress to GitHub Issues in one step. |
| **commit-safe** | Reviews changes before committing them selectively, then — if you say yes to the one question it asks up front — carries the change all the way to release: version bump, CHANGELOG, annotated tag, push, GitHub Release, and package publish, with an approval gate at every irreversible step. Suggests file-specific commits for large changesets and prevents blanket `git add -A`. Bundles a self-contained commit.sh that blocks AI-signed commits and a read-only `release-preflight.sh`. |
| **github-issues** | Lists GitHub Issues, aggregates by label, analyzes priorities, and organizes/suggests tasks. |
| **backlog** | A lightweight, persistent do-it-later inbox. Park a task in one line and pick it up in a later session — hybrid storage (`<repo>/BACKLOG.md` inside a git repo, else `~/.claude/backlog.md`), a merged `list` showing repo + personal at once, and `archive`/grooming to clear out done items. Invocable as `/backlog` and on natural phrases like 「これ積んでおいて」/"add to backlog". stdlib-only, cross-agent. |
| **session-summary** | Writes a structured summary of the working session — a one-line overview, what the user must decide or do, where the work happened (paths, repository, remote, branch, HEAD, uncommitted state), roadmap and current position, artifacts created or changed, decisions with reasons and rejected options, what is done but unverified, and the next step with typed blockers and who unblocks them. Workspace and artifact states come from the bundled `workspace_facts.sh` run against git, never from memory of the conversation. Saves to a file only on request (default `~/.claude/session-summaries/`). For when the built-in one-line `/recap` is not enough. |
| **session-map** | Lists every Claude Code session running on this machine along the tmux structure (session, window, pane), then terminals outside tmux, Remote Control children and background sessions, and says what each is doing. The bundled `session_map.py` reads `~/.claude/sessions`, the transcripts, `ps` and `tmux list-panes`, flags what needs the user (waiting for input, stopped with Ctrl-Z, idle for days, duplicates, no transcript), and with `--summarize` has a cheap model (haiku) write five lines per session — purpose, now, state, waiting on, next — cached by transcript mtime (about $0.01 for 20 sessions). `--session Q --deep` drills into one session with its tmux screen. |
| **reload-instructions** | Updates AI instruction submodules to the latest version and reloads ROOT_INSTRUCTION. |
| **reload-and-reset** | Updates the AI instruction system to the latest version and resets AI behavior to follow instructions. |
| **verify-content** | Integrated skill for fact-checking and reference verification. Identifies claims, verifies with external sources, and organizes references. |
| **agent-delegate** | Delegate a task to another CLI coding agent — Codex (`codex-delegate`), Antigravity/agy (`agy-delegate`), or Claude Code (`claude-code-delegate`) — from your current agent. Explicit-invocation only, read-first routing, a preview→confirm→apply gate for any write, and an OS sandbox (bubblewrap) confining every write step. Bundles three skills. |
| **knowledge-base** | A persistent knowledge base any agent can use across sessions — plain Markdown, one KB per directory, no server and no database, so it travels by copying the folder and syncs via Git or OneDrive. Supports multiple KBs (`prose` and `entities` formats), typed relations between records that are written once and traversed in both directions, curated-index-then-grep recall, and cross-agent adapters verified on Claude Code, Codex, and Antigravity (`agy`). Bundles a stdlib-only validator and graph tool. |
| **skill-authoring** | The contract for adding, updating and releasing a skill in *this* marketplace — the repo-specific half generic guidance does not cover. `new_skill.sh` scaffolds the plugin layout and registers it; `release_check.sh` is the pre-commit gate for the things that are invisible when forgotten: description length and YAML safety, the four places a description must stay in sync, version bump, catalog freshness, the validator, and any bundled test harness. Carries the authoring guidance and the registration runbook as its references. Hands measuring (evals, trigger accuracy, version A/B) to the official `skill-creator`. |
| **sealed-data** | Moves a directory of sensitive data between environments through a git repository as ONE gpg public-key-encrypted file. The repository only ever holds a profile, the recipients' public keys and the ciphertext, padded to a block multiple, in a single parentless commit with a fixed message, so file names, count, exact size and history stay hidden. A bundled stdlib-only script encrypts in a throwaway keyring (the user's gpg.conf cannot add recipients or compression), walks the ciphertext packet by packet before anything is sent, and sends over git or the GitHub Git Data API — or, in file mode, keeps sealed files in an ordinary repository with a `check-git` gate for pre-commit hooks and CI. Opening decrypts into tmpfs and stops at once without the secret key. History lives in version records (message, time, sender, source revision, file list, hash chain) inside the ciphertext, with log / diff / open-by-version on the recipient side. Ships a three-direction test suite (123 cases). Pre-1.0. |

### Role Skills

| Plugin | Description |
|---|---|
| **web-api-dev** | Development expert for designing and implementing production-grade RESTful Web APIs. |
| **cli-tool-dev** | CLI development expert for designing and implementing user-friendly command-line tools. |
| **data-analyst** | Comprehensive data analysis expert covering data analysis, statistical insights, visualization, and machine learning. |
| **technical-writer** | Creates high-quality technical documents including API docs, user guides, and technical blogs. |
| **academic-researcher** | Comprehensive academic research support including paper writing, literature reviews, citation management, and research methodology. |
| **business-consultant** | Comprehensive business consulting from strategy planning to execution using McKinsey/BCG methodologies. |
| **project-manager** | Comprehensive project planning, execution, monitoring, and completion management. |
| **startup-advisor** | Practical advice and strategic guidance from startup launch to growth. |
| **python-expert** | Python development expert supporting clean code, performance optimization, and test-driven development. |
| **code-reviewer** | Provides constructive reviews from the perspectives of code quality, security, performance, and maintainability. |
| **tauri-dev** | Development expert for designing and building Tauri v2 desktop and mobile applications. |
| **tauri-research** | Research assistant for investigating Tauri-related questions via web search and official documentation. |
| **competitive-analysis** | Researches competitor products via web search, compares features/pricing/differentiation, and generates comparison matrices. |
| **business-model-canvas** | Generates structured business model documents following Business Model Canvas and Lean Canvas frameworks. |
| **market-sizing** | Estimates TAM/SAM/SOM market size using top-down and bottom-up approaches with evidence-backed reports. |
| **strategy-memo** | Structures business ideas into a 4-layer framework (Market/Value Proposition/Technology/Execution) and checks for logical gaps. |

### Presentation

| Plugin | Description |
|---|---|
| **marp-slides** | Creates effective and professional presentations using Marp format. |
| **design-for-agents** | Design knowledge restructured so an AI can look it up without guessing. Use-case playbooks (decision deck / technical explanation / pitch / refactoring an existing deck / tables / charts / structural diagrams / corporate-template compliance) that route to atomic rules, each carrying a tier (MUST / SHOULD / HOUSE), a cited source, and a completion condition written in a detector-compatible form. Decided values ship as W3C DTCG tokens; named anti-patterns say what not to do. Router only — it holds no judgement itself and hands file generation to pptx-build. |
| **pptx-build** | Generates clean, white-based .pptx files that don't look AI-made — and rebuilds decks that already exist. Eleven shipped presets (quiet white, mono, navy, serif editorial, warm, dark, and five decorated ones) swap the look without touching the composition. Default mode: a grid-anchored layout with no drifting bands, plus composed archetypes (`cards` / `steps` / `lead` / `matrix` / `split` / `statement`) chosen from the content's shape and drawn on one spacing scale with one radius and one line weight. Template-fill mode: opens a real corporate .pptx/.potx and writes into its layouts and placeholders, inheriting the template's master/theme/fonts/logos. Native, editable figures (`figure` slide, `split figure:`, panels figures: `diagram` / `flow` / `staircase` / `stacked_bar` / `chips`) so a drawn diagram is boxes and arrows the audience can edit, never a PNG. A catalog of 29 figure patterns (comparison, cycle, logic tree, venn, funnel, pyramid, hub, swimlane, before/after …) gives each its logic, when to use it, design notes and a ready spec; `find_pattern.py` searches it by intent in Japanese or English, and the validator hints when a diagram would read better as one of them — `image` is for photographs and screenshots, and the validator refuses drawn diagrams pasted as pictures. Five one-pager shapes (brief, dashboard, timeline, decision memo, event report) from native parts; a `lead:` line so title, supporting sentence and evidence are three visible levels; deck-level AI-tell checks and a `--text` export for the ai-tell-reducer pass. Refactor mode: `extract_deck.py` reads an existing deck back into a spec — titles, bullets, tables, charts, figures, composed parts, speaker notes — and reports what it cannot carry. Ships `validate_deck.py` and `audit_pptx.py`, which fails any deck whose content is not in layout placeholders. LibreOffice preview, and `preview_web.sh` for a self-contained browser preview, PC or phone (section chips, page-number jump, `#pN` links), published or served on a local URL so nobody has to download the .pptx; `--comments` adds per-slide status buttons and comment boxes (saved to the artifact's db or the browser, exported as `pN` lines for `review-roundtrip`). Design judgement lives in `design-for-agents`. |

### Documentation

| Plugin | Description |
|---|---|
| **faithful-translation** | Produces source-faithful translations across any language pair with a parallel sentence ledger, terminology glossary, and translator's notes. No summarization — chain with `document-summary` if you need both. |
| **document-summary** | Structured document/literature summarization with Executive and Professional modes. Mandatory source-grounded Claim Ledger and Source-vs-Inference separation prevent hallucinated content. |
| **debrief-report** | Turns raw records of an international academic conference, a commercial/vendor conference or trade show, a standards meeting, a customer visit, or an internal discussion into a reader-targeted report — a Markdown report as the source of truth plus a derived executive `.pptx`. Fixes reader / ask / disclosure scope / original objective / event profile before drafting, inventories every input (AI transcripts, photos, captured slides, proceedings, handouts, colleagues' notes) with reliability and confidentiality columns, restructures by issue rather than by session, and separates fact / interpretation / hearsay with a lightweight evidence ledger. Requires a coverage statement for multi-track events, ≥3 counted observations for any trend claim, and a GA/Preview/roadmap classification for vendor announcements. Ships per-profile report and deck templates. Renders decks via `pptx-build`. Bilingual JA/EN. |
| **social-post** | Writes LinkedIn-first social posts — an article, a result, a release, a talk, conference attendance — that read as written by a person. Establishes whose post it is (individual / company account / individual under an employer's name, which needs a disclaimer) and the tone; for the user's own posts it applies a personal default instead of asking — English then Japanese in one post, zero emoji, a set length budget. For an event it researches the event first and mentions one sourced fact lightly. It works in the user's own points, proposing candidates when none are given, and thanks people by role and by what they did. It writes a full draft, reverse-outlines it and cuts to the budget, then loops against a goal fixed up front as goal.json and checked by scripts/check_post.py, before a de-AI pass through ai-tell-reducer and a fresh-context read. Bans the announcement tells, engagement bait and broetry. Use for LinkedIn 投稿, 登壇報告, 参加報告, 英日併記の投稿, SNS 告知, X/Twitter 投稿文. The long report goes to debrief-report. |
| **document-figures** | Extracts figures from existing documents (PDF / Word / PowerPoint / web) with provenance and creates new structural diagrams (Mermaid-first). Produces a Figure Ledger that chains into `document-summary`. Requires Node.js 18+, Puppeteer, and poppler-utils. |
| **pdf-extract** | Gets text, tables and structured fields out of PDFs. Triages the file first (text layer? multi-column? scanned?) with a bundled poppler-based script, then routes to the cheapest path that survives it — native extraction, OCR plus a layout-aware parser, or a vision model — and binds every extracted field to a page and a verbatim span so it can be checked mechanically. Covers table serialization, schema-constrained extraction, and the documented failure modes of each path; falls back to pdfplumber / pypdf / pytesseract where the layout parsers are not installed (claude.ai). PDF manipulation, creation and forms are left to the general PDF skill. Requires poppler-utils. |
| **doc-coauthoring** | Guided, knowledge-grounded co-authoring workflow for substantial documents — three optional, composable stages (context gathering, section-by-section drafting, reader-testing). Grounds facts in a domain knowledge base with cited sources and consistent terminology, drafts into a working file, preserves human [人] edits, and hands off review/refactor/fact-check/de-AI/translation to sibling skills. Bilingual JA/EN. |
| **longform-discipline** | Guardrails and a minimal working loop for co-writing a **long** document with an AI — tens of thousands of characters to book length, including academic long-form. Long documents fail by drifting, not by being written badly, so it targets the three measured decay axes (long input, long output, long session): never single-pass the whole document, carry a spine file (purpose, outline, glossary, style contract, claims) outside the context window, write sections sequentially with the previous section's tail loaded, repair the seams decomposition provably creates, keep the outline revisable, and gate on a deterministic scan plus a specific human review list rather than AI self-scoring. Every rule traces to a cited finding — including the disagreements between benchmarks. Ships a stdlib-only `drift_scan.py` that **reads the spine and enforces it** — including an **intent ledger** — the exit condition written *before* the work, so a silent change of aim becomes visible rather than being noticed three sections later — and **content** checks that ask whether the draft does what the spine said it would (claim coverage, unverified claims, terms used before their definition, unsourced assertions), plus `content-review.md`, the per-section procedure that produces the human review list for what needs meaning. Surface checks: declared style-contract and glossary violations, **cross-section contradiction** of typed facts (numbers, dates, versions, 採用する/採用しない) plus a ledger-driven list of where else a claim's subject is discussed — narrowing 2M sentence pairs to a few places a human can actually read, 文体 mixing, over-long sentences, notation drift, cross-section duplication, section-length collapse — with loop-friendly exit codes and an optional SudachiPy backend that lifts terminology-drift recall from 0/8 to 6/8 on unlisted variants. Bilingual JA/EN. |
| **doc-refactor** | Refactors prose documents — restructures and de-duplicates without changing meaning, the way code refactoring preserves behavior. Diagnose-first workflow (reverse outline → issue inventory → confirm moves → refactor → change log) that preserves every claim, fact, figure, and the author's voice, and flags substantive problems instead of silently fixing them. |
| **ai-tell-reducer** | Reduces the "AI-ness" of writing across three layers — surface (uniform rhythm, formulaic scaffolding, em-dash / bold / rule-of-three tics), expression (rhetoric with no occasion such as "not X but Y", significance attached to plain facts, borrowed metaphors and praise words, inflated vocabulary), and stance (reflexive hedging, no reader in mind, everything weighted equally, text that could be about anything). Judges by effect on the reader rather than by counts, preserves meaning, facts, register, and the author's voice, and never fabricates. Bilingual (Japanese / English); for Japanese it also removes English-shaped phrasing (翻訳調) — inanimate subjects, surplus pronouns, calqued idioms and set phrases, literal English syntax, undigested katakana — and off-register word choice (everyday verbs stretched into figures, words borrowed from other fields, sentence-shaped headings). Bundles an updatable dictionary scan that inventories candidate words in long documents, with per-project replacement and keep lists. Carries a rewriting procedure, not only detection: repair the sentence or paragraph instead of swapping the word, failed repairs shown beside working ones, a six-point meaning check, and a script that compares the draft before and after. |
| **doc-review** | Critical, read-only review of a prose document or slide deck — the prose counterpart of `/code-review`. Hunts substantive weaknesses (unsound argument, buried conclusion, thin evidence, unstated assumptions, missing counterargument, audience mismatch, internal contradiction) across a genre-weighted rubric, adversarially verifies its own findings, and returns a prioritized report the author decides on — WITHOUT editing the text. Two more modes in a fresh sub-agent: a front-to-back reader walkthrough of the rendered pages and a cross-document consistency check. Bilingual JA/EN. |
| **review-roundtrip** | Stabilizes the loop where a person reviews an AI-made document or deck and the AI applies the comments. `review_sheet.py new` generates a Markdown comment sheet shaped like the artifact — a global section, then one section per slide / heading / page with a short excerpt — from `.pptx`, `.docx`, `.md` or `.pdf`, so the reviewer writes next to the thing they mean from any device. `ingest` numbers the comments and prints the work plan (global first, then independent locations that can run in parallel); `resolve` records each outcome in the sheet and an append-only log with *where* the change landed; `new --carry` carries open and questioned items into the next round; `where` prints the hand-over block (host, absolute paths, open commands) that ends every reply. Stdlib only. Judging the document is `doc-review`'s job; rebuilding it is `pptx-build`'s or `docx`'s; serving a preview is `preview-access`'s. |
| **essence-distiller** | Finds the essence of an artifact and strips away what is inessential — the via-negativa counterpart to `doc-refactor`, across prose/docs, specs & requirements, source code, and diagrams. Separates what is load-bearing for the artifact's ONE purpose and audience from redundancy, gold-plating, decoration, filler, speculative generality, premature detail, and scope creep, then proposes cuts with rationale and a "what would be lost" note. Deliberately meaning-changing (unlike doc-refactor, which only rearranges): diagnose-first, non-destructive, propose-then-confirm. Anchors every cut to a stated purpose + audience, respects Chesterton's Fence, and preserves correctness/behavior. Bilingual JA/EN. |
| **math-paper** | Mathematical paper writing support: notation consistency (Symbol Ledger), theorem/proof structure, equation cross-references, and journal/arXiv submission preparation. Works with LaTeX and Markdown+math. |

### Enterprise Architecture & Engineering

| Plugin | Description |
|---|---|
| **archimate-ea** | Conversational ArchiMate 3.2 EA facilitator (greenfield). Elicits requirements and designs the full layered model into one YAML source of truth, validates it against the metamodel, then generates PlantUML views and Open Group Exchange XML for the Archi tool. |
| **archimate-native** | Brownfield ArchiMate: read, review, interpret, and surgically edit an EXISTING `.archimate` file in place (round-trip-safe — ids / geometry / folders / styles preserved). Counterpart to archimate-ea. |
| **requirements-stories** | Conversational requirements-definition and user-story facilitator. Grows a product backlog (personas, epics, user stories with Given-When-Then / rule acceptance criteria, EARS-worded NFRs, a story map, MoSCoW/WSJF prioritization) into one `backlog.yaml`, validated for INVEST/EARS/structure quality, then generates a Markdown backlog and Gherkin feature files. Traces every story back to an ArchiMate `ea-model.yaml` (read-only upstream) with a bidirectional coverage check, bridging archimate-ea to archimate-to-impl. Works standalone with no EA model. |
| **tech-selector** | Selects concrete middleware/runtime from an EA model's non-functional requirements: weighted, sensitivity-checked evaluation, an ADR for the rationale, and write-back of the decision into the model's Technology layer. |
| **archimate-to-impl** | Bridges an EA model's Application layer to implementation: requirement→component→service→api→task traceability, OpenAPI skeletons per service, DataObject entity stubs, per-component task lists, and orphan checks. |
| **ea-delivery** | End-to-end conductor for EA-driven delivery: sequences requirements → design → middleware selection → implementation → service across the specialist skills, carrying `ea-model.yaml` as the through-line and gating each handoff. |
| **web-frontend-dev** | Builds production web front-ends (SPA and beyond): component architecture, state management, cached API data-fetching, forms and data tables, auth/session UI, and accessibility. Consumes OpenAPI contracts. |
| **event-driven-service** | Designs event-driven, asynchronous, and real-time services beyond REST: messaging (queues/streams), async workers, scheduled jobs, and WebSocket/SSE push, with idempotency, ordering, delivery guarantees, and backpressure. |
| **plugin-platform** | Designs a plugin / extension platform (e.g. an algorithm marketplace): a stable versioned SDK contract, a registry with discovery and compatibility, and safe execution of untrusted code via sandboxing and least authority. |
| **simulation-harness** | Builds simulation and backtesting harnesses: generate scenarios, run discrete-event or time-stepped models, replay history, collect metrics, and compare variants (A/B) reproducibly under fixed seeds. |
| **optimization-modeling** | Mathematical optimization / decision-engineering: formulate decisions as LP/MILP/convex/stochastic models, drive a solver, handle uncertainty (stochastic & robust), and validate with feasibility and sensitivity checks. |

### Research

| Plugin | Description |
|---|---|
| **grounded-research** | Runs multi-source web research with hallucination control built into the architecture: parallel retrieval subagents that return only verbatim quoted spans, an append-only Source Ledger where no claim ships without a source row, blind per-claim verification, and disagreement surfaced rather than averaged. Deliberately does *not* use debate or majority voting. |
| **literature-search** | Literature search, citation chasing, snowballing (Wohlin), author profile + h-index, BibTeX export, and retraction screening using free official APIs (Semantic Scholar + OpenAlex + CrossRef). Honest Google Scholar alternative — no scraping, no paid services. Requires Node.js 18+. |

### Quality

| Plugin | Description |
|---|---|
| **fact-checker** | Automated fact-checking for AI-generated documents. Extracts claims and citations, verifies them in parallel via web search and Puppeteer headless browser, and generates a Markdown report. |
| **evidence-check** | Verifies the validity of references and citations in reports and papers, conducting evidence-based fact-checking. |
| **loop-goal** | Turn "fix it until it's OK" into a stopping condition a machine can decide — for DOCUMENT verification loops. Put the exit criterion into a deterministic detector's exit code, gate on a SET of detectors (never one), keep a monotonicity floor so deletion can't satisfy the gate, and enforce the generator/grader boundary mechanically rather than by instruction. Ships 11 dependency-free detectors (63-120 lines, meant to be edited), a template that wires the conventions into code, a test runner, and a fixed document format that collapses the per-document setup to a single yes/no. Deliberately narrow, and measured: the gate certifies TRACEABILITY, not correctness — in trials, a version that added five verbatim-checked quotes and a version that added none both passed the same gate. Says so in every output. Scope is prose; code has off-the-shelf checkers and different economics. Trials also surfaced that the detectors' own edit points become escape hatches — a skip-mark, a section name on the skip list, a zero declaration — and that under a tight turn limit the model stops iterating and reads the verifier source to solve it analytically. Both are documented rather than papered over: what cannot be closed is stated in the output. Two review steps are built in, outside the gate: before running, a separate context is asked for the shortest way to pass WITHOUT adding evidence (an escape-hatch review of the goal, gate and detector source); after passing, a separate-context review of the output and diff whose findings are triaged into a new example detector (only if it actually happened), a human decision, or a recorded limit. A review verdict is never a stopping condition. Pre-1.0. |
| **user-walkthrough** | Walk through an app or service as its user — actually launch and operate it (browser, CLI, API), either as a persona doing concrete tasks or by following its README/manual procedure verbatim — to find usability friction, contradictions between screens or between docs and behaviour, unhelpful error messages, and bugs. The walk is delegated to a separate agent held to a user's reach by mechanism, not by request: a user-verbs-only browser (`walk_driver.py` — no JavaScript, selectors, hidden elements or undocumented URLs; console output kept from the walker), a bubblewrap sandbox in which the source code does not exist (`walk_sandbox.sh`), a tool allowlist, and a post-walk audit of the transcript for anything a user could not touch or know (`audit_walk.py`). The conductor then attaches instrument evidence and re-verifies every finding from a fresh state. Returns a severity-ranked report where every finding carries user-performable reproduction steps, expected vs actual, observed evidence, and reproduction count, without changing the code (`check_report.py`). Hands fixing to the developer or a dev skill, source review to code-reviewer, design direction to frontend-design. |
| **preview-access** | Puts the current work in front of a user who may not be at this machine — works out from the project and the conversation what to look at (preview server, built site, dev server, file, release, PR), finds or starts it the way the project does, proves it is reachable from another device, and hands over direct, named links to what changed. Not tied to any one tool. Reuses the running preview, never hands over an unfetched or localhost-only link, and answers 'give me the URL again' without rebuilding. For a deck built with pptx-build it points to pptx-build's richer browser preview. When several things are worth looking at, or the thing is a file a browser cannot open, preview_hub.py converts .pptx, .docx, .xlsx, Markdown and draw.io diagrams (and copies PDFs, images, HTML and built sites) into one folder with an index page that links to all of them; a later run adds or refreshes entries without changing their links, and an input it cannot convert is reported, never silently dropped. Clicking an image on these pages, or on any page review_server.py serves, shows it over the whole window. A comment can be tied to its item for good by writing its id into the Markdown source (comment_marks.py), so its link survives any rewrite. When reviewers should comment on a static HTML page or site, serves it with review_server.py, which puts a comment button on every item (heading, paragraph, list item, table row, figure) of every page, keeps an append-only history of comments and resolutions, exports Markdown, and has a watcher that reports new comments as they arrive. A spreadsheet page looks like Excel (borders, number formats, merged cells, frozen panes, sheet tabs, formula bar), takes comments on any cell, and with --watch follows each save of the file and marks the cells that changed, so a reviewer can comment while the workbook is being edited. |
| **windows-handoff** | Hands files between WSL and the Windows desktop on the same PC in one step — copy into the Windows Downloads folder (follows a relocated Downloads, never overwrites, clashes become `name (1).ext`), open a file or URL in the default Windows app or browser, show a file selected in Explorer, list recent downloads, and bring a downloaded file back into WSL. Says when to open in place (edits come back to WSL) and when to open a Downloads copy (edits stay on Windows). One bash script, tested without touching Windows. WSL only; reaching the work from another device is preview-access's job. |

## Installation

### Option A — one-liner: register the marketplace and install every plugin

No clone required. Registers the marketplace from GitHub and installs all plugins:

```bash
curl -fsSL https://raw.githubusercontent.com/dobachi/claude-skills-marketplace/master/install.sh | bash
```

Requires the `claude` CLI, plus `git` (one-liner mode) and `python3` or `jq`.
Then run `/reload-plugins` in a running session, or restart Claude Code.

From a local checkout you can run the same script directly — `./install.sh`.

The installer keeps **one on-disk copy** of the skills (`SRC_DIR`) and points every
agent at it, so a single `git pull` updates all of them:

- **checkout mode** (`./install.sh`) — `SRC_DIR` is your checkout.
- **one-liner mode** (`curl … | bash`) — `SRC_DIR` is a neutral clone at
  `${XDG_DATA_HOME:-~/.local/share}/agent-skills/dobachi-skills` (not Claude's private
  plugin cache, so the other agents don't couple to it).

If a different source is already registered it **reconciles** instead of silently
overwriting; use `--force` to switch, `--status` to inspect. Useful flags:

| Flag | Effect |
|------|--------|
| `--status` | Show what every agent currently points at, then exit (no changes) |
| `--force` | Switch all agents to this run's `SRC_DIR`; clean stale `.bak` clones/symlinks |
| `--no-agents` | Only (re)register the Claude Code marketplace; skip the other agents |
| `--extra-dir DIR` | Also link into an additional discovery dir (repeatable) |
| `--unlink` | Remove the symlinks this script created from the other agents |

### Other coding agents (Codex CLI, Gemini CLI, Antigravity)

`install.sh` also symlinks each skill into the discovery dirs these agents scan, so the
same skills light up there too — no format conversion, just one shared copy:

| Agent | Discovery dir it reads | Source |
|-------|------------------------|--------|
| Codex CLI | `~/.agents/skills/` | [OpenAI docs](https://learn.chatgpt.com/docs/build-skills) |
| Gemini CLI | `~/.gemini/skills/` (also reads `~/.agents/skills/`) | [Google docs](https://geminicli.com/docs/cli/skills/) |
| Antigravity CLI (1.0.x) | `~/.agents/skills/` (verified with `agy`) | [Google codelabs](https://codelabs.developers.google.com/getting-started-with-antigravity-skills) |

The default run links `~/.agents/skills/` and `~/.gemini/skills/`, which covers all
three. The **Antigravity IDE** reads `~/.gemini/config/skills/` instead — add it with
`./install.sh --extra-dir ~/.gemini/config/skills`. Restart the agent (or start a new
session) to pick up newly linked skills. Skills that ship helper scripts still need
their runtime present (e.g. `python3` + the packages in the skill's `requirements.txt`).

### Option B — install individual plugins in-session (Claude Code)

**1. Add the marketplace (first time only)**

```
/plugin marketplace add dobachi/claude-skills-marketplace
```

**2. Install a plugin**

```
/plugin install fact-checker@dobachi-skills
```

**3. Restart Claude Code**

After installation, restart Claude Code to activate the plugin.

### Claude Desktop / claude.ai

Custom skills do **not** sync across surfaces — Claude Code, claude.ai, and the Skills
API are separate stores — and there is no bulk-upload path, so getting skills into the
Claude Desktop app means uploading one `.zip` per skill by hand. Two helpers automate the
part that can be automated (packaging and validation); upload stays manual.

```bash
python3 tools/pack-desktop.py                 # zip the 'viable' skills → dist/desktop/
python3 tools/pack-desktop.py --experimental  # also the script-bearing ones
python3 tools/pack-desktop.py --only doc-review --out "$(wslpath /mnt/c/Users/you/Downloads)"
```

Output lands in `dist/desktop/` (git-ignored): one `<skill>.zip` each, an ordered
`UPLOAD.md` checklist, and a hash ledger so a re-pack flags only what changed. Then upload
each zip in the app's skill settings. Full guide, including which skills are packaged and
what to verify on first upload: [docs/claude-desktop-packaging.md](./docs/claude-desktop-packaging.md).

## Usage

After installation, you can use it in Claude Code like this:

### Fact-checking / Quality

```
Fact-check this report: /path/to/report.md
```

```
Verify the citations in the following text:
[paste your text]
```

### Development

```
Build this project
```

```
Review the code in this PR
```

```
Help me design REST API endpoints: user management system
```

### Documentation / Presentation

```
Create reference documentation for this API
```

```
Create a Marp slide deck for the project progress report
```

### Data Analysis / Research

```
Analyze this CSV data and report trends: /path/to/data.csv
```

```
Create a literature review on "fine-tuning large language models"
```

### Business Strategy

```
Conduct a competitive analysis: Palantir vs Databricks vs Snowflake
```

```
Create a Business Model Canvas for a data governance SaaS product
```

```
Estimate the TAM/SAM/SOM for the data catalog market in North America
```

```
Structure this idea memo into a strategy memo: [paste your notes]
```

### Project Management

```
Organize GitHub Issues and analyze priorities
```

```
Commit changes and report progress to Issue #42
```

## Update

To fetch marketplace updates:

```
/plugin marketplace update dobachi-skills
```

## Prerequisites

The fact-checker plugin requires:

- **Node.js** (v18+)
- **Puppeteer** — Install with `npm install puppeteer`

The document-figures plugin requires:

- **Node.js** (v18+)
- **Puppeteer** — `npm install puppeteer`
- **poppler-utils** — `pdfimages`, `pdftocairo`, `pdftotext` (`apt install poppler-utils` or `brew install poppler`)
- **xmllint** — `apt install libxml2-utils` or `brew install libxml2`
- **(optional) LibreOffice** — for slide-to-PNG rendering of PPTX

The pdf-extract plugin requires:

- **poppler-utils** — `pdfinfo`, `pdftotext`, `pdffonts`, `pdfimages` (`apt install poppler-utils` or `brew install poppler`)
- **(optional) OCRmyPDF + Tesseract** — only for the OCR path (`apt install ocrmypdf tesseract-ocr` or `brew install ocrmypdf tesseract`)

## Adding a New Plugin

1. Create a directory at `plugins/<plugin-name>/`
2. Write metadata in `.claude-plugin/plugin.json`
3. Place the skill body in `skills/<skill-name>/SKILL.md`
4. Add an entry to the `plugins` array in `.claude-plugin/marketplace.json`
5. Validate: `python3 tools/validate_skills.py` (CI runs the same check)
6. Commit & push

For the full step-by-step procedure (importing a packaged `.skill` file, updating an
existing plugin, validation, and installation), see
[the `skill-authoring` skill](plugins/skill-authoring/skills/skill-authoring/references/registration-runbook.md).

```
plugins/<plugin-name>/
├── .claude-plugin/
│   └── plugin.json
└── skills/
    └── <skill-name>/
        ├── SKILL.md
        ├── scripts/
        ├── references/
        └── assets/
```

## Private Repository Access

If this repository is private, GitHub authentication is required on each machine:

```bash
gh auth login
```

Or set the `GITHUB_TOKEN` environment variable.

## License

| Kind | Files | License |
|---|---|---|
| Documentation | `*.md` (including `SKILL.md` and `references/`), `site/**/*.qmd` | [CC BY 4.0](LICENSE-docs) |
| Code | `*.py`, `*.sh`, `*.js`, and anything under `scripts/` or `tools/` | [Apache License 2.0](LICENSE) |
| Configuration | `*.json`, `*.yaml` | [Apache License 2.0](LICENSE) |

Copyright 2026 dobachi. When in doubt about a file, treat it as code (Apache-2.0).

External norms and works quoted or referenced in the documentation (WCAG, JIS X 8341-3,
academic papers, books, specifications) remain the property of their respective rights
holders. These licenses cover only what this repository wrote.
