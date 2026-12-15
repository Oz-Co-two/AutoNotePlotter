# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""音を分ける部品の道具（tools/sep_install.py・tools/separate.py＝MIT・本体を読み込めない）の文の言語（2026-12-05・docs/開発メモ/多言語.md）:
道具は文の表 TEXT（キー → 日本語・英語）を持ち、環境変数 AUTOMAP_LANG か OS の表示言語で日本語か英語を出す（日本語は前と同じ字）。
アプリ（app/setup.py）は文をキーと値（Msg・msg_data）でも受け取り、言語パックで訳し直す（言語パックの言語にも）"""
import contextlib
import importlib.util
import io
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'app'))
from automap import config, i18n  # noqa: E402


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


si = _load('sep_install_text', 'tools/sep_install.py')


@pytest.mark.parametrize('env, want', [('ja', 'ja'), ('JA', 'ja'), ('ja-JP', 'ja'), ('en', 'en'), ('ko', 'en'), ('zh-Hant', 'en')])
def test_text_lang_from_env(monkeypatch, env, want):
    monkeypatch.setenv('AUTOMAP_LANG', env)
    assert si.text_lang() == want


@pytest.mark.parametrize('langid, want', [(0x0411, 'ja'), (0x0409, 'en'), (0x0412, 'en')])
def test_text_lang_from_os(monkeypatch, langid, want):
    """アプリから言語を渡されない（コマンドで直に動かした）時は OS の表示言語（日本語以外の OS では英語）"""
    monkeypatch.delenv('AUTOMAP_LANG', raising=False)
    k32 = types.SimpleNamespace(GetUserDefaultUILanguage=lambda: langid)
    monkeypatch.setattr(si, 'ctypes', types.SimpleNamespace(windll=types.SimpleNamespace(kernel32=k32)))
    assert si.text_lang() == want


def test_japanese_unchanged_and_english(monkeypatch, tmp_path):
    """日本語は前と同じ字・英語はキーの表の英語（同じキーと値）"""
    url = 'https://download.pytorch.org/whl/x.whl'
    import urllib.error
    e404 = urllib.error.HTTPError(url, 404, 'x', {}, None)
    monkeypatch.setenv('AUTOMAP_LANG', 'ja')
    assert si._net_error(e404, url) == 'ダウンロード元にファイルが無い（download.pytorch.org・404）。置き場が変わった＝アプリを更新する'
    assert si.check(tmp_path / 'none')['missing'] == ['まだインストールしていない']
    assert si._choose(None) == ('cpu', 'NVIDIA の GPU が見つからない → CPU 版（4 分の曲で 5〜10 分ほどかかる）')
    m = si.Msg('sep.miss.parts', list=[si.Msg('sep.chg.missing', label='Demucs'), 'x'])
    assert m == '部品が足りない: Demucs（無い）・x'
    monkeypatch.setenv('AUTOMAP_LANG', 'en')
    assert si._net_error(e404, url) == 'The file is not at the download source (download.pytorch.org, 404). The location has changed: update the app'
    assert si.check(tmp_path / 'none')['missing'] == ['Not installed yet']
    assert si.Msg('sep.miss.parts', list=[si.Msg('sep.chg.missing', label='Demucs'), 'x']) == 'Components are missing: Demucs (missing), x'
    assert m.text('en') == 'Components are missing: Demucs (missing), x' and m.key == 'sep.miss.parts'


def test_msg_data_and_json():
    """Msg は字のまま JSON にでき、msg_data でキーと値（並び・決まった区切りも）の形になる"""
    m = si.Msg('sep.err.plan', list=si.Join(' / ', [si.Msg('sep.plan.noEstimate'), 'b']))
    assert json.loads(json.dumps({'e': m}, ensure_ascii=False))['e'] == str(m)
    assert si.msg_data(m) == {'key': 'sep.err.plan', 'vars': {'list': {'join': ' / ', 'items': [{'key': 'sep.plan.noEstimate', 'vars': {}}, 'b']}}}
    assert si.msg_data(si.Msg('sep.miss.model', n=1, all=2))['vars'] == {'n': 1, 'all': 2}
    assert si.msg_data(['a', si.Msg('sep.unknown')]) == {'list': ['a', {'key': 'sep.unknown', 'vars': {}}]}
    import copy
    assert copy.deepcopy(m) == m and copy.deepcopy(m).key == m.key


def test_progress_events_carry_keys(monkeypatch):
    """インストールの進み具合（子のプロセスの JSON の行）は題のキー・文の形も持つ"""
    monkeypatch.setenv('AUTOMAP_LANG', 'en')
    evs = []
    rep = si._Reporter(evs.append)
    rep('download', 1, 2, 'torch.whl', force=True)
    rep('verify', 0, 1, si.Msg('sep.prog.verify'), force=True)
    assert evs[0]['label'] == 'Download the components (PyTorch, Demucs, etc.)' and evs[0]['label_key'] == 'sep.stage.download'
    assert 'msg_data' not in evs[0] and evs[1]['msg_data'] == {'key': 'sep.prog.verify', 'vars': {}}


def test_cli_in_english(monkeypatch, capsys):
    """コマンドで直に動かした時の字（日本語以外の OS では英語）"""
    monkeypatch.setenv('AUTOMAP_LANG', 'en')
    monkeypatch.setattr(si, 'detect_gpu', lambda: {'name': None, 'variant': 'cpu', 'why': si.Msg('sep.gpu.none')})
    assert si.main(['gpu']) == 0
    assert capsys.readouterr().out.strip() == 'no NVIDIA GPU → cpu: No NVIDIA GPU found → CPU version (a 4-minute song takes about 5–10 minutes)'
    with pytest.raises(SystemExit):
        si.main(['check'])
    assert capsys.readouterr().err.strip().endswith('error: --dir is required')


def test_separate_progress_in_english(monkeypatch):
    sep = _load('separate_text', 'tools/separate.py')
    for lang, first, end in (('ja', '曲の全体を 8 回計算して平均する（4 つのモデル・それぞれ 2 回ずらして）', '音を分ける 100%（8 回の計算が済んだ・0:10 かかった）'),
                             ('en', 'Computing the whole song 8 times and averaging (4 models, each shifted 2 times)',
                              'Separating 100% (8 runs done, took 0:10)')):
        monkeypatch.setenv('AUTOMAP_LANG', lang)
        t = [0.0]
        out = io.StringIO()
        p = sep.Progress(2, out=out, clock=lambda: t[0])
        p({'models': 4, 'model_idx_in_bag': 0, 'shift_idx': 0, 'audio_length': 100, 'segment_offset': 0, 'state': 'start'})
        t[0] = 10.0
        p.done()
        lines = out.getvalue().replace('\r', '\n').split('\n')
        assert lines[0] == first and lines[-2].strip() == end


# ---- アプリの側（app/setup.py の _tr・_loc_check） ----

@pytest.fixture
def app_lang(tmp_path, monkeypatch):
    """言語の土台（同梱の lang/ はそのまま・利用者のパックは tmp）→ 設定の場所"""
    import setup
    cfg = tmp_path / 'config.json'
    cfg.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(i18n, '_source', lambda: cfg)
    monkeypatch.delenv('AUTOMAP_LANG', raising=False)
    monkeypatch.setattr(i18n, '_ui_langid', lambda: 0x0411)
    monkeypatch.setattr(setup, '_sep_mod', lambda: si)
    i18n.forget()
    yield setup, cfg, tmp_path / 'lang'
    i18n.forget()


def test_app_translates_tool_text(app_lang, monkeypatch, tmp_path):
    """アプリは道具の文をキーで訳し直す: 日本語＝道具の表の日本語・英語＝lang/en.json・言語パック（ko）＝そのパックの訳か英語。
    道具の字がどの言語で作られていても（子のプロセスは英語で出していても）同じ答え"""
    setup, cfg, user = app_lang
    monkeypatch.setenv('AUTOMAP_LANG', 'en')            # 道具の字は英語で作る
    m = si.Msg('sep.miss.parts', list=[si.Msg('sep.chg.missing', label='Demucs'), 'x'])
    monkeypatch.delenv('AUTOMAP_LANG')
    assert setup._tr(m) == '部品が足りない: Demucs（無い）・x'
    config.update({'lang': 'en'}, cfg)
    assert setup._tr(m) == 'Components are missing: Demucs (missing), x'
    user.mkdir()
    (user / 'ko.json').write_text(json.dumps({'lang.name': '한국어', 'sep.chg.missing': '{label}（없음）'}, ensure_ascii=False), encoding='utf-8')
    config.update({'lang': 'ko'}, cfg)
    assert setup._tr(m) == 'Components are missing: Demucs（없음）, x'
    assert setup._tr(si.msg_data(m)) == setup._tr(m) and setup._tr('前の版の字') == '前の版の字' and setup._tr(None) == ''
    c = setup._loc_check(si.check(tmp_path / 'none'))
    assert c['missing'] == ['Not installed yet']


def test_app_sep_state_in_english(app_lang, tmp_path, monkeypatch):
    """準備の窓に出る音を分ける部品の様子（足りない物）も今の言語"""
    setup, cfg, user = app_lang
    monkeypatch.setattr(setup, 'DEV_SEP', tmp_path / 'no-venv-sep' / 'python.exe')   # 開発の PC の .venv-sep を見ない
    pack = tmp_path / 'pack'
    config.update({'lang': 'en', 'sep_dir': str(pack)}, cfg)
    st = setup.sep_state(config.load(cfg))   # 設定の sep_dir に何も無い＝入っていない（案内ファイル・開発の .venv-sep も無い）
    assert st['missing'] == ['Not installed yet'] and st['kind'] is None
    pack.mkdir()
    (pack / 'state.json').write_text('{"variant": "cpu"}', encoding='utf-8')   # 入れかけ＝その置き場（道具の文を訳し直す）
    st = setup.sep_state(config.load(cfg))
    assert st['kind'] == 'pack' and st['missing'][0].startswith('The installation stopped partway')
    config.update({'lang': None}, cfg)
    assert setup.sep_state(config.load(cfg))['missing'][0].startswith('インストールが途中で止まっている')
