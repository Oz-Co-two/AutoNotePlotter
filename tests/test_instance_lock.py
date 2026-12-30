# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""同じ設定のアプリは 1 つだけ（二重起動の守り・app/instance_lock.py・2026-12-06）: 設定ごとの鍵・持ち主の様子・強制終了で残らない・
子のプロセスに受け継がない・抜け道・置けない時は守りなし・2 つ目の起動の動き（窓のアプリ・ブラウザ版）。
本物の窓は出さない（窓を探す・前に出す・知らせは差し替える）。鍵の置き場（LOCALAPPDATA）と設定はどれも tmp_path"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import types
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))

import instance_lock as IL  # noqa: E402

HOLD = r'''
import os, sys, time
sys.path.insert(0, sys.argv[1])
import instance_lock as IL
c = IL.claim('browser', sys.argv[2])
print(c.state, os.getpid(), flush=True)
if sys.argv[3] == 'spawn':   # 子（口を受け継げる形でも）を残して自分は終わる
    import subprocess
    g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], close_fds=False)
    print(g.pid, flush=True)
    sys.exit(0)
time.sleep(60)
'''


@pytest.fixture
def lad(tmp_path, monkeypatch):
    """鍵の置き場（LOCALAPPDATA）と設定を tmp_path に。抜け道は外しておく"""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'lad'))
    monkeypatch.delenv(IL.MULTI_ENV, raising=False)
    monkeypatch.setenv('AUTOMAP_CONFIG', str(tmp_path / 'config.json'))
    return tmp_path


def test_same_config_one_app(lad):
    """同じ設定は 1 つだけ（同じプロセスの別の口でも取れない）・持ち主の様子が読める・外せば取れる"""
    a = IL.claim('desktop')
    assert a.state == 'mine' and a.held.path.parent == lad / 'lad' / 'AutoNotePlotter' / 'session'
    a.held.set(port=8791)
    b = IL.claim('browser')
    assert b.state == 'other' and b.held is None
    assert b.info['pid'] == os.getpid() and b.info['kind'] == 'desktop' and b.info['port'] == 8791
    assert IL.alive(b.info['pid'], b.info['created'])
    a.held.release()
    a.held.release()   # 2 回目も落ちない
    c = IL.claim('browser')
    assert c.state == 'mine'
    c.held.release()


def test_config_key(lad, monkeypatch):
    """設定ファイルごとの鍵: 違う設定は並べて動く・同じファイルは書き方（大文字小文字・相対）が違っても同じ鍵"""
    a = IL.claim('browser', lad / 'a.json')
    b = IL.claim('browser', lad / 'b.json')
    assert a.state == b.state == 'mine' and a.held.path != b.held.path
    monkeypatch.chdir(lad)
    c = IL.claim('browser', Path('A.JSON'))
    assert c.state == 'other' and IL.lock_path('A.JSON') == a.held.path
    a.held.release()
    b.held.release()


def test_multi_env(lad, monkeypatch):
    """抜け道 AUTOMAP_MULTI=1: 取らない・見ない（並べて動く）"""
    a = IL.claim('desktop')
    monkeypatch.setenv(IL.MULTI_ENV, '1')
    b = IL.claim('desktop')
    assert a.state == 'mine' and b.state == 'off' and b.held is None
    a.held.release()


def test_no_place_runs_unguarded(lad, monkeypatch):
    """鍵を置けない（置き場がファイル）・鍵の仕組みが無い時は守りなしで動く（起動を止めない）"""
    (lad / 'file').write_text('x', encoding='utf-8')
    monkeypatch.setenv('LOCALAPPDATA', str(lad / 'file'))
    c = IL.claim('desktop')
    assert c.state == 'off' and '開けない' in c.why
    monkeypatch.setenv('LOCALAPPDATA', str(lad / 'lad'))

    def no_lock(fd):
        raise OSError('鍵の仕組みが無い')
    monkeypatch.setattr(IL, '_lock', no_lock)
    c = IL.claim('desktop')
    assert c.state == 'off' and '鍵を掛けられない' in c.why


