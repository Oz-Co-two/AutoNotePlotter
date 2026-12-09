# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""切りやすさの決まり（2026-11-26 利用者「真横は切りにくい・希望した時だけ」「両手同時の 45° は既定で避ける・意図的に難しくできる」）:
flow.Style.w_no_side（横の振りの減点）・w_pair_skew（両手同時の 45°・135° のずれの減点）と、区間の指示 side・pair（Event.mods）・
振りにくさの段（+2 から斜めのずれを少し・+3 で横も＝flow.TOUGH の kskew・kside・2026-11-26 に「置き方の決まり」の 2 つのチェックから
置き換えた・compose の --allow-side・--allow-skew は比べ・テスト用に残る）・報告の数え方。"""
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'app'))
from automap import flow, intent  # noqa: E402
from automap import __main__ as cli  # noqa: E402

SIDE = (2, 3)


def _events(seed, n=160, doubles=0.15, side_themes=False):
    """作り物の打点の並び（テーマの型あり）。side_themes＝型を横の往復だけに（横の型を使って向きだけ変えるかを見る）"""
    rnd = random.Random(seed)
    spb = 60.0 / 129
    beat, evs, gid, cyc = 4.0, [], -1, None
    for i in range(n):
        if i % 16 == 0:
            gid += 1
            if side_themes:   # 右手の形: ← は振り下ろし側・→ は振り上げ側（左手は左右反転済み＝→ が振り下ろし側）
                cyc = {0: [(1, 1, 3), (0, 1, 2)], 1: [(2, 1, 2), (3, 1, 3)]}
            else:
                cyc = {h: [(rnd.randrange(4), rnd.randrange(3), rnd.randrange(8)) for _ in range(rnd.randint(2, 4))] for h in (0, 1)}
        hands = 2 if rnd.random() < doubles else 1
        evs.append(flow.Event(round(beat, 6), beat * spb, hands, gid, cyc))
        beat += rnd.choice((0.5, 0.5, 1.0, 1.0, 0.75))
    return evs


def _style(**kw):
    """作り直し（compose）に近い方針の数（割合の重み 0・テーマに沿う重みは既定）"""
    st = flow.Style(seed=3, noise=0.05, col_cost=(1.5, 0.3, 0.05, 0.0), w_same_hand=1.0, min_gap=0.15, w_center=2.0, beam=32,
                    w_target={k: 0.0 for k in ('row', 'dir', 'center', 'still', 'alt', 'col')})
    for k, v in kw.items():
        setattr(st, k, v)
    return st


def _gen(evs, st):
    flow.forget()
    return flow.generate(evs, st)[0]


def _side(notes):
    return [n for n in notes if n['d'] in SIDE]


def _skews(notes):
    by = {}
    for n in notes:
        by.setdefault(round(n['beat'], 4), {})[n['c']] = n['d']
    return [b for b, v in by.items() if len(v) == 2 and flow.skew_pair(v[0], v[1])]


def test_skew_pair_shape():
    """45°・135° のずれだけ（平行・ハの字・V の字・上下・点は入らない）"""
    assert flow.skew_pair(1, 7) and flow.skew_pair(1, 5) and flow.skew_pair(6, 1) and flow.skew_pair(0, 6)
    assert not flow.skew_pair(1, 1) and not flow.skew_pair(6, 7) and not flow.skew_pair(4, 5) and not flow.skew_pair(0, 1)
    assert not flow.skew_pair(1, 8) and not flow.skew_pair(8, 8)


def test_no_side_keeps_side_themes_but_turns_them():
    """横の往復だけの型でも型は使い（同じマスに置く）・向きだけ同じ振りの側の隣の斜めに変える（右手の ← は ↙・→ は ↗）"""
    evs = _events(5, side_themes=True)
    free = _gen(evs, _style())
    assert len(_side(free)) > len(free) // 3, '確かめの前提: 減点が無ければ型どおり横が多く出る'
    ease = _gen(evs, _style(w_no_side=cli.NO_SIDE_W))
    assert _side(ease) == []
    turn = {(0, 2): 4, (0, 3): 7, (1, 2): 6, (1, 3): 5}   # (手, 型の横) → 同じ振りの側の隣の斜め
    same, n = 0, 0
    for a, b in zip(free, ease):
        if a['d'] in SIDE and (a['beat'], a['c']) == (b['beat'], b['c']):
            n += 1
            same += b['d'] == turn[(a['c'], a['d'])]
    assert n and same / n > 0.8, f'横だった所の隣の斜め {same}/{n}'


def test_side_plus2_makes_one_spot_side():
    """曲全体で入れない時も、区間の指示「横の振り +2」の打点（1 拍の区間＝1 打点）は横になる"""
    base = _events(7)
    for k in (40, 77, 121):
        evs = _events(7)
        evs[k].mods = {'side': 2}
        notes = _gen(evs, _style(w_no_side=cli.NO_SIDE_W))
        at = [n for n in notes if abs(n['beat'] - evs[k].beat) < 1e-6]
        assert at and all(n['d'] in SIDE for n in at), (k, at)
        assert len(_side(notes)) == len(at), '指示の外には横を入れない'
    assert base[40].mods is None


def test_side_minus1_removes_side_when_song_allows():
    """曲全体で入れる時（w_no_side＝0）も、区間の指示「横の振り −1」の所には入れない"""
    evs = _events(5, side_themes=True)
    for e in evs[40:100]:
        e.mods = {'side': -1}
    notes = _gen(evs, _style())
    lo, hi = evs[40].beat, evs[99].beat
    assert _side([n for n in notes if lo <= n['beat'] <= hi]) == []
    assert _side([n for n in notes if n['beat'] < lo or n['beat'] > hi]), '区間の外は型どおり横が出る'


def test_pair_skew_avoided_and_section_allows():
    """両手同時の 45°・135° のずれは避ける・区間の指示「両手の向き +1」の所は避けない＝減点 0 の答えと同じ"""
    evs = _events(11, n=200, doubles=0.5)
    free = _gen(evs, _style())
    assert len(_skews(free)) >= 5, '確かめの前提: 減点が無ければずれた組が出る'
    ease = _gen(evs, _style(w_pair_skew=cli.PAIR_SKEW_W))
    assert _skews(ease) == []
    for e in evs:
        e.mods = {'pair': 1}
    allow = _gen(evs, _style(w_pair_skew=cli.PAIR_SKEW_W))
    assert allow == free, '曲全体で避けても、区間の「+1 許す」の所は避けない時と同じ答え'


def test_pair_minus1_avoids_when_song_allows():
    evs = _events(11, n=200, doubles=0.5)
    for e in evs:
        e.mods = {'pair': -1}
    assert _skews(_gen(evs, _style())) == []


def test_place_marks_pass_through_intent():
    """区間の指示 side・pair は置き方の指示として打点の mods に入る（intent.PLACE＝派生も derive.REGION_KEYS の mods で写す）"""
    assert {'side', 'pair'} <= set(intent.PLACE)


def test_place_extra_and_report_counts():
    import library as AL
    assert AL.place_extra(None, {}) == [] and AL.place_extra(None, {'place': None}) == []
    assert AL.place_extra(None, {'place': {'side': True}}) == [], '前の「置き方の決まり」のチェックは渡さない（振りにくさの段に）'
    assert AL.place_extra(None, {'place': {'side': True, 'skew': True, 'tough': 2}}) == ['--tough', '2']

    class A:
        allow_side, allow_skew = False, True
    notes = [{'beat': 1.0, 'c': 0, 'x': 1, 'y': 0, 'd': 1}, {'beat': 1.0, 'c': 1, 'x': 2, 'y': 0, 'd': 7},   # 45°
             {'beat': 2.0, 'c': 0, 'x': 0, 'y': 1, 'd': 2}, {'beat': 3.0, 'c': 0, 'x': 1, 'y': 0, 'd': 6},
             {'beat': 3.0, 'c': 1, 'x': 2, 'y': 0, 'd': 7}, {'beat': 4.0, 'c': 3, 'x': 1, 'y': 1, 'd': 0}]   # ハの字・ボム
    lines = cli._ease_lines(notes, A())
    assert '横の振りを入れない（振りにくさ +3 の所は少し入る' in lines[3] and '45°・135° のずれを許す（--allow-skew）' in lines[3]
    assert '横の振り 1・両手同時の斜めのずれ 1（両手同時 2 組の中' in lines[4]


def test_compose_flags(monkeypatch):
    """compose の引数（app/library.place_extra が渡す・無ければ既定＝入れない・避ける）"""
    seen = []
    monkeypatch.setattr(cli, 'cmd_compose', seen.append)   # main が引数の表を作る時に読む＝本物の作り直しは動かない
    cli.main(['compose', 'x.nlmf', '--stems', 'x', '--allow-side', '--allow-skew'])
    cli.main(['compose', 'x.nlmf', '--stems', 'x'])
    assert (seen[0].allow_side, seen[0].allow_skew) == (True, True)
    assert (seen[1].allow_side, seen[1].allow_skew) == (False, False)


def _tough_all(evs, k):
    for e in evs:
        e.tough = k
    return evs


def test_tough_steps_take_over_place_rules():
    """振りにくさの段が切りやすさの決まりを受け持つ（2026-11-26）: 段 +2 まで横の振りは入れない・+3 は入る（減点を軽く）。斜めのずれは +1 まで
    避ける・+2 から少し入り・+3 はもっと入る（減点を外した時よりは少ない＝ごほうびにはしない）"""
    # 型の向きに強めに沿わせる（+3 は横の減点を倍率 kside まで軽くするだけ＝型・決め・同じ振りが横を狙う所に出る）
    st = lambda: _style(w_no_side=cli.NO_SIDE_W, w_pair_skew=cli.PAIR_SKEW_W, w_theme_dir=1.5)
    for k in (-2, -1, 1, 2):
        assert _side(_gen(_tough_all(_events(5, side_themes=True), k), st())) == [], k
    s3 = _side(_gen(_tough_all(_events(5, side_themes=True), 3), st()))
    assert s3, '段 +3 は横が入る'
    free = _side(_gen(_events(5, side_themes=True), _style(w_pair_skew=cli.PAIR_SKEW_W, w_theme_dir=1.5)))
    assert len(s3) <= len(free)
    sk = {k: len(_skews(_gen(_tough_all(_events(11, n=200, doubles=0.5), k), st()))) for k in (1, 2, 3)}
    full = len(_skews(_gen(_events(11, n=200, doubles=0.5), _style(w_no_side=cli.NO_SIDE_W))))
    assert sk[1] == 0 and 0 < sk[3] and sk[2] <= sk[3] <= full, (sk, full)


def test_section_place_wins_over_tough():
    """区間の指示「横の振り −1」「両手の向き −1」は段 +3 でも勝つ（入れない・避ける）"""
    evs = _tough_all(_events(5, side_themes=True), 3)
    for e in evs:
        e.mods = {'side': -1}
    assert _side(_gen(evs, _style(w_no_side=cli.NO_SIDE_W, w_pair_skew=cli.PAIR_SKEW_W))) == []
    evs = _tough_all(_events(11, n=200, doubles=0.5), 3)
    for e in evs:
        e.mods = {'pair': -1}
    assert _skews(_gen(evs, _style(w_no_side=cli.NO_SIDE_W, w_pair_skew=cli.PAIR_SKEW_W))) == []


def test_tough_plus3_does_not_cheapen_near_returns():
    """+3 は 90° の曲がりを軽くしても、続く 2 振りが 45° 以内（135° 以上の曲がり＝NLM の振りの警告の形）は軽くしない（k135・横を許すと
    ← と ↙ の往復が安くなって警告が増えた）。+1 は 1 ビットも変えないため k90 のまま"""
    assert flow.TOUGH[3]['k135'] == flow.TOUGH[2]['k135'] == 1.0 and flow.TOUGH[1]['k135'] == flow.TOUGH[1]['k90']
    assert all(flow.TOUGH[k]['k135'] == flow.TOUGH[k]['k90'] for k in (-2, -1))
    assert all(flow.TOUGH[k]['kskew'] == flow.TOUGH[k]['kside'] == 1.0 for k in (-2, -1, 1))
