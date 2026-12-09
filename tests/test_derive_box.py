# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""手本の箱・ドラムの種類で両手（--melody-box・--drum-map）の難易度の展開（2026-11-28・automap/derive.py の小節の型の表・ドラムの入れ替えた組）:
基準の報告の表を読み書きする・派生は基準の小節の型を受け継ぐ（派生の段が低い小節は型の段で選ぶ）・小節の中は基準の振りを狙う・
両手の数は前の作り（入れ替える前の両手）にそろえる（同じ音楽の区間の偶奇は変えない）"""
from types import SimpleNamespace

import pytest

from automap import __main__ as cli
from automap import derive, flow, melody, nlmf, rhythm, theme

TEMPO = nlmf.TempoMap(120)
EASY = [(1, 0, 1), (1, 1, 0), (1, 0, 1), (1, 1, 0)]   # 縦の上下だけ（段 −2）
SIDE = [(1, 0, 2), (1, 1, 0), (1, 0, 1), (1, 1, 0)]   # 横がある（段 +3）


def _bgd(cycs):
    return {i: (300000 + i, {0: theme.mirror(c), 1: list(c)}, 'base') for i, c in enumerate(cycs)}


def test_bars_line_round_trip():
    """基準の小節の型の表（報告の終わりの節）を書いて読む: 型・変え方・箱か・選んだ行の段・小節の段・型の外にした打点・記号ごとの頭のテーマ"""
    bars = [0.0, 4.0, 8.0]
    raw = theme.Theme(list(SIDE), list(EASY), 1, 'place')
    rows = derive.bars_rows(_bgd([EASY, SIDE, EASY]), bars, box={1: (2, {4.0}, raw)}, levels={0: 0, 1: 0, 2: -1})
    md = '\n'.join(['# 報告', ''] + derive.bars_line(rows, {'A': theme.Theme(list(EASY), list(SIDE), 3, 'pair')}, 0))
    tab = derive.parse_bars(md)
    assert tab['tough'] == 0 and set(tab['rows']) == {0, 1, 2}
    assert tab['rows'][1] == {'b0': 4.0, 'c0': theme.mirror(SIDE), 'c1': SIDE, 'tfn': 'base', 'kind': 'box', 'lv': 2, 'lb': 0, 'skip': [4.0],
                              'raw': (SIDE, EASY)}   # 変え方の前の箱の型（同じ振りの形 B が読む）
    assert tab['rows'][0]['raw'] is None
    assert tab['rows'][0]['kind'] == 'lot' and tab['rows'][0]['lv'] is None and tab['rows'][2]['lb'] == -1
    assert tab['chosen']['A'] == (EASY, SIDE, 3, 'pair')
    assert derive.parse_bars('# 前の版の報告（表が無い）') is None
    assert derive.parse_bars(derive.BARS_LINE + '{"v": 99}') is None   # 形の版が違う


def test_inherit_bars_keeps_easy_difficulties_easy():
    """派生の段が基準の小節の段より低い小節は、型の段（箱＝選んだ行の段・くじ＝cycle_level）が派生の段以下の時だけ受け継ぐ。段を使わない・
    派生の段が基準以上なら全部。小節の頭が違う小節は受け継がない"""
    bars = [0.0, 4.0, 8.0, 12.0]
    rows = derive.bars_rows(_bgd([EASY, SIDE, EASY, EASY]), bars, box={2: (0, ())}, levels={i: 0 for i in range(4)})
    tab = derive.parse_bars('\n'.join(derive.bars_line(rows, {}, 0)))
    own = _bgd([SIDE, EASY, SIDE, SIDE])
    out, got, miss = derive.inherit_bars(tab, own, bars, lambda a, b: -2)
    assert set(got) == {0, 3} and miss == {1: 'tough', 2: 'tough'}   # 横の型（+3）・段 0 の箱の型は −2 の派生に入れない
    assert out[0][1][1] == EASY and out[1] is own[1] and out[0][0] == 300000
    out, got, miss = derive.inherit_bars(tab, own, bars, lambda a, b: 0)
    assert set(got) == {0, 1, 2, 3} and not miss
    out, got, miss = derive.inherit_bars(tab, own, bars, None)
    assert set(got) == {0, 1, 2, 3}
    out, got, miss = derive.inherit_bars(tab, own, [0.0, 4.5, 8.0, 12.0], None)
    assert miss == {1: 'bar'}


def test_inherit_chosen_and_merge_rows():
    tab = {'tough': 0, 'chosen': {'A': (EASY, EASY, 3, 'sym'), 'B': (SIDE, SIDE, 2, 'sym'), 'Z': (EASY, EASY, 1, 'sym')}}
    mine = {'A': theme.Theme(list(SIDE), list(SIDE), 9, 'sym'), 'B': theme.Theme(list(EASY), list(EASY), 9, 'sym')}
    out, n = derive.inherit_chosen(tab, mine)
    assert out['A'].a == EASY and out['B'].a == SIDE and 'Z' not in out and n == 2
    out, n = derive.inherit_chosen(tab, mine, tough=-2)   # 易しい派生は横の型を受け継がない
    assert out['A'].a == EASY and out['B'].a == EASY and n == 1
    now = {0: {'b0': 0.0, 'x': 'now'}, 1: {'b0': 4.0, 'x': 'now'}}
    prev = {0: {'b0': 0.0, 'x': 'prev'}, 1: {'b0': 4.0, 'x': 'prev'}}
    got = derive.merge_rows(now, prev, lambda i: i == 0)   # 作り直さなかった小節だけ前の版
    assert got[0]['x'] == 'prev' and got[1]['x'] == 'now'


def test_swing_targets_follow_the_base_swings():
    """受け継いだ小節の狙い: 手ごと・側ごと（振り下ろし・振り上げ）に、基準のその小節の一番近い振り（無ければ受け継いだ型のその側の振り）"""
    at = {0.0: {1: (1, 0, 1)}, 1.0: {1: (2, 2, 0)}, 2.0: {1: (2, 0, 6), 0: (1, 0, 1)}, 3.0: {1: (1, 1, 5)}, 4.0: {1: (3, 0, 1)}}
    dv = {'at': at}
    bars = [0.0, 4.0]
    cyc = {0: [(0, 0, 1), (0, 1, 0)], 1: [(3, 0, 1), (3, 1, 0)]}
    t = cli._swing_targets(dv, 2.5, bars, 0, cyc)
    assert t[1] == [(2, 0, 6), (1, 1, 5)]   # 右手: 振り下ろしは拍 2・振り上げは拍 3（どちらも一番近い）
    assert t[0] == [(1, 0, 1), (0, 1, 0)]   # 左手: 振り下ろしは基準の拍 2・振り上げは小節の前後にも無い＝型の振り上げ
    assert [flow.parity_of(1, s[2]) for s in t[1]] == [flow.F, flow.B]


def _h(b, hands=1, s=0.5):
    return rhythm.Hit(float(b), hands, 0, 0, 'kick', s)


def test_drum_line_round_trip_and_undo():
    """基準の入れ替えた組を報告に書いて読む・入れ替える前の両手に戻す（組の拍がそろって合う時だけ）"""
    rep = {'kind': 'snare', 'moves': [([0.0], [1.0]), ([4.0, 8.0], [5.0, 9.0]), ([12.0], [13.0])]}
    mv = derive.parse_drum('\n'.join(['- x', derive.drum_line(rep)]))
    assert mv == [([0.0], [1.0]), ([4.0, 8.0], [5.0, 9.0]), ([12.0], [13.0])]
    assert derive.parse_drum('- 前の版') is None and derive.drum_line({'kind': None}) == ''
    hs = [_h(0), _h(1, 2), _h(4), _h(5, 2), _h(8), _h(9, 2), _h(12), _h(13)]   # 拍 13 は片手（NLM で直した等）＝その組は戻さない
    assert derive.drum_undo(hs, mv) == 2
    assert [h.beat for h in hs if h.hands == 2] == [0.0, 4.0, 8.0]


def test_fit_doubles_matches_the_count_and_keeps_group_parity():
    """両手の数をそろえる: 多ければ弱い両手から片手に（組の回の中は変えない・回と回の間は 2 つずつ＝片手の数の偶奇はそのまま・1 つだけ残れば
    同じ間の弱い片手を 1 つ抜く）・少なければ（下の難易度）基準で両手だった拍から強い順に"""
    hs = [_h(b, 2 if b % 4 == 0 else 1, 0.9 if b % 4 == 0 else 0.2 + 0.01 * b) for b in range(0, 40)]
    groups = [{'name': 'g', 'bars': 1, 'occ': [(0.0, 4.0), (20.0, 24.0)], 'kinds': ['model', 'same']}]
    acc = {}
    singles = lambda xs, a, b: sum(1 for h in xs if a <= h.beat < b and h.hands == 1) % 2
    before = [singles(hs, 4, 20)]
    out, n = derive.fit_doubles([h for h in hs], 7, hs, groups, acc, TEMPO, True)   # 両手 10 → 7（回の中の 0・20 は変えない）
    assert sum(h.hands == 2 for h in out) == 7 and n == 3
    assert all(h.hands == 2 for h in out if h.beat in (0.0, 20.0))
    assert [singles(out, 4, 20)] == before   # 回と回の間の偶奇はそのまま
    # 少ない時（下の難易度）: 基準で両手だった片手から
    pre = [_h(b, 2 if b % 2 == 0 else 1) for b in range(0, 12)]
    cur = [_h(b, 2 if b % 4 == 0 else 1, 0.5 + 0.01 * b) for b in range(0, 12)]
    out, n = derive.fit_doubles(cur, 5, pre, [], acc, TEMPO, True)
    got = sorted(h.beat for h in out if h.hands == 2)
    assert len(got) == 5 and all(b % 2 == 0 for b in got)
    assert derive.fit_doubles(cur, None, pre, [], acc, TEMPO, True)[1] == 0


def test_thin_takes_the_double_target():
    """間引く派生の両手を片手にする数の目安（want_dbl＝前の作りの数）"""
    hs = [_h(b * 0.5, 2 if b % 8 == 0 else 1, 0.9 if b % 8 == 0 else 0.3) for b in range(8, 256)]
    bars = [float(b) for b in range(0, 128, 4)]
    out, info = derive.thin(hs, 0.8, bars, 128.0, TEMPO, {}, 'ExpertPlus', 'Hard', want_dbl=10)
    assert sum(h.hands == 2 for h in out) == 10
    out0, _ = derive.thin(hs, 0.8, bars, 128.0, TEMPO, {}, 'ExpertPlus', 'Hard')
    assert sum(h.hands == 2 for h in out0) != 10


def test_reports_without_the_tables_fall_back():
    """表の行が無い報告（この印より前の版の基準）: 派生は自分で引いた型のまま（報告に 1 行）・両手は前の決め方"""
    assert '基準の報告に小節の型の表が無い' in derive.inherit_text(None, {}, {}, 0)
    assert cli._drum_derive_line({'dbonus': {1.0: 1.0}}).startswith('- ドラムの種類で両手の派生: 基準の報告に入れ替えた組が無い')
    assert cli._drum_derive_line({}) == ''
