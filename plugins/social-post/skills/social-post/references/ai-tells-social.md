# AI Tells in Social Posts

The general de-AI work belongs to `ai-tell-reducer` (it covers rhythm, hedging, inflated
diction, em-dash and tricolon overuse, in both Japanese and English, and it explicitly
supports the social register). This file covers only what is specific to a social post —
the tells that a reader of LinkedIn spots in one second — and how to hand off.

## The one-second tells

| Tell | 具体例 | 直し方 |
|---|---|---|
| 歓喜の定型開幕 | "Thrilled to announce", "Excited to share", "Proud to be part of", 「このたび〜する運びとなりました」「ご報告できることを大変嬉しく思います」 | ニュースそのものを1行目に。感情は3行目以降に、自分の言葉で |
| 絵文字の箇条書き | 🚀 スピード / ✅ 品質 / 💡 学び | 通常の箇条書きか散文に。絵文字は文中に0〜2個まで |
| 絵文字の飾り枠 | 見出しの前後を✨や🔥で挟む | 削除。強調は語順と具体でつける |
| broetry | 1文ごとに空行。<br>短い行。<br>それが続く。 | 段落に戻す。改行は意味の切れ目だけ |
| 三点セット癖 | 「速く、安く、確実に」を3回繰り返す構成 | 1つに絞る。3つ並べるのは本当に3つあるときだけ |
| 教訓オチ | 「この経験から学んだのは、結局は人だということです」 | 具体的な学び1つに置換。抽象的な人生訓で締めない |
| engagement bait | 「同意する人は👍」「1と答えて」「最後まで読んだ人だけがわかる」 | 本当に聞きたい問いを1つ、または問いなしで終える |
| 中身のない参加報告 | 「参加してきました！学びが多かったです！」 | 持ち帰った具体を1つ、読者に使える形で |
| 直訳の英語（またはその逆） | 日本語の構文のまま英単語に置換 | 言語ごとに書き直す（`voice-and-tone.md`） |
| 誰でも書ける一般論 | 「AIは業務を変えます」 | 自分が見た事実に置換。固有名詞と数字を入れる |
| 過剰なハッシュタグ | #innovation #AI #future #leadership #growth ... | 3〜5個 |
| 全社名・全員へのタグ付け | 関係の薄い企業や有名人を@する | 実際に関係した人だけ |

## 絵文字の方針

- **本人の既定（SKILL.md）: 0個。** goal.json のゲートでも NG になる。
- 個人名義（既定を使わないとき）: 0〜2個。位置は文中か文末。意味を持つ場合のみ（🇯🇵で開催国を示す、など）。
- 会社名義: 0〜1個。原則なし。
- **行頭・箇条書きの記号としては使わない**（最も強いAIシグナル）。
- 絵文字を消したら意味が変わらないなら、それは装飾なので消す。

## 「AIらしくない」＝「雑」ではない

誤字、崩した文体、過剰な口語は人間らしさの代替にならない。読者が反応するのは
**具体・視点・一貫した声**であって、体裁の崩しではない。検出器を回避する目的の加工
（不可視文字、意図的な誤字）は行わない。目的は「人が読んで良い投稿」であって「判定回避」ではない。

## 事実で人間味を作らない

AIらしさを消すために**エピソードや数字を作らない**。「現場で3年見てきた」「20社で試した」を
根拠なく足すのは、AIらしさより重い問題（虚偽）になる。素材にない具体が必要なら、
ユーザーに聞く。これは `ai-tell-reducer` の禁止事項と同じ線。

## ハンドオフ

1. 案A・案Bを書いた時点で、`ai-tell-reducer` に **social register** を指定して渡す。
2. 返ってきた文面を、本ファイルの表で再点検する（`ai-tell-reducer` は汎用なので、
   絵文字の箇条書きやハッシュタグの本数までは見ない）。
3. 事実・数値・固有名詞が変わっていないことを確認する。
4. 併記の場合は、両言語それぞれに対して 1〜3 を行う。

## ゲートが見る定型句（scripts/check_post.py の TELLS と同じ表）

**ここに足すときは、実際に出た例からだけ足す。** 言い換えで逃げない。型ごと直す。

### 英語

| 型 | 例 | 直し方 |
|---|---|---|
| 感情の開幕 | Thrilled to / Excited to share / Humbled / Honored to | 何があったかを1行目に書く |
| 誇張語 | game-changer, delve, unlock, supercharge, tapestry, journey, embark | 具体的な動詞に（ran, shipped, measured） |
| 時代の枕詞 | In today's fast-paced / ever-evolving landscape | 消す |
| 否定からの対比 | It's not just X, it's Y / isn't just | Y だけを言い切る |
| 煽り | Let that sink in / Here's the thing / The best part? / Spoiler: | 消す |
| engagement bait | Thoughts? / Agree? / Comment below / Follow me for | 本当に聞きたい問いを1つ、または何も置かない |
| まとめ感謝 | Huge shoutout / couldn't have done it without | Thank you to X for Y |

### 日本語

| 型 | 例 | 直し方 |
|---|---|---|
| 感想の定型 | 学びの多い / 刺激的な / 有意義な時間 / 大変勉強になりました | 何を持ち帰ったかを1つ書く |
| 高揚 | ワクワク / 胸が熱く / 感無量 / 最高の | 消すか、具体に置き換える |
| 過剰な謙譲 | 大変光栄 / 身の引き締まる / させていただきました（連続） | 「〜しました」で足りる |
| 推量の締め | ではないでしょうか / と言えるでしょう / 過言ではありません | 言い切るか、自分の見解と明示する |
| 対比の型 | 単なる〜ではなく / 〜だけではありません | 後半だけを言う |
| ブログの締め | いかがでしたか / コメントで教えて | 消す |

### 体裁

- 絵文字（0個）、感嘆符（0個）、ダッシュ（言語ごと1個まで）
- 1文1行の連打（6行以上でその割合が6割超）
- 箇条書きと太字。LinkedIn 本文では段落で書く
- 三つ並べ（A, B, and C）の連発。ゲートは見ないのでai-tell-reducer と別コンテキストの読み手で拾う
