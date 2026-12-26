#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48", "pyyaml"]
# ///
"""claude.ai のスキル画面へ、変わったスキルだけを zip にして順にアップロードする（試作）。

梱包と検証は tools/pack-desktop.py の関数をそのまま使う。このスクリプトが足すのは
  - 「claude.ai にアップロード済み」の台帳（内容ハッシュ）による差分判定
  - Playwright による画面操作
の 2 つだけ。画面で触る要素（セレクタ）は tools/sync-claude-ai-ui.yaml に分けてあり、
claude.ai の画面が変わったら本体ではなくそちらを直す（--ui で別ファイルも試せる）。

ログインは利用者が手で行う。パスワードはこのスクリプトを一切通らない。
ログイン状態は専用の Chrome プロファイル（既定 ~/.local/state/claude-skill-sync/profile）
に残り、以後の実行はそれを使う。

使い方（リポジトリ直下で）:
  uv run tools/sync-claude-ai.py login            # ブラウザが開く → 手でログイン → Enter
  uv run tools/sync-claude-ai.py plan             # 差分の一覧だけ表示（ブラウザは開かない）
  uv run tools/sync-claude-ai.py probe            # スキル画面のスクショ・ボタン一覧を保存（セレクタ調整用）
  uv run tools/sync-claude-ai.py push             # 一覧を見せて yes の確認後にアップロード
  uv run tools/sync-claude-ai.py baseline         # 既に手で上げた分を「アップロード済み」として記録
共通: --experimental / --only NAME（複数可） / --force（台帳を無視して上げ直す。旧名 --all）
      --display :N（ブラウザを出す画面。省略時は DISPLAY、空なら :2 = k16 の VNC。SSH から実行できる）
      --display xvfb（画面なし。Xvfb の仮想画面をその場で立てて使い、終わったら止める。VNC 不要）
  画面なしで回すとき:
    Chrome の headless は claude.ai の手前の Cloudflare の検証で止まるため使わない。
    --display xvfb は普通の Chrome を見えない仮想画面に出すので、検証は出ない（2026-12 時点で確認）。
    login だけは手でログインするので画面が要る。ログインが切れたら --display :2（VNC）で login し直す。
    --inspect も画面が要るので xvfb とは併用できない。Xvfb は apt の xvfb パッケージ。
  例: uv run tools/sync-claude-ai.py push --only doc-review --force   # 1 件だけ上げ直す
"""

from __future__ import annotations

import argparse
import atexit
import datetime as dt
import importlib.util
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "claude-skill-sync"
PROFILE_DIR = STATE_DIR / "profile"          # ログイン済み Chrome プロファイル（Cookie を含む）
LEDGER = STATE_DIR / "uploaded.json"          # アップロード済み台帳
OUT_DIR = REPO / "dist" / "claude-ai"         # zip とログ（/dist/ は git 管理外）
DEFAULT_DISPLAY = ":2"  # DISPLAY が空（SSH から実行）のときに使う画面。k16 の VNC (5902)
UI_FILE = REPO / "tools" / "sync-claude-ai-ui.yaml"  # 画面要素の候補。画面が変わったらここを直す

BASE_URL = "https://claude.ai"


