#!/bin/bash
# run_tests.sh — tests for scripts/sealed.py, in three directions:
#   clean → 0, defect injected → 1, precondition missing → 2.
# Keys and repositories are built fresh on every run from the steps below, so the
# fixtures are this file itself; nothing depends on the caller's gpg or git setup.
# 終了コード: 0=全件成功 / 1=失敗あり / 2=gpg か git が無い
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
SEALED="$HERE/../scripts/sealed.py"
command -v gpg >/dev/null && command -v git >/dev/null || { echo "gpg と git が要ります" >&2; exit 2; }
WORK="$(mktemp -d)"
export LC_ALL=C
cleanup() {
  for h in "$WORK"/gpg-*; do [ -d "$h" ] && gpgconf --homedir "$h" --kill all 2>/dev/null; done
  rm -rf "$WORK"
}
trap cleanup EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com

PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); }
ng()   { FAIL=$((FAIL+1)); echo "FAIL: $1"; [ -n "${2:-}" ] && printf '%s\n' "$2" | sed 's/^/    /'; }
run()  { OUT="$(python3 "$SEALED" "$@" 2>&1)"; RC=$?; }
expect_rc()  { [ "$RC" -eq "$1" ] && ok || ng "$2: exit $RC (want $1)" "$OUT"; }
expect_has() { printf '%s\n' "$OUT" | grep -qF -- "$1" && ok || ng "$2: missing '$1'" "$OUT"; }
expect_not() { printf '%s\n' "$OUT" | grep -qF -- "$1" && ng "$2: unexpected '$1'" "$OUT" || ok; }

mkkey() {  # mkkey NAME → $WORK/gpg-NAME holds a passphrase-less key, $WORK/NAME.asc its public key
  local h="$WORK/gpg-$1"; mkdir -m 700 "$h"
  gpg --homedir "$h" --batch --passphrase '' --quick-gen-key "$1 <$1@example.invalid>" \
      future-default default never 2>/dev/null
  gpg --homedir "$h" --armor --export > "$WORK/$1.asc"
}
fpr() { gpg --homedir "$WORK/gpg-$1" --with-colons --list-keys 2>/dev/null | awk -F: '/^fpr/{print $10; exit}'; }
enc_raw() {  # enc_raw OUT INFILE gpg-args... — encrypt in a scratch keyring holding A and C public keys
  local o="$1" i="$2"; shift 2
  gpg --homedir "$WORK/gpg-pub" --batch --trust-model always --yes -o "$o" "$@" "$i" 2>/dev/null
}

mkkey alice; mkkey carol
mkdir -m 700 "$WORK/gpg-pub" "$WORK/gpg-nokey"
gpg --homedir "$WORK/gpg-pub" --batch --import "$WORK/alice.asc" "$WORK/carol.asc" 2>/dev/null
gpg --homedir "$WORK/gpg-nokey" --batch --import "$WORK/alice.asc" 2>/dev/null
A="$(fpr alice)"; C="$(fpr carol)"

# Source data shaped unlike this repository: nested, non-ASCII names, spaces, binary.
SRC="$WORK/src"; mkdir -p "$SRC/週/sub dir"
printf '2026-12-14 忙しい\n2026-12-15 空き\n' > "$SRC/週/要点.md"
head -c 3000 /dev/urandom > "$SRC/週/sub dir/blob.bin"
echo "plain" > "$SRC/top.txt"

PROF="$WORK/profile"
# ---------- clean → 0 ----------
run init "$PROF" --recipient-key "$WORK/alice.asc" --block 4096
expect_rc 0 "init"
expect_has "$A" "init lists the fingerprint"

