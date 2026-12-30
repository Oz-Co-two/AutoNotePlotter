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
    monkeypatch.setitem(sys.modules, 'setup', types.SimpleNamespace(sep_target=lambda ctx: ('sep-python', None, 'cu128', None)))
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


# ---- テンポが揺れている曲の知らせ（2026-12-07・tempo_drift_note・analyze_song.DRIFT_WARN_PCT） ----

def test_tempo_drift_threshold():
    """境目は NLM の画面と同じ 1.5％（それより大きい時だけ・ちょうど 1.5 は出さない）。値が無い・形が違う時は出さない"""
    from automap import analyze_song as AS
    assert AS.DRIFT_WARN_PCT == 1.5
    tp = lambda p: {'tempo': {'bpm': 90.295, 'drift_pct': p}}   # noqa: E731
    assert AS.tempo_drift(tp(7.38)) == 7.38 and AS.tempo_drift(tp(1.51)) == 1.51
    assert AS.tempo_drift(tp(0.46)) is None and AS.tempo_drift(tp(1.5)) is None and AS.tempo_drift(tp(1.17)) is None
    assert AS.tempo_drift(tp(None)) is None and AS.tempo_drift(tp('7')) is None and AS.tempo_drift({'tempo': None}) is None
    assert AS.tempo_drift({}) is None and AS.tempo_drift(None) is None


@pytest.mark.parametrize('pct, warn', [(7.38, True), (0.46, False), (1.5, False)])
def test_tempo_drift_note(tmp_path, pct, warn):
    """曲の解析の結果（analysis.json）と元のプロジェクト（.nlmf の analysis）のどちらからも読み、揺れていれば記録に 1 行と job['tempo_drift']
    （画面が取り込みの窓と終わりの報告に出す）"""
    an = {'v': 1, 'tempo': {'bpm': 90.295, 'lead_ms': 0, 'drift_pct': pct}}
    for path, body in ((tmp_path / 'analysis.json', an), (tmp_path / '曲.nlmf', {'format': 'nlmf', 'analysis': an})):
        path.write_text(json.dumps(body), encoding='utf-8')
        job = {'log': ''}
        r = importer.tempo_drift_note(job, path)
        if warn:
            assert r == job['tempo_drift'] == 7.4
            assert job['log'].startswith('⚠ テンポが揺れている曲です（区間ごとのテンポの幅 7.4%') and 'ノーツが音と合わなくなることがあります' in job['log']
        else:
            assert r is None and 'tempo_drift' not in job and job['log'] == ''
    assert importer.tempo_drift_note({'log': ''}, tmp_path / '無い.json') is None


def test_tempo_drift_shown_and_import_goes_on(fresh):
    """取り込み: 曲の解析の段の終わりで知らせ（記録の行・/api/job の tempo_drift）、取り込みは止めずに最後まで"""
    server, post, F = fresh
    (server.CACHE / '曲').mkdir()
    (server.CACHE / '曲' / 'analysis.json').write_text(json.dumps({'tempo': {'bpm': 90.295, 'drift_pct': 7.38}}), encoding='utf-8')
    F['gate']['sep'].set()
    F['gate']['ana'].set()
    j = _start_fresh(server)
    assert _until(lambda: j['state'] != 'running')
    assert j['state'] == 'done', j['log']
    assert server.job_view(j)['tempo_drift'] == 7.4
    assert sorted(F['cmds']) == ['ana', 'other', 'sep']   # 解析は 1 回・最初の譜面まで作った
    log = j['log']
    assert log.index('== 曲の解析') < log.index('ana 済み') < log.index('⚠ テンポが揺れている') < log.index('== 元のプロジェクトを作る')


