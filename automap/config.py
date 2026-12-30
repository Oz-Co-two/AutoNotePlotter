# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""設定（PC ごとの場所・好み）の置き場所と読み書き（docs/アプリ仕様.md 21 節・2026-11-03）。

配布物のふり（環境変数 AUTOMAP_AS_DIST＝同梱物の場所・tools/dist/checkset.py dev）: ソースのまま配布物と同じに動かす
（app/config.local.json・.venv-sep・開発用の型のデータベースを見ない・同梱物はその場所から・更新はしない）。

置き場所: 環境変数 AUTOMAP_CONFIG → app/config.local.json（開発の PC・git の管理外）→ 使う人ごとの場所
<LOCALAPPDATA>/AutoNotePlotter/config.json（配布物＝config.local.json を入れない・アプリの場所（Program Files 等）に書かない・更新で消えない）。
各モジュールの CONFIG は読み込んだ時の path()（テストはそれを差し替える）。

項目（どれも省略できる）:
- work_dir: 作業の場所（out/＝結果のファイル・cache/＝分けた音。無ければリポジトリの out/・cache/＝開発の PC）
- sep_dir・sep_variant: 音を分ける部品（PyTorch＋Demucs）を入れた場所と種類（tools/sep_install.py・無ければ開発の .venv-sep）
- sep_speed: 音の分け方（CPU 版の部品の人だけ・'fast'＝速い・無い＝標準・app/seplight.py）
- setup_done: 初回の設定画面を終えた
- update_check・update_skip・update_ng（アプリの更新・控えた急ぎと NG・app/update.py）・bs_levels・bs_playlists・mapper_name・bs_playlist_last（Beat Saber への書き出し）
- nlm_exe・nlm_rating_exe・library_db・library_root・custom_levels・library_own・njs_auto・njs_offset・expand_step_pct（それぞれのモジュール）
- titlebar: 窓のアプリの枠（'windows'＝Windows のタイトルバーのまま・無い＝消して上の列に ─ □ × を出す・app/window_frame.py・画面には出さない）
- lang: 画面の言語（言語の記号・無い・'auto'＝OS の表示言語・automap/i18n.py）。利用者の言語パックの置き場は lang_dir()
"""
import itertools
import json
import os
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / 'app' / 'config.local.json'
APP_NAME = 'AutoNotePlotter'
AS_DIST_ENV = 'AUTOMAP_AS_DIST'   # 配布物のふり（tools/dist/checkset.py dev・docs/アプリ仕様.md 23 節）＝同梱物の場所


def app_dir():
    """使う人ごとの置き場所（設定・窓の覚え・記録）"""
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / APP_NAME


def packaged():
    """本物の配布物（埋め込み用の Python がアプリの隣にある＝tools/dist/build_embed.py の形）か"""
    return (ROOT / 'runtime').is_dir()


def as_dist():
    """配布物のふり（ソースのまま動かし、開発の PC にしか無い物＝app/config.local.json・.venv-sep・開発用の
    型のデータベースを見ない）の同梱物の場所か None。同梱物（data/・parts/・runtime/）はその場所から読む"""
    p = os.environ.get(AS_DIST_ENV)
    return Path(p) if p else None


def distributed():
    """配布物として動くか（本物の配布物か、配布物のふり）。アプリの更新だけは本物の配布物でしか動かない（packaged・app/update.py）"""
    return packaged() or as_dist() is not None


def app_root():
    """配布物の形で見たアプリの場所（同梱物 data/・parts/・runtime/ と、作業の場所が決まる前の out/・cache/）。
    配布物のふりは同梱物の場所（リポジトリの out/・cache/ を見ない）・ほかはリポジトリ＝配布物のフォルダ"""
    return as_dist() or ROOT


def path():
    p = os.environ.get('AUTOMAP_CONFIG')
    if p:
        return Path(p)
    if DEV.exists() and as_dist() is None:
        return DEV
    return app_dir() / 'config.json'


def lang_dir(p=None):
    """利用者の言語パックの置き場（automap/i18n.py）: 設定ファイルと同じ場所の lang/（配布物は <LOCALAPPDATA>/AutoNotePlotter/lang/・
    AUTOMAP_CONFIG の設定の写しはそのフォルダの lang/）。開発の PC（設定が app/config.local.json）は git の管理外の app/lang.local/。
    同梱の訳（リポジトリの頭の lang/）はここへ写さない（読む時に重ねるだけ）"""
    p = Path(p or path())
    try:
        dev = p.resolve() == DEV.resolve()
    except OSError:
        dev = False
    return ROOT / 'app' / 'lang.local' if dev else p.parent / 'lang'


# 読み書きが重なった時（2026-12-06・docs/開発メモ/アプリのサーバーと守り.md）: Windows では、置き換え（os.replace）の最中に開くと
# PermissionError になり（前は load が「設定が無い」＝空を返した）、読んでいる最中のファイルへの置き換えも PermissionError になる
# （前は update が失敗した）。どちらも一瞬なので、少し待ってやり直す。update はプロセスの中で 1 つずつ（読んでから書くまでに
# ほかの update が割り込むと、その変更が消えた）・一時ファイルの名前も呼び出しごとに別（同じ名前に 2 つが同時に書くと設定が壊れた）
READ_WAIT = 1.0       # 在るのに開けない時に読み直す長さ（秒）
REPLACE_WAIT = 5.0    # 置き換えを断られた時にやり直す長さ（秒）
BAD_JSON_TRIES = 3    # 読み損ねた（JSON が途中まで・壊れている）時に読む回数（アプリの書き方では途中までは見えない＝手で直した時など）
_LOCK = threading.RLock()
_SEQ = itertools.count()


def _pause(delay):
    time.sleep(delay)
    return min(delay * 2, 0.02)


def _read(p):
    """設定のファイル → (字, 読んだ中身) か None（本当に無い）。在るのに開けない時は READ_WAIT 秒まで、読み損ねた時は BAD_JSON_TRIES 回まで
    読み直し、それでも駄目なら最後の例外（OSError・ValueError）を投げる"""
    end, delay, bad = time.monotonic() + READ_WAIT, 0.002, 0
    while True:
        try:
            raw = p.read_bytes().decode('utf-8-sig')
            return raw, json.loads(raw)
        except FileNotFoundError as e:
            if not p.exists():
                return None
            err = e
        except OSError as e:
            err = e
        except ValueError as e:
            err, bad = e, bad + 1
            if bad >= BAD_JSON_TRIES:
                raise
        if time.monotonic() >= end:
            raise err
        delay = _pause(delay)


def _replace(tmp, p):
    """os.replace。相手（読んでいる最中の別のスレッド・プロセス・ウイルス対策など）が開いていて断られた（PermissionError）時は
    REPLACE_WAIT 秒までやり直す"""
    end, delay = time.monotonic() + REPLACE_WAIT, 0.002
    while True:
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise
        delay = _pause(delay)


def load(p=None):
    """設定 → dict（無い時は空。在るのに開けない・読み損ねた時は少し待って読み直し、それでも駄目なら空）"""
    try:
        got = _read(Path(p or path()))
    except (OSError, ValueError):
        return {}
    cfg = got[1] if got else {}
    return cfg if isinstance(cfg, dict) else {}


def update(changes, p=None):
    """設定の項目を書く（値が None の項目は消す）。ほかの項目・字下げ・行の終わり（CRLF）はそのまま、一時ファイルに書いてから置き換える
    （書いている途中で止まっても設定を壊さない）。設定が読めない時は書かない（ValueError）→ 書いた後の設定。
    changes は {項目: 値} か、読んだ設定 → {項目: 値} の関数（読んだ値から決める変更＝ui_prefs に足す等。読んでから書くまでに
    ほかの update が割り込まない・load が空を返した時に、ほかの項目を消した物で上書きしない）"""
    p = Path(p or path())
    with _LOCK:
        try:
            got = _read(p)
        except ValueError as e:
            raise ValueError(f'設定のファイル {p.name} を読めないので書かない（{e}）')
        cfg, nl = {}, '\n'
        if got is not None:
            raw, cfg = got
            if not isinstance(cfg, dict):
                raise ValueError(f'設定のファイル {p.name} の形が違うので書かない')
            nl = '\r\n' if '\r\n' in raw else '\n'
        if callable(changes):
            changes = changes(cfg)
        for k, v in changes.items():
            if v is None:
                cfg.pop(k, None)
            else:
                cfg[k] = v
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f'{p.name}.{os.getpid()}-{next(_SEQ)}.tmp')
        try:
            with open(tmp, 'w', encoding='utf-8', newline='') as f:
                f.write(json.dumps(cfg, ensure_ascii=False, indent=1).replace('\n', nl) + nl)
            _replace(tmp, p)
        except BaseException:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
    return cfg


def work_dir(cfg=None):
    """作業の場所（設定の work_dir）か None（＝リポジトリの out/・cache/）"""
    w = (load() if cfg is None else cfg).get('work_dir')
    return Path(w) if w else None


def out_dir(cfg=None):
    w = work_dir(cfg)
    return w / 'out' if w else app_root() / 'out'


def cache_dir(cfg=None):
    w = work_dir(cfg)
    return w / 'cache' if w else app_root() / 'cache'
