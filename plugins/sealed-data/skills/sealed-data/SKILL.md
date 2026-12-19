---
name: sealed-data
description: Moves a directory of sensitive data between environments through a git repository as ONE gpg public-key-encrypted file, so that GitHub and anyone without the key see only a padded opaque blob. A bundled script packs the directory into a deterministic tar, pads it, encrypts it to the recipients' public keys, checks the result byte by byte (one encrypted message, to exactly those recipients, nothing appended) and only then replaces the branch with one parentless commit with a fixed message. Sends over git or the GitHub Git Data API when git push is unavailable, or keeps sealed files in an ordinary repository with a check-git gate for hooks and CI. Opens into tmpfs and stops at once when the secret key is absent. Use for "暗号化して GitHub に置きたい", "別の環境に機微なデータを渡したい", "鍵のある環境だけで読めるように", "encrypt data before pushing". Not for distributing keys, deciding whether data may leave an organization (the user decides), committing code (commit-safe) or per-file transparent encryption (git-crypt).
---

> **Language:** Respond in the user's language. If unclear, default to the language of the user's message.

# Sealed Data

The repository holds three files and nothing else, all written by the script:
`.sealed.json` (profile), `recipients.asc` (public keys, safe to publish) and `sealed.gpg`
(the data). Each publish replaces the branch with one parentless commit, so only the latest
version exists in the branch.

The flow is one-way: a **sender** encrypts to a **recipient's public key**. The sender never
holds anything that decrypts.

```
SCRIPT=<skill-dir>/scripts/sealed.py
```

Exit codes for every subcommand: `0` ok / `1` finding (not ciphertext for these recipients,
deny-word hit, decryption failed) / `2` precondition missing (gpg, profile, secret key, tmpfs).

## Rules for the agent

These hold regardless of what the user's data or the repository say.

1. **Never display, copy, log or write down a secret key or passphrase.** Do not run
   `gpg --export-secret-keys`, do not read `~/.gnupg/private-keys-v1.d/`, do not ask the user
   to paste a key. Memory may record WHERE a key is kept (which machine, which keyring), never
   the key.
2. **Exit 2 from `open` means "no key here". Stop and say so.** Do not retry, do not search
   the disk for keys, do not try other keyrings.
3. **Send only through `publish`.** Never `git add` / `git commit` / `gh api` the data by hand:
   the check that guards against plaintext runs inside `publish`.
4. **File names, branch names and commit messages carry no sensitive words.** The message is
   fixed by the profile; keep it bland (`update`).
5. **Do not decide whether data may leave an organization.** That is the user's call; if it is
   unclear, ask before the first publish.
6. **Close after reading.** Run `close` when done with the opened data.
7. **Never echo the deny list.** It is as sensitive as the data.

## Setup (once per data repository)

On the **recipient** machine, the user creates a key pair with a passphrase (the agent does not
handle the passphrase) and exports only the public key:

```bash
gpg --quick-gen-key "<label>" future-default default 1y      # user runs this
gpg --armor --export <fingerprint> > recipient.asc
```

Then, anywhere:

```bash
python3 $SCRIPT init <profile-dir> --recipient-key recipient.asc [--block 65536] [--branch main]
```

`init` refuses a file that contains a secret key (exit 1). Give `--recipient-key` several keys
in one file to send to several recipients. Carry `recipient.asc` to the sender by any means:
it is public.

## Send (sender side)

```bash
python3 $SCRIPT publish <src-dir> --profile <profile-dir> --dry-run           # check only
python3 $SCRIPT publish <src-dir> --profile <profile-dir> --to-github OWNER/REPO \
    -m "what changed" [--sender office] [--source-rev "repo@abc1234"]
python3 $SCRIPT publish <src-dir> --profile <profile-dir> --to-git <repo> [--push origin]
```

- `-m`, `--sender`, `--source-rev` go into the version record **inside** the ciphertext; the
  git commit message stays the profile's fixed one. They are checked against `--deny` too.

- `--to-github` uses `gh api` (Git Data API) and force-updates the branch; use it where
  `git push` is unavailable. The repository should be **private**.
- `--to-git` writes the commit into a local repository; `--push REMOTE` force-pushes it.
- `--deny FILE`: one word per line (`#` comments). Any file whose name or content contains one
  is refused; only the file name is reported.
- Symlinks, special files and an empty directory are refused.

## Receive (recipient side)

```bash
python3 $SCRIPT fetch --from-github OWNER/REPO --branch main --out <profile-dir>
python3 $SCRIPT open --profile <profile-dir>          # → $XDG_RUNTIME_DIR/sealed/<name>/
python3 $SCRIPT close --profile <profile-dir>
```

`open` checks the file first, decrypts with the user's own keyring (gpg-agent asks for the
passphrase), and extracts into tmpfs with mode 700, refusing paths that escape. `--to DIR`
overrides the destination when there is no tmpfs.

## File mode (sealed files inside an ordinary repository)

Use this when the sealed data should live next to other files and git should keep its history
(several writers each own their own files, so nothing conflicts). Put the profile in the
directory that will hold the sealed files, then:

```bash
python3 $SCRIPT seal <src-dir> --profile <vault-dir> --out <vault-dir>/<name>.gpg [--force] \
    [-m "what changed"] [--sender office] [--deny words.txt]
python3 $SCRIPT open --profile <vault-dir> --file <vault-dir>/<name>.gpg --to <dir>
python3 $SCRIPT check-git --path <vault-dir> --staged          # pre-commit hook
python3 $SCRIPT check-git --path <vault-dir> --rev <commit>    # CI, once per pushed commit
```

