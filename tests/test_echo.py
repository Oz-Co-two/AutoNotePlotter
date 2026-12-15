# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""続けて左右反転（automap/echo.py・docs/方針.md 6.33）"""
from automap import echo, flow, rhythm


def _mu(n):
    return {'bars': [4.0 * i for i in range(n)], 'lab': {'acc': list(range(n)), 'mel': list(range(n)), 'drum': [0] * n}}


def _hits(pats, s=0.5):
    """小節ごとの打点の位置（拍）→ 打点"""
    return [rhythm.Hit(4.0 * i + off, 1, 0, 0, 'vocal', s) for i, pat in enumerate(pats) for off in pat]


def _free(_):
    return True


def test_the_shortest_repeating_set_is_chosen():
    # 2 拍ごとに同じリズム → 2 拍のセット（4 つ続けて 2 小節）
    hs = _hits([(0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5)] * 4)
    assert echo._chains(hs, _mu(4), _free, echo.UNIFY_DIFF)[0] == (0.0, 2.0, 4)
    # 小節の前と後ろでリズムが違い、小節ごとに同じ → 1 小節のセット
    hs = _hits([(0, 1, 1.5, 3)] * 4)
    assert echo._chains(hs, _mu(4), _free, echo.UNIFY_DIFF)[0] == (0.0, 4.0, 4)
    # 小節ごとにリズムが違い、2 小節ごとに同じ → 2 小節のセット
    hs = _hits([(0, 1, 1.5, 3), (0, 2, 2.5, 3)] * 2)
    assert echo._chains(hs, _mu(4), _free, echo.UNIFY_DIFF)[0] == (0.0, 8.0, 2)


def test_odd_singles_sets_are_not_used_without_odd_ok():
    hs = _hits([(0, 1, 2)] * 4)   # 1 小節の片手の打点が 3＝手を入れ替えた反転はどう割り振っても置けない → 2 小節（6）のセット
    assert echo._chains(hs, _mu(4), _free, echo.UNIFY_DIFF) == [(0.0, 8.0, 2)]
    assert echo._chains(hs, _mu(4), _free, echo.UNIFY_DIFF, odd_ok=True) == [(0.0, 4.0, 4)]


