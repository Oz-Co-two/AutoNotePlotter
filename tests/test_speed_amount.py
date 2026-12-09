# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""振りの速さの上限 −1 を強くする（flow.Style.w_fast_set・__main__.SPEED_W）と、守れなかった所の報告（__main__._speed_lines）・
量 + を付けたのに増やせなかった区間の報告（intent.SHORT・SHORT_LINE・parse_short）と、アプリの受け口（app/shortfall.py）（2026-11-30）"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from automap import flow, flow_nb, intent, rhythm  # noqa: E402
from automap import __main__ as cli  # noqa: E402
from test_intent import _it, _ons, _secs  # noqa: E402
from test_place_rules import _gen, _style  # noqa: E402


# ---- 振りの速さの上限 ----
def _fast_song(min_gap=None, n=64, spb=60.0 / 175):
    """BPM 175 の半拍ごとの片手（交互なら同じ手は 1 拍＝0.34 秒・同じ手が続くと 0.17 秒）"""
    evs = []
    for i in range(n):
        b = 4.0 + 0.5 * i
        evs.append(flow.Event(b, b * spb, 1, 0, None, min_gap=min_gap if 16 <= i < 48 else None))
    return evs


def _same_fast(notes, lim):
    last, n = {}, 0
    for x in sorted(notes, key=lambda x: (x['beat'], x['c'])):
        p = last.get(x['c'])
        if p is not None and 0.07 <= (x['beat'] - p) * 60 / 175 < lim - 1e-3:
            n += 1
        last[x['c']] = x['beat']
    return n


def test_fast_weight_only_on_speed_minus_events():
    """w_fast_set は上限 −1（Event.min_gap が Style.min_gap より長い）の打点だけ・既定は 1＝前と同じ答え"""
    assert flow.Style().w_fast_set == 1.0 and cli.SPEED_W > 1.0
    st = flow.Style(min_gap=0.15, w_fast_set=4.0)
    evs = [flow.Event(4.0, 2.0, 1, 0, None), flow.Event(5.0, 2.5, 1, 0, None, min_gap=0.20), flow.Event(6.0, 3.0, 1, 0, None, min_gap=0.12)]
    EF = flow_nb._events(evs, st)[0]
    assert [float(EF[i, flow_nb.F_FW]) for i in range(3)] == [st.w_fast, st.w_fast * 4.0, st.w_fast]
    assert [float(EF[i, flow_nb.F_MG]) for i in range(3)] == [0.15, 0.20, 0.12]
    # 速さの指示の無い曲は w_fast_set を入れても同じ答え
    assert _gen(_fast_song(), _style()) == _gen(_fast_song(), _style(w_fast_set=4.0))


def test_speed_minus_alternates_hands():
    """上限 −1 の区間で、交互にできる半拍の片手の並びは同じ手が 0.20 秒より速く続かない（打点の数は同じ）"""
    notes = _gen(_fast_song(0.20), _style(w_fast_set=cli.SPEED_W))
    inside = [x for x in notes if 12.0 <= x['beat'] < 28.0]
    assert len(notes) == 64 and _same_fast(inside, 0.20) == 0


def test_speed_lines_reason():
    """守れなかった所の報告: 両手同時の直後の片手は「直前が両手同時」・指示の無い曲は行を書かない・守れたら「無し」"""
    tempo = SimpleNamespace(sec=lambda b: b * 60 / 175)
    it = {'ranges': [{'b0': 8, 'b1': 16, 'set': {'speed': -1}}]}
    n = lambda b, c: {'beat': b, 'c': c, 'x': 1 + c, 'y': 0, 'd': 1}
    notes = [n(9.0, 0), n(9.0, 1), n(9.5, 1), n(10.5, 0), n(11.5, 1)]
    ls = cli._speed_lines(notes, tempo, it)
    assert len(ls) == 1 and ls[0].startswith(cli.SPEED_HEAD) and '拍 9.5（右手 0.17 秒・直前が両手同時）' in ls[0]
    assert cli._speed_lines(notes, tempo, {'ranges': []}) == []
    assert '無し' in cli._speed_lines([n(9.0, 0), n(9.5, 1), n(10.0, 0)], tempo, it)[0]


