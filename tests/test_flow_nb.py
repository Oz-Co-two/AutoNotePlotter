# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""流れの計算の Numba 版（automap/flow_nb.py・2026-11-10）の決まり。答えが前と同じことは tests/test_flow_same.py（13 ケース）。"""
import math
import random
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from automap import flow, flow_nb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def test_power_matches_python():
    """角度の減点の間の倍率 4^(0.25−dt) が Python と最後の桁まで同じ（底は配列から渡す＝定数の 4 だと LLVM が exp2(2x) に書き換えて
    25 万回中 65 回ずれた）"""
    rnd = random.Random(1)
    dts = [rnd.uniform(0, 6) for _ in range(20000)] + [b * s - a * s for s in (0.5, 60 / 129, 60 / 175) for a in range(30) for b in range(a, a + 20)]
    four = np.array([4.0])[0]
    assert all(flow_nb._tf(dt, four) == (1.0 if dt <= 0.25 else 4 ** (0.25 - dt)) for dt in dts)


def test_jitter_matches_python():
    """揺らぎ（64 ビットの符号なしの整数の式）が flow._jitter と同じ"""
    rnd = random.Random(2)
    for _ in range(300):
        key = flow._jitter_key(rnd.randrange(1000), round(rnd.uniform(0, 500), 4))
        h, q, x, y, d = rnd.randrange(2), rnd.randrange(2), rnd.randrange(4), rnd.randrange(3), rnd.randrange(8)
        assert flow_nb._jitter(np.uint64(key), h, q, x, y, d) == flow._jitter(key, h, q, x, y, d)


def test_tables_match_python_geometry():
    """hypot・atan2 を使う物は Python で作った表（Numba の数学の関数は最後の桁が違うことがある）: 振りの入り口までの移動・手拍子形"""
    st = flow.Style()
    SO_C0, SO_X, SO_Y, SO_D, SO_N, G_W, G_WH, G_SAME, G_SHG = flow_nb._tables(st)
    h, q, px, py, pd = 1, 0, 2, 1, 5
    vx, vy = flow.DIR_VEC[pd]
    for i in range(SO_N[h, q]):
        x, y, d = SO_X[h, q, i], SO_Y[h, q, i], SO_D[h, q, i]
        ix, iy = x - flow.DIR_VEC[d][0] * st.travel_k, y - flow.DIR_VEC[d][1] * st.travel_k
        assert G_WH[h, q, px, py, pd, i] == st.w_travel * math.hypot(px + vx * st.travel_k - ix, py + vy * st.travel_k - iy)
    pf = flow_nb._pair_flags()
    assert bool(pf[1, 0, 3, 2, 0, 2, 3]) == flow.handclap(1, 0, 3, 2, 0, 2)


def test_empty_and_tiny():
    """打点が無い・1 つ・置ける候補の少ないビームでも動く"""
    assert flow_nb.search([], flow.Style(), None) == ([], 0.0)
    notes, cost = flow.generate([flow.Event(4.0, 2.0, 2)], flow.Style(beam=1))
    assert len(notes) == 2 and {n['c'] for n in notes} == {0, 1}


def test_event_jseed():
    """打点ごとの揺らぎの種（Event.jseed・くり返しのセットの _sets_reroll）: None と Style.seed は同じ答え・ほかの種は揺らぎだけ替わる"""
    def evs(js):
        return [flow.Event(4.0 + 0.5 * i, 2.0 + 0.25 * i, 2 if i % 4 == 0 else 1, jseed=js) for i in range(24)]
    st = flow.Style(seed=3, noise=2.0)
    flow.forget()
    a, ca = flow.generate(evs(None), st)
    flow.forget()
    b, cb = flow.generate(evs(3), st)
    assert a == b and ca == cb
    outs = set()
    for js in (5, 11, 17, 23):
        flow.forget()
        n, c = flow.generate(evs(js), st)
        outs.add(tuple((x['beat'], x['c'], x['x'], x['y'], x['d']) for x in n))
    assert len(outs | {tuple((x['beat'], x['c'], x['x'], x['y'], x['d']) for x in a)}) > 1   # 種を替えると道が替わる事がある


