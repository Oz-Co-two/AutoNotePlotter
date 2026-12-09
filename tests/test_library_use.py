# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""曲ごとのライブラリの設定（automap/library_use.py・automap/library_setting.py・app/library.py）: 設定の無い曲・前の形の設定の
読み替え（ランク譜面）・しきい値・曲の個性の目標・データベースが無い時は止める・compose に渡す引数"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from automap import library_db, library_use as LU, style, theme

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
import library as app_library  # noqa: E402
import test_library_db as T  # noqa: E402
from test_library_db import lib  # noqa: E402,F401  （作り物の譜面のデータベース）

pytestmark = pytest.mark.usefixtures('pinned_scale')
R4 =[[1, 0, 1], [2, 2, 0], [1, 0, 6], [2, 2, 5]]   # 右手の形の4振り（振り下ろし・振り上げが交互）


def _themes(songs=899, maps=(2, 3, 5, 8), library=None):
    """作り物の型（型のデータベースの書き出し library_db.export_themes と同じ形）。maps ごとに片手の型と両手の組を1つずつ"""
    hands, pairs = [], []
    for i, m in enumerate(maps):
        cyc = [[x, y, d] for x, y, d in R4]
        cyc[0][0] = i % 4
        hands.append({'cycle': cyc, 'maps': m})
        pairs.append({'a': cyc, 'b': [[3 - x, y, d] for x, y, d in cyc], 'maps': m})
    d = {'songs': songs, 'ranks': ['Expert', 'ExpertPlus'], 'hands': hands, 'pairs': pairs}
    if library is not None:
        d['library'] = library
    return d


def _old_load(d):
    """前の load_themes（片手の型は 8 曲以上・両手の組は 3 曲以上）"""
    out = [(tuple(map(tuple, q['a'])), tuple(map(tuple, q['b']))) for q in d['pairs'] if q['maps'] >= 3]
    out += [(tuple(map(tuple, h['cycle'])),) * 2 for h in d['hands'] if len(h['cycle']) >= 4 and h['maps'] >= 8]
    seen, uniq = set(), []
    for k in out:
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    return uniq


def test_threshold_without_library_item():
    """library の項目が無い型（作り物）は前と同じ 8・3＝同じ型の並び"""
    d = _themes()
    assert theme.thresholds(d) == (8, 3)
    assert [t.key() for t in theme.load_themes(d)] == _old_load(d)


def test_thresholds_follow_songs_and_freq():
    """データベースの書き出しは曲の数に合わせた同じ割合・「珍しい」は少ない曲の型まで・引数で広げられる"""
    lib = {'filters': {'sources': ['ranked']}}
    assert theme.thresholds(_themes(512, library=lib)) == (5, 2)
    assert theme.thresholds(_themes(899, library=lib)) == (8, 3)
    assert theme.thresholds(_themes(100, library=lib)) == (3, 2)
    rare = _themes(512, library={'filters': {'freq': '珍しい'}})
    assert theme.thresholds(rare) == theme.RARE_MIN
    assert len(theme.load_themes(rare)) > len(theme.load_themes(_themes(512, library=lib)))
    d = _themes()   # library の項目が無い型でも、区間ごとに広げる時は引数で
    assert theme.thresholds(d, freq='珍しい') == theme.RARE_MIN
    wide = theme.load_themes(d, hand_min=2, pair_min=2)
    assert {t.maps for t in wide} == {2, 3, 5, 8}
    assert {t.maps for t in theme.load_themes(d)} == {3, 5, 8}


