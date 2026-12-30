# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""同じ設定のアプリは 1 つだけ（二重起動の守り・2026-12-06・docs/開発メモ/アプリのサーバーと守り.md の「二重起動の守り」）。

サーバーを持つプロセス（窓のアプリ app/desktop.py・ブラウザで使う app/server.py の main）は、起動の初めに設定ファイルごとの鍵を取る。
取れなければ、同じ設定のアプリがもう動いている＝2 つ目は動かさない（窓を前に出す・タブを開く・知らせる＝呼ぶ側）。
同じ設定を 2 つのプロセスが書くと片方の変更が消える・同じ名前の一時ファイル（<名前>.tmp）に 2 つが書くと混ざる、を起こさないため。
違う設定ファイル（テスト・確かめのセット・写しの場所の確かめ＝AUTOMAP_CONFIG）は鍵も別＝今までどおり並べて動く。

- 鍵: <LOCALAPPDATA>/AutoNotePlotter/session/app-<設定の場所の指紋>.lock を開いたまま、ファイルの先（LOCK_AT・中身の外）の 1 バイトに
  OS の鍵（Windows は msvcrt.locking＝LockFile）を掛ける。鍵はそのプロセスが開いた口に付く＝強制終了・落ちた時も OS が外す
  （ファイルが残っても鍵は残らない・きれいに外した時はファイルも消す）。口は子のプロセスに受け継がない（作り直しの compose・NLM が残っても鍵は持たない）。
- 中身（頭の INFO_SIZE バイト）: 持ち主の様子 {pid, created（プロセスが始まった時刻＝pid の使い回しを見分ける）, kind（desktop・browser）,
  port（待ち始めたら）}。2 つ目の起動が読む（鍵は先の 1 バイトだけ＝頭は読める）。
- 強制終了の直後は、プロセスが終わった（WaitForExit が戻った）後も鍵が数 ms 残る（測った・ふつうに終わった時はすぐ外れる）。
  持ち主がもう居ない・まだ中身を書いていない間は STALE_WAIT 秒まで取り直し、それでも取れなければ守りなしで動く（'off'）＝
  「前に落ちた時の鍵が残って起動できない」は起きない。前の持ち主が外してファイルを消す瞬間は開くのも断られるので、OPEN_WAIT 秒まで
  開き直す。鍵の置き場を作れない・鍵の仕組みが無い時も 'off'（今までどおり動く）。
- 抜け道（開発・テスト用・使う人向けの説明には出さない）: 環境変数 AUTOMAP_MULTI=1 で守りを切る（取らない・見ない）。
  確かめ用: AUTOMAP_SINGLE_QUIET=1 で 2 つ目の起動の知らせの窓を出さない（記録だけ・desktop.py）。
