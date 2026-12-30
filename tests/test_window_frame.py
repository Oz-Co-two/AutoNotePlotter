# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""窓のアプリで Windows のタイトルバーを消す所（app/window_frame.py・static/js/winbar.js・desktop.py）の、窓を出さずに確かめられる所: 大きさの計算・
設定の読み方・失敗した時に元のバーで開く・画面から受ける命令と送り主・画面の返事が無い時に戻す見張り・戻した時の大きさの守り・大きさの覚え。
本物の窓は手で流す tools/window_check.py（見えない別のデスクトップで動く）。偽の Windows（Api）は NLM の tests/unit_py/test_window_frame.py から移した"""
import ctypes
import json
import logging
import re
import sys
import types
from ctypes import wintypes as W
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / 'app' / 'static'
sys.path.insert(0, str(ROOT / 'app'))

import desktop  # noqa: E402
import window_frame as F  # noqa: E402


class Api:
    """偽の Windows（窓は 1 つ・125%＝枠 9・バー 38 と同じ数字）。既定の処理は、最大化でも普通でもバーの分だけ上を空ける"""
    def __init__(self, subclass=1, obey=True):
        self.subclass, self.obey, self.zoomed, self.iconic, self.button = subclass, obey, False, False, True
        self.posted, self.log, self.proc, self.client_top = [], [], None, 38
        self.rect, self.normal, self.was_max, self.work, self.moved = (0, 0, 1000, 800), (0, 0, 1000, 800), False, (0, 0, 3840, 2100), []

    def RegisterWindowMessageW(self, name): return 0xC123
    def SetWindowSubclass(self, h, proc, i, d): self.proc = proc; return self.subclass
    def RemoveWindowSubclass(self, h, proc, i): self.proc = None; return 1
    def IsZoomed(self, h): return self.zoomed
    def IsIconic(self, h): return self.iconic
    def GetSystemMetrics(self, i): return 0
    def GetAsyncKeyState(self, k): return -32768 if self.button else 0
    def ReleaseCapture(self): self.log.append('release')
    def SHAppBarMessage(self, m, d): return 0
    def PostMessageW(self, h, m, w, lp): self.posted.append((m, w, lp)); return 1
    def MonitorFromWindow(self, h, f): return 1

    def GetMonitorInfoW(self, m, mi):
        mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom = self.work
        return 1

    def GetWindowPlacement(self, h, pl):
        pl.rcNormal.left, pl.rcNormal.top, pl.rcNormal.right, pl.rcNormal.bottom = self.normal
        pl.flags = 2 if self.was_max else 0
        return 1

    def GetCursorPos(self, p):
        p.x, p.y = -5, 7

    def GetWindowRect(self, h, r):
        r.left, r.top, r.right, r.bottom = self.rect
        return 1

    def ClientToScreen(self, h, p):
        p.x, p.y = self.rect[0] + 9, self.rect[1] + self.client_top
        return 1

    def DefSubclassProc(self, h, m, w, lp):
        self.log.append(m)
        if m == F.WM_NCCALCSIZE:
            r = ctypes.cast(lp, ctypes.POINTER(W.RECT))[0]
            r.left += 9
            r.top += 38
            r.right -= 9
            r.bottom -= 9
        return 0

    def SetWindowPos(self, h, after, x, y, cx, cy, flags):
        if not flags & F.SWP_NOSIZE:
            self.moved.append((x, y, cx, cy))
            return 1
        r = W.RECT(*self.rect)
        if self.proc and self.obey:
            self.proc(h, F.WM_NCCALCSIZE, 1, ctypes.addressof(r), 1, 0)
            self.client_top = r.top - self.rect[1]
        return 1


def _form():
    return types.SimpleNamespace(Handle=types.SimpleNamespace(ToInt64=lambda: 77))


def _opened(api, native=False):
    f = F.WindowFrame(native=native, api=api)
    return f, f.attach_hidden(_form())


# ---------------------------------------------------------------- 枠（NLM と同じ仕組み）
def test_client_rect():
    """中身の範囲: 普通は上だけ窓の上端まで広げる。最大化は画面の外へはみ出した枠の分だけ上も空ける。自動で隠すタスクバーの辺だけ 2 空ける"""
    assert F.client_rect((75, 50, 1575, 1000), (84, 88, 1566, 991), False) == (84, 50, 1566, 991)
    mon = (0, 0, 3840, 2160)
    assert F.client_rect((-9, -9, 3849, 2109), (0, 29, 3840, 2100), True) == (0, 0, 3840, 2100)
    full = ((-9, -9, 3849, 2169), (0, 29, 3840, 2160), True)
    assert F.client_rect(*full, (3,), mon) == (0, 0, 3840, 2158)
    assert F.client_rect(*full, (1,), mon) == (0, 2, 3840, 2160)
    assert F.client_rect(*full, (0, 2), mon) == (2, 0, 3838, 2160)


def test_fit_rect():
    """画面からはみ出した窓は中へ（上の列の ─ □ × が画面の外に出ない）。収まっている窓は動かさない・2 つ目の画面（負の座標）でも同じ"""
    work = (0, 0, 3840, 2100)

    def fit(w, area=work):
        return F.fit_rect(w, (w[0] + 9, w[1], w[2] - 9, w[3] - 9), area)
    assert fit((128, 128, 1629, 1079)) is None
    assert fit((-9, 0, 3849, 2109)) is None                        # 枠だけが外
    assert fit((128, 128, 128 + 3858, 128 + 2118)) == (-9, 0, 3849, 2109)   # 前の版で最大化したまま閉じた大きさ
    assert fit((3000, 1500, 4501, 2451)) == (2348, 1158, 3849, 2109)        # 大きさはそのまま・場所だけ
    left = (-1920, 40, 0, 1080)
    assert fit((-1900, 100, 100, 1300), left) == (-1929, 40, 9, 1089)


def test_attach():
    """見せる前にバーを消す。設定で Windows のバーを選んでいれば何も付けない"""
    api = Api()
    f, ok = _opened(api)
    assert (ok, f.custom, f.failed, api.client_top) == (True, True, False, 0)
    api = Api()
    f, ok = _opened(api, native=True)
    assert (ok, f.custom, f.failed, api.proc) == (False, False, False, None)


def test_failures_keep_bar():
    """受け口を付けられない・付けてもバーが消えない・Windows の関数が無い時は、元のバーのまま（例外を出さない・命令も受けない）"""
    class Missing(Api):
        def SetWindowSubclass(self, *a):
            raise OSError('無い')
    for api in (Api(subclass=0), Api(obey=False), Missing()):
        f, ok = _opened(api)
        assert (ok, f.custom, f.failed) == (False, False, True)
        assert f.command('close') is False and api.posted == []
    f, _ = _opened(Api(obey=False))
    r = W.RECT(0, 0, 1000, 800)   # 消えなかった後も受け口は残る＝何もせず既定へ流す
    f._on_message(77, F.WM_NCCALCSIZE, 1, ctypes.addressof(r), 1, 0)
    assert r.top == 38


def test_commands():
    """画面から受けるのは決まった名前だけ。× は SC_CLOSE（タイトルバーの × と同じ道）・□ は最大化中なら元に戻す。つかむのはボタンを押している時だけ"""
    api = Api()
    f, _ = _opened(api)
    for bad in ('', 'destroy', 'CLOSE', None, 3, ['close'], {'a': 1}):
        assert f.command(bad) is False
    assert api.posted == []
    f.command('min')
    f.command('max')
    f.command('close')
    api.zoomed = True
    f.command('max')
    assert [p[:2] for p in api.posted] == [(0x112, 0xF020), (0x112, 0xF030), (0x112, 0xF060), (0x112, 0xF120)]
    api.posted.clear()
    api.zoomed = False
    f.command('drag')
    assert api.posted == [(0xC123, 2, 0)]
    api.posted.clear()
    api.proc(77, 0xC123, 2, 0, 1, 0)
    assert api.posted == [(F.WM_NCLBUTTONDOWN, 2, (7 << 16) | 0xFFFB)]   # バーをつかんだ事にする（座標は負でもよい）
    api.posted.clear()
    api.button = False
    api.proc(77, 0xC123, 2, 0, 1, 0)        # 離した後
    api.button, api.zoomed = True, True
    api.proc(77, 0xC123, 12, 0, 1, 0)       # 最大化中の上の端
    api.zoomed = False
    api.proc(77, 0xC123, 17, 0, 1, 0)       # 知らない場所
    assert api.posted == []


def test_restore_keeps_size():
    """最大化・最小化から戻る間の、WinForms からの大きさの変更（バーの分だけ伸びる）だけを無視する。ふだんの変更と、拡大率の違う画面へ戻る時は通す"""
    api = Api()
    _opened(api)
    seen, dpi = [], []

    def nested():   # 戻る処理の中で WinForms が SetBounds する
        p = F.WINDOWPOS(flags=0)
        api.proc(77, F.WM_WINDOWPOSCHANGING, 0, ctypes.addressof(p), 1, 0)
        return p.flags
    base = api.DefSubclassProc

    def dsp(h, m, w, lp):
        if m == F.WM_WINDOWPOSCHANGED:
            if dpi:
                api.proc(77, F.WM_DPICHANGED, 0, 0, 1, 0)
            seen.append(nested())
        return base(h, m, w, lp)
    api.DefSubclassProc = dsp

    def move(**kw):
        for k, v in kw.items():
            setattr(api, k, v)
        api.proc(77, F.WM_WINDOWPOSCHANGED, 0, 0, 1, 0)
    move()
    move(zoomed=True)
    move(zoomed=False)
    move()
    move(iconic=True)
    move(iconic=False)
    assert seen == [0, 0, 3, 0, 0, 3]   # 普通・最大化・戻す・普通・最小化・戻す
    assert nested() == 0
    seen.clear()
    dpi.append(1)
    move(zoomed=True)
    move(zoomed=False)
    assert seen == [0, 0]


def test_detach_and_destroy():
    """Windows のバーへ戻す（受け口は素通し）→ また消せる・窓が消える時は受け口を外す"""
    api = Api()
    f, _ = _opened(api)
    f.detach()
    assert (f.custom, api.client_top) == (False, 38) and f.command('close') is False
    assert f.attach() and api.client_top == 0
    api.proc(77, F.WM_NCDESTROY, 0, 0, 1, 0)
    assert (f.custom, f.hwnd, api.proc) == (False, None, None)


# ---------------------------------------------------------------- 画面との伝言と見張り
APP = 'http://127.0.0.1:8765'


class Event:
    def __init__(self):
        self.fns = []

    def __iadd__(self, f):
        self.fns.append(f)
        return self


def _linked(api=None, setting=None, monkeypatch=None):
    """偽の窓につないだ PageLink（見張りの流れは動かさず tick を手で呼ぶ）→ (link, api, 画面へ送った様子, 記録)"""
    api, sent, log = api or Api(), [], []
    link = F.create(setting, log.append)
    link.frame._api, link.frame.native = api, setting == 'windows'
    core = types.SimpleNamespace(PostWebMessageAsJson=lambda s: sent.append(json.loads(s)['anpWindow']))
    view = types.SimpleNamespace(CoreWebView2=core, WebMessageReceived=Event())
    form = _form()
    form.browser = types.SimpleNamespace(webview=view)
    link._ask = lambda: (link.send(), setattr(link, '_asked', True))
    link._watch = lambda: None
    win = types.SimpleNamespace(native=form, events=types.SimpleNamespace(before_show=Event()))
    link.install(win)
    for fn in win.events.before_show.fns:
        fn()
    link.app = APP
    return link, api, sent, log


def say(link, name, source=APP + '/#x'):
    link.receive(json.dumps([F.MARK, json.dumps(name), '']), source)


@pytest.fixture
def clean_filter():
    lg = logging.getLogger('pywebview')
    n = len(lg.filters)
    yield lg
    del lg.filters[n:]


def test_origin():
    assert F.origin('http://127.0.0.1:8765/?a=1#k=x') == APP
    assert [F.origin(x) for x in ('about:blank', '', None, 'file:///C:/x.html')] == ['', '', '', '']


def test_link_trusts_only_app_page(clean_filter):
    """伝言はアプリの画面（同じオリジン）からだけ。起動の表示（about:blank）は、アプリの画面が出るまで。よそのページ・リプレイの番号・形の違う物は無視"""
    link, api, sent, _ = _linked()
    say(link, 'min', 'about:blank')
    assert [p[1] for p in api.posted] == [0xF020]
    api.posted.clear()
    for src in ('http://127.0.0.1:8766/', 'http://localhost:8765/', 'http://127.0.0.1:8785/blreplay/', 'https://example.com/', 'http://127.0.0.1:8765.evil.example/',
                'http://user@evil.example/#http://127.0.0.1:8765', 'file:///C:/a.html', ''):
        say(link, 'close', src)
        say(link, 'hello', src)
    assert api.posted == [] and sent == []
    say(link, 'close')
    assert [p[1] for p in api.posted] == [0xF060]
    api.posted.clear()
    say(link, 'close', 'about:blank')   # アプリの画面が出た後は、起動の表示の物も受けない
    for text in ('"FilesDropped"', '[]', '{}', 'x', '["anpWindow"]', '["anpWindow","x",""]', '["other","\\"close\\"",""]', '["anpWindow",7,""]', '["anpWindow","{\\"a\\":1}",""]'):
        link.receive(text, APP + '/')
    for name in ('destroy', 'eval', None, 5):
        say(link, name)
    assert api.posted == []


def test_link_state_and_log_filter(clean_filter):
    """読み込んだ画面が聞くと今の様子を返す（最大化したまま最小化している間も max）。pywebview の「無い関数」の記録はこの伝言の分だけ除く"""
    link, api, sent, _ = _linked()
    say(link, 'hello')
    api.zoomed = True
    say(link, 'hello')
    api.zoomed, api.iconic, api.was_max = False, True, True
    say(link, 'hello')
    assert sent == [{'custom': True, 'max': False}, {'custom': True, 'max': True}, {'custom': True, 'max': True}]

    def rec(msg, *a):
        return clean_filter.filter(logging.LogRecord('pywebview', 40, '', 0, msg, a, None))
    assert not rec('Function %s() does not exist', 'anpWindow') and rec('Function %s() does not exist', 'other')


def test_link_native_setting(clean_filter):
    """設定 titlebar=windows は前の枠のまま（様子は custom なし・命令も受けない）。知らない値・無しは消す"""
    link, api, sent, _ = _linked(setting='windows')
    say(link, 'hello')
    say(link, 'here')
    say(link, 'close')
    assert sent == [{'custom': False, 'max': False}] and api.posted == [] and api.proc is None
    if sys.platform == 'win32':
        assert [F.create(x).frame.native for x in ('windows', ' Windows ', None, '', 'custom', 1)] == [True, True, False, False, False, False]


def test_link_broken_page_gets_windows_bar(clean_filter):
    """見張り: 返事が続けて無ければ Windows のタイトルバーに戻し、返事が来たら消し直す。最初の画面は早め・最小化の間と標準の確かめの間は数えない"""
    link, api, sent, log = _linked()
    link.tick()
    assert link.frame.custom                       # 1 回目（起動して 2 秒）
    link.tick()
    assert not link.frame.custom and api.client_top == 38 and link.falls == 1
    say(link, 'here')                              # 遅れて画面が出た
    assert link.frame.custom and api.client_top == 0 and sent[-1]['custom'] is True
    for _ in range(20):
        link.tick()
        say(link, 'here')
    assert link.falls == 1
    link.tick()                                    # 様子を送った
    for i in range(F.MISS - 1):
        link.tick()
        assert link.frame.custom, i
    link.tick()
    assert not link.frame.custom and link.falls == 2
    say(link, 'here')
    api.iconic = True
    for _ in range(20):
        link.tick()
    api.iconic = False
    say(link, 'dialog')
    for _ in range(20):
        link.tick()
    assert link.frame.custom and link.falls == 2
    link._hold = 0.0                               # 確かめを出したまま画面が落ちた（待つ長さが切れた）
    for _ in range(F.MISS + 1):
        link.tick()
    assert not link.frame.custom and link.falls == 3
    assert sum('戻した' in x for x in log) == 3 and sum('消し直した' in x for x in log) == 2


def test_link_without_webview_keeps_windows_bar(clean_filter):
    """画面との口を作れなければ、元のタイトルバーのまま開く（閉じられない窓を作らない）"""
    log = []
    link = F.create(None, log.append)
    api = link.frame._api = Api()
    link.frame.native = False
    form = _form()   # browser が無い（pywebview の作りが変わった）
    win = types.SimpleNamespace(native=form, events=types.SimpleNamespace(before_show=Event()))
    link.install(win)
    win.events.before_show.fns[0]()
    assert (link.frame.custom, link.frame.failed, api.client_top) == (False, True, 38) and '口を作れない' in log[-1]


def test_fit_moves_only_when_outside():
    api = Api()
    api.rect = (128, 128, 128 + 3858, 128 + 2118)
    f, _ = _opened(api)
    f.fit()
    assert api.moved == [(-9, 0, 3858, 2109)]
    api.moved.clear()
    api.rect = (128, 128, 1629, 1079)
    f.fit()
    api.zoomed = True
    f.fit()
    assert api.moved == []


# ---------------------------------------------------------------- 大きさの覚え（window.json）
def test_geometry():
    """閉じる時の大きさ: 最大化・最小化の間は元に戻した時の物"""
    api = Api()
    api.rect, api.normal = (100, 50, 1601, 1001), (0, 0, 1251, 801)
    assert F.geometry(77, api) == (1501, 951, False)
    api.zoomed = True
    assert F.geometry(77, api) == (1251, 801, True)
    api.zoomed, api.iconic = False, True
    assert F.geometry(77, api) == (1251, 801, False)
    api.was_max = True
    assert F.geometry(77, api) == (1251, 801, True)


@pytest.mark.parametrize('scale', (1, 1.25, 1.5, 1.75, 2))
def test_window_json_stable(tmp_path, monkeypatch, scale):
    """前の版の覚え（max が無い）も読める。開いて閉じるのをくり返しても大きさがずれない（pywebview は int(論理 × 倍率) で開く）"""
    monkeypatch.setenv(desktop.DIR_ENV, str(tmp_path))
    d = desktop.Desktop(None, 1)
    d.win = types.SimpleNamespace(native=_form())
    f = tmp_path / 'window.json'
    f.write_text('{"w": 1303, "h": 777}', encoding='utf-8')
    assert d._size() == (1303, 777, False)
    monkeypatch.setattr(desktop.ctypes, 'windll', types.SimpleNamespace(user32=types.SimpleNamespace(
        GetDpiForWindow=lambda h: int(96 * scale), SystemParametersInfoW=lambda *a: 0)), raising=False)
    got = []
    px = (int(1303 * scale) + 1, int(777 * scale) + 1)   # 手で 1px 広げた
    for _ in range(6):
        monkeypatch.setattr(F, 'geometry', lambda h, px=px: (*px, True))
        d._remember_size()
        w, h, zoomed = d._size()
        assert zoomed is True
        got.append((w, h))
        px = (int(w * scale), int(h * scale))
    assert len(set(got)) == 1, got
    assert abs(got[0][0] - 1303) <= 1 and abs(got[0][1] - 777) <= 1
    f.write_text('{"w": 10, "h": "x"}', encoding='utf-8')
    assert d._size()[2] is False


# ---------------------------------------------------------------- 起動の表示・画面の部品
def test_splash_has_buttons(monkeypatch):
    """起動の表示（と起動の失敗の画面）にも ─ □ × とつかむ所がある・題は今の言語（字は閉じ込める）・部品を読めなければ出さない"""
    monkeypatch.setattr(desktop, 'T', lambda key, default, **v: {'win.min': 'Mini"><b>', 'ui.close': 'Close'}.get(key, default))
    h = desktop.splash_html(0)
    assert re.findall(r'data-win="(\w+)" title="([^"]*)"', h) == [('min', 'Mini&quot;&gt;&lt;b&gt;'), ('max', '最大化'), ('restore', '元に戻す'), ('close', 'Close')]
    assert 'chrome.webview' in h and '#winBtns{position:fixed' in h and '<div id="top">' in h and '@WIN' not in h
    assert "classList.add('fail')" in h and "body.className" not in h   # 失敗の表示が body の winBar を消さない
    for v in set(re.findall(r'var\((--[a-zA-Z0-9-]+)\)', (STATIC / 'winbar.css').read_text(encoding='utf-8'))) - {'--lock'}:
        assert re.search(re.escape(v) + r'\s*:', h), v   # 起動の表示には app.css が無い
    monkeypatch.setattr(desktop, 'APP_DIR', ROOT / 'no-such-dir')
    assert desktop.winbar_html() == ('', '') and '@WIN' not in desktop.splash_html(0)


def test_page_parts():
    """─ □ × は body の頭（どのモジュールより先）・画面のどの重なりよりも上・色は変数"""
    h = (STATIC / 'index.html').read_text(encoding='utf-8')
    body = h.index('<body>')
    assert body < h.index('<!--winbar:begin-->') < h.index('/static/js/winbar.js') < h.index('<header id="top">') < h.index('/static/js/main.js"')
    assert h.index('/static/js/i18n-boot.js') < body and '/static/winbar.css' in h[:body]
    css = (STATIC / 'winbar.css').read_text(encoding='utf-8')
    btn, top = (int(re.search(sel + r'\{[^}]*z-index:(\d+)', css)[1]) for sel in ('#winBtns', '#winTop'))
    other = [int(z) for f in [*STATIC.glob('*.css'), *(STATIC / 'js').glob('*.js'), STATIC / 'index.html'] if f.name != 'winbar.css'
             for z in re.findall(r'z-index:\s*(\d+)', f.read_text(encoding='utf-8'))]
    assert btn > top > max(other)
    assert not re.search(r'#[0-9a-fA-F]{3,8}\b', re.sub(r'/\*.*?\*/', '', css, flags=re.S).replace('--winClose:#c42b1c', '')), '色は変数で'
    js = (STATIC / 'js' / 'winbar.js').read_text(encoding='utf-8')
    assert f"MARK = '{F.MARK}'" in js and 'import ' not in js


def test_no_js_api():
    """窓のアプリは pywebview の js_api（どのページからも呼べる口）を足さない"""
    src = (ROOT / 'app' / 'desktop.py').read_text(encoding='utf-8')
    assert 'js_api' not in src and '.expose(' not in src


# ---------------------------------------------------------------- 閉じる
def test_close_when_page_is_stuck():
    """画面が固まって evaluate_js が戻らなくても、保存の手順は時間で終わる（前は × を押しても閉じられなかった）"""
    import threading
    import time
    ev = threading.Event()
    d = desktop.Desktop(None, 1)
    d.win = types.SimpleNamespace(evaluate_js=lambda code: ev.wait(20), events=types.SimpleNamespace(loaded=types.SimpleNamespace(is_set=lambda: True)))
    t = time.time()
    ok, why = d.save_page(timeout=0.3)
    assert not ok and '終わらなかった' in why and time.time() - t < 10
    ev.set()

    def boom(code):
        raise RuntimeError('x')
    d.win.evaluate_js = boom
    assert d.save_page(timeout=0.3) == (False, 'RuntimeError: x')
    seen = iter([1, None, 'nothing'])
    d.win.evaluate_js = lambda code: next(seen)
    assert d.save_page(timeout=20)[0] is True


def test_server_backlog():
    """同時の接続が多くても切られない（既定の 5 では、画面の CSS・key.js を読めないことがあった）"""
    assert desktop.ExclusiveServer.request_queue_size >= 128
