# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""人の譜面のテンポの区分（tools/library_build/map_tempo.py）と、手本の全部の所の表の BPM が途中で変わる譜面の道（melody_full.tempo_of・grid_ons・
grid_swings・grid_notes）"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools' / 'library_build'))
import map_tempo as TP  # noqa: E402


def test_events_of_formats():
    """形式ごとの BPM の変化: v3 の bpmEvents・v2 の _type 100（ゲームが読む＝その所の BPM の拍）・v2 のエディタの区分（ゲームは読まない）"""
    assert TP.events_of({'version': '3.2.0', 'colorNotes': [], 'bpmEvents': [{'b': 0, 'm': 120}, {'b': 8, 'm': 180}]}) == ('local', [(0.0, 120.0), (8.0, 180.0)])
    assert TP.events_of({'_version': '2.6.0', '_notes': [], '_events': [{'_time': 4, '_type': 100, '_floatValue': 150}, {'_time': 1, '_type': 1}]}) == ('local', [(4.0, 150.0)])
    assert TP.events_of({'_notes': [], '_customData': {'_BPMChanges': [{'_time': 16, '_BPM': 60}]}}) == ('editor', [(16.0, 60.0)])
    assert TP.events_of({'_notes': [], '_BPMChanges': [{'_time': 16, '_bpm': 60}]}) == ('editor', [(16.0, 60.0)])
    assert TP.events_of({'_notes': [], '_events': []}) == ('none', [])
    # type 100 があればエディタの区分は見ない（ゲームと同じ）
    assert TP.events_of({'_notes': [], '_events': [{'_time': 2, '_type': 100, '_floatValue': 90}], '_customData': {'_BPMChanges': [{'_time': 16, '_BPM': 60}]}})[0] == 'local'


def test_make_kinds():
    """区分の種類: 同じ BPM の変化しか無い＝const・どれも簡単な比＝grid（目盛り合わせ）・それ以外＝change（拍を飛ばす BPM 100000 も）"""
    assert TP.make(120, 'local', [(0, 120)])['kind'] == 'const'
    assert TP.make(120, 'local', [(0, 120), (16, 120.0)])['segs'] == [[0.0, 0.0, 0.0, 120.0]]
    assert TP.make(120, 'local', [(8, 240), (16, 120)])['kind'] == 'grid'
    assert TP.make(120, 'local', [(8, 180)])['kind'] == 'grid'      # 3/2
    assert TP.make(120, 'local', [(8, 133)])['kind'] == 'change'
    sk = TP.make(106, 'local', [(0, 106), (5.31127, 100000), (6, 106)])
    assert sk['kind'] == 'change' and len(sk['segs']) == 3
    assert TP.make(130, 'local', [(0, 128)])['kind'] == 'change'   # 拍 0 から Info.dat と違う BPM（秒の出し方が違う）
    assert TP.make(120, 'editor', [(0, 120)])['kind'] == 'const'


def test_tempo_local_and_editor():
    """秒 ↔ 型の拍の変換: local はファイルの拍＝型の拍（区分ごとに秒へ）・editor はファイルの拍が Info.dat の BPM の拍（秒はそのまま）"""
    tm = TP.Tempo(TP.make(120, 'local', [(8, 240)]))
    assert tm.grid_to_sec(8) == pytest.approx(4.0)
    assert tm.grid_to_sec(12) == pytest.approx(5.0)          # 240 BPM の 4 拍＝1 秒
    assert tm.sec_to_grid(5.0) == pytest.approx(12.0)
    assert tm.file_to_grid(12) == pytest.approx(12.0) and tm.file_to_sec(12) == pytest.approx(5.0)
    assert tm.bpm_at(7.9) == 120 and tm.bpm_at(8.0) == 240
    assert tm.crosses(6, 9) and not tm.crosses(8, 12) and not tm.crosses(4, 7.99) and tm.crosses(4, 8)
    ed = TP.Tempo(TP.make(120, 'editor', [(8, 240)]))          # エディタの区分: ファイルの拍 12＝6 秒（Info.dat の 120 BPM）
    assert ed.file_to_sec(12) == pytest.approx(6.0)
    assert ed.file_to_grid(12) == pytest.approx(16.0)        # 型の拍: 8 + 4 拍 ×240/120
    assert ed.grid_to_sec(16) == pytest.approx(6.0) and ed.sec_to_grid(6.0) == pytest.approx(16.0)
    sk = TP.Tempo(TP.make(106, 'local', [(0, 106), (5.31127, 100000), (6, 106)]))
    assert sk.grid_to_sec(6) == pytest.approx(5.31127 * 60 / 106, abs=1e-3)   # 拍を飛ばす: 0.69 拍がほぼ 0 秒


