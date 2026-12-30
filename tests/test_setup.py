# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""準備と設定（app/setup.py・automap/config.py）: 設定の置き場所・起動のたびの確かめ・作業の場所・音を分ける部品（入れる作業・続きから）"""
import json
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
from automap import config  # noqa: E402


def test_config_path_and_update(monkeypatch, tmp_path):
    p = tmp_path / 'c.json'
    monkeypatch.setenv('AUTOMAP_CONFIG', str(p))
    assert config.path() == p and config.load() == {}
    p.write_bytes(b'{\r\n "nlm_exe": "x",\r\n "keep": [1]\r\n}\r\n')
    cfg = config.update({'work_dir': str(tmp_path / 'w'), 'nlm_exe': None})
    raw = p.read_bytes().decode('utf-8')
    assert cfg == {'keep': [1], 'work_dir': str(tmp_path / 'w')} and json.loads(raw) == cfg
    assert raw.count('\r\n') == raw.count('\n') and not list(tmp_path.glob('*.tmp'))   # 行の終わりはそのまま・一時ファイルは残さない
    assert config.out_dir() == tmp_path / 'w' / 'out' and config.cache_dir() == tmp_path / 'w' / 'cache'
    assert config.out_dir({}) == ROOT / 'out'   # 作業の場所が無い＝リポジトリの out/（開発の PC）
    p.write_text('{', encoding='utf-8')
    with pytest.raises(ValueError, match='読めない'):
        config.update({'a': 1})
    monkeypatch.delenv('AUTOMAP_CONFIG')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'lad'))
    monkeypatch.setattr(config, 'DEV', tmp_path / 'none.json')
    assert config.path() == tmp_path / 'lad' / 'AutoNotePlotter' / 'config.json'   # 配布物＝使う人ごとの場所


def _flaky(monkeypatch, target, name, fails, exc):
    """target.name を、初めの fails 回だけ exc を投げる物に替える → 呼ばれた回数の入れ物"""
    real, n = getattr(target, name), {'calls': 0}

    def f(*a, **k):
        n['calls'] += 1
        if n['calls'] <= fails:
            raise exc
        return real(*a, **k)
    monkeypatch.setattr(target, name, f)
    return n


def test_config_load_waits_while_replaced(monkeypatch, tmp_path):
    """在るのに開けない（Windows で別のスレッド・プロセスが置き換えている最中＝PermissionError）時は読み直す・本当に無い時はすぐ空・
    壊れた設定は数回読んで空（update は書かない）。2026-12-06 の通しの確かめで、画面の覚えを書いている最中にリプレイを開くと
    設定が空に見え、PC の本物のリプレイの置き場を探して「リプレイが見つかりません」になった"""
    p = tmp_path / 'c.json'
    p.write_text('{"bl_replays": "x", "keep": 1}\n', encoding='utf-8')
    n = _flaky(monkeypatch, type(p), 'read_bytes', 3, PermissionError(13, 'Permission denied'))
    assert config.load(p) == {'bl_replays': 'x', 'keep': 1} and n['calls'] == 4
    monkeypatch.undo()
    n = _flaky(monkeypatch, type(p), 'read_bytes', 0, None)
    assert config.load(tmp_path / 'none.json') == {} and n['calls'] == 1   # 本当に無い＝待たない
    p.write_text('{"keep": ', encoding='utf-8')
    n['calls'] = 0
    assert config.load(p) == {} and n['calls'] == config.BAD_JSON_TRIES
    with pytest.raises(ValueError, match='読めない'):
        config.update({'a': 1}, p)
    assert p.read_text(encoding='utf-8') == '{"keep": '
    monkeypatch.undo()
    monkeypatch.setattr(config, 'READ_WAIT', 0.05)   # 開けないままなら諦める（空）
    _flaky(monkeypatch, type(p), 'read_bytes', 10 ** 9, PermissionError(13, 'Permission denied'))
    assert config.load(p) == {}


def test_config_update_retries_replace_and_cleans_tmp(monkeypatch, tmp_path):
    """置き換えを断られた（読んでいる最中の相手がいる＝PermissionError）時はやり直す・諦めた時も一時ファイルを残さない"""
    p = tmp_path / 'c.json'
    p.write_bytes(b'{\r\n "keep": 1\r\n}\r\n')
    n = _flaky(monkeypatch, config.os, 'replace', 2, PermissionError(5, 'Access is denied'))
    assert config.update({'a': 1}, p) == {'keep': 1, 'a': 1} and n['calls'] == 3
    raw = p.read_bytes().decode('utf-8')
    assert json.loads(raw) == {'keep': 1, 'a': 1} and raw.count('\r\n') == raw.count('\n') and not list(tmp_path.glob('*.tmp'))
    monkeypatch.undo()
    monkeypatch.setattr(config, 'REPLACE_WAIT', 0.05)
    _flaky(monkeypatch, config.os, 'replace', 10 ** 9, PermissionError(5, 'Access is denied'))
    with pytest.raises(PermissionError):
        config.update({'b': 2}, p)
    assert json.loads(p.read_text(encoding='utf-8')) == {'keep': 1, 'a': 1} and not list(tmp_path.glob('*.tmp'))


