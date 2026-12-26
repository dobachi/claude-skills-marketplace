#!/bin/bash
# run_tests.sh — three-direction tests for scripts/review_sheet.py.
# Fixtures: tests/fixtures/ (pandoc-built deck.pptx, report.docx, report-ja.docx with Japanese
# Word style ids, notes.md, not-a-doc.txt). Sheets are generated into a temp dir at run time.
# 終了コード: 0=全件成功 / 1=失敗あり
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
RS="$HERE/../scripts/review_sheet.py"
FX="$HERE/fixtures"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$WORK" || exit 1

PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); }
ng()   { FAIL=$((FAIL+1)); echo "FAIL: $1"; [ -n "${2:-}" ] && printf '%s\n' "$2" | sed 's/^/    /'; }
run()  { OUT="$(python3 -I "$RS" "$@" 2>&1)"; RC=$?; }
has()  { printf '%s\n' "$OUT" | grep -qF -- "$1"; }
fhas() { grep -qF -- "$2" "$1"; }
expect_rc()   { [ "$RC" -eq "$1" ] && ok || ng "$2: exit $RC (want $1)" "$OUT"; }
expect_has()  { has "$1" && ok || ng "$2: missing '$1'" "$OUT"; }
expect_not()  { has "$1" && ng "$2: unexpected '$1'" "$OUT" || ok; }
expect_fhas() { fhas "$1" "$2" && ok || ng "$3: file lacks '$2'" "$(cat "$1")"; }
expect_fnot() { fhas "$1" "$2" && ng "$3: file has '$2'" "$(cat "$1")" || ok; }

cp "$FX/deck.pptx" "$FX/deck-inserted.pptx" "$FX/report.docx" "$FX/report-ja.docx" "$FX/notes.md" "$FX/not-a-doc.txt" .

# ---- new: one artifact per kind ------------------------------------------------------
run new deck.pptx --out s-pptx.md
expect_rc 0 "new pptx"
expect_fhas s-pptx.md "<!-- loc: G -->" "pptx: global section"
expect_fhas s-pptx.md "## p.2 要旨 <!-- loc: S2 -->" "pptx: slide title as location"
expect_fhas s-pptx.md "> 設計 | 完了" "pptx: table row in excerpt"
expect_fhas s-pptx.md "units: 4" "pptx: unit count"

run new report.docx --out s-docx.md
expect_rc 0 "new docx (pandoc ids)"
expect_fhas s-docx.md "1. エグゼクティブサマリ <!-- loc: H" "docx: level-1 heading is a location"
expect_fhas s-docx.md "> - 1.1 結論" "docx: level-2 heading folded into excerpt"
grep -c '<!-- loc: H' s-docx.md | grep -qx 3 && ok || ng "docx: want 3 heading locations" "$(grep 'loc: H' s-docx.md)"

run new report-ja.docx --out s-docx-ja.md
expect_rc 0 "new docx (Japanese Word style ids)"
diff <(grep 'loc: ' s-docx.md) <(grep 'loc: ' s-docx-ja.md) >/dev/null && ok || ng "docx-ja: locations differ from pandoc-id version" "$(grep 'loc: ' s-docx-ja.md)"

run new report.docx --out s-docx-d2.md --depth 2
grep -c '<!-- loc: H' s-docx-d2.md | grep -qx 5 && ok || ng "docx --depth 2: want 5 locations" "$(grep 'loc: H' s-docx-d2.md)"

run new notes.md --out s-md.md
expect_rc 0 "new md"
expect_fhas s-md.md "冒頭（表紙・目次） <!-- loc: H0 -->" "md: text before first heading"
expect_fnot s-md.md "これは見出しではない <!-- loc" "md: heading inside a code fence ignored"
expect_fhas s-md.md "## 方針 <!-- loc: H2 -->" "md: headings numbered in order"

