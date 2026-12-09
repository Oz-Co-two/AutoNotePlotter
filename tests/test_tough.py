# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""振りにくさの段（2026-11-26 利用者「振りにくさのつまみ（−2〜+3）」・docs/方針.md 6.40）: flow.TOUGH・Event.tough（段 0・None は調整無し＝
前と 1 ビットも同じ答え）・compose --tough・区間の指示 set.tough（曲の段からの差）・決め（kime.choose の tough）・報告の行・自動の同じ振りの
組を壊さない区間（__main__._user_avoid）。"""
import random
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from automap import flow, intent, kime, rhythm  # noqa: E402
from automap import __main__ as cli  # noqa: E402
from test_place_rules import _gen, _style  # noqa: E402


def _events(seed=3, n=260, doubles=0.3):
    rnd = random.Random(seed)
    spb = 60.0 / 129
    beat, evs, gid, cyc = 4.0, [], -1, None
    for i in range(n):
        if i % 16 == 0:
            gid += 1
            r = [(rnd.randrange(1, 4), rnd.randrange(3), rnd.randrange(8)) for _ in range(rnd.randint(2, 4))]   # 右手の型（左手は左右反転）
            cyc = {1: r, 0: [(3 - x, y, flow.MIRROR_D[d]) for x, y, d in r]}
        evs.append(flow.Event(round(beat, 6), beat * spb, 2 if rnd.random() < doubles else 1, gid, cyc))
        beat += rnd.choice((0.5, 0.5, 1.0, 0.75))
    return evs


def _ease_style():
    """作り直しの既定（__main__.EASE_TOP_DOWN・EASE_TOP_AGAIN）を入れた Style＝段 0 の物差し"""
    st = _style()
    st.row_cost = {flow.F: (0.0, 0.1, 0.2 + cli.EASE_TOP_DOWN), flow.B: st.row_cost[flow.B]}
    st.w_top_again *= cli.EASE_TOP_AGAIN
    return st


def _rates(notes):
    """(45° の曲がり, 90° 以上の曲がり, 両手同時の段違い, 上の段の振り下ろし) の割合"""
    by = {}
    t45 = t90 = n = top = 0
    last = {}
    for x in sorted(notes, key=lambda x: (x['beat'], x['c'])):
        by.setdefault(x['beat'], {})[x['c']] = x
        p = last.get(x['c'])
        if p is not None:
            dev = 180 - flow.angle_between(p['d'], x['d']) if p['d'] < 8 and x['d'] < 8 else 0
            t45 += 22 < dev <= 67
            t90 += dev > 67
        n += 1
        top += x['y'] == 2 and flow.parity_of(x['c'], x['d']) == flow.F
        last[x['c']] = x
    pairs = [v for v in by.values() if len(v) == 2]
    return t45 / n, t90 / n, sum(v[0]['y'] != v[1]['y'] for v in pairs) / max(1, len(pairs)), top / n


def test_tough_zero_and_none_are_the_same_answer():
    """段 0 と None は調整無し（同じ答え）・段のある打点だけ変わる"""
    a = _gen(_events(), _ease_style())
    evs = _events()
    for e in evs:
        e.tough = 0
    assert _gen(evs, _ease_style()) == a
    for e in evs:
        e.tough = 2
    assert _gen(evs, _ease_style()) != a


def test_tough_levels_move_the_features():
    """−2 は 45° の曲がり・両手同時の段違いが少なく、+2・+3 は 90° 以上の曲がりと段違いが多い・+3 は上の段の振り下ろしも少し"""
    got = {}
    for k in (-2, 0, 2, 3):
        evs = _events()
        for e in evs:
            e.tough = k
        got[k] = _rates(_gen(evs, _ease_style()))
    assert got[-2][0] < got[0][0] and got[-2][2] < got[0][2]
    assert got[2][1] >= got[0][1] and got[2][2] > got[0][2] and got[3][1] >= got[2][1]
    assert got[3][3] >= got[0][3]


def _box_rates(tmp_path, filt=True):
    """手本の箱（配置の段つきの作り物の表・automap/melody.py の apply）の小節の型で流れの計算をした時の段ごとの割合
    {段: (45°, 90° 以上, 両手同時の段違い, 上の段の振り下ろし)}（filt＝False は箱を段で絞らない＝前の作り）"""
    from automap import form, melody
    from test_melody import _drum_song, _lib, _lv_rows, _lv_table, A
    p = _lv_table(tmp_path, f'lv{int(filt)}.sqlite', _lv_rows(800))
    blocks, mu, hits, ons, bgd = _drum_song(24)
    spb = 60.0 / 129
    got = {}
    try:
        for k in (-2, 0, 2):
            g = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 7, p, bpm=129, ons=ons,
                             tough={h.beat: k for h in hits} if filt else None, tough0=k)[0]
            evs = []
            for h in hits:
                i = int(h.beat // 4)
                gid, cyc, _ = g[i]
                e = flow.Event(h.beat + 4.0, (h.beat + 4.0) * spb, h.hands, gid, cyc)
                e.tough = k or None
                evs.append(e)
            got[k] = _rates(_gen(evs, _ease_style()))
    finally:
        melody.forget()
    return got


def test_box_tough_moves_the_features(tmp_path):
    """手本の箱がある時も段の表の向きに動く（2026-11-28・箱を段で絞る＝melody.apply の tough）: −2 は 45° の曲がり・両手同時の段違いが 0 より
    少なく、+2 は多い・+2 は 90° 以上の曲がりが 0 より少なくない。段で絞らない箱より −2 の 45° の曲がりが少ない（箱の型が段に逆らわない）"""
    got = _box_rates(tmp_path)
    assert got[-2][2] < got[0][2] < got[2][2] and got[-2][0] < got[0][0] < got[2][0]
    assert got[2][1] >= got[0][1]
    raw = _box_rates(tmp_path, filt=False)
    assert got[-2][0] < raw[-2][0]


def _hit(b, mods=None, kept=False):
    h = rhythm.Hit(b, 1, 0, 0, 'drum', 1.0)
    if mods:
        h.mods = mods
    if kept:
        h.kept = True
    return h


def test_mark_tough_song_plus_section_clamped():
    """打点の段＝曲の段＋区間の差（−2〜+3 に）・0 は None・残したノーツと --no-ease（曲の段 None）は付けない"""
    hits = [_hit(4.0), _hit(5.0, {'tough': 2}), _hit(6.0, {'tough': -3}), _hit(7.0, {'tough': 3}), _hit(8.0, kept=True)]
    evs = [flow.Event(h.beat, h.beat * 0.5, 1, mods=getattr(h, 'mods', None)) for h in hits]
    cli._mark_tough(evs, hits, 2)
    assert [e.tough for e in evs] == [2, 3, -1, 3, None]
    cli._mark_tough(evs, hits, 0)
    assert [e.tough for e in evs] == [None, 2, -2, 3, None]
    cli._mark_tough(evs, hits, None)
    assert all(e.tough is None for e in evs)
    assert cli._tough_level(SimpleNamespace(ease=True, tough=7)) == 3 and cli._tough_level(SimpleNamespace(ease=False, tough=2)) is None


def test_tough_is_a_place_instruction_and_tough_only_ranges_keep_repeats():
    """set.tough は置き方の指示（intent.PLACE＝打点の mods・同じ振りの形・派生も同じ道）。振りにくさだけの区間は自動の同じ振りが避けない"""
    assert 'tough' in intent.PLACE
    assert intent.tough_of({'tough': 2}) == 2 and intent.tough_of({'tough': 0}) is None and intent.tough_of({'tough': 9}) == 3
    assert intent.tough_of({'tough': True}) is None and intent.tough_of({}) is None
    it = {'ranges': [{'b0': 0, 'b1': 8, 'set': {'tough': 2}}, {'b0': 8, 'b1': 16, 'set': {'tough': -1, 'comment': 'x'}},
                     {'b0': 16, 'b1': 24, 'set': {'tough': 1, 'amount': 1}}, {'b0': 24, 'b1': 32, 'set': {'open': 1}},
                     {'b0': 32, 'b1': 40, 'set': {'tough': 0}}]}
    assert cli._user_avoid(it) == [(16.0, 24.0), (24.0, 32.0), (32.0, 40.0)]
    line = cli._tough_line(SimpleNamespace(), it, 1)
    assert line.startswith(cli.TOUGH_LINE + '曲の段 +1') and '拍 0〜8 は +3' in line and '拍 8〜16 は 0' in line
    assert cli._tough_line(SimpleNamespace(), it, None) == cli.TOUGH_LINE + '段を使わない（--no-ease＝前の作り）'


def test_group_tough_spreads_over_the_group():
    """自動の同じ振りの組の回にかかる差は組の全部の回の同じ所に（写す側だけに付けても手本に効く・回どうしで違えば大きい方）。
    _mark_tough は区間の差の代わりにそれを読む。組にかからない打点は触らない"""
    groups = [{'occ': [(0.0, 8.0), (16.0, 24.0)]}]
    hits = [_hit(b) for b in (1.0, 5.0, 10.0, 17.0, 21.0)]
    it = {'ranges': [{'b0': 16, 'b1': 20, 'set': {'tough': 2}}, {'b0': 4, 'b1': 8, 'set': {'tough': -1}}]}
    assert cli._group_tough(hits, groups, it) == 4
    assert [getattr(h, 'tough_g', None) for h in hits] == [2, -1, None, 2, -1]
    evs = [flow.Event(h.beat, h.beat * 0.5, 1) for h in hits]
    cli._mark_tough(evs, hits, 1)
    assert [e.tough for e in evs] == [3, None, 1, 3, None]
    hits2 = [_hit(b) for b in (1.0, 17.0)]
    assert cli._group_tough(hits2, groups, {'ranges': [{'b0': 0, 'b1': 8, 'set': {'amount': 1}}]}) == 0
    assert not any(hasattr(h, 'tough_g') for h in hits2) and cli._group_tough(hits2, [], it) == 0


def test_tough_changes_do_not_split_repeat_groups():
    """前の譜面に寄せる時、振りにくさの差だけの変化は組を分けない（_prev_groups の touch に入れない・tough に）。段が変わった所にかかる組は
    全部の回を自由に作る所へ（_tough_free）"""
    prev = {'ranges': [{'b0': 8, 'b1': 16, 'set': {'amount': 1}}], 'line': []}
    cur = {'ranges': [{'b0': 8, 'b1': 16, 'set': {'amount': 1, 'tough': 2}}, {'b0': 32, 'b1': 40, 'set': {'tough': -1}}], 'line': []}
    (pw, pt), (cw, ct) = intent.split_tough(prev), intent.split_tough(cur)
    assert intent.changed_ranges(pw, cw)[0] == [] and intent.changed_ranges(pt, ct)[0] == [(8.0, 16.0), (32.0, 40.0)]
    assert cw['ranges'] == prev['ranges'] and ct['ranges'][1] == {'b0': 32, 'b1': 40, 'set': {'tough': -1}}
    assert intent.tough_at(cur, 33) == -1 and intent.tough_at(cur, 20) is None
    anc = {'at': {1.0: {}}, 'free': [(32.0, 40.0)], 'what': []}
    n = cli._tough_free(anc, {'tough': [(32.0, 40.0)]}, [{'occ': [(0.0, 8.0), (32.0, 40.0)]}, {'occ': [(48.0, 52.0), (60.0, 64.0)]}])
    assert n == 2 and anc['free'] == [(0.0, 8.0), (32.0, 40.0)] and '振りにくさを変えた組の回' in anc['what'][0]
    assert cli._tough_free({'free': []}, {'tough': [(32.0, 40.0)]}, [{'occ': [(32.0, 40.0)]}]) == 0   # 前の譜面に寄せない時は何もしない


def test_tough_steps_are_the_same_on_both_sides():
    """段の一覧は画面（automap/library_setting.TOUGH_STEPS・軽い部品）と作る側（flow.TOUGH＝段 0 は表に無い）で同じ。区間の差の選び
    （TOUGH_DIFF）は作る側がそのまま受ける・端で止める所も同じ（段を足す・外す時は両方を直す）"""
    from automap import library_setting as LS
    assert tuple(sorted(set(flow.TOUGH) | {0})) == tuple(LS.TOUGH_STEPS) == tuple(range(flow.TOUGH_MIN, flow.TOUGH_MAX + 1))
    assert set(LS.TOUGH_TEXT) == set(LS.TOUGH_STEPS) and all(intent.tough_of({'tough': d}) == d for d in LS.TOUGH_DIFF)
    assert all(flow.tough_clamp(v) == LS.tough_of(v) for v in (-9, -2, -1, 0, 1, 2, 3, 9))


def test_compose_cli_takes_negative_tough(monkeypatch):
    """--tough -1 のように 2 つの引数で負の段を渡せる（画面・展開の派生がこう渡す・0 の時は引数なし＝既定 0）。派生（--derive-from）も同じ"""
    got = []
    monkeypatch.setattr(cli, 'cmd_compose', lambda a: got.append(a))
    cli.main(['compose', 'x.nlmf', '--stems', 'y', '--form', '--style', '--tough', '-1'])
    cli.main(['compose', 'x.nlmf', '--stems', 'y', '--diff', 'Hard', '--derive-from', 'ExpertPlus', '--ratio', '0.6', '--tough', '-2'])
    cli.main(['compose', 'x.nlmf', '--stems', 'y', '--tough', '3'])
    cli.main(['compose', 'x.nlmf', '--stems', 'y'])
    assert [g.tough for g in got] == [-1, -2, 3, 0] and got[1].derive_from == 'ExpertPlus'
    assert [cli._tough_level(g) for g in got] == [-1, -2, 3, 0]


def test_kime_tough_counts_and_top():
    """段 +2 から決めの数・間を増やす（TOUGH_SEC_PER・TOUGH_APART）・+3 の所は上の段の振り下ろしのある型も候補"""
    assert kime.TOUGH_SEC_PER < kime.SEC_PER and kime.TOUGH_APART < kime.MIN_APART
    once = [{'seq': [[3, 0, 1], [3, 2, 0], [2, 0, 1], [2, 2, 0]], 'freq': kime.TIERS[0]},
            {'seq': [[3, 2, 1], [3, 0, 0], [2, 2, 1], [2, 0, 0]], 'freq': kime.TIERS[0]}]
    assert len(kime._candidates(once, True)[kime.TIERS[0]]) == 1 and len(kime._candidates(once, False)[kime.TIERS[0]]) == 2


def _sign(v):
    return (v > 1e-9) - (v < -1e-9)


def test_tough_guide_matches_the_weights():
    """画面の段の表（library_setting.TOUGH_GUIDE）の升の向き（減らす・同じ・増やす）が、作る側の重み（flow.TOUGH・kime の段）から導いた向きと同じ。
    段 0 の列は全部「同じ」（base・off）・段は TOUGH_STEPS の全部・/api/library の形（tough_guide）も同じ中身"""
    from automap import library_setting as LS
    kind_dir = {'less': -1, 'base': 0, 'off': 0, 'more': 1, 'on': 1}
    zero = {'k45': 1.0, 'k90': 1.0, 'k135': 1.0, 'ktr': 1.0, 'ktop': 1.0, 'prow': 0.0, 'topdn': 0.0, 'strain': 0.0, 'kskew': 1.0, 'kside': 1.0}
    want = {   # 行 → 段の重みから導く向き（段 0 との違い）
        'move': lambda t, k: _sign(1 - t['ktr']), 'turn90': lambda t, k: _sign(1 - t['k90']), 'topdn': lambda t, k: _sign(-t['topdn']),
        'topagain': lambda t, k: _sign(1 - t['ktop']), 'prow': lambda t, k: _sign(-t['prow']), 'strain': lambda t, k: _sign(-t['strain']),
        'skew': lambda t, k: _sign(1 - t['kskew']), 'side': lambda t, k: _sign(1 - t['kside']),
        'kime': lambda t, k: 1 if k >= kime.TOUGH_MORE_FROM else 0}
    assert [r['key'] for r in LS.TOUGH_GUIDE] == list(want), '表の行と確かめる行が同じ'
    assert all(set(t) == set(zero) for t in flow.TOUGH.values())
    for r in LS.TOUGH_GUIDE:
        assert set(r['cells']) == set(LS.TOUGH_STEPS), r['key']
        for k in LS.TOUGH_STEPS:
            c = r['cells'][k]
            assert c[0] in LS.TOUGH_KINDS and c[1], (r['key'], k)
            got = kind_dir[c[0]]
            exp = want[r['key']](flow.TOUGH.get(k, zero), k)
            assert got == exp, f'{r["name"]} の段 {k:+d}: 表は {c[0]}（{c[1]}）・重みからは {exp:+d}'
        if r['key'] in ('skew', 'side'):   # 段 0 で入れない物は「入れない・避ける」（off）
            assert r['cells'][0][0] == 'off'
    assert kime.TOUGH_TOP_FROM == 3 and '上の段の振り下ろし' in LS.TOUGH_GUIDE[-1]['cells'][3][2]
    g = LS.tough_guide()
    assert [x['key'] for x in g['rows']] == list(want) and set(g['rows'][0]['cells']) == {str(k) for k in LS.TOUGH_STEPS}
    assert all(len(c) == 3 for x in g['rows'] for c in x['cells'].values())


# 段の表（TOUGH_GUIDE）の行 → 段の短い説明で探す言葉（使う人の言葉・表の行の名前の短い形）
_TOUGH_WORD = {'move': '移動', 'turn90': '大きな曲がり', 'topdn': '上の段の振り下ろし', 'topagain': '上の段が続く', 'prow': '高さ',
               'strain': '手首の苦しい斜め', 'skew': '斜めのずれ', 'side': '横の振り', 'kime': '決め'}


def _tough_text_misses(texts):
    """段ごとの短い説明 {段: 字} が段の表と食い違う所の一覧: 0 に近い隣の段（+1 は 0・+3 は +2・−2 は −1）から升（種類と字）が変わる行は、
    その段の説明にその行の言葉が出る（説明は「+2 に加えて」のように隣の段に足す形＝変わらない行は言わなくてよい）・段 0 の説明は段 0 で
    入れない行（off）を言う。字の強さ（少し・もっと）までは縛らない"""
    from automap import library_setting as LS
    miss = []
    for k in LS.TOUGH_STEPS:
        near = None if k == 0 else (k - 1 if k > 0 else k + 1)
        for r in LS.TOUGH_GUIDE:
            c = r['cells'][k]
            need = c[0] == 'off' if near is None else c[:2] != r['cells'][near][:2]
            if need and _TOUGH_WORD[r['key']] not in texts[k]:
                was = '' if near is None else f'{r["cells"][near][1]} → '
                miss.append(f'段 {k:+d} の説明「{texts[k]}」に「{r["name"]}」（表は {was}{c[1]}）が無い')
    return miss


def test_tough_tip_follows_the_guide():
    """段のボタンに重ねた時の短い説明（library_setting.TOUGH_TIP・/api/library の tough_tip）が段の表（TOUGH_GUIDE）と食い違わない
    （2026-11-27 に −1 の「上の段が続く」・+1 の「大きな曲がり」・+3 の「大きな曲がり・手首の苦しい斜めをもっと」が抜けていた）"""
    from automap import library_setting as LS
    assert [r['key'] for r in LS.TOUGH_GUIDE] == list(_TOUGH_WORD), '表に行を足したら、説明で探す言葉（_TOUGH_WORD）にも足す'
    assert set(LS.TOUGH_TIP) == set(LS.TOUGH_STEPS) and all(LS.TOUGH_TIP.values())
    assert _tough_text_misses(LS.TOUGH_TIP) == []


def test_tutorial_tough_table_follows_the_guide():
    """チュートリアル（docs/tutorial.md 7 章の「振りにくさ」）の段の表「| +1 少し動く | どうなるか |」も、画面の説明と同じ決まりで段の表に合う"""
    from automap import library_setting as LS
    lines = (ROOT / 'docs' / 'tutorial.md').read_text(encoding='utf-8').splitlines()
    texts = {}
    for k in LS.TOUGH_STEPS:
        head = f'| {("+" if k > 0 else "−" if k < 0 else "")}{abs(k)} {LS.TOUGH_TEXT[k]} | '
        rows = [ln[len(head):] for ln in lines if ln.startswith(head)]
        assert len(rows) == 1, f'チュートリアルに段の表の行「{head}…」が 1 つだけある'
        texts[k] = rows[0]
    assert _tough_text_misses(texts) == []


def test_tough_guide_reaches_the_screen():
    """/api/library に段の表（tough_guide）が入る（ライブラリの窓・取り込みの基本設定・展開の窓が同じ表を描く）"""
    sys.path.insert(0, str(ROOT / 'app'))
    import library as AL
    from automap import library_setting as LS
    assert AL.tough_info()['tough_guide'] == LS.tough_guide()
