# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""前の版から上げた人への知らせ（2026-11-30・版を上げた人の目の確かめで見つけた 2・3・5）:
- 読み替えで外した区間の指示の名前を区間の dropped に覚える（一覧の札と帯に「除いた指示（今は効かない）」）。作る側・「変えた所だけ」の比べは読まない
- 部分の作り直し（区間だけ・「ここから」）の後と「ここから」のある曲の作り方の知らせ（versions.make_change の part・marker）
- 基準と作り方の違う派生（versions.derived_old → 未反映の知らせの derived・展開の窓の make_old・書き出しの窓の make_mix）"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from automap import __main__ as cli
from automap import intent, make_mark, nlmf
from automap import library_setting as LS

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT / 'tests'))
from test_versions import DK, _gen, _proj  # noqa: E402

EK = 'expertstandard.dat'


@pytest.fixture
def app(tmp_path, monkeypatch):
    """写しの場所で server・versions・expand をつなぐ（本物の設定を読まない）→ (server, versions, 結果のファイル)"""
    import expand
    import library
    import server
    import versions
    monkeypatch.setattr(library, 'melody_extra', lambda: ['--drum-map'])   # 今の作り方＝ドラムの両手（手本の箱の表は使わない）
    monkeypatch.setattr(server, 'OUT', tmp_path / 'out')
    monkeypatch.setattr(server, 'CACHE', tmp_path / 'cache')
    monkeypatch.setattr(server, 'CONFIG', tmp_path / 'config.local.json')
    (tmp_path / 'out').mkdir()
    versions.routes(server)
    expand.routes(server)
    p = tmp_path / 'out' / 'T.intent-s1.nlmf'
    cli._save(_proj(), p)
    server.save_work(p, {'ranges': [{'b0': 8, 'b1': 16, 'set': {'amount': 1}}], 'line': [], 'auto_rest': {'on': False, 'b': None}})
    return server, versions, p


NOW = make_mark.line(make_mark.of_argv(['--drum-map']))   # 今の作り方の報告の行


def test_migrate_remembers_dropped():
    """読み替えで外した項目の名前を区間の dropped に（中身が無くなった区間も消さない）・元は変えない・何度通しても同じ・前の dropped に足す"""
    w = {'ranges': [{'b0': 0, 'b1': 4, 'set': {'rare': 1}}, {'b0': 4, 'b1': 8, 'set': {'height': 1, 'amount': 1}},
                    {'b0': 8, 'b1': 12, 'set': {'band': [0, 6.5]}}, {'b0': 12, 'b1': 16, 'set': {'band': -1}},
                    {'b0': 16, 'b1': 20, 'set': {'variety': 1, 'rare': '定番'}}, {'b0': 20, 'b1': 24, 'set': {'amount': 1, 'height': -1}},
                    {'b0': 24, 'b1': 28, 'set': {'rare': 1}, 'dropped': ['型の幅', '★の帯（★の範囲）']}]}
    before = json.dumps(w, ensure_ascii=False, sort_keys=True)
    m = LS.migrate_work(w)
    assert json.dumps(w, ensure_ascii=False, sort_keys=True) == before
    assert [r['set'] for r in m['ranges']] == [{}, {'amount': 1}, {}, {'tough': -1}, {}, {'amount': 1, 'height': -1}, {}]
    assert [r.get('dropped') for r in m['ranges']] == [['型の幅'], ['腕の高さ（上げる側）'], ['★の帯（★の範囲）'], None,
                                                       ['型の幅', '型の変わり方'], None, ['型の幅', '★の帯（★の範囲）']]
    assert m['ranges'][5] is w['ranges'][5] and LS.migrate_work(m) is m   # 下げる側の腕の高さは残す・2 回目は同じ物


def test_dropped_is_not_read_by_the_maker(app):
    """dropped は作る側（server.intent_table）に渡らない・保存で消えない・外れただけでは「変えた所だけ」が前の譜面に寄せるのをやめない"""
    server, V, p = app
    w = server.load_work(p)
    w['ranges'] = [{'b0': 8, 'b1': 16, 'set': {'amount': 1, 'rare': 1}}, {'b0': 16, 'b1': 24, 'set': {'height': 1}}]
    server.save_work(p, w)   # 前の版で付けた形（読み替える前）のまま作り直した版
    _gen(server, V, p, 'j1', 1)
    V._report_path(p).write_text(f'- 打点 31\n{NOW}\n', encoding='utf-8')   # 今の作り方で作った（作り方の知らせは出ない）
    assert V.pending(p)['state'] == 'none'
    w2 = server.load_work(p)   # 読む時に外す（区間は残り、外した名前が dropped に）
    assert [(r['set'], r.get('dropped')) for r in w2['ranges']] == [({'amount': 1}, ['型の幅']), ({}, ['腕の高さ（上げる側）'])]
    t = server.intent_table(w2)
    assert all(set(r) == {'b0', 'b1', 'set'} for r in t['ranges'])   # 作る側には渡さない
    server.save_work(p, w2)   # 画面の保存（store.js の workBody が dropped を持ち回る）
    raw = json.loads(server.work_path(p).read_text(encoding='utf-8'))
    assert [r.get('dropped') for r in raw['ranges']] == [['型の幅'], ['腕の高さ（上げる側）']] and 'rare' not in raw['ranges'][0]['set']
    assert [r.get('dropped') for r in server.load_work(p)['ranges']] == [['型の幅'], ['腕の高さ（上げる側）']]   # 次に開いても札が出る
    d = V.pending(p)
    assert d['state'] == 'none' and d['items'] == [] and d['settings'] == []   # 「変えた所」にならない＝前の譜面に寄せたまま
    pt, ct = server.intent_table(V._ver_work(p, d['version']['id'])), server.intent_table(server.load_work(p))
    assert intent.changed_ranges(pt, ct)[0] == []


