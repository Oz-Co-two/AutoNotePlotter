# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""初回の設定画面（準備と設定）と、起動のたびの準備の確かめ（docs/アプリ仕様.md 21 節・2026-11-03 利用者）。

利用者と決めたこと: 音を分ける部品は初回の設定画面で入れる・起動のたびに揃っているかを確かめ、足りなければ入れ直しを続きから再開する
案内を出す（部品が無いと動かない）・入れる前に必要な容量と入れる場所を必ず予告する・何に使うかを必ず説明する（譜面の置き方は
BeatLeader のランク譜面の型で自動で決める＝音を分ける部品は曲を理解するための物）。画面は static/js/setup.js。

揃っているかを見る物（ready＝5つとも）:
- 作業の場所（設定の work_dir＝out/・cache/ の親）: 開発の PC（配布物でない）は決めていなくてもリポジトリの out/・cache/。
- 音を分ける部品: 設定の sep_dir（tools/sep_install.py で入れたパック・check で揃っているか）か、開発の PC の .venv-sep か、
  NLM（Non-Linear Mapper）と共通の案内ファイルの先のパック（下の「NLM と共通の部品」）。
  入れている途中で止まった物は設定の sep_pending（{dir, variant[, shared]}）＝画面は「続きから入れる」。
  NLM と共通の部品（2026-12-13 利用者・tools/sep_install.py の節「両アプリ共通の約束」）: 部品は先に入れたアプリの場所に 1 つだけ置き、
  置き場を案内ファイル（<LOCALAPPDATA>/StemSeparatorPack/pack.json・環境変数 AUTOMAP_SEP_SHARED で差し替え）に書く。使う順は sep_state
  （自分の sep_dir に入れた・入れかけの物 → 自分の入れかけ（sep_pending）→ 開発の PC の .venv-sep → 案内ファイルの先のパック → 無し）。
  案内ファイルはファイル由来＝必ず sep_install.read_pointer を通す。設定の sep_dir は ANP が自分で入れた置き場だけ（NLM はそれを
  「ANP が入れたパック」と読む）＝案内のパックを使う・更新する時は書かない。入れる・消す・分ける・引っ越す間はパックの鍵（use.lock）を持ち、
  ほかのアプリが持っていれば入れる・消すは断り、分けるは待つ（取り消せる・importer.py）。
  版の 2 段（2026-11-03 利用者）: check に設定の update_ng（app/update.py が配布元の update.json から控えた「使ってはいけない版」）を渡す。
  入っている版が確かめた組と違っても、最低の版以上で NG でなければ揃っている扱い（sep.stage 'recommended'＝画面は「おすすめの状態では
  ありません」と上の列の小さな印）。最低の版より古い・NG・入っていない・壊れている時だけ止める（'required'）。確かめた組そのものに NG が
  あれば部品の入れ直しでは直らない（sep.app_update＝「アプリの更新が必要です」・インストールも断る）。
- 型のライブラリ: automap/library_db.db_path（配布物は data/library-dist.sqlite）。
- 手本の箱の表（2026-11-28・box_state）: automap/melody.box_path（配布物は data/melody-box.sqlite＝tools/library_build/make_box_dist.py）。
  無い・版が合わないと作り直しが止まる（melody.box_problem の字）＝型のライブラリと同じく揃っているかに入れる（画面は「4. 型のライブラリ」の欄）。
- ★を測る部品（nlm-rating・MIT）: automap/rating.rating_exe（配布物は parts/nlm-rating に同梱）。NJS の決め方・難易度の展開の目安に使う
  （2026-11-03 利用者「レーティングの部品も必須」）。
無くてもアプリは動く物: NLM（手直し・ライティング。Beat Saber への書き出しは app/bsexport.py で NLM が無くてもできる）。

受け口（server.connect が routes(ctx) をつなぐ）:
  GET  /api/setup/status                 → status()（sep に版の段・変わる部品・差分のダウンロード量。ng＝控えた NG の理由と日）
  GET  /api/setup/plan?dir=&variant=     → sep_install.plan（必要な容量・入れる場所の空き・何を取ってくるか・GPU の見分け）＋ ng_set
  POST /api/setup/settings {work_dir?, nlm_exe?, nlm_rating_exe?}  → 設定に書く（空の文字＝外す）・作業の場所は作って書けるか確かめる
  POST /api/setup/install {dir, variant} → 音を分ける部品を入れる作業（kind='setup'・/api/job で進み具合 progress・やめる＝/api/job/cancel）。
                                           入っているパックの更新も同じ（違う部品だけ取り直す）。確かめた組が NG なら断る。
                                           NLM と共通のパック（案内ファイルの先）を使っている時は、そこだけ（2 つ目は入れない）
  POST /api/setup/remove {}              → 今使う音を分ける部品を消す作業（kind='sepremove'・案内ファイルがそこを指していれば消す・
                                           自分の sep_dir なら設定から外す）。ほかのアプリが使っている・作業中は断る
  POST /api/setup/pick {kind: folder|exe, initial}  → この PC の窓で選ぶ
  POST /api/setup/done                   → 初回の設定画面を終えた（setup_done）
  GET  /api/setup/move-plan?dir=         → 作業フォルダの引っ越しの見積もり（app/relocate.py）
  POST /api/setup/move {new_dir}         → 作業フォルダを引っ越す作業（kind='move'・/api/job で進み具合）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / 'tools'), str(ROOT / 'app')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from automap import config  # noqa: E402
