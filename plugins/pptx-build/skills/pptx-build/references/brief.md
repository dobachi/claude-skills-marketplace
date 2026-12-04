# Brief: the message and the path, before the drawing

A slide is read for two things: **what is it telling me**, and **can I follow how it gets there
without getting lost**. Both are decided in words. Layout can only express a path that exists.

## What to write

```yaml
- type: figure
  title: "欠品は発注の遅れで起きる"
  lead: "発注を前倒しすれば、在庫を増やさずに欠品を減らせる"
  brief:
    claim: "発注を前倒しすれば欠品が減る"     # one sentence the reader should be able to repeat
    path:                                     # 2-4 steps, in the order the reader follows
      - {step: 需要の山が早まった, shown: [demand]}               # a node id …
      - {step: 発注が追いつかない, shown: ["発注が間に合わない"]}   # … or words on the slide
      - {step: 前倒しすれば減る, shown: ["発注を前倒しすれば"]}
```

1. **Claim.** One sentence. If it will not come, the slide has no message yet.
2. **Path.** Two to four steps. Anything on the slide that serves no step belongs elsewhere.
3. **Shown.** For each step, what on the slide carries it. A step that is only in `notes:` is not
   shown; a conclusion that rests on a column the table lacks is not shown either.
4. **Only then** choose the form. The form with the fewest moves to the claim wins, and a short,
   straight argument may stay text: a figure that adds a relation the sentence did not have has
   made the slide harder.

`lead:` answers "so what?" in one sentence that repeats neither the title nor the boxes. It is not
optional on a slide with a title and a body. Cut a lead and the reader asks what follows.

## Confirm before drawing

```bash
python3 validate_deck.py deck.yaml --brief /tmp/briefs.md          # the sheet
python3 validate_deck.py deck.yaml --require-brief                 # 0 = every content slide has one
```

Show the sheet to the person who owns the argument. **Put the slide image beside each claim when
the slide already exists**: a page number or a name makes them hold the slide in memory, which is
the load you are trying to remove. Change the words until they say it is right, then draw.

## What the checks decide, and what they do not

| Decided by the script | Left to a reader |
|---|---|
| `claim`, `path` and `shown` exist, and every `shown` is visible | whether the path is true, or persuasive |
| no `lead:`, or a `lead:` that repeats the title or the body word for word | a lead that restates in other words |
| 2-4 steps (a provisional range) | whether the reader would have taken those steps |

Ending the loop on a score would teach the writer to satisfy the score. End it on these checks,
then have someone who has not seen the brief write the claim and the path from the images alone,
and compare. Use an agent for finding where a reader stops, not for grading: in a small trial its scores
pointed the same way as a person's on four slides of six.

## What this does not settle

The rules come from one reviewer's comments on a handful of slides, and the range 2-4 is a
starting point. Adjust it on evidence, and say so.