def test_part_and_marker(app):
    """作り方が変わった時の知らせ: 今の作り方で部分だけ作り直した後（報告に作り方の行＝前の印と部分の行）と「ここから」のある曲"""
    server, V, p = app
    _gen(server, V, p, 'j1', 1)
    rp = V._report_path(p)
    old = make_mark.line(make_mark.OLD)
    rp.write_text('- 打点 31\n- 「ここから」（拍 12）より前は結果のファイルのまま残した（ノーツ 9・ほか 0）。後ろだけ作り直した\n', encoding='utf-8')
    assert V.pending(p)['make']['part'] is None   # 作り方の行の無い報告＝前の版（曲の全部が前の作り方）
    rp.write_text(f'- 打点 31\n{old}\n- 「ここから」（拍 12）より前は結果のファイルのまま残した（ノーツ 9・ほか 0）。後ろだけ作り直した\n', encoding='utf-8')
    assert V.pending(p)['make']['part'] == {'kind': 'from', 'b': 12.0}
    rp.write_text(f'- **選んだ区間（拍 8〜16）だけ作り直した**。外は結果のファイルの今の譜面のまま（区間をまたぐクリップは境目で分けた）\n{old}\n', encoding='utf-8')
    assert V.pending(p)['make']['part'] == {'kind': 'only', 'b': [8.0, 16.0]}
    rp.write_text(f'- 打点 31\n{NOW}\n', encoding='utf-8')
    assert V.pending(p)['make'] is None   # 今の作り方で全部作り直した後
    rp.write_text('- 打点 31\n', encoding='utf-8')
    proj = nlmf.load(p)
    proj['markers'] += [{'beat': 20, 'name': '※ここから（メモ）'}, {'beat': 12, 'name': 'ここから'}, {'beat': 28, 'name': 'ここから'}]
    cli._save(proj, p)
    mk = V.pending(p)['make']
    assert mk['marker'] == 12.0 and mk['part'] is None and mk['why'] == '作り方が新しくなった'


def _with_derived(p, report_md):
    """結果のファイルに派生（Expert・基準と同じノーツ）を足し、派生の報告を書く"""
    proj = nlmf.load(p)
    st = json.loads(json.dumps(proj['difficulties'][DK]))
    st['name'] = 'ExpertStandard.dat'
    proj['difficulties'][EK] = st
    cli._save(proj, p)
    p.with_name('T.intent-s1.Expert.report.md').write_text(report_md, encoding='utf-8')


def test_derived_old(app, monkeypatch):
    """基準と作り方の違う派生: 未反映の知らせ（作り直すの印には入れない）・展開の窓の札・書き出しの窓の注意。展開し直してそろえば出ない"""
    import bsexport
    import expand
    server, V, p = app
    _gen(server, V, p, 'j1', 1)
    V._report_path(p).write_text(f'- 打点 31\n{NOW}\n', encoding='utf-8')   # 基準は今の作り方で作り直した
    _with_derived(p, '- 打点 31\n')   # 派生は前の版で展開したまま（作り方の行が無い）
    d = V.pending(p)
    assert d['make'] is None and d['state'] in ('none', 'some')
    assert d['derived'] == {'diffs': [{'diff': 'Expert', 'text': 'Expert', 'was': '前の作り'}], 'base': 'ドラムの両手・両手も量に', 'base_diff': 'ExpertPlus'}
    rows = {r['diff']: r for r in expand.info(p)['diffs']}
    assert rows['Expert']['make_old'] == '前の作り' and rows['ExpertPlus']['make_old'] is None
    monkeypatch.setattr(bsexport, 'candidates', lambda cfg=None: [])
    ctx = SimpleNamespace(OUT=p.parent, CONFIG=server.CONFIG, out_file=lambda f: p.parent / Path(f).name, busy=lambda f: False, cli=cli)
    assert bsexport.plan(ctx, p.name)['make_mix']['diffs'][0]['diff'] == 'Expert'
    p.with_name('T.intent-s1.Expert.report.md').write_text(f'- 打点 31\n{NOW}\n', encoding='utf-8')   # 展開し直した
    assert V.pending(p)['derived'] is None and V.derived_old(p) is None
    assert {r['diff']: r for r in expand.info(p)['diffs']}['Expert']['make_old'] is None
    V._report_path(p).write_text('- 打点 31\n', encoding='utf-8')   # 基準が前の作り方に戻った（履歴から戻した）＝基準の知らせが出る
    d = V.pending(p)
    assert d['make'] and d['derived']['diffs'][0]['was'] == 'ドラムの両手・両手も量に'   # 画面は基準の知らせだけ出す（pending.js の derOf）
