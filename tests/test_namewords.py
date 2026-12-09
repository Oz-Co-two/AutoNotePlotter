# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""名前の字の約束と英数字の別名（automap/namewords.py・2026-12-05）: 読む側はどの言語でもいつも日本語の字と別名の両方を受け、
書く側は画面の言語で 2 通り（日本語は前と同じ）。当たらない例（block・clock・keeper・prefixed・Pre-chorus）と、マーカー名の「固定」が
作ったクリップの名前へ写って残ってしまう落とし穴も"""
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from automap import hooks, namewords, nlmf, rhythm
from automap import __main__ as cli
from automap import new_project as NP

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'app'))
import nlm_project  # noqa: E402

DK = 'expertplusstandard.dat'


@pytest.fixture
def en(monkeypatch):
    """日本語でない画面（今の言語を返す関数を差し替える）"""
    monkeypatch.setattr(namewords, 'ui_lang', lambda: 'en')


# ---- マーカーの書き込み ----

@pytest.mark.parametrize('name, want', [
    ('Chorus #drums', ('Chorus', ['ドラム'])),
    ('#drum Verse', ('Verse', ['ドラム'])),
    ('#fromhere', ('', ['ここから'])),
    ('Bridge #from-here', ('Bridge', ['ここから'])),
    ('ＣＨＯＲＵＳ ＃ＤＲＵＭＳ', ('ＣＨＯＲＵＳ', ['ドラム'])),   # 全角・大文字も（名前の字は元のまま）
    ('#DRUMS', ('', ['ドラム'])),
    ('ドラム #drums', ('', ['ドラム'])),   # 日本語の字と別名が両方あっても 1 つ
    ('★サビ #fromhere', ('サビ', ['★', 'ここから'])),   # 並びは TAGS の順
    ('#fromhere #drums', ('', ['ドラム', 'ここから'])),
    ('#drumroll', ('#drumroll', [])),   # 語の続き
    ('#drums-and-bass', ('#drums-and-bass', [])),
    ('abc#drums', ('abc#drums', [])),
    ('##drums', ('##drums', [])),
    ('drums', ('drums', [])),   # # の無い語は区間の名前
    ('from here', ('from here', [])),
])
def test_marker_aliases(name, want):
    assert namewords.parse_marker(name) == want
    assert rhythm.parse_marker(name) == want


def _old_parse(name):
    """2026-12-05 より前の決まり（全部の字を含むで見る）＝手元の曲にある名前の読み方が変わらないかを比べる"""
    name, tags = str(name or '').strip(), []
    if name.startswith('※'):
        return '', [name]
    for t in namewords.TAGS:
        if t in name:
            tags.append(t)
            name = name.replace(t, '')
    return name.strip(), tags


@pytest.mark.parametrize('name', ['★', '★サビ', 'ドラム',   # 手元の 21 曲のマーカーにある書き込み（桃源郷）
                                  'サビ', 'Aメロ', 'Bメロ', 'イントロ', '間奏', 'Cメロ', 'アウトロ', 'S5', '落ちサビ', 'ここから', 'ここから★',
                                  '※ここ振りにくい', 'サビここから', '歌', '静', '★ドラム', 'ドラムここから'])
def test_existing_names_read_the_same(name):
    assert namewords.parse_marker(name) == _old_parse(name)


def test_existing_marks_cut_and_drum_range_the_same():
    """桃源郷の形（★・★サビ・ドラム）: 区間を切るか・区間の名前・書き込み・ドラムの範囲が前と同じ"""
    ms = [{'beat': 0, 'name': 'Aメロ'}, {'beat': 16, 'name': '★サビ'}, {'beat': 24, 'name': '★'}, {'beat': 32, 'name': 'ドラム'},
          {'beat': 40, 'name': 'Bメロ'}]
    secs = rhythm.sections_from_markers(ms, 48)
    assert [(s.name, s.b0, s.b1) for s in secs] == [('Aメロ', 0, 16.0), ('サビ', 16, 40.0), ('Bメロ', 40, 48.0)]
    assert secs[1].tags == [(16.0, '★', 24.0), (24.0, '★', 32.0), (32.0, 'ドラム', 40.0)]
    assert rhythm.drum_ranges(secs[1]) == [(32.0, 40.0)] and namewords.unread_marks(ms) == []


@pytest.mark.parametrize('name, want', [
    ('ドラム', ('', ['ドラム'])), ('サビ ドラム', ('サビ', ['ドラム'])), ('サビ・ドラム', ('サビ', ['ドラム'])), ('サビ（ドラム）', ('サビ', ['ドラム'])),
    ('★ドラム', ('', ['★', 'ドラム'])), ('ドラム　サビ', ('サビ', ['ドラム'])), ('サビ(ドラム)', ('サビ', ['ドラム'])), ('サビ [ドラム]', ('サビ', ['ドラム'])),
    ('ドラム・サビ', ('サビ', ['ドラム'])), ('A・ドラム・B', ('A・B', ['ドラム'])), ('A ドラム B', ('A B', ['ドラム'])), ('サビ ドラム 2', ('サビ 2', ['ドラム'])),
    ('（サビ）ドラム', ('（サビ）', ['ドラム'])), ('ドラム（サビ）', ('（サビ）', ['ドラム'])), ('サビ（ドラム・歌）', ('サビ', ['ドラム', '歌'])),
    ('サビ「歌」', ('サビ', ['歌'])), ('【静】Aメロ', ('Aメロ', ['静'])), ('サビ+ドラム', ('サビ', ['ドラム'])), ('サビ／歌', ('サビ', ['歌'])),
    ('ドラム★サビ', ('サビ', ['★', 'ドラム'])), ('サ★ビ', ('サビ', ['★'])),
])
def test_word_marks(name, want):
    assert namewords.parse_marker(name) == want


@pytest.mark.parametrize('name, words', [
    ('ドラムソロ', ['ドラム']), ('歌い出し', ['歌']), ('静か', ['静']), ('歌詞', ['歌']), ('ドラムなし', ['ドラム']), ('ドラムサビ', ['ドラム']),
    ('サビ ドラムソロ', ['ドラム']), ('★ドラムソロ', ['ドラム']), ('静寂の歌詞', ['静', '歌']),
])
def test_words_inside_other_words_are_not_marks(name, words):
    """別の言葉の一部は印とみず、名前をそのまま区間の名前にする（報告の 1 行に出す）"""
    nm, tags = namewords.parse_marker(name)
    assert nm == name.replace('★', '') and tags == (['★'] if '★' in name else [])
    assert namewords.unread_marks([{'beat': 12, 'name': name}]) == [(12.0, name, words)]


def test_unread_line_in_the_report():
    ms = [{'beat': 40, 'name': '静か'}, {'beat': 12, 'name': 'ドラムソロ'}, {'beat': 0, 'name': 'サビ ドラム'}, {'beat': 50, 'name': '※ドラムソロ'},
          {'beat': 60, 'name': '// 歌詞'}, {'beat': True, 'name': '歌詞'}]
    line = cli._unread_line(ms)
    assert line.startswith(cli.UNREAD_HEAD) and '拍 12「ドラムソロ」・拍 40「静か」。' in line and '※' not in line and '//' not in line
    assert cli._unread_line([{'beat': 0, 'name': 'サビ ドラム'}, {'beat': 8, 'name': '★サビ'}]) == ''


def test_vocal_mark_ends_the_drum_range():
    """歌の印（別名 #vocals も）は区間を切らず、前のドラムの範囲をそこで終わらせる"""
    for voc in ('歌', '#vocals', 'Chorus #vocal'):
        secs = rhythm.sections_from_markers([{'beat': 0, 'name': 'A'}, {'beat': 8, 'name': 'ドラム'}, {'beat': 12, 'name': voc}], 16)
        assert rhythm.drum_ranges(secs[0]) == [(8.0, 12.0)]
    assert namewords.parse_marker('#vocals') == ('', ['歌']) and namewords.parse_marker('#vocalist') == ('#vocalist', [])


