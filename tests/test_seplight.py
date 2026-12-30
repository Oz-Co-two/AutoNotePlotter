# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""音の分け方の「速い」（app/seplight.py・importer.py・2026-12-29）: CPU 版の部品の人だけが選べる・選びが分ける引数に届く・GPU 版と開発の PC は
前と同じ引数・モデルは NLM と共通のパックの中に、初めて使う時にダウンロードして指紋を確かめる（パックの鍵を持ったまま）・だめな時とやめた時は止めて標準で始めない・
揃っているかの一覧には入れない"""
import hashlib
import http.server
import importlib.util
import json
import re
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / 'tools'), str(ROOT / 'app')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import importer  # noqa: E402
import sep_install as si  # noqa: E402
import seplight  # noqa: E402
from automap import config  # noqa: E402

YAML, MODEL = b"models: ['aa']\n", bytes(range(256)) * 9000   # 作り物のモデル（2.3MB）


class _Site:
    """作り物のダウンロード元。cut＝最初の GET をこの長さで切る・bad＝中身を違う物にする・gate＝1MB 出した所で待つ"""

    def __init__(self):
        self.files, self.log, self.cut, self.bad, self.gate = {'/y': YAML, '/m': MODEL}, [], None, False, None
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send_response(200)
                self.end_headers()

            def do_GET(self):
                data = outer.files[self.path]
                if outer.bad:
                    data = b'x' * len(data)
                m = re.match(r'bytes=(\d+)-', self.headers.get('Range') or '')
                at = int(m[1]) if m else 0
                outer.log.append((self.path, at))
                self.send_response(206 if at else 200)
                if at:
                    self.send_header('Content-Range', f'bytes {at}-{len(data) - 1}/{len(data)}')
                self.send_header('Content-Length', str(len(data) - at))
                self.end_headers()
                body = data[at:]
                try:
                    if outer.cut and self.path == '/m':
                        self.wfile.write(body[:outer.cut])
                        self.close_connection = True
                        return
                    if outer.gate and self.path == '/m':
                        self.wfile.write(body[:1 << 20])
                        self.wfile.flush()
                        outer.gate.wait(10)
                        body = body[1 << 20:]
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *a):
                pass
        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setenv('NO_PROXY', '*')
    for k in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy'):
        monkeypatch.delenv(k, raising=False)
    s = _Site()
    monkeypatch.setattr(si, 'LIGHT_FILES', [
        {'file': n, 'url': s.url + u, 'size': len(b), 'sha256': hashlib.sha256(b).hexdigest()}
        for n, u, b in (('htdemucs.yaml', '/y', YAML), ('aa.safetensors', '/m', MODEL))])
    monkeypatch.setattr(si, '_wait', lambda sec, cancel: si._check_cancel(cancel))   # 取り直しの間を待たない
    yield s
    s.close()


def _files(d):
    return sorted(p.relative_to(d).as_posix() for p in Path(d).rglob('*') if p.is_file())


SNAP = f'hf/hub/models--adefossez--HTDemucs/snapshots/{si.LIGHT_REV}'
ALL = ['hf/hub/models--adefossez--HTDemucs/refs/main', f'{SNAP}/aa.safetensors', f'{SNAP}/htdemucs.yaml']
never = lambda: False   # noqa: E731


def test_lists_are_apart_from_weights():
    """軽いモデルは揃っているかの一覧 WEIGHTS に入れない（入れると今のパックが「足りない」になる）。版・大きさ・指紋を固定・公式の置き場だけ"""
    assert [w['file'] for w in si.WEIGHTS] == ['htdemucs_ft.yaml'] + [f'{s}.safetensors' for s in ('f7e0c4bc', 'd12395a8', '92cfc3b6', '04573f0d')]
    assert not {f['file'] for f in si.LIGHT_FILES} & {w['file'] for w in si.WEIGHTS} and si.MODEL == 'htdemucs_ft'
    for f in si.LIGHT_FILES:
        assert f['url'] == f'https://huggingface.co/adefossez/HTDemucs/resolve/{si.LIGHT_REV}/{f["file"]}'
        assert re.fullmatch(r'[0-9a-f]{64}', f['sha256']) and re.fullmatch(r'[0-9a-f]{40}', si.LIGHT_REV)
    assert 'hf' in si.PACK_ITEMS and si.light_dir('p') == Path('p') / SNAP   # パックを消すと一緒に消える


def test_download_once_and_verify(site, tmp_path):
    """無ければダウンロードして決まった形に置く・あれば取らない・壊れていれば（大きさが同じでも）取り直す"""
    d, seen = tmp_path / 'light', []
    assert not seplight.have(si, d)
    assert seplight.ensure(si, d, never, lambda a, b: seen.append((a, b))) is True
    assert _files(d) == ALL and seplight.have(si, d) and not (d / 'downloads').exists()
    assert (d / ALL[0]).read_text() == si.LIGHT_REV and (d / ALL[1]).read_bytes() == MODEL
    assert seen[-1] == (len(YAML) + len(MODEL),) * 2
    n = len(site.log)
    assert seplight.ensure(si, d, never, lambda a, b: None) is False and len(site.log) == n
    (d / ALL[1]).write_bytes(b'\0' * len(MODEL))
    assert seplight.ensure(si, d, never, lambda a, b: None) is True
    assert (d / ALL[1]).read_bytes() == MODEL and [p for p, _ in site.log[n:]] == ['/m']


def test_cut_connection_resumes(site, tmp_path):
    """ネットが切れた: 分かる文で止まり、途中の物は使わない。次は続きから"""
    d = tmp_path / 'light'
    site.cut = 1 << 18
    with pytest.raises(RuntimeError, match='ダウンロードできませんでした.*標準'):
        seplight.ensure(si, d, never, lambda a, b: None)
    assert not seplight.have(si, d) and (d / 'downloads' / 'aa.safetensors.part').stat().st_size > 0
    site.cut = None
    n = len(site.log)
    seplight.ensure(si, d, never, lambda a, b: None)
    assert site.log[n][1] > 0 and (d / ALL[1]).read_bytes() == MODEL and _files(d) == ALL


def test_cancel_leaves_nothing_half(site, tmp_path):
    d, seen = tmp_path / 'light', []
    site.gate = threading.Event()
    with pytest.raises(RuntimeError, match='やめた'):
        threading.Timer(0.5, site.gate.set).start()
        seplight.ensure(si, d, lambda: any(a >= 1 << 20 for a, _ in seen), lambda a, b: seen.append((a, b)))
    assert not (d / 'downloads').exists() and not seplight.have(si, d) and not (d / ALL[1]).exists()


def test_bad_file_no_space_no_net(site, tmp_path, monkeypatch):
    d = tmp_path / 'light'
    site.bad = True
    with pytest.raises(RuntimeError, match='壊れていた'):
        seplight.ensure(si, d, never, lambda a, b: None)
    assert _files(d) == []
    site.bad = False
    with monkeypatch.context() as mp:
        mp.setattr(si, '_free_bytes', lambda p: 50_000_000)
        with pytest.raises(RuntimeError, match='空き容量が足りません'):
            seplight.ensure(si, d, never, lambda a, b: None)
    n = len(site.log)
    monkeypatch.setattr(si, 'LIGHT_FILES', [dict(f, url='http://127.0.0.1:9/x') for f in si.LIGHT_FILES])
    t0 = time.time()
    with pytest.raises(RuntimeError, match=r'127\.0\.0\.1 につながりません'):
        seplight.ensure(si, d, never, lambda a, b: None)
    assert time.time() - t0 < 15 and len(site.log) == n


def _put(d, model=MODEL, ref=None):
    """別のアプリ（NLM）が先に置いた形"""
    (d / SNAP).mkdir(parents=True)
    (d / ALL[1]).write_bytes(model)
    (d / ALL[2]).write_bytes(YAML)
    if ref is not None:
        (d / ALL[0]).parent.mkdir(parents=True)
        (d / ALL[0]).write_text(ref)


def test_placed_by_other_app_is_used(site, tmp_path):
    """NLM が置いた物をダウンロードせずに使う。別の版の snapshots は消さず、refs/main だけを今の版に合わせる"""
    d = tmp_path / 'pack'
    _put(d, ref='0' * 40)
    other = d / Path(SNAP).parent / ('0' * 40) / 'x.safetensors'
    other.parent.mkdir()
    other.write_bytes(b'other')
    assert seplight.have(si, d) and seplight.ensure(si, d, never, lambda a, b: None) is False
    assert not site.log and other.read_bytes() == b'other' and (d / ALL[0]).read_text() == si.LIGHT_REV


@pytest.mark.parametrize('how', ['ok', 'cancel', 'have'])
def test_pack_downloads_are_kept(site, tmp_path, how):
    """downloads/ にある部品本体の入れかけは、終わってもやめても残る。消すのは自分の取りかけだけ"""
    d, seen = tmp_path / 'pack', []
    dl = d / 'downloads'
    dl.mkdir(parents=True)
    (dl / 'torch.whl.part').write_bytes(b'torch')
    (dl / 'aa.safetensors.part').write_bytes(MODEL[:1000])
    if how == 'cancel':
        site.gate = threading.Event()
        threading.Timer(0.5, site.gate.set).start()
        with pytest.raises(RuntimeError, match='やめた'):
            seplight.ensure(si, d, lambda: any(a >= 1 << 20 for a, _ in seen), lambda a, b: seen.append((a, b)))
    else:
        if how == 'have':
            _put(d)
        assert seplight.ensure(si, d, never, lambda a, b: None) is (how == 'ok')
    assert _files(dl) == ['torch.whl.part'] and (dl / 'torch.whl.part').read_bytes() == b'torch'


def test_env_beats_users_cache(tmp_path):
    """利用者の環境に Hugging Face の置き場の指定があっても、パックの中を見る・ネットに出ない"""
    base = si.run_env(tmp_path, {'HF_HUB_CACHE': 'x', 'HUGGINGFACE_HUB_CACHE': 'y', 'HF_HOME': 'z'})
    e = base
    assert Path(e['HF_HUB_CACHE']) == (tmp_path / 'hf' / 'hub').resolve() and si.light_dir(tmp_path).resolve().is_relative_to(e['HF_HUB_CACHE']) and Path(e['HF_HOME']) == (tmp_path / 'hf').resolve() and e['HF_HUB_OFFLINE'] == '1'


# ---- 取り込み ----

@pytest.fixture
def imp(tmp_path, monkeypatch, site):
    """importer を、種類（kind）を替えられる作り物の部品でつなぐ → (ctx, 受け口, 分ける段のコマンドと環境の控え, 種類の入れ物)"""
    import server
    import setup
    w = tmp_path / 'work'
    (w / 'out').mkdir(parents=True)
    (w / 'cache').mkdir()
    kind = {'v': 'cpu', 'pack': tmp_path / 'pack'}
    kind['pack'].mkdir()
    monkeypatch.setattr(setup, 'WAIT_POLL', 0.05)
    monkeypatch.setattr(server, 'OUT', w / 'out')
    monkeypatch.setattr(server, 'CACHE', w / 'cache')
    monkeypatch.setattr(server, 'JOBS', {})
    monkeypatch.setattr(server, 'CONFIG', tmp_path / 'config.json')
    monkeypatch.setattr(setup, 'sep_state', lambda cfg: {'ok': True, 'variant': kind['v'], 'kind': 'dev' if kind['v'] == 'dev' else 'pack', 'dir': str(kind['pack'])})
    env = {'HF_HOME': 'pack-hf', 'HF_HUB_OFFLINE': '1', 'A': 'b'}
    monkeypatch.setattr(setup, 'sep_target', lambda ctx: ('py', None if kind['v'] == 'dev' else dict(env), kind['v'], None if kind['v'] == 'dev' else str(kind['pack'])))
    calls = []

    def fake(job, cmd, env=None, out=None):
        cmd = [str(c) for c in cmd]
        if any(c.endswith('separate.py') for c in cmd):
            calls.append((cmd[cmd.index('--out') + 2:], env))
            kind['held'] = si.lock_holder(kind['pack'])
            raise RuntimeError('ここまで')
    monkeypatch.setattr(importer, 'run_cmd', fake)
    song = tmp_path / 'song.wav'
    import soundfile as sf
    sf.write(str(song), np.zeros((4410, 2), np.float32), 44100)
    _, post = importer.routes(server)
    return server, post, calls, kind, song


def _run(server, post, song, **b):
    j = server.JOBS[post['/api/import/start'](dict({'path': str(song), 'name': '曲'}, **b))['id']]
    for _ in range(1000):
        if j['state'] != 'running':
            return j
        time.sleep(0.01)
    raise AssertionError(j['log'])


def test_speed_reaches_command_and_is_remembered(imp, site):
    server, post, calls, kind, song = imp
    base = {'HF_HOME': 'pack-hf', 'HF_HUB_OFFLINE': '1', 'A': 'b'}
    sp = post['/api/import/probe']({'path': str(song)})['exists']['split']
    assert sp == {'speed': 'std', 'ready': False, 'bytes': len(YAML) + len(MODEL)}   # 最初は標準
    j = _run(server, post, song)
    assert calls.pop() == (['--shifts', '1'], base) and not j['fast'] and not site.log
    j = _run(server, post, song, speed='fast')
    args, env = calls.pop()
    pack = kind['pack']
    assert args == ['--model', 'hf://htdemucs', '--shifts', '0'] and j['fast']
    assert env == base and _files(pack) == ALL   # use.lock も残らない
    assert kind['held']['what'] == 'separate' and kind['held']['app'] == 'anp' and si.lock_holder(pack) is None
    assert '100%' in j['log'] and '\r' not in j['log']
    assert config.load(server.CONFIG)['sep_speed'] == 'fast'
    sp = post['/api/import/check']({'name': '曲'})['split']
    assert sp['speed'] == 'fast' and sp['ready']                              # 次の取り込みでも同じ選びから
    _run(server, post, song)
    assert calls.pop()[0] == seplight.ARGS
    _run(server, post, song, speed='std')
    assert calls.pop() == (['--shifts', '1'], base) and 'sep_speed' not in config.load(server.CONFIG)
    with pytest.raises(ValueError, match='std か fast'):
        post['/api/import/start']({'path': str(song), 'name': '曲', 'speed': 'x'})


@pytest.mark.parametrize('v', ['cu128', 'cu126', 'dev'])
def test_gpu_and_dev_unchanged(imp, site, v):
    """GPU 版・開発の PC: 選びを出さない・設定に「速い」が残っていても、前と同じ引数と環境"""
    server, post, calls, kind, song = imp
    kind['v'] = v
    config.update({'sep_speed': 'fast'}, server.CONFIG)
    assert post['/api/import/probe']({'path': str(song)})['exists']['split'] is None
    j = _run(server, post, song, speed='fast')
    assert calls == [([], None if v == 'dev' else {'HF_HOME': 'pack-hf', 'HF_HUB_OFFLINE': '1', 'A': 'b'})] and not j['fast'] and not site.log


def test_failed_download_stops_import(imp, site):
    """ダウンロードできない: 取り込みは分かる文で止まる・標準で始めない"""
    server, post, calls, kind, song = imp
    site.bad = True
    j = _run(server, post, song, speed='fast')
    assert j['state'] == 'error' and '壊れていた' in j['log'].splitlines()[-1] and not calls and si.lock_holder(kind['pack']) is None


def test_cancel_during_download(imp, site):
    server, post, calls, kind, song = imp
    site.gate = threading.Event()
    j = server.JOBS[post['/api/import/start']({'path': str(song), 'name': '曲', 'speed': 'fast'})['id']]
    t0 = time.time()
    while '%' not in j['log'] and time.time() - t0 < 10:
        time.sleep(0.01)
    held = si.lock_holder(kind['pack'])   # ダウンロードの間も鍵を持っている
    assert held and held['what'] == 'separate'
    post['/api/import/cancel']({'id': j['id']})
    site.gate.set()
    while j['state'] == 'running' and time.time() - t0 < 20:
        time.sleep(0.01)
    d = kind['pack']
    assert j.get('cancelled') and not calls and _files(d) == [ALL[2]] and si.lock_holder(d) is None   # 指紋の合った小さい方だけ残る


def test_existing_stems_are_reused(imp, site):
    """分けた音がもうある曲は、選びによらず使い回す（ダウンロードもしない）"""
    server, post, calls, kind, song = imp
    (server.CACHE / '曲').mkdir()
    (server.CACHE / '曲' / 'separate.json').write_text('{"model": "htdemucs_ft"}', encoding='utf-8')
    j = _run(server, post, song, speed='fast')
    assert '使い回す' in j['log'] and not calls and not site.log


def test_waits_for_other_app_before_download(imp, site, pack_holder):
    """NLM が鍵を持つ間はダウンロードもせずに待つ・やめるで止まる。待つ間に NLM が置いた物は、ダウンロードせずに使う"""
    server, post, calls, kind, song = imp

    def start():
        j = server.JOBS[post['/api/import/start']({'path': str(song), 'name': '曲', 'speed': 'fast'})['id']]
        until(lambda: 'を使い終わるのを待っています' in j['log'], j)
        return j

    def until(f, j):
        end = time.time() + 20
        while not f():
            assert time.time() < end, j['log']
            time.sleep(0.01)
    pr = pack_holder(kind['pack'], 'separate', 'nlm')
    j = start()
    post['/api/import/cancel']({'id': j['id']})
    until(lambda: j['state'] != 'running', j)
    assert j.get('cancelled') and not calls and not site.log and si.lock_holder(kind['pack'])['app'] == 'nlm'
    server.JOBS.clear()
    j = start()
    assert not site.log
    _put(kind['pack'], ref=si.LIGHT_REV)
    pack_holder.stop(pr)
    until(lambda: j['state'] != 'running', j)
    assert calls[0][0] == seplight.ARGS and not site.log and si.lock_holder(kind['pack']) is None


def test_tool_without_lock(imp, site, monkeypatch):
    """道具が鍵を知らない（wait_pack が None）時も動く"""
    import setup
    server, post, calls, kind, song = imp
    monkeypatch.setattr(setup, 'wait_pack', lambda *a: None)
    _run(server, post, song, speed='fast')
    assert calls[0][0] == seplight.ARGS and seplight.have(si, kind['pack'])


# ---- 分ける台本 ----

def test_separate_script_records_model_and_shifts(tmp_path, monkeypatch, capsys):
    """tools/separate.py: hf:// のモデルをそのまま Demucs に渡し、separate.json と記録には名前だけ・shifts 0 が残る"""
    import soundfile as sf
    spec = importlib.util.spec_from_file_location('separate_light_test', ROOT / 'tools' / 'separate.py')
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    made = {}

    class Y:
        def __init__(self, a):
            self.a = a

        def cpu(self):
            return self

        def numpy(self):
            return self.a

    class Sep:
        samplerate = 44100

        def __init__(self, **k):
            made.update(k)

        def separate_tensor(self, x, sr):
            for st in ('start', 'end'):
                made['callback']({'model_idx_in_bag': 0, 'shift_idx': 0, 'segment_offset': 0, 'audio_length': 441, 'models': 1, 'state': st})
            return x, {k: Y(np.zeros((2, 441), np.float32)) for k in ('vocals', 'drums', 'bass', 'other')}
    torch = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False), from_numpy=lambda a: a)
    api = types.ModuleType('demucs.api')
    api.Separator = Sep
    monkeypatch.setitem(sys.modules, 'torch', torch)
    monkeypatch.setitem(sys.modules, 'demucs', types.ModuleType('demucs'))
    monkeypatch.setitem(sys.modules, 'demucs.api', api)
    monkeypatch.setenv('AUTOMAP_LANG', 'ja')
    sf.write(str(tmp_path / 'a.wav'), np.zeros((441, 2), np.float32), 44100)
    S.main([str(tmp_path / 'a.wav'), '--out', str(tmp_path / 'o')] + seplight.ARGS)
    info = json.loads((tmp_path / 'o' / 'separate.json').read_text(encoding='utf-8'))
    assert made['model'] == 'hf://htdemucs' and made['shifts'] == 0
    assert (info['model'], info['shifts'], info['device']) == ('htdemucs', 0, 'cpu') and info['stems'] == ['bass', 'drums', 'other', 'vocals']
    out = capsys.readouterr().out
    assert 'モデル htdemucs を' in out and '曲の全体を 1 回計算する' in out and '回の計算' not in out