def test_compose_process_uses_generic_cpu():
    """作り直しのプロセス（python -m automap）は NUMBA_CPU_NAME=generic（配布物に入れたコンパイル済みの控えをどの PC でも読む）"""
    code = ("import os, runpy, sys; sys.argv = ['automap', '--help']\n"
            "try:\n    runpy.run_module('automap', run_name='__main__')\nexcept SystemExit:\n    pass\n"
            "print('CPU=' + os.environ.get('NUMBA_CPU_NAME', ''))")
    env = {k: v for k, v in __import__('os').environ.items() if k != 'NUMBA_CPU_NAME'}
    out = subprocess.run([sys.executable, '-c', code], cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    assert 'CPU=generic' in out.stdout, out.stdout + out.stderr


def test_home_state_matches_python():
    """前の小節の居場所の状態（flow_nb._home_ema）が Python の flow.home_step と同じ値（窓の頭・「ここから」の引き継ぎ＝flow.home_seed が使う）"""
    rnd = random.Random(3)
    S = flow_nb._style_array(flow.Style())
    for _ in range(200):
        e = np.zeros(flow_nb.NE)
        e[flow_nb.E_HM:flow_nb.E_HM + 14] = flow.HOME0 * 2
        py = [list(flow.HOME0), list(flow.HOME0)]
        bar = -1
        for _ in range(rnd.randint(1, 40)):
            bar += rnd.choice((0, 0, 0, 1, 1, 2))
            h, x, y, link = rnd.randrange(2), rnd.randrange(4), rnd.randrange(3), rnd.random() < 0.7
            flow_nb._home_ema(e, h, x, y, float(bar), 1.0 if link else 0.0, S)
            flow.home_step(py[h], x, y, bar, link, 2.0)
        assert list(e[flow_nb.E_HM:flow_nb.E_HM + 14]) == py[0] + py[1]


def _home_song(w, home_w=None):
    """1 拍ごとの片手の打点・小節（4 拍）ごとに型が左右の端を行き来する（隣の小節の居場所が逆へ動きやすい）"""
    evs = []
    for i in range(96):
        b = 4.0 + i
        bi = int(i // 4)
        cyc = {h: [(0, 0, 1), (0, 2, 0)] if bi % 2 == 0 else [(3, 0, 1), (3, 2, 0)] for h in (0, 1)}
        evs.append(flow.Event(b, b * 0.5, 1, bi, cyc, bar=bi, home=bi % 4 != 0, home_w=home_w))
    st = flow.Style(beam=16, seed=1, w_theme_cell=1.2, w_home=w)
    return evs, st


def _moves(notes):
    """隣の小節（同じまとまり）の同じ手の居場所（重心）の動きの平均"""
    cen = {}
    for n in notes:
        cen.setdefault((n['c'], int((n['beat'] - 4) // 4)), []).append((n['x'], n['y']))
    mv = []
    for (c, bi), ps in cen.items():
        qs = cen.get((c, bi + 1))
        if qs and len(ps) >= 2 and (bi + 1) % 4 != 0:
            mv.append(abs(sum(x for x, _ in ps) / len(ps) - sum(x for x, _ in qs) / len(qs))
                      + abs(sum(y for _, y in ps) / len(ps) - sum(y for _, y in qs) / len(qs)))
    return sum(mv) / len(mv)


def test_home_pulls_neighbouring_bars_together():
    """重み 2 で隣の小節の居場所の動きが小さくなる・重み 0 と、どの打点も寄せない（home_w 0）は印の無い時と 1 ビットも同じ"""
    flow.forget()
    n0, c0 = flow.generate(*_home_song(0.0))
    flow.forget()
    n2, _ = flow.generate(*_home_song(2.0))
    assert _moves(n2) < _moves(n0) * 0.8
    flow.forget()
    assert flow.generate(*_home_song(2.0, home_w=0.0)) == (n0, c0)
    evs, st = _home_song(0.0)
    for e in evs:
        e.bar, e.home = None, False
    flow.forget()
    assert flow.generate(evs, st) == (n0, c0)


def _cont_song(cont, off=False):
    """右手だけ（使いたい手）の 1 拍ごとの打点・小節（4 拍）ごとに小節のテーマ: 小節 0 は 6 振りの型（列 0→1→2）・小節 1・2 は 2 振りの型（列 3）"""
    six = [(0, 0, 1), (0, 2, 0), (1, 0, 1), (1, 2, 0), (2, 0, 1), (2, 2, 0)]
    two = [(3, 0, 1), (3, 2, 0)]
    evs = []
    for i in range(12):
        b = 4.0 + i
        bi = i // 4
        cyc = {0: [(3 - x, y, flow.MIRROR_D[d]) for x, y, d in (six if bi == 0 else two)], 1: six if bi == 0 else two}
        e = flow.Event(b, b * 0.5, 1, 300000 + bi, cyc, want=1, want_w=50.0, bar=bi, home=bi > 0, bar_theme=(bi, 0))
        e.cont_off = off
        evs.append(e)
    return evs, flow.Style(beam=16, seed=1, noise=0.0, w_theme_cell=6.0, w_theme_dir=3.0, cont_bars=cont)


def test_theme_cont_uses_the_rest_of_the_cycle():
    """型を使い切る（Style.cont_bars）: 小節 0 の 6 振りの型を 4 振り使った所でテーマが替わっても、小節 1 の頭は型の続き（列 2）・
    1 周を終えたら小節 1 のテーマ（列 3）。続けない（0・cont_off）は小節 1 から列 3。cont_bars 0 は印の無い時と 1 ビットも同じ"""
    xs = lambda ns: [n['x'] for n in sorted(ns, key=lambda n: n['beat']) if n['c'] == 1]
    flow.forget()
    on, _ = flow.generate(*_cont_song(2.0))
    flow.forget()
    off, c0 = flow.generate(*_cont_song(0.0))
    assert xs(off)[4:8] == [3, 3, 3, 3] and xs(on)[:4] == xs(off)[:4] and xs(on)[:4] != [3, 3, 3, 3]
    assert xs(on)[4] == 2 and xs(on)[6:8] == [3, 3]   # 小節 1 の頭は 6 振りの型の続き（4 振り目までのどこからでも 1 周の終わりの列 2）
    flow.forget()
    assert flow.generate(*_cont_song(2.0, off=True)) == (off, c0)
    evs, st = _cont_song(0.0)
    for e in evs:
        e.bar_theme = None
    flow.forget()
    assert flow.generate(evs, st) == (off, c0)


def test_home_seed_from_init():
    """flow.init_from の bars: 残すノーツから手ごとの小節の居場所を引き継ぐ（同じ拍の同じ手は 1 振り・まとまりの頭の小節は寄せる相手を作らない）"""
    class T:
        def sec(self, b):
            return b * 0.5
    notes = [{'beat': 0.0, 'x': 1, 'y': 0, 'c': 0, 'd': 1}, {'beat': 1.0, 'x': 3, 'y': 2, 'c': 0, 'd': 0},
             {'beat': 1.0, 'x': 3, 'y': 1, 'c': 0, 'd': 0},
             {'beat': 4.0, 'x': 2, 'y': 0, 'c': 0, 'd': 1}, {'beat': 5.0, 'x': 2, 'y': 2, 'c': 1, 'd': 0}]
    bars = ([0.0, 4.0, 8.0], [False, True, True])
    l, r, last, seed = flow.init_from(notes, T(), bars=bars)
    assert (l, r, last) == flow.init_from(notes, T())
    assert seed[:7] == (1.0, 2.0, 0.0, 1.0, 2.0, 1.0, 1.0)     # 左手: 小節 1・前の小節（2 振り）の重心 (2, 1) を使える
    assert seed[7:] == (1.0, 2.0, 2.0, 1.0, 0.0, 0.0, 0.0)     # 右手: 前の小節に振りが無い
    assert flow.init_from(notes, T(), bars=(bars[0], [False, False, True]))[3][6] == 0.0   # 小節 1 がまとまりの頭


def test_reset_weight_per_event():
    """打点ごとの振りの順のやり直しの減点（Event.reset_w・2026-11-28）: 間（reset_gap）の後で同じ向きを続けるかを、その打点だけ重く・軽くできる。
    None＝Style.w_reset（前と同じ答え）"""
    def run(rw):
        evs = [flow.Event(0.0, 0.0, 1), flow.Event(4.0, 2.0, 1)]   # 2 秒の間の後に、右手の振り下ろしに寄せたい打点
        evs[0].fix, evs[0].fix_w = {1: (2, 0, 1)}, 50.0
        evs[1].fix, evs[1].fix_w = {1: (2, 0, 1)}, 10.0
        evs[1].reset_w = rw
        flow.forget()
        ns, cost = flow.generate(evs, flow.Style(seed=1, w_reset=1.0))
        return [(n['c'], flow.parity_of(n['c'], n['d'])) for n in sorted(ns, key=lambda n: n['beat'])], cost
    (cheap, c1), (none, c0), (heavy, c2) = run(0.5), run(None), run(100.0)
    assert cheap == none == [(1, 0), (1, 0)] and c1 < c0   # 軽い・既定: やり直して寄せる（同じ向き）
    assert heavy == [(1, 0), (1, 1)]                        # 重い: やり直さず、寄せるのをあきらめる
