# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""振りにくさのつまみ（アプリの側・2026-11-26・docs/ライブラリ仕様.md 6.15・2026-11-28 から型の範囲も段から）: 段の定数・前の設定の読み替え（library.hard・展開の行の
★の帯と置き方の難しさ・区間の set.band）・compose への --tough（曲全体・展開の派生・取り込みの最初の譜面）・画面が読む段・
前の版と今の作業ファイルを同じ決まりで読む（変えた所だけは前の譜面に寄せる）・別の案は★の帯を渡さない"""
import json
import sys
import time
from pathlib import Path

import pytest

from automap import diffs, library_setting as LS, library_use as LU

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
import library as AL  # noqa: E402
import expand as XP  # noqa: E402
import importer as IM  # noqa: E402
from test_versions import app  # noqa: E402,F401  （写しの場所で server と versions をつなぐ）


def test_steps_are_one_constant():
    """段は library_setting の 1 か所（+3 を外すのはこの並びから消すだけ）。名前・説明・区間の差もそこから。難易度の並びは diffs と同じ"""
    assert LS.TOUGH_STEPS == (-2, -1, 0, 1, 2, 3) and set(LS.TOUGH_TEXT) >= set(LS.TOUGH_STEPS) and LS.TOUGH_DIFF == (-2, -1, 1, 2)
    assert LS.DIFF_ORDER == tuple(diffs.ORDER)
    assert [LS.tough_of(v) for v in (-5, -2, 0.4, 2.6, 9, None, True, 'x')] == [-2, -2, 0, 3, 3, 0, 0, 0]
    info = AL.info()
    assert info['tough_steps'] == list(LS.TOUGH_STEPS) and info['tough_text']['-2'] == 'かなり素直' and info['tough_text']['3'] == 'よく動く'
    assert info['tough_diff'] == [-2, -1, 1, 2] and 'bands' not in info and 'hard' not in info


def test_expand_row_tough_select_is_hard_first():
    """展開の行の振りにくさの選び（ドロップダウン）は「既定」の下に +3 よく動く → −2 かなり素直（2026-12-08 利用者「上が動きが大きく・
    下が簡単に」・縦の並びは上＝難しい）。段の一覧（TOUGH_STEPS・/api/library の tough_steps）は −2 → +3 のまま＝画面で逆に並べる。
    本物の画面の並びは見えない Edge の #xtest で確かめた（字で確かめ・Node を使わない）"""
    js = (ROOT / 'app' / 'static' / 'js' / 'expand.js').read_text(encoding='utf-8')
    i = js.index('function overSelects(d)')
    body = js[i:js.index('\n}\n', i)]
    assert "opt('inherit'" in body and body.index("opt('inherit'") < body.index('toughSteps()')   # 「既定」が一番上
    assert 'toughSteps().slice().reverse().map(' in body and body.count('toughSteps()') == 1


def test_tough_default_for_derived():
    """展開の既定: 基準より易しい難易度は 1 段下がるごとに −1（下限 −2）・同じか難しい難易度は曲の段のまま"""
    td = LS.tough_default
    assert [td('ExpertPlus', d, 0) for d in diffs.ORDER] == [-2, -2, -2, -1, 0]
    assert [td('Hard', d, 1) for d in diffs.ORDER] == [-1, 0, 1, 1, 1]
    assert td('Normal', 'Easy', -2) == -2 and td('Expert', 'ExpertPlus', 3) == 3 and td('ExpertPlusStandard.dat', 'Expert', 0) == -1