@pytest.mark.parametrize('name, yes', [
    ('// tricky swing here', True), ('  //x', True), ('／／メモ', True), ('※コメント', True), ('　※全角の空白の後', True),
    ('// #fromhere', True),   # コメントの中の別名は効かない
    ('a // b', False), ('/ x', False), ('Chorus', False),
])
def test_comment(name, yes):
    assert namewords.is_comment(name) is yes
    nm, tags = namewords.parse_marker(name)
    assert (nm, tags) == (('', [name.strip()]) if yes else (nm, tags))


def test_sections_and_regen_from_aliases():
    ms = [{'beat': 0, 'name': 'Verse'}, {'beat': 8, 'name': '#drums'}, {'beat': 12, 'name': 'Chorus'}, {'beat': 16, 'name': '// note'},
          {'beat': 20, 'name': '#fromhere'}, {'beat': 24, 'name': '// #fromhere'}]
    secs = rhythm.sections_from_markers(ms, 32)
    assert [s.name for s in secs] == ['Verse', 'Chorus']
    assert rhythm.drum_ranges(secs[0]) == [(8.0, 12.0)]
    assert rhythm.regen_from(ms) == 20.0
    assert rhythm.regen_from([{'beat': 4, 'name': '// #fromhere'}, {'beat': 6, 'name': 'Verse #from-here'}]) == 6.0


