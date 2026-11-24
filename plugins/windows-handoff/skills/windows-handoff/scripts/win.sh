#!/bin/bash
# win.sh — WSL から Windows 側へファイルを渡す・開く・持ってくる。
#
#   win.sh put [--open] [--reveal] [--to DIR] FILE...   Windows のダウンロード（または DIR）へコピー
#   win.sh open [--copy] FILE|URL...                    Windows の既定アプリ／ブラウザで開く
#   win.sh reveal [FILE|DIR]                            エクスプローラで表示（既定はダウンロード）
#   win.sh ls [N]                                       ダウンロードの新しい順 N 件（既定 10）
#   win.sh get [--latest N] [NAME...] [--dest DIR]      ダウンロードから WSL へコピー（既定 cwd）
#   win.sh where                                        ダウンロードの場所（Windows と WSL の両方）
#
# 上書きはしない。同名があれば Windows と同じく "name (1).ext" にする。
# 環境変数: WIN_DOWNLOADS  ダウンロードの場所を WSL パスで上書き（テスト・移動済みのとき）
#           WIN_DRY_RUN=1  Windows 側のアプリを起動せず、起動するはずのコマンドを出す
# 終了コード: 0=成功 / 1=対象が無い・一部失敗 / 2=引数エラー・WSL でない・ダウンロードが見つからない
set -u

die2() { echo "win: $*" >&2; exit 2; }

is_wsl() {
  command -v wslpath >/dev/null 2>&1 || return 1
  grep -qi microsoft /proc/version 2>/dev/null || [ -n "${WSL_DISTRO_NAME:-}" ]
}

# Windows のコマンドは UNC の cwd を嫌うので /mnt/c から呼ぶ
wincmd() { ( cd /mnt/c 2>/dev/null || cd /; "$@" ) 2>/dev/null | tr -d '\r'; }

downloads_dir() {
  if [ -n "${WIN_DOWNLOADS:-}" ]; then printf '%s' "$WIN_DOWNLOADS"; return; fi
  is_wsl || die2 "WSL ではないようです（wslpath が無い）。Windows 側へは渡せません"
  local v
  # 移動済みのダウンロードにも追従する（User Shell Folders の Downloads GUID）
  v="$(wincmd reg.exe query 'HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' \
        /v '{374DE290-123F-4565-9164-39C4925E467B}' | sed -n 's/.*REG_EXPAND_SZ[[:space:]]*//p' | head -1)"
  case "$v" in *%*%*) v="$(wincmd cmd.exe /c "echo $v")";; esac
  [ -n "$v" ] || v="$(wincmd cmd.exe /c 'echo %USERPROFILE%')\\Downloads"
  wslpath -u "$v" 2>/dev/null || die2 "ダウンロードの場所を WSL パスにできません: $v"
}

DL=""
need_dl() {
  DL="$(downloads_dir)" || exit 2
  [ -d "$DL" ] || die2 "ダウンロードのフォルダがありません: $DL （WIN_DOWNLOADS で指定できます）"
}

winpath() {
  if [ -n "${WIN_DOWNLOADS:-}" ] && ! command -v wslpath >/dev/null 2>&1; then printf '%s' "$1"; return; fi
  wslpath -w "$1" 2>/dev/null || printf '%s' "$1"
}

# 衝突しない名前: a.pdf → a (1).pdf → a (2).pdf …
free_name() {
  local dir="$1" base="$2" stem ext n=1 cand
  [ -e "$dir/$base" ] || { printf '%s' "$dir/$base"; return; }
  if [[ "$base" == *.* && "$base" != .* ]]; then stem="${base%.*}"; ext=".${base##*.}"; else stem="$base"; ext=""; fi
  while :; do cand="$dir/$stem ($n)$ext"; [ -e "$cand" ] || { printf '%s' "$cand"; return; }; n=$((n+1)); done
}

ps_quote() { printf "'%s'" "${1//\'/\'\'}"; }

launch() {  # $1 = Windows パスまたは URL
  local t="$1" cmd
  case "$t" in
    http://*|https://*|mailto:*) cmd="Start-Process $(ps_quote "$t")" ;;
    *) cmd="Invoke-Item -LiteralPath $(ps_quote "$t")" ;;
  esac
  if [ "${WIN_DRY_RUN:-}" = 1 ]; then echo "DRY-RUN powershell: $cmd"; return 0; fi
  is_wsl || die2 "WSL ではないため Windows のアプリを起動できません"
  ( cd /mnt/c 2>/dev/null || cd /; powershell.exe -NoProfile -NonInteractive -Command "$cmd" ) 2>&1 | tr -d '\r'
  return "${PIPESTATUS[0]}"
}

reveal_path() {  # $1 = WSL パス
  local w; w="$(winpath "$1")"
  if [ "${WIN_DRY_RUN:-}" = 1 ]; then
    if [ -d "$1" ]; then echo "DRY-RUN explorer.exe $w"; else echo "DRY-RUN explorer.exe /select,$w"; fi; return 0
  fi
  is_wsl || die2 "WSL ではないためエクスプローラを起動できません"
  # explorer.exe は成功しても 1 を返すので終了コードは見ない
  if [ -d "$1" ]; then wincmd explorer.exe "$w"; else wincmd explorer.exe "/select,$w"; fi
  return 0
}