def test_migrate_hard_band_and_rows():
    """前の設定の読み替え（今の作業ファイルと履歴の版の両方・元は変えない・何度通しても同じ）"""
    w = {'library': {'sources': ['ranked'], 'hard': 'やさしい', 'stars': [0, 6.5], 'freq': '定番'}, 'diff': 'Normal',
         'expand': {'base': 'Normal', 'targets': [
             {'diff': 'Easy', 'mode': 'band', 'library': {'stars': [0, 6.5], 'hard': 'ふつう'}, 'over': {'hard': 'やさしい', 'freq': '定番'}},
             {'diff': 'Hard', 'mode': 'all', 'library': {'sources': ['ranked']}, 'over': {'hard': 'ふつう'}},
             {'diff': 'Expert', 'mode': 'plan', 'library': {'sources': ['ranked']}}]},
         'ranges': [{'b0': 0, 'b1': 4, 'set': {'band': -1}}, {'b0': 4, 'b1': 8, 'set': {'band': [0, 6.5], 'amount': 1}},
                    {'b0': 8, 'b1': 12, 'set': {'band': 3}}, {'b0': 12, 'b1': 16, 'set': {'amount': 1}}]}
    before = json.dumps(w, ensure_ascii=False, sort_keys=True)
    m = LS.migrate_work(w)
    assert json.dumps(w, ensure_ascii=False, sort_keys=True) == before   # 元は変えない
    assert 'library' not in m and m['place'] == {'tough': -1}   # 曲のライブラリの設定は外す（2026-11-28）・やさしいまで → −1
    e, h, x = m['expand']['targets']
    # Easy: 曲の段 −1・基準 Normal より 1 段易しい＝既定 −2 → 1 段下 → −2 で止まる・行の型の範囲・型の頻度・hard・行の種類は外す（2026-11-28）
    assert e == {'diff': 'Easy', 'tough': -2}
    assert h == {'diff': 'Hard'} and x == {'diff': 'Expert'}   # ふつうまで＝外すだけ
    assert [r['set'] for r in m['ranges']] == [{'tough': -1}, {'amount': 1}, {'tough': 2}, {'amount': 1}]   # 帯の段の数 → 差（±2 で止める）・[下, 上] は外す
    assert m['ranges'][3] is w['ranges'][3] and LS.migrate_work(m) is m
    # ふつうまで・難しいまでは外すだけ・place.tough がもうあればそのまま・読み替える物が無ければ同じ物
    assert LS.migrate_work({'library': {'sources': ['ranked'], 'hard': 'ふつう'}}) == {}
    k = LS.migrate_work({'library': {'sources': ['ranked'], 'hard': 'やさしい'}, 'place': {'side': True, 'tough': 2}})
    assert k['place'] == {'tough': 2}   # 置き方の決まりのチェックは外す（振りにくさの段に・2026-11-26）
    assert 'place' not in LS.migrate_work({'place': {'side': True, 'skew': True}})
    assert LS.migrate_work({'library': {'sources': ['ranked'], 'hard': 'やさしい'}, 'place': {'skew': True}})['place'] == {'tough': -1}
    same = {'place': {'tough': 1}, 'ranges': [{'b0': 0, 'b1': 4, 'set': {'tough': 1}}], 'expand': {'targets': [{'diff': 'Hard', 'ratio': 0.8, 'tough': -1}]}}
    assert LS.migrate_work(same) is same


def test_place_extra_and_compose_extra():
    """曲全体の振りにくさ（place.tough）→ --tough N（0 は足さない）・展開の派生は上書き。くじの型の絞り込み（--library）は振りにくさの段から
    （2026-11-28・作業ファイルの library は使わない＝前の hard・★の帯・年・難易度・型の頻度も渡らない）"""
    assert AL.place_extra(None, {}) == [] and AL.place_extra(None, {'place': {'tough': 0}}) == []
    assert AL.place_extra(None, {'place': {'tough': -1}}) == ['--tough', '-1']
    assert AL.place_extra(None, {'place': {'side': True, 'tough': 3}}) == ['--tough', '3']
    assert AL.place_extra(None, {'place': {'tough': 2}}, tough=0) == [] and AL.place_extra(None, {}, tough=-2) == ['--tough', '-2']
    a = AL.compose_extra(None, {'library': dict(LU.DEFAULT, hard='やさしい', stars=[0, 8], freq='定番', diffs=['ExpertPlus'])})
    assert json.loads(a[1]) == LS.tough_filters(0) == {'sources': ['ranked'], 'diffs': ['Expert', 'ExpertPlus']}
    assert json.loads(AL.compose_extra(None, {'place': {'tough': -2}})[1])['diffs'] == ['Hard', 'Expert']
    assert json.loads(AL.compose_extra(None, {'place': {'tough': 3}})[1])['diffs'] == ['ExpertPlus']


