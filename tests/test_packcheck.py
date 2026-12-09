# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""言語パックの確かめ（tools/i18n/packcheck.py・訳の Pull Request の自動の確かめ・CONTRIBUTING.md）:
アプリの読み方（automap/i18n.py）と決まりの値が同じ・通したパックはアプリが 1 つも捨てない・決まりごとに 1 つずつ落ちる・
新しい言語の割合の境目・--base の「更新」・--changed の変えてよいファイル・文書（日本語と English）のそろい・GitHub の設定ファイルの守り。
素材は en.json から作った作り物の言語 xx（他人の訳・実在の言語の訳は使わない）。"""
import importlib.util
import json
import re
import subprocess

import pytest

from automap import i18n

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _tool():
    spec = importlib.util.spec_from_file_location('anp_packcheck', ROOT / 'tools' / 'i18n' / 'packcheck.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PC = _tool()
JA, EN = PC.read_src(ROOT)


def _doc(**over):
    """作り物の言語 xx のパック（全部のキーを「[xx] 英語」で＝穴・印は英語と同じ）"""
    d = {'lang.name': 'XX', 'lang.author': 'Tester', 'lang.for': 'v2.0.0'}
    d.update({k: '[xx] ' + EN[k] for k in sorted(JA)})
    for k, v in over.items():
        k = k.replace('__', '.')
        if v is None:
            d.pop(k, None)
        else:
            d[k] = v
    return d


def _raw(d):
    return json.dumps(d, ensure_ascii=False, indent=1).encode('utf-8')


def _check(raw, name='xx.json', mode='new', known=()):
    return PC.check_pack(name, raw, JA, EN, mode, known=known)


def _app_drops(raw):
    """アプリ（automap/i18n.parse）が捨てる・読まない物があるか"""
    pk = i18n.parse(raw)
    return bool(pk['error'] or pk['problems'])


def _key(pred):
    return next(k for k in sorted(JA) if pred(JA[k], EN[k]))


K_PLAIN = _key(lambda j, e: not PC.LC.holes(j) and not PC.marks(j) and not PC.urls(e))
K_HOLE = _key(lambda j, e: PC.LC.holes(j) and not PC.marks(j))
K_MARK = _key(lambda j, e: PC.marks(j).get('b'))


# ---- アプリと同じ決まり ----

def test_rules_match_app():
    """決まりの値が automap/i18n.py と同じ（どちらかを変えたら両方を直す）"""
    assert PC.CODE_RE.pattern == i18n.CODE_RE.pattern
    assert PC.KEY_RE.pattern == i18n.KEY_RE.pattern
    assert PC.RESERVED == i18n.RESERVED
    assert PC.MAX_FILE == i18n.MAX_FILE
    assert PC.MAX_VALUE == i18n.MAX_VALUE


@pytest.mark.parametrize('name', ['ko.json', 'zh-Hant.json', 'pt_BR.json', 'KO.JSON', 'template.ko.json', 'ko.txt', 'ko', '.json',
                                  'a b.json', 'x' * 33 + '.json', 'x' * 32 + '.json', 'ko.json.json', 'é.json'])
def test_name_rule_same_as_app(name):
    assert PC.code_of(name) == i18n.check_name(name)


def test_good_pack_passes_and_app_drops_nothing():
    raw = _raw(_doc())
    r = _check(raw)
    assert r.ok, r.errors
    assert r.translated == r.total == len(JA)
    assert not _app_drops(raw)


def test_repo_english_passes():
    """同梱の英語（lang/en.json）は全部のキーがそろって通る"""
    r = _check((ROOT / 'lang' / 'en.json').read_bytes(), name='en.json')
    assert r.mode == 'en' and r.ok, r.errors


def test_english_needs_every_key_and_no_extra():
    d = json.loads((ROOT / 'lang' / 'en.json').read_text(encoding='utf-8'))
    d.pop(K_PLAIN)
    assert not _check(_raw(d), name='en.json').ok
    d = json.loads((ROOT / 'lang' / 'en.json').read_text(encoding='utf-8'))
    d['no.such.key'] = 'x'
    assert not _check(_raw(d), name='en.json').ok


# 決まりごとに 1 つずつ落ちる（アプリも捨てる物は app=True）
CASES = [
    ('lt', lambda: _raw(_doc(**{K_PLAIN.replace('.', '__'): 'a <b> c'})), True),
    ('long', lambda: _raw(_doc(**{K_PLAIN.replace('.', '__'): 'x' * (i18n.MAX_VALUE + 1)})), True),
    ('type', lambda: _raw(_doc(**{K_PLAIN.replace('.', '__'): 3})), True),
    ('key', lambda: _raw(dict(_doc(), **{'bad key!': 'x'})), True),
    ('not-json', lambda: b'{"lang.name": "XX",', True),
    ('not-object', lambda: b'["x"]', True),
    ('not-utf8', lambda: '{"lang.name": "é"}'.encode('latin-1'), True),
    ('too-big', lambda: _raw(dict(_doc(), **{'//pad': 'x' * i18n.MAX_FILE})), True),
    ('hole-missing', lambda: _raw(_doc(**{K_HOLE.replace('.', '__'): 'no hole'})), False),
    ('hole-unknown', lambda: _raw(_doc(**{K_HOLE.replace('.', '__'): '[xx] ' + EN[K_HOLE] + ' {zzz}'})), False),
    ('mark-unbalanced', lambda: _raw(_doc(**{K_MARK.replace('.', '__'): EN[K_MARK].replace('{/b}', '', 1)})), False),
    ('mark-added', lambda: _raw(_doc(**{K_PLAIN.replace('.', '__'): '{b}x{/b}'})), False),
    ('url', lambda: _raw(_doc(**{K_PLAIN.replace('.', '__'): 'see https://example.com/x'})), False),
    ('www', lambda: _raw(_doc(**{K_PLAIN.replace('.', '__'): 'see www.example.com'})), False),
    ('author-url', lambda: _raw(_doc(**{'lang__author': 'Me https://example.com'})), False),
    ('no-name', lambda: _raw(_doc(lang__name=None)), False),
    ('no-author', lambda: _raw(_doc(lang__author=None)), False),
    ('no-for', lambda: _raw(_doc(lang__for=None)), False),
    ('dup', lambda: _raw(_doc()).replace(b'"lang.name": "XX",', b'"lang.name": "XX", "lang.name": "YY",'), False),
]


@pytest.mark.parametrize('why,make,app', CASES, ids=[c[0] for c in CASES])
def test_each_rule_fails(why, make, app):
    raw = make()
    r = _check(raw)
    assert not r.ok, why
    assert _app_drops(raw) == app, why


def test_passing_means_app_drops_nothing():
    """通した物はアプリが 1 つも捨てない（アプリが捨てる物は必ず落とす）"""
    variants = [make() for _, make, _ in CASES] + [_raw(_doc()), _raw(_doc(**{K_PLAIN.replace('.', '__'): ''}))]
    for raw in variants:
        if _check(raw).ok:
            assert not _app_drops(raw)
        if _app_drops(raw):
            assert not _check(raw).ok


@pytest.mark.parametrize('name', ['ja.json', 'JA.json', 'template.ko.json', 'ko.txt', 'a b.json'])
def test_bad_file_names(name):
    assert not _check(_raw(_doc()), name=name).ok


def test_case_only_different_code():
    assert not _check(_raw(_doc()), name='XX.json', known=['xx']).ok
    assert _check(_raw(_doc()), name='xx.json', known=['xx']).ok


def test_unknown_keys_are_notes_only():
    r = _check(_raw(dict(_doc(), **{'no.such.key': 'x'})))
    assert r.ok and r.notes


def test_url_from_original_is_kept():
    k = next(k for k in sorted(JA) if PC.urls(EN[k]))
    assert _check(_raw(_doc(**{k.replace('.', '__'): 'xx ' + EN[k]}))).ok


def test_new_language_minimum():
    """新しい言語は NEW_MIN% 以上（境目）・更新は割合を問わない"""
    keys = sorted(JA)
    need = -(-PC.NEW_MIN * len(keys) // 100)    # 切り上げ
    ok = _doc()
    for k in keys[need:]:
        ok[k] = ''
    assert _check(_raw(ok)).ok
    ng = dict(ok)
    ng[keys[need - 1]] = ''
    r = _check(_raw(ng))
    assert not r.ok and r.translated == need - 1
    assert _check(_raw(ng), mode='update').ok


# ---- git（--base・--changed） ----

def _git(cwd, *args, input=None):
    p = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], cwd=cwd, check=True, capture_output=True,
                       input=input)
    return p.stdout.decode('utf-8').strip()


TR = (ROOT / 'TRANSLATORS.md').read_text(encoding='utf-8').replace('\r\n', '\n')    # 今の TRANSLATORS.md
ROW_XX = '| XX | `xx` | Tester |\n'


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / 'r'
    (d / 'lang').mkdir(parents=True)
    _git(d, 'init', '-q')
    (d / 'README.md').write_text('x\n', encoding='utf-8')
    (d / 'TRANSLATORS.md').write_text(TR, encoding='utf-8')
    _git(d, 'add', '-A')
    _git(d, 'commit', '-q', '-m', 'a')
    return d


def _low():
    d = _doc()
    for k in sorted(JA)[len(JA) // 2:]:
        d[k] = ''
    return _raw(d)


def test_base_decides_update(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    (repo / 'lang' / 'xx.json').write_bytes(_low())
    assert PC.main(['--src', str(ROOT), '--base', 'HEAD', 'lang/xx.json']) == 1     # 新しい言語＝割合が足りない
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'b')
    assert PC.main(['--src', str(ROOT), '--base', 'HEAD', 'lang/xx.json']) == 0     # もうある言語の更新
    assert PC.main(['--src', str(ROOT), '--update', 'lang/xx.json']) == 0
    assert PC.main(['--src', str(ROOT), 'lang/xx.json']) == 1


def test_changed_only_allowed_files(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    (repo / 'lang' / 'xx.json').write_bytes(_raw(_doc()))
    (repo / 'TRANSLATORS.md').write_text(TR + ROW_XX, encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'b')
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1', '--base', 'HEAD~1']) == 0
    assert 'OK' in capsys.readouterr().out
    (repo / 'README.md').write_text('y\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'c')
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~2', '--base', 'HEAD~2']) == 1
    assert 'README.md' in capsys.readouterr().out
    _git(repo, 'rm', '-q', 'README.md')
    _git(repo, 'commit', '-q', '-m', 'd')
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1']) == 1             # 消すのは不可
    (repo / 'lang' / 'ko.json').write_bytes(b'["x"]')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'e')
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1']) == 1             # 変わったパックも確かめる


def _link_commit(repo, path, mode, sha):
    """作業フォルダを使わずに、path を mode（120000＝シンボリックリンク・160000＝サブモジュール）にしたコミットを作る（リンクを作れない環境でも）"""
    _git(repo, 'update-index', '--add', '--cacheinfo', f'{mode},{sha},{path}')
    _git(repo, 'commit', '-q', '-m', f'{mode} {path}')


def test_changed_refuses_symlink_and_submodule(repo, monkeypatch, capsys):
    """変わったファイルがシンボリックリンク・サブモジュールなら、中身を読まずに断る（作業フォルダに良いパックがあっても）"""
    monkeypatch.chdir(repo)
    (repo / 'lang' / 'xx.json').write_bytes(_raw(_doc()))            # 作業フォルダには良いパック（リンクの先を読んだ時の代わり）
    target = _git(repo, 'hash-object', '-w', '--stdin', input=b'../base/lang/en.json')
    _link_commit(repo, 'lang/xx.json', '120000', target)
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1', '--base', 'HEAD~1']) == 1
    out = capsys.readouterr().out
    assert 'regular file' in out and 'translated' not in out
    head = _git(repo, 'rev-parse', 'HEAD')
    _link_commit(repo, 'lang/yy.json', '160000', head)
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1']) == 1
    assert 'regular file' in capsys.readouterr().out
    _link_commit(repo, 'TRANSLATORS.md', '120000', target)
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1']) == 1


def test_changed_reads_pack_from_git_tree(repo, monkeypatch, capsys):
    """--changed のパックは作業フォルダでなく HEAD の木から読む（実行の権限 100755 のふつうのファイルはよい）"""
    monkeypatch.chdir(repo)
    good = _git(repo, 'hash-object', '-w', '--stdin', input=_raw(_doc()))
    _link_commit(repo, 'lang/xx.json', '100755', good)
    (repo / 'lang' / 'xx.json').write_bytes(b'["broken"]')             # 作業フォルダの物は読まない
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1', '--base', 'HEAD~1']) == 0


# TRANSLATORS.md: 表の行を足す・直すだけ
EN_ROW = '| English | `en` | Auto Note Plotter |'
TR_OK = [
    ('add-row', lambda: TR + ROW_XX),
    ('add-name', lambda: TR.replace(EN_ROW, '| English | `en` | Auto Note Plotter, Alice |')),
    ('link', lambda: TR + '| XX | `xx` | [Alice](https://example.com/alice), Bob |\n'),
    ('crlf', lambda: (TR + ROW_XX).replace('\n', '\r\n')),
    ('no-final-newline', lambda: (TR + ROW_XX).rstrip('\n')),
    ('any-order', lambda: TR.replace(EN_ROW, ROW_XX.rstrip('\n') + '\n' + EN_ROW)),
]
TR_NG = [
    ('text', lambda: TR.replace('Pull Request で足してください', 'Pull Request で足してください。宣伝 https://example.com')),
    ('text-below', lambda: TR + ROW_XX + '\nsee https://example.com\n'),
    ('blank-in-table', lambda: TR + '\n' + ROW_XX),
    ('remove-row', lambda: TR.replace(EN_ROW + '\n', '')),
    ('columns', lambda: TR + '| XX | `xx` |\n'),
    ('lt', lambda: TR + '| XX | `xx` | <b>Alice</b> |\n'),
    ('image', lambda: TR + '| XX | `xx` | ![x](https://example.com/x.png) |\n'),
    ('dup-code', lambda: TR + '| English 2 | `en` | Alice |\n'),
    ('header', lambda: TR.replace('| 言語 Language |', '| Language |')),
]


@pytest.mark.parametrize('why,make', TR_OK, ids=[c[0] for c in TR_OK])
def test_translators_rows_ok(why, make):
    assert PC.check_translators(TR, make()) == []


@pytest.mark.parametrize('why,make', TR_NG, ids=[c[0] for c in TR_NG])
def test_translators_rows_ng(why, make):
    errs = PC.check_translators(TR, make())
    assert errs, why
    for e, j in errs:
        assert '\n' not in e and j


def test_translators_through_changed(repo, monkeypatch, capsys):
    """--changed で TRANSLATORS.md の表の外を変えた PR は落ちる・取り込む先に無ければ見ない"""
    monkeypatch.chdir(repo)
    (repo / 'TRANSLATORS.md').write_text(TR.replace('リンクは任意です。', 'リンクは任意です。宣伝'), encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'b')
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1']) == 1
    assert 'only table rows' in capsys.readouterr().out
    _git(repo, 'rm', '-q', 'TRANSLATORS.md')
    _git(repo, 'commit', '-q', '-m', 'c')
    (repo / 'TRANSLATORS.md').write_text('anything\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'd')
    assert PC.main(['--src', str(ROOT), '--changed', 'HEAD~1']) == 0       # 初めて足す PR は見ない


def test_output_is_safe_for_ci_logs(capsys):
    """外から来た字（キー）は 1 行で出す（改行で GitHub Actions の記録の命令を作らせない）"""
    raw = _raw(dict(_doc(), **{'x\n::error::boom': 'v'}))
    r = _check(raw)
    assert not r.ok
    for _, e, _ in r.errors:
        assert '\n' not in e
    for bad in ('x\n::error::boom', 'x\r::error::boom', 'x ::error::boom', 'x\x85::error::boom'):
        s = PC.show(bad)
        assert all(c.isprintable() for c in s) and '\n' not in s and '\r' not in s
    assert PC.show('한국어 訳') == '"한국어 訳"'                       # ほかの言語の字は読めるまま


# ---- 文書と GitHub の設定 ----

def _split(md):
    """CONTRIBUTING.md → (日本語の節, English の節)"""
    ja, _, en = md.partition('\n# English')
    assert en, 'English の節（# English）が無い'
    return ja, en


def _shape(text):
    heads = re.findall(r'^##+ ', text, re.M)
    bullets = re.findall(r'^\s*(?:-|\d+\.) ', text, re.M)
    return len(heads), len(bullets)


def test_contributing_ja_en_match():
    """CONTRIBUTING.md の日本語と English の節がそろっている（見出し・箇条書きの数・割合の数・変えてよいファイル）"""
    ja, en = _split((ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8'))
    assert _shape(ja) == _shape(en)
    for part in (ja, en):
        assert f'{PC.NEW_MIN}%' in part
        assert 'TRANSLATORS.md' in part and 'lang/<' in part
        assert 'packcheck.py' in part


def test_docs_point_to_contributing():
    for f in ('docs/language-packs.md', 'docs/language-packs.en.md', 'README.md', 'README.en.md'):
        s = (ROOT / f).read_text(encoding='utf-8')
        assert 'CONTRIBUTING.md' in s, f
    for f in ('README.md', 'README.en.md'):
        assert 'TRANSLATORS.md' in (ROOT / f).read_text(encoding='utf-8'), f
    a, b = ((ROOT / f).read_text(encoding='utf-8') for f in ('docs/language-packs.md', 'docs/language-packs.en.md'))
    assert _shape(a)[0] == _shape(b)[0]


def test_translators_lists_bundled_languages():
    """TRANSLATORS.md に同梱の言語の行（記号）があり、English の訳した人は lang/en.json の lang.author と同じ"""
    s = (ROOT / 'TRANSLATORS.md').read_text(encoding='utf-8')
    rows = [r for r in s.splitlines() if r.startswith('|') and '`' in r]
    codes = {re.search(r'`([^`]+)`', r).group(1): r for r in rows}
    assert 'ja' in codes
    for f in (ROOT / 'lang').glob('*.json'):
        c = PC.code_of(f.name)
        assert c in codes, f'TRANSLATORS.md に {c} の行が無い'
    author = json.loads((ROOT / 'lang' / 'en.json').read_text(encoding='utf-8'))['lang.author']
    assert author in codes['en']


def test_workflow_is_locked_down():
    """GitHub Actions: pull_request だけ・読むだけの権限・外の Action を使わない・外から来た字を ${{ }} でシェルに埋め込まない"""
    s = (ROOT / '.github' / 'workflows' / 'langpack.yml').read_text(encoding='utf-8')
    s = '\n'.join(x for x in s.splitlines() if not x.lstrip().startswith('#'))    # 注釈の外だけ
    assert 'pull_request_target' not in s
    assert re.search(r'^\s+pull_request:', s, re.M)
    assert re.search(r'^permissions:\s*\n\s+contents: read\s*$', s, re.M)
    assert 'uses:' not in s
    assert 'secrets.' not in s
    assert '${{' not in s
    assert 'packcheck.py' in s
