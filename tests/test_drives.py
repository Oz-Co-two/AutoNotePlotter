# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""答えないドライブで止まらない（app/drives.py・2026-11-23: E ドライブが答えなくなり、Beat Saber への書き出しの窓が「読んでいます…」の
まま止まった）"""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'app'))
import bsexport  # noqa: E402
import drives  # noqa: E402

HUNG = ('Q:', '\\\\NAS\\SHARE')   # 答えないことにする場所


@pytest.fixture
def hung(monkeypatch):
    """Q ドライブと \\\\nas\\share だけ答えない（別のプロセスの確かめ＝眠るコマンド・糸の確かめ＝止まる os.path.isdir）。
    テストの終わりに止めた糸を放す"""
    gate, real, real_cmd = threading.Event(), os.path.isdir, drives._command
    calls = []

    def fake(p):
        calls.append(str(p))
        if str(p).upper().startswith(HUNG):
            gate.wait(10)
            return True
        return real(p)

    def cmd(p):
        calls.append(str(p))
        return f'{os.environ.get("ComSpec") or "cmd.exe"} /d /c ping -n 4 127.0.0.1 >nul' if p.upper().startswith(HUNG) else real_cmd(p)
    monkeypatch.setattr(os.path, 'isdir', fake)
    monkeypatch.setattr(drives, '_command', cmd)
    monkeypatch.setattr(drives, '_SLOW', {})
    monkeypatch.setattr(drives, 'PROBE_SEC', 0.4)
    yield calls
    gate.set()


@pytest.mark.parametrize('use_cmd', [True, False], ids=['別のプロセス', '糸'])
def test_is_dir_gives_up_on_a_drive_that_does_not_answer(hung, monkeypatch, tmp_path, use_cmd):
    if use_cmd and os.name != 'nt':
        pytest.skip('cmd は Windows だけ')
    monkeypatch.setattr(drives, 'USE_CMD', use_cmd)
    t = time.time()
    assert drives.is_dir(r'Q:\BSManager\CustomLevels') is False
    assert time.time() - t < 1.5 and drives.slow() == ['Q:']
    n = len(hung)
    t = time.time()
    assert drives.is_dir(r'Q:\other') is False and time.time() - t < 0.05 and len(hung) == n   # 答えなかったドライブにはしばらく触らない
    assert drives.is_dir(r'\\nas\share\x') is False and '\\\\NAS\\SHARE' in drives.slow()
    f = tmp_path / 'a file.txt'
    f.write_text('x')
    (tmp_path / 'フォルダ & 名前').mkdir()
    got = drives.dirs([tmp_path, tmp_path / 'nothing', f, tmp_path / 'フォルダ & 名前', ''])
    assert got == {str(tmp_path): True, str(tmp_path / 'nothing'): False, str(f): False, str(tmp_path / 'フォルダ & 名前'): True}
    assert drives.is_dir('') is False


@pytest.mark.skipif(os.name != 'nt', reason='ドライブ名は Windows だけ')
def test_letters_does_not_touch_drives():
    ls = drives.letters()
    assert 'C' in ls and all(len(c) == 1 for c in ls)


def test_bsexport_candidates_and_dest_do_not_hang(hung, monkeypatch, tmp_path):
    """書き出しの窓の中身を作る所（候補・書き出し先）が、答えないドライブがあってもすぐ返り、知らせにドライブの名前を出す"""
    levels = tmp_path / 'BSManager' / 'SharedContent' / 'SharedMaps' / 'CustomLevels'
    levels.mkdir(parents=True)
    monkeypatch.setattr(drives, 'letters', lambda: ['Q'])
    monkeypatch.setattr(bsexport, '_steam_libraries', lambda: [])
    monkeypatch.setattr(bsexport, '_oculus_libraries', lambda: [])
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))
    t = time.time()
    got = bsexport.candidates({})
    assert time.time() - t < 1.5 and [c['levels'] for c in got] == [str(levels)]
    d = bsexport.dest_state({'bs_levels': r'Q:\BS\CustomLevels'})
    assert d['ok'] is False and 'ドライブ Q: が答えません' in d['why']
    assert bsexport.dest_state({'bs_levels': str(levels)})['ok'] is True
