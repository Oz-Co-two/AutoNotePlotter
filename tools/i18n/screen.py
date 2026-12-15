# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""画面の訳を確かめる道具（docs/開発メモ/多言語.md の「確かめ方」・2026-12-05）: 写しの場所にサーバーを立て、見えない Edge で撮る・
残った日本語を拾う・言語を切り替える。本物の作業の場所（out・cache）と設定には書かない（写す・写しの設定だけ書き換える）。標準の部品だけ。

  1. 写しを作る（1 曲）:
     python tools/i18n/screen.py prepare --dir <写しの場所> --src <作業の場所（out/ と cache/ のある所）> --song <曲名> [--config <設定>]
       → <写しの場所>/out・cache（その曲だけ）・config.json（設定の写し・無ければ空）・token.txt（合言葉）
  2. サーバー（組ごとの番号・止めるまで動く＝裏で）:
     python tools/i18n/screen.py serve --dir <写しの場所> --port 8791
  3. 言語を切り替える（写しの設定に書く）: python tools/i18n/screen.py lang --dir <写しの場所> --port 8791 --set en（ja・auto・入れたパックの記号）
  4. 撮る: python tools/i18n/screen.py shot --dir <写しの場所> --port 8791 --out x.png [--hash "sutest=ok&lang"] [--size 1280,800]
  5. 残った日本語: python tools/i18n/screen.py scan --dir <写しの場所> --port 8791 [--hash "sutest=ok"] [--sel "#suDlg"]
     → 見えている字・title・placeholder・選んでいる選択肢のうち日本語を含む物（JSON の行・利用者のデータは data-i18n-skip で除く）
  6. 止める: python tools/i18n/screen.py stop --dir <写しの場所> --port 8791
URL の # の確かめの入口（#sutest 等）は合言葉 &k= が要る＝この道具が足す。shot・scan は既定で # に nosetup を足す（worktree に音を分ける
部品（.venv-sep）が無いと、準備の窓が自動で開いて画面を覆う＝開かないようにする・ジャンクションは作らない・--setup で外す・#sutest には付けない）。サーバーのコード（app/server.py 等）を直したら起動し直す（画面の JS・CSS は撮るたびに読む）。
"""
import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import urllib.request
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EDGES = (r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe', r'C:\Program Files\Microsoft\Edge\Application\msedge.exe')


def token(d):
    f = Path(d) / 'token.txt'
    if not f.exists():
        f.write_text(secrets.token_urlsafe(32), encoding='ascii')
    return f.read_text(encoding='ascii').strip()


def edge():
    for e in EDGES:
        if Path(e).is_file():
            return e
    sys.exit('Edge が見つからない')


def url(d, port, h=''):
    k = token(d)
    return f'http://127.0.0.1:{port}/#{h}&k={k}' if h else f'http://127.0.0.1:{port}/#k={k}'


def browser(d, port, h, extra, budget):
    args = [edge(), '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--hide-scrollbars',
            f'--user-data-dir={Path(d) / "edge-prof"}', f'--virtual-time-budget={budget}', *extra, url(d, port, h)]
    return subprocess.run(args, capture_output=True, timeout=300)


def api(d, port, method, path, body=None):
    data = json.dumps(body or {}).encode('utf-8') if method != 'GET' else None
    r = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data, method=method,
                               headers={'X-Automap-Key': token(d), 'X-Automap': '1', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(r, timeout=30) as f:
        return json.loads(f.read().decode('utf-8'))


def cmd_prepare(a):
    d, src = Path(a.dir), Path(a.src)
    (d / 'out').mkdir(parents=True, exist_ok=True)
    (d / 'cache').mkdir(exist_ok=True)
    n = 0
    for f in (src / 'out').glob(f'{glob_escape(a.song)}.*'):
        if f.is_file():
            shutil.copy2(f, d / 'out' / f.name)
            n += 1
    if (src / 'cache' / a.song).is_dir():
        shutil.copytree(src / 'cache' / a.song, d / 'cache' / a.song, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('song_data.*.json.gz'))
    if a.config and Path(a.config).is_file():
        shutil.copy2(a.config, d / 'config.json')
    elif not (d / 'config.json').exists():
        (d / 'config.json').write_text('{}', encoding='utf-8')
    token(d)
    print(f'写した: out {n} 個・cache/{a.song}・config.json → {d}')


def glob_escape(s):
    return re.sub(r'([\[\]*?])', r'[\1]', s)


def cmd_serve(a):
    d = Path(a.dir)
    env = dict(os.environ, AUTOMAP_CONFIG=str(d / 'config.json'), AUTOMAP_TOKEN=token(d), PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1',
               AUTOMAP_SEP_SHARED=str(d / 'sep-shared'))   # NLM と共通の部品の案内ファイルも写しの中（本物の案内を見ない・書かない）
    env.pop('AUTOMAP_LANG', None)   # 言語は写しの設定で決める（lang の道）
    print(url(d, a.port), flush=True)
    return subprocess.call([sys.executable, str(ROOT / 'app' / 'server.py'), '--no-browser', '--port', str(a.port),
                            '--out', str(d / 'out'), '--cache', str(d / 'cache')], cwd=ROOT, env=env)


def cmd_lang(a):
    r = api(a.dir, a.port, 'POST', '/api/lang/set', {'lang': a.set})
    print('lang', r['lang'], 'setting', r['setting'])


def _hash(a):
    """準備の窓を自動で開かない印 nosetup を足す（worktree に音を分ける部品が無いと、準備の窓が開いて画面を覆う・--setup で付けない・
    #sutest は準備の窓そのものなので付けない）"""
    h = a.hash or ''
    if getattr(a, 'setup', False) or h.startswith('sutest'):
        return h
    return f'{h}&nosetup' if h else 'nosetup'


