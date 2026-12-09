# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""区間の指示・別の案の「★の帯」（2026-11-26 に除いた・振りにくさの段 set.tough・compose --tough に置き換え・docs/除いた物.md）:
作る側は区間の set.band が来ても効かない（報告に 1 行・前の譜面に寄せる所も変えない・自動の同じ振りが避けない）。前の作業ファイルの
set.band は読む時に set.tough へ読み替える（library_setting.migrate_work・tests/test_tough_ui.py）。compose の --band も除いた"""
import json
from types import SimpleNamespace

import pytest

from automap import intent, library_use
from automap import __main__ as cli
from test_anchor import BARS, EMPTY, _t

pytestmark = pytest.mark.usefixtures('pinned_scale')


def test_band_names_left_for_the_rating_tool():
    """★の帯の名前と並べ方は★の物差しの更新の比べの表（tools/library_build/update_rating.py）だけが使う。値の読み方は除いた"""
    assert library_use.stars_text([8, 12]) == '★8〜12' and library_use.stars_text(None) == '★全部'
    assert len(library_use.band_choices(library_use.rating_scale.BANDS)) == 6
    for name in ('band_of', 'band_text'):
        assert not hasattr(intent, name)
    for name in ('BAND_BASE', 'BAND_STEPS', 'BAND_CHOICES', 'band_songs'):
        assert not hasattr(library_use, name)
    from automap import library_setting
    assert not hasattr(library_setting, 'BAND_BASE')


def test_band_is_dropped_from_the_maker():
    """作る側から除いた物: 区間の★の帯は小節のテーマを選び直さない・形の設定にならない・ライブラリの帯の書き出しとその帯らしさも無い"""
    it = {'ranges': [{'b0': 0, 'b1': 8, 'set': {'band': 1}}, {'b0': 8, 'b1': 12, 'set': {'band': [8, 12], 'variant': 2}}]}
    assert intent.theme_ranges(it) == [(8, 12, 2, False)]
    assert cli._variant_ranges(it, 0, None) == [(8, 12, 2, '意思入れ')]
    for name in ('band_stars', 'band_filters', 'export_band', 'band_lift', 'band_base', 'band_counts', 'lift_of'):
        assert not hasattr(library_use, name)
    for name in ('_band_themes', '_band_line', '_band_lines', '_cli_band'):
        assert not hasattr(cli, name)
    from automap import style, theme
    assert not hasattr(style, 'W_LIFT') and not hasattr(theme, 'lift_score')
    assert 'band' not in intent.FORM_THEME and 'band' in intent.DIFF_SKIP


def test_band_is_not_a_changed_range_for_the_previous_chart():
    """前の譜面に寄せる: ★の帯を足した・変えた・消した区間は「指示が変わった所」にしない（効かない指示＝前の作業ファイルに残っていても・
    画面が外しても、寄せる所は変わらない）。ほかの指示と一緒の区間は、ほかの指示で比べる"""
    assert intent.changed_ranges(EMPTY, _t((9, 14, {'band': 1})), BARS, 32) == ([], False, [])
    assert intent.changed_ranges(_t((8, 16, {'band': 1})), _t((8, 16, {'band': [8, 12]})), BARS, 32) == ([], False, [])
    assert intent.changed_ranges(_t((8, 16, {'band': 1, 'amount': 1})), _t((8, 16, {'amount': 1})), BARS, 32) == ([], False, [])
    free, _, _ = intent.changed_ranges(_t((8, 16, {'band': 1})), _t((8, 16, {'amount': 1})), BARS, 32)
    assert free == [(8, 16)]


def test_band_only_ranges_do_not_block_repeats():
    """★の帯だけの区間は、自動の同じ振り・続けて左右反転が避けない（効かない指示）。ほかの指示と一緒なら今まで通り避ける。
    コメントだけの区間も避けない（2026-11-28）"""
    it = {'ranges': [{'b0': 0, 'b1': 8, 'set': {'band': 1}}, {'b0': 8, 'b1': 16, 'set': {'band': 1, 'amount': 1}},
                     {'b0': 16, 'b1': 24, 'set': {'band': -1, 'tough': 2}}, {'b0': 24, 'b1': 32, 'set': {'comment': 'x'}},
                     {'b0': 32, 'b1': 40, 'set': {'band': 1, 'comment': 'x'}}]}
    assert cli._user_avoid(it) == [(8.0, 16.0)]


def test_dropped_line_and_hard(tmp_path):
    """報告の「除いた指示」の行: 区間の★の帯・ライブラリの設定の置き方の難しさ（hard）が来た時だけ（アプリは読む時に読み替えるので
    出ない＝手で作った表・--library の時）。hard は --library から外す（型の絞り込みに使わない）"""
    a = SimpleNamespace(library=json.dumps({'sources': ['ranked'], 'freq': '珍しい', 'hard': 'ふつう'}, ensure_ascii=False))
    hard = cli._drop_hard(a)
    assert hard == 'ふつう' and json.loads(a.library) == {'sources': ['ranked'], 'freq': '珍しい'}
    assert cli._drop_hard(a) is None and cli._drop_hard(SimpleNamespace(library=None)) is None
    it = {'ranges': [{'b0': 0, 'b1': 8, 'set': {'band': 1}}, {'b0': 8, 'b1': 12, 'set': {'amount': 1}}]}
    line = cli._dropped_line(a, it, hard)
    assert line.startswith('- 除いた指示（振りにくさの段・作り方の見直しで外した）: 区間の★の帯（拍 0〜8）・'
                           'ライブラリの設定の置き方の難しさ（ふつうまで）') and line.endswith('は効かない（型は曲の設定の範囲から選んだ）')
    it2 = {'ranges': [{'b0': 4, 'b1': 8, 'set': {'rare': 1}}]}   # 型の幅・--rare（2026-11-28 に除いた）
    assert cli._dropped_line(SimpleNamespace(rare=True), it2, None).startswith('- 除いた指示（振りにくさの段・作り方の見直しで外した）: 区間の型の幅（拍 4〜8）・--rare')
    assert cli._dropped_line(SimpleNamespace(), {'ranges': [it['ranges'][1]]}, None) == ''


def test_compose_cli_has_no_band(monkeypatch):
    """compose の --band は除いた（アプリはもう渡さない）"""
    monkeypatch.setattr(cli, 'cmd_compose', lambda a: None)
    with pytest.raises(SystemExit):
        cli.main(['compose', 'x.nlmf', '--stems', 'y', '--band', '+1'])
