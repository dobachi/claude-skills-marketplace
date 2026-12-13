#!/usr/bin/env python3
"""sealed.py — keep a directory of sensitive data in git as ONE public-key-encrypted file.

The repository only ever holds three files, written by this script and never by hand:

    .sealed.json     profile: recipients' fingerprints, block size, file name, branch, message
    recipients.asc   the recipients' PUBLIC keys (safe to publish)
    sealed.gpg       tar.gz of the directory, framed, zero-padded to a block multiple,
                     encrypted with gpg to the recipients (no compression, no signature)

Each publish replaces the branch with a single parentless commit (only the latest version
exists), with a fixed message, author and date.

Subcommands
    init    DIR --recipient-key FILE.asc [--block N] [--file NAME] [--branch B] [--message M]
    publish SRC --profile DIR (--to-git REPO [--push REMOTE] | --to-github OWNER/REPO)
                [-m MESSAGE] [--sender NAME] [--source-rev REV] [--deny WORDS_FILE] [--dry-run]
    seal    SRC --profile DIR --out FILE [--force] [-m MESSAGE] [--sender NAME] [--source-rev REV]
                [--deny WORDS_FILE]
    check   FILE [FILE ...] --profile DIR
    check-git --path PREFIX (--staged | --rev REV) [--repo R] [--profile DIR]
    fetch   (--from-git REPO | --from-github OWNER/REPO) --branch B --out DIR
    open    --profile DIR [--file FILE | --version N] [--to DIR]
    log     --profile DIR
    diff    OLD NEW --profile DIR [--content]
    prune   --profile DIR --keep N
    close   [--to DIR]

Two ways to keep the ciphertext:
    branch mode  publish / fetch: the branch holds one parentless commit, history lives in the
                 version records below.
    file mode    seal / open --file / check-git: sealed files live in an ordinary repository
                 next to other files, and git keeps their history. Each file carries one record
                 (message, time, sender, source revision, file list); there is no sender log.

Version records (the history that the git branch does not keep): each publish adds a record
- number, message, time, sender, source revision, file list with hashes, hash of the previous
record - and puts ALL records inside the encrypted payload (meta/log.jsonl). The sender keeps
them in DIR/sender-log.jsonl; the recipient keeps fetched ciphertexts, still encrypted, in
DIR/archive/. A version fetched by nobody keeps its record but not its data.

Exit codes: 0 = ok / 1 = finding (not ciphertext for these recipients, deny word hit,
decryption failed) / 2 = precondition missing (gpg, profile, secret key, tmpfs).
A missing secret key is 2, not something to retry or to search for.
"""
import argparse
import base64
import datetime
import difflib
import hashlib
import gzip
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile

MAGIC = b"SEALED1\0"
PROFILE = ".sealed.json"
KEYS = "recipients.asc"
DEFAULTS = {"block": 65536, "file": "sealed.gpg", "branch": "main", "message": "update"}
FIXED_AUTHOR = {"name": "sealed", "email": "sealed@localhost", "date": "2000-01-01T00:00:00Z"}
SENDER_LOG = "sender-log.jsonl"   # sender side, local only: every record ever sent
ARCHIVE = "archive"               # recipient side: ciphertexts as fetched, never decrypted on disk
INDEX = "index.json"              # in ARCHIVE: ciphertext sha256 -> version number (no messages)
ENC_TAGS = {18, 20}  # SEIPD (v1/v2), AEAD encrypted data


class Finding(Exception):
    """Exit 1."""


class Precondition(Exception):
    """Exit 2."""


# ---------- gpg helpers ----------

def gpg_bin():
    g = shutil.which("gpg")
    if not g:
        raise Precondition("gpg が見つかりません")
    return g


def run(cmd, data=None, env=None, check=True):
    env2 = dict(os.environ, LC_ALL="C", LANG="C")
    if env:
        env2.update(env)
    p = subprocess.run(cmd, input=data, capture_output=True, env=env2)
    if check and p.returncode != 0:
        raise Finding("%s が失敗しました: %s" % (os.path.basename(cmd[0]),
                                            p.stderr.decode(errors="replace").strip()))
    return p


class TempKeyring:
    """A throwaway GNUPGHOME holding only the profile's public keys.

    Encrypting and checking here means the user's gpg.conf (default-recipient,
    encrypt-to, compression) and keyring can never change what gets written."""

    def __init__(self, asc_bytes):
        self.asc = asc_bytes

    def __enter__(self):
        self.home = tempfile.mkdtemp(prefix="sealed-gnupg-")
        os.chmod(self.home, 0o700)
        run([gpg_bin(), "--homedir", self.home, "--batch", "--no-options", "--import"],
            data=self.asc)
        return self

    def gpg(self, *args, data=None, check=True):
        return run([gpg_bin(), "--homedir", self.home, "--batch", "--no-options",
                    "--no-autostart"] + list(args), data=data, check=check)

    def __exit__(self, *exc):
        if shutil.which("gpgconf"):
            subprocess.run(["gpgconf", "--homedir", self.home, "--kill", "all"],
                           capture_output=True)
        shutil.rmtree(self.home, ignore_errors=True)


