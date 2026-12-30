# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""作業フォルダの引っ越し（app/relocate.py）: 中身を全部移す・ファイルの中の場所を書き換える・NLM で直された印を消さない・設定を切り替える・
別のドライブはコピーしてから元を消す・だめな引っ越し先は断る"""
import json
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
from automap import config  # noqa: E402


def _light(pack):
    import setup
    m = setup._sep_mod()
    return m.light_dir(pack) / m.LIGHT_FILES[1]['file']


def _work(tmp):
    """作り物の作業フォルダ: 結果のファイル 2 つ（アプリの書いたまま・NLM で直した）・分けた音・音を分ける部品"""
    import server   # noqa: F401  （cli の _state_path・_sha）
    from automap import __main__ as cli
    w = tmp / '作業'
    (w / 'out').mkdir(parents=True)
    (w / 'cache' / '曲' / 'source').mkdir(parents=True)
    (w / 'cache' / '曲' / 'source' / 'a.flac').write_bytes(b'x' * 1000)
    src = str(w / 'cache' / '曲' / 'source' / 'a.flac')
    for name in ('A.intent-s1.nlmf', 'B.intent-s1.nlmf'):
        p = w / 'out' / name
        p.write_text(json.dumps({'format': 'nlmf', 'graph': {'song': {'nativePath': src}}}, ensure_ascii=False), encoding='utf-8')
        if name.startswith('A'):   # アプリの書いたまま＝指紋を記録
            sp = cli._state_path(p)
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(json.dumps({'sha256': cli._sha(p)}), encoding='utf-8')
    (w / 'parts' / 'separate').mkdir(parents=True)
    (w / 'parts' / 'separate' / 'state.json').write_text(json.dumps({'dir': str(w / 'parts' / 'separate')}), encoding='utf-8')
    light = _light(w / 'parts' / 'separate')   # 音の分け方「速い」のモデル（app/seplight.py）はパックの中＝一緒に動く
    light.parent.mkdir(parents=True)
    light.write_bytes(b'm')
    (w / 'cache' / '曲' / 'big.bin').write_bytes(b'\0' * 50000)
    return w, cli


@pytest.fixture
def C(tmp_path, monkeypatch):
    import server
    monkeypatch.setenv('AUTOMAP_SEP_SHARED', str(tmp_path / 'shared'))   # NLM と共通の案内ファイル（テストごと）
    w, cli = _work(tmp_path)
    cfgp = tmp_path / 'config.json'
    config.update({'work_dir': str(w), 'sep_dir': str(w / 'parts' / 'separate'), 'keep': 1}, cfgp)
    ctx = types.SimpleNamespace(CONFIG=cfgp, JOBS={}, cli=cli, OUT=w / 'out', CACHE=w / 'cache')

    def start_job(file, steps, kind='', after=None, **meta):
        ctx.JOBS['x'] = job = dict(meta, id='x', kind=kind, state='running', log='')
        try:
            for _, fn in steps:
                fn(job)
            job['state'] = 'done'
        except Exception as e:   # noqa: BLE001
            job['state'], job['log'] = 'error', job['log'] + str(e)
        finally:
            if after:
                after(job)
        return job
    ctx.start_job = start_job
    import relocate
    return types.SimpleNamespace(ctx=ctx, w=w, cli=cli, R=relocate, tmp=tmp_path, cfgp=cfgp)


def _check_moved(C, new):
    assert _light(new / 'parts' / 'separate').read_bytes() == b'm'
    cli = C.cli
    assert not C.w.exists()
    a, b = new / 'out' / 'A.intent-s1.nlmf', new / 'out' / 'B.intent-s1.nlmf'
    want = str(new / 'cache' / '曲' / 'source' / 'a.flac')
    for p in (a, b):
        assert json.loads(p.read_text(encoding='utf-8'))['graph']['song']['nativePath'] == want
    assert not cli._edited_since_written(a)          # アプリの書いたまま＝書き換えた後も書いたまま
    assert cli._edited_since_written(b)              # 記録が無い（NLM で直された扱い）＝そのまま
    assert json.loads((new / 'parts' / 'separate' / 'state.json').read_text(encoding='utf-8'))['dir'] == str(new / 'parts' / 'separate')
    cfg = config.load(C.cfgp)
    assert cfg['work_dir'] == str(new) and cfg['sep_dir'] == str(new / 'parts' / 'separate') and cfg['keep'] == 1
    assert C.ctx.OUT == new / 'out' and C.ctx.CACHE == new / 'cache'
    assert (new / 'cache' / '曲' / 'big.bin').stat().st_size == 50000


def test_move_same_drive(C):
    new = C.tmp / '新しい場所' / 'ANP'
    pl = C.R.plan(C.ctx, str(new))
    assert not pl['problems'] and pl['same_drive'] and pl['files'] >= 6
    job = C.R.start(C.ctx, {'new_dir': str(new)})
    assert C.ctx.JOBS[job['id']]['state'] == 'done', C.ctx.JOBS[job['id']]['log']
    _check_moved(C, new)


def test_move_other_drive_copies_then_deletes(C, monkeypatch):
    monkeypatch.setattr(C.R, '_same_drive', lambda a, b: False)
    new = C.tmp / 'other' / 'ANP'
    job = C.R.start(C.ctx, {'new_dir': str(new)})
    j = C.ctx.JOBS[job['id']]
    assert j['state'] == 'done' and 'コピーした' in j['log'] and '元の作業フォルダを消した' in j['log'], j['log']
    _check_moved(C, new)


def test_refuse_bad_targets(C):
    (C.tmp / 'full').mkdir()
    (C.tmp / 'full' / 'x.txt').write_text('x')
    for d, word in ((str(C.w / 'out' / 'sub'), '中'), (str(C.tmp / 'full'), '空ではありません'), ('relative', 'ドライブ名'), ('', 'ドライブ名')):
        pl = C.R.plan(C.ctx, d)
        assert any(word in x for x in pl['problems']), (d, pl['problems'])
        with pytest.raises(ValueError):
            C.R.start(C.ctx, {'new_dir': d})
    C.ctx.JOBS['busy'] = {'state': 'running', 'kind': 'generate'}
    assert any('作業中' in x for x in C.R.plan(C.ctx, str(C.tmp / 'n'))['problems'])
    del C.ctx.JOBS['busy']
    config.update({'work_dir': None}, C.cfgp)   # 開発の PC（作業フォルダを決めていない）は引っ越せない
    assert any('開発の PC' in x for x in C.R.plan(C.ctx, str(C.tmp / 'n'))['problems'])


# ---- 音を分ける部品（NLM と共通・2026-12-13）: 鍵を持ったまま動かす・案内ファイルを書き直す ----

def _pack(C):
    """作業フォルダの中の入れ終わったパック（is_pack が見る形）と、それを指す案内ファイル（持ち主は nlm＝書き直しても名前はそのまま）"""
    import setup
    si = setup._sep_mod()
    d = C.w / 'parts' / 'separate'
    (d / 'python').mkdir(parents=True, exist_ok=True)
    (d / 'python' / 'python.exe').write_bytes(b'')
    (d / 'hf' / 'hub').mkdir(parents=True, exist_ok=True)
    (d / 'hf' / 'hub' / 'w.bin').write_bytes(b'w' * 100)
    si._write_json(d / 'installed.json', {'format': si.PACK_FORMAT, 'lock': si.LOCK_ID, 'variant': 'cpu'})
    si.write_pointer(setup.shared_dir(), d, 'nlm', 'cpu')
    return si, setup


@pytest.mark.parametrize('same', [True, False])
def test_move_with_pack_lock_and_pointer(C, monkeypatch, same):
    """作業フォルダの中のパック: 鍵（use.lock）を持ったまま動かし（Windows は開いた use.lock の親の名前の変更・消去を断る＝中身を 1 つずつ）、
    案内ファイルが古い置き場を指していれば新しい置き場で書き直す（持ち主の名前・種類はそのまま）。use.lock は移さない・残さない"""
    si, setup = _pack(C)
    seen = {}
    real = C.R._fix_pointer

    def spy(job, before, old, new):   # 書き直す時に鍵を持っている（ほかのアプリは古い置き場を使えない）
        seen['holder'] = si.lock_holder(old / 'parts' / 'separate')
        return real(job, before, old, new)
    monkeypatch.setattr(C.R, '_fix_pointer', spy)
    if not same:
        monkeypatch.setattr(C.R, '_same_drive', lambda a, b: False)
    new = C.tmp / 'new' / 'ANP'
    job = C.R.start(C.ctx, {'new_dir': str(new)})
    j = C.ctx.JOBS[job['id']]
    assert j['state'] == 'done', j['log']
    _check_moved(C, new)
    nd = new / 'parts' / 'separate'
    assert seen['holder'] and seen['holder']['app'] == 'anp'
    p = si.read_pointer(setup.shared_dir())
    assert p and setup.same_dir(p['dir'], nd) and (p['app'], p['variant']) == ('nlm', 'cpu')
    assert si.is_pack(str(nd)) and not (nd / 'use.lock').exists() and (nd / 'hf' / 'hub' / 'w.bin').stat().st_size == 100
    assert si.lock_holder(nd) is None


def test_move_refused_while_other_app_uses_pack(C, pack_holder):
    """ほかのアプリ（NLM）が作業フォルダの中のパックを使っている間は引っ越さない（どのアプリが何をしているか）"""
    _pack(C)
    pr = pack_holder(C.w / 'parts' / 'separate', 'separate', 'nlm')
    new = C.tmp / 'new2'
    pl = C.R.plan(C.ctx, str(new))
    assert any('NLM（Non-Linear Mapper）が音を分ける部品を使っています（曲を分ける作業）' in x for x in pl['problems']), pl['problems']
    with pytest.raises(ValueError):
        C.R.start(C.ctx, {'new_dir': str(new)})
    pack_holder.stop(pr)
    assert not C.R.plan(C.ctx, str(new))['problems']