def test_targets_same_without_library():
    """曲の個性の目標は、library.stats の無い型はライブラリでずらさない: 段・斜めは前と同じ式・同じ数。
    列（2026-11-03 から）はランク譜面のふつう（style.rank_spread）＋曲の個性の自分の外 ±0.03（その分を自分の内から）・wide ±0.03・
    col は hcol の左右の平均"""
    from automap.flow import LIBRARY_EPLUS
    for t in ({'outer': 0.3, 'diag': -0.5, 'row': 0.2, 'move': 0.1}, {'outer': -1, 'diag': 1, 'row': -1, 'move': 0}):
        g = float(np.clip(0.45 + 0.25 * t['diag'], 0.15, 0.75))
        top = float(np.clip(0.20 + 0.08 * t['row'], 0.08, 0.32))
        hcol, wide = style.rank_spread(None)
        hcol = (hcol[0], hcol[1], hcol[2] - 0.03 * t['outer'], hcol[3] + 0.03 * t['outer'])
        for lib in (None, _themes(), _themes(library={'filters': {}})):
            tg = style.targets(t, lib=lib)
            assert tg['dir'] == (1 - g - 0.02, g, 0.02) and tg['row'] == (0.42, 0.58 - top, top)
            assert {k: tg[k] for k in LIBRARY_EPLUS if k not in ('dir', 'row', 'col')} == {k: v for k, v in LIBRARY_EPLUS.items()
                                                                                          if k not in ('dir', 'row', 'col')}
            assert tg['hcol'] == pytest.approx(hcol) and tg['wide'] == pytest.approx(wide + 0.03 * t['outer'])
            assert tg['col'] == pytest.approx(tuple((hcol[x] + hcol[3 - x]) / 2 for x in range(4)))
            assert tg == style.targets(t)


def test_targets_follow_library_stats():
    """データベースの書き出しは、選んだ譜面の割合と手元の譜面（LIB_REF）の差だけ中心をずらす。外側は自分の外に ±0.03 まで
    （2026-11-03 から・その分を自分の内から引く＝外側の列 col[0]＋col[3] は +0.04 でなく +0.03）"""
    t = {'outer': 0.0, 'diag': 0.0, 'row': 0.0, 'move': 0.0}
    base = style.targets(t)
    st = {'outer': style.LIB_REF['outer'] + 0.04, 'diag': style.LIB_REF['diag'] + 0.03, 'top': style.LIB_REF['top'] + 0.05,
          'bottom': style.LIB_REF['bottom'] - 0.02}
    tg = style.targets(t, lib=_themes(library={'filters': {}, 'stats': st}))
    assert tg['col'][0] * 2 == pytest.approx(base['col'][0] * 2 + 0.03)
    assert tg['hcol'][3] == pytest.approx(base['hcol'][3] + 0.03) and tg['hcol'][2] == pytest.approx(base['hcol'][2] - 0.03)
    assert tg['wide'] == pytest.approx(base['wide'])
    st2 = dict(st, outer=style.LIB_REF['outer'] + 0.02)   # 上限より小さいずらしはそのまま
    assert style.targets(t, lib=_themes(library={'filters': {}, 'stats': st2}))['hcol'][3] == pytest.approx(base['hcol'][3] + 0.02)
    assert tg['dir'][1] == pytest.approx(base['dir'][1] + 0.03)
    assert tg['row'][2] == pytest.approx(base['row'][2] + 0.05)
    assert tg['row'][0] == pytest.approx(0.40)
    assert sum(tg['row']) == pytest.approx(1.0)