from automap import library_db  # noqa: E402
from automap.i18n import T  # noqa: E402  （画面に出る文はキーで訳す・既定の文は日本語・docs/開発メモ/多言語.md）
from automap import i18n  # noqa: E402  （子のプロセスへ言語を渡す・音を分ける部品の道具の文を訳し直す）

DEV_SEP = ROOT / '.venv-sep' / 'Scripts' / 'python.exe'   # 開発の PC の音を分ける環境（tools/separate.py の頭）
SHARED_ENV = 'AUTOMAP_SEP_SHARED'   # NLM と共通の案内ファイルの置き場（フォルダそのもの・NLM の NLM_SEP_SHARED と同じ意味）の差し替え（テスト・確かめの道具）
APPS = ('nlm', 'anp')               # 画面が名前を知っているアプリ（案内ファイル・鍵の持ち主のほかの名前は 'other'）
APP_NAME = 'anp'                    # 鍵（use.lock）・案内ファイルに書くこのアプリの名前
WAIT_POLL = 0.5                     # 分ける前に、ほかのアプリが部品を使い終わるのを待つ間（秒）
SEP_KINDS = ('import', 'setup', 'move', 'sepremove')   # 音を分ける部品に触る作業（消す時に断る）
_PTR_TRIED = set()                  # 起動してから案内ファイルを書こうとした自分のパックの置き場（起動ごとに 1 回）


def _sep_mod():
    try:
        import sep_install   # tools/sep_install.py（MIT・音を分ける部品を入れる道具）
        return sep_install
    except ImportError:
        return None


def _tr(x):
    """音を分ける部品の道具（tools/sep_install.py・MIT＝本体を読み込めない）が返す文を今の画面の言語に。道具は文を Msg（字＋キーと値）か
    msg_data の形（JSON・子のプロセスの進み具合とエラー）で返す＝キーで言語パックを引く（既定の文は道具の表 TEXT の日本語・2026-12-05）。
    キーの無い字（前の版で控えた警告・NG の訳など道具の外の字）はそのまま"""
    m = _sep_mod()
    if m is not None and isinstance(x, str) and hasattr(x, 'key') and hasattr(m, 'msg_data'):
        x = m.msg_data(x)
    if isinstance(x, dict):
        if 'key' in x:
            text = getattr(m, 'TEXT', {}).get(x['key']) if m is not None else None
            if text is None:
                return str(x['key'])
            vars = {k: _tr(v) for k, v in (x.get('vars') or {}).items()}
            if x['key'] == 'sep.err.packBusy':   # 鍵の持ち主の記号（nlm・separate 等）→ 使う人の言葉の文（入れる前に断る時と同じ文）
                return busy_text(vars)
            return i18n.Tk(x['key'], text[0], **vars)
        if 'list' in x:
            return T('ui.sep', '・').join(_tr(v) for v in x['list'] or [])
        if 'join' in x:
            return str(x.get('join') or '').join(_tr(v) for v in x.get('items') or [])
        return ''
    return '' if x is None else str(x)


def _loc_check(c):
    """sep_install.check の答えの文（足りない物・変わる部品の名前・続きからの段・入れた時の警告）を今の言語に"""
    c = dict(c)
    c['missing'] = [_tr(x) for x in c.get('missing') or []]
    wd = c.pop('warnings_data', None)
    c['warnings'] = [_tr(x) for x in (wd if wd else c.get('warnings') or [])]
    c['changes'] = [dict(ch, label=_tr(ch.get('label'))) for ch in c.get('changes') or []]
    if isinstance(c.get('resume'), dict):
        c['resume'] = dict(c['resume'], label=_tr(c['resume'].get('label')))
    return c


# ---- NLM と共通の部品（案内ファイル・鍵・tools/sep_install.py の「両アプリ共通の約束」・2026-12-13） ----

def _app_id(a):
    """案内ファイル・鍵の持ち主のアプリの名前（ファイル由来）→ 画面へ返す記号（nlm・anp・other）か None"""
    return (a if a in APPS else 'other') if isinstance(a, str) and a else None


def app_name(app):
    """アプリの記号 → 画面の言葉（記号は _app_id で直した物）"""
    return {'nlm': T('srv.setup.app.nlm', 'NLM（Non-Linear Mapper）'),
            'anp': T('srv.setup.app.anp', '別の場所の Auto Note Plotter')}.get(app) or T('srv.setup.app.other', 'ほかのアプリ')


def what_name(what):
    """鍵の持ち主がしている事（install・remove・separate）→ 画面の言葉"""
    return {'install': T('srv.setup.what.install', 'インストール'), 'remove': T('srv.setup.what.remove', '消す作業'),
            'separate': T('srv.setup.what.separate', '曲を分ける作業')}.get(what) or T('srv.setup.what.other', '使用中')


def busy_text(h):
    """ほかのアプリが部品を使っている（lock_holder の答え）→ 断る時の文"""
    h = h or {}
    return T('srv.setup.packBusy', '{app}が音を分ける部品を使っています（{what}）。終わってから、もう一度押してください',
             app=app_name(_app_id(h.get('app')) or 'other'), what=what_name(h.get('what')))


