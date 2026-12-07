---
name: linkedin-post
description: "Writes the user's own LinkedIn posts — event talks, event attendance, articles, releases — in one personal voice, English first and Japanese second by default (order and single-language are selectable). For an event it researches the event itself first and mentions one fitting fact lightly, never as a brochure. It works the user's own points in, proposing candidates when none are given. It thanks the people around the work by role — organizers, speakers, attendees, co-authors — with something specific rather than a generic thank-you. It writes a full draft, reverse-outlines the logic, then cuts to a length budget. The goal is fixed up front as goal.json and a deterministic checker (scripts/check_post.py) gates the loop; no emoji, no AI announcement tells, no engagement bait, no broetry, then a de-AI pass through ai-tell-reducer and a fresh-context read. Use for LinkedIn投稿, 登壇報告, 参加報告, イベントの投稿, 英日併記の投稿. Hands company-account posts and other platforms to social-post, the long event report to debrief-report."
metadata:
  version: 0.1.0
  requires:
    bins: [python3]
---

> **Language:** 対話はユーザーの言語で。投稿本文の言語は goal.json の `languages` に従う。

# linkedin-post

ユーザー本人の名義で出す LinkedIn 投稿を書く。会社アカウント、X や note への展開、
トーンの選び分けは `social-post` の担当。ここは**一人の声で、毎回同じ作法で**書くための型である。

## 既定（聞かれなければこれで書く）

| 項目 | 既定 | 変えられるもの |
|---|---|---|
| 言語 | **英語 → 日本語**の順で1投稿に併記 | 日→英 / 英語のみ / 日本語のみ |
| 絵文字 | **0個**。例外なし | — |
| 長さ | 英語 400〜1,100字、日本語 180〜500字（空白除く） | goal.json の `length` |
| ハッシュタグ | 0〜3個、末尾にまとめる | 上限5 |
| リンク | 本文に入れず、1stコメントに置く | ユーザーが本文を望めば末尾 |
| 一人称 | I / 私。会社を語るときも個人の見解として | — |

言語は2つ目を**訳さず書き直す**。同じ事実、同じポイント、その言語で自然な順序と言い回し。
日本語を英語の直訳調にしない（「〜することができました」「〜を実施しました」の連続）。

## 手順

```
1. 素材を集める   種類・事実・写真/資料・ユーザーのポイント
2. イベントを調べる（イベント時のみ）   research.md に出典つきで残す
3. ポイントを決める   ユーザー指定、または候補を挙げて選んでもらう
4. ゴールを確定する   goal.json を書き、ユーザーに見せて承認 → ハッシュを記録
5. 全文を書く       長さは気にしない。ポイント・敬意・イベントを全部入れる
6. 骨格を出して削る   逆アウトライン → 役割の無い文を落とす
7. ループを回す      check_post.py が 0 を返すまで直す。上限5周
8. AIらしさを落とす  ai-tell-reducer を通し、もう一度ゲートを通す
9. 読み手に回す      ゲートが見ないもの（論理・自然さ・敬意）を別コンテキストで読む
10. 渡す           本文・1stコメント・削った要素・出典・未確認事項
```

### 1. 素材を集める

最初に一度だけ、まとめて聞く。推測で埋めない。

- 種類: 登壇 / 参加 / 記事・論文 / リリース / その他
- 事実: イベント名・日付・場所・登壇タイトル・共同登壇者や共著者の正式表記
- 言語と順序: 既定（英→日）でよいか
- **ポイント**: 伝えたいことが既にあるか。無ければ手順3で候補を出す
- 触れてはいけないこと: 顧客名、未公開の数字、写真に写った人

### 2. イベントを調べる（登壇・参加のとき）

書く前に、イベントそのものを調べる。公式サイト・主催者の告知・過去回のプログラムを
WebSearch / WebFetch で当たり、`research.md` に**事実1行と出典URL**の形で残す。
詳細は [`references/event-research.md`](references/event-research.md)。

本文に使うのは**1つ、多くて2つ**。テーマ・回数・主催の性格・その回の特徴のうち、
自分の話と噛み合うものを選び、**自分の話の文脈の中で**触れる。
イベント紹介の段落を作らない。パンフレットの要約に読めた時点で失敗である。
出典の取れない事実は使わない。取れなかったことは手順10で伝える。

### 3. ポイントを決める

ユーザーが渡したら、それをそのまま使う。言い換えて丸めない。

渡されなければ、素材と調べ物から**候補を3〜5個**出す。各候補に
「一文の言い切り」と「根拠になる具体（数字・場面・やったこと）」を付ける。
一般論（「コミュニティが大事」）は候補にしない。ユーザーが**1〜3個**選ぶ。
選ばれたものだけが goal.json の `points` に入る。

### 4. ゴールを確定する — ループの停止条件

[`assets/goal.example.json`](assets/goal.example.json) を写して埋める。書き方と落とし穴は
[`references/goal-design.md`](references/goal-design.md)。

- `message`: 読み手に残したい一文。ゲートは読まないが、削るときの基準になる
- `points`: 選んだポイントごとに、言語別の**目印語**（その言葉が無ければ伝わっていない語）
- `acknowledge`: 敬意を向ける相手。イベントなら最低でも主催・運営と、参加者か登壇者
- `event`: イベント名と、調べ物から使う事実の目印語（`min`/`max` で控えめに縛る）
- `length` / `style`: 既定のままでよい

**ユーザーに goal.json を見せて承認を取る。** 承認後にハッシュを記録し、ファイルを読み取り専用にする。

```bash
sha256sum goal.json      # 以後のゲートに --expect-goal-hash で渡す
chmod 444 goal.json
```

