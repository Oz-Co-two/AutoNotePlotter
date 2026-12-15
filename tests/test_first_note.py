# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""手ごとの曲の最初のノーツ（2026-12-13・flow.Style.w_first_lift・w_first_cross・__main__.FIRST_LIFT_W・FIRST_CROSS_W）:
振り上げ側（↑↖↗）にしない・もう片方の手（もう振った手）の位置をまたがない（手が交差した始まり）。手がまだ振っていない打点だけに効き、
init で前の振りを引き継いだ手（「ここから」・区間だけの窓の頭）と残したノーツ（重い決め）は動かさない。寄せる相手（前の譜面・派生の基準）の
手の最初の振りが振り上げなら、その手は合わせる。派生は曲の頭の区切りまでの片手の数の偶奇も基準に戻す（derive.parity_head）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from automap import __main__ as cli  # noqa: E402
from automap import derive, flow  # noqa: E402

LIFT, CROSS = cli.FIRST_LIFT_W, cli.FIRST_CROSS_W


def _events(n=16, cyc=None, down_second=False):
    """右手と左手が 1/2 拍ずつ交互（右手から・手は want で決める）。down_second＝手ごとの 2 つ目を弱い決めで振り下ろしに（前の譜面に寄せる
    重みくらい＝最初の振りを振り上げに誘う）"""
    out = []
    for i in range(n):
        b = 4.0 + i * 0.5
        e = flow.Event(b, b * 0.4, 1, 0 if cyc else -1, cyc, want=1 - i % 2, want_w=100.0)
        if down_second and i in (2, 3):
            e.fix, e.fix_w = {1 - i % 2: (2 if i == 2 else 1, 0, 1)}, 2.0
        out.append(e)
    return out


def _gen(evs, **kw):
    flow.forget()
    notes, _ = flow.generate(evs, flow.Style(beam=16, **kw))
    return notes


def _first(notes):
    out = {}
    for n in notes:
        out.setdefault(n['c'], n)
    return out


def test_default_is_zero():
    """既定は 0＝前と同じ答え（作り直しは __main__ の定数で入れる）"""
    st = flow.Style()
    assert st.w_first_lift == 0.0 and st.w_first_cross == 0.0 and st.first_lift_hands == (1.0, 1.0) and LIFT > 0 and CROSS > 0


def test_first_swing_goes_down():
    evs = _events(down_second=True)
    before = _first(_gen(evs))
    assert {c: flow.parity_of(c, n['d']) for c, n in before.items()} == {0: flow.B, 1: flow.B}, '前は振り上げから始まる並び'
    after = _first(_gen(evs, w_first_lift=LIFT))
    assert {c: flow.parity_of(c, n['d']) for c, n in after.items()} == {0: flow.F, 1: flow.F}


def test_first_note_does_not_cross_the_other_hand():
    cyc = {1: [(0, 0, 1), (0, 0, 0)], 0: [(3, 0, 1), (3, 0, 0)]}   # 型は両手とも反対側の外の列
    before = _first(_gen(_events(cyc=cyc), w_theme_cell=3.0))
    assert before[1]['x'] < before[0]['x'], '前は手が交差して始まる並び（右手から・左手がその右）'
    after = _first(_gen(_events(cyc=cyc), w_theme_cell=3.0, w_first_cross=CROSS))
    assert not after[0]['x'] > after[1]['x'], '左手の最初のノーツは右手の位置をまたがない'
    later = [n for n in _gen(_events(cyc=cyc), w_theme_cell=3.0, w_first_cross=CROSS) if n['beat'] >= 6.0]
    assert any(n['c'] == 0 and n['x'] >= 2 for n in later), '2 つ目からは今まで通り（型の列）'