def test_normalize_and_label():
    assert LU.normalize(None) == LU.DEFAULT and LU.normalize({}) == LU.DEFAULT   # 設定の無い曲＝新しい曲の既定（前は今の型）
    assert LU.normalize(LU.DEFAULT) == LU.DEFAULT
    f = LU.normalize({'sources': ['local', 'ranked', 'x'], 'stars': [8, 4], 'freq': '珍しい', 'hard': '難しい', 'zzz': 1,
                      'include_own': True, 'on_beatsaver': True, 'approx': False})
    assert f['sources'] == ['ranked'] and f['stars'] == [4, 8] and f['freq'] == '珍しい' and 'hard' not in f   # 出どころはランク譜面に固定
    assert 'zzz' not in f and 'include_own' not in f and 'on_beatsaver' not in f and f['approx'] is False and f['diffs'] == ['Expert', 'ExpertPlus']
    assert LU.label(LU.DEFAULT, short=True) == 'ランク Expert・Expert+'   # 既定は★全部（2026-11-26）・年は全部（2026-11-28）
    assert LU.label(None, short=True) == LU.label(LU.DEFAULT, short=True)
    assert 'ランク譜面' in LU.label(LU.DEFAULT) and '年は全部' in LU.label(LU.DEFAULT)
    # 前の年の絞り込み（時期の自動・年の一覧・範囲）は来ても外す（2026-11-28）
    for y in ({'years': 'auto', 'auto_v': 2}, {'year_set': [2021, 2023]}, {'years': [2020, 2026]}, {'auto_years': [2022]}):
        g = LU.normalize(dict(LU.DEFAULT, **y))
        assert g == LU.DEFAULT and LU.no_years(dict(LU.DEFAULT, **y)) == LU.DEFAULT


def test_rarity_steps():
    """型の頻度の 5 段（2026-11-16）: やや珍しい・珍しいは freq「珍しい」＋rarity・ほかの rarity は落とす・段の読み替え・説明・テーマの最小の曲の数"""
    f = LU.normalize({'sources': ['ranked'], 'rarity': 'やや珍しい'})
    assert f['freq'] == '珍しい' and f['rarity'] == 'やや珍しい'
    assert 'rarity' not in LU.normalize({'sources': ['ranked'], 'freq': 'よくある', 'rarity': 'ごく珍しい'})
    assert LU.normalize({'sources': ['ranked'], 'freq': 'よくある', 'rarity': 'x'})['freq'] == 'よくある'
    assert [LU.level_of(x) for x in (None, {}, {'freq': '定番'}, {'freq': 'よくある'}, {'freq': '珍しい'},
                                     {'freq': '珍しい', 'rarity': '珍しい'}, {'freq': '珍しい', 'rarity': 'やや珍しい'})] == \
        ['ごく珍しい', 'ごく珍しい', '定番', 'よくある', 'ごく珍しい', '珍しい', 'やや珍しい']
    assert LU.label(dict(LU.DEFAULT, freq='珍しい', rarity='珍しい'), short=True).endswith('珍しいまで')
    assert '型の頻度はやや珍しいまで' in LU.label(dict(LU.DEFAULT, freq='珍しい', rarity='やや珍しい'))
    # 前の「置き方の難しさ」（hard）は振りにくさに置き換えた（2026-11-26）＝前の設定に残っていても説明に出さない
    for h in (None, 'やさしい', 'ふつう'):
        f = dict(LU.DEFAULT, **({'hard': h} if h else {}))
        assert '難しさ' not in LU.label(f) and not LU.label(f, short=True).endswith(f'{h}まで')
    assert LU.label(dict(LU.DEFAULT, hard='ふつう'), short=True) == 'ランク Expert・Expert+'
    for r, mn in (('やや珍しい', (4, 4)), ('珍しい', (3, 3)), (None, theme.RARE_MIN)):
        fl = {'freq': '珍しい', **({'rarity': r} if r else {})}
        assert theme.thresholds(_themes(512, library={'filters': fl})) == mn
    assert theme.thresholds(_themes(512, library={'filters': {'rarity': 'やや珍しい'}})) == (5, 2)   # freq の無い rarity は効かない（normalize が付ける）