ループ中にゴールを書き換えて通すのは禁止。変えたいときはユーザーに理由を言って承認を取り直す。

### 5. 全文を書く

長さを気にせず、入れるべきものを全部入れた版を `draft-0.txt` として残す。
構成の既定は次の順だが、型にはめず内容に合わせて入れ替えてよい。

```
[1] 何があったか + 自分の主張（冒頭 ~140字で完結させる。"See more" で切れる）
[2] その根拠になる具体。ここにイベントの事実を1つ、自然に混ぜる
[3] ポイント（1〜3）。自分の言葉で、場面か数字を添えて
[4] 周りへの感謝。役割ごとに、何に感謝しているかを具体で
[5] 締め。次の行動か、問いを1つ。無理に作らない
```

敬意の書き方は [`references/respect.md`](references/respect.md)。
「関係者の皆様ありがとうございました」の一行で済ませない。誰の、何に、を書く。

### 6. 骨格を出して削る

`draft-0.txt` の各段落・各文に役割を1語で付ける（逆アウトライン）。
役割は `主張 / 根拠 / ポイントPn / イベント / 感謝 / 締め` のどれか。
**どれにも当たらない文を落とす。同じ役割が2文あれば1文にする。**
手順は [`references/shortening.md`](references/shortening.md)。

削った要素は捨てずに一覧で残す（手順10でユーザーに見せる。戻したいものがあれば戻す）。

### 7. ループを回す

```bash
python3 scripts/check_post.py post.txt goal.json --expect-goal-hash <記録したハッシュ>
# 0=OK / 1=NG（直す）/ 2=前提エラー（ゴールが変わった・ファイルが無い）→ 止めてユーザーへ
```

NG の行を読んで直し、また回す。**上限5周**。5周で通らなければ、残った NG と
通せない理由（長さとポイント数が両立しない等）をユーザーに出して判断を仰ぐ。

満たし方に注意する。ゲートは目印語の**有無**しか見ない。

- 目印語をねじ込むために不自然な文を作らない。それは手順8・9で落ちる
- 長さを満たすためにポイントや感謝を消さない（消すと別の NG が出る設計になっている）
- 定型句の言い換えで逃げない（「Thrilled」を「Super excited」にしても AI 臭は同じ）。
  一覧と直し方は [`references/ai-tells.md`](references/ai-tells.md)

### 8. AIらしさを落とす — ai-tell-reducer を使う

ゲートの定型句リストは最小限で、文のリズム・抽象語・型どおりの段落構成は見ない。
そこは同じマーケットプレイスの **`ai-tell-reducer`** に任せる。

- 入っていれば Skill ツールで呼ぶ。渡すのは本文と次の条件:
  register は SNS 投稿（個人・ビジネスカジュアル）、**事実・固有名詞・数字・goal.json の目印語を変えない**、
  英日は別々に処理する（片方の直し方をもう片方に持ち込まない）
- 入っていなければ [`references/ai-tells.md`](references/ai-tells.md) の表で自分で直す
- 戻ってきた本文で**手順7のゲートをもう一度通す**。言い換えで目印語が消えたり、
  長さが変わったりするため。ゲートが落ちたら、目印語を戻す方向で直す（ゴールは変えない）

ai-tell-reducer は「消す・言い換える」側の道具で、具体を足すことはしない。
具体が足りないと言われたら、作らずにユーザーに聞く。

### 9. 読み手に回す

ゲートの出力の最後の行「保証しないこと」が、ここで見る範囲である。
可能なら**別コンテキスト**（サブエージェント等。本文と goal.json の `message` だけを渡す）に読ませ、次を問う。

1. 冒頭140字だけで、何の投稿で何を言いたいかわかるか
2. 論理が一本につながっているか。段落の順序に理由があるか
3. 感謝が定型に読めないか。誰に何を、が具体か
4. イベントへの言及が浮いていないか（紹介文に読めないか）
5. 英日それぞれが、その言語の書き手が書いたように読めるか
6. AIが書いたと感じる箇所はどこか

指摘で直したら手順7のゲートをもう一度通す。読み手の指摘とゲートが衝突したら、ユーザーに出す。

### 10. 渡す

1. **投稿本文**（そのまま貼れる形。コードブロックに入れる）
2. **1stコメント**（リンクと一行の補足）
3. 文字数: 言語ごと、全体、冒頭で切れる位置
4. **削った要素**の一覧（手順6）
5. イベントについて使った事実とその**出典**、使わなかったが面白かった事実1〜2個
6. 未確認事項: 正式表記、人名、数字、タグ付けの同意
7. ゲートの最終出力（OK と「保証しないこと」）

## 文体の規律

- 絵文字ゼロ。記号で代用もしない（→ や ★ を行頭に並べない）
- 1文1行の連打（broetry）をしない。段落で書く
- 太字・見出し・箇条書きを本文に使わない（LinkedIn では装飾が AI 臭の筆頭）
- 感嘆符は使わない。熱量は具体で出す
- 「Thrilled / Excited / Humbled」「学びの多い」「刺激的な」で始めも締めもしない
- engagement bait（「同意する人は」「Thoughts?」）を置かない
- 自慢を控えめに見せる定型（「大したことではないですが」）も使わない
- 文の長さを揃えない。短い文と長い文を混ぜる

## やらないこと

- 会社アカウントの投稿、X / Facebook / note 向けの変換 → `social-post`
- イベントの長い報告書 → `debrief-report`
- 汎用の AI 臭除去そのもの → `ai-tell-reducer`（手順8で呼ぶ。このスキルはゲート用の最小限だけ持つ）
- 投稿そのもの。LinkedIn への送信はユーザーが行う
