# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""くり返しのセット（compose --rep-sets・automap/rep_detect.py・nest.py・docs/方針.md 6.50）。作り物の特徴・打点・曲だけ（他人の曲・譜面は使わない）:
- 検出（rep_detect.detect）: 4 小節の旋律が 2 回くり返す所を 1 つの続きに・2 回目の終わりの 1 小節だけ違う所は「切った続き」（cut 4 拍）に
- セットの組み方（nest.unit_roles・role）: 元・逆｜新・新の逆…・奇数の余りは直前の左右逆
- 使い方（nest.plan）: 組の外の続き・切った続きの組（cut・ccut・CUT）・打点をそろえる時の切った終わり（nest.align）
- リズムそろえの空き（echo.HOLE）: 型のセットの 2.5 拍以上の空きの中のほかのセットの打点は残す（片手が奇数なら一番弱い 1 つを抜く）
- 引数なしでは前と同じ: compose の後に切り替えが戻る・作り方の字（make_mark）
- 作り直しの道（作り物の曲・tests/test_compose_regen の曲と同じ作り）: 全部作り直した後の「変えた所だけ」・休みを足して外す・区間だけ・
  前の作りの譜面に新しい作り（寄せない）"""
import json
import shutil
import time

import numpy as np
import pytest

from automap import __main__ as cli
from automap import echo, make_mark, nest, nlmf, rep_detect as RD, repeat, rhythm
import test_compose_regen as CR

RS = ('--rep-sets',)


# ---------- 検出（作り物の特徴） ----------

def _feat(bars, cut_last=False):
    """1/4 拍の升の特徴を直に作る: 拍ごとの歌の音名（vc・どの升も鳴っている）。小節 i の拍 j の音名は (5i+7j) mod 12（どのずらしでも全部は
    合わない＝合うのは下の写しだけ）。小節 8〜11 が小節 4〜7 の 2 回目（cut_last なら 11 だけ違う音名＝2 回目の終わりだけアレンジが違う）"""
    G = RD.G
    nc = bars * 4 * G
    pc = lambda i, j: (5 * i + 7 * j) % 12
    vc = np.zeros((nc, 12), np.float32)
    for c in range(nc):
        i, j = c // (4 * G), (c // G) % 4
        if 8 <= i <= 10 or (i == 11 and not cut_last):
            p = pc(i - 4, j)
        elif i == 11:
            p = (pc(7, j) + 6) % 12
        else:
            p = pc(i, j)
        vc[c, p] = 1.0
    return {'bpm': 120.0, 'lead': 0.0, 'nc': nc, 'S': {'vc': vc}, 'P': {'vc': np.ones(nc, np.float32)}, 'K': {'vc': 'c'},
            'vnotes': [], 'olist': []}


def _cue(f, bars):
    return {'f': f, 'bars': [4.0 * i for i in range(bars)], 'breaks': [], 'bounds': []}


def test_detect_finds_the_phrase_repeat():
    det = RD.detect(_cue(_feat(16), 16))
    assert (16.0, 16.0, 2) in [(d[0], d[1], d[2]) for d in det]
    assert RD.cut_beats((16.0, 16.0, 2)) == 0.0 and not RD.LAST_CUT


def test_detect_cuts_the_changed_end_of_the_second_time():
    """2 回目の終わりの 1 小節だけ違う: 単位の全部では下限に届かず、頭から 12 拍は合う → 2 回目の終わり 4 拍を切った続き"""
    det = RD.detect(_cue(_feat(16, cut_last=True), 16))
    assert (16.0, 16.0, 2) in [(d[0], d[1], d[2]) for d in det]
    assert RD.cut_beats((16.0, 16.0, 2)) == 4.0
    assert RD.LAST_CUT[0]['m'] == 12.0 and RD.LAST_CUT[0]['path'] == 'c'


# ---------- セットの組み方・使い方 ----------

def test_unit_roles():
    words = lambda n: '・'.join(('逆' if s == 0 else '新の逆') if r == 'mir' else ('元' if s == 0 else '新') for r, s in nest.unit_roles(n))
    assert words(2) == '元・逆'
    assert words(3) == '元・逆・元'            # 奇数の余り＝直前の左右逆
    assert words(4) == '元・逆・新・新の逆'
    assert words(5) == '元・逆・新・新の逆・新'
    assert words(6) == '元・逆・新・新の逆・新・新の逆'
    assert [nest.role(j, 4) for j in range(3)] == ['mir', 'new', 'mir']


def test_plan_outside_and_cut():
    nest.reset()
    nest.DET_CUT[:] = [4.0]
    plans, log, use = nest.plan([(16.0, 16.0, 2, 0.9, 'vc')], [], lambda g: True)
    assert len(plans) == 1 and plans[0]['g'] == '外' and plans[0]['occ'] == [(16.0, 44.0)]   # 続きの全体は 2 回目の終わりの cut 拍まで
    a, U, r, why, det, depth = plans[0]['pairs'][0]
    assert (a, U, why) == (16.0, 16.0, '歌') and det['role'] == 'mir' and det['cut'] == 4.0 and det['ccut'] == 4.0
    assert nest.cut_at(16.0, 16.0) == 4.0
    nest.reset()
    assert nest.cut_at(16.0, 16.0) == 0.0


def test_plan_inside_a_group_uses_the_model_coordinates():
    """同じ音楽の区間の写す側の回の中で見つけた続きは、手本の回の座標に移す（手本で作って写しで渡す）"""
    nest.reset()
    groups = [{'name': '自動1', 'bars': 8, 'occ': [(0.0, 32.0), (64.0, 96.0)]}]
    plans, log, use = nest.plan([(64.0, 16.0, 2, 0.9, 'vc')], groups, lambda g: True)
    assert plans[0]['g'] == '自動1' and plans[0]['pairs'][0][0] == 0.0 and plans[0]['pairs'][0][4]['from_occ'] == 1


def _hit(b, hands=1, s=0.5, src='vocal'):
    return rhythm.Hit(b, hands, 0, 0, src, s)


def test_align_full_copies_the_front_unit_but_not_the_cut_end():
    """似方が FULL 以上: 後ろの単位の打点を前の単位にそろえる（足りない打点は写し・余る打点は抜く）。切った続きの最後の組は合う部分だけ
    （切った終わりの打点はそのまま）"""
    nest.reset()
    secs = [type('S', (), {'b0': 0.0, 'b1': 64.0, 'phrases': [(0.0, 64.0)]})()]
    A = [0, 1, 2, 3, 4, 6, 8, 10]                     # 前の単位（16 拍）の打点
    B = [16, 17, 18, 19.5, 20, 22, 24, 28, 30]        # 後ろの単位: 19.5 が余る・26 が足りない・28 と 30 は切った終わり（cut 4）
    hits = [_hit(b) for b in A + B]
    det = {'src': 'vc', 'chain': (0.0, 16.0, 2), 'from_occ': None, 'ci': 0, 'j0': 0, 'role': 'mir', 'j': 0, 'unit': 'mir', 'set': 0,
           'cut': 4.0, 'ccut': 4.0}
    plans = [{'g': '外', 'occ': [(0.0, 28.0)], 'pairs': [(0.0, 16.0, 0.9, '歌', det, 0)], 'rows': []}]
    out, rep = nest.align(hits, plans, secs, lambda h: False)
    got = sorted(h.beat for h in out)
    assert [b for b in got if 16 <= b < 28] == [16, 17, 18, 19, 20, 22, 24, 26]   # 合う部分＝前の単位の頭から 12 拍の写し
    assert [b for b in got if b >= 28] == [28, 30]                                 # 切った終わりはそのまま
    assert plans[0]['pairs'][0][6] == 'full'


# ---------- リズムそろえの空き（echo.HOLE） ----------

def _mu(n):
    return {'bars': [4.0 * i for i in range(n)], 'lab': {'acc': list(range(n)), 'mel': list(range(n)), 'drum': [0] * n}}


@pytest.mark.parametrize('hole,set0,want', [
    (0.0, [0, 1, 2, 3, 4, 5], [0, 1, 2, 5]),          # 前と同じ: 型（打点の少ない 2 回目）の写しに＝3・4 を抜く
    (2.5, [0, 1, 2, 3, 4, 5], [0, 1, 2, 3, 4, 5]),    # 型の 2〜5 拍の空き（3 拍）の中の 3・4 は残す
    (2.5, [0, 1, 2, 3, 5], [0, 1, 2, 5]),             # 残す片手が奇数（3 だけ）＝抜く（手を入れ替えた反転の偶奇を変えない）
])
def test_unify_keeps_hits_in_the_template_hole(hole, set0, want, monkeypatch):
    monkeypatch.setattr(echo, 'HOLE', hole)
    hs = [_hit(b) for b in set0] + [_hit(b) for b in (8, 9, 10, 13)]
    out, rep = echo.unify(hs, _mu(4), {}, keep=[(0.0, 8.0, 2)])
    assert rep['chains'] == [(0.0, 8.0, 2)]
    assert [h.beat for h in out if h.beat < 8] == want and [h.beat for h in out if h.beat >= 8] == [8, 9, 10, 13]


def test_plan_without_marks_lists_the_unified_chains(monkeypatch):
    """--rep-sets（echo.SETS）: 続けて左右反転の印は付けない（くり返しのセットの印が受け持つ）・報告の表には unify の続きを全部出す
    （次の「変えた所だけ」が同じ続きのリズムをそろえ直す）"""
    from automap import flow
    monkeypatch.setattr(echo, 'SETS', True)
    hs = [_hit(4.0 * i + o) for i in range(4) for o in (0, 1, 1.5, 3)]
    ev = [flow.Event(h.beat, h.beat / 2, 1) for h in hs]
    pl = echo.plan(ev, _mu(4), [(0.0, 4.0, 4)])
    assert pl['chains'] == [(0.0, 4.0, 4)] and pl['marked'] == 0 and not any(e.echo for e in ev)


# ---------- 引数なしでは前と同じ ----------

def test_make_mark_and_report_lines():
    old = make_mark.text(drum_map=True, dbl_scale=True)
    assert old == 'ドラムの種類で両手（--drum-map）・両手も量に合わせる（--dbl-scale）'   # 引数なしは前の字のまま
    new = make_mark.of_argv(['--drum-map', '--rep-sets'])
    assert new == 'ドラムの種類で両手（--drum-map）・くり返しのセット（--rep-sets）・両手も量に合わせる（--dbl-scale）'
    assert make_mark.changed(old, new) == '作り方が変わった' and make_mark.short(new) == 'ドラムの両手・くり返しのセット・両手も量に'
    # 報告の新しい行・表の行は、ほかの読み手の頭と重ならない（続けて左右反転の表の読み方に拾われない）
    md = '\n'.join([cli.SETS_LINE + 'docs/方針.md 6.50）: 見つけた続き 1', cli.SETS_HEAD, '', '| 拍 16〜44（0:08.0〜0:22.0） | 16 拍×2 | 組の外 | 歌 | 元・逆 | 1/1 |'])
    assert echo.parse_rows(md) == [] and repeat.parse_line(md) is None


def test_parse_line_keeps_kinds_that_break_the_parity():
    """組の回を足した組（nest.ext_occ・回ごとの種類が番号の偶奇と違う）は、報告から occ_kinds も引き継ぐ（前と同じ形の組は今まで通り）"""
    g = {'name': '自動1', 'bars': 4, 'occ': [(0.0, 16.0), (32.0, 48.0), (16.0, 32.0)], 'flip': 0, 'kinds': ['model', 'mirror', 'mirror']}
    p = repeat.parse_line(repeat.report_line([g]))
    assert p == [{'bars': 4, 'occ': [(0.0, 16.0), (32.0, 48.0), (16.0, 32.0)], 'flip': 0, 'occ_kinds': ['model', 'mirror', 'mirror']}]
    plain = dict(g, occ=g['occ'][:2], kinds=None)
    assert repeat.parse_line(repeat.report_line([plain])) == [{'bars': 4, 'occ': [(0.0, 16.0), (32.0, 48.0)], 'flip': 0}]
    mu = {'bars': [4.0 * i for i in range(16)]}
    out, dropped = repeat.carry(p, [], mu)
    assert out[0]['occ_kinds'] == ['model', 'mirror', 'mirror']


def test_derive_reads_the_base_table_and_marks_mirrored_pairs(monkeypatch):
    """派生（展開）: 基準の報告のくり返しのセットの表（_sets_report の表の行）を読み、基準で手を入れ替えた左右逆になった組の後ろの単位の
    打点に印（前の単位の同じ拍に同じ片手／両手がある打点だけ）。基準で左右逆でない組・切った終わりには付けない"""
    from automap import flow
    md = '\n'.join([cli.SETS_HEAD, '', '| 拍（時刻・元の音源） | 単位×回 | 組 | 手がかり | 単位の役 | 左右逆になった |', '|---|---|---|---|---|---|',
                    '| 拍 0〜8（0:00.0〜0:04.0） | 4 拍×2 | 組の外 | 歌 | 元・逆 | 1/1 |',
                    '| 拍 16〜44（0:08.0〜0:22.0） | 16 拍×2 | 組の外 | 歌 | 元・逆（終わり 4 拍は切った） | 1/1 |'])
    assert cli._sets_parse(md) == [(0.0, 4.0, 2, 0.0), (16.0, 16.0, 2, 4.0)]
    nest.reset()
    at = {0.0: {0: (1, 0, 1)}, 1.0: {1: (2, 0, 1)}, 4.0: {1: (2, 0, 1)}, 5.0: {0: (1, 0, 1)},   # 0〜8: 後ろが前の手を入れ替えた左右逆
          16.0: {0: (1, 0, 1)}, 17.0: {1: (2, 0, 1)}, 32.0: {0: (1, 0, 1)}, 33.0: {1: (2, 0, 1)}}   # 16〜: 後ろが前と同じ（左右逆でない）
    events = [flow.Event(b, b / 2, 1) for b in (0.0, 1.0, 4.0, 5.0, 16.0, 17.0, 32.0, 33.0, 42.0)]
    marked = cli._sets_derive_marks(events, at, md)
    assert [(a, U, n) for a, U, n, _ in marked] == [(0.0, 4.0, 2)]
    assert [e.beat for e in events if e.echo] == [4.0, 5.0] and nest.cut_at(16.0, 16.0) == 4.0
    nest.reset()


def test_carry_line_roundtrip_and_carry(monkeypatch):
    """報告の「くり返しのセットの元」の行（使った検出の続き・揺らぎを引き直した所）は読み直して同じ物。前の譜面に寄せる作り直しは、指示が
    変わった所にかからない続きを前の版のまま・かかる続きは今の検出に替える（_sets_carry）"""
    monkeypatch.setattr(cli, 'REP_SETS', True)
    monkeypatch.setattr(cli, '_SETS', {'det': [[0.0, 4.0, 2, 0.8123456789012345, 'vc'], [16.0, 16.0, 2, 0.7, 'oc']],
                                       'jseed': [(12.0, 52.0, 123457)]})
    monkeypatch.setattr(nest, 'DET_CUT', [0.0, 4.0])
    line = cli._sets_carry_line()
    got = cli._sets_carry_parse('- ほか\n' + line + '\n')
    assert got == {'det': [(0.0, 4.0, 2, 0.8123456789012345, 'vc', 0.0), (16.0, 16.0, 2, 0.7, 'oc', 4.0)], 'jseed': [(12.0, 52.0, 123457)]}
    assert cli._sets_carry_parse('- くり返しのセット（docs/方針.md 6.50）\n') is None   # 行の無い前の版＝引き継がない
    # 今の検出: 0〜8 は同じ・16〜44 の代わりに 20〜36 の続き（指示の所）・60〜68 は前の版に無い（指示の外＝足さない）
    monkeypatch.setattr(nest, 'DET_CUT', [0.0, 0.0, 0.0])
    det = cli._sets_carry([(0.0, 4.0, 2, 0.81, 'vc'), (20.0, 8.0, 2, 0.75, 'vo'), (60.0, 4.0, 2, 0.9, 'vc')], got, [(24.0, 28.0)])
    assert det == [(0.0, 4.0, 2, 0.8123456789012345, 'vc'), (20.0, 8.0, 2, 0.75, 'vo')] and nest.DET_CUT == [0.0, 0.0]
    assert cli._SETS['carry']['gone'] == [[16.0, 16.0, 2]]
    assert cli._sets_carry([(0.0, 4.0, 2, 0.81, 'vc')], got, []) == [(0.0, 4.0, 2, 0.8123456789012345, 'vc'), (16.0, 16.0, 2, 0.7, 'oc')]
    nest.reset()


def test_regroup_line_and_prev_state(monkeypatch):
    """寄せる所の打点の違いを数えない所（REGROUP_LINE）は読み直して同じ・行の無い報告は []。寄せる所の組の前の版の形（_sets_prev_state）:
    自由に作る所にかからない組だけ・前の譜面で手を入れ替えた左右逆なら True・違えば False"""
    monkeypatch.setattr(cli, 'REP_SETS', True)
    line = cli._regroup_line({'regroup': [(116.0, 140.0), (130.0, 180.0), (248.0, 312.0)]})
    assert cli._regroup_parse('- ほか\n' + line + '\n') == [(116.0, 180.0), (248.0, 312.0)]
    assert cli._regroup_parse('- ほか\n') == [] and cli._regroup_line({}) == ''
    nest.reset()
    at = {0.0: {0: (1, 0, 1)}, 1.0: {1: (2, 0, 1)}, 4.0: {1: (2, 0, 1)}, 5.0: {0: (1, 0, 1)},   # 0〜8: 左右逆
          16.0: {0: (1, 0, 1)}, 17.0: {1: (2, 0, 1)}, 20.0: {0: (1, 0, 1)}, 21.0: {1: (2, 0, 1)},   # 16〜24: 左右逆でない
          40.0: {0: (1, 0, 1)}, 41.0: {1: (2, 0, 1)}, 44.0: {1: (2, 0, 1)}, 45.0: {0: (1, 0, 1)}}   # 40〜48: 自由に作る所
    marked = [(0.0, 4.0, 2, []), (16.0, 4.0, 2, []), (40.0, 4.0, 2, []), (60.0, 4.0, 0, [])]
    st = cli._sets_prev_state({'at': at, 'free': [(42.0, 43.0)]}, marked)
    assert st == {(0.0, 4.0): True, (16.0, 4.0): False}
    assert cli._sets_prev_state({'at': at, 'free': [], 'sync_skip': 30}, marked) == {}


def test_tough_on_one_unit_goes_to_the_pair(monkeypatch):
    """振りにくさの差は、左右逆の組の前の単位と後ろの単位の同じ所・同じ音楽の区間の組の回の同じ所の全部に（_sets_tough）。新しいセットの頭・
    組にかからない打点・差の無い所は触らない"""
    it = {'ranges': [{'b0': 4.0, 'b1': 8.0, 'set': {'tough': 2}}, {'b0': 44.0, 'b1': 48.0, 'set': {'tough': -1}}], 'line': []}
    mir = {'role': 'mir', 'chain': [0.0, 4.0, 2]}
    new = {'role': 'new', 'chain': [40.0, 4.0, 3]}
    monkeypatch.setattr(cli, '_SETS', {'plans': [{'g': '外', 'occ': [(0.0, 8.0)], 'pairs': [(0.0, 4.0, 0.9, 'vc', mir, 0, 'full')]},
                                                 {'g': '外', 'occ': [(40.0, 52.0)], 'pairs': [(40.0, 4.0, 0.9, 'vc', new, 0, 'full')]}]})
    hits = [rhythm.Hit(b, 1, 0, 0, 'vocal', 0.5) for b in (0.0, 1.0, 4.0, 5.0, 12.0, 40.0, 44.0, 45.0)]
    assert cli._sets_tough(hits, [], it) == 4
    tg = {h.beat: getattr(h, 'tough_g', None) for h in hits}
    assert tg == {0.0: 2, 1.0: 2, 4.0: 2, 5.0: 2, 12.0: None, 40.0: None, 44.0: None, 45.0: None}
    # 組の回: 写す側の後ろの単位（拍 20〜24＝回の頭 16 から 4〜8）に付けた差が、手本の前の単位にも
    hits = [rhythm.Hit(b, 1, 0, 0, 'vocal', 0.5) for b in (0.0, 4.0, 16.0, 20.0)]
    it2 = {'ranges': [{'b0': 20.0, 'b1': 24.0, 'set': {'tough': 1}}], 'line': []}
    monkeypatch.setattr(cli, '_SETS', {'plans': [{'g': '自動1', 'occ': [(0.0, 16.0), (16.0, 32.0)], 'pairs': [(0.0, 4.0, 0.9, 'vc', mir, 0, 'full')]}]})
    assert cli._sets_tough(hits, [{'name': '自動1', 'occ': [(0.0, 16.0), (16.0, 32.0)]}], it2) == 4
    assert all(getattr(h, 'tough_g', None) == 1 for h in hits)


def test_line_on_the_back_unit_thins_the_pair_alike():
    """量のライン（intent.apply_line の sets）: くり返しのセットの続きは、ラインの値が単位どうしで違っても、一番大きく変わる単位で決めた
    抜きを全部の単位の同じ位置に（後ろの単位だけ減らして左右逆を崩さない）。sets を渡さなければ今まで通り後ろの単位だけ"""
    from automap import intent
    beats = [0.0, 1.0, 1.5, 2.0, 3.0, 3.5, 4.0, 5.0, 5.5, 6.0, 7.0, 7.5]
    it = {'ranges': [], 'line': [{'b': 0.0, 'k': 1.0}, {'b': 3.999, 'k': 1.0}, {'b': 4.0, 'k': 0.5}, {'b': 8.0, 'k': 0.5}]}
    ons = {'kick': [], 'snare': [], 'other': [], 'hihat': [], 'vocal': []}

    def run(**k):
        hs = [rhythm.Hit(b, 1, 0, 0, 'vocal', 0.3 + 0.01 * i) for i, b in enumerate(beats)]
        out, row = intent.apply_line(hs, it, [0.0, 4.0], 8, ons, [], **k)
        return [h.beat for h in out]
    one = run()
    assert [b for b in one if b < 4] == beats[:6] and len([b for b in one if b >= 4]) < 6   # 後ろの単位だけ減る
    both = run(sets=[[(0.0, 4.0), (4.0, 8.0)]])
    a, b = [x for x in both if x < 4], [x - 4 for x in both if x >= 4]
    assert a == b and len(a) < 6   # 前の単位も同じ所が減る


# ---------- 作り直しの道（作り物の曲） ----------

def _make(d):
    """作り物の曲（tests/test_compose_regen と同じ）を --rep-sets で: first＝元のプロジェクトから・settled＝それを同じ表で 1 回作り直した物・
    oldmake＝前の作り（--rep-sets なし）で 2 回作った物"""
    CR._stems(d / 'cache' / CR.NAME)
    src, it = d / f'{CR.NAME}.nlmf', d / 'empty.intent.json'
    nlmf.save(CR._proj(), src)
    it.write_text(json.dumps(CR.EMPTY), encoding='utf-8')
    first, settled, oldmake = (d / k / f'{CR.NAME}.intent-s1.nlmf' for k in ('first', 'settled', 'oldmake'))
    with pytest.MonkeyPatch.context() as mp:
        CR._no_rating(mp, d)
        CR._run(d, src, first, it, *RS)
        settled.parent.mkdir()
        CR._copy(first, settled)
        CR._run(d, settled, settled, it, '--prev-intent', str(it), *RS)
        CR._run(d, src, oldmake, it)
        CR._run(d, oldmake, oldmake, it, '--prev-intent', str(it))


@pytest.fixture(scope='session')
def song(tmp_path_factory, worker_id):
    """_make の場所（働き手みんなで 1 つ・tests/test_compose_regen の song と同じ決まり）"""
    base = tmp_path_factory.getbasetemp()
    root = (base if worker_id == 'master' else base.parent) / 'rep_sets_song'
    lock, done = root.parent / (root.name + '.lock'), root / 'done'
    t0 = time.monotonic()
    while not done.exists():
        try:
            lock.mkdir()
        except FileExistsError:
            if time.monotonic() - t0 > 300:
                pytest.fail(f'作り物の曲ができない（{lock} が残っている）')
            time.sleep(0.05)
            continue
        try:
            if not done.exists():
                shutil.rmtree(root, ignore_errors=True)
                root.mkdir()
                _make(root)
                done.touch()
        finally:
            lock.rmdir()
    return root


@pytest.fixture
def first(song, tmp_path, monkeypatch):
    return CR._work(song / 'first' / f'{CR.NAME}.intent-s1.nlmf', tmp_path, monkeypatch)


@pytest.fixture
def settled(song, tmp_path, monkeypatch):
    return CR._work(song / 'settled' / f'{CR.NAME}.intent-s1.nlmf', tmp_path, monkeypatch)


@pytest.fixture
def oldmake(song, tmp_path, monkeypatch):
    return CR._work(song / 'oldmake' / f'{CR.NAME}.intent-s1.nlmf', tmp_path, monkeypatch)


def _sets_of(rep):
    return next((x for x in rep.splitlines() if x.startswith(cli.SETS_LINE)), None)


def _carry_of(rep):
    return next((x for x in rep.splitlines() if x.startswith(cli.SETS_CARRY_LINE)), None)


def test_rep_sets_report_and_switches_go_back(song):
    """作り物の曲にもくり返しのセットがある（無いと確かめにならない）・報告に行と表・compose の後は切り替えが前の値に戻る"""
    rep = (song / 'first' / f'{CR.NAME}.intent-s1.report.md').read_text(encoding='utf-8')
    line = _sets_of(rep)
    assert line and '使った続き 0' not in line and cli.SETS_HEAD in rep
    assert make_mark.of_report(rep).startswith('くり返しのセット（--rep-sets）')
    assert not cli.REP_SETS and not repeat.LONG and not repeat.FLIP0 and not echo.SETS and echo.HOLE == 0.0 and not cli._SETS
    old = (song / 'oldmake' / f'{CR.NAME}.intent-s1.report.md').read_text(encoding='utf-8')
    assert _sets_of(old) is None and cli.SETS_HEAD not in old


def test_same_table_keeps_the_previous_chart(song, settled):
    """「変えた所だけ」を指示を変えずに作り直すと前の譜面と 1 つも違わない（くり返しの組・続き・セットも前のまま）"""
    d, out = settled
    before, rep0 = CR._notes(out), out.with_suffix('.report.md').read_text(encoding='utf-8')
    t0 = CR._table(d, 'prev', CR.EMPTY)
    rep = CR._run(song, out, out, t0, '--prev-intent', str(t0), *RS)
    assert CR._notes(out) == before and '前の譜面に寄せた' in rep and '自由に作った所: 無し' in rep
    assert _sets_of(rep) == _sets_of(rep0) and CR._carried(rep) == CR._carried(rep0)
    assert _carry_of(rep0) and _carry_of(rep) == _carry_of(rep0)   # くり返しのセットの元（次の作り直しが引き継ぐ）も同じ


def test_first_then_same_settles(song, first):
    """全部作り直した直後の 1 回目の「変えた所だけ」で動くのは少し（9 割 5 分以上は前のまま）・2 回目からは動かない"""
    d, out = first
    before = CR._notes(out)
    t0 = CR._table(d, 'prev', CR.EMPTY)
    CR._run(song, out, out, t0, '--prev-intent', str(t0), *RS)
    one = CR._notes(out)
    assert len(set(before) & set(one)) / len(before) >= 0.95
    CR._run(song, out, out, t0, '--prev-intent', str(t0), *RS)
    assert CR._notes(out) == one


def test_rest_and_back_keeps_the_outside(song, settled):
    """休みを足す: 休みの区間は空・自由に作る所の外は前のまま（9 割以上）・セットの続きは前の版の報告から引き継ぐ（休みの外の続きは同じ）。
    休みを外すと元の組に戻り、その後は動かない"""
    d, out = settled
    before, rep0 = CR._notes(out), out.with_suffix('.report.md').read_text(encoding='utf-8')
    a, b, x, y = CR._odd_rest(song, before)
    t0 = CR._table(d, 'prev', CR.EMPTY)
    t1 = CR._table(d, 'now', dict(CR.EMPTY, ranges=[{'b0': a, 'b1': b, 'set': {'rest': 1}}]))
    rep1 = CR._run(song, out, out, t1, '--prev-intent', str(t0), *RS)
    after = CR._notes(out)
    assert not [n for n in after if a <= n[0] < b]
    assert CR._same_outside(before, after, x, y) >= 0.9
    CR._run(song, out, out, t1, '--prev-intent', str(t1), *RS)   # 指示を変えずにもう一度
    assert CR._notes(out) == after
    rep3 = CR._run(song, out, out, t0, '--prev-intent', str(t1), *RS)   # 休みを外す
    back = CR._notes(out)
    groups = lambda r: next(z for z in r.splitlines() if z.startswith('- 同じ音楽の区間（'))
    assert groups(rep3) == groups(rep0)
    assert _carry_of(rep3) == _carry_of(rep0)   # 休みを外すとセットの続きも元に戻る（休みの所は今の検出・外は前の版のまま）
    assert CR._same_outside(before, back, -1, -1) >= 0.9
    CR._run(song, out, out, t0, '--prev-intent', str(t0), *RS)
    assert CR._notes(out) == back


def test_only_then_same_keeps_the_repeats(song, settled):
    """区間だけ（--only）の後の「変えた所だけ」でも、曲の全部のくり返し（組・続き・往復）と譜面は前のまま"""
    d, out = settled
    before, rep0 = CR._notes(out), out.with_suffix('.report.md').read_text(encoding='utf-8')
    carried = CR._carried(rep0)
    t0 = CR._table(d, 'prev', CR.EMPTY)
    rep = CR._run(song, out, out, t0, '--prev-intent', str(t0), '--only', '24,40', *RS)
    assert '選んだ区間（拍' in rep and CR._carried(rep) == carried and cli._PART_LINE in rep
    assert _carry_of(rep) == _carry_of(rep0)   # 区間だけの報告にも曲の全部のセットの元
    seen = []
    for _ in range(2):
        rep = CR._run(song, out, out, t0, '--prev-intent', str(t0), *RS)
        assert CR._carried(rep) == carried
        seen.append(CR._notes(out))
    assert seen[0] == seen[1] and len(set(before) & set(seen[0])) / len(before) >= 0.9


def test_old_make_chart_is_not_mixed(song, oldmake):
    """前の作り（--rep-sets なし）の譜面に --rep-sets の「変えた所だけ」をかけると、寄せずに全部作り直した譜面と同じ（混ざった譜面にしない）・
    報告に「作り方が変わった」。次からは寄せる"""
    d, out = oldmake
    t0 = CR._table(d, 'prev', CR.EMPTY)
    ref = d / 'ref' / out.name
    ref.parent.mkdir()
    CR._copy(out, ref)
    CR._run(song, ref, ref, t0, '--no-anchor', '全部', *RS)
    rep = CR._run(song, out, out, t0, '--prev-intent', str(t0), *RS)
    assert CR._notes(out) == CR._notes(ref)
    assert '前の譜面に寄せなかった（作り方が変わった' in rep or '前の譜面に寄せなかった（作り方が新しくなった' in rep
    after = CR._notes(out)
    rep = CR._run(song, out, out, t0, '--prev-intent', str(t0), *RS)
    assert '前の譜面に寄せた' in rep and len(set(after) & set(CR._notes(out))) / len(after) >= 0.95


def test_long_one_hand_run_near_a_set():
    """派生の見直しの物差し（_sets_long_run）: 組の所（前の単位の頭〜後ろの単位の終わりの SETS_RUN_AFTER 拍後）にかかる 4 秒以上の片手の続き"""
    from automap import nlmf as N
    sec = N.TempoMap(120).sec   # 1 拍 0.5 秒
    one = [{'beat': 10.0 + b, 'c': 1, 'x': 2, 'y': 0, 'd': b % 2} for b in range(10)]          # 右手だけ 9 拍＝4.5 秒
    alt = [{'beat': 10.0 + b, 'c': b % 2, 'x': 2, 'y': 0, 'd': (b // 2) % 2} for b in range(10)]
    assert cli._sets_long_run(one, 0.0, 12.0, sec) and not cli._sets_long_run(alt, 0.0, 12.0, sec)
    assert not cli._sets_long_run(one, 30.0, 40.0, sec)   # 組の所にかからない


def _derive(song, d, src, name, *extra):
    """基準（src）の写しから派生 Expert（割合 0.8）を作る → (結果のファイル, 派生の報告)"""
    from automap import diffs
    out = d / name / src.name
    out.parent.mkdir()
    CR._copy(src, out)
    it = CR._table(d, f'it_{name}', CR.EMPTY)
    CR._run(song, out, out, it, '--diff', 'ExpertStandard.dat', '--derive-from', 'ExpertPlus', '--ratio', '0.8', *extra)
    return out, diffs.report_path(out, 'Expert').read_text(encoding='utf-8')


def test_derive_thins_the_front_and_back_units_of_a_set_alike(song, first, monkeypatch):
    """派生（展開）: 基準で手を入れ替えた左右逆になったセットの組は、前の単位と後ろの単位で同じ所を間引く（打点の所と片手／両手が同じ）・
    セットが同じ音楽の区間の手本の回の中にあれば写す側の回も同じ（二重にそろえる）。報告の行にそろえた事。
    作り物の曲の組は基準で左右逆にならない（0/2）ので、左右逆になったと見なして組を選ぶ（_sets_mirrored を真に）"""
    from automap import derive, diffs
    d, base = first
    proj = nlmf.load(base)
    tm = nlmf.tempo_of(proj)
    md = base.with_suffix('.report.md').read_text(encoding='utf-8')
    at = derive.swings(nlmf.clip_notes(proj, diffs.key('ExpertPlus'), include_muted=True), tm)
    monkeypatch.setattr(cli, '_sets_mirrored', lambda at_, a_, U_: True)
    nest.reset()
    pairs = cli._sets_derive_pairs(at, md)
    assert pairs, '作り物の曲にセットの組が無い（確かめにならない）'
    gl = next(x for x in md.splitlines() if x.startswith('- 同じ音楽の区間（'))
    gs = repeat.parse_groups(gl)
    got = {}
    for on in (True, False):
        monkeypatch.setattr(cli, 'DERIVE_SETS', on)
        out, rep = _derive(song, d, base, f'd{int(on)}', *RS)
        ns = nlmf.clip_notes(nlmf.load(out), diffs.key('Expert'), include_muted=True)
        nest.reset()
        cli._sets_derive_pairs(at, md)   # 切った続きの nest.CUT を入れ直す
        got[on] = (derive.swings(ns, tm), rep)

    def diff_of(sw):   # 基準で前の単位と後ろの単位の両方に同じ片手／両手があった所のうち、派生で前と後ろが違う所の数
        n = 0
        for a, U, c in pairs:
            for b, f in at.items():
                o = round(b + U, 4)
                if a - 1e-6 <= b < a + U - c - 1e-6 and o in at and len(at[o]) == len(f):
                    n += (len(sw.get(round(b, 4), {})), ) != (len(sw.get(o, {})), )
        return n
    sw, rep1 = got[True]
    assert diff_of(sw) == 0 and diff_of(got[False][0]) > 0   # 前は前の単位と後ろの単位で違う所を間引いた
    assert '間引く・足すは組の前の単位と後ろの単位で同じ所' in rep1 and '間引く・足すは' not in got[False][1]
    for g in gs:   # セットを含む同じ音楽の区間の組の写す側の回も手本の回と同じ所
        if len(g['occ']) > 1 and any(g['occ'][0]['b0'] - 1e-6 <= a < g['occ'][0]['b0'] + 4 * g['bars'] for a, U, c in pairs):
            L = 4 * g['bars']
            offs = [sorted(round(b - o['b0'], 4) for b in sw if o['b0'] - 1e-6 <= b < o['b0'] + L - 1e-6) for o in g['occ']]
            assert all(x == offs[0] for x in offs[1:])
    nest.reset()


def test_without_the_argument_nothing_changes(song, tmp_path, monkeypatch):
    """同じプロセスで --rep-sets の後に引数なしで作っても、前の作り（引数なし）と同じ譜面（切り替え・状態が残らない）"""
    CR._no_rating(monkeypatch, tmp_path)
    src, it = tmp_path / f'{CR.NAME}.nlmf', tmp_path / 'empty.intent.json'
    nlmf.save(CR._proj(), src)
    it.write_text(json.dumps(CR.EMPTY), encoding='utf-8')
    a, b = tmp_path / 'a' / f'{CR.NAME}.intent-s1.nlmf', tmp_path / 'b' / f'{CR.NAME}.intent-s1.nlmf'
    CR._run(song, src, a, it, *RS)
    CR._run(song, src, b, it)
    one = tmp_path / 'c' / f'{CR.NAME}.intent-s1.nlmf'
    CR._run(song, src, one, it)
    assert CR._notes(b) == CR._notes(one) and CR._notes(a) != CR._notes(b)