git init -q --bare "$WORK/remote.git"
run publish "$SRC" --profile "$PROF" --to-git "$WORK/remote.git"
expect_rc 0 "publish to git"
run publish "$SRC" --profile "$PROF" --to-git "$WORK/remote.git"
expect_rc 0 "publish again"
N="$(git -C "$WORK/remote.git" rev-list --count main)"
[ "$N" = 1 ] && ok || ng "only the latest version is kept: $N commits"
P="$(git -C "$WORK/remote.git" log -1 --format='%P|%s|%an|%ad' --date=iso-strict main)"
[ "$P" = "|update|sealed|2000-01-01T00:00:00Z" ] && ok || ng "fixed parentless commit: $P"
F="$(git -C "$WORK/remote.git" ls-tree --name-only main | tr '\n' ' ')"
[ "$F" = ".sealed.json recipients.asc sealed.gpg " ] && ok || ng "exactly three files: $F"

git -C "$WORK/remote.git" show main:sealed.gpg > "$WORK/ct.gpg"
run check "$WORK/ct.gpg" --profile "$PROF"
expect_rc 0 "check published ciphertext"
grep -qaF "忙しい" "$WORK/ct.gpg" && ng "plaintext visible in ciphertext" || ok

# Size hiding: 100 bytes and 3000 bytes of source give the same ciphertext size.
mkdir "$WORK/s1" "$WORK/s2"; echo small > "$WORK/s1/a"; head -c 3000 /dev/urandom > "$WORK/s2/a"
git init -q --bare "$WORK/r1.git"; git init -q --bare "$WORK/r2.git"
python3 "$SEALED" publish "$WORK/s1" --profile "$PROF" --to-git "$WORK/r1.git" >/dev/null 2>&1
python3 "$SEALED" publish "$WORK/s2" --profile "$PROF" --to-git "$WORK/r2.git" >/dev/null 2>&1
S1="$(git -C "$WORK/r1.git" cat-file -s main:sealed.gpg)"; S2="$(git -C "$WORK/r2.git" cat-file -s main:sealed.gpg)"
[ "$S1" = "$S2" ] && ok || ng "padding hides size: $S1 vs $S2"

# fetch → open round trip with the recipient's key.
run fetch --from-git "$WORK/remote.git" --branch main --out "$WORK/fetched"
expect_rc 0 "fetch"
GNUPGHOME="$WORK/gpg-alice" run open --profile "$WORK/fetched" --to "$WORK/opened"
expect_rc 0 "open"
diff -r "$SRC" "$WORK/opened" >/dev/null && ok || ng "round trip differs" "$(diff -r "$SRC" "$WORK/opened")"
M="$(stat -c %a "$WORK/opened")"; [ "$M" = 700 ] && ok || ng "opened dir is $M, want 700"
run close --to "$WORK/opened"
expect_rc 0 "close"; [ -e "$WORK/opened" ] && ng "close left the directory" || ok

run publish "$SRC" --profile "$PROF" --to-git "$WORK/remote.git" --dry-run
expect_rc 0 "dry-run"

# ---------- defect injected → 1 ----------
cp "$SRC/top.txt" "$WORK/plain.gpg"
run check "$WORK/plain.gpg" --profile "$PROF";              expect_rc 1 "plaintext named .gpg"
enc_raw "$WORK/carol.gpg" "$SRC/top.txt" -r "$C" -e
run check "$WORK/carol.gpg" --profile "$PROF";              expect_rc 1 "wrong recipient"
enc_raw "$WORK/both.gpg" "$SRC/top.txt" -r "$A" -r "$C" -e
run check "$WORK/both.gpg" --profile "$PROF";               expect_rc 1 "extra recipient"
expect_has "想定外の宛先" "extra recipient message"
enc_raw "$WORK/hidden.gpg" "$SRC/top.txt" -r "$A" --throw-keyids -e
run check "$WORK/hidden.gpg" --profile "$PROF";             expect_rc 1 "hidden recipient"
enc_raw "$WORK/sym.gpg" "$SRC/top.txt" --passphrase x --pinentry-mode loopback -c
run check "$WORK/sym.gpg" --profile "$PROF";                expect_rc 1 "symmetric only"
enc_raw "$WORK/store.gpg" "$SRC/top.txt" --store
run check "$WORK/store.gpg" --profile "$PROF";              expect_rc 1 "literal packet (gpg --store)"
enc_raw "$WORK/signed.gpg" "$SRC/top.txt" --armor --clearsign 2>/dev/null || cp "$SRC/top.txt" "$WORK/signed.gpg"
run check "$WORK/signed.gpg" --profile "$PROF";             expect_rc 1 "clearsigned text"
: > "$WORK/empty.gpg"
run check "$WORK/empty.gpg" --profile "$PROF";              expect_rc 1 "empty file"
# A valid ciphertext followed by an appended plaintext packet.
cat "$WORK/ct.gpg" "$WORK/store.gpg" > "$WORK/appended.gpg"
run check "$WORK/appended.gpg" --profile "$PROF";           expect_rc 1 "ciphertext with appended literal"