def recipient_keyids(kr, fprs):
    """Map each primary fingerprint to the set of its usable encryption key ids."""
    out = kr.gpg("--with-colons", "--list-keys").stdout.decode()
    result, cur = {}, None
    pending = None
    for line in out.splitlines():
        f = line.split(":")
        if f[0] in ("pub", "sub"):
            pending = f
        elif f[0] == "fpr" and pending is not None:
            if pending[0] == "pub":
                cur = f[9]
                result.setdefault(cur, set())
            usable = pending[1] not in ("r", "e", "i", "d")
            if usable and "e" in pending[11] and cur:
                result[cur].add(pending[4].upper())
            pending = None
    missing = [x for x in fprs if x not in result]
    if missing:
        raise Precondition("recipients.asc に無い鍵が .sealed.json にあります: %s" % ", ".join(missing))
    empty = [x for x in fprs if not result[x]]
    if empty:
        raise Precondition("暗号化に使える (失効・期限切れでない) 副鍵がありません: %s" % ", ".join(empty))
    return {x: result[x] for x in fprs}


# ---------- profile ----------

def load_profile(d):
    p = os.path.join(d, PROFILE)
    k = os.path.join(d, KEYS)
    if not (os.path.isfile(p) and os.path.isfile(k)):
        raise Precondition("%s に %s と %s がありません (init を先に)" % (d, PROFILE, KEYS))
    prof = json.load(open(p))
    for key in ("recipients",) + tuple(DEFAULTS):
        if key not in prof:
            raise Precondition("%s に %s がありません" % (PROFILE, key))
    if not re.fullmatch(r"[A-Za-z0-9._-]+", prof["file"]):
        raise Precondition("file 名は英数字と . _ - だけにしてください: %r" % prof["file"])
    return prof, open(k, "rb").read()


def cmd_init(a):
    asc = open(a.recipient_key, "rb").read()
    with TempKeyring(asc) as kr:
        out = kr.gpg("--with-colons", "--list-keys").stdout.decode()
        fprs, prev = [], None
        for line in out.splitlines():
            f = line.split(":")
            if f[0] == "fpr" and prev == "pub":
                fprs.append(f[9])
            prev = f[0]
        if not fprs:
            raise Precondition("%s に公開鍵がありません" % a.recipient_key)
        if b"PRIVATE KEY" in asc:
            raise Finding("%s に秘密鍵が入っています。公開鍵だけを渡してください" % a.recipient_key)
        recipient_keyids(kr, fprs)
    os.makedirs(a.dir, exist_ok=True)
    prof = {"version": 1, "recipients": fprs, "block": a.block, "file": a.file,
            "branch": a.branch, "message": a.message}
    with open(os.path.join(a.dir, PROFILE), "w") as fh:
        json.dump(prof, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(a.dir, KEYS), "wb") as fh:
        fh.write(asc)
    print("init: %s (宛先 %d 件: %s)" % (a.dir, len(fprs), ", ".join(fprs)))
    return 0


# ---------- pack / unpack ----------

def load_deny(path):
    if not path:
        return []
    words = []
    for line in open(path, encoding="utf-8"):
        w = line.strip()
        if w and not w.startswith("#"):
            words.append(w)
    return words


def collect_source(src, deny):
    """[(rel, bytes or None for a directory)] in a fixed order; refuses links, specials, deny hits."""
    if not os.path.isdir(src):
        raise Precondition("ディレクトリではありません: %s" % src)
    entries, hits = [], []
    for root, dirs, files in os.walk(src):
        dirs.sort()
        for name in sorted(dirs + files):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, src).replace(os.sep, "/")
            if os.path.islink(full):
                raise Finding("シンボリックリンクは入れられません: %s" % rel)
            if os.path.isdir(full):
                entries.append((rel, None))
            elif os.path.isfile(full):
                content = open(full, "rb").read()
                entries.append((rel, content))
                if deny_hit(deny, rel.encode("utf-8"), content):
                    hits.append(rel)
            else:
                raise Finding("通常のファイルではありません: %s" % rel)
    if hits:
        # Never echo the word itself: the deny list is as sensitive as the data.
        raise Finding("禁止語を含むファイルがあります (%d 件): %s" % (len(hits), ", ".join(hits)))
    if not any(c is not None for _, c in entries):
        raise Finding("ファイルが 1 つもありません: %s" % src)
    return sorted(entries)


