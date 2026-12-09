# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""ドラムの種類で両手にする所を決める（automap/drummap.py・compose --drum-map）の約束"""
from automap import derive, drummap
from automap.rhythm import Hit, Onset


def ons(kick=(), snare=(), hihat=(), s=0.8):
    o = lambda k, bs: [Onset(b, b, k, s) for b in bs]
    return {'kick': o('kick', kick), 'snare': o('snare', snare), 'hihat': o('hihat', hihat), 'vocal': [], 'other': [], 'bass': []}


def song(n_bars=8, per_sec=4):
    """1 拍ごとの片手の打点（区間は per_sec 小節ごと）・キックは 1・3 拍目、スネアは 2・4 拍目"""
    hits = [Hit(float(b), 1, b // (4 * per_sec), 0, 'vocal', 0.5) for b in range(n_bars * 4)]
    o = ons(kick=[b for b in range(n_bars * 4) if b % 2 == 0], snare=[b for b in range(n_bars * 4) if b % 2 == 1])
    bars = [4.0 * i for i in range(n_bars)]
    return hits, o, bars


def test_look_kind_order():
    lk = drummap.Look(ons(kick=[0, 1], snare=[1], hihat=[2]))
    assert lk.kind(0) == 'kick' and lk.kind(1) == 'snare' and lk.kind(2) == 'hihat' and lk.kind(3) is None
    assert lk.kind(1 + 1 / 32) == 'snare'   # 1/16 拍以内は同じ所
    assert lk.strength('kick', 1) == 0.0     # スネアも鳴る所はキックの所ではない


def test_moves_doubles_to_kind_and_keeps_counts():
    hits, o, bars = song()
    # 区間の頭（動かさない）と、小節の頭（キック）の両手
    for h in hits:
        if h.beat % 4 == 0:
            h.hands = 2
    before = {si: sum(h.hands == 2 for h in hits if h.sec_i == si) for si in (0, 1)}
    k, cnt, why = drummap.choose_kind(hits, drummap.Look(o), 'x')
    out, rep = drummap.apply(hits, o, bars, 'x')
    after = {si: sum(h.hands == 2 for h in out if h.sec_i == si) for si in (0, 1)}
    assert after == before   # 区間ごとの両手の数は変わらない
    assert rep['kind'] == k
    firsts = {0.0, 16.0}
    assert all(h.hands == 2 for h in out if h.beat in firsts)   # 区間の頭はそのまま
    lk = drummap.Look(o)
    moved = [h for h in out if h.hands == 2 and h.beat not in firsts]
    assert moved and all(lk.strength(k, h.beat) > 0 for h in moved)


def test_snare_song_puts_doubles_on_snare():
    hits, _, bars = song()
    o = ons(kick=[0, 16], snare=[b for b in range(32) if b % 4 in (1, 3)])
    for h in hits:
        if h.beat % 4 == 0:
            h.hands = 2
    k, *_ = drummap.choose_kind(hits, drummap.Look(o), 'x')
    assert k == 'snare'
    out, rep = drummap.apply(hits, o, bars, 'x')
    lk = drummap.Look(o)
    dbl = [h.beat for h in out if h.hands == 2 and h.beat not in (0.0, 16.0)]
    assert len(dbl) == 6 and all(lk.kind(b) == 'snare' for b in dbl)
    assert rep['on_after'] > rep['on_before']


def test_fixed_doubles_and_no_drums():
    hits, _, bars = song()
    hits[5].hands, hits[5].accent = 2, True
    hits[9].hands, hits[9].reentry = 2, True
    hits[13].hands = 2
    out, rep = drummap.apply(hits, ons(), bars, 'x')   # ドラムが無い＝今のまま
    assert rep['kind'] is None and [h.beat for h in out if h.hands == 2] == [5.0, 9.0, 13.0]
    out, rep = drummap.apply(hits, ons(snare=[b for b in range(32) if b % 4 == 3]), bars, 'x')
    assert hits[9].hands == 2   # 途切れの戻りは動かさない（人の ★ の山の音は 2026-11-28 に★の効きと一緒に除いた＝動かしてよい）
    assert sum(h.hands == 2 for h in out) == 3


def test_free_rule():
    """前後 1/2 拍に打点のある所は両手にしない"""
    hits = [Hit(0.0, 1, 0, 0, 'vocal', 0.5), Hit(2.0, 2, 0, 0, 'vocal', 0.5), Hit(3.0, 1, 0, 0, 'vocal', 0.5), Hit(3.25, 1, 0, 0, 'vocal', 0.5)]
    out, rep = drummap.apply(hits, ons(snare=[3.0]), [0.0], 'x')
    assert [h.hands for h in out] == [1, 2, 1, 1]


def test_kind_by_name_when_close():
    hits, o, _ = song()
    lk = drummap.Look(o)
    ks = {drummap.choose_kind(hits, lk, f'曲{i}')[0] for i in range(12)}
    assert ks == {'kick', 'snare'}   # 数が同じなら曲の名前で散る
    assert drummap.choose_kind(hits, lk, '曲1') == drummap.choose_kind(hits, lk, '曲1')


def test_bonus_and_derive_hook():
    o = ons(kick=[0, 2], snare=[1, 2])
    assert drummap.bonus(o, 'kick') == {0: drummap.BONUS[0]}   # 2 拍目はスネアの所
    assert drummap.bonus(o, None) is None
    acc = {1.0: 0.5}
    assert derive._with_bonus(acc, None) is acc
    assert derive._with_bonus(acc, {1.0: 1.0, 2.0: 0.5}) == {1.0: 1.5, 2.0: 0.5}


def test_report_line():
    hits, o, bars = song()
    hits[4].hands = 2
    _, rep = drummap.apply(hits, o, bars, 'x')
    assert 'この曲の両手' in drummap.report_line(rep)
    assert drummap.report_line(None) == ''


def test_same_position_across_bars():
    """区間の中は小節の中の同じ位置を両手に（続けて左右反転の多数決で消えない）"""
    hits = [Hit(float(b), 1, 0, 0, 'vocal', 0.5) for b in range(16)]
    hits[0].hands = 2                       # 区間の頭（キック）＝動かさない
    for b in (4, 8, 12):                    # 小節の頭の両手 3 つ（キック）
        hits[b].hands = 2
    o = ons(kick=[0, 4, 8, 12], snare=[1, 3, 5, 7, 9, 11, 13, 15])
    o['snare'] = [Onset(b, b, 'snare', 0.9 if b % 4 == 1 else 0.6) for b in (1, 3, 5, 7, 9, 11, 13, 15)]
    out, rep = drummap.apply(hits, o, [0.0, 4.0, 8.0, 12.0], 'x')
    assert rep['kind'] == 'snare'
    dbl = sorted(h.beat for h in out if h.hands == 2)
    assert len(dbl) == 4 and 0.0 in dbl
    assert {b % 4 for b in dbl if b} == {1.0}   # 全部 2 拍目（同じ位置）


def test_head_without_drum_moves():
    hits = [Hit(float(b), 1, 0, 0, 'vocal', 0.5) for b in range(8)]
    hits[0].hands = 2                       # 区間の頭だがドラムが無い
    out, rep = drummap.apply(hits, ons(snare=[1, 3, 5, 7]), [0.0, 4.0], 'x')
    assert out[0].hands == 1 and sum(h.hands == 2 for h in out) == 1


def test_remap_moves_copies_together_and_keeps_section_counts():
    """同じ振りの組の回・続けて左右反転のセットは、どの回・セットも一緒に入れ替える（区間ごとの両手の数はそのまま）"""
    from types import SimpleNamespace
    hits = []
    for r0 in (0.0, 16.0):   # 同じ振りの組の 2 回（区間 0 と 1）: 回の頭から 4 拍目（キック）が両手・5 拍目（スネア）が片手
        for k in range(8):
            h = Hit(r0 + 2 + k, 2 if k == 2 else 1, int(r0 // 16), 0, 'vocal', 0.5)
            h.motif = {'key': 'g', 'b0': r0, 'occ': int(r0 // 16), 'auto': True}
            hits.append(h)
    for c0 in (32.0, 36.0):  # 続けて左右反転の 2 セット（区間 2）: セットの頭が両手（ドラム無し）・1 拍目（スネア）が片手
        for k in range(4):
            hits.append(Hit(c0 + k, 2 if k == 0 else 1, 2, 0, 'vocal', 0.5))
    hits.insert(0, Hit(0.0, 1, 0, 0, 'vocal', 0.5))
    hits.insert(0, Hit(-0.0001, 1, 0, 0, 'vocal', 0.5))
    o = ons(kick=[4, 20], snare=[5, 21, 33, 37])
    secs = [SimpleNamespace(b0=0.0), SimpleNamespace(b0=16.0), SimpleNamespace(b0=32.0)]
    before = [sum(h.hands == 2 for h in hits if s.b0 <= h.beat < s.b0 + 16) for s in secs]
    out, rep = drummap.remap(hits, o, secs, [0.0, 4.0, 8.0, 12.0, 16.0, 20.0, 24.0, 28.0, 32.0, 36.0], 'snare', chains=[(32.0, 4.0, 2)])
    after = [sum(h.hands == 2 for h in out if s.b0 <= h.beat < s.b0 + 16) for s in secs]
    assert after == before
    dbl = sorted(h.beat for h in out if h.hands == 2)
    assert dbl == [5.0, 21.0, 33.0, 37.0]


def test_weak_cue_keeps_current():
    """両手の種類がほとんどの打点で鳴る曲（手がかりが弱い）は今の決め方のまま"""
    hits, _, bars = song()
    hits[4].hands = 2
    o = ons(snare=list(range(32)))
    k, cnt, why = drummap.choose_kind(hits, drummap.Look(o), 'x')
    assert k is None and '手がかりが弱い' in why
    out, rep = drummap.apply(hits, o, bars, 'x')
    assert [h.beat for h in out if h.hands == 2] == [4.0] and '今の決め方のまま' in drummap.report_line(rep)


def test_avoid_only_ranges_that_decide_hits():
    """動かさないのは打点・両手そのものを決める指示の区間だけ（intent.hit_ranges）: 置き方・型・速さ・決め・コメントの区間では入れ替える
    （2026-11-28・前は全部の指示の区間で止めた）"""
    from automap import intent
    rs = [{'b0': 0, 'b1': 4, 'set': {'move': 1, 'speed': -1}}, {'b0': 4, 'b1': 8, 'set': {'variant': 2, 'rare': '定番', 'kime': 1}},
          {'b0': 8, 'b1': 12, 'set': {'hands': 1}}, {'b0': 12, 'b1': 16, 'set': {'source': 'bass'}}, {'b0': 16, 'b1': 20, 'set': {'snare': 0}},
          {'b0': 20, 'b1': 24, 'set': {'rest': True}}, {'b0': 24, 'b1': 28, 'set': {'motif': {'group': 'x'}}}, {'b0': 28, 'b1': 32, 'set': {'comment': 'x'}}]
    assert intent.hit_ranges({'ranges': rs}) == [(8.0, 12.0), (12.0, 16.0), (20.0, 24.0), (24.0, 28.0)] and intent.hit_ranges(None) == []
    hits = [Hit(float(b), 1, 0, 0, 'vocal', 0.5) for b in range(16)]
    hits[0].hands = 2                       # 区間の頭（キック）＝動かさない
    for b in (4, 8, 12):                    # 小節の頭の両手（キック）
        hits[b].hands = 2
    o = ons(kick=[0, 4, 8, 12], snare=[1, 3, 5, 7, 9, 11, 13, 15])
    bars = [0.0, 4.0, 8.0, 12.0]
    out, _ = drummap.apply(hits, o, bars, 'x', avoid=intent.hit_ranges({'ranges': rs[:3]}))   # 置き方・型の区間（拍 0〜8）は入れ替える
    dbl = sorted(h.beat for h in out if h.hands == 2)
    assert 4.0 not in dbl and 8.0 in dbl and len(dbl) == 4   # 両手の指示の区間（拍 8〜12）は動かさない