標準の部品だけ（起動を遅くしない）。
"""
import ctypes
import errno
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from automap import config  # noqa: E402

try:
    import msvcrt
except ImportError:   # Windows でない（テストの外の PC）
    msvcrt = None
try:
    import fcntl
except ImportError:
    fcntl = None

MULTI_ENV = 'AUTOMAP_MULTI'          # =1 で守りを切る（開発・テスト用の抜け道）
QUIET_ENV = 'AUTOMAP_SINGLE_QUIET'   # =1 で 2 つ目の起動の知らせの窓を出さない（確かめ用）
LOCK_AT = 1 << 20      # 鍵を掛ける所（中身より先＝ほかのプロセスが頭を読める）
INFO_SIZE = 2048       # 中身の大きさ（空白で埋める＝書き直しても大きさが変わらない）
STALE_WAIT = 5.0       # 持ち主が分からない・もう居ない時に取り直す長さ（秒）
OPEN_WAIT = 1.0        # 鍵のファイルを開くのを断られた時（消えかけ・ほかが触っている瞬間）に開き直す長さ（秒）
POLL = 0.2
WIN = sys.platform == 'win32'


def config_key(cfg=None):
    """設定の場所 → 鍵の名前の元（同じファイルなら同じ字: 絶対の場所・Windows は大文字と小文字・区切りをそろえる）"""
    return os.path.normcase(os.path.abspath(str(cfg or config.path())))


def lock_path(cfg=None):
    """鍵のファイル（使う人ごとの置き場の session/＝合言葉のファイル server.key_file と同じ所）"""
    h = hashlib.sha256(config_key(cfg).encode('utf-8')).hexdigest()[:16]
    return config.app_dir() / 'session' / f'app-{h}.lock'


class Claim:
    """取った結果: state＝'mine'（自分が持つ＝held）・'other'（同じ設定のアプリが動いている＝info）・'off'（守りなしで動く＝why）"""

    def __init__(self, state, held=None, info=None, why=''):
        self.state, self.held, self.info, self.why = state, held, info, why

    def __repr__(self):
        return f'Claim({self.state!r}, info={self.info!r}, why={self.why!r})'


class Held:
    """持っている鍵。set で中身（番号など）を書き足し、release で外す（プロセスが終われば OS も外す）"""

    def __init__(self, path, fd, info):
        self.path, self.fd, self.info = path, fd, dict(info)

    def write(self):
        if self.fd is None:
            return
        data = json.dumps(self.info, ensure_ascii=False).encode('utf-8')
        if len(data) > INFO_SIZE:   # 設定の場所が長すぎる時は場所を外す（読むのは pid・kind・port）
            data = json.dumps(dict(self.info, config=None), ensure_ascii=False).encode('utf-8')[:INFO_SIZE]
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.write(self.fd, data.ljust(INFO_SIZE, b' '))

    def set(self, **kw):
        """中身に書き足す（窓のアプリ・サーバーが番号で待ち始めたら port）。書けなくても動き続ける"""
        self.info.update(kw)
        try:
            self.write()
        except OSError:
            pass

    def release(self):
        """鍵を外す（サーバーを止めた時・終わる時。何度呼んでもよい）"""
        fd, self.fd = self.fd, None
        if fd is None:
            return
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, b'{}'.ljust(INFO_SIZE, b' '))   # 持ち主の様子を消す（外した後に読んだ物が古い番号を指さない）
        except OSError:
            pass
        try:
            _unlock(fd)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass
        try:   # 鍵のファイルも消す（写しの設定ごとに溜めない）。ほかのプロセスが開いている間は Windows が断る＝そのまま残す（害は無い）
            self.path.unlink()
        except OSError:
            pass


# ---- 鍵（OS） ----

def _lock(fd):
    """鍵を掛ける（待たない）→ 取れた True・ほかが持っている False。鍵の仕組みが無い・思わぬ失敗は OSError"""
    if msvcrt is not None:
        os.lseek(fd, LOCK_AT, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError as e:
            if e.errno in (errno.EACCES, errno.EDEADLOCK):
                return False
            raise
    if fcntl is not None:
        try:
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, LOCK_AT)
            return True
        except OSError as e:
            if e.errno in (errno.EACCES, errno.EAGAIN):
                return False
            raise
    raise OSError('鍵の仕組みが無い')


def _unlock(fd):
    if msvcrt is not None:
        os.lseek(fd, LOCK_AT, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    elif fcntl is not None:
        fcntl.lockf(fd, fcntl.LOCK_UN, 1, LOCK_AT)


def read_info(path, tries=10):
    """鍵のファイルの中身（持ち主の様子）→ dict か None（無い・空・読めない）。書いている最中に読んだ時は少し待って読み直す"""
    for _ in range(tries):
        try:
            with open(path, 'rb') as f:
                raw = f.read(INFO_SIZE)
        except OSError:
            return None
        try:
            d = json.loads(raw.decode('utf-8').strip() or 'null')
        except (UnicodeDecodeError, ValueError):
            time.sleep(0.02)
            continue
        return d if isinstance(d, dict) and d else None
    return None


def _open(path):
    """鍵のファイルを開く（無ければ作る）→ 口。前の持ち主が消している瞬間は PermissionError になり、すぐ直る（Windows）＝OPEN_WAIT 秒まで
    開き直す。すぐ「守りなし」にすると、入れ替わりの瞬間に起動したアプリが鍵を持たずに動き、次の起動と 2 つ並ぶ"""
    t0 = time.monotonic()
    while True:
        try:
            return os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOINHERIT', 0), 0o600)
        except PermissionError:
            if time.monotonic() - t0 >= OPEN_WAIT:
                raise
        time.sleep(0.01)


def try_lock(kind, cfg=None):
    """1 回だけ試す → Claim（鍵が空くのは待たない・ファイルを開き直すのだけ OPEN_WAIT 秒まで）"""
    path = lock_path(cfg)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = _open(path)
    except OSError as e:
        return Claim('off', why=f'鍵のファイルを開けない（{path}: {e}）')
    try:
        os.set_inheritable(fd, False)   # 子のプロセス（compose・NLM）に口を渡さない＝鍵を持ったまま残らない
        got = _lock(fd)
    except OSError as e:
        os.close(fd)
        return Claim('off', why=f'鍵を掛けられない（{e}）')
    if not got:
        os.close(fd)
        return Claim('other', info=read_info(path))
    held = Held(path, fd, {'pid': os.getpid(), 'created': process_created(os.getpid()), 'kind': kind, 'port': None,
                           'since': round(time.time(), 1), 'config': config_key(cfg)})
    try:
        held.write()
    except OSError:
        pass   # 中身を書けなくても鍵は持つ（2 つ目は持ち主が分からない＝STALE_WAIT の後に守りなしで動く）
    return Claim('mine', held=held)


def claim(kind, cfg=None, wait=0.0, ready=None):
    """同じ設定のアプリの鍵を取る → Claim。kind＝'desktop'（窓のアプリ）・'browser'（app/server.py）。
    ほかが持っていて持ち主が生きている時は、ready(info) が真になるまで wait 秒待ってから 'other' を返す（待つ間に持ち主が終われば
    自分が取る＝'mine'）。持ち主が分からない・もう居ない（強制終了の直後は鍵が数 ms 残る）時は STALE_WAIT 秒まで取り直し、
    それでも駄目なら 'off'（守りなしで動く＝起動を止めない）。AUTOMAP_MULTI=1 なら取らずに 'off'"""
    if os.environ.get(MULTI_ENV) == '1':
        return Claim('off', why=f'{MULTI_ENV}=1')
    t0 = time.monotonic()
    stale = None
    while True:
        c = try_lock(kind, cfg)
        if c.state != 'other':
            return c
        info = c.info
        now = time.monotonic()
        if info and alive(info.get('pid'), info.get('created')):
            stale = None
            try:
                ok = ready is None or ready(info)
            except Exception:   # noqa: BLE001  （待つ条件の失敗で起動を止めない）
                ok = True
            if ok or now - t0 >= wait:
                return c
        else:
            stale = stale if stale is not None else now
            if now - stale >= STALE_WAIT:
                return Claim('off', why=f'鍵を持つプロセスが分からない（{info}）')
        time.sleep(POLL)


# ---- プロセス・窓（Windows・ctypes） ----

def _k32():
    k = ctypes.WinDLL('kernel32', use_last_error=True)   # 自分の関数の型を決める（ctypes.windll の共有の物を変えない）
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    k.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def _times(k, h):
    t = [ctypes.c_ulonglong() for _ in range(4)]
    return t[0].value if k.GetProcessTimes(h, *(ctypes.byref(x) for x in t)) else None


def process_created(pid):
    """プロセスが始まった時刻（FILETIME の数）か None"""
    if not WIN:
        return None
    try:
        k = _k32()
        h = k.OpenProcess(0x1000, 0, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            return _times(k, h)
        finally:
            k.CloseHandle(h)
    except Exception:   # noqa: BLE001
        return None


def alive(pid, created=None):
    """pid のプロセスが動いているか（created があれば、始まった時刻も同じ＝pid の使い回しでない）"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if not WIN:
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False
    try:
        k = _k32()
        h = k.OpenProcess(0x1000, 0, pid)
        if not h:
            return ctypes.get_last_error() == 5   # 開けないが居る（ほかのアカウント・管理者）
        try:
            code = ctypes.c_ulong()
            if k.GetExitCodeProcess(h, ctypes.byref(code)) and code.value != 259:   # STILL_ACTIVE でない＝終わった
                return False
            if created:
                ct = _times(k, h)
                if ct and ct != created:
                    return False
            return True
        finally:
            k.CloseHandle(h)
    except Exception:   # noqa: BLE001  （分からない時は居ると見る＝待つ側が wait で切る）
        return True