def deny_hit(deny, *blobs):
    return any(w.encode("utf-8") in b for w in deny for b in blobs)


def canon(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def record_hash(rec):
    return hashlib.sha256(canon({k: v for k, v in rec.items() if k != "hash"})).hexdigest()


def verify_chain(log):
    """Raise Finding unless records are numbered 1..n, each hash is right and links to the last."""
    prev = ""
    for i, r in enumerate(log, 1):
        if r.get("seq") != i:
            raise Finding("版の記録の番号が連続していません (%s 番目が #%s)" % (i, r.get("seq")))
        if r.get("hash") != record_hash(r):
            raise Finding("版の記録 #%d が書き換えられています" % i)
        if r.get("prev") != prev:
            raise Finding("版の記録 #%d が前の版とつながっていません" % i)
        prev = r["hash"]


def read_sender_log(prof_dir):
    path = os.path.join(prof_dir, SENDER_LOG)
    if not os.path.exists(path):
        return []
    log = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    verify_chain(log)
    return log


def new_record(log, entries, a, prof):
    prev = log[-1] if log else None
    rec = {
        "seq": prev["seq"] + 1 if prev else 1,
        "message": a.message or "",
        "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "sender": a.sender or prof.get("sender", ""),
        "source_rev": a.source_rev or "",
        "files": [{"path": rel, "size": len(c), "sha256": hashlib.sha256(c).hexdigest()}
                  for rel, c in entries if c is not None],
        "prev": prev["hash"] if prev else "",
    }
    rec["hash"] = record_hash(rec)
    return rec


def build_payload(entries, log):
    """Deterministic tar.gz: data/<files> plus meta/log.jsonl (every record, the last is this one)."""
    items = [("data", None)] + [("data/" + rel, c) for rel, c in entries]
    items += [("meta", None),
              ("meta/log.jsonl", b"".join(canon(r) + b"\n" for r in log))]
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, content in items:
                ti = tarfile.TarInfo(name)
                ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = 0, 0, 0, "", ""
                if content is None:
                    ti.type, ti.mode = tarfile.DIRTYPE, 0o755
                    tar.addfile(ti)
                else:
                    ti.size, ti.mode = len(content), 0o644
                    tar.addfile(ti, io.BytesIO(content))
    return raw.getvalue()


def read_payload(payload):
    """-> (tarfile bytes, log records). Refuses anything outside data/ and meta/."""
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        log = None
        for m in tar.getmembers():
            if m.name not in ("data", "meta") and not m.name.startswith(("data/", "meta/")):
                raise Finding("中身に想定外の要素があります: %s" % m.name)
            if m.name == "meta/log.jsonl":
                log = [json.loads(l) for l in tar.extractfile(m).read().decode().splitlines() if l]
    if not log:
        raise Finding("中身に版の記録 (meta/log.jsonl) がありません")
    verify_chain(log)
    return log


def data_files(payload):
    """{path: bytes} of the data/ part, for diff --content."""
    out = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        for m in tar.getmembers():
            if m.isfile() and m.name.startswith("data/"):
                out[m.name[5:]] = tar.extractfile(m).read()
    return out


def frame(payload, block):
    body = MAGIC + struct.pack(">Q", len(payload)) + payload
    size = -(-len(body) // block) * block
    return body + b"\0" * (size - len(body))


def unframe(data):
    if not data.startswith(MAGIC) or len(data) < 16:
        raise Finding("復号した中身が sealed の形式ではありません")
    n = struct.unpack(">Q", data[8:16])[0]
    if 16 + n > len(data) or data[16 + n:].strip(b"\0"):
        raise Finding("復号した中身の長さが合いません")
    return data[16:16 + n]


# ---------- check ----------

def walk_packets(data):
    """Walk the top-level OpenPGP packets of `data` byte by byte, to the very end.

    gpg --list-packets stops at the first packet it cannot decrypt, so anything
    appended after the ciphertext would go unseen; this walk does not stop.
    Returns [(tag, body_or_None)]; the body is kept only for tag 1 (PKESK)."""
    out, i, n = [], 0, len(data)
    while i < n:
        b = data[i]
        if not b & 0x80:
            raise Finding("OpenPGP の packet ではないバイトがあります (offset %d, 平文のおそれ)" % i)
        i += 1
        if b & 0x40:  # new format
            tag, body, more = b & 0x3F, bytearray(), True
            while more:
                if i >= n:
                    raise Finding("packet が途中で切れています")
                l1 = data[i]
                if l1 < 192:
                    ln, i, more = l1, i + 1, False
                elif l1 < 224:
                    if i + 1 >= n:
                        raise Finding("packet が途中で切れています")
                    ln, i, more = ((l1 - 192) << 8) + data[i + 1] + 192, i + 2, False
                elif l1 == 255:
                    if i + 4 >= n:
                        raise Finding("packet が途中で切れています")
                    ln, i, more = struct.unpack(">I", data[i + 1:i + 5])[0], i + 5, False
                else:  # partial body length
                    ln, i = 1 << (l1 & 0x1F), i + 1
                if i + ln > n:
                    raise Finding("packet が途中で切れています")
                if tag == 1:
                    body += data[i:i + ln]
                i += ln
        else:  # old format
            tag, lt = (b >> 2) & 0x0F, b & 0x03
            if lt == 3:
                raise Finding("長さ不定の packet は受け付けません")
            w = (1, 2, 4)[lt]
            if i + w > n:
                raise Finding("packet が途中で切れています")
            ln = int.from_bytes(data[i:i + w], "big")
            i += w
            if i + ln > n:
                raise Finding("packet が途中で切れています")
            body = data[i:i + ln] if tag == 1 else None
            i += ln
        out.append((tag, bytes(body) if tag == 1 else None))
    return out


def check_bytes(data, prof, asc):
    """Raise Finding unless `data` is gpg ciphertext to exactly the profile's recipients."""
    if not data:
        raise Finding("空のファイルです")
    pk = walk_packets(data)
    tags = [t for t, _ in pk]
    bad = [t for t in tags if t != 1 and t not in ENC_TAGS]
    if bad:
        # 3 = symmetric, 8 = compressed, 11 = literal (plaintext), 2 = signature ...
        raise Finding("暗号化されていない、または公開鍵暗号でない packet があります: tag %s"
                      % sorted(set(bad)))
    if not tags or tags[-1] not in ENC_TAGS or sum(t in ENC_TAGS for t in tags) != 1:
        raise Finding("暗号化データの packet が末尾にちょうど 1 つ、という形ではありません")
    got = set()
    for t, body in pk:
        if t != 1:
            continue
        if len(body) < 10 or body[0] != 3:
            raise Finding("未対応の宛先 packet です (version %s)" % (body[0] if body else "?"))
        got.add(body[1:9].hex().upper())
    if "0000000000000000" in got:
        raise Finding("宛先が隠されています (throw-keyids)。宛先を確かめられません")
    with TempKeyring(asc) as kr:
        want = recipient_keyids(kr, prof["recipients"])
    for fpr, ids in want.items():
        if not got & ids:
            raise Finding("宛先 %s 宛てになっていません" % fpr)
    extra = got - set().union(*want.values())
    if extra:
        raise Finding("想定外の宛先があります: %s" % ", ".join(sorted(extra)))
    return pk


def cmd_check(a):
    prof, asc = load_profile(a.profile)
    bad = 0
    for f in a.files:
        try:
            check_bytes(open(f, "rb").read(), prof, asc)
            print("check: OK %s" % f)
        except Finding as e:
            print("check: NG %s: %s" % (f, e), file=sys.stderr)
            bad += 1
    if bad:
        raise Finding("%d 件が宛先 %d 件への暗号文ではありません" % (bad, len(prof["recipients"])))
    return 0


def git_read(repo, spec):
    return run(["git", "-C", repo, "show", spec]).stdout


def git_paths(repo, prefix, staged, rev):
    """Paths under prefix in the index (staged) or in a revision's tree."""
    prefix = prefix.rstrip("/") + "/"
    if staged:
        out = run(["git", "-C", repo, "ls-files", "-z", "--cached", "--", prefix]).stdout
    else:
        out = run(["git", "-C", repo, "ls-tree", "-r", "-z", "--name-only", rev, "--", prefix]).stdout
    return [x.decode() for x in out.split(b"\0") if x]


def cmd_check_git(a):
    """Everything under --path must be the profile or ciphertext to the profile's recipients."""
    if not shutil.which("git"):
        raise Precondition("git が見つかりません")
    if run(["git", "-C", a.repo, "rev-parse", "--git-dir"], check=False).returncode != 0:
        raise Precondition("git のリポジトリではありません: %s" % a.repo)
    spec = (lambda p: ":" + p) if a.staged else (lambda p: "%s:%s" % (a.rev, p))
    paths = git_paths(a.repo, a.path, a.staged, a.rev)
    prefix = a.path.rstrip("/") + "/"
    if a.profile:
        prof, asc = load_profile(a.profile)
    else:
        if prefix + PROFILE not in paths or prefix + KEYS not in paths:
            if not paths:
                print("check-git: %s の下に何もありません" % prefix)
                return 0
            raise Finding("%s に %s と %s がありません" % (prefix, PROFILE, KEYS))
        prof = json.loads(git_read(a.repo, spec(prefix + PROFILE)))
        asc = git_read(a.repo, spec(prefix + KEYS))
    bad, ok = [], 0
    for path in paths:
        if path in (prefix + PROFILE, prefix + KEYS):
            continue
        if not path.endswith(".gpg"):
            bad.append("%s: .gpg ではないファイル" % path)
            continue
        try:
            check_bytes(git_read(a.repo, spec(path)), prof, asc)
            ok += 1
        except Finding as e:
            bad.append("%s: %s" % (path, e))
    where = "index" if a.staged else a.rev
    for b in bad:
        print("check-git: NG %s" % b, file=sys.stderr)
    if bad:
        raise Finding("%s の %s に暗号文でないものが %d 件あります" % (where, prefix, len(bad)))
    print("check-git: OK %s の %s (暗号文 %d 件)" % (where, prefix, ok))
    return 0


# ---------- publish ----------

def encrypt(payload, prof, asc):
    with TempKeyring(asc) as kr:
        args = ["--trust-model", "always", "--compress-algo", "none", "--no-throw-keyids",
                "--encrypt", "--output", "-"]
        for f in prof["recipients"]:
            args[0:0] = ["--recipient", f]
        return kr.gpg(*args, data=payload).stdout


def git(repo, *args, data=None, env=None):
    e = {"GIT_AUTHOR_NAME": FIXED_AUTHOR["name"], "GIT_AUTHOR_EMAIL": FIXED_AUTHOR["email"],
         "GIT_AUTHOR_DATE": FIXED_AUTHOR["date"], "GIT_COMMITTER_NAME": FIXED_AUTHOR["name"],
         "GIT_COMMITTER_EMAIL": FIXED_AUTHOR["email"], "GIT_COMMITTER_DATE": FIXED_AUTHOR["date"]}
    if env:
        e.update(env)
    return run(["git", "-C", repo] + list(args), data=data, env=e)


def to_git(repo, files, prof, push_remote):
    lines = []
    for name in sorted(files):
        sha = git(repo, "hash-object", "-w", "--stdin", data=files[name]).stdout.decode().strip()
        lines.append("100644 blob %s\t%s" % (sha, name))
    tree = git(repo, "mktree", data=("\n".join(lines) + "\n").encode()).stdout.decode().strip()
    commit = git(repo, "commit-tree", tree, "-m", prof["message"]).stdout.decode().strip()
    git(repo, "update-ref", "refs/heads/%s" % prof["branch"], commit)
    if push_remote:
        git(repo, "push", "--force", push_remote, "%s:refs/heads/%s" % (commit, prof["branch"]))
    return commit


def gh_api(method, path, body=None, raw=False):
    gh = shutil.which("gh")
    if not gh:
        raise Precondition("gh が見つかりません")
    cmd = [gh, "api", "-X", method, path]
    if raw:
        cmd += ["-H", "Accept: application/vnd.github.raw"]
    if body is not None:
        cmd += ["--input", "-"]
    p = run(cmd, data=json.dumps(body).encode() if body is not None else None, check=False)
    return p


def gh_json(method, path, body=None):
    p = gh_api(method, path, body)
    if p.returncode != 0:
        raise Finding("GitHub API %s %s が失敗しました: %s %s" % (
            method, path, p.stdout.decode(errors="replace")[:300],
            p.stderr.decode(errors="replace").strip()))
    return json.loads(p.stdout or b"{}")


def to_github(slug, files, prof):
    base = "repos/%s" % slug
    branch = prof["branch"]
    tree = []
    for name in sorted(files):
        b = gh_api("POST", base + "/git/blobs",
                   {"content": base64.b64encode(files[name]).decode(), "encoding": "base64"})
        if b.returncode != 0 and b"empty" in (b.stdout + b.stderr).lower():
            # The Git Data API refuses an empty repository; seed it once via the contents API.
            gh_json("PUT", base + "/contents/" + PROFILE,
                    {"message": prof["message"], "branch": branch,
                     "content": base64.b64encode(files[PROFILE]).decode()})
            b = gh_api("POST", base + "/git/blobs",
                       {"content": base64.b64encode(files[name]).decode(), "encoding": "base64"})
        if b.returncode != 0:
            raise Finding("blob の作成に失敗しました: %s" % b.stdout.decode(errors="replace")[:300])
        tree.append({"path": name, "mode": "100644", "type": "blob",
                     "sha": json.loads(b.stdout)["sha"]})
    t = gh_json("POST", base + "/git/trees", {"tree": tree})
    c = gh_json("POST", base + "/git/commits",
                {"message": prof["message"], "tree": t["sha"], "parents": [],
                 "author": FIXED_AUTHOR, "committer": FIXED_AUTHOR})
    p = gh_api("PATCH", base + "/git/refs/heads/" + branch, {"sha": c["sha"], "force": True})
    if p.returncode != 0:
        gh_json("POST", base + "/git/refs", {"ref": "refs/heads/" + branch, "sha": c["sha"]})
    return c["sha"]


def cmd_publish(a):
    prof, asc = load_profile(a.profile)
    deny = load_deny(a.deny)
    entries = collect_source(a.src, deny)
    if deny_hit(deny, *(x.encode("utf-8") for x in (a.message or "", a.sender or "",
                                                     a.source_rev or ""))):
        raise Finding("メッセージ・送り手・元データの版のどれかに禁止語があります")
    log = read_sender_log(a.profile)
    rec = new_record(log, entries, a, prof)
    payload = frame(build_payload(entries, log + [rec]), prof["block"])
    ct = encrypt(payload, prof, asc)
    check_bytes(ct, prof, asc)  # the gate: nothing leaves unless this passes
    files = {PROFILE: open(os.path.join(a.profile, PROFILE), "rb").read(),
             KEYS: asc, prof["file"]: ct}
    if a.dry_run:
        print("publish: dry-run OK (版 #%d, %d bytes の暗号文, 送信なし)" % (rec["seq"], len(ct)))
        return 0
    if a.to_git:
        sha = to_git(a.to_git, files, prof, a.push)
    else:
        sha = to_github(a.to_github, files, prof)
    with open(os.path.join(a.profile, SENDER_LOG), "ab") as fh:
        fh.write(canon(rec) + b"\n")
    print("publish: OK 版 #%d -> %s (%d bytes, 親なしコミット %s)" % (
        rec["seq"], a.to_git or a.to_github, len(ct), sha[:12]))
    return 0


def cmd_seal(a):
    """File mode: write the sealed directory to one file; git (not a sender log) keeps history."""
    prof, asc = load_profile(a.profile)
    deny = load_deny(a.deny)
    entries = collect_source(a.src, deny)
    if deny_hit(deny, *(x.encode("utf-8") for x in (a.message or "", a.sender or "",
                                                     a.source_rev or ""))):
        raise Finding("メッセージ・送り手・元データの版のどれかに禁止語があります")
    if os.path.exists(a.out) and not a.force:
        raise Finding("%s は既にあります (上書きするなら --force)" % a.out)
    rec = new_record([], entries, a, prof)
    ct = encrypt(frame(build_payload(entries, [rec]), prof["block"]), prof, asc)
    check_bytes(ct, prof, asc)  # the gate: nothing is written unless this passes
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tmp = a.out + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(ct)
    os.replace(tmp, a.out)
    print("seal: OK -> %s (%d bytes)" % (a.out, len(ct)))
    return 0


# ---------- fetch / open / close ----------

def cmd_fetch(a):
    os.makedirs(a.out, exist_ok=True)
    names = [PROFILE, KEYS]
    got = {}
    if a.from_git:
        ref = "refs/heads/%s" % a.branch
        if a.from_git_remote:
            run(["git", "-C", a.from_git, "fetch", "--force", a.from_git_remote,
                 "%s:%s" % (ref, ref)])
        def read(name):
            return run(["git", "-C", a.from_git, "show", "%s:%s" % (ref, name)]).stdout
    else:
        def read(name):
            p = gh_api("GET", "repos/%s/contents/%s?ref=%s" % (a.from_github, name, a.branch),
                       raw=True)
            if p.returncode != 0:
                raise Finding("取得に失敗しました: %s" % name)
            return p.stdout
    for n in names:
        got[n] = read(n)
    prof = json.loads(got[PROFILE])
    got[prof["file"]] = read(prof["file"])
    check_bytes(got[prof["file"]], prof, got[KEYS])  # junk is neither stored nor archived
    for n, data in got.items():
        with open(os.path.join(a.out, n), "wb") as fh:
            fh.write(data)
    arc = os.path.join(a.out, ARCHIVE)
    os.makedirs(arc, exist_ok=True)
    name = hashlib.sha256(got[prof["file"]]).hexdigest()[:16] + ".gpg"
    new = not os.path.exists(os.path.join(arc, name))
    if new:
        with open(os.path.join(arc, name), "wb") as fh:
            fh.write(got[prof["file"]])
    print("fetch: OK -> %s (%s)" % (a.out, "新しい版を保管" if new else "前回と同じ版"))
    return 0


def default_open_dir(prof_dir):
    rt = os.environ.get("XDG_RUNTIME_DIR")
    if not rt or not os.path.isdir(rt):
        raise Precondition("XDG_RUNTIME_DIR (tmpfs) がありません。--to で展開先を明示してください")
    name = os.path.basename(os.path.abspath(prof_dir)) or "default"
    return os.path.join(rt, "sealed", name)


def decrypt(ct, prof, asc):
    check_bytes(ct, prof, asc)
    p = run([gpg_bin(), "--decrypt", "--output", "-"], data=ct, check=False)
    if p.returncode != 0:
        err = p.stderr.decode(errors="replace")
        if "No secret key" in err:
            raise Precondition("この環境には復号の鍵がありません。鍵を探したり再試行したりせず止まります")
        raise Finding("復号に失敗しました: %s" % err.strip())
    return unframe(p.stdout)


def archive_index(prof_dir, prof, asc):
    """{seq: path} of every archived ciphertext, decrypting only those not yet indexed.

    The index keeps version numbers only; messages stay inside the ciphertexts."""
    arc = os.path.join(prof_dir, ARCHIVE)
    if not os.path.isdir(arc):
        return {}
    ipath = os.path.join(arc, INDEX)
    idx = json.load(open(ipath)) if os.path.exists(ipath) else {}
    changed = False
    for name in sorted(os.listdir(arc)):
        if name.endswith(".gpg") and name not in idx:
            log = read_payload(decrypt(open(os.path.join(arc, name), "rb").read(), prof, asc))
            idx[name], changed = log[-1]["seq"], True
    for name in [n for n in idx if not os.path.exists(os.path.join(arc, n))]:
        del idx[name]
        changed = True
    if changed:
        with open(ipath, "w") as fh:
            json.dump(idx, fh, indent=1, sort_keys=True)
    return {seq: os.path.join(arc, n) for n, seq in idx.items()}


def latest_log(prof_dir, prof, asc):
    idx = archive_index(prof_dir, prof, asc)
    if not idx:
        raise Precondition("保管された版がありません (fetch を先に)")
    return idx, read_payload(decrypt(open(idx[max(idx)], "rb").read(), prof, asc))


def cmd_open(a):
    prof, asc = load_profile(a.profile)
    if a.version is not None:
        idx = archive_index(a.profile, prof, asc)
        if a.version not in idx:
            raise Precondition("版 #%d のデータは手元にありません" % a.version)
        path = idx[a.version]
    else:
        path = a.file or os.path.join(a.profile, prof["file"])
    payload = decrypt(open(path, "rb").read(), prof, asc)
    log = read_payload(payload)
    dest = a.to or default_open_dir(a.profile)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest, mode=0o700)
    os.chmod(dest, 0o700)
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
            for m in tar.getmembers():
                if m.name.startswith("data/"):
                    tar.extract(m.replace(name=m.name[5:], deep=False), dest, filter="data")
    except tarfile.TarError as e:
        shutil.rmtree(dest, ignore_errors=True)
        raise Finding("展開を拒否しました (%s)" % e)
    print("open: OK 版 #%d -> %s (読み終えたら close)" % (log[-1]["seq"], dest))
    return 0


def changes(old, new):
    o = {f["path"]: f["sha256"] for f in (old or {}).get("files", [])}
    n = {f["path"]: f["sha256"] for f in new["files"]}
    return ([p for p in n if p not in o], [p for p in o if p not in n],
            [p for p in n if p in o and n[p] != o[p]])


def cmd_log(a):
    prof, asc = load_profile(a.profile)
    idx, log = latest_log(a.profile, prof, asc)
    prev = None
    for r in log:
        add, rem, mod = changes(prev, r)
        print("#%d  %s  %s  +%d -%d ~%d  %s  %s%s" % (
            r["seq"], r["created_at"], r["sender"] or "-", len(add), len(rem), len(mod),
            "データあり" if r["seq"] in idx else "データなし",
            r["message"] or "(メッセージなし)",
            ("  [%s]" % r["source_rev"]) if r["source_rev"] else ""))
        prev = r
    return 0


def cmd_diff(a):
    prof, asc = load_profile(a.profile)
    idx, log = latest_log(a.profile, prof, asc)
    by = {r["seq"]: r for r in log}
    for v in (a.old, a.new):
        if v not in by:
            raise Precondition("版 #%d の記録がありません" % v)
    add, rem, mod = changes(by[a.old], by[a.new])
    for tag, paths in (("A", add), ("D", rem), ("M", mod)):
        for p in sorted(paths):
            print("%s %s" % (tag, p))
    if not a.content:
        return 0
    for v in (a.old, a.new):
        if v not in idx:
            raise Precondition("版 #%d のデータは手元にありません (--content には両方の版が要ります)" % v)
    fo = data_files(decrypt(open(idx[a.old], "rb").read(), prof, asc))
    fn = data_files(decrypt(open(idx[a.new], "rb").read(), prof, asc))
    for p in sorted(add + rem + mod):
        try:
            lo = fo.get(p, b"").decode("utf-8").splitlines(keepends=True)
            ln = fn.get(p, b"").decode("utf-8").splitlines(keepends=True)
        except UnicodeDecodeError:
            print("(バイナリ) %s" % p)
            continue
        sys.stdout.writelines(difflib.unified_diff(lo, ln, "#%d/%s" % (a.old, p),
                                                   "#%d/%s" % (a.new, p)))
    return 0


def cmd_prune(a):
    prof, asc = load_profile(a.profile)
    if a.keep < 1:
        raise Precondition("--keep は 1 以上にしてください")
    idx = archive_index(a.profile, prof, asc)
    gone = sorted(idx)[:-a.keep]
    for v in gone:
        os.remove(idx[v])
    archive_index(a.profile, prof, asc)
    print("prune: %d 版を削除、%d 版を保管" % (len(gone), len(idx) - len(gone)))
    return 0


def cmd_close(a):
    dest = a.to or default_open_dir(a.profile)
    if os.path.exists(dest):
        shutil.rmtree(dest)
        print("close: 削除しました %s" % dest)
    else:
        print("close: 開いていません %s" % dest)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sealed.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init")
    s.add_argument("dir")
    s.add_argument("--recipient-key", required=True)
    s.add_argument("--block", type=int, default=DEFAULTS["block"])
    s.add_argument("--file", default=DEFAULTS["file"])
    s.add_argument("--branch", default=DEFAULTS["branch"])
    s.add_argument("--message", default=DEFAULTS["message"])
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("publish")
    s.add_argument("src")
    s.add_argument("--profile", required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--to-git")
    g.add_argument("--to-github")
    s.add_argument("--push", metavar="REMOTE")
    s.add_argument("--deny")
    s.add_argument("-m", "--message", default="")
    s.add_argument("--sender", default="")
    s.add_argument("--source-rev", default="")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_publish)

    s = sub.add_parser("seal")
    s.add_argument("src")
    s.add_argument("--profile", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--force", action="store_true")
    s.add_argument("--deny")
    s.add_argument("-m", "--message", default="")
    s.add_argument("--sender", default="")
    s.add_argument("--source-rev", default="")
    s.set_defaults(fn=cmd_seal)

    s = sub.add_parser("check")
    s.add_argument("files", nargs="+", metavar="file")
    s.add_argument("--profile", required=True)
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("check-git")
    s.add_argument("--path", required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--staged", action="store_true")
    g.add_argument("--rev")
    s.add_argument("--repo", default=".")
    s.add_argument("--profile")
    s.set_defaults(fn=cmd_check_git)

    s = sub.add_parser("fetch")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--from-git")
    g.add_argument("--from-github")
    s.add_argument("--from-git-remote", metavar="REMOTE")
    s.add_argument("--branch", default=DEFAULTS["branch"])
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_fetch)

    s = sub.add_parser("open")
    s.add_argument("--profile", required=True)
    g = s.add_mutually_exclusive_group()
    g.add_argument("--file")
    g.add_argument("--version", type=int)
    s.add_argument("--to")
    s.set_defaults(fn=cmd_open)

    s = sub.add_parser("log")
    s.add_argument("--profile", required=True)
    s.set_defaults(fn=cmd_log)

    s = sub.add_parser("diff")
    s.add_argument("old", type=int)
    s.add_argument("new", type=int)
    s.add_argument("--profile", required=True)
    s.add_argument("--content", action="store_true")
    s.set_defaults(fn=cmd_diff)

    s = sub.add_parser("prune")
    s.add_argument("--profile", required=True)
    s.add_argument("--keep", type=int, required=True)
    s.set_defaults(fn=cmd_prune)

    s = sub.add_parser("close")
    s.add_argument("--profile", default=".")
    s.add_argument("--to")
    s.set_defaults(fn=cmd_close)

    a = ap.parse_args(argv)
    if a.cmd == "init" and a.block < 512:
        print("sealed: --block は 512 以上にしてください", file=sys.stderr)
        return 2
    try:
        return a.fn(a)
    except Finding as e:
        print("sealed: NG: %s" % e, file=sys.stderr)
        return 1
    except Precondition as e:
        print("sealed: 前提が足りません: %s" % e, file=sys.stderr)
        return 2
    except tarfile.TarError as e:
        print("sealed: NG: 中身を読めません: %s" % e, file=sys.stderr)
        return 1
    except (OSError, json.JSONDecodeError) as e:
        print("sealed: 前提が足りません: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