def test_config_update_with_function(tmp_path):
    """読んだ設定から変更を決める形（ui_prefs に足す等）＝読んだ物はファイルの中身"""
    p = tmp_path / 'c.json'
    p.write_text('{"ui_prefs": {"automap-a": 1}, "keep": true}\n', encoding='utf-8')
    got = config.update(lambda cfg: {'ui_prefs': {**cfg['ui_prefs'], 'automap-b': 2}, 'keep': None}, p)
    assert got == {'ui_prefs': {'automap-a': 1, 'automap-b': 2}} and config.load(p) == got


def test_config_read_and_write_at_once(monkeypatch, tmp_path):
    """読み書きを重ねても、load は中身のある設定を返し・同時の update で項目が消えず・設定が壊れない（スレッドで重ねる。
    待ちの長さは CPU が混んでいても足りるように長くする＝答えは時間に頼らない）。直す前のコードはこの形で毎回落ちた
    （update の PermissionError・load の空・同じ一時ファイルの名前に 2 つが書いて設定が壊れた）"""
    import threading
    monkeypatch.setattr(config, 'READ_WAIT', 60.0)
    monkeypatch.setattr(config, 'REPLACE_WAIT', 60.0)
    p = tmp_path / 'c.json'
    p.write_text(json.dumps({'bl_replays': 'x', 'ui_prefs': {}}), encoding='utf-8')
    done, bad, errs = threading.Event(), [], []
    N, W = 20, 3

    def read():
        while not done.is_set():
            c = config.load(p)
            if c.get('bl_replays') != 'x':
                bad.append(c)
            time.sleep(0.001)   # 続けて読み続けると、書く側が置き換えの順番を待つだけで遅くなる（答えは変わらない）

    def write(i):
        try:
            for j in range(N):
                config.update({f'k{i}': j}, p)
                config.update(lambda cfg: {'ui_prefs': {**cfg['ui_prefs'], f'automap-{i}': j}}, p)
        except Exception as e:   # noqa: BLE001
            errs.append(repr(e))

    rs = [threading.Thread(target=read) for _ in range(2)]
    ws = [threading.Thread(target=write, args=(i,)) for i in range(W)]
    for t in rs + ws:
        t.start()
    for t in ws:
        t.join()
    done.set()
    for t in rs:
        t.join()
    assert not errs and not bad[:3]
    got = json.loads(p.read_text(encoding='utf-8'))
    assert got == {'bl_replays': 'x', 'ui_prefs': {f'automap-{i}': N - 1 for i in range(W)}, **{f'k{i}': N - 1 for i in range(W)}}
    assert not list(tmp_path.glob('*.tmp'))


class FakeSep:
    """tools/sep_install.py の代わり（check・set_ng・plan・python_exe・run_env）。NLM と共通の約束の関数（案内ファイル・鍵）は本物を使う"""
    SHARED = ('shared_dir', 'read_pointer', 'write_pointer', 'drop_pointer', 'is_pack', 'pack_info', 'local_abs', 'same_dir', 'PackLock',
              'lock_holder', 'install_holder', 'hold', '_pointer_raw', 'SepInstallError', 'remove', 'msg_data', 'TEXT', 'Msg')

    def __getattr__(self, name):
        if name in FakeSep.SHARED:
            import sep_install
            return getattr(sep_install, name)
        raise AttributeError(name)

    def __init__(self):
        self.done = set()
        self.ngs = []      # check・set_ng に渡された NG（設定の update_ng）
        self.bad = []      # set_ng の答え（確かめた組の中の NG）

    def check(self, d, ng=None):
        self.ngs.append(ng)
        if d in self.done:
            return {'ok': True, 'missing': [], 'variant': 'cpu', 'python': str(Path(d) / 'python' / 'python.exe'), 'resume': None,
                    'stage': 'none'}
        return {'ok': False, 'missing': ['torch がまだ'], 'variant': None, 'resume': {'stage': 'torch', 'done': 5, 'total': 10},
                'stage': 'required'}

    def set_ng(self, variant=None, ng=None):
        self.ngs.append(ng)
        return list(self.bad)

    def plan(self, d, variant=None, runtime=None):
        return {'dir': d, 'variant': variant or 'cpu', 'items': []}

    def python_exe(self, d):
        return str(Path(d) / 'python' / 'python.exe')

    def _popen(self, cmd, **kw):   # 本物はアプリが止まったら一緒に止まる Windows のジョブに入れる
        import subprocess
        return subprocess.Popen(cmd, **kw)

    def run_env(self, d, base=None):
        return dict(base or {}, HF_HOME=str(Path(d) / 'hf'), HF_HUB_OFFLINE='1')


@pytest.fixture
def S(monkeypatch, tmp_path):
    import server
    import setup
    fake = FakeSep()
    monkeypatch.setattr(setup, '_sep_mod', lambda: fake)
    monkeypatch.setattr(setup, 'library_state', lambda: {'ok': True, 'path': 'x', 'dist': True})
    monkeypatch.setattr(setup, 'box_state', lambda: {'ok': True, 'path': 'x', 'bundled': True, 'dist': True})   # tests/test_box_dist.py が本物を見る
    rat = {'ok': True, 'path': 'nlm-rating.exe', 'version': '0.2.0', 'bundled': True}
    monkeypatch.setattr(setup, 'rating_state', lambda: dict(rat))
    monkeypatch.setattr(setup, 'DEV_SEP', tmp_path / 'no-venv-sep' / 'python.exe')
    monkeypatch.setattr(config, 'distributed', lambda: True)
    monkeypatch.delenv('NLM_EXE', raising=False)
    monkeypatch.setenv('AUTOMAP_SEP_SHARED', str(tmp_path / 'shared'))   # NLM と共通の案内ファイル（テストごと）
    ctx = types.SimpleNamespace(CONFIG=tmp_path / 'config.json', JOBS=server.JOBS, start_job=server.start_job,
                                OUT=tmp_path / 'out0', CACHE=tmp_path / 'cache0')
    return types.SimpleNamespace(setup=setup, fake=fake, ctx=ctx, tmp=tmp_path, server=server)