def test_intent_table_and_prev_version(app):  # noqa: F811
    """区間の set.tough は意思入れの表へそのまま。前のアプリが書いた作業ファイル（library.hard・区間の★の帯）の版と、読み替えた今の
    作業ファイルを同じ決まりで読む＝「変えた所だけ」は前の譜面に寄せたまま・未反映の知らせも出ない。振りにくさを変えたら曲の全体の設定
    （振りにくさ）を変えた＝寄せない"""
    server, versions, p = app
    old = dict(server.load_work(p), library={'sources': ['ranked'], 'hard': 'やさしい'},
               ranges=[{'b0': 8, 'b1': 16, 'set': {'amount': 1, 'band': -1}}])
    server._write_work(p, old)
    versions.snapshot(p, 'generate', work=json.dumps(old, ensure_ascii=False), report='', as_written=True, dedupe=False)
    w = server.load_work(p)
    assert w['place'] == {'tough': -1} and w['ranges'][0]['set'] == {'amount': 1, 'tough': -1} and 'library' not in w
    assert server.intent_table(w)['ranges'][0]['set'] == {'amount': 1, 'tough': -1}
    assert versions.compose_extra(p, w)[0] == '--prev-intent' and versions.pending(p)['state'] == 'none'
    assert AL.place_extra(p, w) == ['--tough', '-1']
    ex = versions.compose_extra(p, dict(w, place={'tough': 1}))
    assert ex[0] == '--no-anchor' and '振りにくさ' in ex[1]


def test_dropped_place_checks_do_not_count_as_a_change(app):  # noqa: F811
    """前の版の作業ファイルに置き方の決まりのチェック（place.side・skew）が残っていても、今の作業ファイルと同じ決まりで読む（両方から外す）
    ＝外れただけでは「曲の全体の設定を変えた」にならず、変えた所だけは前の譜面に寄せる。振りにくさは残る"""
    server, versions, p = app
    old = dict(server.load_work(p), place={'side': True, 'skew': True, 'tough': 1})
    server._write_work(p, old)
    versions.snapshot(p, 'generate', work=json.dumps(old, ensure_ascii=False), report='', as_written=True, dedupe=False)
    w = server.load_work(p)
    assert w['place'] == {'tough': 1}
    assert versions.compose_extra(p, w)[0] == '--prev-intent' and versions.pending(p)['state'] == 'none'
    assert AL.place_extra(p, w) == ['--tough', '1']


def test_expand_plan_and_target(monkeypatch):
    """展開: /api/expand/plan の各派生に既定の振りにくさ・行の振りにくさは整数（範囲の外は断る）・行の型の範囲（library）は受けても使わない
    （2026-11-28・型の範囲は行の振りにくさの段から）"""
    t = XP._norm_target({'diff': 'Hard', 'ratio': 0.8, 'library': {'sources': ['ranked'], 'stars': [0, 5], 'hard': 'やさしい'}, 'tough': -2}, 'ExpertPlus')
    assert t == {'diff': 'Hard', 'ratio': 0.8, 'tough': -2}
    assert XP._norm_target({'diff': 'Hard', 'ratio': 0.8}, 'ExpertPlus')['tough'] is None
    for bad in (4, -3, 1.5, 'x', True):
        with pytest.raises(ValueError):
            XP._norm_target({'diff': 'Hard', 'ratio': 0.8, 'tough': bad}, 'ExpertPlus')
    C = type('C', (), {})()
    C.out_file = lambda f: Path(f)
    C.load_work = lambda p: {'place': {'tough': 1}}
    C.song_of = lambda p: '曲'
    monkeypatch.setattr(XP, 'C', C)
    r = XP.plans({'file': 'x.nlmf', 'base': 'Expert', 'targets': ['ExpertPlus', 'Hard', 'Normal', 'Easy'], 'step_pct': 10})
    assert r['tough'] == 1 and {d: x['tough'] for d, x in r['plans'].items()} == {'ExpertPlus': 1, 'Hard': 0, 'Normal': -1, 'Easy': -2}
    assert r['plans']['Easy']['types'] == LS.types_text(-2, 'Easy') and 'Easy・Normal・Hard・Expert の譜面' in r['plans']['Easy']['types']
    assert r['plans']['ExpertPlus']['ratio'] == 1.1 and r['plans']['Hard']['types'] == LS.types_text(0, 'Hard')


