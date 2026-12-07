# 論理の骨格から削る

長さの上限は、削るための道具である。上から順に削ると、最後に置いた感謝と締めが消える。
**骨格を先に出し、役割で削る。**

## 手順

1. `draft-0.txt` の各文の頭に役割を付ける

   ```
   [主張] I spoke at ... about why data spaces stall.
   [根拠] In our projects the standards were rarely the problem.
   [根拠] Operations were: who rotates the keys, ...
   [イベント] It was the third edition, ...
   [P2] We published a reference implementation ...
   [―] It was a great experience overall.          ← 役割なし
   [感謝] Thank you to the organizers for ...
   ```

2. 役割の無い文（`[―]`）を落とす。感想・前置き・まとめ直しがここに入る
3. 同じ役割が2文以上あれば、1文に合わせる。具体のほうを残す
4. 主張と各ポイントの間に「だから / なぜなら / その結果」が言えるか確かめる。
   言えない段落は順序が違うか、要らない
5. それでも長ければ、根拠の具体を2つから1つに減らす。**ポイントと感謝は減らさない**
6. 削った文を一覧に残す

## 削ってはいけないもの

- 冒頭の主張（"See more" より前に来る部分）
- goal.json の points と acknowledge に当たる文
- 数字・固有名詞・場面（具体が消えると AI 臭が増える）

## よく削れるもの

- 「〜について話しました。その内容は〜です」の前置き
- 最終段落の言い換えまとめ（"In short," / 「つまり」）
- 「とても」「本当に」「非常に」
- イベントの説明が2文目に入っているとき、その2文目
