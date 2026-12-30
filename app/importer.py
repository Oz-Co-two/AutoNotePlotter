# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""新しい曲の取り込み（docs/アプリ仕様.md 8 節の6・10 節・17 節）: 音源を選ぶ → 音を分ける → 曲の解析 → 元のプロジェクト → 基本設定を待つ → 最初の譜面。
server.py の connect() が routes(ctx) を呼んでつなぐ（ctx＝server モジュール。OUT・CACHE は呼ばれた時に ctx から読む＝--out・--cache）。

- 音源を選ぶ: サーバーの PC の「ファイルを開く」窓（PICKER。ブラウザで使う時は tkinter を別のプロセスで出す＝サーバーの流れを止めない。
  窓のアプリ（app/desktop.py）では use_window_picker で pywebview の窓のファイルの窓に替える）か、場所を文字で入れる。選んだら曲名・アーティスト（タグ。無ければファイル名）・
  長さ・カバー画像の候補（同じフォルダの Cover.jpg 等）・同じ名前の曲が out/・cache/ にあるかを返す（/api/import/probe）。
- 取り込みの作業（ctx.start_job・kind='import'）: ① 音を分ける（「準備と設定」で入れた部品か .venv-sep の tools/separate.py・分けてあれば使い回す）② 曲の解析
  （automap/analyze_song.py を別のプロセスで → cache/<名前>/analysis.json。元の音源だけを読むので ① の頭で裏に始め、① と同時に動かす
  ＝② の段は終わりを待つだけ・_side_start・2026-11-11。その中でテンポの揺れの手がかりも測り、怪しい曲だけ、分けた音から揺れに合わせた目盛りを
  推定する＝look_tempo・2026-12-28: 作れた曲は、画面からの取り込みなら「一定」か「揺れに合わせる」を選ぶまで待ち（job['tempo_ask']・聞き比べの音・
  POST /api/import/tempo）、確認なしの取り込みは一定のまま進めて知らせを残す（job['tempo_left']・後から app/tempogrid.py で替えられる）。
  作れなかった揺れる曲は知らせて続ける＝tempo_drift_note・2026-12-07）
  ③ 元のプロジェクト out/<名前>.nlmf を NLM を使わずに作る
  （automap/new_project.py・カバー画像も）④ 基本設定を待つ（画面の基本設定の窓で決めた型のライブラリ＝POST /api/import/settings が
  job['settings'] に入るまで。届いていればすぐ抜ける・やめるで止まる・抜けたら決め直せない＝job['settings_locked']）⑤ 最初の譜面
  （compose --form --style → out/<名前>.intent-s1.nlmf）。基本設定は「量と難しさ」（2026-11-28・量の目安と振りにくさ・初めの値は
  量 自動・振りにくさ 0）＝作業ファイルの amount と place.tough に入れて（put_settings・作業ファイルがもうあっても基本設定が勝つ）、
  作り直しと同じ引数で最初の譜面を作る（app/library.type_extra＝振りにくさの段のくじの型の集まり・くじ・新しい作り＋place_extra＋amount_extra）。
  前の基本設定の型のライブラリ（年・難易度・型の頻度）は除いた（型の範囲は振りにくさの段から・library_setting.TOUGH_TYPES）。
  基本設定の段は plan(wait=True) の時だけ（画面からの取り込み）。無い時（コマンド・前のテスト）は、作業ファイルが無ければ新しい曲の既定で
  作る（new_settings）。
  元のプロジェクトがもうあれば ②③ は使い回す（「作り直す」の時は控えを out/old/ に取ってから作る）。結果のファイル（out/<名前>.*.nlmf）が
  もうある名前は取り込まない（取り込んである曲を上書きしない＝名前を変えてもらう）。取り込みは1度に1曲。
