# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""打点の選び直し（automap/repick.py・compose --repick）。音も譜面も作り物だけ:
- 歌の音符の直し・根拠の点数・境の倍（K）で足し引き・くり返しの回どうし・両手・同じ手の最短の間の決まり
- compose を通して: 切れば前と同じ（引数なし）・ノーツと両手の数は選び直す前と同じくらい・利用者の指示の区間は前の選び方のまま・
  変えた所だけ・区間だけ・「ここから」・NLM で直した所・展開"""
import json

import numpy as np
import pytest

from automap import flow, make_mark, nlmf, repick, rhythm
from test_compose_regen import EMPTY, EP, NAME, _copy, _no_rating, _notes, _run, _table, song  # noqa: F401

A, B = 1 / 3, 2 / 3
RP = '--repick'


# ---- 歌の音符 ----

def note(t0, t1, **k):
    return dict({'t0': t0, 't1': t1, 'midi': 60.0, 'cont': False, 'dip': 9.0, 's': 0.8}, **k)


def test_voice_fix_merges_moves_and_adds():
    beat = lambda t: t * 2  # noqa: E731
    ns = [note(1.0, 1.2), note(1.25, 1.4, cont=True, dip=2.0), note(1.5, 1.7), note(2.25, 2.4)]
    out, n = repick.voice_fix(ns, [(0.98, 1.0)], beat)   # 立ち上がりの無い 1.25（拍の途中）だけまとめる
    assert [x['t0'] for x in out] == [1.0, 1.5, 2.25] and out[0]['t1'] == 1.4 and n['merged'] == 1 and ns[0]['t1'] == 1.2
    out, n = repick.voice_fix([note(1.1, 1.4, cont=True, dip=2.0)], [(1.0, 1.0)], beat)
    assert out[0]['t0'] == pytest.approx(1.03) and n['moved'] == 1 and out[0]['cont'] is True
    ns, pk = [note(1.0, 1.2), note(3.0, 3.2)], [(1.0, 1.0), (2.0, 1.5), (2.5, 1.0), (3.0, 1.0)]
    out, n = repick.voice_fix(ns, pk, beat, lambda t: True)
    assert [x['t0'] for x in out] == [1.0, 2.01, 3.0] and n['added'] == 1   # 弱い立ち上がり（2.5）は足さない
    assert repick.voice_fix(ns, pk, beat, lambda t: False)[1]['added'] == 0


# ---- 点数と境 ----

def ev(sec=lambda b: b * 0.5, **peaks):
    """拍 → 値 で書いた根拠（1 拍 0.5 秒）"""
    return repick.Evidence({k: [(sec(b), v) for b, v in (peaks.get(k) or {}).items()] for k in 'dbov'}, sec)


def picks(base, e, k=1.0, offs=repick.QUARTERS, sec=lambda b: b * 0.8, **kw):
    return repick.pick(repick.scores(base, e, 0, 8, offs, sec, **kw), base, k)


def test_pick_heads_and_offbeats_of_a_swung_song():
    third = lambda base, e, **k: picks(base, e, offs=repick.THIRDS, **k)  # noqa: E731
    assert third({1: 1}, ev(d={3: 1.2, 5: 1.2}, b={3: 1.0})) == {1.0, 3.0}   # 5 はドラムだけ＝足さない・元からある 1 は残す
    got = third({1.75: 1, 3.75: 1, 7: 2}, ev(v={1 + B: 1.1, 2 + B: 1.1, 3 + B: 0.5, 6 + B: 1.7}))
    assert 1 + B in got and 3 + B not in got and 2 + B not in got   # 根拠のある裏は残す・無い裏は外す・足すのはもっと強い時だけ
    assert 6 + B not in got                                        # 両手同時の直前
    e = ev(v={2 + B: 1.3})
    assert 2 + B not in third({}, e) and 2 + B in third({}, e, lifted=lambda b: True)   # 盛り上がる所は緩める


def test_pick_offbeats_on_the_quarter_grid():
    e = ev(v={1.5: 1.1, 2.5: 1.1, 3.5: 0.5, 4.75: 1.1, 6.5: 1.1}, d={5: 2.0}, b={5: 1.0})
    got = picks({1.5: 1, 3.5: 1, 4.75: 1, 5: 1, 6.5: 1, 7: 2}, e)
    assert {1.5, 5.0, 6.5, 7.0} <= got and not got & {2.5, 3.5, 4.75}   # 4.75 は強い拍（5）の直前・6.5 は両手の 1/2 拍前＝よい
    fast = lambda b: b * 60 / 176  # noqa: E731
    e = ev(fast, v={2.25: 3.0, 3.75: 1.2, 5.75: 1.8})
    assert picks({2: 1, 4: 1, 6: 1}, e, sec=fast) == {2.0, 4.0, 5.75, 6.0}   # 速い曲: 頭のすぐ後・弱い直前は詰まるので打たない
    assert 2.25 in picks({4: 1, 6: 1}, e, sec=fast)                          # すぐ前の頭に打たない時は詰まらない


def test_lower_threshold_adds_in_order_of_evidence():
    e = ev(v={1.5: 1.5}, d={2.5: 1.2, 3.5: 0.8}, o={4.5: 1.0}, b={})
    n = [len(picks({}, e, k)) for k in (1.2, 0.93, 0.6, 0.4, 0.3)]
    assert n == sorted(n) and n[0] == 0 and n[-1] == 4   # 境を下げるほど、歌 → ドラムだけ → 楽器だけの順に増える
    assert 1.5 in picks({}, e, 0.93) and 2.5 not in picks({}, e, 0.93)
    base = {float(b): 1 for b in range(8)}
    e = ev(d={b: 0.2 * b for b in range(8)}, o={b: 5.0 for b in range(8)})
    left = picks(base, e, repick.BASE_HEAD + 0.9, bars=[0, 4])   # 減らす時は、弱い拍の頭から（小節の頭は最後）
    assert left == {0.0, 4.0, 5.0, 6.0, 7.0}


def test_fit_finds_the_wanted_number():
    chain = lambda k: {i: 1 for i in range(100) if (i + 1) / 100 >= k * 0.5}  # noqa: E731
    k, h = repick._fit(chain, len, 80, chain(1.0))
    assert abs(len(h) - 80) <= 2 and k < 1
    k, h = repick._fit(chain, len, 20, chain(1.0))
    assert abs(len(h) - 20) <= 2 and k > 1


# ---- くり返しの回どうし・両手 ----

FAM = [[(0.0, 4.0), (8.0, 12.0)]]


def test_settle_trim_and_even():
    sec = lambda b: b * 0.4  # noqa: E731
    out = repick.settle({1: 2, 3: 2}, {1.0, 1 + A, 3.0, 3 + A}, ev(sec, v={1 + A: 1.2, 3 + A: 3.5}), sec, 0.21)
    assert out == {1.0: 2, 3.0: 1, 3 + A: 1}   # 弱い裏は外して両手を残す・とても強い裏は残して両手を片手に
    assert repick.settle({1: 1, 1.5: 2}, {1.0, 1.5}, ev(sec), sec, 0.15, off_both=True) == {1.0: 1, 1.5: 2}   # 普通の曲は裏の両手も
    fast = lambda b: b * 60 / 176  # noqa: E731
    e = ev(fast, d={4: 5, 30: 5, 32: 5}, o={20: 5.0}, v={7 + B: 1.8, 9 + B: 1.2})
    got = repick.trim({4.0, 4 + A, 8.0, 7 + B, 9 + B, 10.0, 20.0, 30.0, 32.0}, e, 1.0, fast)
    assert got == {4.0, 7 + B, 8.0, 10.0, 20.0}   # 頭のすぐ後・弱い直前・曲の後のドラムだけの音を外す
    half = lambda b: b * 0.5  # noqa: E731
    h = {1 + B: 1, 3.0: 1, 9.0: 1, 12.0: 1}
    repick.even(h, FAM, ev(v={1 + B: 2.0}), half, 0.21)
    assert sorted(h) == [1.0, 3.0, 9.0, 11.0, 12.0]   # 写しの回に音の無い裏は両方から外す・拍の頭は両方に
    h = {1 + B: 1, 12.0: 1}
    repick.even(h, FAM, ev(v={1 + B: 2.0, 9 + B: 0.8}), half, 0.21)
    assert sorted(h) == pytest.approx([1 + B, 9 + B, 12.0])


def test_agree_and_hands():
    sec = lambda b: b * 0.5  # noqa: E731
    got = repick.agree({1 + B, 2.0, 3.0}, ev(v={1 + B: 1.2, 9 + B: 1.0}, d={2: 2.0, 3: 2.0, 10: 1.0}), FAM)
    assert sorted(got) == pytest.approx([1 + B, 2.0, 3.0, 9 + B, 10.0])
    assert repick.agree({1 + B}, ev(v={1 + B: 1.2}), FAM) == set()   # 片方の回にしか根拠の無い弱い裏は外す
    assert repick.twins([1.0], [[(0.0, 4.0), (8.0, 12.0)], [(8.0, 10.0), (10.0, 12.0)]]) == [[1.0, 3.0, 9.0, 11.0]]
    h = {1.0: 2, 9.0: 1}
    repick.agree_hands(h, FAM, sec, 0.21)
    assert h == {1.0: 2, 9.0: 2}
    h = {1.0: 2, 9.0: 1, 5.0: 2}
    repick.agree_hands(h, FAM, sec, 0.21, most=2)   # 両手がもう多い時は片手にそろえる
    assert h == {1.0: 1, 9.0: 1, 5.0: 2}
    e = ev(d={1: 1, 5: 2, 3: 3}, o={3: 2})
    h = {1.0: 1, 3.0: 1, 5.0: 1, 7.0: 2}
    repick.refill(h, [1, 5], e, sec, 0.21)
    assert h == {1.0: 1, 3.0: 1, 5.0: 2, 7.0: 2}
    h = {3.0: 1, 5.0: 1, 7.0: 2}
    repick.refill(h, [1, 9], e, sec, 0.21, more=True)   # 前の両手の所に打てない時は、ほかの強い拍の頭
    assert h == {3.0: 2, 5.0: 1, 7.0: 2}
    h = {1.0: 1, 5.0: 1, 7.0: 2}
    repick.refill(h, [1, 5], e, sec, 0.21, [[(4.0, 6.0)]])   # 写す回の中は触らない
    assert h == {1.0: 2, 5.0: 1, 7.0: 2}
    h = {1.0: 2, 3.0: 2, 5.0: 2, 9.0: 2}
    repick.fewer(h, [3.0, 5.0], e, FAM)   # 前に両手でなかった組（1・9）から片手に
    assert h == {1.0: 1, 3.0: 2, 5.0: 2, 9.0: 1}


# ---- 同じ手の間 ----

def test_hand_gap():
    g = repick.hand_gap
    assert g(120) == 0.21 and g(151) == pytest.approx(0.96 * 30 / 151) and g(210) == 0.15   # 速い曲は半拍の連打を許す・下限
    assert g(175, -1) == 0.21 and g(175, 2) == 0.15 and g(175, 0, third=True) == 0.21



def test_hand_gap_fine_grid_follows_the_bpm():
    g = repick.hand_gap
    for bpm in (71, 80, 92, 97, 100):   # 1/4 拍が 0.15 秒以上: 足した所だけ 1/4 拍ちょうどまで
        assert g(bpm) == repick.GAP > 15 / bpm - 0.002 and repick.GAP_MIN <= g(bpm, fine=True) <= 15 / bpm + 1e-9
    for bpm in (101, 120, 143, 175, 200, 210):   # 1/4 拍が下限より短い: 増やしても変わらない（半拍の決まりのまま）
        assert g(bpm, fine=True) == g(bpm)
    assert g(60) == g(60, fine=True) == repick.GAP < 15 / 60   # 遅い曲は 1/4 拍でも基準の間より長い
    assert g(92, -1, fine=True) == repick.GAP and g(92, 2) == g(92, 2, fine=True) == repick.GAP_MIN   # 振りにくさの段が勝つ
    assert repick.GAP_MIN <= g(130, third=True, fine=True) < 20 / 130 and g(156, third=True, fine=True) == repick.GAP   # ハネた曲は 1/3 拍



def test_low_gap_follows_the_asked_density():
    lo = repick.low_gap
    assert [lo(n) for n in (3, 5.8, 6.5)] == [repick.GAP_MIN] * 3 and lo(11) == lo(16) == repick.LOW_END
    assert lo(7.7) == pytest.approx(0.1367, abs=1e-4) and lo(9.5) == pytest.approx(0.1167, abs=1e-4)
    g = repick.hand_gap
    assert g(210, low=0.15) == 0.15 and g(210, low=0.12) == pytest.approx(0.96 * 30 / 210)   # 速い曲の半拍（0.143 秒）
    assert g(129, fine=True, low=0.12) == repick.GAP and g(129, fine=True, low=0.11) == pytest.approx(0.96 * 15 / 129)   # 1/4 拍（0.116 秒）
    assert g(175, fine=True, low=0.10) == g(175)              # 1/4 拍 0.086 秒は底より短い
    assert g(129, 2, low=0.10) == repick.GAP_MIN > g(129, 2, fine=True, low=0.10)   # 段 +2 でも、0.15 秒より短いのは増やした所だけ
    assert g(129, -1, fine=True, low=0.10) == repick.GAP


def test_aim_reads_the_settings_not_the_result():
    line = lambda b: 1.5 if b >= 8 else 1.0  # noqa: E731
    a = repick.Aim(6.0, 6.0, 3, line, {0.0, 8.0})
    assert a.low(0) == repick.GAP_MIN and a.low(8) == repick.low_gap(9.0) < repick.GAP_MIN   # 量のラインは所ごと
    assert a.loose(_quarters(92, [0, 0.25, 8, 8.25])) == {8.25}                              # 増やした所だけ
    assert repick.Aim(12.0, 4.0, 1, None, set()).low(0) == repick.GAP_MIN                    # Easy〜Hard は濃くしても変えない
    assert repick.Aim(4.0, 4.0, 3).loose(_quarters(92, [0, 0.25])) == set()                  # ふつうの基準はゆるめない
    assert repick.aim_nps('x\n- 同じ手の間の狙い: 頼んだ量 1秒 9.50（…）・下限') == 9.5 and repick.aim_nps(None) is None


def test_generate_uses_the_lower_floor():
    seen = []

    def run(es):
        seen.append({e.beat: e.min_gap for e in es})
        return [{'beat': e.beat, 'c': i % 2} for i, e in enumerate(es)], 0.0
    evs = _quarters(210, [0, 0.5, 1.0])
    repick.generate(run, evs, 210, floor=0.15)
    repick.generate(run, evs, 210, floor=0.15, low=lambda b: 0.12)
    assert seen[0][0.5] is None and seen[1][0.5] == pytest.approx(0.96 * 30 / 210)
    evs[1].min_gap, evs[2].min_gap = 0.12, 0.20   # 速さの上限 +1 は下限の方が短ければそちら・−1 はそのまま
    repick.generate(run, evs, 210, floor=0.15, low=lambda b: 0.10)
    assert seen[2][0.5] == 0.10 and seen[2][1.0] == 0.20


def _quarters(bpm, beats):
    return [flow.Event(b, b * 60 / bpm, 1) for b in beats]


def test_loosen_only_where_hits_were_added():
    evs = _quarters(92, [0, 0.25, 0.5, 0.75, 1.0, 2.0, 2.25, 3.0])
    have = {0, 0.5, 1.0, 2.0, 2.25, 3.0}   # 基準の打点（2 拍の所の 1/4 拍は基準のまま＝許さない）
    assert repick.loosen(evs, have, 1) == set() and repick.loosen(evs, {e.beat for e in evs}, 3) == set()
    assert repick.loosen(evs, have, 2) == {0.25, 0.75}   # 続けて 2 打まで
    assert repick.loosen(evs, have, 3) == {0.25, 0.5, 1.0}
    assert repick.loosen(_quarters(92, [0, 0.5, 1.0]), {0}, 3) == set()   # 半拍は関係しない


def test_generate_lets_the_added_quarter_stay_on_one_hand():
    seen = []

    def run(es):
        seen.append({e.beat: e.min_gap for e in es})
        return [{'beat': e.beat, 'c': 0} for e in es], 0.0
    evs = _quarters(92, [0, 0.25, 2.0, 2.25])
    repick.generate(run, evs, 92, loose={0.25})
    assert seen[0][0.25] == repick.hand_gap(92, fine=True) < seen[0][2.25] == repick.GAP
    assert len(seen) == 2   # 直そうとするのは許していない所だけ
    evs[1].min_gap = 0.2    # 利用者の速さの指示が勝つ
    seen.clear()
    repick.generate(run, evs[:2], 92, loose={0.25})
    assert seen[0][0.25] == 0.2


def test_generate_keeps_the_same_hand_apart():
    evs = [flow.Event(i * 0.5, i * 0.1, 1) for i in range(4)]
    evs[2].want, evs[2].want_w = 0, 5.0
    calls = []

    def run(es):
        calls.append(es)
        c = [0, 0, 1, 1] if len(calls) == 1 else [0, 1, 0, 1]
        return [{'beat': e.beat, 'c': x} for e, x in zip(es, c)], 0.0
    notes, _ = repick.generate(run, evs, 175)
    assert [n['c'] for n in notes] == [0, 1, 0, 1] and len(calls) == 2
    assert calls[0][1].min_gap == pytest.approx(repick.hand_gap(175)) and calls[0][2].want is None   # 近い打点は受け渡しに入れない
    assert calls[1][1].want == 1 and evs[2].want == 0 and evs[1].min_gap is None                      # 渡した印は変えない
    one = [flow.Event(0.0, 0.0, 1, min_gap=0.12), flow.Event(0.5, 0.13, 1, min_gap=0.12)]
    calls.clear()
    repick.generate(run, one, 175)
    assert len(calls) == 1 and calls[0][1].min_gap == 0.12   # 利用者の速さの指示の区間はその値のまま
    calls.clear()
    repick.generate(run, evs, 175, floor=0.3)
    assert calls[0][1].min_gap is None                       # 全体の最短の方が長い（派生の下の難易度）


def test_fast_pairs_apart_and_beside():
    ns = [{'beat': 1.0, 'c': 0}, {'beat': 1.75, 'c': 0}, {'beat': 2.0, 'c': 1}]
    assert repick.fast_pairs(ns, {1.0: 0.5, 1.75: 0.70, 2.0: 1.0}, lambda b: 0.21) == {1.75: 0}
    assert repick.fast_pairs(ns, {1.0: 0.5, 1.75: 0.72, 2.0: 1.0}, lambda b: 0.21) == {}
    hit = lambda b, s=0.5, h=1: rhythm.Hit(b, h, 0, 0, 'vocal', s)  # noqa: E731
    hs = [hit(b, s) for b, s in ((1.0, 0.5), (1.5, 0.9), (1.75, 0.4), (2.25, 0.5), (2.5, 0.3))]
    assert [h.beat for h in repick._apart(hs)] == [1.0, 1.5, 2.25]   # 半拍と 1/3・2/3 拍が並ぶ所は弱い方を外す
    got = repick._beside([hit(3.75), hit(3.0, h=2), hit(5.0), hit(8.0, h=2)], [hit(4.0, h=2), hit(8.25)])
    assert [(h.beat, h.hands) for h in got] == [(3.0, 2), (5.0, 1), (8.0, 1)]   # 指示の区間の両手のすぐ前は外す・隣があれば片手に


def test_onsets_swung_drops_half_beats_of_instruments():
    o = {'kick': [rhythm.Onset(1.5, 1.5, 'kick', 1.0), rhythm.Onset(1.6667, 1.66, 'kick', 1.0)],
         'vocal': [rhythm.Onset(1.5, 1.5, 'vocal', 1.0, 60, 0.3)]}
    got = repick.onsets_swung(o, 150)
    assert [(x.beat, round(x.raw, 2)) for x in got['kick']] == [(1.75, 1.74)] and got['vocal'][0].beat == 1.5 and o['kick'][0].beat == 1.5


# ---- compose を通して ----

@pytest.fixture(scope='module')
def made(song, tmp_path_factory):  # noqa: F811
    """作り物の曲（test_compose_regen の song）を --repick で 1 回作った結果のファイル（と、選び直さない物）"""
    d = tmp_path_factory.mktemp('repick')
    t0 = _table(d, 'e', EMPTY)
    with pytest.MonkeyPatch.context() as mp:
        _no_rating(mp, d)
        for k, x in (('new', (RP,)), ('old', ())):
            (d / k).mkdir()
            _run(song, song / f'{NAME}.nlmf', d / k / f'{NAME}.intent-s1.nlmf', t0, *x)
    return d


@pytest.fixture
def work(made, tmp_path, monkeypatch):
    _no_rating(monkeypatch, tmp_path)
    out = tmp_path / f'{NAME}.intent-s1.nlmf'
    _copy(made / 'new' / out.name, out)
    return tmp_path, out


def two(ns):
    b = [n[0] for n in ns]
    return sum(b.count(x) == 2 for x in set(b))


def test_amount_and_mark(made):
    """ノーツと両手の数は選び直す前と同じくらい・報告に選び直しの行と作り方の印"""
    n, o = (_notes(made / k / f'{NAME}.intent-s1.nlmf') for k in ('new', 'old'))
    assert abs(len(n) - len(o)) <= 0.1 * len(o) + 2 and abs(two(n) - two(o)) <= 4
    r, r0 = ((made / k / f'{NAME}.intent-s1.report.md').read_text(encoding='utf-8') for k in ('new', 'old'))
    assert repick.LINE in r and repick.SWING_LINE not in r and repick.LINE not in r0
    assert make_mark.has(make_mark.of_report(r), 'repick') and make_mark.of_report(r0) == make_mark.OLD


def test_off_is_the_same_after_a_repicked_run(song, made, tmp_path, monkeypatch):  # noqa: F811
    """引数なしは前と同じ答え（同じプロセスで選び直した後でも・控え repick.json があっても）"""
    _no_rating(monkeypatch, tmp_path)
    out, t0 = tmp_path / f'{NAME}.nlmf', _table(tmp_path, 'e', EMPTY)
    _run(song, song / f'{NAME}.nlmf', out, t0)
    assert _notes(out) == _notes(made / 'old' / f'{NAME}.intent-s1.nlmf')


def test_same_table_keeps_the_chart(song, work):  # noqa: F811
    d, out = work
    t0 = _table(d, 'prev', EMPTY)
    a = _notes(out)
    rep = _run(song, out, out, t0, '--prev-intent', str(t0), RP)
    b = _notes(out)
    assert '前の譜面に寄せた' in rep and '打点はそろえない' not in rep
    assert len(set(a) & set(b)) >= 0.9 * len(a) and sorted(n[0] for n in a) == sorted(n[0] for n in b)   # 打点と両手は前のまま
    _run(song, out, out, t0, '--only', '24,40', RP)
    c = _notes(out)
    assert [n for n in b if not 24 <= n[0] < 40] == [n for n in c if not 24 <= n[0] < 40]


def test_directed_ranges_keep_their_hits(song, tmp_path, monkeypatch):  # noqa: F811
    """利用者の指示で打点を決めた区間の打点は、選び直しても選び直さない時と同じ（量・休み・元にする音・両手・量のライン）"""
    _no_rating(monkeypatch, tmp_path)
    rs = [{'b0': 8.0, 'b1': 12.0, 'set': {'rest': True}}, {'b0': 16.0, 'b1': 24.0, 'set': {'amount': 1}},
          {'b0': 36.0, 'b1': 44.0, 'set': {'source': 'drums', 'amount': 1}}, {'b0': 52.0, 'b1': 56.0, 'set': {'hands': 1}}]
    t = _table(tmp_path, 'it', dict(EMPTY, ranges=rs, line=[{'b': 0, 'k': 1.0}, {'b': 40, 'k': 0.7}, {'b': 64, 'k': 0.7}]))
    got = []
    for k, x in (('a', ()), ('b', (RP,))):
        out = tmp_path / k / f'{NAME}.nlmf'
        out.parent.mkdir()
        rep = _run(song, song / f'{NAME}.nlmf', out, t, *x)
        got.append([sorted(n[0] for n in _notes(out) if r['b0'] <= n[0] < r['b1']) for r in rs])
    assert got[0] == got[1] and got[1][0] == [] and 'そのまま' in rep
    assert len(got[1][1]) > 4


def test_hand_edits_and_from_here(song, work):  # noqa: F811
    d, out = work
    p = nlmf.load(out)
    s = sorted(nlmf.note_clips(p['difficulties'][EP]), key=lambda c: c['beat'])[1]
    s['content']['notes'][0][1] = (s['content']['notes'][0][1] + 1) % 4
    nlmf.save(p, out)
    a, r, t0 = _notes(out), (s['beat'], s['beat'] + s['len']), _table(d, 'prev', EMPTY)
    _run(song, out, out, t0, RP)
    b = _notes(out)
    assert [n for n in a if r[0] <= n[0] < r[1]] == [n for n in b if r[0] <= n[0] < r[1]]
    p = nlmf.load(out)
    p['markers'].append({'beat': 40, 'name': 'ここから'})
    nlmf.save(p, out)
    _run(song, out, out, t0, RP)
    assert [n for n in b if n[0] < 40] == [n for n in _notes(out) if n[0] < 40]


def test_derived_from_a_repicked_base(song, work):  # noqa: F811
    """展開: 下は基準の拍だけ・印は基準の作り方に合わせる（選び直さない基準からの派生には付けない）"""
    d, out = work
    t0 = _table(d, 'prev', EMPTY)
    base = {n[0] for n in _notes(out)}
    _run(song, out, out, t0, RP, '--swing', '--diff', 'HardStandard.dat', '--derive-from', 'ExpertPlus', '--ratio', '0.7')
    h = nlmf.clip_notes(nlmf.load(out), 'hardstandard.dat', include_muted=True)
    rep = (out.parent / f'{out.stem}.Hard.report.md').read_text(encoding='utf-8')
    assert h and {nlmf._r(n['beat']) for n in h} <= base and make_mark.has(make_mark.of_report(rep), 'repick')


def test_measure_is_kept_and_checked(song, tmp_path):  # noqa: F811
    import shutil
    st = tmp_path / NAME
    shutil.copytree(song / 'cache' / NAME, st, ignore=shutil.ignore_patterns('repick.json'))
    a = repick.measure(st, 120.0, 0)
    f = st / repick.CACHE
    assert f.exists() and {'peaks', 'notes', 'fix'} <= set(a) and set(a['peaks']) == set('dbov')
    t = f.stat().st_mtime_ns
    assert repick.measure(st, 120.0, 0)['peaks'] == a['peaks'] and f.stat().st_mtime_ns == t   # 2 回目は控えから
    assert repick.measure(st, 121.0, 0)['key']['bpm'] == 121.0 and f.stat().st_mtime_ns != t    # BPM が違えば測り直す
    f.write_text('壊れた', encoding='utf-8')
    assert repick.measure(st, 121.0, 0)['peaks'] == a['peaks']


def test_stem_peaks_find_the_clicks(tmp_path):
    """分けた音の打点（stem_peaks）: 鳴った所だけ・時刻は LATE_MS 引いた物・値 1 が強い打点の境"""
    import soundfile as sf
    sr, ts = repick.audio.SR, (1.0, 2.0, 3.0)
    y, rng = np.zeros(sr * 4, np.float32), np.random.default_rng(1)
    for t in ts:
        a = int(t * sr)
        y[a:a + 800] = rng.normal(scale=0.3, size=800)
    sf.write(tmp_path / 'x.wav', y, sr)
    pk = repick.stem_peaks(tmp_path / 'x.wav')
    assert len(pk) == 3 and all(abs(t + repick.LATE_MS / 1000 - x) < 0.015 for (t, _), x in zip(pk, ts)) and max(v for _, v in pk) >= 1
    assert repick.stem_peaks(tmp_path / 'x.wav') == pk
    sf.write(tmp_path / 'z.wav', np.zeros(sr), sr)
    assert repick.stem_peaks(tmp_path / 'z.wav') == []


def test_app_passes_and_tells(monkeypatch):
    import library
    from automap import config
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False})
    assert library.melody_extra() == ['--drum-map', '--rep-sets', '--repick', '--swing']
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'repick': False, 'swing': False})
    assert library.melody_extra() == ['--drum-map', '--rep-sets']
    was, now = make_mark.of_argv(['--drum-map', '--rep-sets']), make_mark.of_argv(['--drum-map', '--rep-sets', '--repick', '--swing'])
    assert make_mark.changed(was, now) == '作り方が変わった' and json.dumps(now, ensure_ascii=False).count('--swing') == 0