def test_status_first_run_and_settings(S):
    """配布物の初回: 作業の場所・音を分ける部品が無い＝設定画面を出す。作業の場所を決めると out/・cache/ を作り、作り直しもそこへ"""
    st = S.setup.status(S.ctx)
    assert st['need_setup'] and not st['ready'] and not st['work']['ok'] and not st['sep']['ok'] and st['library']['ok']
    assert st['default_sep'].endswith(str(Path('AutoNotePlotter') / 'parts' / 'separate'))
    w = S.tmp / 'ワーク'
    st = S.setup.set_settings(S.ctx, {'work_dir': str(w)})
    assert st['work']['ok'] and (w / 'out').is_dir() and (w / 'cache').is_dir()
    assert S.ctx.OUT == w / 'out' and S.ctx.CACHE == w / 'cache'
    assert st['default_sep'] == str(w / 'parts' / 'separate')
    for bad in ('', 'relative/dir'):
        with pytest.raises(ValueError):
            S.setup.set_settings(S.ctx, {'work_dir': bad})
    with pytest.raises(ValueError, match='NLM'):
        S.setup.set_settings(S.ctx, {'nlm_exe': str(S.tmp / 'no.exe')})
    exe = S.tmp / 'NLM.exe'
    exe.write_bytes(b'')
    assert S.setup.set_settings(S.ctx, {'nlm_exe': str(exe)})['nlm']['ok']
    assert S.setup.set_settings(S.ctx, {'nlm_exe': ''})['nlm']['path'] is None   # 空＝外す
    for key in ('nlm_exe', 'nlm_rating_exe'):   # ネットワークの場所の exe は、ファイルに触る前に断る（F12）
        for unc in ('\\\\attacker.invalid\\s\\x.exe', '//attacker.invalid/s/x.exe'):
            with pytest.raises(ValueError, match='この PC のドライブ'):
                S.setup.set_settings(S.ctx, {key: unc})


def test_sep_pending_resume_and_runner(S):
    """入れている途中で止まった＝続きから（pending）・揃えば sep_runner がパックの python と環境変数を返す"""
    S.setup.set_settings(S.ctx, {'work_dir': str(S.tmp / 'w')})
    with pytest.raises(RuntimeError, match='準備と設定'):
        S.setup.sep_runner(S.ctx)
    d = str(S.tmp / 'w' / 'parts' / 'separate')
    config.update({'sep_pending': {'dir': d, 'variant': 'cpu'}}, S.ctx.CONFIG)
    st = S.setup.status(S.ctx)['sep']
    assert not st['ok'] and st['pending']['dir'] == d and st['resume']['stage'] == 'torch'
    S.fake.done.add(d)
    _mark(d)
    config.update({'sep_dir': d, 'sep_variant': 'cpu', 'sep_pending': None}, S.ctx.CONFIG)
    st = S.setup.status(S.ctx)
    assert st['ready'] and st['need_setup']        # 揃ったが初回の設定画面はまだ終えていない
    py, env, variant = S.setup.sep_runner(S.ctx)
    assert py == Path(d) / 'python' / 'python.exe' and env['HF_HUB_OFFLINE'] == '1' and variant == 'cpu'
    assert S.setup.routes(S.ctx)[1]['/api/setup/done']({})['need_setup'] is False
    S.fake.done.clear()   # 次に開いた時に部品が消えていた＝また設定画面（入れ直しの案内）
    st = S.setup.status(S.ctx)
    assert st['need_setup'] and not st['sep']['ok'] and st['sep']['missing']
    S.fake.done.add(d)
    S.setup.box_state = lambda: {'ok': False, 'path': 'x', 'why': '手本の箱の表が無い（x）'}   # 手本の箱の表も必須（2026-11-28・作り直しが止まる）
    st = S.setup.status(S.ctx)
    assert not st['ready'] and st['need_setup'] and st['sep']['ok'] and not st['box']['ok']
    S.setup.box_state = lambda: {'ok': True, 'path': 'x', 'bundled': True, 'dist': True}
    S.setup.rating_state = lambda: {'ok': False, 'path': None, 'why': '無い'}   # ★を測る部品も必須（2026-11-03 利用者）
    st = S.setup.status(S.ctx)
    assert not st['ready'] and st['need_setup'] and st['sep']['ok']


