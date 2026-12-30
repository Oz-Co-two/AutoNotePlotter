# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""テンポの変わる曲（.nlmf の tempoParts・2026-12-28）: 拍 ⇔ 秒の 1 つの口（nlmf.TempoMap）と、分けた音を測る所・控えの鍵・作り方の印。
- テンポが一定の曲の答えは、前の式（b*60/bpm・t*bpm/60）と 1 ビットも同じ・控えの鍵にも報告にも何も足さない（前の控えをそのまま使う）
- テンポの変わる曲は、打点・曲の中身・くり返しの特徴・選び直しを、その所のテンポの拍で測る（音と目盛りが合っていれば打点は拍の頭に来る）"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from automap import audio, bs_export, flow, make_mark, melody, music, nlmf, rep_detect, repick, rhythm, section_check, swing, tail

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
SR = 22050
PARTS = [{'beat': 0, 'bpm': 118.5}, {'beat': 8, 'bpm': 131.0}, {'beat': 12, 'bpm': 120.0}, {'beat': 20, 'bpm': 97.25}, {'beat': 21.5, 'bpm': 140.0}]


# ---- 1 つの口 ----

def test_flat_map_is_the_old_arithmetic_to_the_bit():
    rng = np.random.default_rng(1)
    for bpm in (120, 129.0, 174.93, 88.02):
        tm, v = nlmf.TempoMap(bpm), float(bpm)
        assert tm.flat and tm.key() is None and tm.bpm_at(33) == v and nlmf.TempoMap(bpm, [{'beat': 8, 'bpm': bpm}]).flat
        for x in [0, 1, 7, 64.0, 0.25] + list(rng.uniform(0, 900, 400)):
            lead = float(rng.integers(0, 900))
            assert tm.sec(x) == x * 60 / v and tm.beat(x) == x * v / 60
            assert tm.beat(x + lead / 1000.0) == (x + lead / 1000.0) * v / 60.0 == audio.sec_to_beat(x, v, lead) == audio.sec_to_beat(x, v, lead, tm)
            assert tm.beats(x, x + 1.37) == (x + 1.37 - x) * v / 60 and tm.secs(x, 2.5) == 2.5 * 60 / v
        a = np.arange(4000) / 4
        assert np.array_equal(tm.sec(a), a * 60.0 / v) and np.array_equal(tm.beat(a), a * v / 60)
        d = {'ver': 1, 'bpm': v}
        assert nlmf.with_tp(d, tm) is d and nlmf.with_tp(d, None) is d


def test_varying_map_matches_nlm_and_inverts():
    tm = nlmf.TempoMap(122.0, PARTS)
    old = bs_export.Tempo({'bpm': 122.0, 'tempoParts': PARTS})   # NLM の書き出しの写し
    xs = np.round(np.random.default_rng(2).uniform(0, 60, 300), 3).tolist() + [0, 8, 12, 20, 21.5]
    for x in xs:
        assert tm.sec(x) == pytest.approx(old.sec(x), abs=1e-12) and tm.beat(tm.sec(x)) == pytest.approx(x, abs=1e-9)
        assert tm.beat(x) == pytest.approx(old.beat(x), abs=1e-9)
    a = np.array(xs, float)
    assert np.array_equal(tm.sec(a), [tm.sec(float(x)) for x in a]) and np.array_equal(tm.beat(a), [tm.beat(float(x)) for x in a])
    assert [tm.bpm_at(b) for b in (0, 7.9, 8, 19.9, 20, 21.5, 99)] == [118.5, 118.5, 131.0, 120.0, 97.25, 140.0, 140.0]
    assert np.array_equal(tm.bpm_at(np.array([0.0, 8.0, 99.0])), [118.5, 131.0, 140.0])
    assert tm.secs(7, 2) == pytest.approx(60 / 118.5 + 60 / 131) and tm.beats(tm.sec(3), tm.sec(9)) == pytest.approx(6)
    k = tm.key()
    assert not tm.flat and k == [[0.0, 118.5], [8.0, 131.0], [12.0, 120.0], [20.0, 97.25], [21.5, 140.0]]
    back = nlmf.tempo_key(122.0, json.loads(json.dumps(k)))
    assert back.key() == k and nlmf.with_tp({'bpm': 122.0}, tm) == {'bpm': 122.0, 'tp': k} and nlmf.tempo_key(120).flat
    assert nlmf.TempoMap(120, [{'beat': 0, 'bpm': 90}]).sec(4) == pytest.approx(4 * 60 / 90) and not nlmf.TempoMap(120, [{'beat': 0, 'bpm': 90}]).flat   # 頭から違う
    sw = swing.Tempo(tm)
    assert sw.sec(8.75) == tm.sec(8 + 2 / 3) and sw.bpm_at(8.75) == 131.0