def test_editor_time_and_pick():
    """エディタの区分の _time の読み方（global＝Info.dat の BPM の拍・local＝エディタの目盛りの拍）と、続く打点の間が目盛りに乗る方を選ぶ"""
    g = TP.Tempo(TP.make(120, 'editor', [(8, 240)], 'global'))
    lo = TP.Tempo(TP.make(120, 'editor', [(8, 240)], 'local'))
    assert g.file_to_grid(10) == pytest.approx(12.0)    # 8 + 2 拍 ×2
    assert lo.file_to_grid(10) == pytest.approx(12.0)   # 区分の頭が同じ（拍 8 まで同じ BPM）＝同じ
    lo2 = TP.Tempo(TP.make(120, 'editor', [(4, 60), (8, 120)], 'local'))   # エディタの目盛りの拍 4〜8 が 60 BPM（4 秒）
    assert lo2.grid_to_sec(8) == pytest.approx(6.0) and lo2.file_to_grid(12) == pytest.approx(8.0)   # ファイルの拍 12＝6 秒
    # ノーツ: エディタの目盛り（区分の後は 108 BPM）で 1/4 拍ごと＝ファイルの拍（120 BPM）では 0.278 拍ごと（目盛りに乗らない）
    fb = [8 + k * 0.25 * 120 / 108 for k in range(40)]
    t, r = TP.pick_editor(120, [(8, 108)], [7.0, 7.5] + fb)
    assert r == pytest.approx(1.0) and t['kind'] == 'change' and t['editor_time'] == 'global'
    assert TP.gap_grid(fb) < 0.2
    t, r = TP.pick_editor(120, [(8, 241.3)], [8 + k * 0.25 for k in range(40)])   # ファイルの拍のまま目盛りに乗る＝区分を見ない
    assert t['kind'] == 'const'
    assert TP.gap_grid([0.37, 0.62, 0.87, 1.37]) == pytest.approx(1.0)   # 全体が目盛りからずれていても間で見る
    assert TP.gap_grid([0, 0.49, 1.0]) == 0.0


def test_read_file(tmp_path):
    (tmp_path / 'ExpertPlus.dat').write_text(json.dumps({'version': '3.3.0', 'colorNotes': [], 'bpmEvents': [{'b': 0, 'm': 180.002}]}), encoding='utf-8')
    t = TP.read(tmp_path, 'expertplus.dat', 180.0)
    assert t['kind'] == 'change' and t['segs'][0][3] == 180.002


def test_tempo_of_and_swings():
    import melody_full as MF
    assert MF.tempo_of({}, 'Expert') is None
    assert MF.tempo_of({'tempo': {'ExpertPlus': TP.make(120, 'local', [(8, 240)])}}, 'Expert') == '?'
    assert MF.tempo_of({'tempo': {'Expert': TP.make(120, 'none', [])}}, 'Expert') is None
    tm = MF.tempo_of({'tempo': {'Expert': TP.make(120, 'editor', [(8, 240)])}}, 'Expert')
    cnt, sw = MF.grid_swings(({}, {1: [(8.0, (1, 0, 1)), (10.0, (1, 0, 0))], 0: [(10.0, (2, 0, 1))]}), tm)
    assert [b for b, _ in sw[1]] == pytest.approx([8.0, 12.0]) and cnt == {8.0: 1, 12.0: 2}
    notes = MF.grid_notes([{'beat': 10.0, 'midi': 60, 'length': 1.0, 's': 1}], 120, tm)   # 5 秒・0.5 秒の長さ
    assert notes[0]['beat'] == pytest.approx(12.0) and notes[0]['length'] == pytest.approx(2.0)


def test_grid_ons_rebias(tmp_path):
    """onsets.json（Info.dat の BPM のまま・その目盛りでずれを差し引いた raw）→ 区分で直した型の拍の目盛りに寄る。拍を飛ばす区分のある譜面で、
    Info.dat の BPM の目盛りへのずれ（drum_bias）を戻さないと型の目盛りから外れる"""
    import melody_full as MF
    base = 120.0
    tm = TP.Tempo(TP.make(base, 'local', [(0, base), (3.8, 100000), (4, base)]))   # 拍 3.8 から 4 を飛ばす＝拍 4 以降は 0.1 秒早い
    lag = 0.012   # 打点の見つかる遅れ（秒）
    true = [tm.grid_to_sec(g) + lag for g in (4.0, 5.0, 6.0, 7.0, 8.0, 9.0)]
    # 前の作り（rhythm.analyze を Info.dat の BPM のまま）: raw＝秒×BPM/60 − ずれ（目盛りの 1/2 拍に対する中央値・±1/8 拍まで）
    import numpy as np
    from automap import rhythm
    b = [t * base / 60 for t in true]
    bias = rhythm._bias(b, 2)
    ons = {'kick': [{'beat': round(x - bias), 'raw': x - bias, 'kind': 'kick', 's': 0.9} for x in b],
           'vocal': [{'beat': round(x - bias), 'raw': x - bias, 'kind': 'vocal', 's': 0.9, 'midi': 60, 'length': 0.5, 'weak': False} for x in b]}
    p = tmp_path / 'onsets.json'
    p.write_text(json.dumps({'key': {'ver': 6, 'bpm': base, 'lead_ms': 0}, 'info': {'drum_bias_ms': bias * 60 / base * 1000, 'vocal_bias_ms': 0.0, 'bass_bias_ms': 0},
                             'onsets': ons}), encoding='utf-8')
    go = MF.grid_ons(tmp_path, base, tm)
    assert [o['beat'] for o in go['kick']] == pytest.approx([4, 5, 6, 7, 8, 9])
    assert [o['beat'] for o in go['vocal']] == pytest.approx([4, 5, 6, 7, 8, 9])
    assert go['vocal'][0]['length'] == pytest.approx(0.5)
    from automap import audio
    old = [audio.snap(x - bias, (4, 3))[0] for x in b]   # 前の作りの寄せた拍（Info.dat の BPM の目盛り）
    assert not np.allclose(old, [4, 5, 6, 7, 8, 9])