def test_ng_passed_to_check_and_install_refused(S):
    """設定に控えた使ってはいけない版（app/update.py の update_ng）を部品の確かめに渡す。確かめた組そのものが NG ならインストールを断る"""
    import update
    assert S.setup.NG_KEY == update.NG_KEY
    S.setup.set_settings(S.ctx, {'work_dir': str(S.tmp / 'w')})
    d = str(S.tmp / 'w' / 'parts' / 'separate')
    ng = {'app': [], 'parts': {'torch': ['2.11.0']}, 'why': '音がずれる', 'at': '2026-11-03T09:00:00'}
    _mark(d)
    config.update({'sep_dir': d, 'sep_variant': 'cpu', 'update_ng': ng}, S.ctx.CONFIG)
    st = S.setup.status(S.ctx)
    assert S.fake.ngs[-1] == ng and st['ng'] == {'why': '音がずれる', 'at': '2026-11-03T09:00:00'}
    plan = S.setup.routes(S.ctx)[0]['/api/setup/plan']({'dir': d, 'variant': 'cpu'})
    assert plan['ng_set'] == []
    S.fake.bad = [{'key': 'torch-cpu', 'name': 'torch', 'version': '2.11.0+cpu'}]
    assert S.setup.routes(S.ctx)[0]['/api/setup/plan']({'dir': d, 'variant': 'cpu'})['ng_set'] == S.fake.bad
    with pytest.raises(ValueError, match='アプリを新しい版に更新'):
        S.setup.start_install(S.ctx, {'dir': d, 'variant': 'cpu'})
    assert 'sep_pending' not in config.load(S.ctx.CONFIG)   # 断った時は何も書かない
    config.update({'update_ng': None}, S.ctx.CONFIG)
    assert S.setup.status(S.ctx)['ng'] is None and S.fake.ngs[-1] is None


def _mark(d):
    """設定の sep_dir に入れた印（中身は作り物の check が決める）＝その置き場を使う（app/setup.py の使う順の 1 番）"""
    Path(d).mkdir(parents=True, exist_ok=True)
    (Path(d) / 'installed.json').write_text('{}', encoding='utf-8')


def _real_pack(si, d, variant='cpu'):
    """本物の tools/sep_install.py が「揃っている」と見るパックの作り物（中身は空のファイル）"""
    site = si._site(d)
    (d / 'python').mkdir(parents=True)
    (d / 'python' / 'python.exe').write_bytes(b'')
    for f in [si.FILES[f'torch-{variant}'], *si._lib_files()]:
        name = 'torch' if f['name'] == 'torch' else si._norm(f['name'])
        di = site / f'{name}-{f["version"]}.dist-info'
        di.mkdir(parents=True)
        (di / 'RECORD').write_text(f'{di.name}/RECORD,,\n')
    for k in si.KEY_FILES:
        (site / k).parent.mkdir(parents=True, exist_ok=True)
        (site / k).write_bytes(b'x')
    snap = si._snapshot(d)
    snap.mkdir(parents=True)
    for w in si.WEIGHTS:
        (snap / w['file']).write_bytes(b'w' * w['size'])
    (snap.parent.parent / 'refs').mkdir()
    (snap.parent.parent / 'refs' / 'main').write_text(si.HF_REV)
    si._write_json(d / 'installed.json', {'format': si.PACK_FORMAT, 'lock': si.LOCK_ID, 'variant': variant, 'python': '3.14.10',
                                          'installed_at': '2026-11-03T00:00:00', 'verify': {'warnings': []}})


def test_status_with_real_check_and_ng(S, monkeypatch):
    """本物の sep_install.check で: 控えた NG が入っている部品に当たれば止める（確かめた組そのもの＝アプリの更新が要る）・
    違う版でも最低の版以上で NG でなければ揃っている扱い（おすすめ）"""
    import sep_install as si
    monkeypatch.setattr(S.setup, '_sep_mod', lambda: si)
    monkeypatch.setattr(si, 'WEIGHTS', [{'file': 'htdemucs_ft.yaml', 'url': 'http://x/y', 'size': 5, 'sha256': '0' * 64}])
    S.setup.set_settings(S.ctx, {'work_dir': str(S.tmp / 'w')})
    d = S.tmp / 'w' / 'parts' / 'separate'
    _real_pack(si, d)
    config.update({'sep_dir': str(d), 'sep_variant': 'cpu', 'setup_done': True}, S.ctx.CONFIG)
    st = S.setup.status(S.ctx)
    assert st['ready'] and not st['need_setup'] and st['sep']['stage'] == 'none'
    f = si.FILES['lib-einops']
    monkeypatch.setattr(si, 'FILES', dict(si.FILES, **{'lib-einops': dict(f, version='0.8.3', file=f['file'].replace('0.8.2', '0.8.3'))}))
    st = S.setup.status(S.ctx)
    assert st['ready'] and not st['need_setup'] and st['sep']['stage'] == 'recommended' and st['sep']['update_bytes'] > 0
    config.update({'update_ng': {'app': [], 'parts': {'numpy': ['2.5.4']}, 'why': '試し'}}, S.ctx.CONFIG)
    st = S.setup.status(S.ctx)
    assert not st['ready'] and st['need_setup'] and st['sep']['stage'] == 'required' and st['sep']['app_update']
    with pytest.raises(RuntimeError, match='アプリを更新'):   # 取り込みも止まる
        S.setup.sep_runner(S.ctx)
    with pytest.raises(ValueError, match='numpy 2.5.4'):
        S.setup.start_install(S.ctx, {'dir': str(d), 'variant': 'cpu'})