def test_marker_from_in_versions(tmp_path):
    """アプリの「ここから」の拍（versions._marker_from）も同じ決まり（別名・// のコメントは除く）"""
    import versions
    p = tmp_path / 'T.intent-s1.nlmf'
    proj = _proj([{'beat': 0, 'name': 'A'}, {'beat': 8, 'name': '// #fromhere'}, {'beat': 12, 'name': 'B #from-here'}, {'beat': 16, 'name': 'ここから'}])
    nlmf.save(proj, p)
    assert versions._marker_from(p) == 12.0


# ---- クリップの名前 ----

@pytest.mark.parametrize('label, yes', [
    ('自動 サビ 固定', True), ('Auto Chorus #keep', True), ('#keep', True), ('Auto A ＃ＫＥＥＰ', True), ('x #KEEP y', True),
    ('Auto block', False), ('clock', False), ('keeper', False), ('#keeper', False), ('#keep-it', False), ('prefixed', False),
    ('fixed', False), ('lock', False), ('upkeep', False), ('a#keep', False), ('keep', False),
])
def test_keep_word(label, yes):
    assert namewords.has_keep(label) is yes


@pytest.mark.parametrize('label, yes', [
    ('自動 サビ', True), ('自動', True), ('Auto Chorus', True), ('auto', True), ('AUTO x', True), ('Ａｕｔｏ x', True), ('Auto\tA', True),
    ('Automatic', False), ('Autoplay A', False), ('my Auto', False), (' 自動', False), ('', False),
])
def test_app_label(label, yes):
    assert namewords.is_app_label(label) is yes


@pytest.mark.parametrize('name, yes', [
    ('サビ', True), ('落ちサビ', True), ('Chorus', True), ('Chorus S3', True), ('Last chorus', True), ('Chorus2', True), ('ＣＨＯＲＵＳ', True),
    ('Pre-chorus', False), ('pre-chorus S2', False), ('Post-chorus', False), ('Choruses', False), ('Prechorus', False), ('Verse', False),
])
def test_chorus(name, yes):
    assert namewords.is_chorus(name) is yes


def _proj(markers=None):
    return {'format': 'nlmf', 'version': 2, 'bpm': 120, 'tempoParts': [], 'current': 'ExpertPlusStandard.dat', 'notesLanes': 1, 'lightLanes': 1,
            'markers': markers or [{'beat': 0, 'name': 'A'}, {'beat': 8, 'name': 'B'}, {'beat': 16, 'name': 'C'}, {'beat': 24, 'name': 'D'}],
            'laneStates': {'mute': [], 'solo': [], 'lock': []},
            'difficulties': {DK: {'name': 'ExpertPlusStandard.dat', 'v3': True, 'base': {}, 'notes': [], 'bombs': [], 'walls': [], 'arcs': [],
                                  'chains': [], 'lightEvents': [], 'sections': []}}}


def _notes():
    return [{'beat': b + 0.0, 'x': 1 + (i % 2), 'y': 0, 'c': i % 2, 'd': 1} for i, b in enumerate(range(1, 32))]


def _labels(p):
    return [(s['beat'], s['label']) for s in sorted(nlmf.note_clips(p['difficulties'][DK]), key=lambda s: s['beat'])]


def test_written_label_follows_the_language(en):
    """日本語でない画面: 作ったクリップの名前の頭は Auto（読む側は自動と Auto の両方を作ったまま）"""
    p = _proj()
    nlmf.put_note_lane(p, {DK: cli._cover_clips(p, _notes(), 32)})
    assert _labels(p) == [(0, 'Auto A'), (8, 'Auto B'), (16, 'Auto C'), (24, 'Auto D')]
    assert [st for _, st in nlmf.classify(p, DK)[0]] == ['app'] * 4
    assert namewords.app_label() == 'Auto' and namewords.keep_word() == '#keep'


def test_written_label_japanese_is_unchanged():
    p = _proj([{'beat': 0, 'name': 'A  B'}, {'beat': 16, 'name': ''}])
    nlmf.put_note_lane(p, {DK: cli._cover_clips(p, _notes(), 32)})
    assert _labels(p) == [(0, '自動 A  B'), (16, '自動')]   # 名前の空白も前のまま
    assert namewords.app_label() == '自動' and namewords.keep_word() == '固定'
    assert namewords.app_label('en') == 'Auto' and namewords.keep_word('en') == '#keep' and namewords.app_label('ja') == '自動'


