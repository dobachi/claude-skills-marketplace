#!/usr/bin/env python3
"""check_post.py — LinkedIn 投稿のゲート。ループの停止条件をこの終了コードに落とす。

使い方:
    python3 check_post.py post.txt goal.json [--expect-goal-hash SHA256]

終了コード: 0=OK / 1=NG / 2=前提エラー（ファイルが無い・goal.json が壊れている・
            ゴールが確定時から書き換えられている）

見るもの（どれも機械で決まる）:
  - 絵文字が1つも無い
  - 言語ブロックが goal の順序どおりに並んでいる（例: en → ja）
  - 言語ごとの長さが [min, max] に収まり、全体が LinkedIn の上限 3,000 字以内
  - 自分のポイント（points）が、各言語ブロックに1回以上出てくる
  - 敬意を向ける相手（acknowledge）が、各言語ブロックに出てくる
  - イベント名が出てくる / イベントについての調べ物（event.context）は控えめ（上限あり）
  - AIらしさの定型句・engagement bait が無い（references/ai-tells-social.md と同じ表）
  - 感嘆符・ダッシュ・ハッシュタグの数、1文1行の連打（broetry）

見ないもの（保証しないこと）:
  - 書かれた事実が正しいか。調べ物の出典は research.md に残し、人が確かめる
  - 論理の流れ、読みやすさ、敬意が「本心に読めるか」。別コンテキストの読み手に回す
  - キーワードが入っていても、ポイントが伝わっているとは限らない
"""
import hashlib
import json
import re
import sys
import unicodedata

LINKEDIN_LIMIT = 3000

# 絵文字: 代表的な範囲 + 異体字セレクタ。記号類（→ など）は対象外。
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF"
    "\U00002B50\U00002B55\U0000231A\U0000231B\U000023E9-\U000023FA️‍]"
)

SEPARATOR_RE = re.compile(r"^\s*(?:[-—―ー_=*]{3,}|[—―]+)\s*$")
MARKER_RE = re.compile(r"^\s*[（(]\s*(?:English below|日本語は(?:下に|以下)|Japanese below|英語は下に)\s*[)）]\s*$", re.I)
HASHTAG_RE = re.compile(r"(?:^|\s)#[\w぀-ヿ一-鿿]+")

# 定型句。小文字化した本文に部分一致させる。ここを増やすときは実際に出た例からだけ足す。
TELLS = {
    "en": [
        "thrilled to", "excited to share", "excited to announce", "i'm excited",
        "i am excited", "humbled", "honored to", "delighted to", "proud to announce",
        "delve", "game-changer", "game changer", "in today's", "fast-paced",
        "ever-evolving", "ever-changing", "landscape of", "testament to",
        "let that sink in", "here's the thing", "the best part?", "spoiler:",
        "unlock", "supercharge", "journey", "tapestry", "embark",
        "a huge shoutout", "huge thanks to everyone", "couldn't have done it without",
        "what do you think? let me know", "agree?", "thoughts?", "comment below",
        "drop a comment", "like and share", "follow me for",
        "not just", "it's not about", "isn't just",
    ],
    "ja": [
        "いかがでしたか", "いかがでしたでしょうか", "ワクワク", "わくわく", "胸が熱く",
        "感無量", "大変光栄", "非常に光栄", "身の引き締まる", "学びの多い",
        "学びが多かった", "大変勉強になりました", "非常に勉強になりました",
        "刺激的な", "有意義な時間", "素晴らしい時間", "最高の",
        "皆さんはどう思いますか", "コメントで教えて", "いいねお願いします",
        "ではないでしょうか", "と言えるでしょう", "と言っても過言ではありません",
        "単なる", "だけではありません", "鍵となる", "重要な一歩",
    ],
}


def die(msg):
    print("check_post: " + msg, file=sys.stderr)
    sys.exit(2)