def test_dev_pc_uses_venv_sep(S, monkeypatch):
    """開発の PC（配布物でない・.venv-sep がある・設定が無い）は何も聞かずにそのまま"""
    monkeypatch.setattr(config, 'distributed', lambda: False)
    dev = S.tmp / 'venv-sep' / 'Scripts' / 'python.exe'
    dev.parent.mkdir(parents=True)
    dev.write_bytes(b'')
    monkeypatch.setattr(S.setup, 'DEV_SEP', dev)
    st = S.setup.status(S.ctx)
    assert st['ready'] and not st['need_setup'] and st['sep']['kind'] == 'dev' and st['work'].get('dev')
    assert S.setup.sep_runner(S.ctx) == (dev, None, 'dev')


FAKE_INSTALL = r'''
import json, sys, time
for i in range(3):
    print(json.dumps({'stage': 'torch', 'label': 'PyTorch を取る', 'done': i, 'total': 2, 'msg': f'{i}/2'}), flush=True)
    time.sleep(0.05)
if sys.argv[1] == 'fail':
    print(json.dumps({'error': 'ネットにつながらない'}), flush=True)
    sys.exit(1)
print(json.dumps({'stage': 'done'}), flush=True)
'''


def _wait(job):
    t0 = time.time()
    while job['state'] == 'running' or job.get('finishing'):
        assert time.time() - t0 < 30
        time.sleep(0.05)
    return job


def test_install_job(S, monkeypatch):
    """入れる作業: 進み具合（progress）を作業に出し、終われば設定に sep_dir・失敗なら続きから（sep_pending が残る）"""
    script = S.tmp / 'fake_install.py'
    script.write_text(FAKE_INSTALL, encoding='utf-8')
    S.setup.set_settings(S.ctx, {'work_dir': str(S.tmp / 'w')})
    d = S.tmp / 'w' / 'parts' / 'separate'
    monkeypatch.setattr(S.setup, 'install_cmd', lambda d, v: [sys.executable, script, 'fail'])
    job = _wait(S.ctx.JOBS[S.setup.start_install(S.ctx, {'dir': str(d), 'variant': 'cpu'})['id']])
    assert job['state'] == 'error' and 'ネットにつながらない' in job['log'] and job['progress']['stage'] == 'torch'
    cfg = config.load(S.ctx.CONFIG)
    assert cfg['sep_pending'] == {'dir': str(d), 'variant': 'cpu'} and 'sep_dir' not in cfg
    monkeypatch.setattr(S.setup, 'install_cmd', lambda d, v: [sys.executable, script, 'ok'])
    job = _wait(S.ctx.JOBS[S.setup.start_install(S.ctx, {'dir': str(d), 'variant': 'cpu'})['id']])
    assert job['state'] == 'done' and job['kind'] == 'setup' and 'PyTorch を取る: 2/2' in job['log']
    cfg = config.load(S.ctx.CONFIG)
    assert cfg['sep_dir'] == str(d) and cfg['sep_variant'] == 'cpu' and 'sep_pending' not in cfg
    with pytest.raises(ValueError, match='ドライブ名'):
        S.setup.start_install(S.ctx, {'dir': 'parts', 'variant': 'cpu'})


# ---- NLM と共通の部品（案内ファイル・鍵・2026-12-13・tools/sep_install.py の「両アプリ共通の約束」） ----

@pytest.fixture
def R(S, monkeypatch):
    """本物の tools/sep_install.py（check・案内ファイル・鍵・消す）で。重みの一覧は小さく。案内ファイルはテストごとの S.tmp/shared"""
    import sep_install as si
    monkeypatch.setattr(S.setup, '_sep_mod', lambda: si)
    monkeypatch.setattr(si, 'WEIGHTS', [{'file': 'htdemucs_ft.yaml', 'url': 'http://x/y', 'size': 5, 'sha256': '0' * 64}])
    S.setup._PTR_TRIED.clear()
    S.setup.set_settings(S.ctx, {'work_dir': str(S.tmp / 'w')})
    S.si, S.sd = si, S.tmp / 'shared'
    yield S
    S.setup._PTR_TRIED.clear()


def _ptr(sd):
    p = Path(sd) / 'pack.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None


def _nc(p):
    import os
    return os.path.normcase(os.path.normpath(str(p)))


