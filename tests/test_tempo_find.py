# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""テンポの揺れの推定（automap/tempo_find.py・2026-12-28）: 作り物の曲で、テンポの変わらない曲には付けない（無音追加だけが少し違う・途中で拍の
表と裏が入れ替わるだけの曲も）・揺れる曲は拍に合う目盛りを出す・先に見る手がかり（hint）・クリックの音の時刻・控えの鍵"""
import json

import numpy as np
import pytest
import soundfile as sf

from automap import nlmf, repick
from automap import tempo_find as TF

SR = 22050


def _song(d, times, seed=3, swap=None):
    """拍の時刻 times（元の音源の秒）に、ドラム（拍の頭のキック・裏のハイハット）・ベース・伴奏・歌の鳴る作り物。swap＝この拍から後ろは
    キックが裏に入る（拍の間は変わらない）"""
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    n = int((times[-1] + 1) * SR)
    t = np.arange(n) / SR
    y = {k: np.zeros(n) for k in ('drums', 'bass', 'other', 'vocals')}

    def put(k, at, x):
        a = int(at * SR)
        if 0 <= a < n:
            x = x[:n - a]
            y[k][a:a + len(x)] += x
    m = np.arange(2200) / SR
    kick = np.sin(2 * np.pi * 60 * m) * np.exp(-m / 0.03) + 0.3 * rng.normal(size=len(m)) * np.exp(-m / 0.004)
    hat = 0.25 * rng.normal(size=700) * np.exp(-np.arange(700) / 150)
    for i in range(len(times) - 1):
        a, b = times[i], times[i + 1]
        on, off = (a, (a + b) / 2) if swap is None or i < swap else ((a + b) / 2, a)
        put('drums', on, kick)
        put('drums', off, hat)
        k = int((b - a) * SR)
        env = np.exp(-np.arange(k) / k * 3)
        put('bass', on, 0.4 * np.sin(2 * np.pi * (55 if i // 4 % 2 else 65) * t[:k]) * env)
        put('other', a, 0.2 * np.sin(2 * np.pi * (262 if i // 4 % 2 else 294) * t[:k]) * env)
        put('vocals', a, 0.2 * np.sin(2 * np.pi * 440 * t[:k]) * env)
    for k, v in y.items():
        sf.write(d / f'{k}.flac', np.stack([v, v], axis=1).astype(np.float32) * 0.8, SR)
    return d, n / SR


def _drift(n=170, bpm=120.0):
    """ゆっくり揺れる拍の時刻（±4%）"""
    v = bpm * (1 + 0.04 * np.sin(np.arange(n) / 22))
    return 0.15 + np.r_[0, np.cumsum(60 / v)]


@pytest.fixture(scope='module')
def drifting(tmp_path_factory):
    ts = _drift()
    return *_song(tmp_path_factory.mktemp('tempo') / '揺れ', ts), ts


def test_steady_songs_get_nothing(tmp_path):
    steady = 0.15 + np.arange(150) * 0.5
    a, _ = _song(tmp_path / 'a', steady)
    r = TF.find(a, 120, 0.35)
    assert (r['verdict'], r['parts'], r['bpm'], r['lead_ms']) == ('none', [], 120.0, 350)
    assert TF.find(a, 120, 0.35 + 0.03)['verdict'] == 'none'   # 無音追加が 30ms 違うだけ
    b, _ = _song(tmp_path / 'b', steady, swap=80)   # 途中から拍の表と裏が入れ替わる（1 つの BPM のままで半拍の目盛りに乗っている）
    assert TF.find(b, 120, 0.35)['verdict'] == 'none'


def test_drifting_song_gets_a_fitting_map(drifting):
    d, dur, ts = drifting
    said = []
    r = TF.find(d, 120, 0.35, said.append)
    assert r['verdict'] == 'parts' and said and r['parts'][0][0] == 0 and abs(r['bpm'] - 120) < 4 and 0 <= r['lead_ms'] < 2600
    g = TF.tmap_beats(nlmf.tempo_key(r['bpm'], r['parts']), r['lead_ms'] / 1000, dur)
    near = lambda g: np.array([g[np.abs(g - t).argmin()] - t for t in ts[2:-3]])   # noqa: E731
    off = near(g) + TF.LEAD_BIAS - 0.01   # 作り物の打点の強さの山は 10ms ほどしか遅れない（本物の曲は LEAD_BIAS）
    assert np.median(np.abs(off)) < 0.012 and np.percentile(np.abs(off), 90) < 0.03
    assert np.median(np.abs(near(TF.tmap_beats(nlmf.TempoMap(120), 0.35, dur)))) > 0.05
    assert r['off_ms'] >= 100 and r['range'][0] < 118 < 122 < r['range'][1] and all(len(o) == 2 for o in r['off'])
    json.dumps(r)


def test_hint_separates_steady_and_drifting(drifting, tmp_path):
    d, dur, ts = drifting
    env = lambda p: repick.strength(TF.load_stems(p)['drums'])   # noqa: E731  （曲の解析の打点の強さの代わり・無音追加は作り物の打点の遅れに合わせる）
    e = env(d)
    fps = len(e) / dur
    assert TF.hint(e, 120, 370, fps) > TF.HINT_MIN * 1.5
    a, da = _song(tmp_path / 'a', 0.15 + np.arange(150) * 0.5)
    e = env(a)
    assert TF.hint(e, 120, 370, len(e) / da) < TF.HINT_MIN / 2
    assert TF.hint(np.zeros(5000), 120, 0) == 0.0


def test_music_and_beat_times(drifting, tmp_path):
    """聞き比べの音: 曲だけ（クリックは画面が鳴らす）と、拍の番号の順の拍の時刻（4 の倍数が小節の頭・曲より前の拍も抜かない）"""
    d, dur, _ = drifting
    TF.write_music(tmp_path / 'c.flac', d)
    y, sr = sf.read(tmp_path / 'c.flac')
    dry = sum(sf.read(d / f'{k}.flac')[0] for k in ('drums', 'bass', 'other', 'vocals')) * 0.8
    assert sr == SR and y.shape == dry.shape and not list(tmp_path.glob('*.tmp'))
    assert np.abs(y - dry * min(1.0, 0.99 / np.abs(dry).max())).max() < 1e-3
    tm, lead = nlmf.tempo_key(120, [[0, 100], [20, 131]]), 400
    b = TF.beat_times(tm, lead, dur)
    assert b[0] == -0.4 and b[-1] < dur and all(x < y for x, y in zip(b, b[1:]))
    assert all(abs(b[i] - (tm.sec(i) - lead / 1000)) < 1e-4 for i in (4, 5, 21, 60))


def test_offsets_stay_inside_the_song(tmp_path):
    """最後の区切りの時刻は曲の終わりまでの中央（前は 1:22 の曲で「1:24 ごろ」と出た）。ほかの点と、ずれの値は前のまま"""
    old, new = np.arange(0, 90, 0.5), np.arange(0, 90, 0.5) + 0.02
    got = TF.offsets(old, new, 82.0)
    assert [s for s, _ in got] == [a + 4.0 for a in range(0, 80, 8)] + [81.0] and {ms for _, ms in got} == {-20}
    assert [s for s, _ in TF.offsets(old, new, 80.0)][-1] == 76.0 and [s for s, _ in TF.offsets(old, new, 87.0)][-1] == 83.5
    # 前の控え（VER はそのまま）: 読む時に最後の点だけ直す・推定はやり直さない・直した物をもう一度読んでも同じ
    for k in ('vocals', 'drums', 'bass', 'other'):
        sf.write(tmp_path / f'{k}.flac', np.zeros(8000 * 82, np.float32), 8000)
    from automap import rhythm
    d = {'verdict': 'parts', 'off': [[4.0, 10], [76.0, 30], [84.0, -178]], 'off_ms': 178,
         'key': {'ver': TF.VER, 'bpm': 120.0, 'lead_ms': 0, 'src': rhythm.stems_src(tmp_path)}}
    (tmp_path / TF.FILE).write_text(json.dumps(d), encoding='utf-8')
    r = TF.read(tmp_path, 120, 0)
    assert r == dict(d, off=[[4.0, 10], [76.0, 30], [81.0, -178]])
    (tmp_path / TF.FILE).write_text(json.dumps(r), encoding='utf-8')
    assert TF.read(tmp_path, 120, 0) == r


def test_cache_key(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(TF, 'find', lambda s, b, l, say: calls.append((b, l)) or {'verdict': 'none', 'bpm': b, 'parts': [], 'lead_ms': 350, 'scores': [0, 0]})
    for k in ('vocals', 'drums', 'bass', 'other'):
        (tmp_path / f'{k}.flac').write_bytes(b'x' * 10)
    assert TF.read(tmp_path, 120, 350) is None
    a = TF.run(tmp_path, 120, 350)
    assert TF.run(tmp_path, 120.0, 350) == json.loads(json.dumps(a)) and calls == [(120, 0.35)]
    assert TF.read(tmp_path, 121, 350) is None and TF.read(tmp_path, 120, 340) is None
    (tmp_path / 'drums.flac').write_bytes(b'x' * 11)   # 分け直した
    assert TF.read(tmp_path, 120, 350) is None
    (tmp_path / TF.FILE).write_text('{', encoding='utf-8')
    assert TF.read(tmp_path, 120, 350) is None
