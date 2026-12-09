# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""ドライブに触る確かめを時間で区切る（2026-11-23）: 答えないドライブ（眠ったまま起きない・調子の悪い HDD・切れたネットワーク）に触ると、
os.path.exists・is_dir が何分も返らない。Beat Saber への書き出しの窓は開くたびに A〜Z のドライブから Beat Saber のフォルダの候補を探すので
（app/bsexport.candidates）、E ドライブ（HDD の RAID0）が答えなくなった時に窓が「読んでいます…」のまま止まった（利用者・shadow dance）。

- letters(): 今あるドライブ名（GetLogicalDrives＝ドライブに触らない）。
- dirs(paths)・is_dir(path): フォルダかを**別のプロセス**（cmd の if exist・並べて起こす）で確かめ、PROBE_SEC 秒で返らなければ止めて False。
  アプリのプロセスの中の糸で確かめると、答えないドライブへの読み取りが残ったプロセスは Windows では終われない（「終わる」で止めても
  プロセスが残る・測りの台本も 60 秒で打ち切るまで終わらなかった）＝別のプロセスに任せる（止めたプロセスはドライブが答えるまで残るが、
  アプリは終われる）。答えなかったドライブ（UNC は \\\\host\\share）は SLOW_TTL 秒のあいだ触らずに False（止まったプロセスが増えないように）。
  Windows 以外・cmd に渡せない字（% " 改行）を含む場所は、アプリの中の糸で確かめて時間で区切る（_thread_isdir）。
標準ライブラリだけ。
"""
import os
import string
import subprocess
import threading
import time

PROBE_SEC = 1.5   # 確かめを待つ長さ（ふつうのドライブは数十 ms・眠っていた HDD が起きるのは数秒＝その時は候補から外れる）
SLOW_TTL = 600    # 答えなかったドライブに触らない長さ（秒）
USE_CMD = os.name == 'nt'
_SLOW = {}        # ドライブ（'E:'・'\\\\host\\share'）→ 答えなかった時刻
_LOCK = threading.Lock()
_NO_WINDOW = 0x08000000   # CREATE_NO_WINDOW（窓のアプリから起こしても黒い窓を出さない）


def letters():
    """今あるドライブ名 ['C', 'D', …]（ドライブに触らない）。Windows 以外は空"""
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
    except (ImportError, AttributeError, OSError):
        return []
    return [c for i, c in enumerate(string.ascii_uppercase) if mask >> i & 1]


def _drive(path):
    return os.path.splitdrive(str(path))[0].upper().rstrip('\\/')


def _mark_slow(d):
    if d:
        with _LOCK:
            _SLOW[d] = time.time()


def slow():
    """今触らないでいるドライブ（答えなかった物）"""
    now = time.time()
    with _LOCK:
        return sorted(d for d, t in _SLOW.items() if now - t < SLOW_TTL)


def _command(p):
    """フォルダなら 0 で終わる cmd の行（末尾の \\ でフォルダだけ＝ファイルは 1）"""
    return f'{os.environ.get("ComSpec") or "cmd.exe"} /d /c if exist "{p.rstrip(chr(92) + "/")}\\" (exit 0) else (exit 1)'


def _cmd_ok(p):
    return USE_CMD and not any(c in p for c in '%"\r\n')


def _thread_isdir(p, d, timeout):
    box = {}

    def run():
        try:
            box['v'] = os.path.isdir(p)
        except (OSError, ValueError):
            box['v'] = False
    th = threading.Thread(target=run, name='drives.is_dir', daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        _mark_slow(d)
        return False
    return bool(box.get('v'))


def dirs(paths, timeout=None):
    """場所の並び → {場所（字）: フォルダか}。並べて確かめ、全部で timeout 秒（無ければ PROBE_SEC）まで待つ。答えないドライブは False"""
    timeout = PROBE_SEC if timeout is None else timeout
    out, procs, skip = {}, [], set(slow())
    for p in dict.fromkeys(str(x) for x in paths if x):
        d = _drive(p)
        if d and d in skip:
            out[p] = False
            continue
        if _cmd_ok(p):
            try:
                procs.append((p, d, subprocess.Popen(_command(p), creationflags=_NO_WINDOW, stdin=subprocess.DEVNULL,
                                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
                continue
            except OSError:
                pass
        out[p] = _thread_isdir(p, d, timeout)
    t0 = time.time()
    for p, d, pr in procs:
        try:
            out[p] = pr.wait(max(0.0, timeout - (time.time() - t0))) == 0
        except subprocess.TimeoutExpired:
            pr.kill()   # 答えないドライブで止まったプロセス（ドライブが答えるまで残るが、アプリは待たない）
            _mark_slow(d)
            out[p] = False
    return out


def is_dir(path, timeout=None):
    """path がフォルダか（答えないドライブなら False）"""
    return bool(path) and dirs([path], timeout).get(str(path), False)
