# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""ソースファイルの頭の「ライセンスの 1 行」を確かめる・入れる道具（2026-12-06・docs/開発メモ/配布と道具.md の「ソースの頭のライセンスの 1 行」）。

GPLv3 の 7 条は、追加の条項（ADDITIONAL_TERMS.md）を足した時に、関係するソースファイルへ条項の文か「どこにあるか」の知らせを置くことを
求める。そこで Oz-Co-two が書いたソースファイルの頭に TEXT（ASCII の 1 行）を置く。入れないのは EXCLUDE（ほかの所から写した・移植した
コード＝THIRD_PARTY_NOTICES.md の 1 節と、MIT の道具＝ADDITIONAL_TERMS.md の 1 節の 3）。

  python tools/license_head.py --check   足りないファイルを並べる（あれば終了コード 1）
  python tools/license_head.py --write   足りないファイルに入れる（入っていれば何もしない＝何度流しても 1 行）

対象: git が管理しているファイル（git ls-files）のうち、拡張子が KINDS の物で EXCLUDE の外。新しいソースを足したら --write
（tests/test_license_head.py が見張る）。置き方（足す 1 行の外は 1 バイトも変えない・BOM は残してその後・行の終わりはそのファイルの形）:
  .py          1 行目（シバン #! と文字コードの行 # -*- coding … があればその後・docstring より前＝コメントなので __doc__ は変わらない）
  .js・.cs・.ps1  1 行目          .css  1 行目（@charset があればその後）
  .html        <!doctype html> の次の行（doctype より前に置かない）
  .bat・.cmd   @echo off の次の行（rem）。@echo off で始まらない bat は置けない＝手で決める
空のファイルは 1 行だけのファイルになる（.py ならコメントだけのモジュール＝import の動きも __doc__ も変わらない）。
標準ライブラリだけ（automap・app を読み込まない）。
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = 'License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md'

# 拡張子 → 行の (頭, 終わり)
KINDS = {
    '.py': ('# ', ''),
    '.js': ('// ', ''),
    '.cs': ('// ', ''),
    '.ps1': ('# ', ''),
    '.css': ('/* ', ' */'),
    '.html': ('<!-- ', ' -->'),
    '.bat': ('rem ', ''),
    '.cmd': ('rem ', ''),
}

# 入れない物（ここだけに持つ・リポジトリの頭からの / 区切り・/ で終わる物はフォルダの中の全部）→ 理由。
# 名前を変えた・消した時は tests/test_license_head.py が「無い物を指している」で落ちる。
# automap/loudness.py・tests/test_loudness.py は NLM の音量の計算と同じ式だが、元の NLM の側も Oz-Co-two が自分で書いた物（THIRD_PARTY_NOTICES.md の
# 1 節に無い）＝入れる。
EXCLUDE = {
    'automap/song_analysis/': 'NLM の曲の解析の写し（THIRD_PARTY_NOTICES.md 1.1・手を加えない＝SOURCE.md の指紋で確かめる）',
    'app/static/preview3d/': 'NLM の 3D の見え方の写し（1.2・ArcViewer の移植と three.js を含む）',
    'app/static/blreplay/': 'BL のリプレイアプリの写し（1.5・MANIFEST.json の指紋）',
    'tools/nlm_cdp.py': 'NLM の tools/cdp.py の写し（1.3）',
    'automap/bs_export.py': 'NLM の書き出しの写し（1.4）',
    'tools/separate.py': 'MIT License（ADDITIONAL_TERMS.md 1 節の 3）',
    'tools/sep_install.py': 'MIT License（ADDITIONAL_TERMS.md 1 節の 3）',
}

BOM = b'\xef\xbb\xbf'
CODING = re.compile(rb'^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+')   # PEP 263（1・2 行目だけ）


def line_for(name):
    """その種類の 1 行（行の終わりを含まない bytes）"""
    head, tail = KINDS[Path(name).suffix.lower()]
    return (head + TEXT + tail).encode('ascii')


def excluded(rel):
    return any(rel == e or (e.endswith('/') and rel.startswith(e)) for e in EXCLUDE)


def _split(b):
    """行に分ける（行の終わりを含む・\\n だけで分ける）"""
    out, i = [], 0
    while i < len(b):
        j = b.find(b'\n', i)
        j = len(b) if j < 0 else j + 1
        out.append(b[i:j])
        i = j
    return out


def _eol(b, name):
    """そのファイルの行の終わり（最初の行の物・行が無ければ bat は CRLF・ほかは LF）"""
    j = b.find(b'\n')
    if j < 0:
        return b'\r\n' if Path(name).suffix.lower() in ('.bat', '.cmd') else b'\n'
    return b'\r\n' if j > 0 and b[j - 1:j] == b'\r' else b'\n'