"""
import codecs
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / 'app'), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from automap import new_project as NP  # noqa: E402
from automap import i18n  # noqa: E402  （子のプロセスへ今の画面の言語を渡す＝i18n.child_env）
from automap.i18n import T  # noqa: E402  （画面に出す文・段の名前は呼んだ時に今の言語で＝docs/開発メモ/多言語.md）
from automap import library_setting as LS  # noqa: E402
from automap import library_use as LU  # noqa: E402
from automap import config  # noqa: E402
import seplight  # noqa: E402  （app/ の中・音の分け方「速い」）

KIND = 'import'
# 音を分ける環境（PyTorch＋Demucs）は setup.sep_target（「準備と設定」で入れたパック・NLM と共通の案内ファイルの先のパック・開発の PC は .venv-sep）。
# パックで分ける間はその鍵（use.lock・setup.wait_pack）を持つ＝ほかのアプリ（NLM）が入れる・消す・分ける間は待つ（やめるで止まる）
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
WAIT_LABEL = '基本設定を待つ'   # 段の名前の日本語（画面の importer.js も同じ名前で見分ける）。段の名前は今の言語で付ける＝step_name('wait')


def step_name(k):
    """取り込みの段の名前（今の言語・画面の importer.js も同じキーの同じ字で段を見分ける＝キーを変えない）"""
    return {'copy': T('srv.import.step.copy', '音源を手元に写す'), 'sep': T('srv.import.step.sep', '音を分ける'),
            'ana': T('srv.import.step.ana', '曲の解析'), 'proj': T('srv.import.step.proj', '元のプロジェクトを作る'),
            'wait': T('srv.import.step.wait', '基本設定を待つ'), 'first': T('srv.import.step.first', '最初の譜面を作る'),
            'cover': T('srv.import.step.cover', 'カバー画像を入れる')}[k]

SETTING_KEYS = ('amount', 'tough', 'library')   # 基本設定の受け口が見る項目（library は前の画面から来ても使わない）
WAIT_POLL = 0.25                # 基本設定が届いたか・やめるかを見る間（秒）
_SET_LOCK = threading.Lock()    # 基本設定を受ける受け口と、待つ段の抜け際を分ける（抜けた後に届いた設定は断る）


# ---- ファイルを選ぶ窓 ----
# tkinter の窓を別のプロセスで出す（サーバーの受け答えの流れでは Tk を動かせない・窓を閉じるまで待つのはその要求だけ）。
# exe（pywebview）にする時は PICKER を fn(kind, initial) → パスか None の別の物（window.create_file_dialog）に替える。
TK_PICK = r'''
import sys, tkinter as tk
from tkinter import filedialog
kind, init = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else '')
words = dict(zip(('folder', 'image', 'imageType', 'exe', 'exeType', 'audio', 'audioType', 'all'), sys.argv[3:]))
root = tk.Tk()
root.withdraw()
try:
    root.attributes('-topmost', True)
except Exception:
    pass
root.update()
if kind == 'folder':
    p = filedialog.askdirectory(parent=root, title=words.get('folder') or 'Folder', initialdir=init or None, mustexist=False)
    root.destroy()
    sys.stdout.buffer.write((p or '').encode('utf-8'))
    raise SystemExit(0)
every = words.get('all') or 'All files'
if kind == 'image':
    title, types = words.get('image'), [(words.get('imageType'), '*.jpg *.jpeg *.png'), (every, '*.*')]
elif kind == 'exe':
    title, types = words.get('exe'), [(words.get('exeType'), '*.exe'), (every, '*.*')]
elif kind == 'lang':
    title, types = '言語パックを選ぶ / Choose a language pack', [('言語パック Language pack', '*.json'), ('すべてのファイル', '*.*')]
else:
    title, types = words.get('audio'), [(words.get('audioType'), '*.flac *.wav *.mp3 *.ogg *.m4a *.aac *.opus *.aiff *.aif *.wma'), (every, '*.*')]
p = filedialog.askopenfilename(parent=root, title=title, filetypes=types, initialdir=init or None)
root.destroy()
sys.stdout.buffer.write((p or '').encode('utf-8'))
'''


def _pick_words():
    """ファイルを選ぶ窓の題と種類の説明（今の言語・TK_PICK の words の順）"""
    return [T('srv.import.pick.folder', 'フォルダを選ぶ'), T('srv.import.pick.image', 'カバー画像を選ぶ'), T('srv.import.pick.imageType', '画像'),
            T('srv.import.pick.exe', 'プログラム（exe）を選ぶ'), T('srv.import.pick.exeType', 'プログラム'),
            T('srv.import.pick.audio', '取り込む曲の音源を選ぶ'), T('srv.import.pick.audioType', '音源'), T('srv.import.pick.all', 'すべてのファイル')]


def tk_pick(kind, initial=None, timeout=1800):
    r = subprocess.run([sys.executable, '-c', TK_PICK, kind, str(initial or ''), *_pick_words()], capture_output=True, timeout=timeout,
                       creationflags=NO_WINDOW)
    if r.returncode:
        raise ValueError(T('srv.import.pick.fail', 'ファイルを選ぶ窓を出せなかった: {err}', err=r.stderr.decode('utf-8', 'replace')[-300:]))
    p = r.stdout.decode('utf-8', 'replace').strip()
    return str(Path(p)) if p else None


PICKER = tk_pick

# 窓のアプリ（pywebview）のファイルの窓の種類（'説明 (*.拡張子;…)' の形＝pywebview の決まり）。WINDOW_TYPES は日本語の形（前のまま）・
# 窓に出すのは window_types(kind)＝今の言語（説明は字と空白だけ＝pywebview の決まり・英語の訳にも / や () を入れない）
WINDOW_TYPES = {'audio': ('音源 (*.flac;*.wav;*.mp3;*.ogg;*.m4a;*.aac;*.opus;*.aiff;*.aif;*.wma)', 'すべてのファイル (*.*)'),
                'image': ('画像 (*.jpg;*.jpeg;*.png)', 'すべてのファイル (*.*)'),
                'exe': ('プログラム (*.exe)', 'すべてのファイル (*.*)'),
                'lang': ('言語パック Language pack (*.json)', 'すべてのファイル (*.*)')}   # 準備と設定の言語の欄（app/langpack.py）・説明は字と空白だけ（pywebview の決まり）
_WINDOW_EXT = {'audio': '*.flac;*.wav;*.mp3;*.ogg;*.m4a;*.aac;*.opus;*.aiff;*.aif;*.wma', 'image': '*.jpg;*.jpeg;*.png', 'exe': '*.exe'}


def window_types(kind):
    """窓のアプリのファイルの窓の種類（今の言語）。言語パックの窓は日本語と英語を並べたまま（WINDOW_TYPES）"""
    if kind not in _WINDOW_EXT:   # 言語パック（日本語と英語を並べたまま）・知らない種類は音源
        return WINDOW_TYPES['lang'] if kind == 'lang' else window_types('audio')
    w = _pick_words()
    name = {'audio': w[6], 'image': w[2], 'exe': w[4]}[kind]
    return (f'{name} ({_WINDOW_EXT[kind]})', f'{w[7]} (*.*)')


def use_window_picker(window):
    """窓のアプリ（app/desktop.py）: PICKER を pywebview の窓のファイルの窓（window.create_file_dialog）に替える＝アプリの窓の上に出る。
    ブラウザで使う時（app/server.py）は呼ばない＝tkinter のまま"""
    global PICKER
    import webview   # 窓のアプリの時だけ（pywebview が無い環境でもこのモジュールは読める）

    def pick(kind, initial=None):
        init = str(initial or '')
        if init and not Path(init).is_dir():
            init = str(Path(init).parent) if Path(init).parent.is_dir() else ''
        if kind == 'folder':
            r = window.create_file_dialog(webview.FileDialog.FOLDER, directory=init)
        else:
            r = window.create_file_dialog(webview.FileDialog.OPEN, directory=init, allow_multiple=False,
                                          file_types=window_types(kind if kind in WINDOW_TYPES else 'audio'))
        if isinstance(r, (list, tuple)):
            r = r[0] if r else None
        return str(Path(r)) if r else None

    PICKER = pick
    return pick


_PICK_LOCK = threading.Lock()
_LAST_DIR = {}          # 種類ごとに最後に選んだフォルダ（次に窓を出す時の始まり）
_SEEN = set()           # 画面に見せてよい画像（probe の候補・窓で選んだ物・貼り付けた物）＝/api/import/cover が返すのはこれだけ
PASTE_DIR = Path(tempfile.gettempdir()) / 'automap-paste'   # 貼り付けたカバー画像の置き場（取り込みで結果のファイルの隣へ写す）
PASTE_MAX = 12 * 1024 * 1024   # 貼り付けた画像の大きさの上限（画面で正方形・1024px 以下の jpg にしてから送る）


def save_pasted(data):
    """貼り付けた画像（data: URL か base64・jpg か png）→ PASTE_DIR に書いた場所（画面に見せてよい画像に足す）。
    2026-11-03 利用者「クリップボードに上がっている画像をそのまま取り込む・いちいちファイルで保存するのはめんどくさい」"""
    import base64
    import binascii
    import uuid
    s = str(data or '')
    if s.startswith('data:'):
        s = s.split(',', 1)[1] if ',' in s else ''
    try:
        raw = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(T('srv.import.paste.notImage', '画像を読めない（貼り付けの中身が画像でない）'))
    if not raw or len(raw) > PASTE_MAX:
        raise ValueError(T('srv.import.paste.size', '画像が空か大きすぎる'))
    ext = '.jpg' if raw[:3] == b'\xff\xd8\xff' else '.png' if raw[:8] == b'\x89PNG\r\n\x1a\n' else None
    if not ext:
        raise ValueError(T('srv.import.coverType', 'カバー画像は jpg・png'))
    PASTE_DIR.mkdir(parents=True, exist_ok=True)
    dst = PASTE_DIR / f'貼り付け-{time.strftime("%Y%m%d-%H%M%S")}-{uuid.uuid4().hex[:4]}{ext}'   # ファイルの名前（画面の coverName が頭で見分ける＝訳さない）
    dst.write_bytes(raw)
    _SEEN.add(str(dst))
    return dst


# ---- 名前・同じ名前の曲 ----

def clean_path(s):
    """入れた場所の文字（エクスプローラーの「パスのコピー」の引用符・前後の空白を落とす）→ Path"""
    s = str(s or '').strip().strip('"').strip("'").strip()
    if not s:
        raise ValueError(T('srv.import.noPath', '音源の場所が空'))
    return Path(os.path.expanduser(s))


def conflicts(ctx, name):
    """同じ名前の物: results＝結果のファイル（もう取り込んである＝取り込まない）・project＝元のプロジェクト（使い回すか作り直す）・
    stems＝分けた音（使い回す）"""
    out, cache = Path(ctx.OUT), Path(ctx.CACHE)
    res = sorted(p.name for p in out.glob('*.nlmf') if p.name.split('.')[0].lower() == name.lower() and p.name.lower() != f'{name}.nlmf'.lower())
    proj = out / f'{name}.nlmf'
    pinfo = None
    if proj.exists():
        try:
            d = json.loads(proj.read_bytes().decode('utf-8-sig'))
            song = (d.get('graph') or {}).get('song') or {}
            pinfo = {'file': proj.name, 'bpm': d.get('bpm'), 'lead': round(-(song.get('offset') or 0) * 1000), 'song': song.get('name') or '',
                     'markers': len(d.get('markers') or [])}
        except (OSError, ValueError):
            pinfo = {'file': proj.name, 'bpm': None, 'lead': None, 'song': '', 'markers': 0, 'bad': True}
    sinfo = None
    sp = cache / name / 'separate.json'
    if sp.exists():
        try:
            d = json.loads(sp.read_text(encoding='utf-8'))
            sinfo = {'source': d.get('source') or '', 'seconds': d.get('seconds'), 'model': d.get('model') or ''}
        except (OSError, ValueError):
            sinfo = None
    return {'name': name, 'results': res, 'project': pinfo, 'stems': sinfo, 'blocked': bool(res)}


def running_import(ctx):
    return next((j for j in ctx.JOBS.values() if j.get('kind') == KIND and j['state'] == 'running'), None)


# ---- 作業の中身 ----

def _collapse(text):
    """進み具合の棒（\\r で同じ行を書き直す）は、行ごとに最後の物だけ残す"""
    out = []
    for ln in text.split('\n'):
        if '\r' in ln:
            segs = [s for s in ln.split('\r') if s.strip()]
            ln = segs[-1] if segs else ''
        out.append(ln)
    return '\n'.join(out)


def run_cmd(job, cmd, env=None, out=None):
    """コマンドを別のプロセスで動かし、出力を少しずつ job['log'] へ（行の途中の進み具合の棒も出す）。やめる（job['cancel']）と止める。
    env＝環境変数の全部（音を分ける部品＝setup.sep_target・無ければ今のまま）。
    out＝記録とプロセスを置く所（裏で動かす段＝_side_start の side・無ければ job）。out['stop'] でも止める"""
    out = job if out is None else out
    env = dict(i18n.child_env(env), PYTHONIOENCODING='utf-8')   # 今の画面の言語を子へ（作った名前の字・docs/開発メモ/多言語.md）
    out['log'] += '$ ' + ' '.join(Path(str(c)).name if i == 0 else str(c) for i, c in enumerate(cmd)) + '\n'
    pr = subprocess.Popen([str(c) for c in cmd], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
    out['proc'] = pr
    if job.get('cancel') or out.get('stop'):   # 始める前にやめていた（止める側がまだプロセスを知らなかった）
        pr.kill()
    dec = codecs.getincrementaldecoder('utf-8')('replace')
    try:
        while True:
            chunk = pr.stdout.read1(4096)
            if not chunk:
                break
            out['log'] = _collapse(out['log'] + dec.decode(chunk))
        out['log'] = _collapse(out['log'] + dec.decode(b'', final=True))
        pr.wait()
    finally:
        out.pop('proc', None)
    if job.get('cancel') or out.get('stop'):
        raise RuntimeError(T('ui.cancelled', 'やめた'))
    if pr.returncode:
        raise RuntimeError(T('srv.import.exitCode', '失敗した（終了コード {rc}）', rc=pr.returncode))


def _say(job, text):
    job['log'] += text.rstrip('\n') + '\n'


# ---- 裏で動かす段（2026-11-11 利用者「音を分ける以外は緩い・並列で速く」） ----
# 曲の解析は元の音源だけを読む（分けた音を使わない）ので、音を分ける（GPU）と同時に別のプロセスで動かす（桃源郷で取り込みの全部が
# 142 → 91 秒・解析の答えは同じ）。裏の記録は side['log'] に貯め、その段に入った時に job['log'] へ写す（記録の並びは前と同じ）。
# 画面へは job['bg']（段の名前 → running・done・error・stopped）＝同時に動いている段にも印を付ける（importer.js の stepsHTML）。

def _side_start(job, label, fn):
    """fn(side) を裏の流れで始める → side（log・done＝終わった印・err・kill()）。やめる（job['_on_cancel']）で止まる"""
    side = {'log': '', 'done': threading.Event(), 'err': None, 'label': label}

    def kill():
        side['stop'] = True
        pr = side.get('proc')
        if pr is not None:
            try:
                pr.kill()
            except OSError:
                pass
    side['kill'] = kill
    job['_side'] = side
    job['bg'] = {label: 'running'}   # 丸ごと置き換える（画面へ返す途中に項目の数が変わらない）
    job.setdefault('_on_cancel', []).append(kill)

    def run():
        try:
            fn(side)
        except BaseException as e:   # noqa: BLE001  （待つ段が受け取って出す）
            side['err'] = e
        finally:
            job['bg'][label] = 'stopped' if side.get('stop') else 'error' if side['err'] else 'done'
            side['done'].set()
    threading.Thread(target=run, daemon=True).start()
    return side


class _Warm:
    """曲のデータ（/api/song）の重い所＝分けた音の大きさの線と拍ごとの特徴（songdata.prepare）を、最初の譜面の compose と同時に
    サーバーの中で作り（onsets.json は compose が書くのを待つ）、compose の後に曲のデータを作って覚える（server.song_data＝メモリと
    ディスクの控え）＝取り込みの後に曲を開く時の待ち 5 秒ほどが無くなる（2026-11-11）。作れなくても取り込みは止めない（開く時に作る）"""

    def __init__(self, ctx, proj, stems):
        self.ctx, self.stop, self.err = ctx, threading.Event(), None
        self.th = threading.Thread(target=self._run, args=(proj, stems), daemon=True)
        self.th.start()

    def _run(self, proj, stems):
        try:
            self.ctx.songdata.prepare(proj, stems, self.stop)
        except Exception as e:   # noqa: BLE001
            self.err = e

    def finish(self, job, res):
        t0 = time.time()
        self.th.join()
        try:
            self.ctx.song_data(res)
            _say(job, T('srv.import.warm.done', '曲のデータを用意した（{sec} 秒）', sec=f'{time.time() - t0:.1f}'))
        except Exception as e:   # noqa: BLE001
            _say(job, T('srv.import.warm.later', '（曲のデータは開く時に作る: {err}）', err=f'{type(e).__name__}: {e}'))


def _side_wait(job):
    """裏で動かした段の終わりを待ち、記録を job['log'] へ写す。失敗していればその失敗を出す。やめる（job['cancel']）と止めて待つ"""
    side = job['_side']
    while not side['done'].wait(0.2):
        if job.get('cancel'):
            side['kill']()
    job['log'] += side['log']
    if job.get('cancel'):
        raise RuntimeError(T('ui.cancelled', 'やめた'))
    if side['err'] is not None:
        raise side['err']


def plan(ctx, audio, name, title, artist, bpm=None, lead=None, cover=None, remake=False, info=None, wait=False, ask=None, fast=False):
    """取り込みの段 [(説明, fn(job))]。分けた音・元のプロジェクトがあれば使い回す（remake＝元のプロジェクトを作り直す）。
    wait＝最初の譜面の前に「基本設定を待つ」の段を入れる（画面からの取り込み）・ask＝途中でテンポが変わる曲で、利用者が選ぶのを待つか（無ければ wait と
    同じ・待たない時は一定のまま進めて知らせを残す＝look_tempo）・fast＝音の分け方「速い」（app/seplight.py・CPU 版の部品の時だけ効く）"""
    ask = wait if ask is None else ask
    out, cache = Path(ctx.OUT), Path(ctx.CACHE)
    stems, proj = cache / name, out / f'{name}.nlmf'
    res = out / f'{name}.{ctx.APP_KIND}.nlmf'
    ana = stems / 'analysis.json'
    hint = stems / 'tempo_hint.json'   # テンポの揺れの手がかり（analyze_song --hint）
    use = {'ana': ana}   # 元のプロジェクトを作る解析（揺れに合わせる方を選んだら、その目盛りで解析し直した物）
    info = info or NP.audio_info(audio)
    make_proj = remake or not proj.exists()
    src0 = audio
    # NLM が開いただけでは読めない場所（\\NAS\… 等）の音源は、最初の段で分けた音のフォルダの source/ へ写して、その写しを使う
    # （元のプロジェクトの音源の場所もその写し・new_project.local_audio・2026-11-03 利用者・案 A）
    copy = make_proj and not NP.nlm_readable(Path(audio).absolute())
    if copy:
        audio = stems / NP.SOURCE_DIR / Path(audio).name

    def to_local(job):
        NP.local_audio(src0, stems, log=lambda s: _say(job, s))

    def analyze_cmd():
        cmd = [sys.executable, '-m', 'automap.analyze_song', audio, '--json', ana, '--hint', hint]
        if bpm is not None:
            cmd += ['--bpm', bpm]
        if lead is not None:
            cmd += ['--lead-ms', lead]
        return cmd

    def separate(job):
        if make_proj and '_side' not in job:   # 曲の解析を裏で始める（元の音源だけを読む＝分けた音を待たない）
            stems.mkdir(parents=True, exist_ok=True)

            def side_analyze(side):
                _say(side, T('srv.import.anaSide', '（音を分けるのと同時に進めた）'))
                run_cmd(job, analyze_cmd(), out=side)
            _side_start(job, step_name('ana'), side_analyze)
        try:
            _separate(job)
        except BaseException:
            if job.get('_side'):   # 音を分けられなかった・やめた＝裏の解析も止める（取り込みは終わる）
                job['_side']['kill']()
            raise

    def _separate(job):
        if (stems / 'separate.json').exists():
            return _say(job, T('srv.import.stemsReuse', '分けた音がもうある（使い回す）: {name}', name=stems.name))
        import setup   # noqa: E402  （app/ の中）
        sep_py, sep_env, variant, pack = setup.sep_target(ctx)
        src, tmp, lk = Path(audio), None, None
        if not info.get('soundfile'):   # soundfile で読めない形式（m4a 等）は ffmpeg で FLAC にしてから分ける
            ff = shutil.which('ffmpeg')
            if not ff:
                raise RuntimeError(T('srv.import.ffmpeg', '{ext} は ffmpeg が無いと読めない（flac・wav・mp3・ogg などにする）', ext=src.suffix))
            tmp = Path(tempfile.mkdtemp(prefix='automap-import-'))
            src = tmp / (Path(audio).stem + '.flac')
            run_cmd(job, [ff, '-nostdin', '-y', '-v', 'error', '-i', audio, '-vn', '-c:a', 'flac', src])
        try:
            if pack:   # NLM と共通の部品: 分ける間はパックの鍵を持つ（ほかのアプリが入れる・消す・分ける間は待つ・やめるで止まる）
                lk = setup.wait_pack(ctx, pack, lambda: bool(job.get('cancel')), lambda s: _say(job, s))
                if lk is not None:   # 待つ間にほかのアプリが消した・入れ替えたかもしれない＝確かめ直す（使えなければ「準備と設定」へ）
                    sep_py, sep_env, variant, again = setup.sep_target(ctx)
                    if not setup.same_dir(again, pack):
                        raise RuntimeError(T('srv.import.sepChanged', '待っている間に、音を分ける部品がほかのアプリで消されたか入れ替えられました → 上の「準備と設定」で確かめてください'))
            # CPU だけの PC は少し軽く（ずらして平均する回数 1＝4 分の曲で約 5 分・GPU は今のまま 2）・「速い」を選んだ時はモデル 1 つ（約 1 分）
            extra = ['--shifts', '1'] if variant == 'cpu' else []
            if fast and variant == 'cpu':   # モデルはパックの中＝鍵を持ったまま確かめ（無ければダウンロードし）、続けて分ける
                fetch_light(job, setup._sep_mod(), pack)
                extra = seplight.ARGS
            run_cmd(job, [sep_py, ROOT / 'tools' / 'separate.py', src, '--out', stems] + extra, env=sep_env)
        finally:
            if lk is not None:
                lk.release()
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)

    def analyze(job):
        if not make_proj:
            _say(job, T('srv.import.anaReuse', '元のプロジェクトがもうある（その解析を使い回す）: {name}', name=proj.name))
            return tempo_drift_note(job, proj)   # 使い回す元のプロジェクトの解析でも知らせる（目盛りはそのまま＝後から画面で替えられる）
        if job.get('_side'):   # 音を分ける段で裏に始めた物を待つ
            _side_wait(job)
        else:
            stems.mkdir(parents=True, exist_ok=True)
            run_cmd(job, analyze_cmd())
        if look_tempo(job, name, stems, ana, hint, ask) == 'warp':
            use['ana'] = warp_analysis(job, audio, stems, ana)

    def project(job):
        if not make_proj:
            return _say(job, T('srv.import.projReuse', '元のプロジェクトを使い回す: {name}', name=proj.name))
        if proj.exists():   # 作り直す: 前の元のプロジェクトの控え（元の .nlmf は書き換えない約束＝消さずに残す）
            bk = out / 'old' / f'{name}.{time.strftime("%Y%m%d-%H%M%S")}.nlmf'
            bk.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(proj, bk)
            _say(job, T('srv.import.projBackup', '前の元のプロジェクトの控え: {path}', path=f'old/{bk.name}'))
        NP.make(audio, proj, use['ana'], title=title, artist=artist, cover=cover, log=lambda s: _say(job, s))

    def compose(job):
        cmd = [sys.executable, '-m', 'automap', 'compose', proj, '--stems', stems, '--form', '--style', '--out', res]
        with _SET_LOCK:   # ここから先は基本設定を変えられない（待つ段が無い時も）
            job['settings_locked'] = True
            st = job.get('settings')
        w = put_settings(ctx, res, job, st) if st is not None else new_settings(ctx, res, job)
        import library as AL   # noqa: E402  （app/ の中）
        # 作り直しと同じ引数: くじの型の集まり（振りにくさの段から）・くじ・新しい作り（ドラムで両手・手本の箱）・振りにくさ・量の目安
        cmd += AL.type_extra(LS.place_tough(w)) + AL.place_extra(None, w) + AL.amount_extra(None, w)
        warm = _Warm(ctx, proj, stems)   # 曲のデータの重い所を、最初の譜面を作っている間に先に（取り込みの後に開くのを待たせない）
        try:
            run_cmd(job, cmd)
        finally:
            warm.stop.set()
        warm.finish(job, res)

    def put_cover(job):   # 元のプロジェクトを使い回した時は、カバー画像を結果のファイルに入れる（元は書き換えない）
        p = ctx.nlmf.load(res)
        dst = NP.set_cover(p, res, cover, stem=name)
        ctx.cli._save(p, res)   # 書いた時の指紋も残す（次の作り直しで「NLM で直した」と取り違えない）
        _say(job, T('srv.import.np.cover', 'カバー画像: {name}', name=dst.name))

    steps = ([(step_name('copy'), to_local)] if copy else []) + [(step_name('sep'), separate), (step_name('ana'), analyze),
                                                                  (step_name('proj'), project)]
    if wait:
        steps.append((step_name('wait'), wait_for_settings))
    steps.append((step_name('first'), compose))
    if cover and not make_proj:
        steps.append((step_name('cover'), put_cover))
    return [(label, _stoppable(fn)) for label, fn in steps]


# ---- 音の分け方「標準」と「速い」（2026-12-29・app/seplight.py） ----

def split_info(ctx):
    """音の分け方を選べる PC（CPU 版の部品が使える）なら {'speed': 覚えている選び, 'ready': 「速い」のモデルをダウンロードしてあるか, 'bytes': その大きさ}・
    GPU 版・開発の PC・部品がまだの時は None（画面に選びを出さない）"""
    import setup   # noqa: E402  （app/ の中）
    cfg = config.load(ctx.CONFIG)
    st = setup.sep_state(cfg)
    if not st.get('ok') or st.get('variant') != 'cpu':
        return None
    m = setup._sep_mod()
    return {'speed': seplight.speed_of(cfg), 'ready': seplight.have(m, st['dir']), 'bytes': seplight.total(m)}


def fetch_light(job, m, pack):
    """「速い」のモデルをパックの中にそろえる（無ければダウンロード・進み具合は記録の 1 行を書き直す・パックの鍵を持って呼ぶ）。だめな時は RuntimeError で取り込みを止める"""
    said = [None]

    def progress(done, size):
        pct = min(100, int(100 * done / size))
        if pct != said[0]:
            said[0] = pct
            job['log'] = _collapse(job['log'] + '\r' + T('srv.import.fast.get', '「速い」のモデルをダウンロードしている {pct}%（{done} / {all} MB・初めての時だけ）',
                                                          pct=pct, done=round(done / 1e6), all=round(size / 1e6)))
    try:
        seplight.ensure(m, pack, lambda: bool(job.get('cancel')), progress)
    finally:
        if said[0] is not None:
            job['log'] += '\n'


# ---- テンポの揺れ（2026-12-28・docs/アプリ仕様.md 29 節・目盛りの中身と後から替える所は app/tempogrid.py・推定は automap/tempo_find.py） ----

def look_tempo(job, name, stems, ana, hint, wait):
    """曲の解析の後: 揺れの手がかりが小さい曲（ほとんど）は何もしない（時間も掛けない・何も出さない）。大きい曲は、分けた音から揺れに合わせた目盛りを
    推定する（10 秒ほど）。作れたら、wait（画面からの取り込み）は利用者が選ぶまで待つ・ほかは一定のまま知らせを残す → 'flat' か 'warp'。
    推定に失敗しても取り込みは止めない（一定のまま）"""
    import tempogrid as TG   # app/ の中
    from automap import analyze_song, tempo_find
    an = TG._read(ana) or {}
    h = TG._read(hint) or dict(an.get('grid') or {}, lead_ms=(an.get('grid') or {}).get('leadMs'))   # 手がかりの無い前の解析
    if (h.get('hint') or 0) < tempo_find.HINT_MIN and analyze_song.tempo_drift(an) is None:
        return 'flat'
    try:
        if not h.get('bpm'):
            raise ValueError(T('srv.import.np.noGrid', '曲の解析の結果に目盛り（grid.bpm）が無い'))
        _say(job, T('srv.import.tempoLook', 'テンポが途中で変わっていないか、分けた音で確かめている（10 秒ほど）'))
        run_cmd(job, TG.find_cmd(stems, h['bpm'], h['lead_ms']))
        d = TG.found_of(stems, h['bpm'], h['lead_ms'])
        if not d or d['verdict'] != 'parts':
            tempo_drift_note(job, ana)
            return 'flat'
        if wait:
            TG.make_clicks(stems)
    except Exception as e:   # noqa: BLE001
        if job.get('cancel'):
            raise
        _say(job, T('srv.import.tempoLookFail', '（テンポの揺れは確かめられなかった: {err}）', err=e))
        tempo_drift_note(job, ana)
        return 'flat'
    if not wait:   # まとめて・確認なしの取り込み: 一定のまま進めて、知らせを残す（画面の「BPM」のボタンが橙になる）
        TG.choose(stems, 'flat', by='auto')
        job['tempo_left'] = True
        _say(job, '⚠ ' + T('srv.import.tempoLeft', '途中でテンポが変わる曲です。確かめずに、一定のテンポで作りました。上の「BPM」のボタンから、揺れに合わせて作り直せます。'))
        return 'flat'
    to = wait_for_tempo(job, TG.view_of(name, stems, d))
    TG.choose(stems, to)
    TG.drop_clicks(stems)
    return to


def wait_for_tempo(job, view, poll=None):
    """利用者が目盛りを選ぶ（POST /api/import/tempo → job['tempo_to']）まで待つ → 'flat' か 'warp'。やめる（job['cancel']）で止まる。
    待つ間は job['tempo_ask']＝真・job['tempo']＝画面の選びが要る物（tempogrid.view_of）"""
    job['tempo'], job['tempo_ask'] = view, True
    _say(job, T('srv.import.tempoAsk', '途中でテンポが変わる曲です。取り込みの窓で、一定のテンポで作るか、揺れに合わせるかを選んでください'))
    try:
        while job.get('tempo_to') is None:
            if job.get('cancel'):
                raise RuntimeError(T('ui.cancelled', 'やめた'))
            time.sleep(WAIT_POLL if poll is None else poll)
    finally:
        job['tempo_ask'] = False
    _say(job, T('srv.import.tempoWarp', 'テンポの揺れに合わせて作る') if job['tempo_to'] == 'warp' else T('srv.import.tempoFlat', '一定のテンポで作る'))
    return job['tempo_to']


def warp_analysis(job, audio, stems, ana):
    """揺れに合わせた目盛りで構成（区間・マーカー）を解析し直す → 新しい解析のファイル（元の解析はそのまま残す＝一定に戻す時に使う）"""
    import tempogrid as TG   # app/ の中
    d = TG.found_of(stems)
    grid, out = stems / 'tempo_grid.json', stems / 'analysis.warp.json'
    grid.write_text(json.dumps({'bpm': d['bpm'], 'lead_ms': d['lead_ms'], 'parts': d['parts']}), encoding='utf-8')
    shutil.copy2(ana, stems / 'analysis.flat.json')
    try:
        run_cmd(job, TG.regrid_cmd(audio, grid, ana, out))
    finally:
        grid.unlink(missing_ok=True)
    return out


def tempo_drift_note(job, path):
    """テンポが揺れているのに、揺れに合わせた目盛りを作れなかった曲なら知らせる（2026-12-07 利用者・取り込みは止めない）: 曲の解析の結果（cache/<名前>/analysis.json か、
    元のプロジェクト .nlmf の analysis）の揺れの幅が境目（automap/analyze_song.DRIFT_WARN_PCT＝NLM の画面と同じ）より大きい時。
    曲全体を 1 つの BPM で作る＝途中からノーツが音と合わなくなる。job['tempo_drift']＝揺れの幅（％・小数 1 桁）＝画面（importer.js）が
    取り込みの窓と終わりの報告に目立つ形で出す・記録にも 1 行 → 揺れの幅か None（読めない・揺れていない）"""
    from automap import analyze_song   # 使う時に読む（サーバーの起動で読まない）
    try:
        d = json.loads(Path(path).read_bytes().decode('utf-8-sig'))
    except (OSError, ValueError):
        return None
    pct = analyze_song.tempo_drift(d.get('analysis', d) if isinstance(d, dict) else None)
    if pct is None:
        return None
    job['tempo_drift'] = round(pct, 1)
    _say(job, '⚠ ' + T('srv.import.tempoDrift', 'テンポが揺れている曲です（区間ごとのテンポの幅 {pct}%・ライブ録音やテンポの変わる曲の疑い）。'
                                                 '1 つの BPM で作るので、途中からノーツが音と合わなくなることがあります。', pct=f'{job["tempo_drift"]:.1f}'))
    return job['tempo_drift']


def wait_for_settings(job, poll=None):
    """基本設定（job['settings']）が届くまで待つ。届いていればすぐ抜ける。やめる（job['cancel']）で止まる。
    待つ間は段が「基本設定を待つ」のまま（/api/job で画面に分かる）。サーバーが止まって届かないまま待つのは構わない（やめるで止まる）"""
    said = False
    while True:
        with _SET_LOCK:
            st = job.get('settings')
            if st is not None:
                job['settings_locked'] = True   # 抜けたら決め直せない（受け口が断る）
                break
        if job.get('cancel'):
            raise RuntimeError(T('ui.cancelled', 'やめた'))
        if not said:
            _say(job, T('srv.import.waiting', '基本設定（量と難しさ）を待っている（取り込みの窓で「この設定で作る」）'))
            said = True
        time.sleep(WAIT_POLL if poll is None else poll)
    _say(job, T('srv.import.set.got', '基本設定: {label}', label=st.get('label') or ''))


def settings_of(amount=None, tough=0):
    """画面から来た基本設定 → job['settings']（amount＝量の目安（library_use.amount_of の形・None＝自動）・tough＝振りにくさ
    （library_setting.TOUGH_STEPS・初めの値 0）・説明・受けた時刻）。前の型のライブラリ（年・難易度・型の頻度）は 2026-11-28 に除いた＝
    型の範囲は振りにくさの段から（library_setting.TOUGH_TYPES）"""
    if tough is None:
        tough = 0
    if isinstance(tough, bool) or not isinstance(tough, (int, float)) or LS.tough_of(tough) != tough:
        raise ValueError(T('srv.import.set.badTough', '振りにくさは {lo}〜{hi} の整数（{got}）', lo=LS.TOUGH_STEPS[0], hi=LS.TOUGH_STEPS[-1], got=tough))
    if amount is not None and LU.amount_of(amount) is None and not (isinstance(amount, dict) and amount.get('mode') == 'auto'):
        raise ValueError(T('srv.import.set.badAmount', '量の目安が読めない: {got}', got=amount))
    return _settings_text({'amount': LU.amount_of(amount), 'tough': int(tough), 'at': round(time.time(), 1)})


def _settings_text(st):
    """基本設定に画面と記録の字（short・label＝今の言語）を足す → st"""
    t = st['tough']
    short = T('srv.import.set.short', '量の目安 {amount}・振りにくさ {tough}（{name}）', amount=LU.amount_short(st['amount']),
              tough=f'{t:+d}' if t else '0', name=LS.TOUGH_TEXT.get(t))
    st.update(short=short, label=T('srv.import.set.label', '{text}・型は {types}', text=short, types=LS.types_text(t)))
    return st


def put_settings(ctx, res, job, st):
    """基本設定（settings_of の答え）を作業ファイルに入れる（作業ファイルがもうあっても基本設定が勝つ）: 量の目安 → amount（自動＝書かない）・
    振りにくさ → place.tough（0＝書かない）。前の型のライブラリ（library）は外す → 作業ファイル。データベースが使えない PC でも決めた物を
    入れる（最初の譜面は compose が「型のデータベースが使えない（理由）」で止まる）"""
    wp = ctx.work_path(res)
    w = json.loads(wp.read_text(encoding='utf-8')) if wp.exists() else ctx.default_work(res)
    w.pop('library', None)
    if st.get('amount'):
        w['amount'] = st['amount']
    else:
        w.pop('amount', None)
    pl = {k: v for k, v in (w.get('place') or {}).items() if k != 'tough' and k not in LS.PLACE_DROPPED} if isinstance(w.get('place'), dict) else {}
    t = LS.tough_of(st.get('tough') or 0)
    if t:
        pl['tough'] = t
    if pl:
        w['place'] = pl
    else:
        w.pop('place', None)
    ctx.save_work(res, w)
    _say(job, T('srv.import.set.put', '基本設定: {label}（後で画面の「量と難しさ」で変えられる）', label=st.get('label') or ''))
    ok, err, _ = LU.available()
    if not ok:
        _say(job, T('srv.import.noDb', '型のデータベースが使えない（{err}）＝最初の譜面は作れない（「準備と設定」で型のライブラリを確かめる）', err=err))
    _box_note(job)
    return w


def _box_note(job):
    """手本の箱の表が使えなければ知らせる（最初の譜面は compose が melody.box_problem の字で止まる・2026-11-28）"""
    from automap import melody
    p = melody.box_path()
    why = melody.box_problem(p) if p is not None else None
    if why:
        _say(job, T('srv.import.noBox', '{why}＝最初の譜面は作れない（「準備と設定」で確かめる・配布物は data フォルダに入っている）', why=why))


def new_settings(ctx, res, job):
    """基本設定の段が無い取り込み（plan(wait=False)）で、基本設定も届いていない時: 作業ファイルが無ければ新しい曲の既定（量は自動・振りにくさ 0）で
    作る。作業ファイルがもうあればそのまま → 作業ファイル"""
    wp = ctx.work_path(res)
    if wp.exists():
        w = ctx.load_work(res)
        _say(job, T('srv.import.set.keep', '量と難しさ: 作業ファイルの設定のまま（振りにくさ {tough}・型は {types}）',
                    tough=f'{LS.place_tough(w):+d}', types=LS.types_text(LS.place_tough(w))))
        return w
    ok, err, _ = LU.available()
    if not ok:
        _say(job, T('srv.import.noDb', '型のデータベースが使えない（{err}）＝最初の譜面は作れない（「準備と設定」で型のライブラリを確かめる）', err=err))
    _box_note(job)
    w = ctx.default_work(res)
    ctx.save_work(res, w)
    _say(job, T('srv.import.set.new', '量と難しさ: 新しい曲の既定（量の目安 自動・振りにくさ 0・型は {types}。画面の「量と難しさ」で変えられる）',
                types=LS.types_text(0)))
    return w


def _stoppable(fn):
    """やめる（job['cancel']）と、次の段に入らずに止める"""
    def w(job):
        if job.get('cancel'):
            raise RuntimeError(T('ui.cancelled', 'やめた'))
        fn(job)
    return w


# ---- 受け口 ----

def _num(v, lo, hi, what, digits=None):
    if v in (None, ''):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(T('srv.import.num.nan', '{what} は数で入れる（空なら自動）', what=what))
    if not lo <= x <= hi:
        raise ValueError(T('srv.import.num.range', '{what} は {lo}〜{hi}（空なら自動）', what=what, lo=f'{lo:g}', hi=f'{hi:g}'))
    return round(x, digits) if digits else int(round(x))


def _guard(fn):
    """受け答えの中の思わぬ失敗も 400（server は ValueError・FileNotFoundError・KeyError だけを 400 にする）"""
    def w(arg):
        try:
            return fn(arg)
        except (ValueError, FileNotFoundError, KeyError):
            raise
        except Exception as e:   # noqa: BLE001
            raise ValueError(f'{type(e).__name__}: {e}')
    return w


def routes(ctx):
    """({GET のパス: fn(問い合わせ)}, {POST のパス: fn(本文)})"""

    def pick(b):
        kind = 'image' if b.get('kind') == 'image' else 'audio'
        if not _PICK_LOCK.acquire(blocking=False):
            raise ValueError(T('srv.import.pick.busy', 'ファイルを選ぶ窓がもう開いている（タスクバーを見る）'))
        try:
            p = PICKER(kind, _LAST_DIR.get(kind) or _LAST_DIR.get('audio'))
        finally:
            _PICK_LOCK.release()
        if p:
            _LAST_DIR[kind] = str(Path(p).parent)
            if kind == 'image':
                if Path(p).suffix.lower() not in NP.IMAGE_EXTS:
                    raise ValueError(T('srv.import.coverType', 'カバー画像は jpg・png'))
                _SEEN.add(str(Path(p)))
        return {'path': p}

    def probe(b):
        p = clean_path(b.get('path'))
        if not p.is_file():
            raise FileNotFoundError(T('srv.import.noFile', 'そのファイルは無い: {path}', path=p))
        if p.suffix.lower() not in NP.AUDIO_EXTS:
            raise ValueError(T('srv.import.notAudio', '音源のファイルを選ぶ（{exts}）', exts=T('ui.sep', '・').join(e[1:] for e in NP.AUDIO_EXTS)))
        p = p.resolve()
        info = NP.audio_info(p)
        if not info['seconds']:
            raise ValueError(T('srv.import.unreadable', '音源を読めない（形式が違うか壊れている。m4a 等は ffmpeg が要る）'))
        if not info['soundfile'] and not shutil.which('ffmpeg'):
            raise ValueError(T('srv.import.ffmpeg', '{ext} は ffmpeg が無いと読めない（flac・wav・mp3・ogg などにする）', ext=p.suffix))
        _LAST_DIR['audio'] = str(p.parent)
        covers = NP.cover_candidates(p)
        _SEEN.update(covers)
        name = NP.safe_name(info['title'] or p.stem)
        return {'path': str(p), 'file': p.name, 'title': info['title'] or p.stem, 'artist': info['artist'], 'tagged': bool(info['title']),
                'seconds': info['seconds'], 'sr': info['sr'], 'channels': info['channels'], 'format': info['format'],
                'ffmpeg': not info['soundfile'], 'covers': covers, 'name': name, 'exists': dict(conflicts(ctx, name), split=split_info(ctx))}

    def check(b):
        name = NP.safe_name(b.get('name'))
        return dict(conflicts(ctx, name), split=split_info(ctx))

    def cover(q):
        p = str(Path(q.get('path') or ''))
        if p not in _SEEN or not Path(p).is_file():
            raise FileNotFoundError(T('srv.import.coverDenied', 'その画像は出せない'))
        return Path(p)

    def start(b):
        audio = clean_path(b.get('path')).resolve()
        if not audio.is_file():
            raise FileNotFoundError(T('srv.import.noFile', 'そのファイルは無い: {path}', path=audio))
        name = NP.safe_name(b.get('name') or audio.stem)
        c = conflicts(ctx, name)
        if c['blocked']:
            raise ValueError(T('srv.import.blocked', '「{name}」はもう取り込んである（{files}）。名前を変えるか、一覧から開く', name=name,
                               files=T('ui.sep', '・').join(c['results'])))
        if running_import(ctx):
            raise ValueError(T('srv.import.running', 'ほかの曲を取り込んでいる（終わってから）'))
        if ctx.busy(f'{name}.{ctx.APP_KIND}.nlmf'):
            raise ValueError(T('ui.songBusy', 'この曲は今作り直している'))
        title = str(b.get('title') or '').strip()[:200] or audio.stem
        artist = str(b.get('artist') or '').strip()[:200]
        bpm = _num(b.get('bpm'), 30, 400, 'BPM', 2)
        lead = _num(b.get('lead'), 0, 10000, T('srv.import.leadMs', '無音追加（ms）'))
        remake = bool(b.get('remake'))
        if c['project'] and not remake and (bpm is not None or lead is not None):
            raise ValueError(T('srv.import.projExists', '元のプロジェクトがもうある。BPM・無音追加を変えるなら「元のプロジェクトを作り直す」に'))
        cov = b.get('cover') or None
        if cov:
            cov = str(Path(cov))
            if cov not in _SEEN or not Path(cov).is_file():
                raise ValueError(T('srv.import.coverPick', 'カバー画像は候補か「別の画像」で選んだ物'))
        speed = b.get('speed')   # 音の分け方（画面が CPU 版の部品の人にだけ聞く）。無ければ覚えている選び
        if speed is not None and speed not in seplight.SPEEDS:
            raise ValueError(T('srv.import.fast.badSpeed', '音の分け方は std か fast（{got}）', got=speed))
        split = split_info(ctx)
        if split and speed and speed != split['speed']:   # 次の取り込みでも同じ選びから
            config.update({seplight.KEY: 'fast' if speed == 'fast' else None}, ctx.CONFIG)
        fast = bool(split) and (speed or split['speed']) == 'fast'
        info = NP.audio_info(audio)
        meta = {'settings': settings_of(b.get('amount'), b.get('tough', 0))} if any(k in b for k in SETTING_KEYS) else {}   # 始める時に基本設定を渡してもよい（待つ段をすぐ抜ける）
        steps = plan(ctx, audio, name, title, artist, bpm, lead, cov, remake, info, wait=True, ask=not meta, fast=fast)   # 基本設定を渡して始めた＝確認なし（まとめて取り込む）
        res = Path(ctx.OUT) / f'{name}.{ctx.APP_KIND}.nlmf'

        def done(job):
            rp = res.with_name(res.name[:-len('.nlmf')] + '.report.md')
            if job['state'] == 'done' and rp.exists():
                job['report'] = rp.read_text(encoding='utf-8')

        j = ctx.start_job(res.name, steps, kind=KIND, after=done, song=name, title=title, audio=str(audio), fast=fast, **meta)
        return {'id': j['id'], 'song': name}

    def settings(b):
        """POST /api/import/settings {id, amount（量の目安・null＝自動）, tough（振りにくさ・無ければ 0）}: 基本設定を覚える。最初の譜面の段が
        始まるまでは何度でも決め直せる。前の library（型のライブラリ）は受けても使わない（2026-11-28 に除いた）"""
        j = ctx.JOBS.get(b.get('id'))
        if not j or j.get('kind') != KIND:
            raise KeyError(T('srv.import.noJobRestart', 'その取り込みは無い（サーバーを起動し直した？）'))
        if not any(k in b for k in SETTING_KEYS):
            raise ValueError(T('srv.import.set.need', 'amount か tough が要る（amount の null＝量は自動）'))
        st = settings_of(b.get('amount'), b.get('tough', 0))   # 字も先に作る（入れた後に時間をかけない＝続けて決め直した物が待つ段の抜け際に間に合う）
        with _SET_LOCK:
            if j['state'] != 'running':
                raise ValueError(T('srv.import.ended', 'その取り込みはもう終わった'))
            if j.get('settings_locked'):
                raise ValueError(T('srv.import.set.locked', 'もう最初の譜面を作り始めたので基本設定は変えられない（できた後で上の「量と難しさ」の窓で変えて作り直す）'))
            j['settings'] = st
        return {'ok': True, 'settings': st}

    def tempo(b):
        """POST /api/import/tempo {id, to: 'flat'|'warp'}: 途中でテンポが変わる曲の選び（待っている間だけ・look_tempo）"""
        j = ctx.JOBS.get(b.get('id'))
        if not j or j.get('kind') != KIND:
            raise KeyError(T('srv.import.noJobRestart', 'その取り込みは無い（サーバーを起動し直した？）'))
        if b.get('to') not in ('flat', 'warp'):
            raise ValueError(T('srv.tempo.badTo', 'テンポは「一定」か「揺れに合わせる」のどちらかです'))
        if j['state'] != 'running' or not j.get('tempo_ask'):
            raise ValueError(T('srv.import.tempoLate', 'もう選んであります（できた後で、上の「BPM」のボタンから替えられます）'))
        j['tempo_to'] = b['to']
        return {'ok': True}

    def cancel(b):
        j = ctx.JOBS.get(b.get('id'))
        if not j or j.get('kind') != KIND:
            raise KeyError(T('srv.import.noJob', 'その取り込みは無い'))
        if j['state'] == 'running':
            j['cancel'] = True
            pr = j.get('proc')
            if pr:
                pr.kill()
            for fn in list(j.get('_on_cancel') or []):   # 裏で動かしている段（曲の解析）も止める
                fn()
        return {'ok': True}

    return ({'/api/import/cover': _guard(cover)},
            {'/api/import/pick': _guard(pick), '/api/import/paste': _guard(lambda b: {'path': str(save_pasted(b.get('data')))}),
             '/api/import/probe': _guard(probe), '/api/import/check': _guard(check),
             '/api/import/start': _guard(start), '/api/import/settings': _guard(settings), '/api/import/tempo': _guard(tempo), '/api/import/cancel': _guard(cancel)})
