# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""多言語の A 組（app/server.py・app/njsbase.py・automap/__main__.py の画面に出る文・docs/開発メモ/多言語.md）: 言語を英語にすると
サーバーの文・作り直しの止まった訳が英語になり、日本語（conftest の AUTOMAP_LANG=ja）では前と同じ字。クリップの状態の言葉は画面へ返す時に
今の言語で入れ、曲のデータの控え（songcache）には日本語のまま書く（言語を切り替えても前の言語の字が残らない）"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'app'))
from automap import i18n  # noqa: E402
from automap import __main__ as cli  # noqa: E402
import server  # noqa: E402
import njsbase  # noqa: E402

CLIPS = [{'state': s, 'reason': 'x'} for s in ('app', 'fixed', 'edited', 'user', 'legacy')]


def _en(monkeypatch):
    monkeypatch.setenv(i18n.ENV, 'en')


def test_clip_reasons_follow_language(monkeypatch):
    d = server.with_reasons({'clips': [dict(c) for c in CLIPS]})
    assert [c['reason'] for c in d['clips']] == ['', '固定', '手で直した', '利用者のクリップ', '前の形式（直したか分からない）']
    _en(monkeypatch)
    d = server.with_reasons({'clips': [dict(c) for c in CLIPS]})
    assert [c['reason'] for c in d['clips']] == ['', '#keep', 'edited by hand', 'your clip', 'old format (unknown whether edited)']


def test_cache_copy_keeps_japanese(monkeypatch):
    """控えに書く形は、英語の画面でも日本語の言葉（STATE_TEXT）。クリップの無い答えに項目を足さない"""
    _en(monkeypatch)
    d = server.with_reasons({'clips': [dict(c) for c in CLIPS], 'notes': []})
    keep = server.for_cache(d)
    assert [c['reason'] for c in keep['clips']] == [server.STATE_TEXT[c['state']] for c in CLIPS]
    assert d['clips'][1]['reason'] == '#keep'   # 渡した物は変えない
    assert server.for_cache({'n': 1}) == {'n': 1}


def test_server_messages(monkeypatch):
    with pytest.raises(ValueError, match='out/ の .nlmf だけを扱える'):
        server.out_file('../x.nlmf')
    _en(monkeypatch)
    with pytest.raises(ValueError, match=r'Only \.nlmf files in out/ can be used'):
        server.out_file('../x.nlmf')
    with pytest.raises(ValueError, match='No job to stop'):
        server.cancel_job('nope')


def test_njs_messages(monkeypatch):
    with pytest.raises(ValueError, match='NJS は数か null'):
        njsbase._value('x')
    _en(monkeypatch)
    with pytest.raises(ValueError, match='NJS must be a number or null'):
        njsbase._value(True)
    with pytest.raises(ValueError, match='NJS must be'):
        njsbase._value(999)


def test_compose_stop_message(monkeypatch):
    """作り直しの止まった訳（画面の作業の記録に出る）は今の言語。日本語は前と同じ字"""
    with pytest.raises(SystemExit) as e:
        cli.main(['compose', 'x.nlmf', '--stems', 'y'])
    assert str(e.value.code).startswith('compose は --form --style と一緒に使う')
    _en(monkeypatch)
    with pytest.raises(SystemExit) as e:
        cli.main(['compose', 'x.nlmf', '--stems', 'y'])
    assert str(e.value.code).startswith('compose must be used with --form --style')
