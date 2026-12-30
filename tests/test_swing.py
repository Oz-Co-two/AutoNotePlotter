# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""ハネた曲（シャッフル）の見分けと名前の拍（automap/swing.py・compose --swing）。音も譜面も作り物だけ:
- 名前の拍（1/3 拍を 1/4 拍の目盛りの名前で運ぶ）が行って戻る・ハネているかの判定
- ハネていない曲は --swing を付けても 1 ノーツ・報告の 1 行も変わらない
- ハネた曲は、作り直しの道（全部・変えた所だけ・区間だけ・「ここから」・NLM で直した所・指示・展開）のどれでも 1/3 拍の目盛りのまま
打点の選び方の決まり・普通の曲の選び直しは tests/test_repick.py"""
import json


import numpy as np
import pytest
import soundfile as sf

from automap import make_mark, nlmf, repick, swing
from test_compose_regen import BPM, EMPTY, EP, NAME, SECS, SR, _copy, _no_rating, _notes, _proj, _run, _table, song  # noqa: F401

HEADS = list(range(200))
B = 2 / 3


# ---- 名前の拍 ----

def test_names_go_and_come_back():
    assert [swing.real(b) for b in (4, 4.25, 4.5, 4.75, 5)] == [4, 4 + 1 / 3, 4.5, 4 + 2 / 3, 5]
    assert [swing.name(b) for b in (4, 4 + 1 / 3, 4.333333, 4.5, 4 + 2 / 3, 4.666667, 5)] == [4, 4.25, 4.25, 4.5, 4.75, 4.75, 5]
    for b in np.random.default_rng(1).uniform(0, 900, 500):   # 手で置いた半端な拍も行って戻る・順は変わらない
        assert swing.real(swing.name(b)) == pytest.approx(b, abs=2e-3)
        assert swing.name(b) < swing.name(b + 0.05)
    assert swing.real(swing.name(4.25)) == pytest.approx(4.25)   # 手で 1/4 拍に置いたノーツは 1/4 拍のまま


def test_name_tempo_uses_real_time():
    t = swing.Tempo(nlmf.TempoMap(120))
    assert t.sec(4.75) == pytest.approx((4 + 2 / 3) * 0.5) and t.sec(4.5) == 2.25 and t.sec(5) == 2.5


def test_table_and_notes_in_names():
    it = {'ranges': [{'b0': 4.0, 'b1': 8 + 1 / 3, 'set': {'rest': True}}], 'line': [{'b': 2.5, 'k': 0.8}], 'auto_rest': {'on': False, 'b': None}}
    out = swing.table(it)
    assert out['ranges'][0]['b0'] == 4.0 and out['ranges'][0]['b1'] == 8.25 and out['line'] == [{'b': 2.5, 'k': 0.8}]
    assert it['ranges'][0]['b1'] == 8 + 1 / 3 and swing.table(None) is None
    ns = [{'beat': 1 + 2 / 3, 'x': 1}]
    assert swing.to_name(ns) == [{'beat': 1.75, 'x': 1}] and swing.to_real(swing.to_name(ns))[0]['beat'] == pytest.approx(1 + 2 / 3) and ns[0]['beat'] == 1 + 2 / 3


def test_snap_prefers_the_swung_grid():
    assert [swing.snap(3 + f) for f in (0.02, 0.3, 0.42, 0.5, 0.6, 0.72, 0.95)] == [3.0, 3.25, 3.25, 3.5, 3.75, 3.75, 4.0]
    assert swing.snap(3.2) == 3.25 and swing.snap(3.2, 0.12) == 3.0   # 迷った歌は拍の頭へ


# ---- ハネているか ----

def ons(beats, kind='kick'):
    return {kind: [{'raw': float(b), 's': 1.0} for b in beats]}


def test_judge():
    j = lambda b: swing.judge(ons(b))[0]  # noqa: E731
    assert j(HEADS + [b + 2 / 3 for b in range(60)])
    assert j(HEADS + [b + 2 / 3 for b in range(180)] + [b + 1 / 3 for b in range(90)])             # 3 連が多い曲
    assert not j(HEADS + [b + 0.75 for b in range(60)])                                             # 16 分
    assert not j(HEADS + [b + 2 / 3 for b in range(10)])                                            # 少なすぎる
    assert not j(HEADS + [b + 2 / 3 for b in range(60)] + [b + 0.5 for b in range(60)])             # 半拍も多い
    assert not j(HEADS + [b + f for b in range(60) for f in (1 / 3, 5 / 6)])                        # 16 分がハネた曲（1/3・5/6 拍）
    assert not j(np.linspace(0, 200, 977))                                                          # 目盛りの合わない曲
    assert not j([b + f for b in range(100) for f in (1 / 3, 5 / 6)] + [b + 2 / 3 for b in range(100)])   # 拍の頭に打っていない
    assert not j([]) and not swing.judge({})[0]


def test_judge_stems_reads_only_a_matching_cache(tmp_path):
    o = {'key': {'bpm': 120.0, 'lead_ms': 0}, 'onsets': ons(HEADS + [b + 2 / 3 for b in range(60)])}
    (tmp_path / 'onsets.json').write_text(json.dumps(o), encoding='utf-8')
    assert swing.judge_stems(tmp_path, 120, 0) is True
    assert swing.judge_stems(tmp_path, 121, 0) is None and swing.judge_stems(tmp_path / '無い', 120, 0) is None


def test_has_thirds():
    n = lambda *bs: [{'beat': b} for b in bs]  # noqa: E731
    assert swing.has_thirds(n(1, 1 + B, 2 + B, 3.75)) and not swing.has_thirds(n(1, 1 + B, 2.25, 3.75))
    assert not swing.has_thirds(n(1, 2)) and swing.has_thirds(n(1, 2), '…（--swing）')


def test_make_mark_only_for_swung_songs():
    argv = ['--drum-map', '--rep-sets', '--swing']
    assert make_mark.of_argv(argv) == make_mark.of_argv(argv[:2])   # ハネていない曲の字は前のまま＝知らせを出さない
    t = make_mark.of_argv(argv, swing=True)
    assert t.endswith('・打点の選び直し（--repick）・ハネた裏は 1/3 拍（--swing）') and make_mark.short(t).endswith('・打点の選び直し・ハネた裏')
    assert make_mark.of_argv(argv[:2], swing=True) == make_mark.of_argv(argv[:2])   # 設定で切った時
    assert make_mark.changed(make_mark.of_argv(argv), t) == '作り方が変わった'


# ---- compose を通して ----

SW = '--swing'


def _swing_stems(d):
    """ハネた曲の作り物: ドラム・ベース・歌・伴奏が拍の頭と 2/3 拍（歌は 4 拍の中で決まった形・2 小節でくり返す）"""
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(5)
    n, beat = int(SECS * SR), 60 / BPM
    t = np.arange(n) / SR
    drums, bass, other, voc = (np.zeros(n) for _ in range(4))

    def put(y, b, sec, wave):
        a, k = int(b * beat * SR), int(sec * SR)
        y[a:a + k] += wave[a:a + k] * np.exp(-np.arange(len(y[a:a + k])) / (0.3 * k))
    noise = rng.normal(size=n)
    mel = [0, 2, 4, 5, 7, 5, 4, 2]
    for i in range(int(SECS / beat)):
        put(drums, i, 0.05, (0.5 if i % 2 == 0 else 0.35) * noise)
        put(drums, i + 2 / 3, 0.04, 0.3 * noise)
        put(bass, i, 0.2, 0.4 * np.sin(2 * np.pi * 70 * t))
        put(bass, i + 2 / 3, 0.12, 0.35 * np.sin(2 * np.pi * 70 * t))
        put(other, i, 0.3, 0.2 * np.sin(2 * np.pi * 330 * t))
        if i % 8 not in (6, 7):
            f = 220 * 2 ** (mel[i % 8] / 12)
            put(voc, i, 0.28, 0.4 * np.sin(2 * np.pi * f * t))
            if i % 4 in (1, 3):
                put(voc, i + 2 / 3, 0.14, 0.4 * np.sin(2 * np.pi * f * 1.122 * t))
    for k, y in (('drums', drums), ('vocals', voc), ('bass', bass), ('other', other + 0.002 * noise)):
        sf.write(d / f'{k}.flac', np.stack([y, y], axis=1).astype(np.float32), SR)
    (d / 'separate.json').write_text(json.dumps({'seconds': SECS}), encoding='utf-8')


@pytest.fixture(scope='module')
def swung(tmp_path_factory):
    """ハネた作り物の曲（分けた音・元のプロジェクト）と、--swing で 1 回作った結果のファイル"""
    d = tmp_path_factory.mktemp('swung')
    _swing_stems(d / 'cache' / NAME)
    nlmf.save(_proj(), d / f'{NAME}.nlmf')
    it = d / 'empty.intent.json'
    it.write_text(json.dumps(EMPTY), encoding='utf-8')
    with pytest.MonkeyPatch.context() as mp:
        _no_rating(mp, d)
        (d / 'first').mkdir()
        _run(d, d / f'{NAME}.nlmf', d / 'first' / f'{NAME}.intent-s1.nlmf', it, SW)
    return d


@pytest.fixture
def work(swung, tmp_path, monkeypatch):
    _no_rating(monkeypatch, tmp_path)
    out = tmp_path / f'{NAME}.intent-s1.nlmf'
    _copy(swung / 'first' / out.name, out)
    return tmp_path, out


def grid(ns):
    """ノーツの拍の端数の種類"""
    names = {0: '頭', 1 / 3: '1/3', 1 / 2: '半', 2 / 3: '2/3', 1: '頭'}
    return {next((v for k, v in names.items() if abs(n[0] % 1 - k) < 1e-4), round(n[0] % 1, 3)) for n in ns}


def same(a, b, ok=lambda b: True):
    a = [n for n in a if ok(n[0])]
    return len(set(a) & set(b)) / len(a)


def test_plain_song_does_not_change(song, tmp_path, monkeypatch):  # noqa: F811
    """ハネていない曲は --swing を付けても 1 ノーツ・報告の 1 行も変わらない"""
    _no_rating(monkeypatch, tmp_path)
    t0 = _table(tmp_path, 'e', EMPTY)
    keep = lambda r: [x for x in r.splitlines() if '計算 ' not in x]  # noqa: E731
    got = []
    for k, x in (('a', ()), ('b', (SW,))):
        (tmp_path / k).mkdir()
        out = tmp_path / k / f'{NAME}.nlmf'
        r1 = keep(_run(song, song / f'{NAME}.nlmf', out, t0, *x))
        n1 = _notes(out)
        r2 = keep(_run(song, out, out, _table(tmp_path, 'w', dict(EMPTY, ranges=[{'b0': 16.0, 'b1': 24.0, 'set': {'amount': 1}}])), '--prev-intent', str(t0), *x))
        got.append((n1, r1, _notes(out), [ln for ln in r2 if 'old/' not in ln]))
    assert got[0] == got[1]


def test_swung_song_uses_the_third_grid(swung):
    out = swung / 'first' / f'{NAME}.intent-s1.nlmf'
    ns, rep = _notes(out), out.with_suffix('.report.md').read_text(encoding='utf-8')
    assert '2/3' in grid(ns) and grid(ns) <= {'頭', '1/3', '2/3'} and len(ns) > 40
    assert repick.SWING_LINE in rep and repick.LINE in rep and make_mark.SWING in make_mark.of_report(rep)
    p = nlmf.load(out)
    flat = sorted((nlmf._r(t[0]), t[1], t[2], t[3], t[4]) for t in p['difficulties'][EP]['notes'])
    assert flat == ns and all(st == 'app' for _, st in nlmf.classify(p, EP)[0])   # フラットもクリップと同じ・id は作ったままの印
    T = nlmf.tempo_of(p)
    for c in (0, 1):   # 同じ手は 0.21 秒より近づかない（本当の時刻）
        ts = sorted({T.sec(n[0]) for n in ns if n[3] == c})
        assert min(b - a for a, b in zip(ts, ts[1:])) >= repick.GAP - 2e-3


def test_swung_regen_keeps_the_chart(swung, work):
    """変えた所だけ・区間だけ: 指示を変えていない所は前の譜面のまま・1/3 拍の目盛りのまま"""
    d, out = work
    t0 = _table(d, 'prev', EMPTY)
    a = _notes(out)
    rep = _run(swung, out, out, t0, '--prev-intent', str(t0), SW)
    b = _notes(out)
    assert '前の譜面に寄せた' in rep and same(a, b) >= 0.9 and grid(b) <= {'頭', '1/3', '2/3'}
    _run(swung, out, out, t0, '--only', '24,40', SW)
    c = _notes(out)
    assert same(b, c, lambda x: not 24 <= x < 40) == 1 and grid(c) <= {'頭', '1/3', '2/3'}


def test_swung_directives(swung, work):
    """区間の指示（休み・量・元にする音）は選び直しに消されない"""
    d, out = work
    t0 = _table(d, 'prev', EMPTY)
    a = _notes(out)
    rs = [{'b0': 8.0, 'b1': 12.0, 'set': {'rest': True}}, {'b0': 16.0, 'b1': 28.0, 'set': {'source': 'drums', 'amount': 2}}, {'b0': 36.0, 'b1': 48.0, 'set': {'amount': -2}}]
    _run(swung, out, out, _table(d, 'it', dict(EMPTY, ranges=rs)), '--prev-intent', str(t0), SW)
    b = _notes(out)
    n = lambda ns, r: sum(r['b0'] <= x[0] < r['b1'] for x in ns)  # noqa: E731
    assert n(b, rs[0]) == 0 and n(b, rs[1]) >= 20 and n(b, rs[2]) < n(a, rs[2])   # ドラムは拍の頭と 2/3 拍の全部で鳴る＝12 拍に 24
    assert grid(b) <= {'頭', '1/3', '2/3', '半'}


def test_swung_keeps_hand_edits_and_from_here(swung, work):
    """NLM で直したクリップ（半端な拍のノーツも）と「ここから」より前は 1 つも変わらない"""
    d, out = work
    p = nlmf.load(out)
    s = sorted(nlmf.note_clips(p['difficulties'][EP]), key=lambda c: c['beat'])[1]
    s['content']['notes'][0][1] = (s['content']['notes'][0][1] + 1) % 4
    s['content']['notes'].append([s['len'] - 0.8, 0, 0, 0, 1, None])
    nlmf.save(p, out)
    a, r = _notes(out), (s['beat'], s['beat'] + s['len'])
    t0 = _table(d, 'prev', EMPTY)
    _run(swung, out, out, t0, SW)
    b = _notes(out)
    inn = lambda ns: [n for n in ns if r[0] <= n[0] < r[1]]  # noqa: E731
    assert inn(a) == inn(b) and grid([n for n in b if n not in inn(b)]) <= {'頭', '1/3', '2/3'}
    p = nlmf.load(out)
    p['markers'].append({'beat': 40, 'name': 'ここから'})
    nlmf.save(p, out)
    _run(swung, out, out, t0, SW)
    c = _notes(out)
    assert [n for n in b if n[0] < 40] == [n for n in c if n[0] < 40] and grid([n for n in c if n[0] >= 40]) <= {'頭', '1/3', '2/3'}


def test_swung_derived(swung, work, monkeypatch):
    """展開: 下は基準の拍だけ・上は 1/3 拍の目盛りに足す。前の作り（1/4 拍）の基準からは 1/3 拍を混ぜない"""
    d, out = work
    t0 = _table(d, 'prev', EMPTY)
    base = {n[0] for n in _notes(out)}
    get = lambda dk: sorted((nlmf._r(n['beat']), n['x'], n['y'], n['c'], n['d']) for n in nlmf.clip_notes(nlmf.load(out), dk, include_muted=True))  # noqa: E731
    _run(swung, out, out, t0, SW, '--diff', 'HardStandard.dat', '--derive-from', 'ExpertPlus', '--ratio', '0.7')
    h = get('hardstandard.dat')
    assert h and {n[0] for n in h} <= base and make_mark.SWING in (out.parent / f'{out.stem}.Hard.report.md').read_text(encoding='utf-8')
    _run(swung, out, out, t0, SW, '--diff', 'ExpertPlusStandard.dat', '--derive-from', 'Hard', '--ratio', '1.4')
    assert grid(get(EP)) <= {'頭', '1/3', '2/3'}
    old = d / 'old.nlmf'
    _run(swung, swung / f'{NAME}.nlmf', old, t0)   # --swing なし＝前の作り
    q = grid(_notes(old))
    _run(swung, old, old, t0, SW, '--diff', 'HardStandard.dat', '--derive-from', 'ExpertPlus', '--ratio', '0.7')
    assert make_mark.SWING not in (d / 'old.Hard.report.md').read_text(encoding='utf-8') and '2/3' not in q


def test_old_chart_is_rebuilt_not_mixed(swung, work):
    """前の作りの譜面に「変えた所だけ」をかけると、寄せずに全部を 1/3 拍で作る（混ざった譜面にしない）"""
    d, _ = work
    old, t0 = d / 'old.nlmf', _table(d, 'prev', EMPTY)
    _run(swung, swung / f'{NAME}.nlmf', old, t0)
    rep = _run(swung, old, old, t0, '--prev-intent', str(t0), SW)
    assert '前の譜面に寄せなかった（作り方が' in rep and '2/3' in grid(_notes(old)) and grid(_notes(old)) <= {'頭', '1/3', '2/3'}


def test_kime_rows_are_real_beats():
    """決めの表は本当の拍で書き（アプリが譜面のノーツと比べる）、次の作り直しは名前の拍に戻して読む"""
    from automap import __main__ as cli
    from automap import kime
    r = {'b0': 1200.75, 'b1': 1203.25, 't': 1.0, 'sec': 'サビ1', 'place': '途切れの前', 'place_beat': 1204.0, 'hand': 1,
         'seq': [(1, 0, 1)] * 4, 'maps': 9, 'freq': '珍しい', 'hard': 'ふつう', 'placed': 4, 'total': 4}
    row = cli._kime_row(r, sw=True)
    got = kime.parse_row([c.strip() for c in row.strip('| ').split(' | ')])
    assert got['b0'] == 1200.667 and got['b1'] == 1203.333 and got['place_beat'] == 1204.0
    assert swing.name(got['b0']) == r['b0'] and swing.name(got['b1']) == r['b1']
    assert cli._kime_row(r).startswith('| 1200.75〜1203.25 |')