run new deck.pptx notes.md --out s-multi.md --header "情報区分: 社外秘" --lang en
expect_rc 0 "new multi"
expect_fhas s-multi.md "## A1. deck.pptx <!-- art: A1 -->" "multi: artifact section"
expect_fhas s-multi.md "<!-- loc: A2.H1 -->" "multi: prefixed location ids"
expect_fhas s-multi.md "情報区分: 社外秘" "multi: header line kept"
expect_fhas s-multi.md "# Review sheet (round 1)" "multi: --lang en"

run new deck.pptx --out s-pptx.md;                 expect_rc 1 "new: refuses to overwrite without --force"
run new deck.pptx --out s-pptx.md --force;         expect_rc 0 "new: --force overwrites"

# ---- new: preconditions -----------------------------------------------------------------
run new not-a-doc.txt --out x.md;   expect_rc 2 "new: unsupported type";   expect_has "unsupported artifact type" "new txt"
run new missing.pptx --out x.md;    expect_rc 2 "new: missing file"
cp not-a-doc.txt fake.pptx; run new fake.pptx --out x.md; expect_rc 2 "new: txt renamed to .pptx is rejected"
run check notes.md;                 expect_rc 2 "check: a plain markdown file is not a sheet"
run check s-pptx.md extra;          expect_rc 2 "check: usage error"
run resolve s-pptx.md S1-1;         expect_rc 2 "resolve: --status required"

# ---- check / ingest on a clean sheet ------------------------------------------------------
run check s-pptx.md
expect_rc 0 "check: fresh sheet is clean"
expect_has "open 0, applied 0, declined 0, question 0, blank 5" "check: counts"
run ingest s-pptx.md
expect_rc 0 "ingest: empty sheet"
expect_has "ids assigned: 0" "ingest: nothing to assign"
expect_not "結論、構成、量" "ingest: the italic hint is not a comment"

# ---- reviewer writes comments: checkbox, continuation, bare line, bare list item ----------
python3 - <<'PY'
import pathlib
p = pathlib.Path("s-pptx.md"); s = p.read_text()
s = s.replace("<!-- loc: G -->\n\n*", "<!-- loc: G -->\n\n- [ ] 全体に長い。半分に。\n\n*", 1)
s = s.replace("<!-- loc: S2 -->\n\n> 結論: 計画どおり\n> お願い: 予算の前倒し\n\n- [ ] ",
              "<!-- loc: S2 -->\n\n> 結論: 計画どおり\n> お願い: 予算の前倒し\n\n- [ ] 結論を一文で。\n  理由も添える。\n予算の根拠が弱い\n")
s = s.replace("<!-- loc: S4 -->\n\n> 来月までに検証を終える。\n\n- [ ] ",
              "<!-- loc: S4 -->\n\n> 来月までに検証を終える。\n\n- 日付を入れる\n- [ ] ")
p.write_text(s)
PY
run check s-pptx.md
expect_rc 1 "check: bare lines are findings"
expect_has "comment without a checkbox" "check: bare line finding"
run ingest s-pptx.md
expect_rc 0 "ingest: assigns ids"
expect_has "ids assigned: 4" "ingest: four comments get ids"
expect_has "- G-1: 全体に長い。半分に。" "ingest: global comment listed first"
expect_has "- S2-1: 結論を一文で。 理由も添える。" "ingest: continuation line joined"
expect_has "- S2-2: 予算の根拠が弱い" "ingest: bare paragraph became a comment"
expect_has "- S4-1: 日付を入れる" "ingest: bare list item became a comment"
expect_fhas s-pptx.md "- [ ] S2-2: 予算の根拠が弱い" "ingest: bare line normalized in the sheet"
expect_fhas s-pptx.md "  理由も添える。" "ingest: reviewer text untouched"
run check s-pptx.md;  expect_rc 0 "check: clean after ingest"
run ingest s-pptx.md; expect_has "ids assigned: 0" "ingest: idempotent"
run ingest s-pptx.md --json
expect_rc 0 "ingest --json"
python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); assert d["locations"]["S2"]["items"][0]["id"]=="S2-1"; assert len(d["global"])==1' <<<"$OUT" && ok || ng "ingest --json: structure" "$OUT"