# ---- 量 + を付けたのに増やせなかった区間 ----
def _half_hits(n=32):
    """半拍ごとの片手（歌の候補は半拍ごと＝もう拾い切っている）"""
    return [rhythm.Hit(b / 2, 1, 0, 0, 'vocal', 0.5) for b in range(2 * n)]


def _notes(hits):
    return [{'beat': h.beat, 'c': c} for h in hits for c in range(h.hands)]


def test_short_when_the_source_is_exhausted():
    """歌を拾い切った区間の量 +1 は、できた譜面のノーツが増えない＝増やせなかった（exhausted）と前後の数"""
    out, rep = intent.apply(_half_hits(), _ons(), _secs(), _it([{'b0': 8, 'b1': 16, 'set': {'amount': 1}}]), [0, 4, 8, 12, 16, 20, 24, 28], 32)
    assert len(intent.SHORT) == 1
    rows = intent.short_entries(_notes(out))
    x = rows[0]
    assert (x['b0'], x['b1'], x['amount'], x['kinds'], x['ok'], x['why']) == (8, 16, 1, ['vocal'], False, 'exhausted')
    assert x['before'] == 16 and x['after'] <= 17


def test_short_is_decided_on_the_final_notes():
    """意思入れの段では増えても、できた譜面のノーツが増えなければ増やせなかった（other＝ほかの決まり）・増えていれば ok。
    前の報告に同じ区間があれば、その before（指示を付ける前の数）を使う"""
    from test_intent import _hits
    before = _hits()
    out, _ = intent.apply(before, _ons(), _secs(), _it([{'b0': 8, 'b1': 16, 'set': {'amount': 2}}, {'b0': 20, 'b1': 24, 'set': {'amount': -1}}]),
                          [0, 4, 8, 12, 16, 20, 24, 28], 32)
    assert [x['b0'] for x in intent.SHORT] == [8]   # 量 − は入らない
    assert intent.short_entries(_notes(out))[0]['ok'] is True
    x = intent.short_entries(_notes(_hits()))[0]   # できた譜面が指示の前のまま
    assert (x['ok'], x['why'], x['before'], x['after']) == (False, 'other', 8, 8)
    md = intent.SHORT_LINE + json.dumps([{'b0': 8, 'b1': 16, 'amount': 2, 'before': 4, 'after': 8, 'ok': True}])
    assert intent.short_entries(_notes(_hits()), md)[0]['before'] == 4
    assert intent.short_entries(_notes(_hits()), None, [])[0]['before'] == 0   # 前の譜面の区間が空
    # 前の版の表に同じ区間の量 + があった（行を書く前の版）＝前の譜面はもう指示の後 → 意思入れの段の指示の前の数
    old_md = '| 1.0〜2.0 | 8〜16 | 8 → 16 | 選び直し（vocal・量 +2） |'
    assert intent.short_entries(_notes(out), old_md, [])[0]['before'] == 8


def test_short_line_round_trip():
    """報告の行（SHORT_LINE＋JSON）を parse_short で読む・行が無ければ None・壊れた行は []"""
    xs = [{'b0': 8, 'b1': 16, 'amount': 1, 'kinds': ['bass'], 'before': 5, 'after': 5, 'have': 5, 'why': 'exhausted'}]
    md = '# 報告\n\n' + intent.SHORT_LINE + json.dumps(xs, ensure_ascii=False) + '\n'
    assert intent.parse_short(md) == xs
    assert intent.parse_short('# 報告\n') is None
    assert intent.parse_short(intent.SHORT_LINE + '{壊れた') == []
    assert intent.short_who(['kick', 'snare', 'bass']) == 'ドラムの音・ベースの音'