def shared_dir():
    """案内ファイルの置き場（環境変数 AUTOMAP_SEP_SHARED → 道具の既定 <LOCALAPPDATA>/StemSeparatorPack）か None（道具が無い）"""
    v = os.environ.get(SHARED_ENV)
    if v:
        return Path(v)
    m = _sep_mod()
    return m.shared_dir() if m is not None and hasattr(m, 'shared_dir') else None


def read_pointer():
    """案内ファイル（必ず sep_install.read_pointer を通す＝形・大きさ・ドライブ名から始まる絶対パス・そこに入れ終わったパックがあるか）
    → {'dir', 'app', 'variant', 'written_at'} か None"""
    m, sd = _sep_mod(), shared_dir()
    if m is None or sd is None or not hasattr(m, 'read_pointer'):
        return None
    try:
        return m.read_pointer(sd)
    except Exception:   # noqa: BLE001  （読めない案内は無い物として）
        return None


def same_dir(a, b):
    return bool(a and b) and os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def _has_pack_files(d):
    """d に入れた・入れかけの物（入れ終わった印か段ごとの進み）があるか"""
    try:
        return any((Path(d) / n).is_file() for n in ('installed.json', 'state.json'))
    except (OSError, ValueError):
        return False


def note_installed(d, variant=None, owner=None):
    """パックを入れ終わった（d）: 案内ファイルが無い・古い・ここを指している時だけ、ここを書く（ほかのパックを指す案内は上書きしない）。
    owner＝案内で見つけたパックの持ち主の名前（その案内が入れている間に消えた時に書き戻す）・None＝自分（anp）の置き場"""
    m, sd = _sep_mod(), shared_dir()
    if m is None or sd is None or not hasattr(m, 'write_pointer'):
        return
    try:
        ptr = m.read_pointer(sd)
        if ptr is not None and not same_dir(ptr['dir'], d):
            return
        app = ptr['app'] if ptr else (owner or APP_NAME)
        v = (m.pack_info(d) or {}).get('variant') or variant
        m.write_pointer(sd, str(d), app, v)
    except (OSError, ValueError):
        pass


def _ensure_pointer(m, d):
    """自分の sep_dir にパックがあり、有効な案内ファイルが無ければ書く（前の版の ANP で入れた人のため・起動ごとに 1 回）"""
    key = os.path.normcase(os.path.normpath(str(d)))
    if key in _PTR_TRIED or not hasattr(m, 'is_pack'):
        return
    _PTR_TRIED.add(key)
    try:
        if m.is_pack(d) and read_pointer() is None:
            note_installed(d)
    except (OSError, ValueError):
        pass


def _own_pids(ctx):
    """このアプリのプロセスと、その作業が動かしている子のプロセス（自分の鍵・入れる道具の鍵は「ほか」に数えない）"""
    pids = {os.getpid()}
    for j in list(getattr(ctx, 'JOBS', {}).values()):
        pr = j.get('proc')
        if pr is not None and getattr(pr, 'pid', None):
            pids.add(pr.pid)
    return pids


def _is_own(ctx, h):
    """鍵の持ち主（lock_holder の答え）がこのアプリ自身か: このプロセス（消す・分ける・引っ越すはプロセスの中で鍵を持つ）・作業が動かしている
    子のプロセス、または自分のインストールの作業の途中の anp（道具は別のプロセス・開発の PC の venv の python.exe は子をもう 1 つ起こす＝
    鍵に書かれる pid は作業の子の pid と違う）"""
    if h.get('pid') in _own_pids(ctx):
        return True
    return h.get('app') == APP_NAME and any(j.get('kind') == 'setup' and j.get('state') == 'running' for j in list(getattr(ctx, 'JOBS', {}).values()))


def other_holder(ctx, d):
    """ほかのアプリ（NLM・別の ANP）がパック d を使っているか → {'app'（nlm・anp・other）, 'what'} か None"""
    m = _sep_mod()
    if not d or m is None or not hasattr(m, 'lock_holder'):
        return None
    try:
        h = m.lock_holder(d)
    except Exception:   # noqa: BLE001
        return None
    if not h or _is_own(ctx, h):
        return None
    return {'app': _app_id(h.get('app')) or 'other', 'what': h.get('what')}


def _check(m, d, ng):
    try:
        return _loc_check(m.check(d, ng=ng))
    except Exception as e:   # noqa: BLE001
        return {'ok': False, 'missing': [T('srv.setup.checkFail', '確かめられませんでした（{err}）', err=_tr(e.args[0]) if e.args else e)]}


def _share_info(m, st, shared):
    """状態に足す: shared（None＝自分の置き場 / {app, via: 'pointer'}＝案内ファイルの先のパック）・pointer_here（案内ファイルが自分の置き場を
    指している＝NLM も使っているかもしれない）・size（入れ終わった時の大きさ）"""
    d = st.get('dir')
    ptr = read_pointer() if d and shared is None else None
    size = (m.pack_info(d) or {}).get('size') if d and hasattr(m, 'pack_info') else None
    return dict(st, shared=shared, pointer_here=bool(ptr and same_dir(ptr['dir'], d)), size=size if type(size) is int else None)


def _free(p):
    """その場所のドライブの空き（バイト）。まだ無いフォルダは、あるところまで上がって見る"""
    p = Path(p)
    for q in (p, *p.parents):
        if q.exists():
            try:
                return shutil.disk_usage(q).free
            except OSError:
                return None
    return None


