# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""箱の型どおり ×K（compose --box-follow K）に付いてくる 2 つ（2026-11-30・docs/方針.md 6.51）: 置き方の指示の重み flow.MOD_W を K 倍
（flow.Style.mod_k）・振りにくさの段 +2・+3 の斜めのずれの減点の倍率を K 倍（flow.Style.skew_k・1 を超えない）。
どちらも 1 なら前と 1 ビットも同じ答え・指示の無い打点は変わらない。"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from automap import flow, flow_nb  # noqa: E402
from automap import __main__ as cli  # noqa: E402
from test_place_rules import _gen, _style  # noqa: E402


def _events(mods=None, n=200, seed=3):
    rnd = random.Random(seed)
    spb = 60.0 / 129
    beat, evs, gid, cyc = 4.0, [], -1, None
    for i in range(n):
        if i % 16 == 0:
            gid += 1
            r = [(rnd.randrange(1, 4), rnd.randrange(3), rnd.randrange(8)) for _ in range(rnd.randint(2, 4))]   # 右手の型（左手は左右反転）
            cyc = {1: r, 0: [(3 - x, y, flow.MIRROR_D[d]) for x, y, d in r]}
        evs.append(flow.Event(round(beat, 6), beat * spb, 2 if rnd.random() < 0.3 else 1, gid, cyc,
                              mods=dict(mods) if mods and 40 <= i < 160 else None))
        beat += rnd.choice((0.5, 0.5, 1.0, 0.75))
    return evs


def _box(k, keep):
    st = _style()
    st.w_theme_cell, st.w_theme_dir = 1.2 * k, 0.6 * k
    if keep:
        st.mod_k = k
    return st


def _outer(notes, b0, b1):
    ns = [n for n in notes if b0 <= n['beat'] < b1]
    return sum(n['x'] in (0, 3) for n in ns) / max(1, len(ns))


def test_defaults_are_one():
    """既定は 1（前と同じ答え）・作り直しは箱の型どおりの時だけ入れる（__main__.BOX_FOLLOW_KEEP）"""
    st = flow.Style()
    assert st.mod_k == 1.0 and st.skew_k == 1.0
    assert cli.BOX_FOLLOW_KEEP is True
    assert _gen(_events({'width': -1}), _style()) == _gen(_events({'width': -1}), _style(mod_k=1.0, skew_k=1.0))


def test_events_without_mods_keep_the_box_weight():
    """指示の無い打点だけの曲は mod_k を入れても同じ答え"""
    assert _gen(_events(), _box(3.0, True)) == _gen(_events(), _box(3.0, False))


def test_mods_follow_k():
    """横の広がり −1 の効き（指示の区間の外の列の減り）は、どの K でも mod_k＝K なら ×K を切った時（K＝1）の半分以上（作り物の曲で 61〜92%）・
    mod_k を入れないと型に負けてほとんど効かない（0〜19%）"""
    eff = lambda k, keep: _outer(_gen(_events(), _box(k, keep)), 30, 120) - _outer(_gen(_events({'width': -1}), _box(k, keep)), 30, 120)
    base = eff(1.0, False)
    assert base > 0.1, base
    for k in (2.0, 3.0, 5.0):
        keep, plain = eff(k, True), eff(k, False)
        assert keep >= 0.5 * base, (k, keep, base)
        assert keep >= plain + 0.08, (k, keep, plain)


def test_skew_k_scales_only_relaxed_steps():
    """斜めのずれの倍率は段 +2・+3（TOUGH の kskew が 1 未満）だけ K 倍・1 を超えない・段 +1 以下と段の無い打点は変わらない"""
    evs = [flow.Event(4.0 + i, 2.0 + 0.5 * i, 2, 0, None, tough=t) for i, t in enumerate((None, 0, 1, -2, 2, 3))]
    for k, want in ((1.0, (0.0, 0.0, 1.0, 1.0, 0.1, 0.05)), (3.0, (0.0, 0.0, 1.0, 1.0, 0.3, 0.15)), (30.0, (0.0, 0.0, 1.0, 1.0, 1.0, 1.0))):
        st = flow.Style(skew_k=k)
        EF = flow_nb._events(evs, st)[0]
        got = tuple(round(float(EF[i, flow_nb.F_LKSKEW]), 6) for i in range(len(evs)))
        assert got == want, (k, got)


def _top(notes, b0, b1):
    ns = [n for n in notes if b0 <= n['beat'] < b1]
    return sum(n['y'] == 2 for n in ns) / max(1, len(ns))


def test_height_k_strengthens_only_the_height_instruction():
    """腕の高さ −1 の重みに足す倍（Style.height_k）: 既定 1・作り直しは箱の型どおりの時 __main__.HEIGHT_K。指示の無い曲・腕の高さ以外の指示は変わらない・
    倍を上げると指示の区間の上の段が減る"""
    assert flow.Style().height_k == 1.0 and cli.HEIGHT_K > 1.0
    assert _gen(_events(), _box(3.0, True)) == _gen(_events(), dict_set(_box(3.0, True), height_k=cli.HEIGHT_K))
    assert _gen(_events({'width': -1}), _box(3.0, True)) == _gen(_events({'width': -1}), dict_set(_box(3.0, True), height_k=cli.HEIGHT_K))
    plain = _top(_gen(_events({'height': -1}), _box(3.0, True)), 30, 120)
    strong = _top(_gen(_events({'height': -1}), dict_set(_box(3.0, True), height_k=cli.HEIGHT_K)), 30, 120)
    assert strong <= plain, (strong, plain)


def dict_set(st, **kw):
    for k, v in kw.items():
        setattr(st, k, v)
    return st