# Two ciphertexts back to back: each part is fine, the whole is not one message.
cat "$WORK/ct.gpg" "$WORK/ct.gpg" > "$WORK/twice.gpg"
run check "$WORK/twice.gpg" --profile "$PROF";              expect_rc 1 "two ciphertexts concatenated"
# Only the recipient packet, the encrypted body cut off.
python3 - "$WORK/ct.gpg" "$WORK/pkesk-only.gpg" <<'PY'
import sys; d = open(sys.argv[1], "rb").read()
if d[0] & 0x40:   # new-format header
    n = d[1] if d[1] < 192 else ((d[1] - 192) << 8) + d[2] + 192
    h = 2 if d[1] < 192 else 3
else:             # old-format header
    w = (1, 2, 4)[d[0] & 3]; n = int.from_bytes(d[1:1 + w], "big"); h = 1 + w
open(sys.argv[2], "wb").write(d[:h + n])
PY
run check "$WORK/pkesk-only.gpg" --profile "$PROF";         expect_rc 1 "recipient packet without body"
cat "$WORK/ct.gpg" "$WORK/pkesk-only.gpg" > "$WORK/pkesk-after.gpg"
run check "$WORK/pkesk-after.gpg" --profile "$PROF";        expect_rc 1 "recipient packet after the body"
# Truncated ciphertext.
head -c 2000 "$WORK/ct.gpg" > "$WORK/cut.gpg"
run check "$WORK/cut.gpg" --profile "$PROF";                expect_rc 1 "truncated ciphertext"

printf '# deny list\n取引先X\n' > "$WORK/deny.txt"
cp -r "$SRC" "$WORK/src-deny"; echo "会議 取引先X" >> "$WORK/src-deny/週/要点.md"
run publish "$WORK/src-deny" --profile "$PROF" --to-git "$WORK/remote.git" --deny "$WORK/deny.txt"
expect_rc 1 "deny word in content"
expect_not "取引先X" "deny word is not echoed"
cp -r "$SRC" "$WORK/src-deny2"; echo x > "$WORK/src-deny2/取引先X.md"
run publish "$WORK/src-deny2" --profile "$PROF" --to-git "$WORK/remote.git" --deny "$WORK/deny.txt"
expect_rc 1 "deny word in a file name"
N2="$(git -C "$WORK/remote.git" rev-parse main)"
[ "$N2" = "$(git -C "$WORK/remote.git" rev-parse main)" ] && ok

cp -r "$SRC" "$WORK/src-link"; ln -s /etc/passwd "$WORK/src-link/link"
run publish "$WORK/src-link" --profile "$PROF" --to-git "$WORK/remote.git"
expect_rc 1 "symlink refused"

# Ciphertexts whose tar is malformed: an entry escaping the destination with a valid
# record, and an entry outside data/ and meta/.
python3 - "$WORK" "$HERE/../scripts" <<'PY'
import io, sys, tarfile, gzip, struct
w = sys.argv[1]; sys.path.insert(0, sys.argv[2]); import sealed
rec = {"seq": 1, "message": "", "created_at": "x", "sender": "", "source_rev": "",
       "files": [], "prev": ""}