def cmd_shot(a):
    browser(a.dir, a.port, _hash(a), [f'--window-size={a.size}', f'--screenshot={Path(a.out).resolve()}'], a.budget)
    print(a.out, Path(a.out).stat().st_size if Path(a.out).exists() else '撮れなかった')


def cmd_scan(a):
    h0 = _hash(a)
    h = (h0 + '&' if h0 else '') + 'i18nscan' + (f'={urllib.request.quote(a.sel)}' if a.sel else '')
    r = browser(a.dir, a.port, h, ['--window-size=1280,800', '--dump-dom'], a.budget)
    m = re.search(r'<pre id="i18nscanOut"[^>]*>(.*?)</pre>', r.stdout.decode('utf-8', 'replace'), re.S)
    print(unescape(m.group(1)) if m else 'i18nscanOut が無い（起動が待ちの時間に終わらなかった・--budget を延ばす）')


def cmd_stop(a):
    try:
        api(a.dir, a.port, 'POST', '/api/shutdown')
        print('止めた')
    except OSError as e:
        print('止められなかった:', e)


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='画面の訳を確かめる（写しの場所・見えない Edge）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('prepare')
    p.add_argument('--dir', required=True)
    p.add_argument('--src', required=True, help='作業の場所（out/ と cache/ のある所）')
    p.add_argument('--song', required=True)
    p.add_argument('--config', help='写す設定（型のライブラリの場所などが要る時）')
    for name in ('serve', 'lang', 'shot', 'scan', 'stop'):
        q = sub.add_parser(name)
        q.add_argument('--dir', required=True)
        q.add_argument('--port', type=int, required=True)
        if name == 'lang':
            q.add_argument('--set', required=True)
        if name in ('shot', 'scan'):
            q.add_argument('--hash', default='', help='URL の # の後ろ（合言葉は足す）')
            q.add_argument('--budget', type=int, default=20000, help='見えない Edge の待ち（ミリ秒）')
            q.add_argument('--setup', action='store_true', help='準備が足りない時に準備の窓を自動で開くままにする（既定は開かない＝nosetup）')
        if name == 'shot':
            q.add_argument('--out', required=True)
            q.add_argument('--size', default='1280,800')
        if name == 'scan':
            q.add_argument('--sel', help='拾う範囲（例 #suDlg・無ければ画面の全部）')
    a = ap.parse_args(argv)
    return {'prepare': cmd_prepare, 'serve': cmd_serve, 'lang': cmd_lang, 'shot': cmd_shot, 'scan': cmd_scan, 'stop': cmd_stop}[a.cmd](a) or 0


if __name__ == '__main__':
    sys.exit(main())