def test_no_direct_beat_arithmetic_in_the_measuring_code():
    """拍と秒を BPM で直に直す行を足さない（口＝nlmf.TempoMap。残してよい行は、窓の幅・ms の強さなど、その所の BPM を先に取っている物）"""
    ok = {'automap/rhythm.py': 9, 'automap/music.py': 1, 'automap/rep_detect.py': 0, 'automap/repick.py': 2, 'automap/melody.py': 1,
          'automap/form.py': 0, 'app/songdata.py': 0, 'app/check.py': 0, 'app/workio.py': 0}
    pat = re.compile(r'\*\s*(?:bpm|v)\s*/\s*60|\*\s*60(?:\.0)?\s*/\s*(?:float\()?bpm')
    for f, n in ok.items():
        rows = [ln for ln in (ROOT / f).read_text(encoding='utf-8').splitlines() if pat.search(ln)]
        assert len(rows) <= n, (f, rows)


# ---- 分けた音 ----

def _song(d, tm, lead=0.1, beats=64):
    """目盛り tm の拍の頭にドラム・歌・ベース・伴奏が鳴る作り物（元の音源の秒＝拍の時刻 − lead）"""
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    end = tm.sec(beats) - lead
    t = np.arange(int(end * SR)) / SR
    y = {k: np.zeros_like(t) for k in ('drums', 'vocals', 'bass', 'other')}
    for b in range(1, beats - 1):
        a, z = int((tm.sec(b) - lead) * SR), int((tm.sec(b + 0.8) - lead) * SR)
        y['drums'][a:a + 900] += rng.normal(scale=0.4, size=900) * np.exp(-np.arange(900) / 250) + 0.8 * np.sin(2 * np.pi * 70 * np.arange(900) / SR)
        if b % 8 < 6:
            y['vocals'][a:z] = 0.3 * np.sin(2 * np.pi * 220 * 2 ** ([0, 2, 4, 5, 7, 5][b % 8] / 12) * t[a:z])
        y['bass'][a:z] = 0.3 * np.sin(2 * np.pi * 55 * t[a:z])
        y['other'][a:z] = 0.2 * np.sin(2 * np.pi * (261.6 if b // 4 % 2 else 293.7) * t[a:z])
    for k, v in y.items():
        sf.write(d / f'{k}.flac', np.stack([v, v * 0.9], axis=1).astype(np.float32), SR)
    (d / 'separate.json').write_text(json.dumps({'seconds': len(t) / SR}), encoding='utf-8')
    return len(t) / SR


@pytest.fixture(scope='module')
def warped(tmp_path_factory):
    tm = nlmf.TempoMap(120.0, [{'beat': 0, 'bpm': 112.0}, {'beat': 16, 'bpm': 126.0}, {'beat': 33, 'bpm': 119.0}, {'beat': 48, 'bpm': 104.0}])
    d = tmp_path_factory.mktemp('warp') / '曲'
    return d, tm, _song(d, tm)


def _off(xs):
    xs = np.asarray(xs, float)
    return np.abs(xs - np.round(xs))


def test_onsets_sit_on_the_moving_beats(warped):
    d, tm, _ = warped
    ons, info = rhythm.analyze(d, 120.0, 100, tempo=tm)
    kick = [o.raw for o in ons['kick'] if o.s > 0.4]
    assert len(kick) >= 55 and np.percentile(_off(kick), 90) < 0.04
    voc = ons['vocal']
    assert len(voc) >= 40 and all(o.beat % 1 == 0 for o in voc if o.s > 0.4) and 0.6 < np.median([o.length for o in voc]) < 1.0
    key = json.loads((d / 'onsets.json').read_text(encoding='utf-8'))['key']
    assert key['tp'] == tm.key() and rhythm.cache_ok(d, {'key': key}, 120.0, 100, tempo=tm)
    assert not rhythm.cache_ok(d, {'key': key}, 120.0, 100) and not rhythm.cache_ok(d, {'key': key}, 120.0, 100, tempo=nlmf.TempoMap(120.0, PARTS))
    # 1 つの BPM で測ると、同じ打点が目盛りから外れる（目盛りの控えは混ざらない＝測り直す）
    flat, _ = rhythm.analyze(d, 120.0, 100)
    assert np.percentile(_off([o.raw for o in flat['kick'] if o.s > 0.4]), 90) > 0.2
    assert 'tp' not in json.loads((d / 'onsets.json').read_text(encoding='utf-8'))['key']


def test_music_features_and_repick_follow_the_tempo(warped):
    d, tm, secs = warped
    rhythm.analyze(d, 120.0, 100, tempo=tm)
    ons = json.loads((d / 'onsets.json').read_text(encoding='utf-8'))
    n = int(tm.beat(secs + 0.1))
    mu = music.analyze(d, ons['onsets'], 120.0, 100, n, tempo=tm)
    assert mu['key']['tp'] == tm.key() and mu['bars'] and all(b - a == 4 for a, b in zip(mu['bars'], mu['bars'][1:]))
    F = music.beat_features(d, ons['onsets'], 120.0, 100, n, tm)
    assert F['drum'][2:60, 0].min() > F['drum'][2:60, 2].max()   # 拍の頭のキックは毎拍・半拍は無し
    f = rep_detect.features(d, ons)
    assert f['nc'] == (n + 2) * rep_detect.G and np.median(f['S']['dk'][8:240:4]) > 0.5 > np.median(f['S']['dk'][10:240:4]) + 0.3
    z = np.load(d / rep_detect.FEAT_FILE, allow_pickle=False)
    assert json.loads(str(z['meta']))['key']['tp'] == tm.key()
    m = repick.measure(d, 120.0, 100, tm)
    assert m['key']['tp'] == tm.key() and repick.measure(d, 120.0, 100, tm) == json.loads(json.dumps(m))
    oth = melody.other_notes(d, 120.0, 100, d / 'other_notes.json', tm)
    assert len(oth) >= 10 and np.percentile(_off([x['beat'] for x in oth]), 80) < 0.12
    assert json.loads((d / 'other_notes.json').read_text(encoding='utf-8'))['key']['tp'] == tm.key()


def test_snap_uses_the_local_tempo():
    tm = nlmf.TempoMap(120.0, [{'beat': 16, 'bpm': 200.0}])
    raw = np.array([4.17, 20.17])   # 拍の頭と 1/4 拍の間: 速い所では減点の ms が拍では大きい＝拍の頭へ
    assert rhythm.snap_vocals(raw, 120.0).tolist() == [4.25, 20.25] and rhythm.snap_vocals(raw, 120.0, tempo=tm).tolist() == [4.25, 20.0]
    assert rhythm.snap_vocals(raw, 120.0, tempo=nlmf.TempoMap(120.0)).tolist() == rhythm.snap_vocals(raw, 120.0).tolist()


def test_hand_gap_follows_the_local_tempo():
    tm, seen = nlmf.TempoMap(120.0, [{'beat': 8, 'bpm': 190.0}]), {}

    def run(evs):
        seen.update({e.beat: e.min_gap for e in evs})
        return [], 0
    evs = [flow.Event(b, tm.sec(b), 1) for b in (2.0, 9.0)]
    repick.generate(run, evs, tm.bpm_at)
    assert seen == {2.0: repick.hand_gap(120.0), 9.0: repick.hand_gap(190.0)} and seen[9.0] < seen[2.0] == repick.GAP
    repick.generate(run, evs, 120.0)
    assert seen[9.0] == repick.GAP


# ---- 報告・点検・終わりを詰める ----

def test_section_check_uses_the_map():
    tm = nlmf.TempoMap(120.0, [{'beat': 8, 'bpm': 60.0}])
    notes = [(b_, 0, 1, 0, 1 if i % 2 else 0) for i, b_ in enumerate(range(16))]
    secs = [{'name': 'A', 'b0': 0.0, 'b1': 8.0}, {'name': 'B', 'b0': 8.0, 'b1': 16.0}]
    a, c = section_check.check(notes, secs, 120.0, tempo=tm)
    assert (a['sec'], c['sec']) == (4.0, 8.0) and (a['nps'], c['nps']) == (2.0, 1.0)
    old = section_check.check(notes, secs, 120.0)
    assert [s['sec'] for s in old] == [4.0, 4.0] and section_check.check(notes, secs, 120.0, tempo=nlmf.TempoMap(120.0)) == old


def test_tail_state_and_limit_on_a_varying_song():
    p = {'bpm': 120, 'tempoParts': [{'beat': 8, 'bpm': 60}], 'musicBeat': 0, 'graph': {'song': {'offset': -0.5}}}
    st = tail.state(p, 40.0)
    assert st['ok'] and not st['on'] and st['end'] == 40
    p['musicSegs'] = [{'beat': 0, 'off': 0, 'dur': 30.5}]
    st = tail.state(p, 40.0)
    assert st['ok'] and st['cut'] and st['end'] == 30 and tail.hit_limit(p, 40.0) == pytest.approx(8 + (30.5 - 2.01 - 4), abs=0.02)


def test_make_mark_only_for_varying_songs():
    base = dict(drum_map=True, repick=True)
    tp = nlmf.TempoMap(120, PARTS).key()
    a, b = make_mark.text(**base), make_mark.text(**base, tp=tp)
    assert make_mark.text(**base, tp=None) == a and b.startswith(a) and '5 区分' in b and make_mark.changed(a, b) == '作り方が変わった'
    assert make_mark.changed(b, make_mark.text(**base, tp=tp)) is None and make_mark.changed(b, make_mark.text(**base, tp=tp[:-1]))
    assert 'テンポの変化' in make_mark.short(b) and make_mark.text(tp=tp) != make_mark.OLD
    assert make_mark.of_argv(['--drum-map', '--repick', '--no-dbl-scale'], tp=tp) == b


def test_js_map_has_the_same_rules():
    """画面の写し（app/static/js/tempomap.js）: 区分の頭ちょうどの拍は前の区分で秒に・画面の拍と秒は store.js の口だけ"""
    s = (ROOT / 'app/static/js/tempomap.js').read_text(encoding='utf-8')
    assert 'this._at(this.b, b, true)' in s and 'this._at(this.t, t, false)' in s
    for f in (ROOT / 'app/static/js').glob('*.js'):
        if f.name != 'tempomap.js':
            assert not re.search(r'60 / S\.D\.bpm|S\.D\.bpm / 60(?! : b)', f.read_text(encoding='utf-8')), f.name