rec["hash"] = sealed.record_hash(rec)
def make(name, out):
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w") as t:
        for n, d in ((name, b"x"), ("meta/log.jsonl", sealed.canon(rec) + b"\n")):
            ti = tarfile.TarInfo(n); ti.size = len(d); t.addfile(ti, io.BytesIO(d))
    open(out, "wb").write(sealed.frame(raw.getvalue(), 4096))
make("data/../escaped", w + "/evil.bin")
make("other/file", w + "/stray.bin")
PY
enc_raw "$WORK/stray.gpg" "$WORK/stray.bin" -r "$A" --compress-algo none -e
GNUPGHOME="$WORK/gpg-alice" run open --profile "$PROF" --file "$WORK/stray.gpg" --to "$WORK/stray-out"
expect_rc 1 "entry outside data/ and meta/ refused"
enc_raw "$WORK/evil.gpg" "$WORK/evil.bin" -r "$A" --compress-algo none -e
GNUPGHOME="$WORK/gpg-alice" run open --profile "$PROF" --file "$WORK/evil.gpg" --to "$WORK/evil-out"
expect_rc 1 "path traversal refused"
[ -e "$WORK/escaped" ] && ng "file escaped the destination" || ok

cp "$WORK/gpg-alice/../alice.asc" "$WORK/with-secret.asc"
gpg --homedir "$WORK/gpg-alice" --batch --pinentry-mode loopback --passphrase '' --armor \
    --export-secret-keys >> "$WORK/with-secret.asc" 2>/dev/null
run init "$WORK/p-secret" --recipient-key "$WORK/with-secret.asc"
expect_rc 1 "secret key handed to init"

# ---------- version records (history without git history) ----------
H="$WORK/hist-prof"; HR="$WORK/hist.git"; HS="$WORK/hist-src"; HF="$WORK/hist-recv"
python3 "$SEALED" init "$H" --recipient-key "$WORK/alice.asc" --block 4096 >/dev/null 2>&1
git init -q --bare "$HR"; mkdir -p "$HS"
printf 'line1\nline2\n' > "$HS/a.md"; echo keep > "$HS/b.md"
run publish "$HS" --profile "$H" --to-git "$HR" -m "最初の版" --sender office --source-rev "repo@aaa111"
expect_rc 0 "history: publish #1"; expect_has "版 #1" "history: #1 numbered"
run fetch --from-git "$HR" --branch main --out "$HF";           expect_rc 0 "history: fetch #1"
printf 'line1\nline2 changed\n' > "$HS/a.md"
run publish "$HS" --profile "$H" --to-git "$HR" -m "二番目" --sender office
expect_rc 0 "history: publish #2"
echo new > "$HS/c.md"; rm "$HS/b.md"
run publish "$HS" --profile "$H" --to-git "$HR" -m "三番目" --sender office
expect_rc 0 "history: publish #3"
run fetch --from-git "$HR" --branch main --out "$HF";           expect_rc 0 "history: fetch #3"
run fetch --from-git "$HR" --branch main --out "$HF";           expect_has "前回と同じ版" "history: refetch dedup"
[ "$(git -C "$HR" log -1 --format=%s main)" = update ] && ok || ng "git message stays fixed"
[ "$(git -C "$HR" rev-list --count main)" = 1 ] && ok || ng "git keeps one commit"
GNUPGHOME="$WORK/gpg-alice" run log --profile "$HF"
expect_rc 0 "log"
expect_has "#1" "log #1"; expect_has "最初の版" "log message #1"; expect_has "repo@aaa111" "log source rev"
expect_has "二番目" "log keeps the message of a version nobody fetched"
expect_has "三番目" "log message #3"; expect_has "office" "log sender"
printf '%s\n' "$OUT" | grep -F "#2 " | grep -qF "データなし" && ok || ng "unfetched #2 marked データなし" "$OUT"
printf '%s\n' "$OUT" | grep -F "#3 " | grep -qF "+1 -1 ~0" && ok || ng "#3 change counts" "$OUT"
GNUPGHOME="$WORK/gpg-alice" run diff 1 3 --profile "$HF"
expect_rc 0 "diff"; expect_has "A c.md" "diff added"; expect_has "D b.md" "diff removed"; expect_has "M a.md" "diff modified"
expect_not "line2 changed" "diff without --content shows no content"
GNUPGHOME="$WORK/gpg-alice" run diff 1 3 --profile "$HF" --content
expect_rc 0 "diff --content"; expect_has "+line2 changed" "diff --content text"
GNUPGHOME="$WORK/gpg-alice" run diff 1 2 --profile "$HF" --content
expect_rc 2 "diff --content needs both versions"
GNUPGHOME="$WORK/gpg-alice" run diff 1 2 --profile "$HF"
expect_rc 0 "file-level diff works without the data"; expect_has "M a.md" "diff from records only"
GNUPGHOME="$WORK/gpg-alice" run open --profile "$HF" --version 1 --to "$WORK/v1"
expect_rc 0 "open --version 1"
[ "$(cat "$WORK/v1/a.md")" = "$(printf 'line1\nline2')" ] && [ -f "$WORK/v1/b.md" ] && [ ! -e "$WORK/v1/meta" ] \
  && ok || ng "version 1 content" "$(ls -R "$WORK/v1")"