def test_shared_pick_order(R, monkeypatch):
    """使う順: 自分の sep_dir に入れた・入れかけの物 → 自分の入れかけ（sep_pending）→ 開発の PC の .venv-sep → 案内ファイルの先のパック →
    無し。案内のパックは入れずに使い（設定の sep_dir は書かない）、check が通らなくてもそのパックで更新を勧める（2 つ目を入れない）"""
    S, si = R, R.si
    st = S.setup.status(S.ctx)
    assert st['sep']['kind'] is None and st['sep']['shared'] is None and not st['sep']['ok']
    nlm = S.tmp / 'NLM' / 'plugins' / 'separator'
    _real_pack(si, nlm)
    si.write_pointer(S.sd, nlm, 'nlm', 'cpu')
    st = S.setup.status(S.ctx)
    sep = st['sep']
    assert (sep['kind'], sep['ok'], _nc(sep['dir']), sep['shared'], sep['busy']) == ('pack', True, _nc(nlm), {'app': 'nlm', 'via': 'pointer'}, {'other': None})
    assert st['ready'] and 'sep_dir' not in config.load(S.ctx.CONFIG)          # 案内のパックを使う時は設定に書かない
    py, env, variant = S.setup.sep_runner(S.ctx)
    assert _nc(py) == _nc(nlm / 'python' / 'python.exe') and variant == 'cpu' and _nc(env['HF_HOME']) == _nc(nlm / 'hf')
    assert _nc(S.setup.sep_target(S.ctx)[3]) == _nc(nlm)
    # check が通らなくても案内のパックを使う（そこで更新を勧める）
    f = si.FILES['lib-einops']
    monkeypatch.setattr(si, 'FILES', dict(si.FILES, **{'lib-einops': dict(f, version='0.8.3', file=f['file'].replace('0.8.2', '0.8.3'))}))
    sep = S.setup.status(S.ctx)['sep']
    assert sep['ok'] and sep['stage'] == 'recommended' and _nc(sep['dir']) == _nc(nlm)
    (si._site(nlm) / 'demucs' / 'api.py').unlink()
    sep = S.setup.status(S.ctx)['sep']
    assert not sep['ok'] and sep['stage'] == 'required' and sep['kind'] == 'pack' and _nc(sep['dir']) == _nc(nlm)
    (si._site(nlm) / 'demucs' / 'api.py').write_bytes(b'x')
    # 開発の PC の .venv-sep は案内より先（配布物とそのふりは見ない）
    dev = S.tmp / 'venv-sep' / 'Scripts' / 'python.exe'
    dev.parent.mkdir(parents=True)
    dev.write_bytes(b'')
    monkeypatch.setattr(S.setup, 'DEV_SEP', dev)
    monkeypatch.setattr(config, 'distributed', lambda: False)
    assert S.setup.status(S.ctx)['sep']['kind'] == 'dev'
    monkeypatch.setattr(config, 'distributed', lambda: True)
    # 自分の入れかけは案内より先
    half = str(S.tmp / 'w' / 'parts' / 'separate')
    config.update({'sep_pending': {'dir': half, 'variant': 'cpu'}}, S.ctx.CONFIG)
    sep = S.setup.status(S.ctx)['sep']
    assert sep['kind'] is None and sep['pending']['dir'] == half and sep['shared'] is None
    config.update({'sep_pending': None}, S.ctx.CONFIG)
    # 自分の sep_dir に入れた物は一番先（案内がほかを指していても）
    own = S.tmp / 'w' / 'parts' / 'separate'
    _real_pack(si, own)
    config.update({'sep_dir': str(own), 'sep_variant': 'cpu'}, S.ctx.CONFIG)
    sep = S.setup.status(S.ctx)['sep']
    assert _nc(sep['dir']) == _nc(own) and sep['shared'] is None and not sep['pointer_here']
    assert _nc(_ptr(S.sd)['dir']) == _nc(nlm)                                   # 有効な案内（NLM の物）は上書きしない
    # 自分の sep_dir が空になった（NLM から消された等）→ 案内のパックへ・入れる先の既定は前の置き場
    import shutil
    shutil.rmtree(own)
    st = S.setup.status(S.ctx)
    assert _nc(st['sep']['dir']) == _nc(nlm) and st['sep']['shared']['app'] == 'nlm'
    si.drop_pointer(S.sd, nlm)
    st = S.setup.status(S.ctx)
    assert st['sep']['kind'] is None and st['default_sep'] == str(own)


def test_shared_untrusted(R, monkeypatch):
    """案内ファイルはファイル由来＝信用しない（read_pointer を通す）: 壊れた・大きすぎる・UNC・デバイスパス・相対・入れかけのパックは使わない。
    UNC には触らない（字面で断る）"""
    S, si = R, R.si
    good = S.tmp / 'good'
    _real_pack(si, good)
    half = S.tmp / 'half'
    half.mkdir()
    (half / 'state.json').write_text('{"variant": "cpu"}', encoding='utf-8')
    touched = []
    real = si.is_pack
    monkeypatch.setattr(si, 'is_pack', lambda d: touched.append(str(d)) or real(d))
    S.sd.mkdir(parents=True, exist_ok=True)
    for name, data in {'壊れた': b'{"format": 1, "dir"', '大きすぎる': json.dumps({'format': 1, 'dir': str(good), 'app': 'nlm', 'x': 'y' * 20000}).encode(),
                       'UNC': json.dumps({'format': 1, 'dir': r'\\anp-test-host\share\pack', 'app': 'nlm'}).encode(),
                       'デバイスパス': json.dumps({'format': 1, 'dir': '\\\\?\\' + str(good), 'app': 'nlm'}).encode(),
                       '相対': json.dumps({'format': 1, 'dir': 'good', 'app': 'nlm'}).encode(),
                       '入れかけ': json.dumps({'format': 1, 'dir': str(half), 'app': 'nlm'}).encode()}.items():
        (S.sd / 'pack.json').write_bytes(data)
        sep = S.setup.status(S.ctx)['sep']
        assert sep['kind'] is None and sep['shared'] is None, name
    assert not [x for x in touched if x.startswith('\\\\')]
    (S.sd / 'pack.json').write_bytes(json.dumps({'format': 1, 'dir': str(good), 'app': '<img src=x>'}).encode())
    assert S.setup.status(S.ctx)['sep']['kind'] is None                         # 変なアプリの名前の案内も使わない
    (S.sd / 'pack.json').write_bytes(json.dumps({'format': 1, 'dir': str(good), 'app': 'zzz-app'}).encode())
    assert S.setup.status(S.ctx)['sep']['shared'] == {'app': 'other', 'via': 'pointer'}   # 知らないアプリは other