def test_keep_in_marker_name_is_not_copied():
    """落とし穴: マーカー名の「固定」・#keep が作ったクリップの名前へ写ると、次の作り直しで「固定」扱いで残ってしまった → 固定の字だけ外す"""
    p = _proj([{'beat': 0, 'name': 'A'}, {'beat': 8, 'name': 'サビ 固定'}, {'beat': 16, 'name': 'Chorus #keep'}, {'beat': 24, 'name': '固定 D 2'}])
    nlmf.put_note_lane(p, {DK: cli._cover_clips(p, _notes(), 32)})
    assert _labels(p) == [(0, '自動 A'), (8, '自動 サビ'), (16, '自動 Chorus'), (24, '自動 D 2')]
    assert [st for _, st in nlmf.classify(p, DK)[0]] == ['app'] * 4
    assert namewords.drop_keep('Aメロ') == 'Aメロ' and namewords.drop_keep('x #keeper') == 'x #keeper'


def test_keep_alias_and_auto_light():
    """#keep を足した作ったクリップは固定・NLM の自動ライティングのクリップ（名前 Auto light・NLM の id・ライト）は作ったクリップでない"""
    p = _proj()
    nlmf.put_note_lane(p, {DK: cli._cover_clips(p, _notes(), 32, prefix='Auto')})
    st = p['difficulties'][DK]
    next(s for s in st['sections'] if s['beat'] == 8)['label'] += ' #keep'
    next(s for s in st['sections'] if s['beat'] == 16)['label'] = 'Auto light'   # 名前だけ NLM のライトと同じ（id は作ったまま）
    st['sections'].append({'id': 'n7abcd', 'beat': 0, 'track': 0, 'lk': 'l', 'len': 32, 'label': 'Auto light', 'kind': 'sheet', 'content': {}})
    light = {'id': 'n8abcd', 'beat': 0, 'track': 0, 'lk': 'n', 'len': 4, 'label': 'Auto light', 'content': {}}
    assert not nlmf.is_app_clip(light) and not nlmf.is_app_clip(st['sections'][-1])
    cls = nlmf.classify(p, DK)[0]
    assert [(s['beat'], x) for s, x in cls] == [(0, 'app'), (8, 'fixed'), (16, 'app'), (24, 'app')]   # ライトのクリップは数えない


# ---- 取り込みのマーカー・サビ ----

def _an():
    names = ['イントロ', 'Aメロ', 'Bメロ', 'サビ', 'サビ', '間奏', 'Cメロ', 'アウトロ', '']
    return {'structure': {'sections': [{'start': 8.0 * i, 'end': 8.0 * i + 8, 'label': f'S{i + 1}', 'name': n} for i, n in enumerate(names)]}}


def test_import_markers_follow_the_language():
    an = _an()
    ja = NP.markers_from_analysis(an, 'ja')
    assert [m['name'] for m in ja] == ['イントロ', 'Aメロ', 'Bメロ', 'サビ', '間奏', 'Cメロ', 'アウトロ', 'S9'] and NP.markers_from_analysis(an) == ja
    en_ = NP.markers_from_analysis(an, 'en')
    assert [m['name'] for m in en_] == ['Intro', 'Verse', 'Pre-chorus', 'Chorus', 'Interlude', 'Bridge', 'Outro', 'S9']
    assert [m['beat'] for m in en_] == [m['beat'] for m in ja]
    assert nlm_project.markers_from_analysis(an, 'en') == en_ and nlm_project.markers_from_analysis(an) == ja
    assert nlm_project.SECTION_EN == namewords.SECTION_EN
    assert an['structure']['sections'][3]['name'] == 'サビ'   # 解析の中身は日本語のまま


def test_import_build_and_preview_in_english(en, tmp_path):
    au = tmp_path / 'song.wav'
    sf.write(str(au), np.zeros((4410, 2), dtype='float32'), 44100)
    an = dict(_an(), grid={'bpm': 100.0, 'leadMs': 0})
    p = NP.build(au, an, title='t', artist='a')
    assert [m['name'] for m in p['markers']][:4] == ['Intro', 'Verse', 'Pre-chorus', 'Chorus']
    assert NP.set_preview(p) == 14.4   # 最初の Chorus（拍 24＝14.4 秒）。Pre-chorus（拍 16）ではない
    q = NP.build(au, an, title='t', artist='a')
    q['markers'] = [m for m in q['markers'] if m['name'] != 'Chorus']
    assert NP.set_preview(q) == 12   # サビが無い（Pre-chorus はサビでない）＝NLM の既定のまま（info の 12）


def test_hooks_chorus_from_english_markers():
    ms = [{'beat': 0, 'name': 'Verse'}, {'beat': 8, 'name': 'Pre-chorus'}, {'beat': 16, 'name': 'Chorus S3'}, {'beat': 24, 'name': 'サビ'}]
    v, _ = hooks._per_beat(32, list(range(0, 32, 4)), [], ms, [])
    assert list(np.nonzero(v)[0]) == list(range(16, 32))
