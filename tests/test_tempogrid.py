# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""曲のテンポ（一定か、揺れに合わせるか・2026-12-28・docs/アプリ仕様.md 29 節）: 受け口（app/tempogrid.py）と履歴（app/versions.py）・取り込みの選び
（app/importer.py の look_tempo）。推定と曲の解析は作り物（本物は tests/test_tempo_find.py・計算は tests/test_regrid.py）"""
import json
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from automap import diffs, new_project, nlmf
from automap import __main__ as cli
from automap import tempo_find as TF

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
import importer  # noqa: E402

EP, HD = diffs.key('ExpertPlus'), diffs.key('Hard')
F = 'T.intent-s1.nlmf'
PARTS = [[0.0, 118.0], [16.0, 126.0], [40.0, 115.0]]
FOUND = {'verdict': 'parts', 'bpm': 119.5, 'parts': PARTS, 'lead_ms': 40, 'scores': [0.1, 0.8], 'used': {'段差': 1.0}, 'jumps': 0, 'off_ms': 210,
         'off': [[4.0, 20], [12.0, -210], [20.0, 90]], 'range': [115.0, 126.0]}


def _wait(server, r):
    j, t = server.JOBS[r['id']], time.time()
    while server.job_view(j)['state'] == 'running' and time.time() - t < 20:
        time.sleep(0.01)
    return j


@pytest.fixture
def app(tmp_path, monkeypatch):
    """写しの場所の曲（30 秒・BPM 120・無音追加 0.25 秒・Expert+ と Hard・指示 1 つ・マーカー 1 つ）→ (server, tempogrid, versions, 結果のファイル)"""
    import server
    import tempogrid as TG
    import versions
    for k, v in (('OUT', tmp_path / 'out'), ('CACHE', tmp_path / 'cache'), ('CONFIG', tmp_path / 'config.json'), ('JOBS', {})):
        monkeypatch.setattr(server, k, v)
    st = tmp_path / 'cache' / 'T'
    st.mkdir(parents=True)
    (tmp_path / 'out').mkdir()
    (st / 'separate.json').write_text('{"seconds": 30.0}', encoding='utf-8')
    for k in ('drums', 'bass', 'other', 'vocals'):
        sf.write(st / f'{k}.flac', np.zeros((2205, 2), np.float32), 22050)
    wav = tmp_path / 'song.wav'
    sf.write(wav, np.zeros((22050 * 30, 2), np.float32), 22050)
    proj = new_project.build(wav, {'grid': {'bpm': 120, 'leadMs': 250}, 'tempo': {'bpm': 120.0, 'lead_ms': 250}}, title='T', artist='x', diff='ExpertPlus',
                             markers=[{'beat': 16, 'name': 'サビ'}])
    diffs.ensure(proj, 'Hard')
    for k, step in ((EP, 1), (HD, 2)):
        nlmf.put_clips(proj, k, cli._cover_clips(proj, [{'beat': float(b), 'x': 1, 'y': 0, 'c': b % 2, 'd': 1} for b in range(4, 56, step)], 64), 0)
    p = tmp_path / 'out' / F
    cli._save(proj, p)
    versions.routes(server)
    TG.routes(server)
    (st / 'music.json').write_text(json.dumps({'key': {'bpm': 120.0, 'lead_ms': 250}, 'bars': list(range(0, 60, 4))}), encoding='utf-8')   # 今の小節の頭
    server.save_work(p, {'ranges': [{'b0': 16, 'b1': 32, 'set': {'amount': 1}}], 'line': [{'b': 8, 'k': 1.2, 'smooth': False}], 'auto_rest': {'on': False, 'b': None}})
    monkeypatch.setattr(TG, '_run', lambda job, cmd: TF.run(cmd[3], cmd[5], cmd[7]) if 'automap.tempo_find' in cmd else None)
    monkeypatch.setattr(TF, 'find', lambda s, b, l, say: dict(FOUND))
    monkeypatch.setattr(TG, '_analysis', lambda job, pr, s, bpm, lead, parts: {'v': 1, 'grid': {'bpm': bpm, 'leadMs': lead, 'tp': parts, 'mb': 0, 'ms': None, 'song': 'x'}})
    monkeypatch.setattr(TG, 'bars_of', lambda s, tm, lead, dur: list(range(0, 60, 4)))
    return server, TG, versions, p


def _sec(p, k):
    tm, lead = nlmf.tempo_of(p), -(p['graph']['song'].get('offset') or 0)
    return [(tm.sec(n['beat']) - lead, n['c']) for n in nlmf.clip_notes(p, k)]


def test_look_then_state(app):
    server, TG, versions, p = app
    st = TG.state(p)
    assert st['ok'] and st['now']['kind'] == 'flat' and st['found'] is None and not st['notice'] and st['moves']['others'] == ['Hard'] and st['moves']['ranges'] == 1
    j = _wait(server, TG.look({'file': F}))
    assert j['state'] == 'done', j['log']
    st = TG.state(p)
    f = st['found']
    assert f['verdict'] == 'parts' and f['flat'] == {'bpm': 120.0, 'lead_ms': 250} and f['warp'] == {'bpm': 119.5, 'lead_ms': 40, 'n': 3, 'lo': 115.0, 'hi': 126.0}
    assert f['worst'] == [12.0, -210] and not f['rough'] and st['notice']   # まだ選んでいない
    c = f['clicks']
    assert (server.CACHE / c['music'][len('/audio/'):]).is_file() and c['beats']['flat'][0] == -0.25 and c['beats']['warp'][0] == -0.04
    st = TG.keep_flat({'file': F})   # 一定のまま使う
    assert not st['notice'] and st['found']['clicks'] is None and nlmf.load(p)['tempoParts'] == []
    json.dumps(st)


def test_switch_and_back(app):
    server, TG, versions, p = app
    raw, work0 = p.read_bytes(), server.load_work(p)
    with pytest.raises(ValueError, match='調べる'):
        TG.switch({'file': F, 'to': 'warp'})
    _wait(server, TG.look({'file': F}))
    with pytest.raises(ValueError, match='もうその'):
        TG.switch({'file': F, 'to': 'flat'})
    with pytest.raises(ValueError):
        TG.switch({'file': F, 'to': 'x'})
    before = nlmf.load(p)
    j = _wait(server, TG.switch({'file': F, 'to': 'warp'}))
    assert j['state'] == 'done' and j['moving'], j['log']   # moving＝終わるまで作業ファイルの保存を断る印（tests/test_server_http.py）
    q = nlmf.load(p)
    assert (q['bpm'], [[t['beat'], t['bpm']] for t in q['tempoParts']], q['graph']['song']['offset']) == (119.5, PARTS, -0.04) and q['analysis']['grid']['tp'] == PARTS
    for k in (EP, HD):   # 全部の難易度のノーツが同じ秒に
        a, b = _sec(before, k), _sec(q, k)
        assert len(a) == len(b) and [x[1] for x in a] == [x[1] for x in b] and max(abs(x[0] - y[0]) for x, y in zip(a, b)) < 0.08
    w = server.load_work(p)
    assert w['ranges'][0]['b0'] % 4 == 0 and w['ranges'][0]['set'] == {'amount': 1} and not cli._edited_since_written(p)
    st = TG.state(p)
    assert st['now'] == {'kind': 'warp', 'bpm': 119.5, 'lead_ms': 40, 'n': 3, 'lo': 115.0, 'hi': 126.0, 'ours': True} and not st['notice']
    vs = versions.list_versions(p)['versions']
    assert [v['kind'] for v in vs] == ['grid', 'first'] and vs[0]['title'] == 'テンポの揺れに合わせた' and '曲のテンポを替える前' in vs[1]['title'] and vs[0]['current']
    # 履歴から戻す: ファイルごと（全部の難易度）・指示を変えていなければ替える前の指示そのまま
    r = versions.restore(p, vs[1]['id'])
    assert r['grid'] and p.read_bytes() == raw and server.load_work(p)['ranges'] == work0['ranges'] and server.load_work(p)['line'] == work0['line']
    # もう一度替えて、指示を足してから戻す: 足した物も残して、替える前の拍に合わせ直す
    _wait(server, TG.switch({'file': F, 'to': 'warp'}))
    w = server.load_work(p)
    server.save_work(p, dict(w, ranges=w['ranges'] + [{'b0': 40.0, 'b1': 44.0, 'set': {'rest': True}}]))
    versions.restore(p, vs[1]['id'])
    w = server.load_work(p)
    assert len(w['ranges']) == 2 and all(r['b0'] == round(r['b0']) for r in w['ranges']) and nlmf.load(p)['tempoParts'] == []
    # 窓から一定に戻す
    _wait(server, TG.switch({'file': F, 'to': 'warp'}))
    j = _wait(server, TG.switch({'file': F, 'to': 'flat'}))
    assert j['state'] == 'done' and (nlmf.load(p)['bpm'], nlmf.load(p)['tempoParts'], nlmf.load(p)['graph']['song']['offset']) == (120, [], -0.25)
    assert versions.list_versions(p)['versions'][0]['title'] == '一定のテンポに戻した'


def test_restore_of_the_same_tempo_is_as_before(app):
    """一定の曲どうし（NLM で無音追加を直した前と後）は、今まで通り基準の難易度のノーツだけを今の目盛りに"""
    server, TG, versions, p = app
    versions.snapshot(p, 'generate')
    q = nlmf.load(p)
    q['graph']['song']['offset'] = -0.26
    q['difficulties'][EP]['sections'][0]['content']['notes'][0][1] = 3
    nlmf.save(q, p)
    r = versions.restore(p, versions.list_versions(p)['versions'][-1]['id'])
    assert not r.get('grid') and r['merged'] and nlmf.load(p)['graph']['song']['offset'] == -0.26


def test_refusals(app, monkeypatch):
    server, TG, versions, p = app
    assert not TG.state(server.out_file('無い.intent-s1.nlmf'))['ok']
    with pytest.raises(ValueError):
        TG.look({'file': '無い.intent-s1.nlmf'})
    monkeypatch.setattr(server, 'busy', lambda f: True)
    with pytest.raises(ValueError, match='作り直している'):
        TG.look({'file': F})
    monkeypatch.setattr(server, 'busy', lambda f: False)
    q = nlmf.load(p)
    q['musicSegs'] = [{'beat': 0, 'off': 10, 'dur': 5}, {'beat': 10, 'off': 0, 'dur': 5}]
    nlmf.save(q, p)
    assert 'Music' in TG.state(p)['why']
    q['musicSegs'], q['tempoParts'] = None, [{'beat': 8, 'bpm': 100}]   # NLM で利用者が付けたテンポの変化
    nlmf.save(q, p)
    st = TG.state(p)
    assert st['ok'] and st['now']['kind'] == 'warp' and not st['now']['ours'] and TG._flat_of(q, server.CACHE / 'T') == (120.0, 250)


# ---- 取り込み ----

@pytest.fixture
def imp(tmp_path, monkeypatch):
    """look_tempo だけを動かす: 推定（別のプロセス）は作り物 → (動かす関数, job, 分けた音の場所, 動かしたコマンド)"""
    st = tmp_path / '曲'
    st.mkdir()
    for k in ('drums', 'bass', 'other', 'vocals'):
        sf.write(st / f'{k}.flac', np.zeros((2205, 2), np.float32), 22050)
    ana, hint, cmds, job = st / 'analysis.json', st / 'tempo_hint.json', [], {'log': ''}
    found = dict(FOUND)

    def run(job, cmd, **k):
        cmds.append([str(c) for c in cmd])
        monkeypatch.setattr(TF, 'find', lambda s, b, l, say: found)
        if 'automap.tempo_find' in cmd:
            TF.run(st, cmd[5], cmd[7])
    monkeypatch.setattr(importer, 'run_cmd', run)
    monkeypatch.setattr(importer, 'WAIT_POLL', 0.01)

    def go(h, drift=0.1, wait=False, f=None):
        if f:
            found.clear()
            found.update(f)
        ana.write_text(json.dumps({'tempo': {'drift_pct': drift}, 'grid': {'bpm': 120, 'leadMs': 250}}), encoding='utf-8')
        hint.write_text(json.dumps({'bpm': 120, 'lead_ms': 250, 'hint': h}), encoding='utf-8')
        return importer.look_tempo(job, '曲', st, ana, hint, wait)
    return go, job, st, cmds


def test_ordinary_song_is_not_checked(imp):
    go, job, st, cmds = imp
    assert go(TF.HINT_MIN - 0.001, wait=True) == 'flat' and not cmds and job == {'log': ''}   # 何も出さない・時間も掛けない


def test_nothing_found_stays_flat(imp):
    go, job, st, cmds = imp
    none = {'verdict': 'none', 'bpm': 120, 'parts': [], 'lead_ms': 250, 'scores': [0.1, 0.1]}
    assert go(0.5, wait=True, f=none) == 'flat' and len(cmds) == 1 and 'tempo_ask' not in job and 'tempo_drift' not in job
    (st / TF.FILE).unlink()
    assert go(0.0, drift=7.4, f=none) == 'flat' and job['tempo_drift'] == 7.4   # 揺れているのに作れない＝今まで通りの知らせ


def test_unattended_import_keeps_flat_and_leaves_a_note(imp):
    import tempogrid as TG
    go, job, st, cmds = imp
    assert go(0.5) == 'flat' and job['tempo_left'] and 'tempo_ask' not in job and '「BPM」のボタン' in job['log']
    assert json.loads((st / TG.CHOICE).read_text(encoding='utf-8'))['by'] == 'auto' and not list(st.glob('tempo_*.flac'))


@pytest.mark.parametrize('to', ['flat', 'warp'])
def test_import_waits_for_the_choice(imp, to):
    import tempogrid as TG
    go, job, st, cmds = imp
    got = []
    th = threading.Thread(target=lambda: got.append(go(0.5, wait=True)))
    th.start()
    t = time.time()
    while not job.get('tempo_ask') and time.time() - t < 10:
        time.sleep(0.01)
    assert job['tempo_ask'] and job['tempo']['verdict'] == 'parts' and job['tempo']['clicks'] and not got
    job['tempo_to'] = to
    th.join(10)
    assert got == [to] and not job['tempo_ask'] and json.loads((st / TG.CHOICE).read_text(encoding='utf-8'))['by'] == 'user' and not list(st.glob('tempo_*.flac'))


def test_choice_route(app):
    server, TG, versions, p = app
    _, post = importer.routes(server)
    fn = post['/api/import/tempo']
    server.JOBS['a'] = j = {'id': 'a', 'kind': importer.KIND, 'state': 'running', 'tempo_ask': True}
    with pytest.raises(ValueError):
        fn({'id': 'a', 'to': 'x'})
    with pytest.raises(KeyError):
        fn({'id': 'b', 'to': 'flat'})
    assert fn({'id': 'a', 'to': 'warp'}) == {'ok': True} and j['tempo_to'] == 'warp'
    j['tempo_ask'] = False
    with pytest.raises(ValueError, match='もう選んで'):
        fn({'id': 'a', 'to': 'flat'})


def test_cancel_and_failure(imp, monkeypatch):
    go, job, st, cmds = imp
    job['cancel'] = True
    with pytest.raises(RuntimeError, match='やめた'):
        go(0.5, wait=True)
    job.pop('cancel')

    def boom(job, cmd, **k):
        raise RuntimeError('壊れた')
    (st / TF.FILE).unlink()
    monkeypatch.setattr(importer, 'run_cmd', boom)
    assert go(0.5, wait=True) == 'flat' and '壊れた' in job['log']   # 推定に失敗しても取り込みは続く