# ---------------------------------------------------------------- pack-desktop.py の再利用
def load_packer():
    spec = importlib.util.spec_from_file_location("pack_desktop", REPO / "tools" / "pack-desktop.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def select_skills(pk, args) -> tuple[list[str], set[str]]:
    man = pk.load_manifest()
    problems = pk.check_manifest_covers_all(man)
    if problems:
        # 分類は人の判断なので止めずに警告だけ出す。未分類のスキルは --only を付けない限り対象外
        print("注意: manifest の分類漏れ（未分類は対象外）:\n  " + "\n  ".join(problems), file=sys.stderr)
    exp = set(man["experimental"])
    if args.only:
        excluded = set(man["excluded"])
        for n in args.only:
            if n in excluded:
                print(f"注意: {n} は manifest で excluded（--only 指定なので対象に含める）", file=sys.stderr)
        return list(args.only), exp
    names = list(man["viable"]) + (list(man["experimental"]) if args.experimental else [])
    return names, exp


# ---------------------------------------------------------------- 台帳
def load_ledger() -> dict:
    try:
        return json.loads(LEDGER.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {"skills": {}}


def save_ledger(ledger: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(LEDGER)


def build_plan(pk, names, exp, ledger, force_all) -> list[dict]:
    rows = []
    for n in names:
        h = pk.content_hash(n)
        prior = ledger["skills"].get(n, {}).get("content")
        status = "NEW" if prior is None else ("CHANGED" if prior != h else "unchanged")
        _, updated = pk.git_dates(n)
        rows.append({"name": n, "content": h, "status": status, "updated": updated,
                     "experimental": n in exp,
                     "todo": force_all or status != "unchanged"})
    # 新しく変わったものから流す（途中で止めても最新分が先に入る）
    rows.sort(key=lambda r: (r["updated"] if r["updated"] != "—" else ""), reverse=True)
    return rows


def print_plan(rows) -> list[dict]:
    todo = [r for r in rows if r["todo"]]
    print(f"\n対象 {len(rows)} 件のうち、アップロードするもの {len(todo)} 件（台帳: {LEDGER}）\n")
    print(f"  {'#':>3}  {'skill':28} {'状態':10} {'更新日':11} 種別")
    for i, r in enumerate(todo, 1):
        kind = "experimental" if r["experimental"] else ""
        print(f"  {i:>3}  {r['name']:28} {r['status']:10} {r['updated']:11} {kind}")
    skipped = len(rows) - len(todo)
    if skipped:
        print(f"\n  （変更なしで飛ばす: {skipped} 件）")
    return todo


# ---------------------------------------------------------------- ブラウザ
def open_context(p, headless=False):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(STATE_DIR, 0o700)
    return p.chromium.launch_persistent_context(
        str(PROFILE_DIR),
        channel="chrome",          # 入っている Google Chrome を使う（ブラウザの追加ダウンロード不要）
        headless=headless,
        viewport=None,
        # 自動操作のバナーで Google ログインが拒まれることがあるため外す
        ignore_default_args=["--enable-automation"],
        args=["--disable-blink-features=AutomationControlled"],
    )


XVFB_SCREEN = "1280x900x24"


def start_xvfb() -> str:
    """Xvfb を空いている画面番号で立て、終了時に止める。画面番号（":99" など）を返す。"""
    exe = shutil.which("Xvfb")
    if not exe:
        raise SystemExit("Xvfb が見つからない。sudo apt install xvfb で入れるか、--display :2（VNC）を使う")
    r, w = os.pipe()
    # -displayfd: 空いている番号を Xvfb 自身が選び、その番号を w に書く
    proc = subprocess.Popen([exe, "-displayfd", str(w), "-screen", "0", XVFB_SCREEN, "-nolisten", "tcp"],
                            pass_fds=(w,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(w)

    def stop():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    atexit.register(stop)
    # kill（SIGTERM）で止められても Xvfb を残さない
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    ready, _, _ = select.select([r], [], [], 10)
    num = os.read(r, 32).decode().strip() if ready else ""
    os.close(r)
    if not num.isdigit():
        stop()
        raise SystemExit("Xvfb が起動しなかった（10 秒待っても画面番号が返らない）")
    print(f"（Xvfb を :{num} に立てた。終了時に止める）", file=sys.stderr)
    return f":{num}"


def setup_display(display: str | None) -> None:
    """ブラウザを出す画面を決める。SSH から実行して DISPLAY が空のときは VNC の画面を使う。
    "xvfb" なら仮想画面をその場で立てる（画面なし）。"""
    xauth = Path.home() / ".Xauthority"  # Xvnc (tigervnc) が使う認証ファイル
    if display == "xvfb":
        os.environ["DISPLAY"] = start_xvfb()
        os.environ.pop("XAUTHORITY", None)   # 立てた Xvfb は認証なし（-nolisten tcp でローカルのみ）
    elif display:
        os.environ["DISPLAY"] = display
        # 画面を明示したら、元のシェルの XAUTHORITY（GNOME の :0 用など）は別の画面の
        # ものなので使わない。:2 の認証は ~/.Xauthority にある
        if xauth.exists():
            os.environ["XAUTHORITY"] = str(xauth)
        else:
            os.environ.pop("XAUTHORITY", None)
    elif not os.environ.get("DISPLAY"):
        os.environ["DISPLAY"] = DEFAULT_DISPLAY
        print(f"（DISPLAY が空なので {DEFAULT_DISPLAY} にブラウザを出す。VNC の画面で見える）", file=sys.stderr)
        # SSH のセッションには XAUTHORITY が無いことがある
        if not os.environ.get("XAUTHORITY") and xauth.exists():
            os.environ["XAUTHORITY"] = str(xauth)
    else:
        return
    # Wayland 側に出ないよう、X の画面を明示したときは Wayland の指定を外す
    os.environ.pop("WAYLAND_DISPLAY", None)


def first_page(ctx):
    return ctx.pages[0] if ctx.pages else ctx.new_page()


REQUIRED_UI_KEYS = ("skills_url", "login_url_markers", "add_button", "file_input", "skill_in_list")


def load_ui_spec(path: Path) -> dict:
    """画面要素の yaml を読む。必須の項目が欠けていればここで止める。"""
    try:
        spec = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        sys.exit(f"画面要素のファイルがない: {path}")
    missing = [k for k in REQUIRED_UI_KEYS if not spec.get(k)]
    if missing:
        sys.exit(f"{path} に必須の項目がない: {', '.join(missing)}")
    return spec


class UI:
    """yaml の候補リストをページ上の要素に解決する。"""

    def __init__(self, page, spec: dict):
        self.page = page
        self.spec = spec

    def _locator(self, cand: dict, name: str | None):
        def sub(s: str, as_regex: bool) -> str:
            if name is None:
                return s
            # {title}: claude.ai の表示名。doc-review は「Doc review」とも「doc-review」とも出るので、
            # 正規表現ではハイフンと空白の両方に当てる（大文字小文字は re.I で無視）
            if as_regex:
                title = "[- ]".join(re.escape(w) for w in name.split("-"))
            else:
                title = name.replace("-", " ")
            title_re = "[- ]".join(re.escape(w) for w in name.split("-"))
            s = s.replace("{title_re}", title_re)  # css の :text-matches() 用。常に正規表現の形
            return s.replace("{name}", re.escape(name) if as_regex else name).replace("{title}", title)

        p = self.page
        if "role" in cand:
            kw = {"name": re.compile(sub(cand["name"], True), re.I)} if "name" in cand else {}
            return p.get_by_role(cand["role"], **kw)
        if "text" in cand:
            return p.get_by_text(re.compile(sub(cand["text"], True), re.I))
        if "label" in cand:
            return p.get_by_label(re.compile(sub(cand["label"], True), re.I))
        if "css" in cand:
            return p.locator(sub(cand["css"], False))
        raise ValueError(f"候補の書き方が不正: {cand}")

    def find(self, key: str, timeout: float = 5.0, name: str | None = None, visible: bool = True):
        """key の候補のうち、最初に存在する（visible=True なら見えている）要素。無ければ None。"""
        cands = self.spec.get(key) or []
        deadline = time.monotonic() + timeout
        while True:
            for c in cands:
                loc = self._locator(c, name)
                try:
                    n = loc.count()
                except Exception:
                    continue
                for i in range(min(n, 5)):
                    el = loc.nth(i)
                    try:
                        if not visible or el.is_visible():
                            return el
                    except Exception:
                        pass
            if time.monotonic() >= deadline:
                return None
            self.page.wait_for_timeout(250)

    def first_of(self, keys: list[str], timeout: float, name: str | None = None):
        """keys のどれかが現れるまで待つ。(key, 要素) か (None, None)。"""
        deadline = time.monotonic() + timeout
        while True:
            for k in keys:
                el = self.find(k, timeout=0, name=name)
                if el is not None:
                    return k, el
            if time.monotonic() >= deadline:
                return None, None
            self.page.wait_for_timeout(300)


def on_login_page(page, spec) -> bool:
    return any(m in page.url for m in spec["login_url_markers"])


def is_logged_in(page, spec) -> bool:
    page.goto(f"{BASE_URL}/new", wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    return not on_login_page(page, spec)


def open_skills_page(page, ui: UI) -> None:
    page.goto(ui.spec["skills_url"], wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    if on_login_page(page, ui.spec):
        raise RuntimeError("ログインが切れている。login をやり直す")
    if ui.spec.get("page_ready") and ui.find("page_ready", timeout=20) is None:
        if on_login_page(page, ui.spec):
            raise RuntimeError("ログインが切れている。login をやり直す")
        print("（注意: page_ready が見つからない。続行する）", end=" ", flush=True)
    # 任意: 一覧をスキルだけに絞る切り替え（claude.ai の「プラグイン」画面の「Skills」など）
    if ui.spec.get("skills_tab"):
        tab = ui.find("skills_tab", timeout=10)
        if tab is None:
            print("（注意: skills_tab が見つからない。続行する）", end=" ", flush=True)
        else:
            tab.click()
            page.wait_for_timeout(2500)  # 一覧の読み込み（仮表示）が終わるのを待つ


def find_skill(page, ui: UI, name: str, timeout: float):
    """一覧からスキルの行を探す。search_box があれば、先にスキル名で絞り込む。"""
    if ui.spec.get("search_box"):
        box = ui.find("search_box", timeout=5)
        if box is not None:
            box.fill(name)
            page.wait_for_timeout(1500)
    return ui.find("skill_in_list", timeout=timeout, name=name)


def shot(page, log_dir: Path, label: str) -> Path:
    path = log_dir / f"{dt.datetime.now():%H%M%S}_{label}.png"
    page.screenshot(path=str(path), full_page=True)
    return path


def text_of(el) -> str:
    try:
        return el.inner_text().strip()[:200]
    except Exception:
        return "?"


def upload_one(page, ui: UI, zpath: Path, name: str, log_dir: Path, timeout: float = 30) -> None:
    def fail(label: str, msg: str):
        shot(page, log_dir, f"{name}_{label}")
        raise RuntimeError(f"{msg}（{ui_hint}）")

    ui_hint = "画面要素は sync-claude-ai-ui.yaml。probe で画面を確認する"
    open_skills_page(page, ui)
    existed = find_skill(page, ui, name, timeout=3) is not None
    if ui.spec.get("search_box"):
        page.reload(wait_until="domcontentloaded")  # 検索の絞り込みを外してから追加に進む
        page.wait_for_timeout(2000)

    # 1) 追加ボタン → （あれば）アップロード項目
    add = ui.find("add_button", timeout=10)
    if add is None:
        fail("no-add-button", "追加ボタンが見つからない（add_button）")
    add.click()
    item = ui.find("upload_menu_item", timeout=3)
    if item is not None:
        item.click()

    # 2) zip を渡す。DOM の input に直接入れるのを先に試し、無ければファイル選択を開く
    fin = ui.find("file_input", timeout=3, visible=False)
    if fin is not None:
        fin.set_input_files(str(zpath))
    else:
        btn = ui.find("choose_file_button", timeout=5)
        if btn is None:
            fail("no-file-input", "ファイルの入力欄も選択ボタンも見つからない（file_input / choose_file_button）")
        with page.expect_file_chooser(timeout=10_000) as fc:
            btn.click()
        fc.value.set_files(str(zpath))
    page.wait_for_timeout(1000)
    shot(page, log_dir, f"{name}_selected")

    # 確定ボタン。yaml に submit_button があるのに見つからなければ、押さずに待ち続けず止める
    if ui.spec.get("submit_button"):
        sub = ui.find("submit_button", timeout=10)
        if sub is None:
            fail("no-submit", "確定ボタンが見つからない（submit_button）")
        deadline = time.monotonic() + 10
        while not sub.is_enabled() and time.monotonic() < deadline:
            page.wait_for_timeout(300)
        if not sub.is_enabled():
            fail("submit-disabled", "確定ボタンが押せない状態のまま（ファイルが受け付けられていない可能性）")
        sub.click()
        print("（送信）", end=" ", flush=True)

    # 3) 結果待ち。同名スキルの置き換え確認が出たら承認する。
    #    完了メッセージが無い画面では、アップロードのページ（upload_form）が消えたことを完了とみなす
    # upload_form があるときは skill_in_list を待たない（アップロードのページのプレビューにも
    # スキル名が出るので、送信直後に誤って完了とみなし、ページを離れて送信を中断しかねない）
    use_list = not existed and not ui.spec.get("upload_form")
    keys = ["error", "replace_prompt", "success"] + (["skill_in_list"] if use_list else [])
    deadline = time.monotonic() + timeout
    key, el = None, None
    while time.monotonic() < deadline:
        key, el = ui.first_of(keys, timeout=0, name=name)
        if key is not None:
            break
        if ui.spec.get("upload_form") and ui.find("upload_form", timeout=0) is None:
            page.wait_for_timeout(1500)  # 画面の切り替わり直後に出るエラー・確認を拾う
            key, el = ui.first_of(["error", "replace_prompt"], timeout=0, name=name)
            key = key or "form-closed"
            break
        page.wait_for_timeout(300)
    if key is None:
        fail("no-result", f"送信後 {timeout:.0f} 秒たっても結果が分からない（success / upload_form）")
    if key == "replace_prompt":
        conf = ui.find("replace_confirm", timeout=5)
        if conf is None:
            fail("no-replace-confirm", "置き換え確認が出たが承認ボタンが無い（replace_confirm）")
        conf.click()
        key, el = ui.first_of(["error", "success"], timeout=timeout, name=name)
    if key == "error":
        fail("error", f"エラー表示: {text_of(el)}")

    # 4) 一覧に戻ってスキル名が見えることを確かめる（完了メッセージの有無に頼らない）
    open_skills_page(page, ui)
    if find_skill(page, ui, name, timeout=15) is None:
        fail("not-listed", "アップロード後の一覧にスキル名が見えない（skill_in_list）")
    if existed:
        print("（同名のスキルが元からあるため、一覧の確認では置き換わったかまでは分からない）", end=" ", flush=True)
    shot(page, log_dir, f"{name}_done")


# ---------------------------------------------------------------- サブコマンド
def cmd_login(args) -> int:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = open_context(p)
        page = first_page(ctx)
        page.goto(f"{BASE_URL}/login")
        print("開いたブラウザで claude.ai に手でログインしてください。")
        input("ログインが済んだらこの端末で Enter … ")
        ok = is_logged_in(page, load_ui_spec(args.ui))
        ctx.close()
    print(f"ログイン状態を保存しました: {PROFILE_DIR}" if ok else "ログインを確認できませんでした。もう一度 login を実行してください。")
    return 0 if ok else 1


def cmd_plan(args) -> int:
    pk = load_packer()
    names, exp = select_skills(pk, args)
    print_plan(build_plan(pk, names, exp, load_ledger(), args.force))
    return 0


def cmd_baseline(args) -> int:
    pk = load_packer()
    names, exp = select_skills(pk, args)
    rows = build_plan(pk, names, exp, load_ledger(), True)
    print_plan(rows)
    if input(f"\n上記 {len(rows)} 件を『現在の内容でアップロード済み』として台帳に記録しますか？ [yes/N] ").strip() != "yes":
        print("中止しました。")
        return 1
    ledger = load_ledger()
    now = dt.datetime.now().isoformat(timespec="seconds")
    for r in rows:
        ledger["skills"][r["name"]] = {"content": r["content"], "uploaded_at": now, "via": "baseline"}
    save_ledger(ledger)
    print(f"記録しました: {LEDGER}")
    return 0


def cmd_probe(args) -> int:
    from playwright.sync_api import sync_playwright
    log_dir = OUT_DIR / "probe"
    log_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = open_context(p)
        page = first_page(ctx)
        spec = load_ui_spec(args.ui)
        ui = UI(page, spec)
        requested = spec["skills_url"]
        open_skills_page(page, ui)          # page_ready と skills_tab まで本番と同じ手順
        page.wait_for_timeout(6000)         # 一覧の仮表示が消えるまで待つ
        print("URL:", page.url)
        (log_dir / "url.txt").write_text(f"requested: {requested}\nlanded:    {page.url}\n")
        shot(page, log_dir, "skills")
        # yaml の各項目がこの画面で見つかるか（ダイアログの中の項目は、開く前なので見つからなくてよい）
        print(f"画面要素（{args.ui.name}）の照合:")
        for key, cands in spec.items():
            if not isinstance(cands, list) or not cands or not isinstance(cands[0], dict) or key == "skill_in_list":
                continue
            el = ui.find(key, timeout=0, visible=(key != "file_input"))
            print(f"  {key:20} {'見つかった: ' + text_of(el)[:40] if el is not None else '—'}")
        # 押せる要素の一覧（セレクタ調整の材料）
        items = page.eval_on_selector_all(
            "button, [role=button], [role=menuitem], [role=radio], [role=tab], a, input[type=file]",
            """els => els.map(e => ({tag: e.tagName, role: e.getAttribute('role'),
                 aria: e.getAttribute('aria-label'), text: (e.innerText||'').trim().slice(0,60),
                 type: e.getAttribute('type'), href: e.getAttribute('href')}))""")
        (log_dir / "controls.json").write_text(json.dumps(items, indent=2, ensure_ascii=False))
        (log_dir / "page.html").write_text(page.content())
        # 追加ボタンを押して、出てくるメニューの項目を記録する（何も選ばず Esc で閉じる）
        add = ui.find("add_button", timeout=5)
        if add is not None:
            add.click()
            page.wait_for_timeout(1500)
            shot(page, log_dir, "add-menu")
            menu = page.eval_on_selector_all(
                "[role=menuitem], [role=menuitemradio], [role=option], [role=menu] button, [role=dialog] button, input[type=file]",
                """els => els.map(e => ({tag: e.tagName, role: e.getAttribute('role'),
                     aria: e.getAttribute('aria-label'), text: (e.innerText||'').trim().slice(0,80),
                     type: e.getAttribute('type'), accept: e.getAttribute('accept')}))""")
            (log_dir / "add_menu.json").write_text(json.dumps(menu, indent=2, ensure_ascii=False))
            item = ui.find("upload_menu_item", timeout=0)
            print(f"  追加メニュー: {len(menu)} 項目、upload_menu_item は "
                  f"{'見つかった: ' + text_of(item)[:40] if item is not None else '—'}")
            page.keyboard.press("Escape")
        else:
            print("  追加ボタン (add_button) が見つからず、メニューは記録していない")
        print(f"保存先: {log_dir}（スクショ / url.txt / controls.json / add_menu.json / page.html）")
        if args.inspect:
            print("Playwright Inspector を開きます。閉じると終了します。")
            page.pause()
        ctx.close()
    return 0


def cmd_push(args) -> int:
    pk = load_packer()
    names, exp = select_skills(pk, args)
    ledger = load_ledger()
    todo = print_plan(build_plan(pk, names, exp, ledger, args.force))
    if not todo:
        print("アップロードするものはありません。")
        return 0

    # --force を --only なしで使うと、台帳で済みのものまで全件上げ直すので、一度余分に確かめる
    if args.force and not args.only:
        print(f"\n注意: --force を --only なしで指定しています。台帳を無視して、対象 {len(todo)} 件を全部上げ直します。"
              "\n      特定のスキルだけなら --only NAME と組み合わせてください。")
        if input("全件の上げ直しでよいですか？ [yes/N] ").strip() != "yes":
            print("中止しました。")
            return 1

    # 確認を取ってから動く（ここで yes 以外なら何もしない）
    if input(f"\n上記 {len(todo)} 件を claude.ai に順にアップロードしますか？ [yes/N] ").strip() != "yes":
        print("中止しました。")
        return 1

    # 検証（strict）→ zip
    ok, report = pk.run_validator([r["name"] for r in todo])
    print(report)
    if not ok:
        print("検証エラーがあるのでアップロードしません。", file=sys.stderr)
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log_dir = OUT_DIR / f"run-{dt.datetime.now():%Y%m%d-%H%M%S}"
    log_dir.mkdir()
    zips = {r["name"]: pk.zip_skill(r["name"], OUT_DIR)[0] for r in todo}

    from playwright.sync_api import sync_playwright
    done = 0
    with sync_playwright() as p:
        ctx = open_context(p)
        page = first_page(ctx)
        spec = load_ui_spec(args.ui)
        ui = UI(page, spec)
        if not is_logged_in(page, spec):
            ctx.close()
            print("ログインしていません。先に login を実行してください。", file=sys.stderr)
            return 1
        for i, r in enumerate(todo, 1):
            n = r["name"]
            print(f"[{i}/{len(todo)}] {n} … ", end="", flush=True)
            try:
                upload_one(page, ui, zips[n], n, log_dir, args.timeout)
            except Exception as e:
                print(f"失敗: {e}")
                print(f"  ここで止めます。スクショ: {log_dir}")
                if args.inspect:
                    page.pause()
                break
            # 1 件ごとに台帳へ書く（途中で止まっても、次回は残りだけになる）
            ledger["skills"][n] = {"content": r["content"],
                                   "uploaded_at": dt.datetime.now().isoformat(timespec="seconds"),
                                   "via": "push"}
            save_ledger(ledger)
            done += 1
            print("OK")
        ctx.close()
    print(f"\n{done}/{len(todo)} 件をアップロードしました。ログ: {log_dir}")
    return 0 if done == len(todo) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="claude.ai へスキルを差分アップロードする（試作）")
    ap.add_argument("command", choices=["login", "plan", "probe", "push", "baseline"])
    ap.add_argument("--experimental", action="store_true", help="manifest の experimental も対象にする")
    ap.add_argument("--only", metavar="NAME", action="append", help="このスキルだけ（複数可）")
    ap.add_argument("--force", "--all", dest="force", action="store_true",
                    help="台帳を無視して上げ直す。--only と組み合わせて使う想定（--only なしは全件なので確認を一度挟む）")
    ap.add_argument("--display", metavar="DISP",
                    help=f"ブラウザを出す X の画面（例 :2）。xvfb なら仮想画面を立てて画面なしで動かす。"
                         f"省略時は DISPLAY、それも空なら {DEFAULT_DISPLAY}（k16 の VNC）")
    ap.add_argument("--ui", type=Path, default=UI_FILE,
                    help=f"画面要素の yaml（既定 {UI_FILE.relative_to(REPO)}）")
    ap.add_argument("--timeout", type=float, default=30, help="1 件の結果を待つ秒数（既定 30）")
    ap.add_argument("--inspect", action="store_true", help="probe 後・失敗時に Playwright Inspector で止める")
    args = ap.parse_args()
    if args.display == "xvfb" and args.command == "login":
        ap.error("login は手でログインするので画面が要る。--display :2（VNC）などで実行する")
    if args.display == "xvfb" and args.inspect:
        ap.error("--inspect は Inspector の画面を見るので xvfb とは併用できない")
    if args.command in ("login", "probe", "push"):
        setup_display(args.display)
    return {"login": cmd_login, "plan": cmd_plan, "probe": cmd_probe,
            "push": cmd_push, "baseline": cmd_baseline}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