def _u32():
    from ctypes import wintypes as W
    u = ctypes.WinDLL('user32', use_last_error=True)
    u.EnumWindows.argtypes = [ctypes.c_void_p, W.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    u.IsWindowVisible.argtypes = [W.HWND]
    u.GetWindow.argtypes = [W.HWND, ctypes.c_uint]
    u.GetWindow.restype = W.HWND
    u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    u.IsIconic.argtypes = [W.HWND]
    u.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [W.HWND]
    u.FlashWindowEx.argtypes = [ctypes.c_void_p]
    return u


def find_window(pid, title='Auto Note Plotter'):
    """pid のプロセスの見えている一番上の窓（ほかの窓に付いた確かめの窓は除く）。題名が title で始まる物を先に → hwnd か None"""
    if not WIN:
        return None
    try:
        from ctypes import wintypes as W
        u = _u32()
        found = []

        @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        def each(h, _):
            p = W.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == int(pid) and u.IsWindowVisible(h) and not u.GetWindow(h, 4):   # GW_OWNER
                buf = ctypes.create_unicode_buffer(256)
                u.GetWindowTextW(h, buf, 256)
                found.append((h, buf.value))
            return True
        u.EnumWindows(each, 0)
        found.sort(key=lambda x: not x[1].startswith(title))
        return found[0][0] if found else None
    except Exception:   # noqa: BLE001
        return None


def bring_front(hwnd):
    """窓を前に出す（最小化なら戻す）→ 前に出せたか。出せない時（Windows が前に出すのを許さない）はタスクバーのボタンを点滅させる"""
    if not WIN or not hwnd:
        return False
    try:
        from ctypes import wintypes as W
        u = _u32()
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)   # SW_RESTORE
        if u.SetForegroundWindow(hwnd):
            return True

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [('cbSize', W.UINT), ('hwnd', W.HWND), ('dwFlags', W.DWORD), ('uCount', W.UINT), ('dwTimeout', W.DWORD)]
        fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x03 | 0x0C, 3, 0)   # FLASHW_ALL | FLASHW_TIMERNOFG
        u.FlashWindowEx(ctypes.byref(fi))
    except Exception:   # noqa: BLE001
        pass
    return False