def _writable(d):
    try:
        d.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.anp-', dir=d)
        os.close(fd)
        os.remove(tmp)
        return True
    except OSError:
        return False


def default_work():
    return Path.home() / 'Documents' / 'AutoNotePlotter'


def default_sep(work):
    return Path(work) / 'parts' / 'separate'


def work_state(cfg):
    w = config.work_dir(cfg)
    if w is None:
        if config.distributed():
            return {'ok': False, 'dir': None, 'why': T('srv.setup.noWork', '作業フォルダがまだ決まっていません')}
        return {'ok': True, 'dir': str(ROOT), 'dev': True, 'free': _free(ROOT)}
    if not w.is_absolute():
        return {'ok': False, 'dir': str(w), 'why': T('srv.setup.workRel', '作業フォルダはドライブ名から書いてください')}
    if not w.exists():
        return {'ok': False, 'dir': str(w), 'why': T('srv.setup.workGone', '作業フォルダが見つかりません（外付けのドライブなら、つないでからアプリを開き直してください）')}
    ok = _writable(w)
    return {'ok': ok, 'dir': str(w), 'free': _free(w), 'why': None if ok else T('srv.setup.workRo', '作業フォルダに書き込めません')}


NG_KEY = 'update_ng'   # app/update.py の NG_KEY（設定に控えた使ってはいけない版）


def ng_of(cfg):
    """設定に控えた使ってはいけない版（update.json の ng の形）か None。理由（why）は今の画面の言語の字（why_en があれば・app/update.why_lang と同じ決まり）"""
    ng = cfg.get(NG_KEY)
    if not isinstance(ng, dict):
        return None
    en = ng.get('why_en') if isinstance(ng.get('why_en'), str) else ''
    return dict(ng, why=en) if en.strip() and i18n.lang() != 'ja' else ng


def sep_state(cfg):
    """音を分ける部品 → {ok, kind（pack・dev・None）, dir, variant, missing（日本語の一言の並び）, resume（途中まで入れた所）, pending,
    stage（none・recommended・required）, changes・update_bytes・partial・rebuild・ng_set・app_update・ng_why（sep_install.check）,
    shared・pointer_here・size（NLM と共通の部品・_share_info）}。
    使う順（2026-12-13）: 1) 設定の sep_dir に入れた・入れかけの物がある → それ（check が通らなければ、そこで更新を勧める）2) 自分の入れかけ
    （sep_pending）3) 開発の PC の .venv-sep（案内ファイルより先＝開発者の環境を NLM の更新・削除に左右させない・配布物とそのふりは見ない）
    4) 案内ファイル（read_pointer）の先のパック → 入れずにそれを使う（check が通らなくても使い、そこで更新を勧める＝2 つ目を入れない・
    相手の入れかけ＝印の無い物は使わない・設定の sep_dir は書かない）5) どれも無い → 入っていない。
    NLM の SepPack._anp_uses がこの順と sep_dir・sep_pending の形をなぞっている＝変えたら NLM の会話へ知らせる（docs/開発メモ/アプリのサーバーと守り.md）"""
    pend = cfg.get('sep_pending') or None
    if pend is not None and not (isinstance(pend, dict) and isinstance(pend.get('dir'), str)):
        pend = None
    d = cfg.get('sep_dir')
    m = _sep_mod()
    ng = ng_of(cfg)
    if d and m is None:
        return {'ok': False, 'kind': 'pack', 'dir': d, 'missing': [T('srv.setup.noTool', 'インストールの道具（tools/sep_install.py）が見つかりません')], 'pending': pend,
                'shared': None}
    if d and _has_pack_files(d):
        c = _check(m, d, ng)
        _ensure_pointer(m, d)
        return _share_info(m, dict(c, kind='pack', dir=d, variant=c.get('variant') or cfg.get('sep_variant'), pending=pend), None)
    if pend and m is not None:
        c = _check(m, pend['dir'], ng)
        owner = pend.get('shared')   # 案内の先のパックを入れ替えている途中で止まった（その置き場の持ち主の名前）
        shared = {'app': _app_id(owner), 'via': 'pointer'} if isinstance(owner, str) and owner else None
        if c.get('ok'):   # 入れ終わったのに印を書く前に止まった
            return _share_info(m, dict(c, kind='pack', dir=pend['dir'], variant=c.get('variant') or pend.get('variant'), pending=pend, finish=True), shared)
        return _share_info(m, dict(c, ok=False, kind=None, dir=pend['dir'], variant=pend.get('variant'), pending=pend,
                                   missing=c.get('missing') or [T('srv.setup.halfway', 'インストールが途中で止まっています')]), shared)
    if not config.distributed() and DEV_SEP.exists():
        return {'ok': True, 'kind': 'dev', 'dir': str(DEV_SEP.parent.parent), 'variant': 'dev', 'python': str(DEV_SEP), 'missing': [],
                'pending': None, 'shared': None}
    ptr = read_pointer() if m is not None else None
    if ptr:
        c = _check(m, ptr['dir'], ng)
        return _share_info(m, dict(c, kind='pack', dir=ptr['dir'], variant=c.get('variant') or ptr.get('variant'), pending=None),
                           {'app': _app_id(ptr['app']), 'via': 'pointer'})
    return {'ok': False, 'kind': None, 'dir': None, 'variant': None, 'missing': [T('srv.setup.notYet', 'まだインストールしていません')], 'pending': None,
            'resume': None, 'shared': None}