def test_stale_owner_never_blocks(lad, monkeypatch):
    """鍵が取れないのに持ち主がもう居ない（中身の pid が終わっている・中身が無い）時は STALE_WAIT 秒まで取り直し、それでも駄目なら守りなし"""
    monkeypatch.setattr(IL, 'STALE_WAIT', 0.6)
    monkeypatch.setattr(IL, 'POLL', 0.05)
    a = IL.claim('desktop')
    p = subprocess.Popen([sys.executable, '-c', 'pass'])
    p.wait()
    a.held.set(pid=p.pid, created=None)   # 持ち主の様子を終わったプロセスに見せる
    t = time.monotonic()
    c = IL.claim('desktop')
    assert c.state == 'off' and 0.5 <= time.monotonic() - t < 5 and '分からない' in c.why
    a.held.info = {}
    a.held.write()   # 中身が空（まだ書いていない）
    assert IL.claim('desktop').state == 'off'
    a.held.release()


def test_wait_until_ready(lad, monkeypatch):
    """持ち主が起動の途中（番号がまだ）なら ready まで待つ・wait で切る・待つ間に持ち主が終われば自分が取る"""
    monkeypatch.setattr(IL, 'POLL', 0.05)
    a = IL.claim('browser')
    t = time.monotonic()
    c = IL.claim('browser', wait=0.4, ready=lambda i: i.get('port'))
    assert c.state == 'other' and c.info['port'] is None and time.monotonic() - t >= 0.35
    threading.Timer(0.3, lambda: a.held.set(port=8792)).start()
    c = IL.claim('browser', wait=10, ready=lambda i: i.get('port'))
    assert c.state == 'other' and c.info['port'] == 8792
    threading.Timer(0.3, a.held.release).start()
    t = time.monotonic()
    c = IL.claim('browser', wait=10, ready=lambda i: False)
    assert c.state == 'mine' and time.monotonic() - t < 5
    c.held.release()