def test_unify_copies_the_rhythm_of_the_set_and_keeps_density():
    # 2 小節目に 1 つ多い打点（2.5）・3 小節目は 1 つ少ない → どのセットも打点の数が真ん中のセットの写し
    hs = _hits([(0, 1, 1.5, 3), (0, 1, 1.5, 2.5, 3), (0, 1.5, 3), (0, 1, 1.5, 3)])
    out, rep = echo.unify(hs, _mu(4), {})
    assert rep['chains'] == [(0.0, 4.0, 4)]
    by = {}
    for h in out:
        by.setdefault(int(h.beat // 4), []).append(round(h.beat % 4, 3))
    assert all(tuple(v) == (0, 1, 1.5, 3) for v in by.values())
    assert rep['added'] == 1 and rep['removed'] == 1


def test_unify_makes_odd_sets_even_by_doubling_a_roomy_hit():
    hs = _hits([(0, 1, 2)] * 4)
    out, rep = echo.unify(hs, _mu(4), {})
    assert rep['doubled'] == 1 and rep['chains'] == [(0.0, 4.0, 4)]
    for i in range(4):   # どのセットも同じ所が両手（片手の打点が偶数）
        bar = [h for h in out if 4 * i <= h.beat < 4 * i + 4]
        assert sum(h.hands == 1 for h in bar) % 2 == 0
        assert [h.hands for h in bar] == [h.hands for h in out if 0 <= h.beat < 4]


def _sung_sets(sound, pats=((0, 1, 2, 3), (0, 0.5, 1, 2, 3))):
    """1 小節目はドラムの打点・2 小節目はそれに歌の言葉（半拍）が 1 つ多い。sound＝1 小節目の同じ位置で何か鳴っているか"""
    hs = [rhythm.Hit(4.0 * i + off, 1, 0, 0, 'vocal' if off % 1 else 'kick', 0.9) for i, pat in enumerate(pats) for off in pat]
    on = lambda b, k: rhythm.Onset(b, b, k, 0.9, 60.0, 0.3)
    ons = {'vocal': [on(h.beat, 'vocal') for h in hs if h.src == 'vocal'], 'kick': [on(h.beat, 'kick') for h in hs if h.src == 'kick'],
           'other': [on(0.5, 'other')] if sound else []}
    out, rep = echo.unify(hs, _mu(2), ons, keep=[(0.0, 4.0, 2)])
    by = [tuple(round(h.beat - 4 * i, 3) for h in out if 4 * i <= h.beat < 4 * i + 4) for i in range(2)]
    return by, out, rep


def test_unify_keeps_clear_words_by_adding_them_to_every_set(monkeypatch):
    """型（打点の少ないセット）に無いはっきりした歌の打点は、消さずに型へ足す＝どのセットにも打つ（リズムはそろったまま・2026-12-11）"""
    by, out, rep = _sung_sets(sound=True)
    assert by[0] == by[1] == (0, 0.5, 1, 2, 3) and rep['removed'] == 0 and rep['added'] == 1
    for i in range(2):   # 片手の打点は偶数のまま（奇数だと手を入れ替えた反転を置けない）・どのセットも同じ所が両手
        assert sum(h.hands == 1 for h in out if 4 * i <= h.beat < 4 * i + 4) % 2 == 0
    assert [h.hands for h in out if h.beat < 4] == [h.hands for h in out if h.beat >= 4]
    by, _, rep = _sung_sets(sound=False)            # 1 小節目のその位置で何も鳴っていない: 音の無い所には打たない（前と同じく型の写し）
    assert by[0] == by[1] == (0, 1, 2, 3) and rep['removed'] == 1
    by, _, _ = _sung_sets(sound=True, pats=((0, 2), (0, 0.5)))   # 打点どうしの間がどのセットより近くはならない所（0.5 拍）だけ足す
    assert by[0] == by[1] and 0.5 in by[0]
    monkeypatch.setattr(echo, 'KEEP_SUNG', False)   # 切ると前と同じ
    by, _, rep = _sung_sets(sound=True)
    assert by[0] == by[1] == (0, 1, 2, 3) and rep['removed'] == 1


def test_sung_positions_stay_as_far_apart_as_the_sets_are():
    """型に足す歌の位置は、セットの打点どうしの一番近い間より近くしない（静かな所・1/3 拍の所で詰まらない）"""
    h = lambda p: rhythm.Hit(p / echo.GRID, 1, 0, 0, 'vocal', 0.9)
    u0, u1 = {0: h(0), 96: h(96)}, {48: h(48), 144: h(144)}
    yes = lambda *a: True
    assert sorted(echo._sung([u0, u1], 0, yes, yes)) == []              # 間は 2 拍ずつ: 1 拍の所には足さない
    assert sorted(echo._sung([u0, {48: h(48), 96: h(96), 144: h(144)}], 0, yes, yes)) == [48, 144]   # 1 拍ごとのセットがあれば足す
    assert sorted(echo._sung([u0, {48: h(48), 96: h(96)}], 0, lambda x: False, yes)) == []           # 歌でない打点は足さない


def test_unify_leaves_user_ranges_and_motif_hits():
    hs = _hits([(0, 1, 1.5, 3), (0, 1, 1.5, 2.5, 3)] * 2)
    out, rep = echo.unify(hs, _mu(4), {}, avoid=[(0.0, 16.0)])
    assert rep['chains'] == [] and [h.beat for h in out] == [h.beat for h in hs]
    for h in hs:
        h.motif = {'group': 'g'}
    out, rep = echo.unify(hs, _mu(4), {})
    assert rep['chains'] == []


def test_flow_places_the_next_set_as_the_hand_swapped_mirror():
    hs = _hits([(0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5)] * 2 + [(0, 1, 1.5, 3)] * 4)
    mu = _mu(6)
    hs, rep = echo.unify(hs, mu, {})
    ev = [flow.Event(h.beat, h.beat * 0.5, h.hands) for h in hs]
    pl = echo.plan(ev, mu, rep['chains'])
    assert pl['marked'] >= 20 and {U for _, U, _ in pl['chains']} == {2.0, 4.0}
    notes, _ = flow.generate(ev, flow.Style(seed=1, w_same_hand=1.0))
    ok, tot = echo.check(ev, notes)
    assert tot == pl['marked'] and ok >= 0.9 * tot


def test_plan_without_chains_marks_only_same_beats_with_the_same_hands():
    hs = _hits([(0, 0.75, 1.5, 3, 3.5), (0, 0.75, 1.5, 2.5, 3, 3.5)])
    ev = [flow.Event(h.beat, h.beat * 0.5, h.hands) for h in hs]
    ev[0].hands = 2   # 1 つ目のセットの頭は両手・2 つ目は片手 → そこには付けない・1 つ目に無い拍（6.5）も付けない
    pl = echo.plan(ev, _mu(2))
    assert pl['chains'] == [(0.0, 4.0, 2)]
    assert sorted(e.beat for e in ev if e.echo) == [4.75, 5.5, 7.0, 7.5]


def test_chains_stay_inside_a_repeat_model_or_outside_all_repeat_ranges():
    # 同じ音楽の区間: 手本 拍 0〜16・写す側 拍 32〜48
    ok = echo._span_ok([[(0.0, 16.0), (32.0, 48.0)]])
    assert ok(0, 8) and ok(8, 16) and ok(16, 32)
    assert not ok(8, 24) and not ok(30, 34) and not ok(32, 40)   # 手本の境目をまたぐ・写す側にかかる
    hs = _hits([(0, 1, 1.5, 3)] * 12)
    _, rep = echo.unify(hs, _mu(12), {}, regions=[[(0.0, 8.0), (32.0, 40.0)]])
    for s, U, k in rep['chains']:
        assert (s + U * k <= 8 + 1e-6) or (s >= 8 - 1e-6 and s + U * k <= 32 + 1e-6) or s >= 40 - 1e-6


def test_short_sets_lead_with_one_hand_and_the_next_set_mirrors_with_the_other():
    hs = _hits([(0, 1, 2, 3)] * 4)   # 2 拍のセット（片手の打点 2・1 拍おき）
    mu = _mu(4)
    hs, rep = echo.unify(hs, mu, {})
    ev = [flow.Event(h.beat, h.beat * 0.5, h.hands) for h in hs]
    pl = echo.plan(ev, mu, rep['chains'])
    assert pl['lead'] and all(e.erun is not None for e in ev if e.beat < 2) and not any(e.erun for e in ev if e.echo)
    notes, _ = flow.generate(ev, flow.Style(seed=1, w_same_hand=1.0))
    ok, tot = echo.check(ev, notes)
    assert ok >= 0.9 * tot
    hand = {n['beat']: n['c'] for n in notes}
    for s in (0, 4, 8, 12):   # 2 拍ずつ 右右｜左左（か 左左｜右右）
        assert hand[s] == hand[s + 1] and hand[s + 2] == hand[s + 3] and hand[s] != hand[s + 2]
    # 片手で続けて振れない速さ（間合いが handoff.G_MIN 未満）は片手にしない
    ev = [flow.Event(h.beat, h.beat * 0.1, h.hands) for h in hs]
    assert not echo.plan(ev, mu, rep['chains'])['lead']