def test_pick_extra(monkeypatch):
    """くじの時だけ compose に --pick lottery・--wild・--rarity-lift（曲の振りにくさの段から・0 は足さない・2026-11-28）。前の選び方なら
    何も足さない（新しい作りの引数は melody_extra）。作業ファイルの library（前の型の頻度）は使わない"""
    from automap import library_setting as LS
    monkeypatch.setattr(app_library, 'pick_state', lambda: {'mode': 'lottery', 'wild': 0.15})
    monkeypatch.setattr(app_library, 'melody_extra', lambda: [])   # 新しい作り（設定の melody_box・drum_map）は見ない
    a = app_library.pick_extra(None, {'library': dict(LU.DEFAULT, freq='珍しい', rarity='やや珍しい')})
    assert a == ['--pick', 'lottery', '--wild', '0.15']
    assert app_library.pick_extra(None, {'place': {'tough': -2}}) == ['--pick', 'lottery', '--wild', '0.15', '--rarity-lift', str(LS.tough_lift(-2))]
    assert app_library.pick_extra(None, {'place': {'tough': 3}})[-2:] == ['--rarity-lift', '2']
    t = app_library.type_extra(-1, 'Normal')
    assert json.loads(t[1]) == LS.tough_filters(-1, 'Normal') and t[2:] == ['--pick', 'lottery', '--wild', '0.15', '--rarity-lift', '-1']
    monkeypatch.setattr(app_library, 'pick_state', lambda: {'mode': 'fit', 'wild': 0.1})
    assert app_library.pick_extra(None, {'library': None}) == [] and app_library.type_extra(2)[2:] == []


def test_pick_default_lottery(tmp_path, monkeypatch):
    """くじに一本化（2026-11-17）: 設定に type_pick が無ければくじ・手で "fit" と書いた時だけ前の選び方。外れの割合はどの人も 10%
    （2026-12-06 利用者「一律 10%」＝前の版の窓で設定に入った type_wild は読まない・くじの既定 lottery.WILD と同じ値）"""
    from automap import lottery
    cfg = tmp_path / 'config.json'
    cfg.write_text('{}', encoding='utf-8')
    monkeypatch.setenv('AUTOMAP_CONFIG', str(cfg))
    monkeypatch.setattr(app_library, 'C', None)
    assert app_library.pick_state() == {'mode': 'lottery', 'wild': 0.1}
    cfg.write_text('{"type_pick": "fit", "type_wild": 0.25}', encoding='utf-8')
    assert app_library.pick_state() == {'mode': 'fit', 'wild': 0.1}   # 前の版の窓で変えた値は効かない
    for old in ('0.9', '0', '"abc"', 'null'):
        cfg.write_text('{"type_wild": %s}' % old, encoding='utf-8')
        assert app_library.pick_state() == {'mode': 'lottery', 'wild': 0.1}
        assert app_library.pick_extra(None, {})[:4] == ['--pick', 'lottery', '--wild', '0.1']
    assert app_library.WILD == lottery.WILD == 0.1 and not hasattr(app_library, 'WILD_RANGE')
    assert json.loads(cfg.read_text(encoding='utf-8')) == {'type_wild': None}   # 設定の項目は消さない（読まないだけ）
    assert not hasattr(app_library, 'set_pick') and not hasattr(app_library, 'count') and not hasattr(app_library, '_judge')


def test_compose_extra():
    """compose にはいつも --library＝曲の振りにくさの段のくじの型の絞り込み（library_setting.tough_filters・2026-11-28・作業ファイルの library は
    使わない＝前の★の帯・年・難易度・型の頻度は渡らない）"""
    from automap import library_setting as LS
    for w in ({'ranges': []}, {'library': None}, {'library': LU.DEFAULT}, {'library': dict(LU.DEFAULT, stars=[0, 8], diffs=['Expert'])}):
        a = app_library.compose_extra(None, w)
        assert a[0] == '--library' and LU.filters_of(a[1]) == LS.tough_filters(0)
    assert LU.filters_of(app_library.compose_extra(None, {'place': {'tough': 2}})[1]) == {'sources': ['ranked'], 'diffs': ['ExpertPlus']}