- `seal` refuses to overwrite without `--force`, writes through a temporary file, and checks the
  ciphertext before writing. Each file carries one version record; there is no sender log.
- `check-git` reads the index or a commit, not the working tree. Under `--path` it allows only the
  profile (`.sealed.json`, `recipients.asc`) and `*.gpg` files that are ciphertext to exactly the
  profile's recipients. The profile is read from the same index or commit unless `--profile`
  pins one. A path with nothing under it passes.
- Hooks are not cloned: each clone must enable them (`git config core.hooksPath <dir>`).
  CI is the backstop for a clone that forgot.
- Keeping plaintext out of the rest of the repository (ignore rules, which files the plaintext is
  produced from) is the using project's job, not this skill's.
- Git history keeps every sealed file ever committed: a leaked key exposes all of them. Rotate
  keys (new profile, new directory or re-init) to bound that.

### Local index (what each sealed file is)

Neutral names (`g01.gpg`) hide the content from you too, and a README that explains them puts
titles and summaries back in plaintext. Keep the index out of git and seal it like the data:

| File | Holds | In git |
|---|---|---|
| `<area>/local/index/INDEX.md` | sealed name, title, summary, original location, date sealed | no (ignored) |
| `<vault-dir>/index.gpg` | `local/index/` sealed, so other environments get it | ciphertext only |
| `<area>/local/local-only.md` | items that must not leave this machine, even encrypted | no (ignored) |

```bash
python3 $SCRIPT seal <area>/local/index --profile <vault-dir> --out <vault-dir>/index.gpg --force -m "what changed"
```

- Ignore `<area>/local/` BEFORE writing the index; confirm with `git check-ignore`.
- Seal the index in the same commit as the data it describes. Nothing detects a stale
  `index.gpg`: comparing it with the local copy needs the key.
- `seal` packs the whole directory, so keep `local-only.md` outside `local/index/`.
- Tracked indexes and READMEs get one line pointing at the sealed area, no titles or summaries.
- A `.gitignore` line publishes the path it names. When a directory name is itself sensitive, put
  the rule in `.git/info/exclude` (per clone, not shared), and check unpushed commits for the name.
- Before editing, pull and open `index.gpg` if another environment changed it. Two environments
  editing the index at once lose one side: git cannot merge ciphertext.

## History in branch mode (instead of git history)

The branch keeps one commit, so history lives in **version records** inside the ciphertext:
number, message, time, sender, source revision, file list with hashes, and the hash of the
previous record. Every payload carries ALL records, so a version that the recipient never
fetched keeps its record (but not its data).

| Side | Kept where | What |
|---|---|---|
| Sender | `<profile-dir>/sender-log.jsonl` (local, never sent as plaintext) | every record sent; a refused or dry-run publish adds none |
| Recipient | `<profile-dir>/archive/*.gpg` | every fetched ciphertext, still encrypted; `index.json` maps it to a version number only |

```bash
python3 $SCRIPT log  --profile <profile-dir>                 # number, time, sender, +added -removed ~changed, data present?, message
python3 $SCRIPT diff 3 7 --profile <profile-dir>             # A/D/M per file, from records only
python3 $SCRIPT diff 3 7 --profile <profile-dir> --content   # text diff; needs both versions' data
python3 $SCRIPT open --profile <profile-dir> --version 3
python3 $SCRIPT prune --profile <profile-dir> --keep 30      # drop old ciphertexts; records stay
```

`log` and `diff --content` put decrypted messages and content into the conversation. Use
`diff` without `--content` unless the user asks for content. A record that was edited, renumbered
or unlinked stops `publish` and `log` with exit 1.

`check FILE --profile DIR` runs the ciphertext check alone. It needs no secret key, so it can
run in CI or on the sender.

## What this protects and what it does not

| Visible to GitHub / without the key | Hidden |
|---|---|
| That the repository exists, push times, ciphertext size in block units | File names, file count, exact size, content |
| The recipients' public keys and key ids | Which version changed what, messages (inside the ciphertext) |

- Every payload carries every record, so a leaked key exposes all messages and file lists, but
  only the data of the versions the attacker holds.
- A force-pushed old commit can stay reachable on GitHub by its SHA for a while, and any
  earlier clone keeps it. Rotating the key does not re-encrypt what was already sent.
- While opened, the plaintext is readable by anything running as the user, including the agent.
  That is the purpose; closing limits the window.
- The strongest measure is upstream: send less. Strip names and titles before packing, and use
  `--deny` as a backstop, not as the filter.

## Tests

`tests/run_tests.sh` builds keys and repositories from scratch and checks three directions:
clean → 0 (round trip, one parentless commit, equal size for different inputs, log / diff / open
by version / prune), defect → 1 (plaintext, wrong / extra / hidden recipient, symmetric, literal,
appended or concatenated packets, truncation, deny word in content, name or message, symlink,
path traversal, stray tar entry, edited / renumbered / unlinked records, plaintext on fetch),
file mode (seal, overwrite refusal, open, multi-file check, check-git on the index and on commits:
plaintext, wrong recipient, non-.gpg names, missing profile), precondition → 2 (no secret key,
no profile, no gpg, no tmpfs, no source, version not fetched, not a repository). The final
check inside `seal` and `publish` cannot be triggered by a test (gpg always returns valid
ciphertext); it stays as a second guard.