# ---- resolve: the outcome must be readable in the sheet ------------------------------------
run resolve s-pptx.md S2-1 --status applied
expect_rc 2 "resolve: applied without --note is refused"
expect_has "--note is required" "resolve: note required message"
run resolve s-pptx.md S2-1 --status applied --note "対応済" --where "deck.yaml slide 2"
expect_rc 2 "resolve: a content-free note is refused"
expect_has "says nothing" "resolve: empty-note message"
run resolve s-pptx.md S2-1 --status applied --note "p.2 を一文にした"
expect_rc 2 "resolve: applied without --where is refused"
expect_has "--where is required" "resolve: where required message"
run resolve s-pptx.md G-1 --status declined
expect_rc 2 "resolve: declined without --note is refused"
expect_fhas s-pptx.md "- [ ] S2-1: 結論を一文で。" "resolve: refused call leaves the mark untouched"
[ -e review-log.md ] && ng "resolve: refused call wrote a log" || ok

run resolve s-pptx.md S2-1 --status applied --note "p.2 を一文にした" --where "deck.yaml slide 2" --by worker-a
expect_rc 0 "resolve applied"
expect_fhas s-pptx.md "- [x] S2-1: 結論を一文で。" "resolve: mark rewritten"
expect_fhas s-pptx.md "  - ↳ r1 反映 worker-a: p.2 を一文にした（場所: deck.yaml slide 2）" "resolve: reply names status, note and where"
expect_fhas review-log.md "| S2-1 | S2 | 結論を一文で。 理由も添える。 | applied | p.2 を一文にした（場所: deck.yaml slide 2） |" "resolve: log row"
run resolve s-pptx.md S2-2 --status question --note "根拠は 3 案ある"
expect_rc 0 "resolve question (no --where needed)"
expect_fhas s-pptx.md "- [?] S2-2: 予算の根拠が弱い" "resolve question"
expect_fhas s-pptx.md "  - ↳ r1 確認: 根拠は 3 案ある" "resolve: question reply"
run resolve s-pptx.md G-1 --status declined --note "量は指定どおり"
expect_rc 0 "resolve declined (no --where needed)"
expect_fhas s-pptx.md "  - ↳ r1 見送り: 量は指定どおり" "resolve: declined reply"
run resolve s-pptx.md NOPE-1 --status applied --note "p.2 を一文にした" --where "deck.yaml slide 2"
expect_rc 1 "resolve: unknown id is a finding"
# the outcome table at the top of the sheet: one row per comment, result in words, latest reply
expect_fhas s-pptx.md "<!-- summary:begin -->" "summary: table present"
expect_fhas s-pptx.md "| S2-1 | p.2 要旨 | 結論を一文で。 理由も添える。 | 反映 | r1 反映 worker-a: p.2 を一文にした（場所: deck.yaml slide 2） |" "summary: applied row"
expect_fhas s-pptx.md "| G-1 | 全体 | 全体に長い。半分に。 | 見送り | r1 見送り: 量は指定どおり |" "summary: declined row"
expect_fhas s-pptx.md "| S4-1 | p.4 次の一手 | 日付を入れる | 未対応 |  |" "summary: open row"
grep -c '<!-- summary:begin -->' s-pptx.md | grep -qx 1 && ok || ng "summary: written once, not appended" "$(grep -n summary s-pptx.md)"
python3 - <<'PY2' && ok || ng "summary: sits above the first location"
import pathlib,sys
L = pathlib.Path("s-pptx.md").read_text().splitlines()
b = next(k for k,l in enumerate(L) if "summary:begin" in l); g = next(k for k,l in enumerate(L) if "loc: G" in l)
sys.exit(0 if b < g else 1)
PY2
# the reply line is placed after the continuation line, not between them
python3 - <<'PY' && echo ORDER_OK
import pathlib,sys
L = pathlib.Path("s-pptx.md").read_text().splitlines()
i = next(k for k,l in enumerate(L) if l.startswith("- [x] S2-1"))
sys.exit(0 if L[i+1] == "  理由も添える。" and L[i+2].startswith("  - ↳") else 1)
PY
[ "${PIPESTATUS[0]}" -eq 0 ] && ok || ng "resolve: reply placed after continuation"
grep -c '^| 2' review-log.md | grep -qx 3 && ok || ng "log: 3 rows" "$(cat review-log.md)"
run check s-pptx.md
expect_rc 0 "check: clean after resolve (summary table is not a comment)"
expect_has "open 1, applied 1, declined 1, question 1" "check: counts after resolve"

