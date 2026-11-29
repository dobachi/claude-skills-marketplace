# Review modes: reader walkthrough and cross-document consistency

The default doc-review is a rubric review of one prose document. Two more modes
cover what that review misses once a document is long, visual, or one of several
artifacts that must agree. Both keep the doc-review contract: read-only, findings
anchored to text, the author decides.

## Contents

- [When to use which mode](#when-to-use-which-mode)
- [Reader walkthrough](#reader-walkthrough)
- [Cross-document consistency](#cross-document-consistency)
- [Running a mode as a sub-agent](#running-a-mode-as-a-sub-agent)
- [After the report: verify before acting](#after-the-report-verify-before-acting)
- [What worked and what to hold back](#what-worked-and-what-to-hold-back)

## When to use which mode

| Mode | Use when | Question it answers |
|---|---|---|
| Default rubric review | One document, and the author wants its weaknesses | Is the argument sound, supported, complete? |
| Reader walkthrough | A deck or long document is "accurate but hard to follow"; a meeting is coming | Where does a first-time reader stall, feel a contradiction, or read the wrong meaning? |
| Cross-document consistency | Several artifacts describe the same thing (deck, memo, evaluation table, design doc) and were edited in many rounds | Where do the artifacts disagree with each other or with their own stated policies? |

Run the walkthrough after the consistency check when both are wanted: the
walkthrough finds what a reader experiences, and it is cheaper once the facts agree.

## Reader walkthrough

**The reader.** Name a concrete person who will see the document for the first
time — an attendee of the meeting it is for, the approver, a new team member. Not
"a general reader". The reader knows the domain at the level that person does and
nothing about how the document was written.

**What the reader sees.** Read the rendered output, not the source: slide images in
order, PDF pages, the built HTML. Source files (YAML specs, Markdown) hide what the
reader actually meets — colors, layout, what sits next to what, text that overflows.
Open the source only afterwards, to quote exact text for a finding.

**Read strictly front to back.** Do not skip ahead to the appendix or glossary to
resolve a term; the point is to record where a term arrives before its explanation.

**Three kinds of finding** (Japanese labels used in reports in parentheses):

| Kind | What the reader experiences | Typical causes |
|---|---|---|
| Stall (読みづまり) | Cannot tell what a term, abbreviation, number, symbol or chart element means at this point, what to take away, or how the page follows from the previous one | Abbreviation used before it is expanded; bare item numbers; two numbering systems on one page (this deck's chapters vs the target document's chapters) |
| Contradiction (矛盾) | Something conflicts with an earlier or later page — wording, numbers, categories, page pointers, who does what | A table edited in one place but not its summary; a recommendation and its comparison table disagreeing |
| Misreading (解釈のずれ) | A sentence or figure can be read two ways, or leads to a conclusion the author did not intend | A partner shown below or in a weaker color while the text says "equal"; a provisional value written as settled fact; one word ("domestic", "parts") carrying two meanings |

**Also check the scaffolding.** Do summary pages say what the detail pages say?
Does every page pointer land on the page that holds that content?

**Severity is about the meeting, not the text.** High = the reader will misunderstand
or ask about it in the meeting; Medium = slows reading or invites a side question;
Low = friction only. Cap the list (about 30) and drop typography.

**Report shape.** Ordered by page: page, kind, what the reader experiences (one or two
sentences, from the reader's side), a short quote, a one-line suggested direction,
severity. End with three to five lines of overall impression: does the logic chain
come through, where is it dense, what is the largest risk.

## Cross-document consistency

**Inputs.** List every artifact in scope and, for each overlapping fact, which one is
canonical (the evaluation table for scores, the design document for component
structure, the deck for the agreed wording). Without a canonical source, a
disagreement cannot be resolved, only reported.

**Checks** — run each and say which found nothing:

1. The same entity described differently (a product's role, a process's steps, a
   component's layer, which item maps to which component).
2. Derived results recomputed from source data. If categories follow a rule from
   scores, recompute every category from the scores and compare with every place the
   category appears. This catches stale summaries that reading alone misses.
3. Page and section references computed from the source order, not from memory.
4. Stated policies against content: a "how to write this" note, a confidentiality
   rule ("no customer names", "do not copy the partner's wording") checked against
   what is actually written.
5. Process history where a conclusion belongs ("last time", "v3", "we changed").
6. Naming collisions: two numbering schemes that use the same labels (L1–L5 for two
   different stacks), or one term used for two things.

**Severity.** Must fix (a reader gets a wrong fact) / needs a decision (the
artifacts encode two positions and the author must pick) / minor. A "needs a
decision" finding names both positions; do not pick for the author.

## Running a mode as a sub-agent

Both modes work best in a **fresh sub-agent** that did not write the material.

- Give it the artifacts, the reader persona and the checks — not your conclusions,
  not the history of the edits, not the findings you expect. An agent handed a
  hypothesis tends to return it confirmed.
- Tell it the material's handling rules (internal only, no external services).
- Make it read-only by instruction, and ask it to re-read each cited text before
  reporting and to drop what it cannot confirm.

## After the report: verify before acting

A sub-agent's findings come back in the same confident tone whether they are right
or not. Before editing anything:

1. Re-open the cited text for every High / must-fix finding and confirm it.
2. Split the findings into those the author's standing decisions already settle
   (fix them) and those that need the author (present both positions and a
   recommendation).
3. After the fixes, look at the rendered pages again; a fix that moves pages breaks
   pointers, and the last edit is a common source of a new wrong pointer.

## What worked and what to hold back

Worked — keep asking for these:

- Abbreviations and codes that appear before they are defined.
- "Equal partners" contradicted by color, position, or who is assigned which step.
- Provisional judgments written in a settled tone, with the caveat only in a footnote.
- Page pointers and summary-versus-detail mismatches.
- Recomputing derived categories from the underlying scores.

Hold back — these inflate the list without changing the meeting:

- Explaining every in-house name; flag only names the stated reader will not know.
- Restating a decision the author has already made as a new finding; check the
  standing decisions first and mark such items as "settled".