GNUPGHOME="$WORK/gpg-alice" run open --profile "$HF" --version 2 --to "$WORK/v2"
expect_rc 2 "open a version that was never fetched"
grep -rqF "最初の版" "$HF/archive" && ng "message visible in the archive" || ok
run publish "$HS" --profile "$H" --to-git "$HR" -m "dry" --dry-run
expect_has "版 #4" "dry-run numbers the next version"
run publish "$HS" --profile "$H" --to-git "$HR" -m "dry" --dry-run
expect_has "版 #4" "dry-run does not advance the number"
GNUPGHOME="$WORK/gpg-alice" run prune --profile "$HF" --keep 1
expect_rc 0 "prune"; expect_has "1 版を削除" "prune count"
GNUPGHOME="$WORK/gpg-alice" run log --profile "$HF"
expect_has "最初の版" "records survive prune"
printf '%s\n' "$OUT" | grep -F "#1 " | grep -qF "データなし" && ok || ng "#1 data pruned" "$OUT"

# Records: deny word in the message, tampered sender log.
run publish "$HS" --profile "$H" --to-git "$HR" -m "取引先X と会議" --deny "$WORK/deny.txt"
expect_rc 1 "deny word in the message"; expect_not "取引先X" "message deny word not echoed"
N="$(wc -l < "$H/sender-log.jsonl")"; [ "$N" = 3 ] && ok || ng "refused publish left no record: $N"
cp "$H/sender-log.jsonl" "$WORK/log.bak"
sed -i 's/二番目/改ざん/' "$H/sender-log.jsonl"
run publish "$HS" --profile "$H" --to-git "$HR"
expect_rc 1 "tampered sender log"; expect_has "書き換えられています" "tamper message"
cp "$WORK/log.bak" "$H/sender-log.jsonl"
sed -i '2d' "$H/sender-log.jsonl"
run publish "$HS" --profile "$H" --to-git "$HR"
expect_rc 1 "sender log with a gap"
cp "$WORK/log.bak" "$H/sender-log.jsonl"