# ---- defect injection: a mark changed by hand, with no reply -------------------------------
sed 's/^- \[ \] S4-1: 日付を入れる/- [x] S4-1: 日付を入れる/' s-pptx.md > s-hand.md
run check s-hand.md
expect_rc 1 "check: [x] without a reply is a finding"
expect_has "S4-1 at line" "check: names the comment"
expect_has "marked applied but has no ↳ reply" "check: says what is missing"

# ---- English sheet: status words follow the sheet's lang ----------------------------------
run new deck.pptx --out s-en.md --lang en
printf -- 'shorten the title\n' >> s-en.md   # a bare line under the last location (S4); ingest gives it S4-1
run ingest s-en.md
run resolve s-en.md S4-1 --status applied --note "title cut to five words" --where "deck.yaml slide 4"
expect_rc 0 "resolve en"
expect_fhas s-en.md "  - ↳ r1 applied: title cut to five words (where: deck.yaml slide 4)" "resolve en: reply words"
expect_fhas s-en.md "| ID | Location | Comment | Result | Response |" "summary en: header"

# ---- defect injection: duplicate id, id under the wrong location ---------------------------
sed 's/^- \[ \] S4-1: 日付を入れる/- [ ] S2-1: 日付を入れる/' s-pptx.md > s-dup.md
run check s-dup.md
expect_rc 1 "check: duplicate id"
expect_has "duplicate id S2-1" "check: duplicate reported"
expect_has "sits under location S4" "check: wrong location reported"

# ---- stale artifact ------------------------------------------------------------------------
printf 'x' >> deck.pptx
run check s-pptx.md
expect_rc 1 "check: artifact changed"
expect_has "stale sheet" "check: stale reported"
run ingest s-pptx.md
expect_has "stale:" "ingest: stale warned"

# ---- carry into the next round -------------------------------------------------------------
run new deck.pptx --carry s-pptx.md --out s-r2.md
expect_rc 0 "new --carry"
expect_has "carried from" "carry: reported"
expect_fhas s-r2.md "round: 2" "carry: round incremented"
expect_fhas s-r2.md "- [?] S2-2: 予算の根拠が弱い" "carry: question carried"
expect_fhas s-r2.md "  - ↳ r1 確認: 根拠は 3 案ある" "carry: its reply carried"
expect_fhas s-r2.md "| S2-2 | p.2 要旨 | 予算の根拠が弱い | 確認 | 第1回から持ち越し |" "carry: outcome table seeded with carried items"
expect_fhas s-r2.md "  - ↳ 第1回から持ち越し" "carry: marked"
expect_fhas s-r2.md "- [ ] S4-1: 日付を入れる" "carry: open carried"
expect_fnot s-r2.md "S2-1:" "carry: applied not carried"
expect_fnot s-r2.md "G-1:" "carry: declined not carried"
run check s-r2.md; expect_rc 0 "carry: new sheet is clean"
# a carried comment whose location vanished lands in the global section
run new notes.md --carry s-pptx.md --out s-r2b.md
expect_fhas s-r2b.md "（前回 S2-2） 予算の根拠が弱い" "carry: orphan goes to global, old id shown"
expect_fhas s-r2b.md "- [?] G-1: （前回 S2-2）" "carry: orphan renumbered under the global section"
expect_has "warning: carry: S2" "carry: orphan warned"
run check s-r2b.md; expect_rc 0 "carry: sheet with orphans is clean"
python3 - <<'PY' && ok || ng "carry: orphan sits inside the global section"
import pathlib,sys
L = pathlib.Path("s-r2b.md").read_text().splitlines()
g = next(k for k,l in enumerate(L) if "loc: G" in l); h = next(k for k,l in enumerate(L) if k>g and l.startswith("#"))
sys.exit(0 if any("前回 S2" in l for l in L[g:h]) else 1)
PY