def test_shortfall_route_reads_the_base_report(tmp_path):
    """GET /api/amount_short は基準の今の結果の報告の行を返す（報告が無い・行が無いも分かる）"""
    sys.path.insert(0, str(ROOT / 'app'))
    import shortfall
    res = tmp_path / '曲.intent-s1.nlmf'
    res.write_text('{}', encoding='utf-8')
    ctx = SimpleNamespace(out_file=lambda n: tmp_path / n, base_of=lambda p: p)
    assert shortfall.short_items(ctx, {'file': res.name})['state'] == 'no_report'
    rp = tmp_path / '曲.intent-s1.report.md'
    rp.write_text('# 報告\n', encoding='utf-8')
    assert shortfall.short_items(ctx, {'file': res.name})['state'] == 'none'
    xs = [{'b0': 324, 'b1': 340, 'amount': 2, 'kinds': ['vocal'], 'before': 32, 'after': 33, 'have': 33, 'why': 'exhausted'}]
    rp.write_text(intent.SHORT_LINE + json.dumps(xs) + '\n', encoding='utf-8')
    got = shortfall.short_items(ctx, {'file': res.name})
    assert got['state'] == 'ok' and got['items'] == xs


def _hit(b, hands=1, mg=None, **kw):
    h = rhythm.Hit(b, hands, 0, 0, kw.pop('src', 'kick'), 0.8)
    if mg is not None:
        h.min_gap = mg
    for k, v in kw.items():
        setattr(h, k, v)
    return h


def test_speed_singles_only_near_fast_hits():
    """振りの速さの上限 −1 の両手同時で、前か後ろの打点が上限（0.20 秒）より近い物だけ片手に（打点は変えない）。
    上限 −1 でない・隣が遠い・両手を決める指示の区間・残したノーツは両手のまま"""
    tempo = SimpleNamespace(sec=lambda b: b * 60 / 175)   # 半拍＝0.171 秒
    it = {'ranges': [{'b0': 8, 'b1': 16, 'set': {'speed': -1}}, {'b0': 12, 'b1': 14, 'set': {'speed': -1, 'hands': 2}}]}
    hs = [_hit(8.0, 2, 0.20), _hit(8.5, 1, 0.20), _hit(10.0, 2, 0.20), _hit(11.0, 1, 0.20), _hit(12.0, 2, 0.20), _hit(12.5, 1, 0.20),
          _hit(14.0, 2, 0.20, kept=True), _hit(14.5, 1, 0.20), _hit(20.0, 2), _hit(20.5, 1), _hit(22.0, 2, 0.12), _hit(22.5, 1, 0.12)]
    got = cli._speed_singles(hs, it, tempo)
    assert got == [8.0]
    assert [h.hands for h in hs] == [1, 1, 2, 1, 2, 1, 2, 1, 2, 1, 2, 1]
    assert getattr(hs[0], 'speed_single', False) and not hs[0].force_dbl
    assert len(hs) == 12   # 打点は変えない
    assert cli._speed_singles([_hit(8.0, 2), _hit(8.5, 1)], {'ranges': []}, tempo) == []


def test_short_doubles_when_hits_grew_but_doubles_fell():
    """打点（打つ数）は増えたが両手同時が減ってノーツが増えない時は doubles（打点と両手同時の前後も書く）"""
    intent.SHORT[:] = [{'b0': 8, 'b1': 16, 'amount': 1, 'kinds': ['vocal'], 'n0': 4, 'm0': 8, 'm1': 9, 'n1': 8, 'have': 8}]
    prev = [{'beat': float(b), 'c': c} for b in (8, 10, 12, 14) for c in (0, 1)]   # 4 拍の両手＝8 ノーツ
    now = [{'beat': 8.0 + b, 'c': b % 2} for b in range(8)]                         # 8 拍の片手＝8 ノーツ
    x = intent.short_entries(now, None, prev)[0]
    got = tuple(x[k] for k in ('ok', 'why', 'before', 'after', 'hits_before', 'hits_after', 'dbl_before', 'dbl_after'))
    assert got == (False, 'doubles', 8, 8, 4, 8, 4, 0)
