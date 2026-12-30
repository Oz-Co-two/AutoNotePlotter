# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""曲のテンポの目盛りを替える時の、拍の番号の付け直し（automap/regrid.py・2026-12-28）: 元の音源の同じ秒へ・小節の頭にそろえる・ノーツを消さない・
前後を入れ替えない・重ねない・作ったままのクリップは作ったままと見分けられる・曲の終わりを詰めた所の秒を保つ"""
import copy

import pytest

from automap import nlmf, regrid, tail

EP = 'expertplusstandard.dat'
FLAT = nlmf.TempoMap(120)
WARP = [[0.0, 118.0], [32.0, 126.0], [64.0, 112.0], [96.0, 124.0]]
NEW = nlmf.tempo_key(120.6, WARP)
DUR = 90.0


def _mapper(bars0=(), bars1=(), back=False):
    a, b = (FLAT, 0.25), (NEW, 0.04)
    if back:
        a, b = b, a
    return regrid.Mapper(a[0], a[1], b[0], b[1], bars0, bars1, DUR)


def _sec(tm, lead, b):
    return tm.sec(b) - lead


def test_edges_go_to_the_nearest_beat_or_bar():
    m = _mapper()
    for b in range(1, 170):
        e = m.edge(b)
        assert e == round(e) and abs(_sec(NEW, 0.04, e) - _sec(FLAT, 0.25, b)) <= 60 / 112 / 2 + 1e-9
    assert m.edge(0) == 0 and m.edge(0.001) == 0
    q = m.edge(50.25)
    assert abs(q * 4 - round(q * 4)) < 1e-9 and m.edge(50.4) == pytest.approx(m.raw(50.4), abs=1e-3)
    # 小節の頭に置いてあった物は、2 拍以内の新しい小節の頭へ（ほかの拍の物は一番近い拍のまま）
    bars0, bars1 = range(0, 180, 4), [1 + 4 * i for i in range(45)]
    b = _mapper(bars0, bars1)
    assert all(b.edge(x) in bars1 or x == 0 for x in bars0) and b.edge(41) == m.edge(41)
    assert _mapper(bars0, [1.0, 500.0]).edge(40) == m.edge(40)   # 近くに無ければ拍の頭


def test_table_keeps_order_and_never_stacks():
    m = _mapper()
    beats = [i / 4 for i in range(0, 640)] + [i + 1 / 3 for i in range(100)] + [i + 2 / 3 for i in range(100)] + [7.1, 7.13]
    T = m.table(beats)
    ys = [T[b] for b in sorted(T)]
    assert all(b - a >= regrid.APART - 1e-6 for a, b in zip(ys, ys[1:])) and T[0] == 0
    for b, y in T.items():
        assert abs(_sec(NEW, 0.04, y) - _sec(FLAT, 0.25, b)) < 0.09 or b < 1
    only = m.table([i / 4 for i in range(4, 640, 2)])   # 半拍おきなら 1/4 拍の目盛りに乗る
    assert all(abs(y * 4 - round(y * 4)) < 1e-6 for y in only.values())
    third = m.table([i + 2 / 3 for i in range(1, 60)])
    assert all(min(abs(y % 1 - g) for g in (0, 1 / 3, 0.5, 2 / 3, 1)) < 1e-6 for y in third.values())


def _proj():
    p = {'format': 'nlmf', 'version': 2, 'bpm': 120, 'tempoParts': [], 'current': 'ExpertPlusStandard.dat', 'notesLanes': 1, 'lightLanes': 1,
         'info': {'_beatsPerMinute': 120}, 'graph': {'song': {'offset': -0.25}}, 'markers': [{'beat': 40, 'name': 'サビ'}], 'musicBeat': 0, 'musicSegs': None,
         'laneStates': {'mute': [], 'solo': [], 'lock': []}, 'view': {'beat': 20, 'span': 32},
         'analysis': {'grid': {'bpm': 120}}, 'difficulties': {EP: {'name': 'ExpertPlusStandard.dat', 'notes': [], 'sections': []}}}
    end = regrid.Mapper(FLAT, 0.25, NEW, 0.04, dur=DUR).end(FLAT, 0.25)
    notes = [{'beat': b / 2, 'x': b % 4, 'y': 0, 'c': b % 2, 'd': b % 2} for b in range(4, 330)]
    clips = [{'beat': a, 'len': z - a, 'label': f'自動 {i}', 'notes': notes, 'extra': {'walls': [[a + 1, 0, 0, 2.5, 1, 3]], 'arcs': [[a + 2, 0, 1, 0, 1, 1, a + 4, 1, 1, 1, 1, 0]]}}
             for i, (a, z) in enumerate(((0, 40), (40, 96), (96, end)))]
    nlmf.put_clips(p, EP, clips, 0)
    st = p['difficulties'][EP]
    st['sections'].append({'id': 'nx', 'lk': 'l', 'beat': 8, 'len': 16, 'track': 0, 'content': {'lights': [[0, 1, 3, 1], [6.5, 1, 5, 1]]}})
    st['lightEvents'] = [[8, 1, 3, 1, 0], [14.5, 1, 5, 1, 0]]
    st['base'] = {'colorBoostBeatmapEvents': [{'b': 12, 'o': True}], 'version': '3.2.0'}
    return p, end


def _secs(p):
    tm, lead = nlmf.tempo_of(p), -p['graph']['song']['offset']
    return [(tm.sec(n['beat']) - lead, n['c'], n['x'], n['y'], n['d']) for n in nlmf.clip_notes(p, EP)]


def test_project_moves_everything_to_the_same_seconds():
    p, _ = _proj()
    fixed = p['difficulties'][EP]['sections'][1]
    fixed['content']['notes'][0][1] = 3   # 手で直した
    st0 = copy.deepcopy(p)
    m = _mapper()
    q = regrid.project(p, m, 120.6, WARP, {'grid': {'bpm': 120.6, 'tp': WARP}})
    assert p == st0   # 元は書き換えない
    assert (q['bpm'], q['graph']['song']['offset'], q['info']['_beatsPerMinute'], len(q['tempoParts'])) == (120.6, -0.04, 120.6, 4) and q['analysis']['grid']['bpm'] == 120.6
    a, b = _secs(p), _secs(q)
    assert len(a) == len(b) and [x[1:] for x in a] == [x[1:] for x in b] and max(abs(x[0] - y[0]) for x, y in zip(a, b)) < 0.075
    st = q['difficulties'][EP]
    flat = lambda s, k: sorted(round(t[0], 4) for t in s[k])   # noqa: E731
    assert flat(st, 'notes') == sorted(round(n['beat'], 4) for n in nlmf.clip_notes(q, EP))
    # 作ったままのクリップは作ったまま・手で直した物は直したまま・隙間も重なりも無く、新しい曲の終わりまで
    assert [s for _, s in nlmf.classify(q, EP)[0]] == ['app', 'edited', 'app']
    end1 = m.end(NEW, 0.04)
    assert nlmf.coverage_holes(q, EP, 0, end1) == [] and max(s['beat'] + s['len'] for s in nlmf.note_clips(st)) >= end1
    cs = sorted(nlmf.note_clips(st), key=lambda s: s['beat'])
    assert all(x['beat'] + x['len'] == pytest.approx(y['beat']) for x, y in zip(cs, cs[1:]))
    # 壁の終わり・アークの尾・ライト・色のブースト・マーカー
    tm = nlmf.tempo_of(q)
    for w0, w1 in zip(p['difficulties'][EP]['walls'], st['walls']):
        assert _sec(tm, 0.04, w1[0] + w1[3]) == pytest.approx(_sec(FLAT, 0.25, w0[0] + w0[3]), abs=0.075)
    for w0, w1 in zip(p['difficulties'][EP]['arcs'], st['arcs']):
        assert _sec(tm, 0.04, w1[6]) == pytest.approx(_sec(FLAT, 0.25, w0[6]), abs=0.075)
    assert [_sec(tm, 0.04, e[0]) for e in st['lightEvents']] == pytest.approx([_sec(FLAT, 0.25, b) for b in (8, 14.5)], abs=0.075)
    ls = next(s for s in st['sections'] if s.get('lk') == 'l')
    assert [round(ls['beat'] + t[0], 4) for t in ls['content']['lights']] == [round(e[0], 4) for e in st['lightEvents']]
    assert _sec(tm, 0.04, st['base']['colorBoostBeatmapEvents'][0]['b']) == pytest.approx(_sec(FLAT, 0.25, 12), abs=1e-4)
    assert q['markers'] == [{'beat': m.edge(40), 'name': 'サビ'}]


def test_round_trip_returns_to_the_same_beats():
    p, _ = _proj()
    q = regrid.project(p, _mapper(), 120.6, WARP)
    r = regrid.project(q, _mapper(back=True), 120, [])
    assert r['tempoParts'] == [] and r['graph']['song']['offset'] == -0.25
    a, b = _secs(p), _secs(r)
    assert [x[1:] for x in a] == [x[1:] for x in b] and max(abs(x[0] - y[0]) for x, y in zip(a, b)) < 0.13
    assert [s for _, s in nlmf.classify(r, EP)[0]] == ['app'] * 3 and r['markers'] == p['markers']


def test_trimmed_song_keeps_its_end():
    p, _ = _proj()
    p['musicSegs'] = [{'beat': 0, 'off': 0, 'dur': 70.25}]
    q = regrid.project(p, _mapper(), 120.6, WARP)
    assert tail.state(p, DUR)['end'] == tail.state(q, DUR)['end'] == 70 and tail.state(q, DUR)['cut']
    p['musicSegs'] = [{'beat': 0, 'off': 0, 'dur': 90.25}]   # 切っていない 1 本
    q = regrid.project(p, _mapper(), 120.6, WARP)
    assert q['musicSegs'] is None and not tail.state(q, DUR)['cut']
    p['musicSegs'] = [{'beat': 0, 'off': 10, 'dur': 5}, {'beat': 10, 'off': 0, 'dur': 5}]   # NLM で並べ替えた曲は扱わない
    assert not regrid.can(p, DUR) and regrid.can(_proj()[0], DUR)


def test_work_file():
    m = _mapper(range(0, 180, 4), range(0, 180, 4))
    w = {'ranges': [{'b0': 40, 'b1': 56, 'set': {'amount': 1}, 'dropped': ['型の幅']}, {'b0': 80.25, 'b1': 80.5, 'set': {'rest': True}}],
         'line': [{'b': 40, 'k': 1.2, 'smooth': True}], 'auto_rest': {'on': True, 'b': 100}, 'amount': {'mode': 'nps', 'nps': 5}, 'archived': True}
    keep = copy.deepcopy(w)
    got, short = regrid.work(w, m)
    assert w == keep and short == 1
    r = got['ranges'][0]
    assert r['b0'] % 4 == 0 and r['b1'] % 4 == 0 and r['b1'] > r['b0'] and r['set'] == {'amount': 1} and r['dropped'] == ['型の幅']
    assert got['ranges'][1]['b1'] - got['ranges'][1]['b0'] == 1 and got['line'][0]['b'] == r['b0'] and got['auto_rest']['b'] % 4 == 0
    assert got['amount'] == w['amount'] and got['archived'] is True
    assert regrid.work({}, m) == ({}, 0)
    c, lights = regrid.counts(_proj()[0])
    assert c[EP]['app'] == 3 and c[EP]['notes'] == 326 and lights == 2
