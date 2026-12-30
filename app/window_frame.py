# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""窓のアプリの窓の枠: Windows のタイトルバー（一番上の白い帯）だけを消し、画面の上の列（#top）に役目を持たせる（2026-12-30）。

WindowFrame は NLM の window_frame.py（2026-12-28・利用者が exe を触って「基本これで良い」）を移した物＝仕組みは同じ。左右と下の枠・影・スナップ・
Alt+Space は Windows の物のまま（pywebview の frameless=True は端で大きさを変えられなくなるので使わない）。PageLink（画面との伝言と見張り）は ANP の物:
画面が ─ □ × を出せていない間（読み込めない・固まった・描画の役が落ちた・よそのページへ移った）は Windows のタイトルバーへ戻す＝閉じられない窓を作らない。
画面の側（─ □ ×・つかむ所）は static/js/winbar.js。訳とはまりどころは docs/開発メモ/アプリのサーバーと守り.md の「窓のタイトルバーを消す」。

どの段で失敗しても、元のタイトルバーのまま開く（起動を止めない・画面のボタンも出さない）。標準の部品だけ（起動の部品を増やさない）。"""
import ctypes
import json
import logging
import sys
import threading
import time
from ctypes import wintypes as W

WM_NCDESTROY, WM_NCCALCSIZE, WM_NCLBUTTONDOWN, WM_SYSCOMMAND = 0x82, 0x83, 0xA1, 0x112
WM_WINDOWPOSCHANGING, WM_WINDOWPOSCHANGED, WM_DPICHANGED = 0x46, 0x47, 0x2E0
SC_MINIMIZE, SC_MAXIMIZE, SC_RESTORE, SC_CLOSE = 0xF020, 0xF030, 0xF120, 0xF060
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 1, 2, 4, 0x10, 0x20
GRAB = {'drag': 2, 'top': 12, 'topleft': 13}   # 画面から頼める「つかむ」→ HTCAPTION・HTTOP・HTTOPLEFT（右上の隅は × を優先＝無い）
AUTOHIDE_GAP = 2   # 自動で隠すタスクバーのある辺に空ける幅（物理 px）。ぴったり覆うと、タスクバーを呼び出せない


class WINDOWPOS(ctypes.Structure):
    _fields_ = [('hwnd', W.HWND), ('after', W.HWND), ('x', ctypes.c_int), ('y', ctypes.c_int),
                ('cx', ctypes.c_int), ('cy', ctypes.c_int), ('flags', W.UINT)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', W.DWORD), ('rcMonitor', W.RECT), ('rcWork', W.RECT), ('dwFlags', W.DWORD)]


class APPBARDATA(ctypes.Structure):
    _fields_ = [('cbSize', W.DWORD), ('hWnd', W.HWND), ('uCallbackMessage', W.UINT), ('uEdge', W.UINT), ('rc', W.RECT), ('lParam', W.LPARAM)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [('length', W.UINT), ('flags', W.UINT), ('showCmd', W.UINT), ('ptMin', W.POINT), ('ptMax', W.POINT), ('rcNormal', W.RECT)]


LRESULT = ctypes.c_ssize_t
SUBCLASSPROC = getattr(ctypes, 'WINFUNCTYPE', ctypes.CFUNCTYPE)(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM, ctypes.c_size_t, ctypes.c_size_t)


class _Api:
    """使う Windows の関数。自分の WinDLL を持つ＝型の宣言（argtypes）が、同じ関数を使う pywebview・desktop.py の ctypes.windll へ漏れない"""
    def __init__(self):
        u, c, s = ctypes.WinDLL('user32'), ctypes.WinDLL('comctl32'), ctypes.WinDLL('shell32')

        def f(dll, name, res, *args):
            fn = getattr(dll, name)
            fn.argtypes, fn.restype = list(args), res
            setattr(self, name, fn)
        rect, h, i = ctypes.POINTER(W.RECT), W.HWND, ctypes.c_int
        f(c, 'SetWindowSubclass', W.BOOL, h, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t)
        f(c, 'RemoveWindowSubclass', W.BOOL, h, SUBCLASSPROC, ctypes.c_size_t)
        f(c, 'DefSubclassProc', LRESULT, h, W.UINT, W.WPARAM, W.LPARAM)
        f(u, 'SetWindowPos', W.BOOL, h, h, i, i, i, i, W.UINT)
        f(u, 'PostMessageW', W.BOOL, h, W.UINT, W.WPARAM, W.LPARAM)
        f(u, 'RegisterWindowMessageW', W.UINT, W.LPCWSTR)
        for n in ('IsZoomed', 'IsIconic', 'IsWindow'):
            f(u, n, W.BOOL, h)
        f(u, 'GetWindowRect', W.BOOL, h, rect)
        f(u, 'GetWindowPlacement', W.BOOL, h, ctypes.POINTER(WINDOWPLACEMENT))
        f(u, 'ClientToScreen', W.BOOL, h, ctypes.POINTER(W.POINT))
        f(u, 'GetCursorPos', W.BOOL, ctypes.POINTER(W.POINT))
        f(u, 'ReleaseCapture', W.BOOL)
        f(u, 'GetAsyncKeyState', ctypes.c_short, i)
        f(u, 'GetSystemMetrics', i, i)
        f(u, 'MonitorFromWindow', W.HANDLE, h, W.DWORD)
        f(u, 'GetMonitorInfoW', W.BOOL, W.HANDLE, ctypes.POINTER(MONITORINFO))
        f(s, 'SHAppBarMessage', ctypes.c_size_t, W.DWORD, ctypes.POINTER(APPBARDATA))


def client_rect(window, default, zoomed, autohide=(), monitor=None):
    """中身の範囲（どれも left, top, right, bottom）。default＝Windows が決めた範囲（バーの分だけ上が空いている）。上だけを窓の上端まで広げる。
    最大化した窓は枠の分だけ画面の外へはみ出しているので、上も左の枠と同じ幅を空ける。autohide＝自動で隠すタスクバーのある辺（0 左・1 上・2 右・3 下）"""
    left, top, right, bottom = default
    top = window[1] + (max(0, left - window[0]) if zoomed else 0)
    if zoomed and monitor:
        if 0 in autohide:
            left = max(left, monitor[0] + AUTOHIDE_GAP)
        if 1 in autohide:
            top = max(top, monitor[1] + AUTOHIDE_GAP)
        if 2 in autohide:
            right = min(right, monitor[2] - AUTOHIDE_GAP)
        if 3 in autohide:
            bottom = min(bottom, monitor[3] - AUTOHIDE_GAP)
    return left, top, right, bottom


def fit_rect(window, client, work):
    """画面の作業領域からはみ出した普通の窓を、中に収めた範囲（要らなければ None）。window・client・work＝left, top, right, bottom。
    上の列（─ □ ×）は中身の一番上にあるので、はみ出すと押せなくなる。左右と下の枠（見えない・つかむ所）は外へ出てよい"""
    left, top, right, bottom = window
    fl, fr, fb = max(0, client[0] - left), max(0, right - client[2]), max(0, bottom - client[3])
    w, h = min(right - left, work[2] - work[0] + fl + fr), min(bottom - top, work[3] - work[1] + fb)
    x = max(work[0] - fl, min(left, work[2] + fr - w))
    y = max(work[1], min(top, work[3] + fb - h))
    new = (x, y, x + w, y + h)
    return new if new != tuple(window) else None


def _tuple(r):
    return r.left, r.top, r.right, r.bottom


class WindowFrame:
    """1 つの窓の枠。attach_hidden は窓を作った後・見せる前（before_show＝UI スレッド）に呼ぶ"""

    def __init__(self, native=False, api=None):
        self.native = bool(native)   # 設定で Windows のタイトルバーを選んでいる（または使えない PC）
        self.custom = False      # 今バーを消しているか
        self.hwnd = None         # 受け口を付けた窓
        self.failed = False      # 消せなかった
        self._form = None
        self._api = api
        self._proc = None        # 受け口。参照を持ち続ける（消えると、窓へのメッセージで落ちる）
        self._was_normal, self._restoring = True, False
        self._grab_msg = 0

    # ---- 付ける・外す ----
    def attach_hidden(self, form):
        """見せる前の窓に付ける → 消せたか。まだ最大化していない窓の枠を計算し直させると、WinForms は「最大化で開く」の予定を消す＝最大化は
        この後に入れる（desktop._open_zoomed）"""
        self._form = form
        return False if self.native else self.attach()

    def attach(self):
        """バーを消す（UI スレッドで）。消えた事を確かめ、だめなら元のバーへ戻して False"""
        try:
            if self._api is None:
                self._api = _Api()
            a = self._api
            if self.hwnd is None:
                hwnd = int(self._form.Handle.ToInt64())
                self._grab_msg = a.RegisterWindowMessageW('AutoNotePlotter.WindowFrame.Grab')
                self._was_normal = not (a.IsZoomed(hwnd) or a.IsIconic(hwnd))
                self._proc = self._proc or SUBCLASSPROC(self._on_message)
                if not a.SetWindowSubclass(hwnd, self._proc, 1, 0):
                    raise OSError('SetWindowSubclass')
                self.hwnd = hwnd
            self.custom = True
            self._refresh()
            if not self._bar_gone():
                raise OSError('bar')
            self.failed = False
            return True
        except Exception:   # noqa: BLE001
            self.custom, self.failed = False, True
            try:
                if self.hwnd is not None:
                    self._refresh()
            except Exception:   # noqa: BLE001
                pass
            return False

    def detach(self):
        """Windows のタイトルバーに戻す（受け口は素通しで残す＝最大化したまま戻した時の大きさの守りが要る）。どのスレッドからでもよい"""
        if not self.custom:
            return
        self.custom = False
        try:
            self._refresh()
        except Exception:   # noqa: BLE001
            pass

    def _refresh(self):   # 枠を計算し直させる（WM_NCCALCSIZE が来る）
        self._api.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)

    def _bar_gone(self):
        a = self._api
        if a.IsIconic(self.hwnd):
            return True   # 最小化中は中身が無い＝測れない（戻した時に計算し直される）
        r, p = W.RECT(), W.POINT(0, 0)
        if not a.GetWindowRect(self.hwnd, r) or not a.ClientToScreen(self.hwnd, p):
            return False
        edge = max(0, p.x - r.left) if a.IsZoomed(self.hwnd) else 0
        return p.y - r.top <= edge + AUTOHIDE_GAP

    def fit(self):
        """見せる前の普通の窓を画面の中へ収める（置く場所は Windows が決めるので、大きい窓は右と下がはみ出す・前の版の window.json には、
        最大化した時の大きさがそのまま入っている）"""
        a, h = self._api, self.hwnd
        if not self.custom or a.IsZoomed(h) or a.IsIconic(h):
            return
        r, p, mi = W.RECT(), W.POINT(0, 0), MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        if not (a.GetWindowRect(h, r) and a.ClientToScreen(h, p) and a.GetMonitorInfoW(a.MonitorFromWindow(h, 2), mi)):
            return
        edge = max(0, p.x - r.left)   # 左の枠の幅（右と下も同じ）
        new = fit_rect(_tuple(r), (r.left + edge, r.top, r.right - edge, r.bottom - edge), _tuple(mi.rcWork))
        if new:
            a.SetWindowPos(h, None, new[0], new[1], new[2] - new[0], new[3] - new[1], SWP_NOZORDER | SWP_NOACTIVATE)

    # ---- 窓へのメッセージ ----
    def _on_message(self, hwnd, msg, wp, lp, _id, _data):
        a = self._api
        try:
            if msg == WM_NCCALCSIZE and wp and self.custom and not a.IsIconic(hwnd):
                return self._calc_size(hwnd, wp, lp)
            if msg == WM_WINDOWPOSCHANGED:
                return self._pos_changed(hwnd, wp, lp)
            if msg == WM_WINDOWPOSCHANGING and self._restoring:
                ctypes.cast(lp, ctypes.POINTER(WINDOWPOS))[0].flags |= SWP_NOSIZE | SWP_NOMOVE
            elif msg == WM_DPICHANGED:
                self._restoring = False   # 拡大率の違う画面へ戻った時の大きさの変更は通す
            elif msg == self._grab_msg and self._grab_msg:
                self._grab(hwnd, wp)
                return 0
            elif msg == WM_NCDESTROY:
                self.custom, self.hwnd = False, None
                a.RemoveWindowSubclass(hwnd, self._proc, 1)
        except Exception:   # noqa: BLE001
            pass   # 例外を外へ出すと窓ごと落ちる。Windows の既定の動きに任せる
        return a.DefSubclassProc(hwnd, msg, wp, lp)

    def _calc_size(self, hwnd, wp, lp):
        a = self._api
        rect = ctypes.cast(lp, ctypes.POINTER(W.RECT))
        window = _tuple(rect[0])
        res = a.DefSubclassProc(hwnd, WM_NCCALCSIZE, wp, lp)
        try:
            zoomed = bool(a.IsZoomed(hwnd))
            edges, mon = self._autohide(hwnd) if zoomed else ((), None)
            left, top, right, bottom = client_rect(window, _tuple(rect[0]), zoomed, edges, mon)
            r = rect[0]
            r.left, r.top, r.right, r.bottom = left, top, right, bottom
        except Exception:   # noqa: BLE001
            pass   # 既定の計算のまま（バーが出る）
        return res

    def _pos_changed(self, hwnd, wp, lp):
        """最大化・最小化から戻った時、WinForms は「前の中身の大きさ＋枠＋バー」で窓の大きさを決め直す（Form.RestoreWindowBoundsIfNecessary）。
        バーは無いので、戻すたびにバーの分だけ縦に伸びる。戻す先は Windows が正しく覚えている＝この間の WinForms からの変更だけを無視する"""
        a = self._api
        normal = not (a.IsZoomed(hwnd) or a.IsIconic(hwnd))
        back, self._was_normal = normal and not self._was_normal, normal
        if not back:
            return a.DefSubclassProc(hwnd, WM_WINDOWPOSCHANGED, wp, lp)
        self._restoring = True
        try:
            return a.DefSubclassProc(hwnd, WM_WINDOWPOSCHANGED, wp, lp)
        finally:
            self._restoring = False

    def _autohide(self, hwnd):
        """この画面の、自動で隠すタスクバーのある辺と、画面の範囲"""
        a = self._api
        d = APPBARDATA(cbSize=ctypes.sizeof(APPBARDATA))
        if not a.SHAppBarMessage(4, d) & 1:   # ABM_GETSTATE → ABS_AUTOHIDE
            return (), None
        mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        if not a.GetMonitorInfoW(a.MonitorFromWindow(hwnd, 2), mi):
            return (), None
        edges = []
        for e in range(4):
            d = APPBARDATA(cbSize=ctypes.sizeof(APPBARDATA), uEdge=e, rc=mi.rcMonitor)
            if a.SHAppBarMessage(11, d):   # ABM_GETAUTOHIDEBAREX
                edges.append(e)
        return tuple(edges), _tuple(mi.rcMonitor)

    def _grab(self, hwnd, hit):
        """バーや上の端をつかんだ事にする＝動かす・大きさを変える・画面の端へのスナップは Windows がする"""
        a = self._api
        if not self.custom or hit not in GRAB.values() or (hit != GRAB['drag'] and a.IsZoomed(hwnd)):
            return
        if not a.GetAsyncKeyState(2 if a.GetSystemMetrics(23) else 1) & 0x8000:
            return   # 届くまでにボタンを離していた（始めると、離したままの窓がマウスに付いてくる）。23＝左右のボタンの入れ替え
        p = W.POINT()
        a.GetCursorPos(p)
        a.ReleaseCapture()
        a.PostMessageW(hwnd, WM_NCLBUTTONDOWN, hit, ctypes.c_int32((p.y & 0xFFFF) << 16 | (p.x & 0xFFFF)).value)

    # ---- 画面から ----
    def command(self, name):
        """決まった名前だけを受ける。どれも窓へ送るだけで待たない。× はタイトルバーの × と同じ道（WM_CLOSE → desktop._on_closing）を通る"""
        a, h = self._api, self.hwnd
        if not self.custom or h is None or not isinstance(name, str):
            return False
        if name in GRAB:
            return bool(a.PostMessageW(h, self._grab_msg, GRAB[name], 0))
        sc = {'min': SC_MINIMIZE, 'close': SC_CLOSE, 'max': SC_RESTORE if a.IsZoomed(h) else SC_MAXIMIZE}.get(name)
        return bool(sc and a.PostMessageW(h, WM_SYSCOMMAND, sc, 0))

    def zoomed(self):
        """最大化しているか（最大化したまま最小化している間も True＝戻した時に画面の印がずれない）"""
        return bool(self.hwnd is not None and _zoomed(self._api, self.hwnd))

    def iconic(self):
        return bool(self.hwnd is not None and self._api.IsIconic(self.hwnd))


def _placement(a, hwnd):
    pl = WINDOWPLACEMENT(length=ctypes.sizeof(WINDOWPLACEMENT))
    return pl if a.GetWindowPlacement(hwnd, pl) else None


def _zoomed(a, hwnd):
    if a.IsZoomed(hwnd):
        return True
    pl = _placement(a, hwnd) if a.IsIconic(hwnd) else None
    return bool(pl and pl.flags & 2)   # 2＝WPF_RESTORETOMAXIMIZED（最大化したまま最小化した）


def geometry(hwnd, api=None):
    """閉じる時に覚える窓の大きさ（物理 px）→ (幅, 高さ, 最大化か)。最大化・最小化の間は、元に戻した時の大きさ。読めなければ None"""
    a = api or _Api()
    if a.IsZoomed(hwnd) or a.IsIconic(hwnd):
        pl = _placement(a, hwnd)
        if pl is None:
            return None
        r = pl.rcNormal
    else:
        r = W.RECT()
        if not a.GetWindowRect(hwnd, r):
            return None
    return r.right - r.left, r.bottom - r.top, _zoomed(a, hwnd)


# ---- 画面との伝言と見張り ----

MARK = 'anpWindow'   # 伝言の印（winbar.js の MARK と同じ）
PING_SEC = 2.0       # 画面に様子を送って返事を見る間隔
MISS_FIRST = 2       # 最初の画面（起動の表示）が返事をするまでに待つ回数＝4 秒ほどで Windows のタイトルバーを出す
MISS = 4             # 動いていた画面の返事がこの回数続けて無い＝8 秒ほど固まっている（読み込み直し・重い処理では戻さない長さ）
DIALOG_SEC = 180.0   # 画面が標準の確かめ（confirm）を出している間は返事が無いのがふつう＝この秒数までは待つ
BLANK = 'about:blank'   # 起動の表示（load_html）の場所


def origin(url):
    """URL → 'http://127.0.0.1:8765' の形（読めなければ ''）"""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(str(url or ''))
        return f'{u.scheme}://{u.netloc}' if u.scheme and u.netloc else ''
    except ValueError:
        return ''


class PageLink:
    """画面（static/js/winbar.js）と窓の枠をつなぐ。

    - 口は WebView2 の伝言（chrome.webview.postMessage ⇔ WebMessageReceived・PostWebMessageAsJson）。pywebview の js_api は使わない: 画面を
      全部読み込んだ後にしか出来ない・送り主の場所が分からない。一番上のページからしか届かず（リプレイの iframe の物は来ない）、送り主の場所
      （Source）がアプリの画面（か、最初の起動の表示）の時だけ受ける＝よそのページ・よそのオリジンからは動かせない。サーバーには口を足さない。
      受けるのは決まった名前だけ・渡すのは {custom, max} だけ。
    - 見張り: PING_SEC ごとに様子を送り、画面は ─ □ × を出せている時だけ 'here' と返す。返事が続けて無ければ Windows のタイトルバーに戻し、
      また返事が来たら消し直す。最小化の間・標準の確かめの間は数えない。"""

    def __init__(self, frame, log=lambda s: None):
        self.frame, self.log = frame, log
        self.app = ''            # アプリの画面のオリジン（desktop が load_url の前に入れる）
        self.app_seen = False    # アプリの画面から伝言が来た（起動の表示の伝言はもう受けない）
        self.alive = False       # 画面が ─ □ × を出している
        self.misses = 0
        self.falls = 0           # 戻した回数（記録・確かめ用）
        self._hold = 0.0         # この時刻まで返事を待たない（標準の確かめ）
        self._asked = True       # 様子を送って、まだ返事が無い（初めは画面が出るのを待っている）
        self._form = self._view = None
        self._stop = threading.Event()

    # ---- つなぐ ----
    def install(self, win):
        """create_window の後・webview.start の前に呼ぶ。before_show は UI スレッドで同期に呼ばれる＝白いバーが一瞬も見えない"""
        def on_before_show():
            try:
                self._connect(win)
            except Exception as e:   # noqa: BLE001
                self.log(f'窓の枠: 画面との口を作れない（Windows のタイトルバーのまま）: {type(e).__name__}: {e}')
                self.frame.detach()
                self.frame.failed = True
        win.events.before_show += on_before_show

    def _connect(self, win):
        fr = self.frame
        self._form = win.native
        if fr.native:
            self.log('窓の枠: Windows のタイトルバー（設定か、Windows 以外）')
        elif not fr.attach_hidden(self._form):
            self.log('窓の枠: タイトルバーを消せなかった（Windows のタイトルバーのまま）')
        else:
            fr.fit()
        self._view = self._form.browser.webview   # pywebview の WebView2（WinForms の部品）
        self._view.WebMessageReceived += self._on_web
        # 同じ伝言は pywebview の受け口にも届き、「その名前の関数は無い」と記録に書かれる＝それだけを除く
        logging.getLogger('pywebview').addFilter(lambda r: MARK not in r.getMessage())
        if fr.custom:
            threading.Thread(target=self._watch, name='automap-frame', daemon=True).start()

    def close(self):
        self._stop.set()

    # ---- 画面から（UI スレッド） ----
    def _on_web(self, _sender, args):
        try:
            self.receive(str(args.WebMessageAsJson), str(args.Source))
        except Exception as e:   # noqa: BLE001  （例外を外へ出さない）
            self.log(f'窓の枠: 画面の伝言を扱えなかった: {type(e).__name__}: {e}')

    def trusted(self, source):
        """送り主がアプリの画面（か、アプリの画面が出るまでの起動の表示）か"""
        if self.app and origin(source) == self.app:
            self.app_seen = True
            return True
        return source == BLANK and not self.app_seen

    def receive(self, text, source):
        """画面の伝言（['anpWindow', '"名前"', '']＝pywebview の受け口が読める形）を受ける"""
        try:
            m = json.loads(text)
            if not (isinstance(m, list) and len(m) == 3 and m[0] == MARK):
                return
            name = json.loads(m[1])
        except (ValueError, TypeError):
            return
        if not isinstance(name, str) or not self.trusted(source):
            return
        if name == 'here':
            self._here()
        elif name == 'hello':      # 読み込んだ・大きさが変わった → 今の様子を送る
            self.send()
        elif name == 'dialog':     # 標準の確かめ（confirm）を出す＝閉じるまで返事ができない
            self._hold = time.monotonic() + DIALOG_SEC
        else:
            self.frame.command(name)

    def _here(self):
        fr = self.frame
        self.alive, self._asked, self.misses, self._hold = True, False, 0, 0.0
        if not fr.custom and not fr.native and not fr.failed and fr.hwnd is not None:   # 見張りが戻していた → 消し直す
            ok = fr.attach()
            self.log('窓の枠: 画面が戻ったのでタイトルバーを消し直した' if ok else '窓の枠: タイトルバーを消し直せなかった')
            self.send()

    # ---- 画面へ（UI スレッド） ----
    def state(self):
        return {'custom': self.frame.custom, 'max': self.frame.zoomed()}

    def send(self):
        core = self._view.CoreWebView2
        if core is None:
            return False   # WebView2 の用意がまだ
        core.PostWebMessageAsJson(json.dumps({MARK: self.state()}))
        return True

    # ---- 見張り ----
    def _watch(self):
        while not self._stop.wait(PING_SEC):
            if self.frame.hwnd is None:   # 窓が無くなった
                return
            try:
                self.tick()
            except Exception:   # noqa: BLE001  （窓が閉じる途中など）
                pass

    def tick(self):
        """様子を送る前に、前に送った物の返事が来ていたかを数える"""
        fr = self.frame
        if fr.iconic() or time.monotonic() < self._hold:
            self.misses, self._asked = 0, False
        elif self._asked:
            self.misses += 1
            if self.misses >= (MISS if self.alive else MISS_FIRST) and fr.custom:
                self.falls += 1
                self.log('窓の枠: 画面が ─ □ × を出せていない（返事が無い）ので、Windows のタイトルバーに戻した')
                self.alive = False
                fr.detach()
        self._ask()

    def _ask(self):
        from System import Action

        def ask():
            try:
                self.send()   # WebView2 の用意がまだでも、返事が無いのと同じに数える
            except Exception:   # noqa: BLE001
                pass
            self._asked = True
        self._form.BeginInvoke(Action(ask))   # 待たない（UI スレッドが忙しい間は _asked が立たない＝数えない）


def create(setting=None, log=lambda s: None):
    """desktop.py から使う入口 → PageLink（.frame が WindowFrame）。setting＝設定の titlebar（'windows'＝Windows のタイトルバーのまま・ほかは消す）"""
    native = sys.platform != 'win32' or str(setting or '').strip().lower() == 'windows'
    return PageLink(WindowFrame(native=native), log)
