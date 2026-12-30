#!/usr/bin/env python3
"""Tests for scripts/comment_marks.py: a mark lands in its item and changes nothing else on the page."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "scripts", "comment_marks.py")
CID = "0123456789"
DOC = """---
title: 前書きの題
---

## 見出しの文

段落の一行目
段落の二行目。

- 箇条の一
  - 入れ子の箇条
- [ ] 未了の作業
1. 番号つき

> 引用の文

| 列 | 値 |
|----|----|
| 行の名前 | 1 |

直前の文。

```python
print("コードの中")
```

$$
x = 数式の中
$$

![図の説明](x.png)

<div>生の要素</div>

同じ文。

同じ文。
"""


class Marks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src = os.path.join(self.tmp, "a.md")
        self.write(DOC)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, t):
        with open(self.src, "w", encoding="utf-8", newline="") as f:
            f.write(t)

    def read(self):
        with open(self.src, encoding="utf-8", newline="") as f:
            return f.read()

    def run_(self, *a):
        return subprocess.run([sys.executable, TOOL, *a], capture_output=True, text=True)

    def add(self, at, cid=CID):
        return self.run_("add", self.src, cid, "--at", at)

    def test_mark_goes_where_the_line_takes_it(self):
        m = '<span id="rv-%s"></span>' % CID
        for at, want in (("見出しの文", "## %s見出しの文"), ("段落の二行目", "%s段落の二行目。"), ("箇条の一", "- %s箇条の一"),
                         ("入れ子の箇条", "  - %s入れ子の箇条"), ("未了の作業", "- [ ] %s未了の作業"), ("番号つき", "1. %s番号つき"),
                         ("引用の文", "> %s引用の文"), ("行の名前", "| %s行の名前 | 1 |"), ("コードの中", "%s\n\n```python"),
                         ("数式の中", "%s\n\n$$\n"), ("図の説明", "%s\n\n![図の説明]")):
            self.write(DOC)
            r = self.add(at)
            self.assertEqual(r.returncode, 0, at + r.stderr)
            self.assertIn("\n" + want % m, self.read(), at)
            self.assertEqual(re.sub(re.escape(m) + "(\n\n)?", "", self.read()), DOC, "nothing else changes: " + at)

    def test_refusals_write_nothing(self):
        for at in ("同じ文", "無い文", "前書きの題", "生の要素", "|----|", " "):
            r = self.add(at)
            self.assertEqual(r.returncode, 1, at)
            self.assertIn("nothing written", r.stderr)
            self.assertEqual(self.read(), DOC)
        self.assertEqual(self.add("箇条の一", "../x").returncode, 2)
        self.assertEqual(self.run_("add", self.tmp, CID, "--at", "x").returncode, 2)
        self.assertEqual(self.run_("check", self.src + "x", self.tmp).returncode, 2)

    def test_second_mark_on_an_item_and_same_mark_twice(self):
        self.add("箇条の一")
        self.assertEqual(self.add("箇条の一", "abcdefabcd").returncode, 0)
        self.assertIn('- <span id="rv-abcdefabcd"></span><span id="rv-0123456789"></span>箇条の一', self.read())
        before = self.read()
        self.assertEqual(self.add("段落の一行目").returncode, 0)
        self.assertEqual(self.read(), before, "one comment, one mark")

    def test_crlf_is_kept(self):
        self.write(DOC.replace("\n", "\r\n"))
        self.add("コードの中")
        self.assertNotIn("\n", self.read().replace("\r\n", ""))

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc not installed")
    def test_rendered_page_differs_only_by_the_mark(self):
        html = lambda f: subprocess.run(["pandoc", "-f", f, "-t", "html", self.src], capture_output=True, text=True, check=True).stdout
        for f in ("markdown", "gfm"):
            for at in ("見出しの文", "段落の二行目", "入れ子の箇条", "番号つき", "引用の文", "行の名前", "コードの中", "図の説明"):
                self.write(DOC)
                before = html(f)
                self.add(at)
                got = re.sub(r"<p><span id=\"rv-\w+\"></span></p>\n|<span id=\"rv-\w+\"></span>", "", html(f))
                self.assertEqual(got, before, (f, at))

    def test_check_reports_lost_doubled_elsewhere_unknown(self):
        ids = ["aaaaaaaa%02d" % i for i in range(5)]
        site, store = os.path.join(self.tmp, "site"), os.path.join(self.tmp, "c.jsonl")
        os.makedirs(os.path.join(site, "b"))

        def page(rel, *marks):
            with open(os.path.join(site, rel), "w", encoding="utf-8") as f:
                f.write("<nav><a><span id=\"rv-%s\"></span></a></nav>" % ids[0] + "".join('<p><span id="rv-%s"></span>x</p>' % m for m in marks))
        with open(store, "w", encoding="utf-8") as f:
            for i, x in enumerate(ids):
                f.write(json.dumps({"op": "add", "id": x, "c": {"id": x, "ts": str(i), "page": "/", "target": "t", "label": "l", "text": "t"}}) + "\n")
            f.write(json.dumps({"op": "add", "id": "r", "c": {"id": "r", "ts": "9", "parent": ids[1], "text": "done", "mark": True}}) + "\n")
        page("index.html", ids[0])
        page("b/index.html")
        with open(store, encoding="utf-8") as f:
            keep = f.read()
        got = lambda: {ln.split("\t")[1]: ln.split("\t")[0] for ln in self.run_("check", store, site).stdout.splitlines()}
        self.assertEqual([got()[x] for x in ids], ["marked", "LOST", "none", "none", "none"])
        page("index.html", ids[0], ids[1], ids[2], ids[2], "ffffffff99")
        page("b/index.html", ids[3])
        self.assertEqual(got(), {ids[0]: "marked", ids[1]: "marked", ids[2]: "DOUBLED", ids[3]: "ELSEWHERE", ids[4]: "none", "ffffffff99": "UNKNOWN"})
        self.assertEqual(self.run_("check", store, site).returncode, 1)
        page("index.html", ids[0], ids[1])
        page("b/index.html")
        self.assertEqual(self.run_("check", store, site).returncode, 0)
        with open(store, encoding="utf-8") as f:
            self.assertEqual(f.read(), keep)


if __name__ == "__main__":
    unittest.main(verbosity=1)