# ---- carry by title: a slide inserted above shifts every number below it --------------------
run new deck-inserted.pptx --carry s-pptx.md --out s-ins.md
expect_rc 0 "carry/insert: new"
expect_not "warning:" "carry/insert: titles all match, no warning"
python3 - <<'PY' && ok || ng "carry/insert: comments follow their slide title, not the number" "$(cat s-ins.md)"
import pathlib, sys
L = pathlib.Path("s-ins.md").read_text().splitlines()
def sec(title):
    i = next(k for k, l in enumerate(L) if l.startswith("## ") and title in l and "loc:" in l)
    j = next((k for k in range(i + 1, len(L)) if L[k].startswith("#")), len(L))
    return "\n".join(L[i:j])
ok = ("- [?] S3-1: 予算の根拠が弱い" in sec("p.3 要旨") and "前回は S2-2（p.2 要旨）" in sec("p.3 要旨")
      and "- [ ] S5-1: 日付を入れる" in sec("p.5 次の一手")
      and "予算の根拠" not in sec("p.2 結論") and "日付を入れる" not in sec("p.4 進捗"))
sys.exit(0 if ok else 1)
PY
expect_fhas s-ins.md "| S3-1 | p.3 要旨 | 予算の根拠が弱い | 確認 |" "carry/insert: outcome table uses the new id"
run check s-ins.md; expect_rc 0 "carry/insert: renumbered sheet is clean"

# ---- carry by title: a Markdown heading inserted above ------------------------------------
printf '# 背景\n\n本文。\n\n# 方針\n\n方針の本文。\n\n# 日程\n\n日程の本文。\n' > plan.md
run new plan.md --out s-plan.md
python3 - <<'PY'
import pathlib
p = pathlib.Path("s-plan.md"); s = p.read_text()
s = s.replace("<!-- loc: H2 -->\n\n> 方針の本文。\n\n- [ ] ", "<!-- loc: H2 -->\n\n> 方針の本文。\n\n- [ ] 方針の根拠を足す", 1)
s = s.replace("<!-- loc: H3 -->\n\n> 日程の本文。\n\n- [ ] ", "<!-- loc: H3 -->\n\n> 日程の本文。\n\n- [ ] 日程を表に", 1)
p.write_text(s)
PY
run ingest s-plan.md; expect_has "ids assigned: 2" "carry/md: two comments"
printf '# 前提\n\n前提の本文。\n\n# 背景\n\n本文。\n\n# 方針\n\n方針の本文。\n\n# 日程\n\n日程の本文。\n' > plan.md
run new plan.md --carry s-plan.md --out s-plan2.md
expect_rc 0 "carry/md: new after heading insert"
expect_not "warning:" "carry/md: no warning"
grep -A6 '## 方針 <!-- loc: H3 -->' s-plan2.md | grep -qF -- "- [ ] H3-1: 方針の根拠を足す" && ok || ng "carry/md: 方針 comment moved H2 -> H3" "$(cat s-plan2.md)"
grep -A6 '## 日程 <!-- loc: H4 -->' s-plan2.md | grep -qF -- "- [ ] H4-1: 日程を表に" && ok || ng "carry/md: 日程 comment moved H3 -> H4" "$(cat s-plan2.md)"
grep -A6 '## 背景 <!-- loc: H2 -->' s-plan2.md | grep -qF "方針の根拠" && ng "carry/md: comment left at the old number" || ok
run check s-plan2.md; expect_rc 0 "carry/md: clean"