def _place(name, lines):
    """足す行の位置（lines の番号）か None（置けない）"""
    suf = Path(name).suffix.lower()
    if suf == '.py':
        k = 1 if lines and lines[0].startswith(b'#!') else 0
        for i in (0, 1):
            if i < len(lines) and CODING.match(lines[i]):
                k = max(k, i + 1)
        return k
    if suf == '.css':
        return 1 if lines and lines[0].lstrip().lower().startswith(b'@charset') else 0
    if suf == '.html':
        for i, s in enumerate(lines):
            if s.lstrip().lower().startswith(b'<!doctype'):
                return i + 1
        return 0
    if suf in ('.bat', '.cmd'):
        for i, s in enumerate(lines):
            if s.strip():
                return i + 1 if s.strip().lower() == b'@echo off' else None
        return None
    return 0


def fix(name, data):
    """(様子, 新しい中身)。様子: 'ok'＝入っている（中身はそのまま）・'add'＝入れた中身・'misplaced'＝決まった所と違う所に
    入っている・'noplace'＝置く所が無い（@echo off で始まらない bat）。'add' の外の時は中身をそのまま返す"""
    bom = BOM if data.startswith(BOM) else b''
    body = data[len(bom):]
    lines = _split(body)
    k = _place(name, lines)
    want = line_for(name)
    if k is not None and k < len(lines) and lines[k].rstrip(b'\r\n') == want:
        return 'ok', data
    if TEXT.encode('ascii') in data:
        return 'misplaced', data
    if k is None:
        return 'noplace', data
    eol = _eol(body, name)
    if k == len(lines) and lines and not lines[-1].endswith(b'\n'):   # 終わりの行に行の終わりが無い＝足す行の前にだけ足す
        lines[-1] += eol
        add = want
    else:
        add = want + eol
    return 'add', bom + b''.join(lines[:k]) + add + b''.join(lines[k:])


def tracked(root=ROOT):
    """git が管理しているファイル（root からの / 区切り）。git が無い・root が git の頭でない（配布物など）時は None"""
    root = Path(root)
    try:
        top = subprocess.run(['git', '-C', str(root), 'rev-parse', '--show-toplevel'], capture_output=True, timeout=60)
        if top.returncode != 0 or Path(top.stdout.decode('utf-8').strip()).resolve() != root.resolve():
            return None
        r = subprocess.run(['git', '-C', str(root), 'ls-files', '-z'], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    if r.returncode != 0:
        return None
    return [p for p in r.stdout.decode('utf-8', 'surrogateescape').split('\0') if p]


def _kind(rel):
    return Path(rel).suffix.lower() in KINDS


def targets(root=ROOT, files=None):
    """入れる物（root からの / 区切り）か None（git が使えない）"""
    files = tracked(root) if files is None else files
    if files is None:
        return None
    return sorted(f for f in files if _kind(f) and not excluded(f) and (Path(root) / f).is_file())


def excluded_files(root=ROOT, files=None):
    """入れない場所にある、種類が KINDS のファイルか None（git が使えない）"""
    files = tracked(root) if files is None else files
    if files is None:
        return None
    return sorted(f for f in files if _kind(f) and excluded(f) and (Path(root) / f).is_file())


def survey(root=ROOT):
    """{様子: [ファイル]}（'ok'・'add'（足りない）・'misplaced'・'noplace'・'excluded_has'（入れない物に入っている））か None"""
    files = tracked(root)
    if files is None:
        return None
    out = {'ok': [], 'add': [], 'misplaced': [], 'noplace': [], 'excluded_has': []}
    for f in targets(root, files):
        st, _ = fix(f, (Path(root) / f).read_bytes())
        out[st].append(f)
    for f in excluded_files(root, files):
        if TEXT.encode('ascii') in (Path(root) / f).read_bytes():
            out['excluded_has'].append(f)
    return out


def write(root=ROOT):
    """足りないファイルに入れる → 入れたファイルの一覧"""
    done = []
    for f in targets(root) or ():
        p = Path(root) / f
        st, new = fix(f, p.read_bytes())
        if st == 'add':
            p.write_bytes(new)
            done.append(f)
    return done


LABEL = {'add': 'ライセンスの 1 行が無い', 'misplaced': '1 行が決まった所に無い（手で直す）',
         'noplace': '置く所が無い（@echo off で始まらない bat・手で決める）',
         'excluded_has': '入れない物（写した物・MIT の道具）に 1 行が入っている（消す）'}


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='ソースファイルの頭のライセンスの 1 行（GPLv3 7 条の追加の条項の知らせ）を確かめる・入れる')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--check', action='store_true', help='足りないファイルを並べる（あれば終了コード 1）')
    g.add_argument('--write', action='store_true', help='足りないファイルに入れる')
    a = ap.parse_args(argv)
    if tracked() is None:
        print('git が使えない・リポジトリの頭でない（git が管理しているファイルが分からない）')
        return 2
    if a.write:
        done = write()
        for f in done:
            print('入れた:', f)
        print(f'入れた: {len(done)} 個')
    s = survey()
    bad = 0
    for st in ('add', 'misplaced', 'noplace', 'excluded_has'):
        for f in s[st]:
            print(f'{LABEL[st]}: {f}')
            bad += 1
    print(f'入っている: {len(s["ok"])} 個・直す物: {bad} 個' + ('（tools/license_head.py --write を流す）' if s['add'] else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
