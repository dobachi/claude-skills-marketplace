#!/usr/bin/env python3
"""書き換えの前後を比べ、見直す場所を一覧する。

意味が保たれたことを証明するものではない。機械で拾える変化だけを出すので、
残りは references/rewriting.md の「原文との照合（6点）」に沿って読んで確かめる。

使い方:
  rewrite_check.py BEFORE AFTER

出すもの:
  消えた・加わった   数値、英字の名前
  減った・増えた     留保と限定の語（約、見込、のみ、以上 など）
  戻った型           書き換え後に件数が増えた、辞書の候補語
  残っている候補     原文から引き続き当たる候補語。残すと決めたものか
  残った組み立て     書き換え後にも当たる組み立ての型（dict_scan.py --structure）
  短文の連続         書き換えで短い文の割合が増えたとき

終了コード: 0=見直す場所なし / 1=あり / 2=引数・読み取り・辞書のエラー
"""
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dict_scan as ds  # noqa: E402

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:%|パーセント|[万億兆千]?(?:円|件|人|社|本|回|倍|年|か月|ヶ月|カ月|月|週|日|時間|分|秒|名|台|点|割|つ|頁|ページ)|[万億兆])?")
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_.+/][A-Za-z0-9]+)*")
# 留保・限定。落ちると主張の強さや範囲が変わる語
QUAL_RE = re.compile(
    r"可能性|見込|見通し|推定|推測|試算|予定|おそらく|と考えられ|とみられ|とされ|と言われ|といわれ"
    r"|約(?=\d)|(?<=[\d年月日件人社円%])(?:程度|ほど|前後)|以上(?!を踏まえ|の(?:こと|よう|とおり))|以下(?!の(?:よう|とおり|通り))|以内|未満|超|のみ|だけ|に限|を除|場合|少なくとも"
    r"|主に|主要|一部|原則|現時点|ものの|ない限り")
NUMBERING_RE = re.compile(r"^\s*(?:\d+(?:\.\d+)*[.)]?\s+)")
SHORT = 15


def body(text):
    """(行番号, 文字列)。見出し・箇条書きの番号は数値として数えない。"""
    for lineno, _kind, target, _raw in ds.prose_lines(text):
        yield lineno, NUMBERING_RE.sub("", unicodedata.normalize("NFKC", target))


def tokens(text, rx):
    c, where = Counter(), {}
    for lineno, line in body(text):
        for m in rx.finditer(line):
            tok = re.sub(r"[\s,]", "", m.group())
            c[tok] += 1
            where.setdefault(tok, lineno)
    return c, where


def short_ratio(text):
    joined = "\n".join(l for _, l in body(text) if not ds.ITEM_RE.match(l) and "|" not in l)
    sents = [s.strip() for s in ds.SENT_RE.findall(joined)]
    return (sum(len(s) <= SHORT for s in sents) / len(sents) if sents else 0.0), len(sents)


def main():
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if len(args) != 2:
        ds.die("rewrite_check.py BEFORE AFTER の形で指定する")
    before, after = (ds.read_text(a) for a in args)
    for path, text in zip(args, (before, after)):
        if not text.strip():
            ds.die(f"{path}: 中身が無い")
    n = 0

    def say(title, lines):
        nonlocal n
        if lines:
            print(f"\n{title}")
            for line in lines:
                print(f"  {line}")
            n += len(lines)

    for label, rx in (("数値", NUM_RE), ("英字の名前", LATIN_RE)):
        b, bw = tokens(before, rx)
        a, aw = tokens(after, rx)
        say(f"消えた{label}（原文の行）", [f"{bw[t]}: {t}" for t in b if t not in a])
        say(f"加わった{label}（書き換え後の行）。原文に根拠があるか", [f"{aw[t]}: {t}" for t in a if t not in b])

    b, _ = tokens(before, QUAL_RE)
    a, _ = tokens(after, QUAL_RE)
    say("留保・限定の語の増減。主張の強さと範囲が変わっていないか",
        [f"{t}: {b[t]} → {a[t]}" for t in sorted(set(b) | set(a)) if b[t] != a[t]])

    try:
        _cats, entries = ds.load_dicts([ds.DICT_DIR / "ja.ini"])
    except ds.DictError as e:
        ds.die(str(e))
    hb = Counter(h["id"] for h in ds.scan(args[0], entries, []))
    new = [h for h in ds.scan(args[1], entries, []) if h["id"] in entries]
    ha = Counter(h["id"] for h in new)
    say("戻った型。語を替えず、文を組み直す（rewriting.md 2 の手順6）",
        [f"{h['line']}: {h['category']}/{h['id']}「{h['match']}」 {hb[h['id']]} → {ha[h['id']]}  "
         f"{ds.clip(h['context'], 60)}" for h in new if ha[h["id"]] > hb[h["id"]]])
    say("残っている候補。読んで残すと決めたものか",
        [f"{h['line']}: {h['category']}/{h['id']}「{h['match']}」  {ds.clip(h['context'], 60)}"
         for h in new if ha[h["id"]] <= hb[h["id"]]])
    say("残った組み立て。残す理由があるか（手順・点検項目・仕様なら残してよい）",
        [f"{ln}: {kind}  {msg}" for ln, kind, msg in ds.structure(after)])

    rb, nb = short_ratio(before)
    ra, na = short_ratio(after)
    if nb >= 5 and na >= 5 and ra - rb >= 0.15:
        say("短文の連続", [f"{SHORT}字以下の文: {rb:.0%} → {ra:.0%}。関係のある文どうしをつなぐ"])

    print(f"\n見直す場所 {n} 件（0件でも、意味が保たれたことの証明にはならない）")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