def test_migrate_old_settings():
    """前の形の設定の読み替え（2026-11-09）: 設定の無い曲は新しい曲の既定・出どころに手元の譜面（両方・出どころ無しも）はランク譜面だけに
    （手元の譜面だけの印も外す）・ランク譜面だけの設定は同じ物（今の曲の答えを変えない）"""
    from automap import library_setting as LS
    assert LS.migrate_filters(None) == LU.DEFAULT and LS.migrate_filters(None) is not LU.DEFAULT   # 無い＝既定（年は全部・2026-11-28）
    ranked = {'sources': ['ranked'], 'years': 'auto', 'stars': [0, 6.5], 'diffs': ['Expert', 'ExpertPlus'], 'freq': '珍しい'}
    assert LS.migrate_filters(ranked) is ranked
    old = {'sources': ['local'], 'stars': [4, 8], 'include_own': True, 'on_beatsaver': True, 'hard': 'ふつう'}
    assert LS.migrate_filters(old) == {'sources': ['ranked'], 'stars': [4, 8], 'hard': 'ふつう'}
    assert LS.migrate_filters({'stars': [0, 8]})['sources'] == ['ranked']   # 出どころ無し＝前は両方
    nostar = {k: v for k, v in ranked.items() if k != 'stars'}
    w = {'ranges': [1]}
    assert LS.migrate_work(w) is w   # 読み替える物が無ければ同じ物（library の無い作業ファイル＝2026-11-28 からの形）
    w2 = LS.migrate_work({'ranges': [], 'line': []})
    assert 'library' not in w2 and w2['ranges'] == []
    # 曲ごとのライブラリの設定は 2026-11-28 に外す（年・難易度・型の頻度・★の帯・置き方の難しさごと・compose の --library＝migrate_filters は別）
    w3 = {'ranges': [1], 'library': ranked, 'amount': {'mode': 'nps', 'nps': 5}}
    m3 = LS.migrate_work(w3)
    assert 'library' not in m3 and m3['ranges'] == [1] and m3['amount'] == w3['amount'] and w3['library']['stars'] == [0, 6.5]   # 元は変えない・ほかはそのまま
    assert LS.migrate_work(m3) is m3   # 何度通しても同じ
    assert 'library' not in LS.migrate_work({'library': old})
    assert 'stars' not in LU.DEFAULT and LS.all_stars(None) is None and LS.all_stars(nostar) is nostar
    assert LU.migrate_work is LS.migrate_work and LU.DEFAULT is LS.DEFAULT   # library_use からも同じ名前で


def test_stops_without_database(tmp_path, monkeypatch):
    """データベースが無い PC: 書き出しは Unavailable（「型のデータベースが使えない（理由）」・前は cache/themes.json に戻して作っていた）"""
    monkeypatch.setenv('AUTOMAP_LIBRARY', str(tmp_path / 'none.sqlite'))
    ok, err, _ = LU.available()
    assert not ok and '無い' in err
    with pytest.raises(LU.Unavailable, match='型のデータベースが使えない（'):
        LU.export(json.dumps(LU.DEFAULT))
    r = app_library.info()
    assert r['available'] is False and '無い' in r['error']


def test_with_small_database(lib, monkeypatch):
    """作り物の譜面のデータベース（tests/test_library_db.py と同じ物）: 数・★の帯ごとの曲の数・型が少なすぎれば止める"""
    db = T._ranked(lib) / 'library.sqlite'
    monkeypatch.setenv('AUTOMAP_LIBRARY', str(db))
    ok, _, info = LU.available()
    assert ok and info.get('schema_version') == library_db.SCHEMA_VERSION
    c = LU.counts({'sources': ['ranked']})
    assert c['songs'] == 3 and c['source'] == 'db' and c['stats']['diffs'] > 0
    with pytest.raises(LU.Unavailable, match='使える型'):   # 型が少なすぎる（MIN_THEMES 未満）＝止める
        LU.export({'sources': ['ranked']})