def library_state():
    try:
        p = library_db.db_path()
        con = library_db.open_db(p)
    except library_db.LibraryError as e:
        return {'ok': False, 'why': str(e)}
    try:
        info = library_db.info_of(con)
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        con.close()
    dist = 'swings' not in tables
    return {'ok': True, 'path': str(p), 'dist': dist, 'built_at': info.get('built_at'), 'maps': info.get('maps'), 'ss': bool(info.get('ss_diffs')),
            'made_at': (info.get('dist') or {}).get('made_at') if dist else None}


def box_state():
    """手本の箱の表（2026-11-28・新しい作り＝アプリの作り直しは必ずこの表を使う・場所は automap/melody.box_path＝設定の melody_box → 無ければ
    同梱の data/melody-box.sqlite・使えない訳は melody.box_problem）→ {ok, why, path, bundled, dist, songs, rows, built_at, made_at}。
    使えない（無い・版が合わない）と作り直しが止まる＝型のライブラリと同じく揃っているか（ready）に入れる。設定で切った（melody_box: false＝
    比べ用・前の作り）は ok・off"""
    from automap import melody
    p = melody.box_path()
    if p is None:
        return {'ok': True, 'off': True, 'path': None}
    why = melody.box_problem(p)
    try:
        bundled = p.resolve() == (config.app_root() / 'data' / melody.BOX_FILE).resolve()
    except OSError:
        bundled = False
    out = {'ok': why is None, 'why': why, 'path': str(p), 'bundled': bundled}
    if why is None:
        try:
            import sqlite3
            con = sqlite3.connect(f'file:{p.as_posix()}?mode=ro', uri=True)
            try:
                info = {k: json.loads(v) for k, v in con.execute('SELECT k, v FROM info')}
            finally:
                con.close()
            dist = info.get('dist') if isinstance(info.get('dist'), dict) else None
            out.update(dist=bool(dist), songs=info.get('songs'), rows=info.get('rows'), built_at=info.get('built_at'),
                       made_at=(dist or {}).get('made_at'))
        except (sqlite3.Error, ValueError, OSError):
            pass
    return out


def nlm_state(cfg):
    nlm = os.environ.get('NLM_EXE') or cfg.get('nlm_exe')
    return {'path': nlm, 'ok': bool(nlm and Path(nlm).is_file())}


def rating_state():
    from automap import rating
    exe = rating.rating_exe()
    if not exe:
        return {'ok': False, 'path': None, 'why': T('srv.setup.noRating', '★を測る部品（nlm-rating）が見つかりません')}
    try:
        ver = rating.exe_version(exe)
    except Exception:   # noqa: BLE001
        ver = None
    return {'ok': True, 'path': exe, 'version': ver, 'bundled': Path(exe).resolve() == rating.BUNDLED.resolve()}


def status(ctx):
    cfg = config.load(ctx.CONFIG)
    work, sep, lib, rat, box = work_state(cfg), sep_state(cfg), library_state(), rating_state(), box_state()
    nlm = nlm_state(cfg)
    ready = work['ok'] and sep['ok'] and lib['ok'] and rat['ok'] and box['ok']
    dist = config.distributed()
    done = bool(cfg.get('setup_done')) or (not dist and ready)
    w = config.work_dir(cfg) or default_work()
    ng = ng_of(cfg)
    # ほかのアプリ（NLM・別の ANP）が今使うパックを使っているか（自分のプロセス・自分の入れる道具の鍵は数えない）
    pack = sep.get('dir') if sep.get('kind') == 'pack' or sep.get('pending') else None
    sep['busy'] = {'other': other_holder(ctx, pack)}
    # 入れる先の既定: 作業フォルダの parts/separate（前に自分で入れた置き場 sep_dir が空になっていれば、その場所）
    old = cfg.get('sep_dir') if isinstance(cfg.get('sep_dir'), str) and not sep.get('kind') and not sep.get('pending') else None
    return {'ready': ready, 'setup_done': done, 'need_setup': not ready or not done, 'distributed': dist, 'as_dist': config.as_dist() is not None,
            'config': str(ctx.CONFIG), 'work': work, 'sep': sep, 'library': lib, 'box': box, 'nlm': nlm, 'rating': rat,
            'default_work': str(default_work()), 'default_sep': old or str(default_sep(w)), 'running': _running(ctx),
            'removing': _running(ctx, 'sepremove'),
            'ng': {'why': str(ng.get('why') or '')[:300], 'at': str(ng.get('at') or '')[:19] or None} if ng else None}


def _running(ctx, kind='setup'):
    for j in list(ctx.JOBS.values()):
        if j.get('kind') == kind and j['state'] == 'running':
            return j['id']
    return None


def sep_target(ctx_or_cfg=None):
    """取り込みが音を分ける時の (python.exe, 環境変数（全部・None＝今のまま）, 種類, パックの置き場（鍵を取る所・開発の .venv-sep は None）)。
    揃っていなければ RuntimeError（「準備と設定」へ）。パックの環境変数は sep_install.run_env（HF_HOME・ネットに出ない設定・PYTHONPATH 等を除く）"""
    cfg = config.load(getattr(ctx_or_cfg, 'CONFIG', None)) if not isinstance(ctx_or_cfg, dict) else ctx_or_cfg
    st = sep_state(cfg)
    if not st['ok']:
        raise RuntimeError(T('srv.setup.sepMissing', '音を分ける部品が揃っていません（{list}）→ 上の「準備と設定」でインストールしてください（続きから再開できます）',
                             list=T('ui.sep', '・').join(st.get('missing') or [])))
    if st['kind'] == 'dev':
        return DEV_SEP, None, 'dev', None
    m = _sep_mod()
    return Path(m.python_exe(st['dir'])), dict(m.run_env(st['dir'], os.environ)), st.get('variant'), st['dir']