def test_import_settings_tough(tmp_path, monkeypatch):
    """取り込みの基本設定の振りにくさ（初めの値 0）→ 作業ファイルの place.tough → 最初の譜面の compose に --tough"""
    import server
    out, cache = tmp_path / 'out', tmp_path / 'cache'
    out.mkdir()
    (cache / '曲').mkdir(parents=True)
    (cache / '曲' / 'separate.json').write_text('{}', encoding='utf-8')
    (out / '曲.nlmf').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(server, 'OUT', out)
    monkeypatch.setattr(server, 'CACHE', cache)
    monkeypatch.setattr(server, 'JOBS', {})
    monkeypatch.setattr(IM, 'WAIT_POLL', 0.02)
    cmds = []
    monkeypatch.setattr(IM, 'run_cmd', lambda job, cmd: cmds.append([str(c) for c in cmd]))
    assert IM.settings_of(None)['tough'] == 0 and IM.settings_of(None, tough=None)['tough'] == 0
    with pytest.raises(ValueError):
        IM.settings_of(None, tough=5)
    st = IM.settings_of(None, tough=-1)
    assert st['tough'] == -1 and 'library' not in st and '振りにくさ -1' in st['short']
    steps = IM.plan(server, Path('x.wav'), '曲', '曲', '', info={'soundfile': True}, wait=True)
    j = server.start_job('曲.intent-s1.nlmf', steps, kind=IM.KIND, song='曲', settings=st)
    t0 = time.time()
    while j['state'] == 'running' and time.time() - t0 < 5:
        time.sleep(0.01)
    assert j['state'] == 'done', j['log']
    w = json.loads((out / '曲.intent-s1.automap.json').read_text(encoding='utf-8'))
    assert w['place'] == {'tough': -1} and cmds[0][cmds[0].index('--tough') + 1] == '-1'


def test_candidates_have_no_band(app, monkeypatch):  # noqa: F811
    """別の案: ★の帯を渡さない（2026-11-26 に除いた・start_cands に band は無い）。前に★の帯で作った案の控え（band）も読めて、
    これにしても区間に★の帯を書かない"""
    from test_versions import _cands
    server, V, p = app
    got = []
    monkeypatch.setattr(server, 'start_generate', lambda p_, only=None, out=None, extra=(), kind='generate', **m: got.append([str(x) for x in extra])
                        or {'state': 'done', 'took': 0.1, 'report': ''})

    def fake_job(file, steps, kind='generate', **meta):
        job = {'id': 'j', 'log': '', 'state': 'running'}
        for _, fn in steps:
            fn(job)
        return job
    monkeypatch.setattr(server, 'start_job', fake_job)
    with pytest.raises(TypeError):
        V.start_cands(p, [8, 16], n=1, band=-1)
    V.start_cands(p, [8, 16], n=1, rare=True)
    assert got == [['--variant', '1', '--rare']] and 'band' not in V._cand_meta(p)
    V.drop_cands(p)
    _cands(V, p)
    mp = V.cand_dir(p) / 'index.json'
    meta = json.loads(mp.read_text(encoding='utf-8'))
    meta['band'] = -1
    meta['cands'][0]['band'] = [8, 12]   # 前のアプリが★の帯で作った案
    mp.write_text(json.dumps(meta), encoding='utf-8')
    assert V.cands_view(p)['cands']
    r = V.choose(p, 1)
    assert 'band' not in r and 'band' not in r['version'].get('cand', {}) and '★' not in r['version']['title']