def _install(S, monkeypatch, d, ok=True, variant='cpu'):
    script = S.tmp / 'fake_install.py'
    script.write_text(FAKE_INSTALL, encoding='utf-8')
    monkeypatch.setattr(S.setup, 'install_cmd', lambda dd, v: [sys.executable, script, 'ok' if ok else 'fail'])
    return _wait(S.ctx.JOBS[S.setup.start_install(S.ctx, {'dir': str(d), 'variant': variant})['id']])


def test_pointer_written_and_kept(R, monkeypatch):
    """案内ファイルを書く: 入れ終わった時（無い・古い・ここを指す時だけ＝ほかのパックを指す案内は上書きしない・app は anp）・
    起動ごとに 1 回、自分の sep_dir にパックがあり有効な案内が無ければ（前の版の ANP で入れた人）"""
    S, si = R, R.si
    own = S.tmp / 'w' / 'parts' / 'separate'
    _real_pack(si, own)
    assert _install(S, monkeypatch, own)['state'] == 'done'
    p = _ptr(S.sd)
    assert (_nc(p['dir']), p['app'], p['variant']) == (_nc(own), 'anp', 'cpu') and config.load(S.ctx.CONFIG)['sep_dir'] == str(own)
    assert S.setup.status(S.ctx)['sep']['pointer_here']                        # NLM も使うかもしれない
    nlm = S.tmp / 'nlm'
    _real_pack(si, nlm)
    si.write_pointer(S.sd, nlm, 'nlm', 'cpu')
    assert _install(S, monkeypatch, own)['state'] == 'done'                    # 自分の置き場の更新
    assert _nc(_ptr(S.sd)['dir']) == _nc(nlm) and _ptr(S.sd)['app'] == 'nlm'    # ほかのパックを指す案内は上書きしない
    import shutil
    shutil.rmtree(nlm)                                                          # 古い案内（指す先にパックが無い）
    assert _install(S, monkeypatch, own)['state'] == 'done'
    assert _nc(_ptr(S.sd)['dir']) == _nc(own) and _ptr(S.sd)['app'] == 'anp'
    # 起動ごとに 1 回（前の版で入れた人＝案内が無い）
    (S.sd / 'pack.json').unlink()
    S.setup._PTR_TRIED.clear()
    S.setup.status(S.ctx)
    assert _ptr(S.sd)['app'] == 'anp'
    (S.sd / 'pack.json').unlink()
    S.setup.status(S.ctx)
    assert _ptr(S.sd) is None                                                   # 同じ起動の 2 回目は書かない


def test_install_into_shared_pack(R, monkeypatch):
    """案内の先のパック（NLM の物）を更新・入れ替える: 設定の sep_dir は書かない・sep_pending を消す・案内は持ち主の名前のまま書き直す。
    別の場所（2 つ目）は断る。途中で止まったら続きも同じパック（持ち主の名前を sep_pending に控える）"""
    S, si = R, R.si
    nlm = S.tmp / 'NLM' / 'plugins' / 'separator'
    _real_pack(si, nlm)
    si.write_pointer(S.sd, nlm, 'nlm', 'cpu')
    with pytest.raises(ValueError, match='2 つ目はインストールしません'):
        S.setup.start_install(S.ctx, {'dir': str(S.tmp / 'w' / 'parts' / 'separate'), 'variant': 'cpu'})
    job = _install(S, monkeypatch, nlm, ok=False)
    assert job['state'] == 'error'
    pend = config.load(S.ctx.CONFIG)['sep_pending']
    assert pend['shared'] == 'nlm' and _nc(pend['dir']) == _nc(nlm)
    sep = S.setup.status(S.ctx)['sep']
    assert sep['shared'] == {'app': 'nlm', 'via': 'pointer'} and _nc(sep['dir']) == _nc(nlm)
    (S.sd / 'pack.json').unlink()                                               # 入れている間に案内が消えた（途中で印が消えた等）
    assert _install(S, monkeypatch, nlm)['state'] == 'done'
    cfg = config.load(S.ctx.CONFIG)
    assert 'sep_dir' not in cfg and cfg.get('sep_pending') is None
    assert (_nc(_ptr(S.sd)['dir']), _ptr(S.sd)['app']) == (_nc(nlm), 'nlm')    # 持ち主の名前で書き戻す
    assert S.setup.status(S.ctx)['sep']['shared'] == {'app': 'nlm', 'via': 'pointer'}


