#!/bin/bash
# 3方向: 正常=0 / 欠陥注入=1 / 前提なし=2。期待と違えば exit 1。
cd "$(dirname "$0")" || exit 2
C="python3 ../scripts/check_post.py"; F=fixtures; fail=0
t() { exp=$1; shift; $C "$@" >/dev/null 2>&1; got=$?
      if [ "$got" = "$exp" ]; then echo "ok   $exp $*"; else echo "FAIL want=$exp got=$got $*"; fail=1; fi; }
t 0 $F/clean.txt $F/goal.json
t 0 $F/clean-dashes.txt $F/goal.json
t 0 $F/ja-only.txt $F/goal-ja.json
for f in emoji order missing-point too-long tells no-thanks event-overdone broetry hashtags; do
  t 1 $F/ng-$f.txt $F/goal.json
done
t 1 $F/ja-only.txt $F/goal.json            # 英語ブロックが無い
t 2 $F/clean.txt $F/no-such-goal.json
t 2 $F/clean.txt $F/goal.json --expect-goal-hash deadbeef
t 0 $F/clean.txt $F/goal.json --expect-goal-hash "$(sha256sum $F/goal.json | cut -d' ' -f1)"
exit $fail