def test_workio_carries_tough_not_place_checks():
    """付けた指示の読み込みの「振りにくさ」は place.tough を運ぶ（前は side・skew だけで、読み込むと振りにくさが 0 に戻った）・side・skew は運ばない"""
    import workio
    w = workio.app_work({'ranges': [], 'line': [], 'place': {'side': True, 'skew': True, 'tough': 2}})
    assert w['place'] == {'tough': 2}
    assert workio.app_work({'ranges': [], 'line': [], 'place': {'side': True}})['place'] is None
    assert workio.app_work({'ranges': [], 'line': []})['place'] is None


def test_old_work_files_lose_the_type_settings_quietly(app):  # noqa: F811
    """前の版（v1.1.0・2026-11-28 より前の master）の作業ファイルと履歴の版: 曲のライブラリの設定（年の自動・年の一覧・難易度・型の頻度・★の帯）と
    展開の行の型の範囲・型の頻度は読む時に外す（library_setting.migrate_work）。保存で外した物だけが消え（量の目安・振りにくさ・展開の量と
    振りにくさ・区間の指示は残る）・エラーにならない・「曲の全体の設定を変えた」にならない（変えた所だけは前の譜面に寄せたまま・未反映の知らせなし）"""
    server, versions, p = app
    old = dict(server.load_work(p),
               library={'sources': ['ranked'], 'years': 'auto', 'auto_v': 2, 'diffs': ['ExpertPlus'], 'freq': '珍しい', 'rarity': '珍しい',
                        'stars': [0, 8.5]},
               amount={'mode': 'nps', 'nps': 5.5}, place={'tough': 1, 'side': True},
               expand={'base': 'ExpertPlus', 'up': 0, 'down': 2, 'step_pct': 10, 'targets': [
                   {'diff': 'Expert', 'ratio': 0.9, 'auto_ratio': True, 'library': {'sources': ['ranked'], 'year_set': [2022, 2024], 'diffs': ['Expert']},
                    'over': {'freq': '定番'}, 'note': 'x'},
                   {'diff': 'Hard', 'ratio': 0.8, 'auto_ratio': False, 'mode': 'band', 'library': {'stars': [0, 5]}, 'tough': -2}]})
    server._write_work(p, old)
    versions.snapshot(p, 'generate', work=json.dumps(old, ensure_ascii=False), report='', as_written=True, dedupe=False)
    w = server.load_work(p)
    assert 'library' not in w and w['amount'] == old['amount'] and w['place'] == {'tough': 1} and w['ranges'] == old['ranges']
    assert w['expand']['targets'] == [{'diff': 'Expert', 'ratio': 0.9, 'auto_ratio': True, 'note': 'x'},
                                      {'diff': 'Hard', 'ratio': 0.8, 'auto_ratio': False, 'tough': -2}]
    assert w['expand']['down'] == 2 and versions.pending(p)['state'] == 'none' and versions.compose_extra(p, w)[0] == '--prev-intent'
    sw = server.save_work(p, w)   # 画面の保存（PUT /api/work と同じ）
    raw = json.loads(server.work_path(p).read_text(encoding='utf-8'))
    assert 'library' not in raw and raw['amount'] == old['amount'] and raw['expand']['targets'][1]['tough'] == -2
    # 保存の時刻（saved・秒まで）は保存のたびに付け直す＝fixture の保存と別の秒になると w と違う（前は w とそのまま比べて、
    # CPU が混むと数十回に 1 回落ちた）。ほかの項目は保存の前に読んだ物のまま
    assert server.load_work(p) == dict(w, saved=sw['saved']) and versions.pending(p)['state'] == 'none'
    assert AL.place_extra(p, w) == ['--tough', '1'] and json.loads(AL.compose_extra(p, w)[1]) == LS.tough_filters(1)
