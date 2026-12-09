# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""手の開き（区間の指示 open・2026-11-26 利用者「手の開きを調整出来る意思入れ機能」・docs/方針.md 6.39）: −1 狭く・+1 広く＝両手が同時に
左右の外へ開く所（両手同時で左手が列 0・右手が列 3＝同時のうち両端・もう片方の手が 1 秒以内に自分の外の列にいる時にこの手も自分の外の列＝
両手を同時に外へ）を減らす・増やす（flow.MOD_W['open']・flow_nb の両手同時と片手の候補の採点）。"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from automap import flow, intent, kime  # noqa: E402
from test_place_rules import _gen, _style  # noqa: E402


def _events(seed, n=240, doubles=0.4):
    rnd = random.Random(seed)
    spb = 60.0 / 129
    beat, evs, gid, cyc = 4.0, [], -1, None
    for i in range(n):
        if i % 16 == 0:
            gid += 1
            cyc = {h: [(rnd.randrange(4), rnd.randrange(3), rnd.randrange(8)) for _ in range(rnd.randint(2, 4))] for h in (0, 1)}
        hands = 2 if rnd.random() < doubles else 1
        evs.append(flow.Event(round(beat, 6), beat * spb, hands, gid, cyc))
        beat += rnd.choice((0.5, 0.5, 1.0, 1.0, 0.75))
    return evs


def _open_rates(notes, lo, hi, spb=60.0 / 129):
    """拍 lo〜hi の中の (同時のうち両端の割合, 片手の振りのうち両手を同時に外へ（1 秒以内）の割合)"""
    by = {}
    for n in notes:
        by.setdefault(round(n['beat'], 4), {})[n['c']] = n
    pairs = [v for b, v in by.items() if lo <= b <= hi and len(v) == 2]
    ends = sum(1 for v in pairs if v[0]['x'] == 0 and v[1]['x'] == 3) / max(1, len(pairs))
    last, wide, one = {}, 0, 0
    for b in sorted(by):
        v = by[b]
        if len(v) == 1:
            (c, n), = v.items()
            o = last.get(1 - c)
            if lo <= b <= hi:
                one += 1
                own = 3 if c == 1 else 0
                if n['x'] == own and o is not None and (b - o[0]) * spb <= flow.PAIR_S and o[1] == (0 if c == 1 else 3):
                    wide += 1
        for c, n in v.items():
            last[c] = (b, n['x'])
    return ends, wide / max(1, one)


def test_open_narrow_normal_wide():
    """区間の中の同時のうち両端・両手を同時に外へ: 狭く < ふつう < 広く。区間の外はほとんど変わらない"""
    evs = _events(7)
    lo, hi = evs[60].beat, evs[180].beat
    got = {}
    for v in (-1, 0, 1):
        e2 = _events(7)
        if v:
            for e in e2[60:181]:
                e.mods = {'open': v}
        got[v] = _gen(e2, _style())
    rates = {v: _open_rates(ns, lo, hi) for v, ns in got.items()}
    assert rates[-1][0] < rates[0][0] < rates[1][0], rates
    assert rates[-1][1] < rates[0][1] < rates[1][1], rates
    out = lambda ns: {(n['beat'], n['c'], n['x'], n['y'], n['d']) for n in ns if not lo - 8 <= n['beat'] <= hi + 8}
    for v in (-1, 1):
        assert len(out(got[v]) & out(got[0])) / len(out(got[0])) >= 0.85


def test_open_wide_turns_off_the_wide_target():
    """広く（+1）の所は、両手を同時に外への目標（w_target の wide）が戻さない。狭く（−1）は目標もそのまま効く"""
    evs = _events(9)
    st = _style(w_target={'row': 0.0, 'dir': 0.0, 'center': 0.0, 'still': 0.0, 'alt': 0.0, 'col': 0.0, 'wide': 8.0},
                targets=dict(flow.LIBRARY_EPLUS, wide=0.05))
    lo, hi = evs[0].beat, evs[-1].beat
    base = _open_rates(_gen(evs, st), lo, hi)
    for e in evs:
        e.mods = {'open': 1}
    wide = _open_rates(_gen(evs, st), lo, hi)
    assert wide[0] > base[0] and wide[1] > base[1]


def test_open_passes_through_intent_and_kime():
    """open は置き方の指示（intent.PLACE＝打点の mods・同じ振りの形ごとの指示・派生も同じ道）。決めは狭くの区間で自分の外の列を使う型を選ばない"""
    assert 'open' in intent.PLACE and flow.MOD_W['open'] > 0
    assert not kime._mods_ok([(1, 0, 1), (3, 2, 0), (2, 0, 1), (2, 2, 0)], {}, [{'open': -1}])
    assert kime._mods_ok([(1, 0, 1), (2, 2, 0), (2, 0, 1), (1, 2, 0)], {}, [{'open': -1}])
    assert kime._mods_ok([(1, 0, 1), (3, 2, 0), (2, 0, 1), (2, 2, 0)], {}, [{'open': 1}])