def test_tempo_drift_from_reused_project(app):
    """元のプロジェクトを使い回す取り込みでも、その解析の揺れを知らせる。揺れていない曲は知らせない"""
    server, post, cmds = app
    j = _start(server, settings=SET)
    assert _until(lambda: j['state'] != 'running') and j['state'] == 'done', j['log']
    assert 'tempo_drift' not in j and '⚠' not in j['log']
    (server.OUT / '曲.nlmf').write_text(json.dumps({'format': 'nlmf', 'analysis': {'tempo': {'drift_pct': 7.38}}}), encoding='utf-8')
    j = _start(server, settings=SET)
    assert _until(lambda: j['state'] != 'running') and j['state'] == 'done', j['log']
    assert j['tempo_drift'] == 7.4 and j['log'].index('その解析を使い回す') < j['log'].index('⚠ テンポが揺れている') < j['log'].index('== 元のプロジェクトを作る')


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


# ---- NLM と共通の部品（2026-12-13）: 分ける間はパックの鍵・ほかのアプリが使っていれば待つ（やめるで止まる） ----

def test_separate_waits_for_other_app(fresh, monkeypatch, tmp_path, pack_holder):
    """取り込みの音を分ける段は、パックの鍵（use.lock）を取ってから分ける: ほかのアプリ（NLM）が持っている間は待ち（記録に「待っています」）、
    やめるで止まる（分けない）。持ち主が落ちると分け始め、終わったら鍵を外す。取った後に部品を確かめ直し、置き場が変わっていれば止める"""
    import importlib.util
    import types
    server, post, F = fresh   # fresh が setup を偽物に替えている＝本物を別の名前で読む
    spec = importlib.util.spec_from_file_location('anp_setup_real', Path(importer.__file__).with_name('setup.py'))
    real_setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real_setup)
    pack = tmp_path / 'nlm-pack'
    pack.mkdir()
    where = {'dir': str(pack)}
    calls = []

    def target(ctx):
        calls.append('target')
        return 'sep-python', None, 'cpu', where['dir']
    monkeypatch.setitem(sys.modules, 'setup', types.SimpleNamespace(sep_target=target, wait_pack=real_setup.wait_pack,
                                                                    same_dir=real_setup.same_dir))
    monkeypatch.setattr(real_setup, 'WAIT_POLL', 0.05)
    F['gate']['ana'].set()
    F['gate']['sep'].set()
    pr = pack_holder(pack, 'separate', 'nlm')
    j = _start_fresh(server)
    assert _until(lambda: 'を使い終わるのを待っています' in j['log']), j['log']
    assert 'NLM（Non-Linear Mapper）' in j['log'] and 'sep' not in F['cmds']
    post['/api/import/cancel']({'id': j['id']})
    assert _until(lambda: j['state'] != 'running') and j.get('cancelled') and 'sep' not in F['cmds'], j['log']
    assert real_setup._sep_mod().lock_holder(pack)['app'] == 'nlm'            # ほかのアプリの鍵はそのまま
    # 持ち主が落ちる → 分ける（鍵は終わったら外す）
    server.JOBS.clear()
    F['cmds'].clear()
    j = _start_fresh(server)
    assert _until(lambda: 'を使い終わるのを待っています' in j['log'])
    pack_holder.stop(pr)
    assert _until(lambda: j['state'] != 'running', 15) and j['state'] == 'done', j['log']
    # 確かめは 1 回目（待つ間にやめた）が 1 回・2 回目は鍵を取った後にもう 1 回
    assert 'sep' in F['cmds'] and calls.count('target') == 3 and real_setup._sep_mod().lock_holder(pack) is None
    # 待つ間にほかのアプリが入れ替えた（置き場が変わった）→ 分けずに止める
    server.JOBS.clear()
    F['cmds'].clear()
    (server.CACHE / '曲' / 'separate.json').unlink()
    pr = pack_holder(pack, 'install', 'nlm')
    j = _start_fresh(server)
    assert _until(lambda: 'を使い終わるのを待っています' in j['log'])
    where['dir'] = str(tmp_path / 'other-pack')
    pack_holder.stop(pr)
    assert _until(lambda: j['state'] != 'running', 15) and j['state'] == 'error' and '入れ替えられました' in j['log'], j['log']
    assert 'sep' not in F['cmds'] and real_setup._sep_mod().lock_holder(pack) is None