def sep_runner(ctx_or_cfg=None):
    """sep_target の (python.exe, 環境変数, 種類)"""
    return sep_target(ctx_or_cfg)[:3]


def wait_pack(ctx, d, cancelled, say):
    """分ける前にパック d の鍵（use.lock）を取る → 取った PackLock（終わったら release する）か None（道具が鍵を知らない）。
    ほかのアプリ（NLM・別の ANP）が入れる・消す・分ける間は WAIT_POLL 秒ごとに取り直して待つ（前からの install.lock＝鍵を知らない版の道具が
    入れている間も待つ）。待ち始めたら say(文) を 1 回・cancelled() が真になったら RuntimeError（やめた）"""
    m = _sep_mod()
    if m is None or not hasattr(m, 'PackLock'):
        return None
    lk, told = m.PackLock(d), False
    while True:
        if lk.acquire('separate', APP_NAME):
            if not m.install_holder(d):
                return lk
            lk.release()
        if not told:
            told = True
            try:
                h = m.lock_holder(d) or {}
            except Exception:   # noqa: BLE001
                h = {}
            if h and _is_own(ctx, h):
                say(T('srv.setup.waitSelf', '音を分ける部品のインストール・削除が終わるのを待っています（「やめる」で止められます）'))
            else:
                say(T('srv.setup.waitOther', '{app}が音を分ける部品を使い終わるのを待っています（{what}・「やめる」で止められます）',
                      app=app_name(_app_id(h.get('app')) or 'other'), what=what_name(h.get('what'))))
        if cancelled():
            raise RuntimeError(T('ui.cancelled', 'やめた'))
        time.sleep(WAIT_POLL)


def _abs_dir(s, what):
    """what＝字の名前（'作業フォルダ'・'インストール先'＝訳す前の日本語）。訳した文は what ごとのキー（英語は語順が違う＝名前を穴にしない）"""
    s = str(s or '').strip().strip('"').strip("'").strip()
    work = what == '作業フォルダ'
    if not s:
        raise ValueError(T('srv.setup.workEmpty', '作業フォルダが空です') if work else T('srv.setup.dirEmpty', 'インストール先が空です'))
    p = Path(os.path.expanduser(s))
    if not p.is_absolute():
        raise ValueError(T('srv.setup.workAbs', '作業フォルダはドライブ名から書いてください（例 D:\\AutoNotePlotter）') if work
                         else T('srv.setup.dirAbs', 'インストール先はドライブ名から書いてください（例 D:\\AutoNotePlotter）'))
    if (ROOT / 'runtime').is_dir() and (p == ROOT or ROOT in p.parents):
        raise ValueError(T('srv.setup.workInApp', '作業フォルダをアプリのフォルダの中にしないでください（アプリの更新で消えます・Program Files には書き込めません）') if work
                         else T('srv.setup.dirInApp', 'インストール先をアプリのフォルダの中にしないでください（アプリの更新で消えます・Program Files には書き込めません）'))
    return p


def set_settings(ctx, b):
    ch = {}
    if 'work_dir' in b:
        w = _abs_dir(b['work_dir'], '作業フォルダ')
        if not _writable(w):
            raise ValueError(T('srv.setup.workRoAt', '作業フォルダに書き込めません: {dir}', dir=w))
        for sub in ('out', 'cache'):
            (w / sub).mkdir(exist_ok=True)
        ch['work_dir'] = str(w)
    for key, what in (('nlm_exe', 'NLM'), ('nlm_rating_exe', 'nlm-rating')):
        if key in b:
            v = str(b[key] or '').strip().strip('"')
            if v.startswith(('\\\\', '//')):   # ネットワークの場所の exe は使わない（調べるだけで相手へつなぐ・起動もする＝F12）。ファイルに触る前に断る
                raise ValueError(T('srv.setup.exeUnc', '{what} の exe はこの PC のドライブに置いてください（ネットワークの場所は使えません）: {path}', what=what, path=v))
            if v and not (Path(v).is_file() and v.lower().endswith('.exe')):
                raise ValueError(T('srv.setup.exeMissing', '{what} の exe が見つかりません: {path}', what=what, path=v))
            ch[key] = v or None
    cfg = config.update(ch, ctx.CONFIG)
    if 'work_dir' in ch:   # 作業の場所を変えた＝曲の一覧・作り直しは新しい場所から（前の場所のファイルは消さない）
        ctx.OUT, ctx.CACHE = config.out_dir(cfg), config.cache_dir(cfg)
    return status(ctx)


def install_cmd(d, variant):
    """部品を入れるコマンド（tools/sep_install.py install・1行に1つの JSON で進み具合）"""
    cmd = [sys.executable, ROOT / 'tools' / 'sep_install.py', 'install', '--dir', d, '--variant', variant, '--json', '--app', APP_NAME]
    rt = runtime_dir()
    if rt:   # 配布物＝パックの Python はアプリの埋め込み用の Python から作る
        cmd += ['--runtime', rt]
    return cmd