# ---- carry: unsure cases are said out loud -------------------------------------------------
# title renamed -> number fallback with a warning
printf '# 背景\n\n本文。\n\n# 基本方針\n\n方針の本文。\n\n# 日程\n\n日程の本文。\n' > plan.md
run new plan.md --carry s-plan.md --out s-plan3.md
expect_has 'warning: carry: H2 "方針": no place has that title now; kept by number at H2 "基本方針"' "carry: renamed title falls back to the number, warned"
grep -A6 '## 基本方針 <!-- loc: H2 -->' s-plan3.md | grep -qF -- "- [ ] H2-1: 方針の根拠を足す" && ok || ng "carry: number fallback placed it" "$(cat s-plan3.md)"
# the same title twice -> ambiguous, warned
printf '# 背景\n\n本文。\n\n# 日程\n\n一案。\n\n# 方針\n\n方針の本文。\n\n# 日程\n\n二案。\n' > plan.md
run new plan.md --carry s-plan.md --out s-plan4.md
expect_has 'warning: carry: H3 "日程": the title matches 2 places (H2, H4); sent to the global section' "carry: duplicate title warned"
expect_fhas s-plan4.md "（前回 H3-1） 日程を表に" "carry: ambiguous one goes to global, not to the number"
expect_fhas s-plan4.md "H3-1: 方針の根拠を足す" "carry: unique title still matched"

# ---- where --------------------------------------------------------------------------------
run where s-r2.md --url-template 'https://{addr}:3000/?file={relpath}'
expect_rc 0 "where"
expect_has "- host: $(hostname)" "where: host"
expect_has "- sheet: $WORK/s-r2.md" "where: absolute sheet path"
expect_has "fude-cli here $WORK/s-r2.md" "where: open command"
expect_has "?file=s-r2.md" "where: url template"
run where s-r2.md --url-template 'https://x/?token={token}'
expect_rc 2 "where: refuses a token in the template"
run where s-pptx.md
expect_has "changed after the sheet" "where: stale flag"

# ---- moved artifacts (another machine / claude.ai re-upload) ------------------------------
mkdir -p moved/elsewhere
cp deck.pptx moved/deck.pptx
run new moved/deck.pptx --out moved/s-mv.md; expect_rc 0 "moved: new"
mv moved/deck.pptx moved/elsewhere/deck.pptx
run check moved/s-mv.md; expect_rc 1 "moved: recorded path gone, nothing beside the sheet -> missing"
expect_has "artifact missing" "moved: missing reported"
run check moved/s-mv.md --artifact-dir moved/elsewhere; expect_rc 0 "moved: --artifact-dir finds it by name, same hash"
expect_has "artifact moved, same content" "moved: note says where it was found"
REVIEW_SHEET_ARTIFACT_DIR=moved/elsewhere run check moved/s-mv.md; expect_rc 0 "moved: env var works like --artifact-dir"
cp moved/elsewhere/deck.pptx moved/deck-copy.pptx; mv moved/elsewhere/deck.pptx moved/deck.pptx
mkdir -p relocated && cp moved/s-mv.md moved/deck.pptx relocated/ && rm -rf moved
run check relocated/s-mv.md; expect_rc 0 "moved: sheet and artifact moved together (beside the sheet)"
run ingest relocated/s-mv.md --no-write; expect_not "stale:" "moved: ingest does not call a moved artifact stale"
run where relocated/s-mv.md; expect_has "moved from" "moved: where shows the original path"
cp notes.md relocated/deck.pptx
run check relocated/s-mv.md; expect_rc 1 "moved: same name, different content -> changed"
expect_has "stale sheet" "moved: a different file under the same name is stale"

echo "passed $PASS, failed $FAIL"
[ "$FAIL" -eq 0 ]