cmd_put() {
  local open=0 rev=0 to="" files=() rc=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --open) open=1 ;; --reveal) rev=1 ;;
      --to) [ $# -ge 2 ] || die2 "--to にフォルダを指定してください"; to="$2"; shift ;;
      --) shift; files+=("$@"); break ;;
      -*) die2 "put: 知らないオプション: $1" ;;
      *) files+=("$1") ;;
    esac; shift
  done
  [ ${#files[@]} -gt 0 ] || die2 "put: ファイルを指定してください"
  local dest
  if [ -n "$to" ]; then
    case "$to" in [A-Za-z]:\\*|[A-Za-z]:/*|\\\\*) to="$(wslpath -u "$to" 2>/dev/null)" || die2 "--to を WSL パスにできません";; esac
    [ -d "$to" ] || die2 "--to のフォルダがありません: $to"; dest="$to"
  else need_dl; dest="$DL"; fi
  local f out last=""
  for f in "${files[@]}"; do
    if [ ! -e "$f" ]; then echo "win: ありません: $f" >&2; rc=1; continue; fi
    out="$(free_name "$dest" "$(basename "$f")")"
    if cp -r -- "$f" "$out"; then
      printf 'put\t%s\t%s\n' "$(winpath "$out")" "$out"; last="$out"
      [ $open = 1 ] && { launch "$(winpath "$out")" || rc=1; }
    else echo "win: コピーに失敗: $f" >&2; rc=1; fi
  done
  [ $rev = 1 ] && [ -n "$last" ] && reveal_path "$last"
  return $rc
}

cmd_open() {
  local copy=0 items=() rc=0 t
  while [ $# -gt 0 ]; do
    case "$1" in --copy) copy=1 ;; -*) die2 "open: 知らないオプション: $1" ;; *) items+=("$1") ;; esac; shift
  done
  [ ${#items[@]} -gt 0 ] || die2 "open: ファイルか URL を指定してください"
  for t in "${items[@]}"; do
    case "$t" in
      http://*|https://*|mailto:*) launch "$t" || rc=1; continue ;;
    esac
    if [ ! -e "$t" ]; then echo "win: ありません: $t" >&2; rc=1; continue; fi
    if [ $copy = 1 ]; then cmd_put --open -- "$t" || rc=1
    else printf 'open\t%s\n' "$(winpath "$(readlink -f -- "$t")")"; launch "$(winpath "$(readlink -f -- "$t")")" || rc=1; fi
  done
  return $rc
}

cmd_reveal() {
  local t="${1:-}"
  if [ -z "$t" ]; then need_dl; t="$DL"; fi
  [ -e "$t" ] || { echo "win: ありません: $t" >&2; return 1; }
  reveal_path "$(readlink -f -- "$t")"
}

recent() {  # ダウンロード直下のファイルを新しい順に（ダウンロード途中の一時ファイルは除く）
  find "$DL" -maxdepth 1 -type f ! -name '*.crdownload' ! -name '*.part' ! -name '*.tmp' \
       ! -name 'desktop.ini' ! -name '*:Zone.Identifier' -printf '%T@\t%p\n' 2>/dev/null | sort -rn | cut -f2-
}

cmd_ls() {
  local n="${1:-10}"; [[ "$n" =~ ^[0-9]+$ ]] || die2 "ls: 件数は数字で: $n"
  need_dl
  recent | head -n "$n" | while IFS= read -r p; do
    printf '%s\t%s\t%s\n' "$(date -r "$p" '+%Y-%m-%d %H:%M')" "$(du -h -- "$p" | cut -f1)" "$(basename "$p")"
  done
}

cmd_get() {
  local latest=0 dest="." names=() rc=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --latest) if [[ "${2:-}" =~ ^[0-9]+$ ]]; then latest="$2"; shift; else latest=1; fi ;;
      --dest) [ $# -ge 2 ] || die2 "--dest にフォルダを指定してください"; dest="$2"; shift ;;
      -*) die2 "get: 知らないオプション: $1" ;;
      *) names+=("$1") ;;
    esac; shift
  done
  [ -d "$dest" ] || die2 "--dest のフォルダがありません: $dest"
  [ $latest -gt 0 ] || [ ${#names[@]} -gt 0 ] || die2 "get: 名前か --latest を指定してください"
  need_dl
  local srcs=() p n
  if [ $latest -gt 0 ]; then while IFS= read -r p; do srcs+=("$p"); done < <(recent | head -n "$latest"); fi
  for n in "${names[@]}"; do
    if [ -e "$DL/$n" ]; then srcs+=("$DL/$n"); else echo "win: ダウンロードにありません: $n" >&2; rc=1; fi
  done
  [ ${#srcs[@]} -gt 0 ] || { echo "win: 持ってくるファイルがありません" >&2; return 1; }
  local out
  for p in "${srcs[@]}"; do
    out="$(free_name "$dest" "$(basename "$p")")"
    if cp -r -- "$p" "$out"; then printf 'get\t%s\n' "$(readlink -f -- "$out")"; else rc=1; fi
  done
  return $rc
}

cmd_where() { need_dl; printf 'windows\t%s\nwsl\t%s\n' "$(winpath "$DL")" "$DL"; }

sub="${1:-}"; [ $# -gt 0 ] && shift
case "$sub" in
  put) cmd_put "$@" ;;
  open) cmd_open "$@" ;;
  reveal) cmd_reveal "$@" ;;
  ls) cmd_ls "$@" ;;
  get) cmd_get "$@" ;;
  where) cmd_where ;;
  -h|--help|help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//' ;;
  "") die2 "サブコマンドを指定してください（put / open / reveal / ls / get / where）" ;;
  *) die2 "知らないサブコマンド: $sub" ;;
esac