def runtime_dir():
    """配布物の埋め込み用の Python（パックの Python の元）か None。配布物のふりは同梱物の場所の runtime/（tools/dist/checkset.py が置く）"""
    rt = config.app_root() / 'runtime'
    return rt if rt.is_dir() else None


def start_install(ctx, b):
    m = _sep_mod()
    if m is None:
        raise ValueError(T('srv.setup.noTool', 'インストールの道具（tools/sep_install.py）が見つかりません'))
    if _running(ctx):
        raise ValueError(T('srv.setup.running', 'もうインストールしています（進み具合は準備の窓で見られます）'))
    if _running(ctx, 'sepremove'):
        raise ValueError(T('srv.setup.removing', '音を分ける部品を消している途中です（終わってから、もう一度押してください）'))
    d = _abs_dir(b.get('dir'), 'インストール先')
    variant = str(b.get('variant') or '')
    cfg = config.load(ctx.CONFIG)
    bad = m.set_ng(variant or None, ng_of(cfg)) if hasattr(m, 'set_ng') else []
    if bad:   # 確かめた組そのものが NG＝インストールしても同じ版が入る（直らない）
        raise ValueError(T('srv.setup.ngSet', 'このアプリの版がインストールする部品に、使ってはいけない版があります（{list}）。アプリを新しい版に更新してください',
                           list=T('ui.sep', '・').join(f'{x["name"]} {x["version"]}' for x in bad)))
    st = sep_state(cfg)
    shared = st.get('shared') if st.get('shared') else None
    if shared and not same_dir(st.get('dir'), d):   # NLM と共通のパックを使っている＝2 つ目は入れない（入れ替え・更新はそのパックに）
        raise ValueError(T('srv.setup.sharedDir', '{app}で入れた部品を使っています（2 つ目はインストールしません）。種類を変える・更新する時は、その部品に対して行います',
                           app=app_name(shared.get('app'))))
    h = other_holder(ctx, str(d))
    if h:   # ほかのアプリが使っている＝待たずに断る（道具も鍵で断る）
        raise ValueError(busy_text(h))
    owner = None
    if shared:   # 案内の先のパックの持ち主（入れている間に案内が消えた時に書き戻す）
        ptr = read_pointer()
        owner = ptr['app'] if ptr and same_dir(ptr['dir'], d) else (st.get('pending') or {}).get('shared')
    cmd = install_cmd(d, variant)
    config.update({'sep_pending': dict({'dir': str(d), 'variant': variant}, **({'shared': owner} if shared and owner else {}))}, ctx.CONFIG)

    def run(job):
        env = dict(i18n.child_env(), PYTHONIOENCODING='utf-8')   # 今の画面の言語を道具へ（道具の字・進み具合の題）
        # アプリ（このサーバー）が止まったら道具も止める（閉じると中を全部止める Windows のジョブ＝sep_install._popen と同じ物）。
        # 止めないと、インストール中にアプリを閉じた時に道具が裏でダウンロードを続け、次に開いて「続きから」を押すと「別のところから
        # インストールしている途中」と断られた（2026-11-03 の通しの確かめ）。止まった物は次に開いた時に続きから
        pr = m._popen([str(c) for c in cmd], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        job['proc'] = pr
        err, last = None, None
        try:
            for raw in iter(pr.stdout.readline, b''):
                line = raw.decode('utf-8', 'replace').rstrip()
                try:
                    ev = json.loads(line)
                except ValueError:
                    ev = None
                if not isinstance(ev, dict):
                    if line:
                        job['log'] += line + '\n'
                    continue
                if ev.get('error'):
                    err = _tr(ev['error_data']) if ev.get('error_data') else ev['error']   # キーで今の言語に（言語パックの言語も）
                    job['log'] += T('srv.setup.logFail', '失敗: {err}', err=err) + '\n'
                    continue
                if ev.get('label_key'):
                    ev['label'] = _tr({'key': ev['label_key'], 'vars': {}})
                if ev.get('msg_data') is not None:
                    ev['msg'] = _tr(ev['msg_data'])
                job['progress'] = ev
                key = (ev.get('stage'), ev.get('msg'))
                if key != last and (ev.get('label') or ev.get('msg')):
                    job['log'] += f'{ev.get("label") or ev.get("stage")}: {ev.get("msg") or ""}\n'
                    last = key
            pr.wait()
        finally:
            job.pop('proc', None)
        if job.get('cancel'):
            return
        if pr.returncode or err:
            raise RuntimeError(err or T('srv.setup.exitCode', '失敗した（終了コード {n}）', n=pr.returncode))

    def after(job):
        if job['state'] != 'done':
            return
        if shared:   # 案内の先のパック（NLM の物など）を更新・入れ替えた＝設定の sep_dir は書かない（自分で入れた置き場だけ）
            config.update({'sep_pending': None}, ctx.CONFIG)
        else:
            config.update({'sep_dir': str(d), 'sep_variant': variant, 'sep_pending': None}, ctx.CONFIG)
        note_installed(d, variant, owner)   # 案内ファイル（無い・古い・ここを指す時だけ・持ち主の名前はそのまま）

    job = ctx.start_job(None, [(T('srv.setup.installStep', '音を分ける部品をインストールする'), run)], kind='setup', after=after, dir=str(d), variant=variant)
    return {'id': job['id']}


def start_remove(ctx, b):
    """今使う音を分ける部品（自分の置き場の物でも、案内ファイルの先の NLM の物でも・入れかけの物も）を消す作業。案内ファイルがそこを
    指していれば消し、自分の sep_dir・sep_pending なら設定から外す。ほかのアプリが使っている・部品に触る作業の途中は断る"""
    m = _sep_mod()
    if m is None or not hasattr(m, 'remove'):
        raise ValueError(T('srv.setup.noTool', 'インストールの道具（tools/sep_install.py）が見つかりません'))
    if any(j.get('kind') in SEP_KINDS and j.get('state') == 'running' for j in list(ctx.JOBS.values())):
        raise ValueError(T('srv.setup.removeBusy', '作業中の物があります（取り込み・インストール・引っ越しが終わってから）'))
    st = sep_state(config.load(ctx.CONFIG))
    if st.get('kind') == 'dev':
        raise ValueError(T('srv.setup.removeDev', '開発用の環境（.venv-sep）は、ここでは消せません'))
    d = st.get('dir') if st.get('kind') == 'pack' or st.get('pending') else None
    if not d:
        raise ValueError(T('srv.setup.removeNone', '消す部品がありません'))
    h = other_holder(ctx, d)
    if h:
        raise ValueError(busy_text(h))

    def run(job):
        try:
            m.remove(d, app=APP_NAME)
        except m.SepInstallError as e:   # ほかのアプリが使い始めた（鍵）等
            raise RuntimeError(_tr(e.args[0]) if e.args else str(e)) from e
        except OSError as e:
            raise RuntimeError(T('srv.setup.removeFail', '消せないファイルがありました（使っている・ウイルス対策ソフト等）: {err}。NLM などを閉じてから、もう一度消すか、インストールし直してください',
                                 err=e)) from e
        job['log'] += T('srv.setup.removed', '音を分ける部品を消しました: {dir}', dir=d) + '\n'

    def after(job):
        if (Path(d) / 'installed.json').exists():   # 消す前に断った（入れ終わった印は最初に消す）
            return
        sd = shared_dir()
        if sd is not None and hasattr(m, 'drop_pointer'):
            try:
                m.drop_pointer(sd, d)
            except OSError:
                pass
        if job['state'] != 'done':   # 消しきれなかった＝設定の置き場はそのまま（入れ直す先）
            return

        def changes(cfg):
            ch = {}
            if same_dir(cfg.get('sep_dir'), d):
                ch.update(sep_dir=None, sep_variant=None)
            p = cfg.get('sep_pending')
            if isinstance(p, dict) and same_dir(p.get('dir'), d):
                ch['sep_pending'] = None
            return ch
        config.update(changes, ctx.CONFIG)

    job = ctx.start_job(None, [(T('srv.setup.removeStep', '音を分ける部品を消す'), run)], kind='sepremove', after=after, dir=str(d))
    return {'id': job['id']}


def routes(ctx):
    def plan(q):
        m = _sep_mod()
        if m is None:
            raise ValueError(T('srv.setup.noTool', 'インストールの道具（tools/sep_install.py）が見つかりません'))
        d = _abs_dir(q.get('dir'), 'インストール先')
        rt = runtime_dir()
        try:
            p = m.plan(str(d), q.get('variant') or None, runtime=str(rt) if rt else None)
        except m.SepInstallError as e:   # 種類が違う等（道具の文を今の言語で）
            raise ValueError(_tr(e.args[0]) if e.args else str(e)) from e
        p = dict(p, problems=[_tr(x) for x in p.get('problems') or []], warnings=[_tr(x) for x in p.get('warnings') or []],
                 variant_label=_tr(p.get('variant_label')), gpu=dict(p.get('gpu') or {}, why=_tr((p.get('gpu') or {}).get('why'))),
                 state=_loc_check(p['state']) if isinstance(p.get('state'), dict) else p.get('state'))
        if hasattr(m, 'set_ng'):   # インストールする組の中の使ってはいけない版（あれば画面はインストールを止めて、アプリの更新へ）
            p['ng_set'] = m.set_ng(p.get('variant'), ng_of(config.load(ctx.CONFIG)))
        return p

    def pick(b):
        import importer   # noqa: E402  （app/ の中・ファイルの窓）
        kind = b.get('kind')
        if kind not in ('folder', 'exe'):
            raise ValueError(T('srv.setup.pickKind', '選ぶ物の種類が違います'))
        return {'path': importer.PICKER(kind, b.get('initial'))}

    def done(b):
        st = status(ctx)
        if not st['ready']:
            raise ValueError(T('srv.setup.notReady', 'まだ揃っていない物があります'))
        config.update({'setup_done': True}, ctx.CONFIG)
        return status(ctx)

    import relocate   # noqa: E402  （app/ の中・作業フォルダの引っ越し）
    get = {'/api/setup/status': lambda q: status(ctx), '/api/setup/plan': plan,
           '/api/setup/move-plan': lambda q: relocate.plan(ctx, q.get('dir'))}
    post = {'/api/setup/settings': lambda b: set_settings(ctx, b), '/api/setup/install': lambda b: start_install(ctx, b),
            '/api/setup/remove': lambda b: start_remove(ctx, b),
            '/api/setup/pick': pick, '/api/setup/done': done, '/api/setup/move': lambda b: relocate.start(ctx, b)}
    return get, post