def test_not_for_hands_that_already_swung():
    """init で前の振りを引き継いだ手（「ここから」・区間だけの窓の頭）には効かない＝答えが 1 ビットも同じ"""
    class _T:
        def sec(self, b):
            return b * 0.4
    init = flow.init_from([{'beat': 2.0, 'x': 1, 'y': 0, 'c': 0, 'd': 1}, {'beat': 2.0, 'x': 2, 'y': 0, 'c': 1, 'd': 1}], _T())
    evs = _events(down_second=True)
    flow.forget()
    a = flow.generate(evs, flow.Style(beam=16), init=init)
    flow.forget()
    b = flow.generate(evs, flow.Style(beam=16, w_first_lift=LIFT, w_first_cross=CROSS), init=init)
    assert a == b


def test_kept_first_note_stays():
    """残したノーツ（重い決め・__main__.KEPT_FIX_W）の振り上げは動かさない（流れの計算の向きの続きが本物の譜面と合う）"""
    evs = _events()
    evs[0].fix, evs[0].fix_w = {1: (1, 0, 0)}, cli.KEPT_FIX_W   # 右手の最初＝振り上げ
    got = _first(_gen(evs, w_first_lift=LIFT, w_first_cross=CROSS))
    assert (got[1]['x'], got[1]['y'], got[1]['d']) == (1, 0, 0)
    assert flow.parity_of(0, got[0]['d']) == flow.F, '決めの無い左手は効く'


def test_follow_anchor_source_that_starts_up():
    """寄せる相手（前の譜面・派生の基準）の手の最初の振りが振り上げなら、その手は合わせる（振りの順が全部ずれるのを避ける・
    __main__._first_lift_hands・flow.Style.first_lift_hands）"""
    at = {4.0: {1: (2, 0, 1)}, 4.5: {0: (1, 0, 0)}, 5.0: {0: (1, 0, 1), 1: (2, 0, 0)}}
    assert cli._first_lift_hands(at) == (0.0, 1.0)
    assert cli._first_lift_hands({4.0: {0: (1, 0, 6), 1: (2, 0, 7)}}) == (1.0, 1.0)
    got = _first(_gen(_events(down_second=True), w_first_lift=LIFT, first_lift_hands=(0.0, 1.0)))
    assert flow.parity_of(0, got[0]['d']) == flow.B and flow.parity_of(1, got[1]['d']) == flow.F


def test_derive_head_parity():
    """派生: 曲の頭から最初の組の回までの片手の数の偶奇も基準に戻す（derive.parity_head・keep_parity の head）"""
    assert derive.parity_head([], None) is None
    assert derive.parity_head([{'occ': [(16.0, 24.0), (40.0, 48.0)]}, {'occ': [(8.0, 12.0), (30.0, 34.0)]}]) == 8.0

    class H:
        def __init__(self, beat, hands=1):
            self.beat, self.hands, self.s = beat, hands, 0.5
    before = [H(b) for b in (4.0, 5.0, 6.0, 8.0, 9.0)]
    groups = [{'occ': [(8.0, 10.0), (12.0, 14.0)]}]
    cur = before[:2] + [H(5.5)] + before[2:]   # 頭（拍 8 より前）に片手を 1 つ足した＝偶奇が変わった
    got, n = derive.keep_parity(list(cur), before, groups, None, head=8.0)
    assert n == 1 and sorted(h.beat for h in got) == [4.0, 5.0, 6.0, 8.0, 9.0], '頭の区間で足した片手を抜いて戻す'
    got, n = derive.keep_parity(list(cur), before, groups, None)
    assert n == 0 and len(got) == 6, 'head が無ければ頭は見ない（前と同じ）'


def test_report_line():
    notes = [{'beat': 5.0, 'c': 1, 'x': 1, 'y': 0, 'd': 1}, {'beat': 6.0, 'c': 0, 'x': 2, 'y': 0, 'd': 0},
             {'beat': 7.0, 'c': 1, 'x': 2, 'y': 0, 'd': 0}, {'beat': 8.0, 'c': 3, 'x': 2, 'y': 1, 'd': 0}]
    line = cli._first_line(notes)
    assert line == '- 手ごとの曲の最初のノーツ（振り下ろし側・手が交差しない）: 左 ↑ 列 2 段 0（拍 6）＝振り上げ・手が交差・右 ↓ 列 1 段 0（拍 5）'
    assert cli._first_line([]).endswith('無し')
