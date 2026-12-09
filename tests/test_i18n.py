# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""多言語（言語パック・automap/i18n.py・app/langpack.py・tools/i18n/langcheck.py・docs/開発メモ/多言語.md）を確かめる:
重ね方（選んだ言語の利用者のパック → 同梱 → 利用者の en → 同梱の en → コードの日本語）・日本語はコードの既定の文（同梱の ja.json は層にしない）・
捨てる物（'<'・文字でない値・形の違うキー・注釈・空の値・頭がオブジェクトでない・大きすぎる）・言語の決め方（環境変数 → 設定 → OS の表示言語・
自動は ja と en だけ・パックが無くなったら OS で）・T の穴・インストールの守り（UNC・名前・中身）・ひな形がそのままパックとして読める・
利用者のパックの置き場・受け口（合言葉が要る・辞書・選ぶ・インストール）・確かめの道具が通る／見つける。
conftest は AUTOMAP_LANG=ja にしている＝言語の決め方を見るテストは外す"""
import http.client
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'app'))
from automap import config, i18n  # noqa: E402


def _load_tool():
    """tools/i18n/langcheck.py（名前を変えて読む＝app/check.py などとぶつけない）"""
    import importlib.util
    spec = importlib.util.spec_from_file_location('anp_langcheck', ROOT / 'tools' / 'i18n' / 'langcheck.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


i18n_check = _load_tool()


def _w(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
    return p


@pytest.fixture
def env(tmp_path, monkeypatch):
    """同梱の訳（tmp の bundled/）・設定の写し（tmp/config.json → 利用者のパックは tmp/lang/）・覚えた物を捨てる"""
    b = tmp_path / 'bundled'
    _w(b / 'ja.json', {'a.x': 'あ', 'a.y': 'い {n} 個', 'a.z': 'う'})
    _w(b / 'en.json', {'lang.name': 'English', 'a.x': 'A', 'a.y': '{n} items'})
    monkeypatch.setattr(i18n, 'BUNDLED', b)
    cfg = tmp_path / 'config.json'
    cfg.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(i18n, '_source', lambda: cfg)
    monkeypatch.delenv(i18n.ENV, raising=False)
    monkeypatch.setattr(i18n, '_ui_langid', lambda: 0x0411)   # OS は日本語
    i18n.forget()
    yield cfg, tmp_path / 'lang', b
    i18n.forget()


def test_layers_and_fallback(env):
    """選んだ言語の利用者のパック → 同梱 → 利用者の en → 同梱の en → コードの日本語。同梱の ja.json は層にしない"""
    cfg, user, b = env
    _w(user / 'ko.json', {'lang.name': '한국어', 'a.x': '가'})
    _w(user / 'en.json', {'a.y': '{n} things'})
    _w(b / 'ko.json', {'a.x': '同梱の ko（利用者の物に負ける）', 'a.z': '다'})
    assert i18n.merged('ko') == {'a.x': '가', 'a.y': '{n} things', 'a.z': '다'}
    assert i18n.merged('en') == {'a.x': 'A', 'a.y': '{n} things'}
    assert i18n.merged('ja') == {}                       # 日本語はコードの既定の文
    _w(user / 'ja.json', {'a.z': '言い換え'})
    assert i18n.merged('ja') == {'a.z': '言い換え'}       # 利用者の ja.json だけは日本語を言い換えられる・en へは落ちない
    config.update({'lang': 'ko'}, cfg)
    assert i18n.T('a.x', 'あ') == '가' and i18n.T('a.y', 'い {n} 個', n=3) == '3 things' and i18n.T('no.key', '既定') == '既定'


def test_parse_drops_unsafe_and_odd_values():
    """'<' を含む値・文字でない値・形の違うキー・空の値・注釈は捨てる（予約のキーは meta へ）。頭がオブジェクトでない・JSON でない・大きすぎるは読まない"""
    raw = json.dumps({'//note': 'ja: x', 'lang.name': 'X', 'ok.k': 'fine', 'bad.lt': 'a <b>x</b>', 'bad.num': 3, 'bad key': 'x',
                      'empty.k': '', 'long.k': 'x' * (i18n.MAX_VALUE + 1)}).encode('utf-8')
    p = i18n.parse(raw)
    assert p['values'] == {'ok.k': 'fine'} and p['meta'] == {'lang.name': 'X'} and p['error'] is None
    assert sorted(w for _, w in p['problems']) == ['key', 'long', 'lt', 'type']
    assert i18n.parse(b'[1, 2]')['error'] == 'not-object'
    assert i18n.parse(b'{"a": ')['error'] == 'not-json'
    assert i18n.parse(b' ' * (i18n.MAX_FILE + 1))['error'] == 'too-big'
    assert i18n.parse('﻿{"k.a": "BOM つき"}'.encode('utf-8'))['values'] == {'k.a': 'BOM つき'}


def test_dropped_lt_value_falls_back(env):
    """パックの '<' を含む値は捨てられ、下の層（英語・日本語）に落ちる"""
    cfg, user, b = env
    _w(user / 'xx.json', {'a.x': '<img src=x onerror=alert(1)>', 'a.z': 'Z'})
    config.update({'lang': 'xx'}, cfg)
    assert i18n.T('a.x', 'あ') == 'A' and i18n.T('a.z', 'う') == 'Z'
    it = next(x for x in i18n.listing() if x['code'] == 'xx')
    assert it['translated'] == 1 and it['problems'] == 1


@pytest.mark.parametrize('langid, want', [(0x0411, 'ja'), (0x0409, 'en'), (0x0809, 'en'), (0x0412, 'en'), (0x0804, 'en')])
def test_os_language_decides_first(env, monkeypatch, langid, want):
    """設定に言語が無ければ OS の表示言語（日本語なら ja・ほかは en）。入れたパック（ko）があっても自動では選ばない"""
    cfg, user, b = env
    _w(user / 'ko.json', {'a.x': '가'})
    monkeypatch.setattr(i18n, '_ui_langid', lambda: langid)
    assert i18n.current() == want and i18n.lang() == want


def test_setting_fixes_language_and_falls_back(env, monkeypatch):
    """設定で選ぶと OS によらず固定・選んだパックが無くなったら OS で決める・環境変数が勝つ（'auto' は設定を見ずに OS）"""
    cfg, user, b = env
    ko = _w(user / 'ko.json', {'a.x': '가'})
    monkeypatch.setattr(i18n, '_ui_langid', lambda: 0x0409)
    i18n.choose('ko')
    assert config.load(cfg)['lang'] == 'ko' and i18n.lang() == 'ko' and i18n.T('a.x', 'あ') == '가'
    i18n.choose('ja')
    assert i18n.lang() == 'ja' and i18n.T('a.x', 'あ') == 'あ'
    i18n.choose('ko')
    ko.unlink()
    assert i18n.lang() == 'en'                      # パックが無くなった → OS（英語）
    i18n.choose('auto')
    assert 'lang' not in config.load(cfg)
    with pytest.raises(ValueError):
        i18n.choose('ko')                           # 無いパックは選べない
    monkeypatch.setenv(i18n.ENV, 'ja')
    assert i18n.lang() == 'ja'
    monkeypatch.setenv(i18n.ENV, 'auto')
    config.update({'lang': 'en'}, cfg)
    monkeypatch.setattr(i18n, '_ui_langid', lambda: 0x0411)
    assert i18n.lang() == 'ja'                      # auto＝設定を見ずに OS


def test_fill_holes():
    """穴 {name} は 1 回で値に（値の中の {…} は読み直さない・知らない穴はそのまま）"""
    assert i18n.fill('{a} と {b}', {'a': '{b}', 'b': 2}) == '{b} と 2'
    assert i18n.fill('{a} {zz}', {'a': 1}) == '1 {zz}'
    assert i18n.T('x.never', '既定 {n}', n=5) == '既定 5'


def test_install_guards_and_copies(env, tmp_path):
    """インストール: UNC・名前の形・無いファイル・JSON でない・訳が無い物は断る（ファイルに触る前に場所と名前を確かめる）。入れた物は利用者の置き場へ
    （同じ記号は置き換える）・同梱の訳は写さない"""
    cfg, user, b = env
    src = tmp_path / 'src'
    for bad in ('\\\\host\\share\\ko.json', '//host/share/ko.json', ''):
        with pytest.raises(ValueError):
            i18n.install(bad)
    with pytest.raises(ValueError):
        i18n.install(str(_w(src / 'ko (1).json', {'a.x': '가'})))     # 名前の形
    with pytest.raises(ValueError):
        i18n.install(str(src / 'zz.json'))                            # 無い
    (src / 'bad.json').write_text('[1]', encoding='utf-8')
    with pytest.raises(ValueError):
        i18n.install(str(src / 'bad.json'))                           # 頭がオブジェクトでない
    with pytest.raises(ValueError):
        i18n.install(str(_w(src / 'none.json', {'other.key': 'x'})))   # このアプリの訳が無い
    got = i18n.install(str(_w(src / 'ko.json', {'lang.name': '한국어', 'a.x': '가', 'a.y': '<b>'})))
    assert got['code'] == 'ko' and got['translated'] == 1 and got['problems'] == 1 and not got['replaced']
    assert (user / 'ko.json').is_file() and not (user / 'en.json').exists()
    assert i18n.install(str(_w(src / 'ko.json', {'a.x': '가가'})))['replaced']
    assert [x['code'] for x in i18n.listing()] == ['ja', 'en', 'ko']


def test_template_reads_back_as_pack(env):
    """ひな形: キーごとに注釈の行（日本語と英語）と、選んだ言語の今の訳か空。名前は template.<記号>.json＝パックとしては読まない。
    名前を変えればそのままパックとして読める（注釈のキーと空の値は読み飛ばす）"""
    cfg, user, b = env
    _w(user / 'ko.json', {'lang.name': '한국어', 'a.x': '가'})
    r = i18n.template('ko')
    p = Path(r['path'])
    assert p.name == 'template.ko.json' and r['keys'] == 3
    d = json.loads(p.read_text(encoding='utf-8'))
    assert d['//a.y'] == 'ja: い {n} 個 ｜ en: {n} items' and d['a.x'] == '가' and d['a.y'] == '' and d['lang.name'] == '한국어'
    assert [x['code'] for x in i18n.listing()] == ['ja', 'en', 'ko']   # ひな形は一覧に出ない
    pk = i18n.parse(p.read_bytes())
    assert pk['values'] == {'a.x': '가'} and not pk['problems'] and pk['error'] is None


def test_user_dir_follows_config(tmp_path):
    """利用者のパックの置き場: 設定ファイルの隣の lang/（配布物＝<LOCALAPPDATA>/AutoNotePlotter/lang）・開発の PC の設定なら app/lang.local"""
    assert config.lang_dir(tmp_path / 'c' / 'config.json') == tmp_path / 'c' / 'lang'
    assert config.lang_dir(config.DEV) == config.ROOT / 'app' / 'lang.local'
    assert config.lang_dir(config.app_dir() / 'config.json') == config.app_dir() / 'lang'


# ---- 受け口（本物の HTTP・tests/test_server_http.py と同じ立て方） ----

@pytest.fixture
def srv(tmp_path, monkeypatch, env):
    import server
    monkeypatch.setattr(server, 'OUT', server.OUT)
    monkeypatch.setattr(server, 'CACHE', server.CACHE)
    cfg, user, b = env
    monkeypatch.setattr(server, 'CONFIG', cfg)
    monkeypatch.setattr(i18n, '_source', lambda: server.CONFIG)   # サーバーの決まり（server.CONFIG を読む）
    (tmp_path / 'out').mkdir()
    (tmp_path / 'cache').mkdir()
    s = server.make_server(0, tmp_path / 'out', tmp_path / 'cache')
    th = threading.Thread(target=s.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    th.start()
    try:
        yield s.server_address[1], server, env
    finally:
        s.shutdown()
        s.server_close()
        th.join(5)


def _req(server, port, method, path, body=None, key=True):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        data = json.dumps(body).encode('utf-8') if body is not None else None
        h = {'X-Automap': '1', 'Content-Type': 'application/json'}
        if key:
            h[server.KEY_HEADER] = server.TOKEN
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        return r.status, json.loads(r.read().decode('utf-8') or 'null')
    finally:
        c.close()


def test_routes(srv, tmp_path):
    """/api/lang は合言葉が要る・辞書は今の言語の物・選ぶと設定に書く・インストールは確かめてから・ひな形・フォルダを開く（差し替え）"""
    import langpack
    port, server, (cfg, user, b) = srv
    assert _req(server, port, 'GET', '/api/lang/dict', key=False)[0] == 403
    st, d = _req(server, port, 'GET', '/api/lang/dict')
    assert st == 200 and d == {'lang': 'ja', 'dict': {}}
    st, d = _req(server, port, 'POST', '/api/lang/set', {'lang': 'en'})
    assert st == 200 and d['lang'] == 'en' and config.load(cfg)['lang'] == 'en'
    assert _req(server, port, 'GET', '/api/lang/dict')[1]['dict'] == {'a.x': 'A', 'a.y': '{n} items'}
    assert _req(server, port, 'POST', '/api/lang/set', {'lang': 'zz'})[0] == 400
    assert _req(server, port, 'POST', '/api/lang/install', {'path': '\\\\evil\\share\\ko.json'})[0] == 400
    src = _w(tmp_path / 'dl' / 'ko.json', {'lang.name': '한국어', 'a.x': '가'})
    st, d = _req(server, port, 'POST', '/api/lang/install', {'path': str(src)})
    assert st == 200 and d['code'] == 'ko' and [x['code'] for x in d['status']['list']] == ['ja', 'en', 'ko']
    st, d = _req(server, port, 'POST', '/api/lang/template', {'code': 'ko'})
    assert st == 200 and Path(d['path']).parent == user
    opened = []
    old = langpack.OPENER
    langpack.OPENER = opened.append
    try:
        assert _req(server, port, 'POST', '/api/lang/open', {})[0] == 200 and opened == [str(user)]
    finally:
        langpack.OPENER = old
    st, d = _req(server, port, 'GET', '/api/lang')
    assert st == 200 and d['setting'] == 'en' and d['dir'] == str(user)


def test_server_text_follows_language(srv):
    """サーバーの文（app/setup.py の T）も同じ辞書を引く"""
    import setup
    port, server, (cfg, user, b) = srv
    _w(user / 'en.json', {'srv.setup.noWork': 'The work folder has not been chosen yet'})
    assert setup.T('srv.setup.noWork', '作業フォルダがまだ決まっていません') == '作業フォルダがまだ決まっていません'
    config.update({'lang': 'en'}, cfg)
    assert setup.T('srv.setup.noWork', '作業フォルダがまだ決まっていません') == 'The work folder has not been chosen yet'


# ---- 作った名前の字（automap/namewords.py）と別のプロセスへの言語の届け方 ----

def _words():
    from automap import namewords
    return namewords.ui_lang(), namewords.app_label(), namewords.keep_word(), namewords.section_name('サビ')


def test_namewords_follow_language(env, monkeypatch):
    """書く字は画面の言語で 2 通り: 日本語＝「自動」「固定」「サビ」（前と同じ）・ほか（英語・入れたパック）＝Auto・#keep・Chorus。
    環境変数 AUTOMAP_LANG（アプリが子のプロセスへ渡す）が勝つ・パックが子の場所に無くても日本語以外の道のまま"""
    from automap import new_project as NP
    cfg, user, b = env
    an = {'structure': {'sections': [{'start': 0.0, 'end': 8.0, 'label': 'S1', 'name': 'サビ'}]}}
    assert _words() == ('ja', '自動', '固定', 'サビ') and NP.markers_from_analysis(an)[0]['name'] == 'サビ'
    config.update({'lang': 'en'}, cfg)
    assert _words() == ('en', 'Auto', '#keep', 'Chorus') and NP.markers_from_analysis(an)[0]['name'] == 'Chorus'
    _w(user / 'ko.json', {'a.x': '가'})
    config.update({'lang': 'ko'}, cfg)
    assert _words() == ('ko', 'Auto', '#keep', 'Chorus')
    monkeypatch.setenv(i18n.ENV, 'ja')
    assert _words() == ('ja', '自動', '固定', 'サビ')
    monkeypatch.setenv(i18n.ENV, 'zz')
    assert _words() == ('zz', 'Auto', '#keep', 'Chorus')


def test_cover_clips_written_in_language(env):
    """作り直し（compose の _cover_clips）が書く作ったクリップの名前の頭も言語の土台に付いてくる（差し替えなし）"""
    from automap import __main__ as cli
    from automap import nlmf
    cfg, user, b = env
    dk = 'expertplusstandard.dat'
    proj = lambda: {'format': 'nlmf', 'version': 2, 'bpm': 120, 'tempoParts': [], 'notesLanes': 1, 'lightLanes': 1,  # noqa: E731
                    'markers': [{'beat': 0, 'name': 'A'}, {'beat': 8, 'name': 'サビ 固定'}], 'laneStates': {'mute': [], 'solo': [], 'lock': []},
                    'difficulties': {dk: {'name': 'ExpertPlusStandard.dat', 'v3': True, 'base': {}, 'notes': [], 'bombs': [], 'walls': [], 'arcs': [],
                                          'chains': [], 'lightEvents': [], 'sections': []}}}
    notes = [{'beat': x + 0.0, 'x': 1 + (i % 2), 'y': 0, 'c': i % 2, 'd': 1} for i, x in enumerate(range(1, 16))]
    labels = lambda p: [s['label'] for s in sorted(nlmf.note_clips(p['difficulties'][dk]), key=lambda s: s['beat'])]  # noqa: E731
    p = proj()
    nlmf.put_note_lane(p, {dk: cli._cover_clips(p, notes, 16)})
    assert labels(p) == ['自動 A', '自動 サビ']
    config.update({'lang': 'en'}, cfg)
    p = proj()
    nlmf.put_note_lane(p, {dk: cli._cover_clips(p, notes, 16)})
    assert labels(p) == ['Auto A', 'Auto サビ']   # マーカーの名前（利用者のデータ）は訳さない・固定の字は外す


def test_cli_language_rule(env, monkeypatch):
    """コマンド（python -m automap）を AUTOMAP_LANG 無しで動かした時: 設定で選んだ言語・自動なら OS によらず日本語（前と同じ答え）"""
    from automap import __main__ as cli
    cfg, user, b = env
    monkeypatch.setattr(i18n, '_ui_langid', lambda: 0x0409)   # OS は英語
    assert i18n.lang() == 'en' and i18n.cli_lang() == 'ja'
    config.update({'lang': 'en'}, cfg)
    assert i18n.cli_lang() == 'en'
    config.update({'lang': 'zz'}, cfg)
    assert i18n.cli_lang() == 'ja'   # 無いパック
    config.update({'lang': None}, cfg)
    with pytest.raises(SystemExit):
        cli.main(['compose', '--help'])   # 引数を読む前に言語を決める
    import os
    assert os.environ[i18n.ENV] == 'ja'


@pytest.mark.parametrize('lang, want', [('ja', 'ja 自動 固定 サビ'), ('en', 'en Auto #keep Chorus')])
def test_child_processes_get_language(tmp_path, monkeypatch, lang, want):
    """アプリが起こす別のプロセス（作り直し＝server.start_job・取り込み＝importer.run_cmd・展開＝expand._run_one）に、今の画面の言語が
    AUTOMAP_LANG で届き、子の作った名前の字もその言語になる（アプリのプロセスの環境変数に言語が無くても）"""
    import expand
    import importer
    import server
    cfg = tmp_path / 'config.json'
    cfg.write_text(json.dumps({'lang': lang}), encoding='utf-8')
    monkeypatch.setattr(server, 'CONFIG', cfg)
    monkeypatch.setattr(i18n, '_source', lambda: server.CONFIG)
    monkeypatch.delenv(i18n.ENV, raising=False)
    i18n.forget()
    code = ("import os; from automap import namewords as n; "
            "print('LANG', os.environ.get('AUTOMAP_LANG'), n.app_label(), n.keep_word(), n.section_name('サビ'))")
    cmd = [sys.executable, '-c', code]
    j = server.start_job(None, [('x', cmd)], kind='i18n-test')
    import time
    for _ in range(600):
        if server.JOBS[j['id']]['state'] != 'running':
            break
        time.sleep(0.05)
    server.JOBS.pop(j['id'], None)
    assert j['state'] == 'done' and f'LANG {want}' in j['log'], j['log']
    job = {'id': 'i18n-imp', 'log': ''}
    importer.run_cmd(job, cmd)
    assert f'LANG {want}' in job['log'], job['log']
    job = {'id': 'i18n-xp', 'log': ''}
    expand._run_one(job, cmd, {}, 'Expert')
    assert f'LANG {want}' in job['log'], job['log']
    i18n.forget()


# ---- 訳のファイルのまとめ（tools/i18n/merge.py） ----

def test_merge_three_way(tmp_path):
    """組の訳のファイルは分かれた所から変えた・足した・消したキーだけを入れる（組が触っていないキーは今のまま）・両方が違う字に変えたらぶつかり。
    worktree のフォルダからも読める・書く時は lang.name を頭に、ほかはキーの順"""
    import importlib.util
    spec = importlib.util.spec_from_file_location('anp_langmerge', ROOT / 'tools' / 'i18n' / 'merge.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    base = {'lang.name': 'English', 'top.gen': 'Regenerate', 'top.old': 'Old', 'ui.close': 'Close'}
    ours = dict(base, **{'top.gen': 'Regen!', 'ui.later': 'Later'})                 # まとめ役が直した・足した
    a = dict(base, **{'xp.a': 'A', 'top.old': 'Old'})                               # 組 A: xp. を足した（top.gen は前のまま）
    b = {k: v for k, v in base.items() if k != 'top.old'}
    b['tl.b'] = 'B'                                                                  # 組 B: tl. を足し、top.old を消した
    got, clash = m.union(ours, [('A', base, a), ('B', base, b)], 'lang/en.json')
    assert clash == [] and got == {'lang.name': 'English', 'top.gen': 'Regen!', 'ui.close': 'Close', 'ui.later': 'Later', 'xp.a': 'A', 'tl.b': 'B'}
    _, clash = m.union(ours, [('C', base, dict(base, **{'top.gen': 'Remake'}))], 'lang/en.json')
    assert len(clash) == 1 and 'top.gen' in clash[0]
    _w(tmp_path / 'wt' / 'lang' / 'en.json', a)
    assert m.read(tmp_path / 'wt', 'lang/en.json') == a and m.read(tmp_path / 'wt', 'lang/checked/en.json') == {}
    m.write(got, 'lang/en.json', tmp_path / 'out')
    assert list(json.loads((tmp_path / 'out' / 'lang' / 'en.json').read_text(encoding='utf-8'))) == \
        ['lang.name', 'tl.b', 'top.gen', 'ui.close', 'ui.later', 'xp.a']


# ---- 確かめの道具（tools/i18n/langcheck.py） ----

def test_tool_passes():
    """今のコード・lang/ja.json・lang/en.json・見直しの控えがそろっている（落ちたら tools/i18n/langcheck.py の出す一覧を直す）"""
    assert i18n_check.problems() == []


def _mini(root, js, en, ja_doc=None, py=''):
    (root / 'app' / 'static' / 'js').mkdir(parents=True)
    (root / 'automap').mkdir()
    (root / 'app' / 'static' / 'index.html').write_text('<p data-i18n="h.p">字</p><b data-i18n-t="h.t" title="題">x</b>', encoding='utf-8')
    (root / 'app' / 'static' / 'js' / 'a.js').write_text("import {t, tf, th} from './i18n.js';\n" + js, encoding='utf-8')
    (root / 'app' / 'b.py').write_text('from automap.i18n import T\n' + py, encoding='utf-8')
    _w(root / 'lang' / 'en.json', dict({'lang.name': 'English'}, **en))
    cat, _ = i18n_check.collect(root)
    i18n_check.write_ja(cat, root) if ja_doc is None else _w(root / 'lang' / 'ja.json', ja_doc)
    return i18n_check.problems(root)


def test_tool_finds_problems(tmp_path):
    """同じキーで違う既定の文・既定の文の '<'・英語の穴の食い違い・足りない／余るキー・印の対・ja.json の古さ・見直し・文字でないキーを見つける"""
    ok = _mini(tmp_path / 'ok', "t('k.a', 'あ'); tf('k.b', '{n} 個', {n: 1}); th('k.c', '{b}太{/b}');",
               {'h.p': 'P', 'h.t': 'T', 'k.a': 'A', 'k.b': '{n} items', 'k.c': '{b}bold{/b}', 'k.py': 'Py {x}'}, py="T('k.py', 'パイ {x}', x=1)\n")
    assert [p for p in ok if '見直し' not in p] == []
    probs = _mini(tmp_path / 'ng', "t('k.a', 'あ'); t('k.a', 'い'); th('k.c', '{b}太'); t(x, 'y'); tf('k.d', '<b>', {});\n"
                  "// t('k.comment', '注釈の中は拾わない')\nconst r = /['\"]/g; t('k.e', 'え');",
                  {'h.p': 'P', 'k.a': 'A <', 'k.c': 'C', 'k.d': 'D', 'k.e': 'E {n}', 'k.zz': 'extra'}, ja_doc={'old': 'x'})
    text = '\n'.join(probs)
    for want in ('同じキーで違う既定の文: k.a', '飾りの印の対が合わない: k.c', '文字のまま書く', '既定の文に「<」がある', 'ja.json がコードと違う',
                 '足りないキー', 'h.t', '余るキー', 'k.zz', '「<」がある', '穴が日本語と違う: k.e', '見直しが要る'):
        assert want in text, want
    assert 'k.comment' not in text


def test_review_marks(tmp_path):
    """英語を確かめた時の日本語の控えと今の日本語が違うキー＝見直しが要る（控えを今の日本語にすれば消える）"""
    root = tmp_path / 'r'
    en = {'h.p': 'P', 'h.t': 'T', 'k.a': 'A'}
    _mini(root, "t('k.a', 'あ');", en)
    cat, _ = i18n_check.collect(root)
    _w(root / 'lang' / 'checked' / 'en.json', {k: v['ja'] for k, v in cat.items()})
    assert i18n_check.problems(root) == []
    js = root / 'app' / 'static' / 'js' / 'a.js'
    js.write_text(js.read_text(encoding='utf-8').replace("'あ'", "'ああ'"), encoding='utf-8')
    cat, _ = i18n_check.collect(root)
    i18n_check.write_ja(cat, root)
    assert i18n_check.review(cat, root) == [('k.a', 'あ', 'ああ')]
    assert any('見直しが要るキー 1 個' in p for p in i18n_check.problems(root))


def test_state_memo(env, monkeypatch):
    """続けて引く間は、設定・パックのファイルを確かめ直さない（MEMO_SEC）。言語を選ぶ・パックをインストールする・設定の場所や
    AUTOMAP_LANG が変わる時は、すぐ確かめ直す"""
    cfg, user, b = env
    monkeypatch.setattr(i18n, 'MEMO_SEC', 60)
    calls = []
    real = i18n._key
    monkeypatch.setattr(i18n, '_key', lambda p: (calls.append(1), real(p))[1])
    assert i18n.T('a.x', 'あ') == 'あ'
    n = len(calls)
    for _ in range(50):
        assert i18n.T('a.x', 'あ') == 'あ'
    assert len(calls) == n                      # 続けて引く間は確かめ直さない
    cfg.write_text(json.dumps({'lang': 'en'}), encoding='utf-8')
    assert i18n.T('a.x', 'あ') == 'あ'          # 設定をじかに書いただけでは、次の確かめ直しまで前のまま
    i18n.recheck()
    assert i18n.T('a.x', 'あ') == 'A'
    assert i18n.choose('auto')['lang'] == 'ja' and i18n.T('a.x', 'あ') == 'あ'   # 選ぶとすぐ効く
    assert i18n.choose('en')['lang'] == 'en' and i18n.T('a.x', 'あ') == 'A'
    src = _w(cfg.parent / 'src' / 'en.json', {'a.x': 'AA'})
    i18n.install(str(src))
    assert i18n.T('a.x', 'あ') == 'AA'          # インストールもすぐ効く
    monkeypatch.setenv(i18n.ENV, 'ja')
    assert i18n.T('a.x', 'あ') == 'あ'          # AUTOMAP_LANG が変わればすぐ
    monkeypatch.delenv(i18n.ENV)
    other = cfg.parent / 'other' / 'config.json'
    _w(other, {})
    assert i18n.state(other)[0] == 'ja' and i18n.state(cfg)[0] == 'en'           # 設定の場所が違えば別に確かめる