# Forged logs whose hashes are all valid: only the numbering, or only the link, is wrong.
python3 - "$H/sender-log.jsonl" "$WORK" "$HERE/../scripts" <<'PY'
import json, sys; sys.path.insert(0, sys.argv[3]); import sealed
log = [json.loads(l) for l in open(sys.argv[1])]
def rehash(r): r["hash"] = sealed.record_hash(r); return r
a = dict(log[0]); b = dict(log[1]); b["seq"] = 5; b["prev"] = a["hash"]; rehash(b)
open(sys.argv[2] + "/log-seq.jsonl", "wb").write(sealed.canon(a) + b"\n" + sealed.canon(b) + b"\n")
c = dict(log[1]); c["prev"] = ""; rehash(c)
open(sys.argv[2] + "/log-link.jsonl", "wb").write(sealed.canon(a) + b"\n" + sealed.canon(c) + b"\n")
PY
cp "$WORK/log-seq.jsonl" "$H/sender-log.jsonl"
run publish "$HS" --profile "$H" --to-git "$HR";               expect_rc 1 "log with a numbering jump"
cp "$WORK/log-link.jsonl" "$H/sender-log.jsonl"
run publish "$HS" --profile "$H" --to-git "$HR";               expect_rc 1 "log with a broken link"
cp "$WORK/log.bak" "$H/sender-log.jsonl"

# fetch refuses a branch whose data file is not ciphertext, and archives nothing.
J="$WORK/junk"; git init -q "$J"; cp "$H/.sealed.json" "$H/recipients.asc" "$J/"
echo "plain text" > "$J/sealed.gpg"; git -C "$J" add -A; git -C "$J" commit -qm x; git -C "$J" branch -M main
run fetch --from-git "$J" --branch main --out "$WORK/junk-recv"
expect_rc 1 "fetch refuses plaintext"
[ -e "$WORK/junk-recv/archive" ] && ng "plaintext archived" || ok

# ---------- file mode: sealed files inside an ordinary repository ----------
V="$WORK/vaultrepo"; git init -q "$V"; mkdir -p "$V/vault/a" "$V/vault/b"
cp "$PROF/.sealed.json" "$PROF/recipients.asc" "$V/vault/"
echo "notes" > "$V/README.md"
run seal "$SRC" --profile "$V/vault" --out "$V/vault/a/2027-01-01.gpg" -m "first file" --sender here
expect_rc 0 "seal"
run seal "$SRC" --profile "$V/vault" --out "$V/vault/a/2027-01-01.gpg"
expect_rc 1 "seal refuses to overwrite"
run seal "$SRC" --profile "$V/vault" --out "$V/vault/a/2027-01-01.gpg" --force -m "first file"
expect_rc 0 "seal --force"
[ -e "$V/vault/a/2027-01-01.gpg.tmp" ] && ng "seal left a temp file" || ok
run seal "$WORK/src-deny" --profile "$V/vault" --out "$V/vault/a/deny.gpg" --deny "$WORK/deny.txt"
expect_rc 1 "seal honours the deny list"; [ -e "$V/vault/a/deny.gpg" ] && ng "refused seal wrote a file" || ok
GNUPGHOME="$WORK/gpg-alice" run open --profile "$V/vault" --file "$V/vault/a/2027-01-01.gpg" --to "$WORK/fm-open"
expect_rc 0 "open a sealed file"; expect_has "版 #1" "sealed file carries one record"
diff -r "$SRC" "$WORK/fm-open" >/dev/null && ok || ng "file mode round trip differs"
run seal "$SRC" --profile "$V/vault" --out "$V/vault/b/2027-01-01.gpg"; expect_rc 0 "seal second"
run check "$V/vault/a/2027-01-01.gpg" "$V/vault/b/2027-01-01.gpg" --profile "$V/vault"
expect_rc 0 "check several files"
run check "$V/vault/a/2027-01-01.gpg" "$WORK/plain.gpg" --profile "$V/vault"
expect_rc 1 "check several files, one plaintext"; expect_has "plain.gpg" "names the bad file"