def lang_of(text):
    ja = len(re.findall(r"[぀-ヿ一-鿿]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if ja == 0 and latin == 0:
        return None
    return "ja" if ja * 3 >= latin else "en"


def split_blocks(lines):
    """区切り線で分け、ハッシュタグだけの行・言語マーカー行は外す。"""
    blocks, cur = [], []
    for i, line in enumerate(lines, 1):
        if SEPARATOR_RE.match(line):
            blocks.append(cur)
            cur = []
            continue
        cur.append((i, line))
    blocks.append(cur)
    out = []
    for b in blocks:
        body = [(i, l) for i, l in b
                if not MARKER_RE.match(l) and not re.fullmatch(r"\s*(#\S+\s*)+", l)]
        text = "\n".join(l for _, l in body).strip()
        if not text:
            continue
        out.append({"lang": lang_of(text), "lines": body, "text": text})
    return out


def measure(text, lang):
    return len(re.sub(r"\s+", "", text)) if lang == "ja" else len(text)


def any_hit(text, words):
    low = text.lower()
    return any(w.lower() in low for w in words)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    expect = None
    if "--expect-goal-hash" in argv:
        k = argv.index("--expect-goal-hash")
        if k + 1 >= len(argv):
            die("--expect-goal-hash に値がない")
        expect = argv[k + 1]
        args = [a for a in args if a != expect]
    if len(args) != 2:
        die("usage: check_post.py post.txt goal.json [--expect-goal-hash SHA256]")
    post_path, goal_path = args
    try:
        raw_goal = open(goal_path, "rb").read()
        goal = json.loads(raw_goal.decode("utf-8"))
        post = open(post_path, encoding="utf-8").read()
    except FileNotFoundError as e:
        die("ファイルが無い: %s" % e.filename)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        die("goal.json が読めない: %s" % e)

    goal_hash = hashlib.sha256(raw_goal).hexdigest()
    if expect and expect != goal_hash:
        die("goal.json が確定時から変わっている（%s… ≠ %s…）。ゴールの変更はユーザーの承認を取ってから"
            % (goal_hash[:12], expect[:12]))

    order = goal.get("languages")
    if not isinstance(order, list) or not order or not set(order) <= {"en", "ja"}:
        die('goal.json の "languages" は ["en","ja"] / ["ja","en"] / ["en"] / ["ja"] のいずれか')

    ng, notes = [], []
    lines = post.splitlines()
    blocks = split_blocks(lines)

    # 1. 絵文字
    for i, line in enumerate(lines, 1):
        m = EMOJI_RE.search(line)
        if m:
            ng.append("L%d 絵文字がある: %r" % (i, m.group(0)))

    # 2. 言語の順序
    got = [b["lang"] for b in blocks]
    if got != order:
        ng.append("言語ブロックの並びが %s（ゴールは %s）。区切り線（———）で言語を分けているか" % (got, order))
    by_lang = {b["lang"]: b for b in blocks if b["lang"] in order}

    # 3. 長さ
    total = len(post.strip())
    if total > LINKEDIN_LIMIT:
        ng.append("全体 %d 字が LinkedIn の上限 %d を超える" % (total, LINKEDIN_LIMIT))
    lengths = goal.get("length", {})
    for lang, b in by_lang.items():
        n = measure(b["text"], lang)
        lo, hi = lengths.get(lang, [0, 10 ** 9])
        unit = "字（空白除く）" if lang == "ja" else "chars"
        notes.append("%s: %d %s（目標 %d〜%d）" % (lang, n, unit, lo, hi))
        if n > hi:
            ng.append("%s が長い: %d > %d。論理の骨格を残して削る" % (lang, n, hi))
        if n < lo:
            ng.append("%s が短すぎる: %d < %d（削って満たしていないか）" % (lang, n, lo))

    # 4. ポイント・敬意・イベント
    for lang, b in by_lang.items():
        for p in goal.get("points", []):
            if not any_hit(b["text"], p.get(lang, [])):
                ng.append("%s にポイント %s（%s）が無い" % (lang, p.get("id", "?"), p.get("label", "")))
        for a in goal.get("acknowledge", []):
            if not any_hit(b["text"], a.get(lang, [])):
                ng.append("%s に %s への言及が無い" % (lang, a.get("who", "?")))
        ev = goal.get("event")
        if ev:
            if not any_hit(b["text"], ev.get("name", {}).get(lang, [])):
                ng.append("%s にイベント名が無い" % lang)
            ctx = ev.get("context", {})
            words = ctx.get(lang, [])
            hits = sum(b["text"].lower().count(w.lower()) for w in words)
            lo, hi = ctx.get("min", 1), ctx.get("max", 2)
            if words and hits < lo:
                ng.append("%s にイベント自体についての言及が無い（調べた内容から1つ）" % lang)
            if words and hits > hi:
                ng.append("%s でイベント紹介が多い: %d > %d（わざとらしくなる）" % (lang, hits, hi))

    # 5. 定型句・記号・体裁
    style = goal.get("style", {})
    for lang, b in by_lang.items():
        low = b["text"].lower()
        for w in TELLS[lang] + [x.lower() for x in style.get("ban_extra", [])]:
            if w in low:
                ng.append("%s に定型句: %r" % (lang, w))
        excl = b["text"].count("!") + b["text"].count("！")
        if excl > style.get("max_exclamations", 0):
            ng.append("%s に感嘆符が %d 個" % (lang, excl))
        dash = b["text"].count("—") + b["text"].count("――")
        if dash > style.get("max_dashes", 1):
            ng.append("%s にダッシュが %d 個（上限 %d）" % (lang, dash, style.get("max_dashes", 1)))
        if lang == "ja":
            n = b["text"].count("させていただ")
            if n > 1:
                ng.append("ja に「させていただ」が %d 回" % n)
        body = [l for _, l in b["lines"] if l.strip()]
        if len(body) >= 6:
            short = sum(1 for l in body if len(l.strip()) <= (40 if lang == "ja" else 90)
                        and re.search(r"[。.!?！？]$", l.strip()))
            if short / len(body) > 0.6:
                ng.append("%s が1文1行の連打（broetry）: %d/%d 行。段落にまとめる" % (lang, short, len(body)))

    tags = HASHTAG_RE.findall(post)
    if len(tags) > style.get("max_hashtags", 5):
        ng.append("ハッシュタグが %d 個（上限 %d）" % (len(tags), style.get("max_hashtags", 5)))

    print("goal sha256: %s" % goal_hash)
    for n in notes:
        print("  " + n)
    if ng:
        print("NG %d 件" % len(ng))
        for x in ng:
            print("  - " + x)
    else:
        print("OK")
    print("保証しないこと: 事実の正しさ / 論理の流れ / 敬意が本心に読めるか / ポイントが伝わるか")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
