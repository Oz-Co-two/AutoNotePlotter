# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""公開版（GitHub に出す物）のコミットを、手元の public ブランチに作る（blnext・NLM と同じ分け方・2026-11-15）。NAS の master は全部の
開発の履歴、public ブランチは公開した版ごとに 1 コミットの積み重ね（GitHub の master には public を push する＝開発の履歴・コミットの文は出ない）。

  .venv/Scripts/python.exe tools/dist/make_public.py           「<版> 公開」のコミットとタグ <版> を public に作る
  .venv/Scripts/python.exe tools/dist/make_public.py --check   作らずに、外す物と個人の情報の検査だけ

- 中身は master のコミットの中身から EXCLUDE を外した物。作業中のフォルダ・ブランチ・index には触らない（別の index で組み立てる）。
- 個人の情報の検査: 公開版の中に、この PC のユーザーのフォルダ・NAS の場所（remote origin のホストと利用者名）・git のメールアドレス・
  リポジトリを置いているフォルダ・開発の設定（app/config.local.json）に書いてある場所があれば止まる。調べる値はこの PC から読む（ここには書かない）。
- 版は automap/version.py の VERSION。public の先頭が同じ版の「公開」のコミットなら、作り直す（まだ push していない時だけ使うこと。
  push した後に同じ版を作り直すと、GitHub と食い違う）。
- push はしない（GitHub への公開は利用者の指示を得てから）。最後に送るコマンドを出す。
- 作者・コミッタは GitHub の noreply のアドレス（NLM・blnext の公開版と同じ）。
- GitHub の上で訳の Pull Request をマージすると、GitHub の master（手元では git fetch github の後の github/master）が手元の public より先に進む
  （CONTRIBUTING.md・2026-12-06）。その時は（tools/dist/README.md「訳の PR を取り込む手順」）:
  ① 進んだ分で変わったファイルが、これから作る公開版の中身にも入っているか（＝開発の master に取り込み済みか）を見て、入っていなければ止まる
    （取り込み忘れで訳を消さない・取り込んだ後に直した所は 3 方向で見る・わざと違えるファイルは --keep-dev <場所>）
  ② 新しい版のコミットの親を github/master にする（push が先へ進むだけになる）。
  github/master が手元の public と食い違っている（どちらの先祖でもない）時は止まる。GitHub が進んでいない時の動きは前と同じ。
  ネットワークには触らない（git fetch github は人がする）。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

if sys.platform == 'win32':
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding='utf-8')
        except Exception:   # noqa: BLE001
            pass

ROOT = Path(__file__).resolve().parents[2]
EXCLUDE = ('CLAUDE.local.md', 'CLAUDE.local.記録.md')   # git の管理外のはずだが、間違えて足しても公開版には入れない
BRANCH = 'public'
SOURCE = 'master'
UPSTREAM = 'refs/remotes/github/master'   # GitHub の master（git fetch github で手元に来る）
AUTHOR = ('Oz-Co-two', '332386196+Oz-Co-two@users.noreply.github.com')


class PublicError(Exception):
    pass


def git(repo, *args, env=None, input=None):
    p = subprocess.run(['git', '-C', str(repo), '-c', 'core.quotepath=false', *args], capture_output=True, text=True, encoding='utf-8',
                       env={**os.environ, **(env or {})}, input=input)
    if p.returncode != 0:
        raise PublicError('git %s: %s' % (' '.join(args[:3]), (p.stderr or p.stdout).strip()))
    return p.stdout.strip()


def ref(repo, name):
    """ref のコミット（無ければ None）"""
    p = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--verify', '--quiet', name + '^{commit}'], capture_output=True, text=True, encoding='utf-8')
    return p.stdout.strip() or None


def build_tree(repo, source=SOURCE, exclude=EXCLUDE):
    """source の中身から exclude を外した tree"""
    with tempfile.TemporaryDirectory() as td:
        env = {'GIT_INDEX_FILE': str(Path(td) / 'index')}
        git(repo, 'read-tree', source, env=env)
        git(repo, 'rm', '-r', '--cached', '--quiet', '--ignore-unmatch', '--', *exclude, env=env)
        return git(repo, 'write-tree', env=env)


def _forms(path):
    """場所の書き方の違い（\\・/・JSON の \\\\）"""
    s = str(path)
    return {s, s.replace('\\', '/'), s.replace('\\', '\\\\'), s.replace('/', '\\')}