def test_open_refused_for_a_moment(lad, monkeypatch):
    """前の持ち主がファイルを消している瞬間（開くのを断られる）は開き直して取る・ずっと断られる時は OPEN_WAIT で切って守りなし"""
    real, left = os.open, [3]

    def refuse(path, *a, **k):
        if str(path).endswith('.lock') and left[0] > 0:
            left[0] -= 1
            raise PermissionError(13, 'Permission denied', str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(IL.os, 'open', refuse)
    c = IL.claim('browser')
    assert c.state == 'mine' and left[0] == 0
    c.held.release()
    monkeypatch.setattr(IL, 'OPEN_WAIT', 0.1)
    left[0] = 10 ** 9
    t = time.monotonic()
    c = IL.claim('browser')
    assert c.state == 'off' and '開けない' in c.why and time.monotonic() - t < 5


def _hold(lad, mode):
    p = subprocess.Popen([sys.executable, '-c', HOLD, str(ROOT / 'app'), str(lad / 'config.json'), mode],
                         stdout=subprocess.PIPE, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    state, pid = p.stdout.readline().split()   # pid＝鍵を持つ本物の Python（venv の python.exe は本物を子として起こす＝Popen の pid と違う）
    assert state == 'mine'
    return p, int(pid)


def test_killed_owner_releases(lad):
    """強制終了（タスクマネージャー・更新の差し替えの前に落ちた）の後すぐに起動できる（鍵が残らない・数 ms 残る間は取り直す）"""
    p, pid = _hold(lad, 'sleep')
    try:
        c = IL.claim('desktop')
        assert c.state == 'other' and c.info['pid'] == pid and IL.alive(pid, c.info['created'])
    finally:
        os.kill(pid, signal.SIGTERM)   # Windows は TerminateProcess＝強制終了
        t = time.monotonic()
        while IL.alive(pid) and time.monotonic() - t < 10:
            time.sleep(0.005)
        p.kill()
        p.wait(30)
    assert not IL.alive(pid, c.info['created'])
    t = time.monotonic()
    c = IL.claim('desktop')
    assert c.state == 'mine' and time.monotonic() - t < 3
    c.held.release()


def test_child_does_not_keep_lock(lad):
    """アプリが起こした子（作り直し・NLM・口を受け継げる形 close_fds=False でも）が残っても、アプリが終われば鍵は外れる"""
    p, _ = _hold(lad, 'spawn')
    g = int(p.stdout.readline())
    try:
        p.wait(30)
        assert IL.alive(g)
        c = IL.claim('desktop')
        assert c.state == 'mine'
        c.held.release()
    finally:
        subprocess.run(['taskkill', '/PID', str(g), '/T', '/F'], capture_output=True) if sys.platform == 'win32' else os.kill(g, 9)


def test_alive():
    me = IL.process_created(os.getpid())
    assert IL.alive(os.getpid()) and IL.alive(os.getpid(), me)
    if me:
        assert not IL.alive(os.getpid(), me + 1)   # 同じ pid でも始まった時刻が違う＝使い回しの別のプロセス
    assert not IL.alive(None) and not IL.alive(0) and not IL.alive('x')


# ---- 窓のアプリ（app/desktop.py）の 2 つ目 ----

@pytest.fixture
def dt(lad, monkeypatch):
    import desktop
    shown, front = [], []
    monkeypatch.setattr(desktop, 'notice', lambda msg: shown.append(msg))
    monkeypatch.setattr(desktop.instance_lock, 'bring_front', lambda h: front.append(h) or True)
    monkeypatch.setattr(desktop, 'OWNER_WAIT', 0.3)
    monkeypatch.setattr(desktop, 'free_port', lambda p: pytest.fail('2 つ目が窓を開こうとした'))
    return types.SimpleNamespace(mod=desktop, shown=shown, front=front)


def test_desktop_second_brings_window(dt, monkeypatch):
    """動いているのが窓のアプリ: その窓を前に出して 0 で終わる（知らせ・窓・pywebview の読み込みなし）"""
    a = IL.claim('desktop')
    a.held.set(port=8793)
    monkeypatch.setattr(dt.mod.instance_lock, 'find_window', lambda pid: 4242 if pid == os.getpid() else None)
    assert dt.mod.main(['--port', '8794']) == 0
    assert dt.front == [4242] and dt.shown == []
    a.held.release()


def test_desktop_second_browser_owner(dt, monkeypatch):
    """動いているのがブラウザ版（前に出せない）: 知らせを 1 回（場所の番号）・0 で終わる。窓が見つからない時・起動の途中も知らせ"""
    monkeypatch.setattr(dt.mod.instance_lock, 'find_window', lambda pid: None)
    a = IL.claim('browser')
    a.held.set(port=8795)
    assert dt.mod.main([]) == 0
    assert len(dt.shown) == 1 and 'http://127.0.0.1:8795/' in dt.shown[0] and dt.front == []
    a.held.set(kind='desktop')
    assert dt.mod.main([]) == 0 and '窓が見つかりませんでした' in dt.shown[1]
    a.held.set(kind='browser', port=None)
    assert dt.mod.main([]) == 0 and '起動の途中' in dt.shown[2]
    a.held.release()


def test_desktop_selftest_skips_guard(dt, monkeypatch):
    """--selftest 系は鍵を見ない（今までどおり 2 つ目でも動く）"""
    monkeypatch.setattr(IL, 'claim', lambda *a, **k: pytest.fail('--selftest で鍵を見た'))
    monkeypatch.setitem(sys.modules, 'webview', None)   # import webview が ImportError＝窓を出す前に止まる
    monkeypatch.setattr(dt.mod, 'alert', lambda msg: None)
    assert dt.mod.main(['--selftest']) == 1


def test_desktop_holds_and_releases(dt, monkeypatch):
    """1 つ目: 鍵を取って窓を開き、番号を書き（attach）、閉じたら外す"""
    seen = {}
    monkeypatch.setitem(sys.modules, 'webview', types.SimpleNamespace())

    def fake_open(webview, a, guard):
        seen['held'] = guard is not None and IL.claim('browser').state == 'other'
        guard.set(port=8796)
        seen['info'] = IL.read_info(guard.path)
        return 0
    monkeypatch.setattr(dt.mod, '_open', fake_open)
    assert dt.mod.main([]) == 0
    assert seen['held'] and seen['info']['port'] == 8796 and seen['info']['kind'] == 'desktop'
    c = IL.claim('desktop')
    assert c.state == 'mine'   # 閉じたら外れている
    c.held.release()


def test_desktop_attach_writes_port(lad):
    """窓のアプリがサーバーをつないだら（attach）鍵に番号を書く（2 つ目の起動・ブラウザ版が読む）"""
    import desktop
    a = IL.claim('desktop')
    d = desktop.Desktop(None, 0, guard=a.held)
    srv = types.SimpleNamespace(server_address=('127.0.0.1', 8797))
    S = types.SimpleNamespace(access_url=lambda p: f'http://127.0.0.1:{p}/#k=x', write_key=lambda p: None,
                              save_work=lambda p, w: None, song_data=lambda p: None)
    d.attach(S, srv)
    assert IL.read_info(a.held.path)['port'] == 8797
    a.held.release()


# ---- ブラウザ版（app/server.py の main）の 2 つ目 ----

@pytest.fixture
def srvmod(lad, monkeypatch):
    import server
    monkeypatch.setattr(server, 'CONFIG', lad / 'config.json')
    opened = []
    monkeypatch.setattr(server.webbrowser, 'open', lambda u: opened.append(u))
    monkeypatch.delenv('AUTOMAP_NO_OPEN', raising=False)
    monkeypatch.setattr(server, 'make_server', lambda *a, **k: pytest.fail('2 つ目がサーバーを作ろうとした'))
    return types.SimpleNamespace(mod=server, opened=opened)


def _exit_code(fn):
    with pytest.raises(SystemExit) as e:
        fn()
    return e.value.code


def test_server_second_opens_tab(srvmod, capsys):
    """動いているのがブラウザ版: 合言葉付きのタブを開いて 0（start.bat の黒い窓は閉じる）・--no-browser は開かずに 3"""
    S = srvmod.mod
    a = IL.claim('browser', S.CONFIG)
    k = S.key_file(8798)
    k.parent.mkdir(parents=True, exist_ok=True)
    k.write_text('K' * 43, encoding='ascii')
    a.held.set(port=8798)
    assert _exit_code(lambda: S.main(['--port', '8799'])) == 0
    assert srvmod.opened == ['http://127.0.0.1:8798/#k=' + 'K' * 43]
    assert 'http://127.0.0.1:8798/' in capsys.readouterr().out
    assert _exit_code(lambda: S.main(['--port', '8799', '--no-browser'])) == S.ALREADY_EXIT and len(srvmod.opened) == 1
    k.unlink()   # 合言葉が分からない＝開けない＝知らせだけ
    assert _exit_code(lambda: S.main([])) == S.ALREADY_EXIT and len(srvmod.opened) == 1
    a.held.release()


def test_server_second_desktop_owner(srvmod, monkeypatch, capsys):
    """動いているのが窓のアプリ: その窓を前に出して 0・前に出せなければ 3（知らせ）・--no-browser は窓に触らない"""
    S = srvmod.mod
    front = []
    monkeypatch.setattr(IL, 'find_window', lambda pid: 77)
    monkeypatch.setattr(IL, 'bring_front', lambda h: front.append(h) or True)
    a = IL.claim('desktop', S.CONFIG)
    a.held.set(port=8791)
    assert _exit_code(lambda: S.main([])) == 0 and front == [77] and srvmod.opened == []
    assert _exit_code(lambda: S.main(['--no-browser'])) == S.ALREADY_EXIT and front == [77]
    monkeypatch.setattr(IL, 'bring_front', lambda h: False)
    assert _exit_code(lambda: S.main([])) == S.ALREADY_EXIT
    a.held.release()


def test_server_holds_and_releases(srvmod, monkeypatch):
    """1 つ目: 鍵を取ってから待ち始め、番号を書き、止めたら外す（番号が使われていて止まる時も外す）"""
    S = srvmod.mod
    seen = {}

    class Fake:
        server_address = ('127.0.0.1', 8792)

        def serve_forever(self):
            seen['info'] = IL.read_info(IL.lock_path(S.CONFIG))
            seen['other'] = IL.claim('browser', S.CONFIG).state
    monkeypatch.setattr(S, 'make_server', lambda *a, **k: Fake())
    S.main(['--no-browser'])
    assert seen['other'] == 'other' and seen['info']['port'] == 8792 and seen['info']['kind'] == 'browser'
    assert not S.key_file(8792).exists()   # 合言葉も消えた
    c = IL.claim('browser', S.CONFIG)
    assert c.state == 'mine'
    c.held.release()

    def busy(*a, **k):
        raise OSError(10048, '使われている')
    monkeypatch.setattr(S, 'make_server', busy)
    assert 'ほかのプログラム' in str(_exit_code(lambda: S.main(['--no-browser'])))
    c = IL.claim('browser', S.CONFIG)
    assert c.state == 'mine'
    c.held.release()


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def test_two_real_servers(lad):
    """本物の app/server.py を同じ設定で 2 つ: 2 つ目はすぐ終わる（番号で待たない）・1 つ目はそのまま・違う設定と抜け道は並べて動く"""
    (lad / 'work' / 'out').mkdir(parents=True)
    (lad / 'work' / 'cache').mkdir()
    (lad / 'config.json').write_text(json.dumps({'work_dir': str(lad / 'work')}), encoding='utf-8')
    env = {k: v for k, v in os.environ.items() if k not in (IL.MULTI_ENV, 'AUTOMAP_AS_DIST')}
    env.update(LOCALAPPDATA=str(lad / 'lad'), AUTOMAP_CONFIG=str(lad / 'config.json'), AUTOMAP_TOKEN='T' * 43,
               PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1', AUTOMAP_NO_OPEN='1')
    p1, p2, p3, p4 = _free_port(), _free_port(), _free_port(), _free_port()
    cmd = [sys.executable, str(ROOT / 'app' / 'server.py'), '--no-browser', '--port']
    first = subprocess.Popen(cmd + [str(p1)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    others = []
    try:
        t = time.monotonic()
        while time.monotonic() - t < 60:
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{p1}/', timeout=2).read()
                break
            except OSError:
                assert first.poll() is None, first.stdout.read().decode('utf-8', 'replace')
                time.sleep(0.2)
        t = time.monotonic()
        r = subprocess.run(cmd + [str(p2)], env=env, capture_output=True, timeout=60)
        out = r.stdout.decode('utf-8', 'replace')
        assert r.returncode == 3 and f'127.0.0.1:{p1}/' in out and time.monotonic() - t < 30, out
        r = subprocess.run(cmd[:-2] + ['--port', str(p2)], env=env, capture_output=True, timeout=60)   # ブラウザで開く形（確かめ用に開かない）
        assert r.returncode == 0, r.stdout.decode('utf-8', 'replace')
        with socket.socket() as s:
            assert s.connect_ex(('127.0.0.1', p2)) != 0   # 2 つ目は番号で待たなかった
        assert first.poll() is None and urllib.request.urlopen(f'http://127.0.0.1:{p1}/', timeout=5).status == 200
        # 違う設定・抜け道は並べて動く
        (lad / 'other.json').write_text(json.dumps({'work_dir': str(lad / 'work')}), encoding='utf-8')
        for extra, port in (({'AUTOMAP_CONFIG': str(lad / 'other.json')}, p2), ({IL.MULTI_ENV: '1'}, p3)):
            pr = subprocess.Popen(cmd + [str(port)], env=dict(env, **extra), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            others.append(pr)
            t = time.monotonic()
            while time.monotonic() - t < 60:
                try:
                    urllib.request.urlopen(f'http://127.0.0.1:{port}/', timeout=2).read()
                    break
                except OSError:
                    assert pr.poll() is None, extra
                    time.sleep(0.2)
            else:
                pytest.fail(f'並べて動かない: {extra}')
    finally:
        for pr in [first, *others]:
            if pr.poll() is None:
                pr.kill()
                pr.wait(30)
    # 強制終了の後すぐ同じ設定で起動できる（番号は別＝鍵だけを見る）
    r = subprocess.Popen(cmd + [str(p4)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        t = time.monotonic()
        while time.monotonic() - t < 60:
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{p4}/', timeout=2).read()
                break
            except OSError:
                assert r.poll() is None, r.stdout.read().decode('utf-8', 'replace')
                time.sleep(0.2)
        else:
            pytest.fail('強制終了の後に起動できない')
    finally:
        r.kill()
        r.wait(30)


def test_second_log_matches_checkset():
    """2 つ目の起動の記録の字（desktop.SECOND_LOG）は確かめのセット（tools/dist/checkset.py の second_launch）が読む＝同じ字"""
    import desktop
    src = (ROOT / 'tools' / 'dist' / 'checkset.py').read_text(encoding='utf-8')
    assert f"SECOND_LOG = '{desktop.SECOND_LOG}'" in src
    assert "AUTOMAP_SINGLE_QUIET" in src and IL.QUIET_ENV == 'AUTOMAP_SINGLE_QUIET'
