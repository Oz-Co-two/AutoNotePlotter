# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""公開版を作る道具（tools/dist/make_public.py）: GitHub の master が手元の public より先に進んでいる時（訳の PR をマージした後）は
取り込み忘れを確かめてから GitHub の master の上に作る・食い違い・同じ版は止まる・GitHub が進んでいない時の動きは前と同じ。
一時の git リポジトリで確かめる（ネットワークに触らない）。"""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _tool():
    spec = importlib.util.spec_from_file_location('anp_make_public', ROOT / 'tools' / 'dist' / 'make_public.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


MP = _tool()
ENV = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.com', 'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.com'}


def g(repo, *args):
    import os
    p = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, encoding='utf-8', env={**os.environ, **ENV})
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def write(repo, rel, text):
    f = repo / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(text.encode('utf-8'))


def commit(repo, msg):
    g(repo, 'add', '-A')
    g(repo, 'commit', '-q', '-m', msg)
    return g(repo, 'rev-parse', 'HEAD')


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / 'repo'
    r.mkdir()
    g(r, 'init', '-q', '-b', 'master')
    write(r, 'README.md', 'readme\n')
    write(r, 'TRANSLATORS.md', '| Language | Code |\n|---|---|\n| English | `en` |\n')
    write(r, 'lang/en.json', '{"a": "A"}\n')
    commit(r, 'first')
    new, made = MP.make(r, 'v1.0.0')
    assert made
    return r


def github_merge(repo, files, msg='Merge pull request #1'):
    """GitHub で PR をマージした事にする: public の先頭の上にコミットを作り、refs/remotes/github/master に置く（手元の master・public は動かさない）"""
    pub = g(repo, 'rev-parse', MP.BRANCH)
    wt = repo.parent / ('gh-' + str(abs(hash(msg)) % 10000))
    g(repo, 'worktree', 'add', '-q', '--detach', str(wt), pub)
    for rel, text in files.items():
        write(wt, rel, text)
    c = commit(wt, msg)
    g(repo, 'update-ref', MP.UPSTREAM, c)
    g(repo, 'worktree', 'remove', '--force', str(wt))
    return c


def parent_of(repo, c):
    return g(repo, 'rev-parse', c + '^')


def test_no_github_ref_same_as_before(repo):
    """GitHub の ref が無い・public と同じ・public より後ろ: 前と同じ（親は手元の public）"""
    old = g(repo, 'rev-parse', MP.BRANCH)
    write(repo, 'README.md', 'v2\n')
    commit(repo, 'two')
    new, made = MP.make(repo, 'v1.0.1')
    assert made and parent_of(repo, new) == old
    g(repo, 'update-ref', MP.UPSTREAM, old)              # GitHub は 1 つ前（まだ push していない）
    write(repo, 'README.md', 'v3\n')
    commit(repo, 'three')
    new2, _ = MP.make(repo, 'v1.0.1')                    # まだ push していない同じ版を作り直す＝親は前の公開
    assert parent_of(repo, new2) == old
    g(repo, 'update-ref', MP.UPSTREAM, new2)             # GitHub と同じ
    write(repo, 'README.md', 'v4\n')
    commit(repo, 'four')
    new3, _ = MP.make(repo, 'v1.0.2')
    assert parent_of(repo, new3) == new2


def test_github_ahead_not_imported_stops(repo):
    github_merge(repo, {'lang/xx.json': '{"a": "X"}\n', 'TRANSLATORS.md': '| Language | Code |\n|---|---|\n| English | `en` |\n| XX | `xx` |\n'})
    write(repo, 'README.md', 'v2\n')
    commit(repo, 'two')
    with pytest.raises(MP.PublicError) as e:
        MP.make(repo, 'v1.0.1')
    assert 'lang/xx.json' in str(e.value) and 'TRANSLATORS.md' in str(e.value)
    with pytest.raises(MP.PublicError):
        MP.make(repo, 'v1.0.1', check_only=True)          # 検査だけでも見る


def test_github_ahead_imported_builds_on_github(repo):
    tr = '| Language | Code |\n|---|---|\n| English | `en` |\n| XX | `xx` |\n'
    up = github_merge(repo, {'lang/xx.json': '{"a": "X"}\n', 'TRANSLATORS.md': tr})
    write(repo, 'lang/xx.json', '{"a": "X"}\n')
    write(repo, 'TRANSLATORS.md', tr)
    write(repo, 'README.md', 'v2\n')
    commit(repo, 'import')
    old = g(repo, 'rev-parse', MP.BRANCH)
    new, made = MP.make(repo, 'v1.0.1')
    assert made and parent_of(repo, new) == up
    assert MP.is_ancestor(repo, old, new)                 # push は先へ進むだけ
    assert g(repo, 'rev-parse', new + '^{tree}') == MP.build_tree(repo)


def test_imported_then_edited_elsewhere_is_ok(repo):
    """取り込んだ後に開発の側で別の所を直した（3 方向で GitHub の変更を含む）ならよい"""
    tr = '| Language | Code |\n|---|---|\n| English | `en` |\n| XX | `xx` |\n'
    up = github_merge(repo, {'TRANSLATORS.md': tr})
    write(repo, 'TRANSLATORS.md', '# Translators\n\n' + tr)
    commit(repo, 'import and edit')
    new, _ = MP.make(repo, 'v1.0.1')
    assert parent_of(repo, new) == up


def test_conflicting_edit_needs_keep_dev(repo):
    """GitHub で足した行を開発の側で書き換えた物は止まる・--keep-dev で開発の物を使う"""
    up = github_merge(repo, {'TRANSLATORS.md': '| Language | Code |\n|---|---|\n| English | `en` |\n| XX | `xx` |  |\n'})
    write(repo, 'TRANSLATORS.md', '| Language | Code |\n|---|---|\n| English | `en` |\n| XX | `xx` | v1.0.1 |\n')
    commit(repo, 'import with version')
    with pytest.raises(MP.PublicError):
        MP.make(repo, 'v1.0.1')
    new, _ = MP.make(repo, 'v1.0.1', keep_dev=('TRANSLATORS.md',))
    assert parent_of(repo, new) == up


def test_diverged_stops(repo):
    other = g(repo, 'commit-tree', g(repo, 'rev-parse', 'master^{tree}'), '-m', 'elsewhere')   # public と関係の無い履歴
    g(repo, 'update-ref', MP.UPSTREAM, other)
    write(repo, 'README.md', 'v2\n')
    commit(repo, 'two')
    with pytest.raises(MP.PublicError) as e:
        MP.make(repo, 'v1.0.1')
    assert '食い違って' in str(e.value)


def test_same_version_already_on_github_stops(repo):
    """出した版の上で GitHub が進んだのに版を上げていない（同じ版を作り直すと GitHub と食い違う）は止まる"""
    github_merge(repo, {'lang/xx.json': '{"a": "X"}\n'})
    write(repo, 'lang/xx.json', '{"a": "X"}\n')
    commit(repo, 'import')
    with pytest.raises(MP.PublicError) as e:
        MP.make(repo, 'v1.0.0')
    assert 'もう GitHub に出しています' in str(e.value)


def test_unpushed_version_rebuilt_after_fetch(repo):
    """先に作った版の push が弾かれ（GitHub が進んでいた）、fetch して作り直す時は GitHub の上に作る"""
    write(repo, 'README.md', 'v2\n')
    commit(repo, 'two')
    MP.make(repo, 'v1.0.1')                               # まだ push していない
    pub0 = parent_of(repo, MP.BRANCH)
    g(repo, 'branch', '-f', 'tmp-pub', MP.BRANCH)
    g(repo, 'update-ref', 'refs/heads/' + MP.BRANCH, pub0)
    up = github_merge(repo, {'lang/xx.json': '{"a": "X"}\n'})
    g(repo, 'update-ref', 'refs/heads/' + MP.BRANCH, g(repo, 'rev-parse', 'tmp-pub'))
    write(repo, 'lang/xx.json', '{"a": "X"}\n')
    commit(repo, 'import')
    new, _ = MP.make(repo, 'v1.0.1')
    assert parent_of(repo, new) == up
