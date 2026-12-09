# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""自動の同じ振り（同じ音楽の区間）の手本の回の入り（2026-11-28・docs/方針.md 6.49）: 新しい作り（手本の箱）の基準でも、手本の入りで両手の
振りの向きのそろい方を合わせ（_motif_breath の model_heads）、入りの 1 小節はやり直しの減点を重くしない（_reset_rule の RESET_BOX_HEAD）。
前は手本の区間を丸ごと片手で振る形を選び、左右反転の回がもう片方の手の長い片手の区間として写した（片手だけの続き 4〜14 秒）"""
from automap import flow, rhythm
import automap.__main__ as cli


def _hit(b, motif=None, kept=False):
    h = rhythm.Hit(b, 1, 0, 0, 'vocal', 0.8)
    if motif is not None:
        h.motif = motif
    if kept:
        h.kept = True
        h.fix = {}
    return h


def _rows():
    """(拍, 同じ振りの印)…: 自動の組の手本の回（拍 8〜）・写す側（拍 24〜）・利用者の同じ振りの手本（拍 40〜）・印の無い打点"""
    auto0 = {'key': '自動1', 'group': '自動1', 'auto': True, 'occ': 0, 'b0': 8.0}
    auto1 = dict(auto0, occ=1, b0=24.0)
    user0 = {'key': 'X', 'group': 'X', 'occ': 0, 'b0': 40.0}
    return ([(b, None) for b in (2.0, 6.0)] + [(8.0 + i, auto0) for i in range(8)] + [(24.0 + i, auto1) for i in range(4)]
            + [(40.0 + i, user0) for i in range(6)])


def _events(rows):
    hits = [_hit(b, m) for b, m in rows]
    return hits, [flow.Event(b, b * 0.5, 1) for b, _ in rows]


def test_reset_rule_leaves_the_auto_model_head_light():
    """手本の箱の基準: 自動の組の手本の回の入りから RESET_BOX_HEAD 拍（拍 8〜11）だけ Style のまま（W_RESET）・その後ろの手本は RESET_BOX_W・
    写す側は今まで通り Style のまま・利用者の同じ振りの手本は入りも RESET_BOX_W。返り値＝手本の入りも合わせる（model_heads）"""
    rows = _rows()
    hits, events = _events(rows)
    fst = flow.Style()
    assert cli._reset_rule(hits, events, fst, None, True) is True
    got = {b: ev.reset_w for (b, _), ev in zip(rows, events)}
    assert cli.RESET_BOX_HEAD == 4.0
    assert [got[8.0 + i] for i in range(8)] == [None] * 4 + [cli.RESET_BOX_W] * 4
    assert all(got[24.0 + i] is None for i in range(4))                            # 写す側
    assert all(got[40.0 + i] == cli.RESET_BOX_W for i in range(6))                 # 利用者の同じ振りの手本
    assert got[2.0] == got[6.0] == cli.RESET_BOX_W
    # 残したノーツ・前の譜面に寄せる打点は今まで通り Style のまま
    hits, events = _events(rows)
    hits[0].kept = True
    events[1].anchored = True
    cli._reset_rule(hits, events, flow.Style(), None, True)
    assert events[0].reset_w is None and events[1].reset_w is None


def test_reset_rule_old_build_and_derive_are_unchanged():
    """前の作り（手本の箱なし）: 打点ごとの重みは付けず、手本の入りも合わせない（前と 1 ビットも同じ答え）。派生: Style の重みを上げるだけで
    打点ごとの重みは付けない・手本の入りは前から合わせる"""
    from automap import derive
    rows = _rows()
    hits, events = _events(rows)
    fst = flow.Style()
    w0 = fst.w_reset
    assert cli._reset_rule(hits, events, fst, None, False) is False
    assert fst.w_reset == w0 and all(ev.reset_w is None for ev in events)
    fst = flow.Style()
    assert cli._reset_rule(hits, events, fst, {'bars_got': None}, True) is True
    assert fst.w_reset == max(w0, derive.W_RESET) and all(ev.reset_w is None for ev in events)


def _stream(model):
    """片手の打点（半拍ごと・左右交互）の後に 2.5 拍の間を置いて、同じ振りの手本の回（拍 10〜12）。gen は流れの計算の結果の代わり:
    手はそれぞれ振り下ろし・振り上げを交互にし、手本の回の入りだけ左手の向きを 1 つ飛ばす（間で振りの順をやり直した形）→ (hits, events, gen)"""
    beats = [i * 0.5 for i in range(16)] + [10.0 + i * 0.5 for i in range(5)]
    hits, events, gen, nxt = [], [], [], {0: 1, 1: 1}
    for k, b in enumerate(beats):
        m = dict(model, b0=10.0) if b >= 10.0 else None
        hits.append(_hit(b, m))
        events.append(flow.Event(b, b * 0.5, 1))
        c = k % 2
        if b == 10.0:   # 手本の入り（左手の最初の振り）で、やり直し（前の振りと同じ向きを続ける）
            nxt[c] = 1 - nxt[c]
        gen.append({'beat': b, 'c': c, 'x': 1 + c, 'y': 0, 'd': nxt[c]})
        nxt[c] = 1 - nxt[c]
    return hits, events, gen


def test_motif_breath_matches_the_auto_model_head():
    """model_heads: 自動の組の手本の回の入りで両手のそろい方が直前と合わない（間で振りの順をやり直した）なら、入りの前に打点を足して合わせる。
    model_heads なし（前の作りの基準）と、利用者の同じ振りの手本（auto でない）は今まで通り触らない"""
    auto = {'key': '自動1', 'group': '自動1', 'auto': True, 'occ': 0}
    hits, events, gen = _stream(auto)
    assert cli._motif_breath(hits, events, gen, {}) == ([], [])
    hits, events, gen = _stream(auto)
    cut, add = cli._motif_breath(hits, events, gen, {}, model_heads=True)
    assert (cut, add) == ([], [9.0]) and len(hits) == len(events) == 22
    hits, events, gen = _stream({'key': 'X', 'group': 'X', 'occ': 0})
    assert cli._motif_breath(hits, events, gen, {}, model_heads=True) == ([], [])