def test_remove_own_and_shared(R, monkeypatch):
    """消す口: 自分の sep_dir のパック＝消して設定から外し、案内がそこを指していれば消す。案内の先の NLM のパック＝消して案内を消す
    （設定はそのまま）。無い・開発の環境・部品に触る作業の途中は断る"""
    S, si = R, R.si
    route = S.setup.routes(S.ctx)[1]['/api/setup/remove']
    with pytest.raises(ValueError, match='消す部品がありません'):
        route({})
    own = S.tmp / 'w' / 'parts' / 'separate'
    _real_pack(si, own)
    before = si.check(own)
    light = si.light_dir(own)   # 音の分け方「速い」のモデル（app/seplight.py）はパックの中＝あっても無くても揃っている・一緒に消える
    light.mkdir(parents=True)
    (light / si.LIGHT_FILES[0]['file']).write_bytes(b'x')
    assert si.check(own) == before and before['ok']
    config.update({'sep_dir': str(own), 'sep_variant': 'cpu', 'keep': 1}, S.ctx.CONFIG)
    si.write_pointer(S.sd, own, 'anp', 'cpu')
    S.ctx.JOBS['busy'] = {'id': 'busy', 'kind': 'import', 'state': 'running'}
    with pytest.raises(ValueError, match='作業中'):
        route({})
    del S.ctx.JOBS['busy']
    job = _wait(S.ctx.JOBS[route({})['id']])
    cfg = config.load(S.ctx.CONFIG)
    assert job['state'] == 'done' and job['kind'] == 'sepremove' and not own.exists() and not light.exists(), job['log']
    assert cfg.get('sep_dir') is None and cfg.get('sep_variant') is None and cfg['keep'] == 1 and _ptr(S.sd) is None
    nlm = S.tmp / 'nlm'
    _real_pack(si, nlm)
    (nlm / 'mine.txt').write_text('x')                                          # 道具が作った物だけを消す
    si.write_pointer(S.sd, nlm, 'nlm', 'cpu')
    before = config.load(S.ctx.CONFIG)
    job = _wait(S.ctx.JOBS[route({})['id']])
    assert job['state'] == 'done' and sorted(p.name for p in nlm.iterdir()) == ['mine.txt'] and _ptr(S.sd) is None
    assert config.load(S.ctx.CONFIG) == before
    monkeypatch.setattr(config, 'distributed', lambda: False)
    dev = S.tmp / 'venv-sep' / 'Scripts' / 'python.exe'
    dev.parent.mkdir(parents=True)
    dev.write_bytes(b'')
    monkeypatch.setattr(S.setup, 'DEV_SEP', dev)
    with pytest.raises(ValueError, match='開発用の環境'):
        route({})


def test_other_app_holds_lock(R, monkeypatch, pack_holder):
    """ほかのアプリ（NLM）がパックの鍵を持つ間: 状態の busy.other（アプリ・何をしているか）・入れる／消すは待たずに断る（どのアプリかを出す）・
    分けるは待って取り消せる・持ち主が落ちると進む。自分のプロセスの鍵・自分の入れる作業の鍵は「ほか」に数えない"""
    import threading
    S, si = R, R.si
    nlm = S.tmp / 'nlm'
    _real_pack(si, nlm)
    si.write_pointer(S.sd, nlm, 'nlm', 'cpu')
    pr = pack_holder(nlm, 'separate', 'nlm')
    assert S.setup.status(S.ctx)['sep']['busy'] == {'other': {'app': 'nlm', 'what': 'separate'}}
    for fn in (lambda: S.setup.start_install(S.ctx, {'dir': str(nlm), 'variant': 'cpu'}), lambda: S.setup.start_remove(S.ctx, {})):
        with pytest.raises(ValueError, match='NLM（Non-Linear Mapper）が音を分ける部品を使っています（曲を分ける作業）'):
            fn()
    assert 'sep_pending' not in config.load(S.ctx.CONFIG) and (nlm / 'installed.json').exists()
    # 分けるは待つ（やめるで止まる）
    said, flag, res = [], {'cancel': False}, {}

    def run():
        try:
            res['lk'] = S.setup.wait_pack(S.ctx, str(nlm), lambda: flag['cancel'], said.append)
        except RuntimeError as e:
            res['err'] = str(e)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    end = time.time() + 10
    while time.time() < end and not said:
        time.sleep(0.05)
    assert said and 'NLM（Non-Linear Mapper）が音を分ける部品を使い終わるのを待っています（曲を分ける作業' in said[0]
    flag['cancel'] = True
    th.join(10)
    assert res == {'err': 'やめた'}
    # 待っている間に持ち主が落ちる → OS が鍵を外す → 取れる
    flag['cancel'], said[:] = False, []
    th = threading.Thread(target=run, daemon=True)
    th.start()
    while time.time() < end + 10 and not said:
        time.sleep(0.05)
    pack_holder.stop(pr)
    th.join(15)
    assert 'lk' in res and res['lk'].held
    assert S.setup.status(S.ctx)['sep']['busy']['other'] is None               # 自分の鍵は「ほか」に数えない
    res['lk'].release()
    # 鍵を知らない版の道具が入れている（install.lock の生きたプロセス）＝ほかのアプリ
    (nlm / 'install.lock').write_text(str(pack_holder(S.tmp / 'x', 'install', 'nlm').pid))
    assert S.setup.status(S.ctx)['sep']['busy']['other'] == {'app': 'other', 'what': 'install'}
    S.ctx.JOBS['mine'] = {'id': 'mine', 'kind': 'setup', 'state': 'running', 'proc': types.SimpleNamespace(pid=int((nlm / 'install.lock').read_text()))}
    try:
        assert S.setup.status(S.ctx)['sep']['busy']['other'] is None           # 自分の入れる作業の子のプロセス
    finally:
        del S.ctx.JOBS['mine']