def secrets(repo):
    """公開版に入っていてはいけない、この PC・作者に固有の文字の並び（名前, 値）"""
    out = []
    name = Path.home().name   # C:\Users\<名前>
    out += [('この PC のユーザーのフォルダ', 'Users' + sep + name) for sep in ('\\', '/', '\\\\')]
    origin = subprocess.run(['git', '-C', str(repo), 'remote', 'get-url', 'origin'], capture_output=True, text=True).stdout.strip()
    m = re.match(r'(?:\w+://)?(?:([^@/]+)@)?([^/:]+)', origin)
    if m and origin:
        if m.group(1):
            out.append(('NAS の利用者名', m.group(1)))
        out.append(('NAS の場所', m.group(2)))
    for scope in ([], ['--global']):
        email = subprocess.run(['git', '-C', str(repo), 'config', *scope, 'user.email'], capture_output=True, text=True).stdout.strip()
        if email and not email.endswith('noreply.github.com') and not email.endswith('@local'):
            out.append(('git のメールアドレス', email))
    out += [('リポジトリを置いているフォルダ', f) for f in _forms(Path(repo).resolve().parent)]
    try:   # 開発の設定に書いた場所（型のライブラリ・Beat Saber のフォルダ・NLM・確かめの置き場など）とその親
        cfg = json.loads((Path(repo) / 'app' / 'config.local.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        cfg = {}
    for k, v in cfg.items():
        if isinstance(v, str) and re.match(r'^[A-Za-z]:[\\/]|^\\\\', v):
            p = Path(v)
            for q in (p, p.parent):
                if len(q.parts) >= 2:   # ドライブの一番上（I:\ だけ）は調べない
                    out += [(f'開発の設定の場所（{k}）', f) for f in _forms(q)]
    seen, uniq = set(), []
    for k, v in out:
        if v and len(v) >= 4 and v.lower() not in seen:
            seen.add(v.lower())
            uniq.append((k, v))
    return uniq


def check_tree(repo, tree, exclude=EXCLUDE, extra=()):
    """公開版の tree の検査。問題の一覧（無ければ []）"""
    bad = []
    names = git(repo, 'ls-tree', '-r', '--name-only', tree).splitlines()
    for n in names:
        if any(n == e or n.startswith(e + '/') for e in exclude):
            bad.append('外すはずの物が入っている: ' + n)
    for label, value in [*secrets(repo), *extra]:
        p = subprocess.run(['git', '-C', str(repo), '-c', 'core.quotepath=false', 'grep', '-I', '-l', '-i', '-F', '-e', value, tree],
                           capture_output=True, text=True, encoding='utf-8')
        for line in p.stdout.splitlines():
            bad.append('%sが入っている: %s' % (label, line.split(':', 1)[-1]))
    return bad


def is_ancestor(repo, a, b):
    """a が b の先祖か（同じも含む）"""
    return subprocess.run(['git', '-C', str(repo), 'merge-base', '--is-ancestor', a, b], capture_output=True).returncode == 0


def _blob(repo, rev, path):
    """rev（コミットか tree）の中のファイルの blob（無ければ None）"""
    p = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--verify', '--quiet', f'{rev}:{path}'], capture_output=True, text=True,
                       encoding='utf-8')
    return p.stdout.strip() or None


def _contains(repo, base_b, ours_b, theirs_b):
    """ours（これから作る公開版）が theirs（GitHub）の変更を含んでいるか。同じなら含む・違えば 3 方向に合わせて ours のままなら含む
    （取り込んだ後に開発の側で直した所はよい）"""
    if ours_b == theirs_b:
        return True
    if ours_b is None or theirs_b is None:
        return False
    with tempfile.TemporaryDirectory() as td:
        files = [Path(td) / n for n in ('ours', 'base', 'theirs')]
        for f, b in zip(files, (ours_b, base_b, theirs_b)):
            f.write_bytes(subprocess.run(['git', '-C', str(repo), 'cat-file', 'blob', b], capture_output=True, check=True).stdout
                          if b else b'')
        p = subprocess.run(['git', 'merge-file', '-p', *map(str, files)], capture_output=True)
        return p.returncode == 0 and p.stdout == files[0].read_bytes()


def github_missing(repo, base, up, tree):
    """base から up（GitHub の master）までに変わったファイルのうち、tree（これから作る公開版）が含んでいない物 → [場所]"""
    p = subprocess.run(['git', '-C', str(repo), '-c', 'core.quotepath=false', 'diff', '--name-only', '--no-renames', '-z', base, up],
                       capture_output=True, check=True)
    paths = [s.decode('utf-8') for s in p.stdout.split(b'\0') if s]
    return [n for n in paths if not _contains(repo, _blob(repo, base, n), _blob(repo, tree, n), _blob(repo, up, n))]


def _onto_github(repo, version, tree, old, parent, up, keep_dev=(), check_only=False):
    """GitHub の master（up）が手元の public（old）より先に進んでいる時（訳の PR をマージした後）の新しい版の親＝up。
    食い違っている・この版をもう出している・GitHub の変更が公開版に入っていない（取り込み忘れ）時は止まる"""
    if not check_only and parent != old and is_ancestor(repo, old, up):
        raise PublicError(f'{version} はもう GitHub に出しています（{UPSTREAM} に入っている）。automap/version.py の版を上げてから作ってください')
    if parent is None or not is_ancestor(repo, parent, up):
        raise PublicError(f'GitHub の master（{UPSTREAM} {up[:7]}）が手元の {BRANCH}（{old[:7]}）と食い違っています（どちらの先祖でもない）。'
                          f'GitHub の履歴と手元の {BRANCH} を確かめてください')
    miss = [n for n in github_missing(repo, parent, up, tree) if n not in keep_dev]
    if miss:
        short = UPSTREAM.split('/', 2)[-1]
        raise PublicError('GitHub でマージされた変更が、開発の master に入っていません（このまま作ると GitHub の中身が消えます）:\n  '
                          + '\n  '.join(miss)
                          + f'\n開発の {SOURCE} に取り込んでから作ってください（例 git checkout {short} -- <場所> → コミット・'
                            'tools/dist/README.md「訳の PR を取り込む手順」）。取り込んだ上でわざと違えている物は --keep-dev <場所>')
    return up


def make(repo, version, check_only=False, extra=(), keep_dev=(), upstream=UPSTREAM):
    """public に「<版> 公開」のコミットとタグを作る → (コミット, 作ったか)。
    GitHub の master（upstream・手元にあれば）が public より先に進んでいれば、取り込み忘れを確かめてから、その上に作る"""
    if not ref(repo, SOURCE):
        raise PublicError(f'{SOURCE} がありません')
    tree = build_tree(repo)
    bad = check_tree(repo, tree, extra=extra)
    if bad:
        raise PublicError('公開版に入れてはいけない物があります:\n  ' + '\n  '.join(bad))
    msg = f'{version} 公開'
    old = ref(repo, BRANCH)
    parent = old
    if old and git(repo, 'log', '-1', '--format=%s', old) == msg:   # まだ push していない同じ版を作り直す
        parent = ref(repo, old + '^')
    up = ref(repo, upstream) if old else None
    if up and up != old and not is_ancestor(repo, up, old):          # GitHub が先に進んでいる（か食い違っている）時だけ
        parent = _onto_github(repo, version, tree, old, parent, up, keep_dev, check_only)
    if check_only:
        return None, False
    if parent and git(repo, 'rev-parse', parent + '^{tree}') == tree:
        raise PublicError(f'公開版の中身が前の公開（{BRANCH}）と同じです。版を上げてから作ってください')
    env = {'GIT_AUTHOR_NAME': AUTHOR[0], 'GIT_AUTHOR_EMAIL': AUTHOR[1], 'GIT_COMMITTER_NAME': AUTHOR[0], 'GIT_COMMITTER_EMAIL': AUTHOR[1]}
    new = git(repo, 'commit-tree', tree, *(['-p', parent] if parent else []), '-F', '-', env=env, input=msg + '\n')
    git(repo, 'update-ref', 'refs/heads/' + BRANCH, new, *([old] if old else []))
    if ref(repo, 'refs/tags/' + version):
        git(repo, 'tag', '-d', version)
    git(repo, 'tag', '-a', version, new, '-m', version, env=env)
    return new, True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='作らずに検査だけ')
    ap.add_argument('--keep-dev', action='append', default=[], metavar='PATH',
                    help='GitHub でマージされた変更と違っていても、開発の master の物で公開するファイル（取り込んだ上でわざと違えた物）')
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    from automap import version
    ver = version.VERSION
    if not re.fullmatch(r'v\d+\.\d+\.\d+', ver or ''):
        print(f'VERSION（{ver!r}）が読めません', file=sys.stderr)
        return 1
    if not a.check:   # 公開する版の変更点（更新の窓に出る・automap/version.py の CHANGES）とリリースノートの節が要る
        head = version.CHANGES[0] if version.CHANGES else (None, [])
        if head[0] != ver or not head[1]:
            print(f'止めました: automap/version.py の CHANGES の頭に {ver} の変更点がありません（利用者に関係する直しを 1 行ずつ書いてから）', file=sys.stderr)
            return 1
        notes = (ROOT / 'docs' / 'リリースノート.md').read_text(encoding='utf-8')
        if not re.search(r'^## ' + re.escape(ver) + r'\b', notes, re.M):
            print(f'止めました: docs/リリースノート.md に「## {ver}」の節がありません', file=sys.stderr)
            return 1
    try:
        new, made = make(ROOT, ver, check_only=a.check, keep_dev=tuple(a.keep_dev))
    except PublicError as e:
        print('止めました: ' + str(e), file=sys.stderr)
        return 1
    if not made:
        print(f'検査は通りました（{SOURCE} から {", ".join(EXCLUDE)} を外した中身に、この PC・作者に固有の物はありません・調べた値 {len(secrets(ROOT))} 個）')
        return 0
    print(f'{BRANCH} に「{ver} 公開」（{new[:7]}）とタグ {ver} を作りました（{", ".join(EXCLUDE)} は外した）。')
    print(f'（GitHub で訳の Pull Request をマージした後は、先に git fetch github をしてから作ると、{UPSTREAM.split("/", 2)[-1]} の上に作り、'
          '取り込み忘れも確かめます＝tools/dist/README.md「訳の PR を取り込む手順」）')
    print('GitHub に出す時（利用者の指示を得てから）:')
    print(f'  git push github {BRANCH}:master && git push github {ver}')
    print(f'  git push origin {BRANCH} {ver}   （NAS にも残す）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
