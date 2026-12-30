# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""本物の窓でタイトルバーを消した窓の大きさ・戻り方・閉じ方を測る（app/window_frame.py・static/js/winbar.js・desktop.py の窓の所・pywebview の版を
変えた時に手で流す・pytest からは流れない）。

  .venv/Scripts/python.exe tools/window_check.py                全部（3 分ほど）
  .venv/Scripts/python.exe tools/window_check.py first hung      その場面だけ
  … --here                                                      見える窓で（既定は見えない別のデスクトップ）
  … --keep 場所                                                 作業の場所と記録をここに残す

- 窓は Windows の別のデスクトップ（CreateDesktop）に出す＝使っている人の画面に出ない・前面もフォーカスも取らない。マウスとキーボードは動かさない
  （窓へのメッセージと、画面の中のボタンの click だけ）。つかむ手触り・画面の端へのスナップ・拡大率の違う画面は手で確かめる（docs/開発メモ）。
- 場面ごとに app/desktop.py の main() を子のプロセスで動かす。設定・作業の場所・LOCALAPPDATA・窓の覚えは一時フォルダ＝利用者の物に触らない。
終了コード: 0＝全部合格・1＝失敗あり"""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes as W
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8788          # 子のアプリの番号（使われていれば desktop.py が空いている番号にする）
CASES = ['first', 'again', 'maxed', 'oldmax', 'native', 'broken', 'bootfail', 'hung', 'crash', 'outside', 'nocss', 'dialog', 'mouse', 'stop']


# ---------------------------------------------------------------- 別のデスクトップで動かす
class STARTUPINFOW(ctypes.Structure):
    _fields_ = [('cb', W.DWORD), ('r', W.LPWSTR), ('desk', W.LPWSTR), ('title', W.LPWSTR), *[(n, W.DWORD) for n in ('x', 'y', 'cx', 'cy', 'ccx', 'ccy', 'fill', 'flags')],
                ('show', W.WORD), ('cb2', W.WORD), ('r2', ctypes.c_void_p), ('i', W.HANDLE), ('o', W.HANDLE), ('e', W.HANDLE)]


class PROCESSINFO(ctypes.Structure):
    _fields_ = [('p', W.HANDLE), ('t', W.HANDLE), ('pid', W.DWORD), ('tid', W.DWORD)]


def run_apart(cmd, out, timeout, env, desk='anp-window-check'):
    """cmd を別のデスクトップで動かして終わるまで待つ（出力は out のファイルへ）→ 終了コード（時間切れは自分が起こした物だけ止めて 124）"""
    import msvcrt
    k, u = ctypes.WinDLL('kernel32', use_last_error=True), ctypes.WinDLL('user32', use_last_error=True)
    u.CreateDesktopW.argtypes, u.CreateDesktopW.restype = [W.LPCWSTR, W.LPCWSTR, ctypes.c_void_p, W.DWORD, W.DWORD, ctypes.c_void_p], W.HANDLE
    u.CloseDesktop.argtypes = [W.HANDLE]
    k.CreateProcessW.argtypes = [W.LPCWSTR, W.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, W.BOOL, W.DWORD, ctypes.c_void_p, W.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
    k.WaitForSingleObject.argtypes, k.TerminateProcess.argtypes = [W.HANDLE, W.DWORD], [W.HANDLE, W.UINT]
    k.GetExitCodeProcess.argtypes, k.CloseHandle.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)], [W.HANDLE]
    d = u.CreateDesktopW(desk, None, None, 0, 0x10000000, None)
    if not d:
        raise ctypes.WinError(ctypes.get_last_error())
    with open(out, 'wb') as f, open(os.devnull, 'rb') as nul:
        ho, hi = msvcrt.get_osfhandle(f.fileno()), msvcrt.get_osfhandle(nul.fileno())
        for h in (ho, hi):
            os.set_handle_inheritable(h, True)
        si, pi = STARTUPINFOW(cb=ctypes.sizeof(STARTUPINFOW), desk='WinSta0\\' + desk, flags=0x100, i=hi, o=ho, e=ho), PROCESSINFO()
        block = ctypes.create_unicode_buffer(''.join(f'{a}={b}\0' for a, b in sorted(env.items(), key=lambda x: x[0].upper())) + '\0')
        if not k.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd)), None, None, True, 0x400 | 0x08000000, block, None,
                                ctypes.byref(si), ctypes.byref(pi)):
            raise ctypes.WinError(ctypes.get_last_error())
        late = k.WaitForSingleObject(pi.p, int(timeout * 1000)) != 0
        if late:
            k.TerminateProcess(pi.p, 124)
            k.WaitForSingleObject(pi.p, 5000)
        code = W.DWORD()
        k.GetExitCodeProcess(pi.p, ctypes.byref(code))
        k.CloseHandle(pi.p)
        k.CloseHandle(pi.t)
    u.CloseDesktop(d)
    return 124 if late else code.value


# ---------------------------------------------------------------- 子: アプリを動かして測る
def child(case, port, shot):
    sys.path[:0] = [str(ROOT), str(ROOT / 'app')]
    import desktop
    import webview
    import window_frame
    out = {'steps': {}, 'case': case}
    T0 = time.time()
    u = ctypes.WinDLL('user32')
    u.GetDpiForWindow.argtypes = u.IsZoomed.argtypes = u.IsIconic.argtypes = u.IsWindow.argtypes = [W.HWND]
    u.GetWindowRect.argtypes = u.GetClientRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
    u.ClientToScreen.argtypes = [W.HWND, ctypes.POINTER(W.POINT)]
    u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [W.HWND, W.DWORD], W.HANDLE
    u.GetMonitorInfoW.argtypes = [W.HANDLE, ctypes.c_void_p]
    u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    if case == 'broken':   # 受け口を付けられなかった事にする
        class Broken(window_frame._Api):
            def __init__(self):
                super().__init__()
                self.SetWindowSubclass = lambda *a: 0
        window_frame._Api = Broken
    if case == 'bootfail':
        def boom(self, server):
            raise RuntimeError('確かめ用のわざとの失敗')
        desktop.Desktop._make_server = boom
    seen_splash = threading.Event()
    if case == 'first':        # 起動の表示を測り終わるまで、アプリの画面へ移らない（ふだんは 1 秒足らずで移る）
        make_server = desktop.Desktop._make_server

        def slow(self, server):
            seen_splash.wait(20)
            return make_server(self, server)
        desktop.Desktop._make_server = slow
    asked = out['asked'] = []
    desktop.Desktop.ask_box = lambda self, msg: asked.append(msg) or True   # 「それでも終わりますか？」は OK（窓を出さない）
    box = {}
    init = desktop.Desktop.__init__

    def init2(self, *a, **k):
        init(self, *a, **k)
        box['app'] = self
    desktop.Desktop.__init__ = init2

    def measure(h):
        a, b, p = W.RECT(), W.RECT(), W.POINT(0, 0)
        u.GetWindowRect(h, a)
        u.GetClientRect(h, b)
        u.ClientToScreen(h, p)
        return {'window': [a.left, a.top, a.right, a.bottom], 'client': [p.x, p.y, p.x + b.right, p.y + b.bottom]}
    JS = ("(() => { const b = document.getElementById('winBtns'), r = b ? b.getBoundingClientRect() : {width: 0};"
          " return {bar: document.body.classList.contains('winBar'), max: document.body.classList.contains('winMax'), w: innerWidth, h: innerHeight, dpr: devicePixelRatio,"
          " btn: r.width ? [r.right, r.top, r.width, r.height] : null, splash: !!window.__fail}; })()")

    def drive(app):
        step, win = out['steps'], app.win
        h = int(win.native.Handle.ToInt64())
        out['hwnd'] = h

        def js(code, sec=8):
            return app.js_within(code, sec)[1]

        def until(fn, sec, what):
            t = time.time()
            while time.time() - t < sec:
                if fn():
                    return round(time.time() - t, 1)
                time.sleep(.1)
            raise TimeoutError(what)

        def snap(name, page=True):
            step[name] = {**measure(h), 'zoomed': bool(u.IsZoomed(h)), 't': round(time.time() - T0, 1), 'js': js(JS) if page else None}
            return step[name]

        def press(k, wait=.9):
            js(f"document.querySelector('#winBtns [data-win={k}]').click()")
            time.sleep(wait)

        def syscmd(c, wait=.9):
            u.PostMessageW(h, 0x112, c, 0)
            time.sleep(wait)

        def bar_back(sec):   # Windows のタイトルバーが出るまで
            return until(lambda: (lambda m: m['client'][1] - m['window'][1] > 20)(measure(h)), sec, 'Windows のタイトルバーが出ない')

        def bar_gone(sec):
            return until(lambda: (lambda m: m['client'][1] == m['window'][1])(measure(h)), sec, 'タイトルバーが消えない')

        def cdp():
            import urllib.request
            sys.path.insert(0, str(ROOT / 'tools' / 'dist'))
            import checkset
            dbg = webview.settings['REMOTE_DEBUGGING_PORT']
            ts = json.loads(urllib.request.urlopen(f'http://127.0.0.1:{dbg}/json/list', timeout=5).read())
            return checkset._WS(next(t for t in ts if t['type'] == 'page')['webSocketDebuggerUrl'])

        def close():
            box['t_close'] = time.time()
            if app.link.frame.custom and case != 'hung':
                js("document.querySelector('#winBtns [data-win=close]').click()", 3)
            else:
                syscmd(0xF060, 0)
        try:
            win.events.loaded.wait(60)
            if case in ('first', 'bootfail'):   # 起動の表示にもボタンがある
                time.sleep(.3)
                out['splash'] = js(JS)
                seen_splash.set()
            if case == 'bootfail':
                until(lambda: app.painted == app.fail and app.fail, 20, '失敗の表示')
                time.sleep(.5)
                snap('open')
                if shot:
                    grab(h, step['open']['window'], os.path.join(shot, 'bootfail.png'))
                press('max')
                snap('max')
                press('restore')
                snap('back')
                return close()
            until(lambda: app.app_page and js("window.anpBoot && anpBoot.stage") == 'done', 90, '起動')
            time.sleep(.8)
            t = ctypes.create_unicode_buffer(200)
            u.GetWindowTextW(h, t, 200)
            out['title'], out['dpi'] = t.value, u.GetDpiForWindow(h)

            class MI(ctypes.Structure):
                _fields_ = [('n', W.DWORD), ('mon', W.RECT), ('work', W.RECT), ('f', W.DWORD)]
            mi = MI(ctypes.sizeof(MI))
            u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi))
            out['work'] = [mi.work.left, mi.work.top, mi.work.right, mi.work.bottom]
            snap('open')
            if shot and case in ('first', 'native'):
                grab(h, step['open']['window'], os.path.join(shot, case + '.png'))
            if case == 'first':
                for i in range(4):
                    press('max')
                    snap(f'max{i}')
                    press('restore')
                    snap(f'back{i}')
                press('min')
                out['min'] = bool(u.IsIconic(h))
                time.sleep(12)   # 最小化の間は見張りが数えない
                out['min_falls'] = app.link.falls
                syscmd(0xF120)
                snap('frommin')
                press('max')
                press('min', 5)                  # 最小化の間に様子が届いても、最大化の印は変わらない
                syscmd(0xF120)
                snap('minmax')
                press('restore')
                snap('minmaxback')
                app.link.frame.command('drag')   # ボタンを押していない＝動かない
                time.sleep(.4)
                snap('drag')
                js("location.reload(); 1")
                time.sleep(3)
                until(lambda: js("window.anpBoot && anpBoot.stage") == 'done', 30, '読み込み直し')
                snap('reload')
                app.link.frame.detach()          # 見張りが戻した形 → 画面の返事で消し直す
                time.sleep(.05)
                snap('detach', page=False)
                bar_gone(5)
                time.sleep(.5)
                snap('again')
                press('max')
                app.link.frame.detach()
                time.sleep(3.5)
                snap('maxagain')
                press('restore')
                snap('maxagainback')
                out['falls'] = app.link.falls
            if case == 'again':
                press('max')
                snap('max')
                press('min')                     # 最大化したまま最小化して閉じる
                syscmd(0xF060, 0)
                box['t_close'] = time.time()
                return
            if case == 'maxed':
                press('restore')
                snap('back')
            if case == 'hung':
                threading.Thread(target=lambda: win.evaluate_js("setTimeout(() => { const t = Date.now(); while (Date.now() - t < 14000); }, 50); 1"), daemon=True).start()
                out['back_sec'] = bar_back(14)
                snap('fell', page=False)
                out['gone_sec'] = bar_gone(12)
                time.sleep(.6)
                snap('recovered')
                threading.Thread(target=lambda: win.evaluate_js("setTimeout(() => { while (true); }, 50); 1"), daemon=True).start()
                bar_back(14)
            if case == 'crash':
                ws = cdp()

                def kill():
                    try:
                        ws.call('Page.crash')
                    except Exception:   # noqa: BLE001  （落ちたので切れる）
                        pass
                threading.Thread(target=kill, daemon=True).start()
                out['back_sec'] = bar_back(16)
                snap('fell', page=False)
            if case == 'outside':                # よそのオリジンのページが窓を閉じよう・動かそうとする
                from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

                class H(BaseHTTPRequestHandler):
                    def do_GET(self):
                        b = (b"<body>other<script>const s = n => chrome.webview.postMessage(['anpWindow', JSON.stringify(n), '']);"
                             b"s('hello'); s('here'); s('max'); s('min'); s('close'); setInterval(() => { s('here'); s('close'); }, 300)</script>")
                        self.send_response(200)
                        self.send_header('Content-Type', 'text/html')
                        self.send_header('Content-Length', str(len(b)))
                        self.end_headers()
                        self.wfile.write(b)

                    def log_message(self, *a):
                        pass
                srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                win.evaluate_js(f"location.href = 'http://127.0.0.1:{srv.server_address[1]}/'; 1")
                out['back_sec'] = bar_back(16)
                time.sleep(2.5)
                snap('fell', page=False)
                out['alive'] = bool(u.IsWindow(h)) and not app.closing and not u.IsZoomed(h) and not u.IsIconic(h)
            if case == 'nocss':                  # 画面の部品（winbar.css・winbar.js）を読めなかった
                ws = cdp()
                ws.call('Network.enable')
                ws.call('Network.setCacheDisabled', cacheDisabled=True)
                for i, f in enumerate(('winbar.css', 'winbar.js')):
                    ws.call('Network.setBlockedURLs', urls=[f'*{f}*'])
                    ws.call('Page.reload')
                    bar_back(16)
                    time.sleep(5)                # 出し入れをくり返さない
                    snap(f'fell{i}')
                ws.call('Network.setBlockedURLs', urls=[])
                ws.call('Page.reload')
                bar_gone(12)
                time.sleep(1)
                snap('after')
            if case == 'mouse':                  # 画面の中のマウス（CDP＝本物のマウスは動かさない）→ 窓に届いた頼み
                ws, got = cdp(), []
                cmd0 = app.link.frame.command
                app.link.frame.command = lambda n: got.append(n) or cmd0(n)

                def ev(kind, x, y, n=1, held=True):
                    ws.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', buttons=1 if held else 0, clickCount=n)

                def click(x, y, n=1):
                    ev('mousePressed', x, y, n)
                    ev('mouseReleased', x, y, n, False)

                def drag(x, y, dx=60, dy=30):
                    ev('mousePressed', x, y)
                    for k in (.2, .5, 1):
                        ev('mouseMoved', x + dx * k, y + dy * k)
                    ev('mouseReleased', x + dx, y + dy, 1, False)
                    time.sleep(.3)

                def at(sel):
                    return js("(s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })(" + json.dumps(sel) + ')')

                def took(name):
                    time.sleep(.4)
                    step[name] = list(got)
                    got.clear()
                js("document.querySelectorAll('.modal').forEach(m => { m.style.display = 'none'; }); 1")   # 準備の窓（作業の場所が空なので自分で開く）
                logo, gap = at('.logo'), at('#genState')
                click(*gap)
                took('click')
                drag(*gap)
                took('drag')
                drag(*logo)
                took('logo')
                for sel in ('#songBtn', '#viewDiff', '#updBtn'):
                    p = at(sel)
                    ev('mousePressed', *p)
                    ev('mouseMoved', p[0] + 5, p[1] + 60)
                    ev('mouseReleased', p[0] + 5, p[1] + 60, 1, False)
                    ws.call('Input.dispatchKeyEvent', type='keyDown', key='Escape', code='Escape', windowsVirtualKeyCode=27)
                took('controls')
                click(200, 1)
                click(3, 1)
                took('top')
                click(*gap, 1)
                click(*gap, 2)
                took('dbl')
                step['zoomed'] = bool(u.IsZoomed(h))
                click(*at('#winBtns [data-win=restore]'))
                took('restore')
                shown = "(() => { const m = document.getElementById('suDlg'); return !!m && getComputedStyle(m).display !== 'none'; })()"
                click(*at('#setupBtn'))
                time.sleep(1.2)
                step['modal'] = js(shown)
                drag(300, 20)                    # 暗い覆いの、上の列の高さ（下のボタンは押せない・窓は閉じない）
                click(300, 20)
                took('cover')
                step['modal2'] = js(shown)
                p = at('#winBtns [data-win=min]')
                click(*p)
                took('min')
                step['iconic'] = bool(u.IsIconic(h))
                syscmd(0xF120)
                box['t_close'] = time.time()
                click(*at('#winBtns [data-win=close]'))   # 窓（モーダル）が開いたまま ×
                return
            if case == 'dialog':                 # 標準の確かめを 14 秒出したままでも、枠は変わらない
                ws = cdp()
                ws.call('Page.enable')
                threading.Thread(target=lambda: win.evaluate_js("setTimeout(() => { window.ans = confirm('確かめ用'); }, 50); 1"), daemon=True).start()
                time.sleep(14)
                snap('while', page=False)
                out['falls'] = app.link.falls
                ws.call('Page.handleJavaScriptDialog', accept=True)
                time.sleep(3)
                snap('after')
                out['ans'] = js('window.ans')
            if case == 'stop':                   # サーバーが先に止まる → 窓も閉じる
                box['t_close'] = time.time()
                app.srv.shutdown()
                return
            time.sleep(.3)
            close()
        except Exception as e:   # noqa: BLE001
            import traceback
            out['error'] = repr(e) + ' ' + traceback.format_exc()[-900:]
            app.allow_close = True
            u.PostMessageW(h, 0x10, 0, 0)

    make = webview.create_window

    def create(*a, **k):
        win = make(*a, **k)
        win.events.shown += lambda: threading.Thread(target=drive, args=(box['app'],), daemon=True).start()
        return win
    webview.create_window = create
    if case in ('crash', 'dialog', 'nocss', 'mouse'):
        webview.settings['REMOTE_DEBUGGING_PORT'] = desktop.free_port(port + 40)
    install = window_frame.PageLink.install

    def install2(self, w):
        install(self, w)
        w.events.before_show += lambda window: out.update(before_show=measure(int(window.native.Handle.ToInt64())))   # バーを消した後に測る
    window_frame.PageLink.install = install2
    threading.Timer(150, lambda: os._exit(3)).start()   # 止まった時の逃げ道（自分だけを終わらせる）
    code = desktop.main(['--port', str(port)])
    out['exit'], out['close_sec'] = code, round(time.time() - box.get('t_close', time.time()), 1)
    print('RESULT ' + json.dumps(out, ensure_ascii=False), flush=True)
    os._exit(0)


def grab(hwnd, rect, path):
    """窓に自分を描かせて残す（PrintWindow。画面を写さない＝上に重なった物・ロック画面が写らない）"""
    import clr
    clr.AddReference('System.Drawing')
    from System.Drawing import Bitmap, Graphics
    left, top, right, bottom = rect
    bmp = Bitmap(right - left, bottom - top)
    g = Graphics.FromImage(bmp)
    dc = g.GetHdc()
    pw = ctypes.WinDLL('user32').PrintWindow
    pw.argtypes = [W.HWND, W.HDC, W.UINT]
    pw(hwnd, int(dc.ToInt64()), 2)   # PW_RENDERFULLCONTENT
    g.ReleaseHdc(dc)
    bmp.Save(path)


# ---------------------------------------------------------------- 親: 順に開いて比べる
def main():
    ap = argparse.ArgumentParser(description='本物の窓でタイトルバーを消した窓を測る')
    ap.add_argument('cases', nargs='*', help=f'場面（既定は全部）: {" ".join(CASES)}')
    ap.add_argument('--port', type=int, default=PORT)
    ap.add_argument('--here', action='store_true', help='見える窓で（使っている人の画面に出る）')
    ap.add_argument('--keep', help='作業の場所と記録をここに残す')
    ap.add_argument('--child', nargs=3, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.child:
        return child(a.child[0], int(a.child[1]), a.child[2])
    cases = a.cases or CASES
    bad = []

    def ok(cond, name, detail=''):
        print(('OK   ' if cond else '失敗 ') + name + (f'  {detail}' if detail else ''), flush=True)
        if not cond:
            bad.append(name)

    with tempfile.TemporaryDirectory(prefix='anp_win_', ignore_cleanup_errors=True) as tmp:
        d = Path(a.keep or tmp).resolve()
        for x in ('work/out', 'work/cache', 'lad', 'shared', 'desk'):
            (d / x).mkdir(parents=True, exist_ok=True)
        cfg, wj = d / 'config.json', d / 'desk' / 'window.json'

        def conf(**kw):
            cfg.write_text(json.dumps({'work_dir': str(d / 'work'), 'setup_done': True, 'update_check': False, 'lang': 'ja', **kw}, ensure_ascii=False), encoding='utf-8')
        env = {k: v for k, v in os.environ.items() if not k.startswith(('AUTOMAP_', 'WEBVIEW2_'))}
        env.update(AUTOMAP_CONFIG=str(cfg), LOCALAPPDATA=str(d / 'lad'), AUTOMAP_DESKTOP_DIR=str(d / 'desk'), AUTOMAP_SEP_SHARED=str(d / 'shared'),
                   PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1', AUTOMAP_SINGLE_QUIET='1')
        conf()

        def run(case, wins=None):
            if wins:   # 前に閉じた時の覚え（None＝前の場面が書いた物のまま）
                wj.write_text(json.dumps(wins), encoding='utf-8')
            log = d / f'{case}.txt'
            cmd = [sys.executable, str(Path(__file__).resolve()), '--child', case, str(a.port), str(a.keep and d or '')]
            if a.here:
                with open(log, 'wb') as f:
                    code = subprocess.run(cmd, env=env, stdout=f, stderr=f, timeout=180, creationflags=subprocess.CREATE_NO_WINDOW).returncode
            else:
                code = run_apart(cmd, log, 180, env)
            text = log.read_text(encoding='utf-8', errors='replace')
            line = next((x for x in text.splitlines() if x.startswith('RESULT ')), None)
            r = json.loads(line[7:]) if line else {'error': f'終了 {code} {text[-900:]}'}
            ok('error' not in r, f'{case}: 動いて閉じる', r.get('error', '') or f'閉じるのに {r["close_sec"]} 秒')
            r['log'] = text
            return None if 'error' in r else r

        def saved():
            return json.loads(wj.read_text(encoding='utf-8'))

        def has_bar(s):   # Windows のタイトルバーがある
            return s['client'][1] - s['window'][1] > 20

        def size(s):   # 置く場所は Windows が決める（窓ごとに少しずつずれる）＝覚えるのは大きさだけ
            left, top, right, bottom = s['window']
            return right - left, bottom - top
        start = {'w': 1201, 'h': 761}
        base = d / 'base.json'
        if 'first' in cases:
            r = run('first', start)   # 前の版の形（max が無い）
            if r:
                s, o = r['steps'], r['steps']['open']
                base.write_text(json.dumps(o), encoding='utf-8')
                print(f"     拡大率 {r['dpi']}dpi・窓 {o['window']}・中身 {o['client']}・作業領域 {r['work']}・題 {r['title']}")
                ok(r['before_show']['client'][1] == r['before_show']['window'][1], '見せる前にバーが消えている', str(r['before_show']))
                ok(r.get('splash') and r['splash']['bar'] and r['splash']['splash'] and r['splash']['btn'], '起動の表示に ─ □ × がある', str(r.get('splash')))
                ok(not has_bar(o) and o['js']['bar'], 'バーが消えてボタンが出る')
                ok(o['client'][0] > o['window'][0] and o['client'][2] < o['window'][2] and o['client'][3] < o['window'][3], '左右と下の枠は残る')
                ok(abs(o['js']['h'] * o['js']['dpr'] - (o['client'][3] - o['client'][1])) <= 2, '画面が中身いっぱいに広がる', str(o['js']))
                ok(o['js']['btn'] and abs(o['js']['btn'][0] - o['js']['w']) < 1 and o['js']['btn'][1] == 0, '× が右上の隅にある', str(o['js']['btn']))
                for k in [k for k in s if k.startswith('max') and k[3:].isdigit()] + ['minmax', 'maxagain']:
                    ok(s[k]['client'] == r['work'] and s[k]['js']['max'], f'最大化（{k}）が作業領域にぴったり', f"{s[k]['client']} / {r['work']}")
                for k in [k for k in s if k.startswith('back')] + ['frommin', 'minmaxback', 'drag', 'reload', 'again', 'maxagainback']:
                    ok(s[k]['window'] == o['window'] and not s[k]['js']['max'] and not has_bar(s[k]) and s[k]['js']['bar'], f'元の大きさ・位置（{k}）', str(s[k]['window']))
                ok(r['min'] and r['min_falls'] == 0, '最小化できる・最小化の間に見張りが戻さない')
                ok(has_bar(s['detach']) and s['detach']['window'] == o['window'], '見張りが戻すと Windows のタイトルバーになる（窓の大きさは同じ）', str(s['detach']['client']))
                ok(r['falls'] == 0, '動いている間に見張りが間違って戻さない', str(r['falls']))
                ok(saved() == {**start, 'max': False}, '閉じた時の記録が開いた時と同じ', str(saved()))
        o = json.loads(base.read_text(encoding='utf-8')) if base.exists() else None
        if 'again' in cases and o:
            r = run('again')
            if r:
                ok(size(r['steps']['open']) == size(o), '開き直して同じ大きさ', str(r['steps']['open']['window']))
                ok(saved() == {**start, 'max': True}, '最大化したまま（最小化して）閉じた記録', str(saved()))
        if 'maxed' in cases and o:
            r = run('maxed', {**start, 'max': True})
            if r:
                ok(r['steps']['open']['client'] == r['work'] and r['steps']['open']['js']['max'], '最大化で開く', str(r['steps']['open']['client']))
                ok(size(r['steps']['back']) == size(o), '最大化で開いてから戻すと、前の大きさ', str(r['steps']['back']['window']))
        if 'oldmax' in cases:
            r = run('oldmax', {'w': 3999, 'h': 2999})   # 前の版で最大化したまま閉じた記録（画面より大きい）
            if r:
                c, w = r['steps']['open']['client'], r['work']
                ok(c[0] >= w[0] and c[1] >= w[1] and c[2] <= w[2] and c[3] <= w[3], '画面より大きい覚えでも中に収まる（上の列が切れない）', f'{c} / {w}')
        if 'native' in cases:
            conf(titlebar='windows')
            r = run('native', start)
            conf()
            if r:
                b = r['steps']['open']
                ok(has_bar(b) and not b['js']['bar'] and b['js']['btn'] is None, '設定 titlebar=windows は前の枠のまま（ボタンは出ない）', str(b))
                ok(not o or size(b) == size(o), '窓の大きさは消した時と同じ', str(b['window']))
        if 'broken' in cases:
            r = run('broken', start)
            if r:
                b = r['steps']['open']
                ok(has_bar(b) and not b['js']['bar'] and b['js']['btn'] is None, 'バーを消せない時は、元のバーのまま開く（ボタンは出ない）', str(b))
        if 'bootfail' in cases:
            r = run('bootfail', start)
            if r:
                s = r['steps']
                ok(r['splash'] and s['open']['js']['bar'] and s['open']['js']['btn'] and not has_bar(s['open']), '起動の失敗の画面に ─ □ × がある', str(s['open']['js']))
                ok(s['max']['zoomed'] and s['back']['window'] == s['open']['window'], '起動の失敗の画面で最大化・戻す')
                ok(r['close_sec'] < 5, '起動の失敗の画面で × ですぐ閉じる', f"{r['close_sec']} 秒")
        if 'hung' in cases:
            r = run('hung', start)
            if r:
                s = r['steps']
                ok(has_bar(s['fell']) and s['fell']['window'] == s['open']['window'], '固まった画面では Windows のタイトルバーが出る', f"{r['back_sec']} 秒で")
                ok(not has_bar(s['recovered']) and s['recovered']['js']['bar'], '動き出したら消し直す', f"戻ってから {r['gone_sec']} 秒")
                ok(len(r['asked']) == 1 and r['close_sec'] < 20, '固まったままでも × で閉じられる（保存できなかったと聞いてから）', f"{r['close_sec']} 秒・{r['asked']}")
        if 'crash' in cases:
            r = run('crash', start)
            if r:
                ok(has_bar(r['steps']['fell']), '画面の描画の役が落ちたら Windows のタイトルバーが出る', f"{r['back_sec']} 秒で")
                ok(r['close_sec'] < 20, '落ちたままでも × で閉じられる', f"{r['close_sec']} 秒・{r['asked']}")
        if 'outside' in cases:
            r = run('outside', start)
            if r:
                ok(r['alive'], 'よそのページからの伝言（閉じる・最大化・最小化）は効かない')
                ok(has_bar(r['steps']['fell']), 'よそのページへ移ったら Windows のタイトルバーが出る', f"{r['back_sec']} 秒で")
        if 'nocss' in cases:
            r = run('nocss', start)
            if r:
                s = r['steps']
                ok(has_bar(s['fell0']) and has_bar(s['fell1']) and not s['fell0']['js']['bar'], '─ □ × の部品を読めない時は Windows のタイトルバーになる（くり返し出し入れしない）', r['log'].count('Windows のタイトルバーに戻した'))
                ok(not has_bar(s['after']) and s['after']['js']['bar'], '読めるようになったら消し直す')
        if 'mouse' in cases:
            r = run('mouse', start)
            if r:
                s = r['steps']
                ok(s['click'] == [] and s['drag'] == ['drag'] and s['logo'] == ['drag'], '空いている所・名前をつかむと動かす（押しただけでは動かない）', f"{s['click']} {s['drag']} {s['logo']}")
                ok(s['controls'] == [], 'ボタン・欄の上では動かさない', str(s['controls']))
                ok(s['top'] == ['top', 'topleft'], '上の端・左上の隅', str(s['top']))
                ok(s['dbl'] == ['max'] and s['zoomed'] and s['restore'] == ['max'], 'ダブルクリックで最大化・ボタンで元に戻す', f"{s['dbl']} {s['restore']}")
                ok(s['modal'] and s['cover'] == ['drag'] and s['modal2'], '窓（モーダル）の間も動かせる・動かしただけでは閉じない', str(s['cover']))
                ok(s['min'] == ['min'] and s['iconic'] and r['close_sec'] < 5, '窓（モーダル）の間も最小化・閉じる', f"{s['min']}・{r['close_sec']} 秒")
        if 'dialog' in cases:
            r = run('dialog', start)
            if r:
                ok(r['falls'] == 0 and not has_bar(r['steps']['while']), '標準の確かめ（confirm）の間は枠が変わらない')
                ok(r['ans'] is True and r['steps']['after']['js']['bar'], '確かめを閉じた後もそのまま使える')
        if 'stop' in cases:
            r = run('stop', start)
            if r:
                ok(r['close_sec'] < 10, 'サーバーが止まったら窓も閉じる', f"{r['close_sec']} 秒")
    print(f'失敗 {len(bad)} 件' if bad else '全部合格')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.exit(main())
