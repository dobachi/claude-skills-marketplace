#!/bin/bash
# win.sh のテスト。Windows には触れない（WIN_DOWNLOADS を一時フォルダに向け、WIN_DRY_RUN=1）。
# 三方向: 正常 → 0 / 対象が無い → 1 / 前提が欠ける・引数エラー → 2
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
WIN="$HERE/../scripts/win.sh"
FX="$HERE/fixtures"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
export WIN_DOWNLOADS="$WORK/Downloads" WIN_DRY_RUN=1
mkdir -p "$WIN_DOWNLOADS" "$WORK/back"
pass=0; fail=0
ok()  { pass=$((pass+1)); }
ng()  { fail=$((fail+1)); echo "FAIL: $*"; }
rc_is() { local want="$1"; shift; "$@" >"$WORK/out" 2>"$WORK/err"; local got=$?; [ "$got" = "$want" ] && ok || ng "rc=$got want=$want: $*  $(cat "$WORK/err")"; }

J="$FX/見積 a&b's.txt"

# --- 正常 → 0
rc_is 0 "$WIN" put "$J" "$FX/report.v2.final.txt" "$FX/folder"
[ -f "$WIN_DOWNLOADS/見積 a&b's.txt" ] && ok || ng "特殊文字の名前がコピーされていない"
[ -f "$WIN_DOWNLOADS/folder/inner.txt" ] && ok || ng "フォルダがコピーされていない"
# 上書きしない: 二度目は (1)、拡張子は最後のドットで分ける
echo original > "$WIN_DOWNLOADS/report.v2.final.txt"
rc_is 0 "$WIN" put "$FX/report.v2.final.txt"
[ "$(cat "$WIN_DOWNLOADS/report.v2.final.txt")" = original ] && ok || ng "既存ファイルを上書きした"
[ -f "$WIN_DOWNLOADS/report.v2.final (1).txt" ] && ok || ng "衝突時の名前が 'report.v2.final (1).txt' でない: $(ls "$WIN_DOWNLOADS")"
rc_is 0 "$WIN" put "$FX/report.v2.final.txt"
[ -f "$WIN_DOWNLOADS/report.v2.final (2).txt" ] && ok || ng "二度目の衝突が (2) にならない"
# open: PowerShell の単引用符は二重にして渡す
rc_is 0 "$WIN" open "$J"
grep -q "a&b''s.txt'" "$WORK/out" && ok || ng "単引用符がエスケープされていない: $(cat "$WORK/out")"
rc_is 0 "$WIN" open "https://example.com/?a=1&b=2"
grep -q "Start-Process 'https://example.com/?a=1&b=2'" "$WORK/out" && ok || ng "URL が Start-Process で開かれない"
rc_is 0 "$WIN" open --copy "$FX/report.v2.final.txt"
[ -f "$WIN_DOWNLOADS/report.v2.final (3).txt" ] && grep -q DRY-RUN "$WORK/out" && ok || ng "open --copy がコピーしてから開いていない"
rc_is 0 "$WIN" put --reveal "$J"
grep -q "/select," "$WORK/out" && ok || ng "put --reveal がファイルを選択して表示しない"
# ls / get
touch -d '2001-01-01' "$WIN_DOWNLOADS/old.txt"; touch "$WIN_DOWNLOADS/new.pdf" "$WIN_DOWNLOADS/half.crdownload"
rc_is 0 "$WIN" ls 50
grep -q half.crdownload "$WORK/out" && ng "ダウンロード途中のファイルが ls に出た" || ok
rc_is 0 "$WIN" get --latest --dest "$WORK/back"
[ -f "$WORK/back/new.pdf" ] && ok || ng "get --latest が最新を持ってこない: $(ls "$WORK/back")"
rc_is 0 "$WIN" get old.txt --dest "$WORK/back"
[ -f "$WORK/back/old.txt" ] && ok || ng "get NAME が持ってこない"
rc_is 0 "$WIN" where

# --- 対象が無い → 1
rc_is 1 "$WIN" put "$FX/no-such-file.txt"
rc_is 1 "$WIN" put "$FX/report.v2.final.txt" "$FX/no-such-file.txt"   # 一部失敗も 1
rc_is 1 "$WIN" open "$FX/no-such-file.txt"
rc_is 1 "$WIN" get no-such-download.zip --dest "$WORK/back"

# --- 前提が欠ける・引数エラー → 2
WIN_DOWNLOADS="$WORK/missing" rc_is 2 "$WIN" put "$J"
WIN_DOWNLOADS="$WORK/missing" rc_is 2 "$WIN" ls
rc_is 2 "$WIN"
rc_is 2 "$WIN" frobnicate
rc_is 2 "$WIN" put
rc_is 2 "$WIN" get --dest "$WORK/back"
rc_is 2 "$WIN" put --to "$WORK/missing" "$J"

echo "pass=$pass fail=$fail"
[ $fail = 0 ]
