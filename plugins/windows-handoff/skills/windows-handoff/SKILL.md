---
name: windows-handoff
description: >-
  Hands files between WSL and the Windows desktop on the same PC in one step, so the user does not
  have to spell out paths. Copies files into the Windows Downloads folder (following a relocated
  Downloads, never overwriting, naming clashes "name (1).ext" as Windows does), opens a file or URL
  in the default Windows app or browser, shows a file selected in Explorer, lists recent downloads,
  and brings a downloaded file back into WSL. Use when the user says 「Windowsで開いて」
  「Windows側のアプリで開いて」「ダウンロードに置いて」「ダウンロードフォルダに入れて」
  「エクスプローラで見せて」「ブラウザで開いて」「さっきダウンロードしたファイルを取ってきて」
  "open it in Windows", "put it in my Downloads", "show it in Explorer", "grab the file I just
  downloaded", and proactively after producing a file the user will open on Windows (pptx, docx,
  xlsx, pdf, png, html). WSL only. Reaching the work from another device or over a URL is
  preview-access's job, and a slide deck's browser preview is pptx-build's.
---

> **Language:** Respond in the user's language. If unclear, default to the language of the user's message.

# windows-handoff

One job: a file made in WSL gets onto the Windows side of the same PC, or comes back from it, in one
step. The user should not have to say "use the Windows app" and "put it in the Windows Downloads
folder" every time.

Everything goes through one script. Do not hand-build `explorer.exe` / `cmd.exe start` /
`/mnt/c/Users/...` commands: paths with spaces, `&`, apostrophes or Japanese break them, and the
Downloads folder is not always `%USERPROFILE%\Downloads`.

```bash
W=<this skill's dir>/scripts/win.sh
$W put  [--open] [--reveal] [--to DIR] FILE...   # copy to Windows Downloads (or DIR)
$W open [--copy] FILE|URL...                     # default Windows app / browser
$W reveal [FILE|DIR]                             # Explorer, file selected (default: Downloads)
$W ls [N]                                        # newest N in Downloads (default 10)
$W get [--latest [N]] [NAME...] [--dest DIR]     # Downloads → WSL (default: cwd)
$W where                                         # Downloads path, Windows and WSL forms
```

Exit `0` done, `1` a target was missing or a copy failed (the rest still ran), `2` usage error, not
WSL, or Downloads not found. `put` and `get` print one tab-separated line per file with the
resulting path.

## Choosing the verb from what the user said

| The user says | Run |
|---|---|
| 「開いて」「Windows で開いて」 | `open FILE` |
| 「ダウンロードに置いて」 | `put FILE` |
| 「ダウンロードに置いて開いて」 / 「Windows に渡して」 | `put --open FILE` |
| 「どこにあるか見せて」「エクスプローラで」 | `reveal FILE`, or `put --reveal` if it is not on Windows yet |
| 「ブラウザで開いて」 + a URL or .html | `open URL` / `open FILE.html` |
| 「さっきダウンロードしたの取ってきて」 | `ls 5`, then `get --latest` (or `get NAME` when the newest is not obviously the one) |

## Open in place, or copy first

This is the one decision that matters, and it changes where the user's edits end up.

- **`open FILE`** opens the WSL file itself through `\\wsl.localhost\...`. If the user edits and saves
  in Word or PowerPoint, the change lands in the WSL file, and you can read it back with no further
  step. Use this when the file will come back to you.
- **`put --open` / `open --copy`** opens a copy in Downloads. Edits stay on Windows and the WSL file
  does not change. Use this when the user is taking the file away (to mail it, upload it, or keep
  it), or when an app refuses or misbehaves on `\\wsl.localhost` paths (some Office setups open
  those in Protected View or read-only).

When the user's wording does not settle it, use `put --open` for a finished deliverable and `open`
for something still being iterated on together. Say which one you used in one short clause, for
example 「ダウンロードにコピーして開きました（編集は WSL 側には戻りません）」.

If the user edited a Downloads copy and now wants you to work on it, fetch it with `get NAME` (or
`get --latest`). Do not assume the WSL original changed.

## Rules

1. **Never overwrite on either side.** The script names a clash `name (1).ext`. Report the name it
   actually used, taken from its output, not the name you expected.
2. **Report both forms of the path.** Give the Windows path (`C:\Users\...\Downloads\x.pptx`) that the
   user will see, plus the WSL path if you will touch the file again.
3. **Do not wait for or check the GUI.** Starting a Windows app is fire-and-forget. A `0` exit means
   the launch was handed to Windows, not that the user has seen the window.
4. **Do not `get` blindly.** The newest file in Downloads is often something else (a browser
   download, a half-finished `.crdownload`, which `ls` skips). If the name does not match what the
   user described, show `ls` and ask.
5. **Outside WSL, stop.** On exit `2` with "not WSL", say so in one line. Do not improvise with
   `xdg-open` or `open`. That belongs to another environment, not to this skill.

## Anti-patterns

| Anti-pattern | Why it fails | Instead |
|---|---|---|
| `cp x /mnt/c/Users/<name>/Downloads/` by hand | Guesses the user name, ignores a relocated Downloads, overwrites silently | `put` |
| `cmd.exe /c start x.pptx` | `&` and `%` in names break it, and a UNC cwd prints warnings | `open` |
| Treating `explorer.exe`'s exit code 1 as failure | It returns 1 even when it worked | `reveal`, which ignores it |
| Opening the Downloads copy and then reading the WSL original back as if it held the edits | They are two different files | `get` the copy, or `open` in place to begin with |
| Asking "Windows で開きますか？" after every file | That question is the very chore this skill removes | Open it when the user asked, and offer it in one line otherwise |

## Configuration

- `WIN_DOWNLOADS=/mnt/d/Downloads` sends files to another folder (a WSL path) instead of the
  Downloads folder found in the registry.
- `WIN_DRY_RUN=1` prints the PowerShell / Explorer command instead of starting it. The tests use it.

## Tests

`tests/run_tests.sh` runs without touching Windows. It points `WIN_DOWNLOADS` at a temporary folder
and uses `WIN_DRY_RUN`. It covers three directions (success → 0, missing target → 1, missing
precondition or bad usage → 2), with fixtures whose names contain spaces, `&`, an apostrophe,
Japanese and several dots.