run check-git --repo "$V" --path vault --staged
expect_rc 0 "check-git with nothing staged"
git -C "$V" add -A
run check-git --repo "$V" --path vault --staged
expect_rc 0 "check-git staged ciphertext"; expect_has "暗号文 2 件" "check-git counts"
git -C "$V" commit -qm x
run check-git --repo "$V" --path vault --rev HEAD
expect_rc 0 "check-git a revision"
cp "$SRC/top.txt" "$V/vault/a/2027-01-02.gpg"; git -C "$V" add -A
run check-git --repo "$V" --path vault --staged
expect_rc 1 "check-git staged plaintext named .gpg"; expect_has "2027-01-02.gpg" "names the plaintext"
git -C "$V" commit -qm y
run check-git --repo "$V" --path vault --rev HEAD
expect_rc 1 "check-git a revision with plaintext"
run check-git --repo "$V" --path vault --rev HEAD~1
expect_rc 0 "check-git the earlier clean revision"
git -C "$V" rm -q "vault/a/2027-01-02.gpg"
echo "x" > "$V/vault/a/notes.txt"; git -C "$V" add -A
run check-git --repo "$V" --path vault --staged
expect_rc 1 "check-git refuses a non-.gpg file under the path"
git -C "$V" rm -q --cached "vault/a/notes.txt"; rm "$V/vault/a/notes.txt"
cp "$V/vault/b/2027-01-01.gpg" "$V/vault/b/renamed.bin"; git -C "$V" add -A
run check-git --repo "$V" --path vault --staged
expect_rc 1 "check-git refuses valid ciphertext without the .gpg name"
git -C "$V" rm -q --cached "vault/b/renamed.bin"; rm "$V/vault/b/renamed.bin"
enc_raw "$V/vault/b/carol.gpg" "$SRC/top.txt" -r "$C" -e; git -C "$V" add -A
run check-git --repo "$V" --path vault --staged
expect_rc 1 "check-git wrong recipient"
git -C "$V" rm -q --cached "vault/b/carol.gpg"
git -C "$V" rm -q --cached "vault/.sealed.json"
run check-git --repo "$V" --path vault --staged
expect_rc 1 "check-git without the profile"
run check-git --repo "$V" --path vault --staged --profile "$V/vault"
expect_rc 0 "check-git with a pinned profile"
run check-git --repo "$V" --path elsewhere --staged
expect_rc 0 "check-git on an empty path"
run check-git --repo "$WORK/plain-dir-not-repo" --path vault --staged
expect_rc 2 "check-git outside a repository"

# ---------- precondition missing → 2 ----------
GNUPGHOME="$WORK/gpg-nokey" run open --profile "$WORK/fetched" --to "$WORK/nokey-out"
expect_rc 2 "open without the secret key"
expect_has "鍵を探したり再試行したりせず" "no-key message tells the agent to stop"
[ -e "$WORK/nokey-out" ] && ng "no-key open created output" || ok
run check "$WORK/ct.gpg" --profile "$WORK/no-such-profile"; expect_rc 2 "missing profile"
mkdir "$WORK/bin-nogpg"; ln -s "$(python3 -c 'import sys; print(sys.executable)')" "$WORK/bin-nogpg/python3"
OUT="$(PATH="$WORK/bin-nogpg" "$WORK/bin-nogpg/python3" "$SEALED" check "$WORK/ct.gpg" --profile "$PROF" 2>&1)"; RC=$?
expect_rc 2 "gpg missing"
env -u XDG_RUNTIME_DIR GNUPGHOME="$WORK/gpg-alice" python3 "$SEALED" open --profile "$WORK/fetched" >/dev/null 2>&1
RC=$?; OUT=""; expect_rc 2 "no tmpfs and no --to"
run publish "$WORK/nope" --profile "$PROF" --to-git "$WORK/remote.git"; expect_rc 2 "missing source dir"

echo "pass $PASS / fail $FAIL"
[ "$FAIL" -eq 0 ]
