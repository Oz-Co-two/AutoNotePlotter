# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""曲の取り込みの基本設定（app/importer.py・docs/アプリ仕様.md 17 節）: 「基本設定を待つ」の段・POST /api/import/settings・
決めた量と難しさ（量の目安・振りにくさ・2026-11-28 から）を作業ファイルの amount・place.tough に入れて、作り直しと同じ引数で最初の譜面へ
（くじの型の集まりは振りにくさの段から＝library_setting.tough_filters・新しい作りの --melody-box・--drum-map）"""
import json
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
import importer  # noqa: E402
from automap import library_setting as LS  # noqa: E402

SET = {'amount': {'mode': 'nps', 'nps': 5.5}, 'tough': -1}   # 基本設定（量の目安 1秒 5.5・振りにくさ −1）


@pytest.fixture
def app(tmp_path, monkeypatch):
    """写しの場所（tmp_path/out・cache）で server と importer をつなぐ。分けた音と元のプロジェクトは「もうある」（段は使い回すだけ）、
    compose は動かさずにコマンドを控える → (server, 受け口, 控えたコマンドの並び)"""
    import server
    out, cache = tmp_path / 'out', tmp_path / 'cache'
    out.mkdir()
    (cache / '曲').mkdir(parents=True)
    (cache / '曲' / 'separate.json').write_text('{}', encoding='utf-8')
    (out / '曲.nlmf').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(server, 'OUT', out)
    monkeypatch.setattr(server, 'CACHE', cache)
    monkeypatch.setattr(server, 'JOBS', {})
    monkeypatch.setattr(importer, 'WAIT_POLL', 0.02)
    cmds = []
    monkeypatch.setattr(importer, 'run_cmd', lambda job, cmd: cmds.append([str(c) for c in cmd]))
    _, post = importer.routes(server)
    return server, post, cmds


def _start(server, settings='none', wait=True, gate=None):
    """取り込みの段（plan）を server.start_job で動かす。settings＝始める時に渡す基本設定（'none'＝渡さない・{}＝新しい曲の既定）・
    gate＝最初の段の前で待つ threading.Event（受け口を続けて呼ぶ間に段が進まないように・2026-12-05 画面の字を訳すようになって受け口が
    訳のフォルダを読む＝その間に段が進んで、待つ段が先に抜けることがあった）"""
    steps = importer.plan(server, Path('x.wav'), '曲', '曲', '', info={'soundfile': True}, wait=wait)   # 段はどれも使い回す＝音源は読まない
    if gate is not None:
        steps = [('門', lambda job: gate.wait(5))] + steps
    meta = {} if settings == 'none' else {'settings': importer.settings_of(settings.get('amount'), settings.get('tough', 0))}
    return server.start_job('曲.intent-s1.nlmf', steps, kind=importer.KIND, song='曲', **meta)


def _until(fn, sec=5):
    t0 = time.time()
    while time.time() - t0 < sec:
        if fn():
            return True
        time.sleep(0.01)
    return False


def _arg(cmd, k):
    return cmd[cmd.index(k) + 1] if k in cmd else None


def _lib_arg(cmd):
    return json.loads(cmd[cmd.index('--library') + 1]) if '--library' in cmd else None


def test_plan_steps():
    """画面からの取り込みは最初の譜面の前に「基本設定を待つ」。無い時（コマンド・前の形）は前の4段のまま"""
    ctx = type('C', (), {'OUT': Path('o'), 'CACHE': Path('c'), 'APP_KIND': 'intent-s1'})
    labels = [s for s, _ in importer.plan(ctx, 'x.wav', '曲', '曲', '', info={'soundfile': True}, wait=True)]
    assert labels == ['音を分ける', '曲の解析', '元のプロジェクトを作る', importer.WAIT_LABEL, '最初の譜面を作る']
    assert importer.WAIT_LABEL == '基本設定を待つ'   # 画面（importer.js の WAIT）も同じ名前で見分ける
    assert len(importer.plan(ctx, 'x.wav', '曲', '曲', '', info={'soundfile': True})) == 4


def test_waits_until_settings(app):
    """設定がまだなら待つ段で止まる（/api/job の段が「基本設定を待つ」）→ 届いたら最初の譜面へ。決めた物が作業ファイル（amount・place.tough）と
    compose の引数（--nps-target・--tough・振りにくさの段のくじの型の集まり・珍しさのずらし・新しい作り）に"""
    server, post, cmds = app
    j = _start(server)
    assert _until(lambda: j['step'] == 3 and '待っている' in j['log'])
    time.sleep(0.15)
    assert j['state'] == 'running' and j['step'] == 3 and not cmds and not j.get('settings_locked')
    assert server.job_view(j)['steps'][j['step']] == importer.WAIT_LABEL
    r = post['/api/import/settings'](dict(SET, id=j['id']))
    assert r['ok'] and r['settings']['amount'] == SET['amount'] and r['settings']['tough'] == -1
    assert '振りにくさ -1' in r['settings']['short'] and '1秒 5.5' in r['settings']['short']
    assert _until(lambda: j['state'] != 'running')
    assert j['state'] == 'done', j['log']
    c = cmds[0]
    assert j['settings_locked'] and len(cmds) == 1 and _lib_arg(c) == LS.tough_filters(-1)
    assert _arg(c, '--tough') == '-1' and _arg(c, '--nps-target') == '5.5' and _arg(c, '--rarity-lift') == str(LS.tough_lift(-1))
    assert '--drum-map' in c and '--melody-box' in c and _arg(c, '--pick') == 'lottery'
    w = json.loads((server.OUT / '曲.intent-s1.automap.json').read_text(encoding='utf-8'))
    assert w['amount'] == SET['amount'] and w['place'] == {'tough': -1} and 'library' not in w
    assert '基本設定: 量の目安' in j['log']


def test_settings_before_wait(app):
    """設定が先に届いていれば待つ段はすぐ抜ける。決め直した最後の物が作業ファイルに入る（ほかの中身は残す・前の library は外す）。
    何も選ばない（量 自動・振りにくさ 0）は amount・place を書かない"""
    server, post, cmds = app
    res = server.OUT / '曲.intent-s1.nlmf'
    server.save_work(res, dict(server.default_work(res), library={'sources': ['ranked'], 'years': 'auto'}, amount={'mode': 'nps', 'nps': 3},
                               place={'tough': 2}, ranges=[{'b0': 0, 'b1': 4, 'set': {'amount': 1}}]))
    gate = threading.Event()
    j = _start(server, gate=gate)
    post['/api/import/settings'](dict(SET, id=j['id']))
    post['/api/import/settings']({'id': j['id'], 'amount': None, 'tough': 0})   # 決め直し（最後の物が効く）
    gate.set()
    assert _until(lambda: j['state'] != 'running')
    assert j['state'] == 'done', j['log']
    assert _lib_arg(cmds[0]) == LS.tough_filters(0) and '--tough' not in cmds[0] and '--nps-target' not in cmds[0]
    w = json.loads((server.OUT / '曲.intent-s1.automap.json').read_text(encoding='utf-8'))
    assert 'amount' not in w and 'place' not in w and 'library' not in w and w['ranges'] == [{'b0': 0, 'b1': 4, 'set': {'amount': 1}}]
    st = importer.settings_of()
    assert st['amount'] is None and st['tough'] == 0


def test_existing_work_loses_to_settings(app):
    """作業ファイルがもうあっても（前に途中まで取り込んだ等）、基本設定で決めた物が勝つ"""
    server, post, cmds = app
    res = server.OUT / '曲.intent-s1.nlmf'
    server.save_work(res, dict(server.default_work(res), place={'tough': 3}))
    j = _start(server, settings=SET)   # 始める時に渡した設定（待つ段をすぐ抜ける）
    assert _until(lambda: j['state'] != 'running') and j['state'] == 'done', j['log']
    assert _lib_arg(cmds[0]) == LS.tough_filters(-1) and _arg(cmds[0], '--tough') == '-1'
    assert json.loads((server.OUT / '曲.intent-s1.automap.json').read_text(encoding='utf-8'))['place'] == {'tough': -1}


def test_cancel_while_waiting(app):
    """待っている間に「やめる」で止まる（最初の譜面を作らない・作業ファイルも作らない）"""
    server, post, cmds = app
    j = _start(server)
    assert _until(lambda: j['step'] == 3)
    post['/api/import/cancel']({'id': j['id']})
    assert _until(lambda: j['state'] != 'running')
    assert j['state'] == 'error' and j['cancel'] and 'やめた' in j['log'] and not cmds
    assert not (server.OUT / '曲.intent-s1.automap.json').exists()


def test_settings_refused(app, monkeypatch):
    """受け口: 無い取り込み・量と難しさの無い本文・段の外の振りにくさ・読めない量の目安・最初の譜面を作り始めた後・終わった後は断る"""
    server, post, cmds = app
    s = post['/api/import/settings']
    with pytest.raises(KeyError):
        s({'id': 'nai', 'tough': 0})
    gate = threading.Event()
    hold = []

    def slow(job, cmd):   # 最初の譜面を作っている間（ここで止めて、その間に設定を送る）
        hold.append(cmd)
        gate.wait(5)
    monkeypatch.setattr(importer, 'run_cmd', slow)
    j = _start(server, settings=SET)
    with pytest.raises(ValueError, match='tough'):
        s({'id': j['id']})
    with pytest.raises(ValueError, match='振りにくさ'):
        s({'id': j['id'], 'tough': 4})
    with pytest.raises(ValueError, match='量の目安'):
        s({'id': j['id'], 'amount': {'mode': 'nps', 'nps': 99}})
    assert _until(lambda: hold)
    with pytest.raises(ValueError, match='作り始めた'):
        s({'id': j['id'], 'tough': 0})
    gate.set()
    assert _until(lambda: j['state'] != 'running') and j['state'] == 'done'
    with pytest.raises(ValueError, match='終わった'):
        s({'id': j['id'], 'tough': 0})
    assert _arg(hold[0], '--tough') == '-1'   # 断った設定は効かない


def test_no_wait_keeps_old_default(app):
    """基本設定の段が無い取り込み（前の形）は、作業ファイルが無ければ新しい曲の既定（データベースが使えない PC でも＝最初の譜面は止まる）"""
    server, post, cmds = app
    j = _start(server, wait=False)
    assert _until(lambda: j['state'] != 'running') and j['state'] == 'done', j['log']
    assert _lib_arg(cmds[0]) == LS.tough_filters(0) and '--tough' not in cmds[0]
    assert (server.OUT / '曲.intent-s1.automap.json').exists()


# ---- 曲の解析を音を分けるのと同時に（2026-11-11・_side_start） ----

@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """分けた音も元のプロジェクトも無い取り込み（音を分ける・曲の解析を動かす）。コマンドは偽物 → (server, 受け口, 偽物の操作)。
    偽物の音を分けるは gate['sep'] が開くまで、曲の解析は gate['ana'] が開くまで待つ（止められたら「やめた」）"""
    import types
    import server
    out, cache = tmp_path / 'out', tmp_path / 'cache'
    out.mkdir()
    cache.mkdir()
    monkeypatch.setattr(server, 'OUT', out)
    monkeypatch.setattr(server, 'CACHE', cache)
    monkeypatch.setattr(server, 'JOBS', {})
    monkeypatch.setitem(sys.modules, 'setup', types.SimpleNamespace(sep_runner=lambda ctx: ('sep-python', None, 'cu128')))
    monkeypatch.setattr(importer.NP, 'make', lambda audio, proj, ana, **k: Path(proj).write_text('{}', encoding='utf-8'))
    F = {'gate': {'sep': threading.Event(), 'ana': threading.Event()}, 'started': {}, 'fail': set(), 'cmds': []}

    def fake(job, cmd, env=None, out=None):
        out = job if out is None else out
        cmd = [str(c) for c in cmd]
        kind = 'sep' if any(c.endswith('separate.py') for c in cmd) else 'ana' if 'automap.analyze_song' in cmd else 'other'
        F['cmds'].append(kind)
        out['log'] += f'$ {kind}\n'
        F['started'][kind] = time.time()
        if kind in F['gate']:
            while not F['gate'][kind].wait(0.01):
                if job.get('cancel') or out.get('stop'):
                    F['started'][kind + '-stopped'] = True
                    raise RuntimeError('やめた')
        if kind in F['fail']:
            out['log'] += f'{kind} がだめだった\n'
            raise RuntimeError('失敗した（終了コード 1）')
        out['log'] += f'{kind} 済み\n'
        if kind == 'sep':
            (cache / '曲' / 'separate.json').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(importer, 'run_cmd', fake)
    _, post = importer.routes(server)
    return server, post, F


def _start_fresh(server):
    steps = importer.plan(server, Path('x.wav'), '曲', '曲', '', info={'soundfile': True}, wait=True)
    return server.start_job('曲.intent-s1.nlmf', steps, kind=importer.KIND, song='曲', settings=importer.settings_of(SET['amount'], SET['tough']))


def test_analysis_runs_while_separating(fresh):
    """曲の解析は音を分ける段の間に裏で始まり（音を分ける段のうちに終わってよい）、記録は「曲の解析」の段に前と同じ並びで入る。
    画面には裏の段の様子（bg）が出る"""
    server, post, F = fresh
    j = _start_fresh(server)
    assert _until(lambda: 'ana' in F['started'] and 'sep' in F['started'])
    assert j['step'] == 0 and server.job_view(j)['bg'] == {'曲の解析': 'running'}   # 音を分ける段のまま、解析も動いている
    F['gate']['ana'].set()
    assert _until(lambda: j['bg']['曲の解析'] == 'done')
    assert j['step'] == 0 and 'ana 済み' not in j['log']   # 裏の記録は、まだ段の記録に入れない（今の段の最後の行＝音を分ける進み具合）
    F['gate']['sep'].set()
    assert _until(lambda: j['state'] != 'running') and j['state'] == 'done', j['log']
    log = j['log']
    assert log.index('== 音を分ける') < log.index('sep 済み') < log.index('== 曲の解析') < log.index('同時に進めた') < log.index('ana 済み') \
        < log.index('== 元のプロジェクトを作る')
    assert F['cmds'] == ['sep', 'ana', 'other'] or F['cmds'] == ['ana', 'sep', 'other']   # 解析は 1 回だけ（待つ段で動かし直さない）
    json.dumps(server.job_view(j))   # 裏の物（プロセス・印）は画面へ返さない


def test_analysis_failure_shows_at_its_step(fresh):
    """裏の解析が失敗しても音を分けるのは最後まで（分けた音は残る＝やり直しで使い回す）。失敗は「曲の解析」の段で出る"""
    server, post, F = fresh
    F['fail'].add('ana')
    F['gate']['ana'].set()
    j = _start_fresh(server)
    assert _until(lambda: j.get('bg', {}).get('曲の解析') == 'error')
    assert j['state'] == 'running' and j['step'] == 0
    F['gate']['sep'].set()
    assert _until(lambda: j['state'] != 'running')
    assert j['state'] == 'error' and j['steps'][j['step']] == '曲の解析' and 'ana がだめだった' in j['log']
    assert (server.CACHE / '曲' / 'separate.json').exists() and 'other' not in F['cmds']


def test_separation_failure_stops_analysis(fresh):
    """音を分けるのに失敗したら、裏の解析も止める（取り込みは音を分ける段で終わる）"""
    server, post, F = fresh
    F['fail'].add('sep')
    j = _start_fresh(server)
    assert _until(lambda: 'ana' in F['started'])
    F['gate']['sep'].set()
    assert _until(lambda: j['state'] != 'running')
    assert j['state'] == 'error' and j['step'] == 0 and 'sep がだめだった' in j['log']
    assert _until(lambda: F['started'].get('ana-stopped')) and _until(lambda: j['bg']['曲の解析'] == 'stopped')


def test_cancel_stops_both(fresh):
    """やめると、音を分けるのも裏の解析も止まる"""
    server, post, F = fresh
    j = _start_fresh(server)
    assert _until(lambda: 'ana' in F['started'] and 'sep' in F['started'])
    post['/api/import/cancel']({'id': j['id']})
    assert _until(lambda: j['state'] != 'running')
    assert j['state'] == 'error' and j['cancel'] and 'やめた' in j['log']
    assert _until(lambda: F['started'].get('sep-stopped') and F['started'].get('ana-stopped'))
    assert 'other' not in F['cmds'] and not (server.OUT / '曲.nlmf').exists()
