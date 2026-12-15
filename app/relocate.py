# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""作業フォルダの引っ越し（docs/アプリ仕様.md 21 節・2026-11-03 利用者「作業フォルダを後から動かす事ができるような仕組みとメニュー」）。

作業フォルダ（設定の work_dir＝out/・cache/・parts/（音を分ける部品）ほか）の中身を全部、新しいフォルダへ移す。
- 同じドライブ: 名前を変えるだけ（すぐ終わる・途中で失敗したら戻す）。別のドライブ: 全部コピーして数と大きさを確かめ、設定を切り替えてから
  元を消す（途中で止まっても元が残る）。
- ファイルの中の場所（.nlmf の音源・カバーの nativePath 等・.json）が古い作業フォルダを指していたら新しい場所に書き換える。.nlmf がアプリの
  書いたままだった時だけ、書き換えた後の指紋（out/.state）を記録し直す（NLM で直された印を消さない）。
- 設定の work_dir と、古い作業フォルダの中を指す sep_dir・sep_pending も書き換える。作業中（作り直し・取り込み・インストール・書き出し等）は動かさない。
- 音を分ける部品（NLM と共通・2026-12-13・tools/sep_install.py の「両アプリ共通の約束」）: 作業フォルダの中のパック（自分の sep_dir・
  入れかけ・案内ファイルの先）は、その鍵（use.lock）を持ったまま動かす（取れなければ「ほかのアプリが使っています」で断る）。案内ファイルが
  古い置き場を指していれば、新しい置き場で書き直す（持ち主のアプリの名前はそのまま）。Windows は開いたままの use.lock の親のフォルダの
  名前の変更（同じドライブ）と消去（別のドライブ）を断る＝鍵を持つパックとその親は丸ごと動かさず、フォルダを作って中身を 1 つずつ移す
  （use.lock は移さない・写さない）。設定と案内を書き直してから鍵を外し、空になった元のフォルダを消す。別のドライブでは、鍵を外す前に
  元のパックの入れ終わった印を消す（外した後に、ほかのアプリが古い置き場を使い始めない）。
アプリの本体（配布物のフォルダ）は、中の場所が全部相対なのでフォルダごと移してよい（このモジュールは使わない）。
"""
import json
import os
import shutil
import time
from pathlib import Path

from automap import config
from automap.i18n import T

TEXT_EXT = {'.nlmf', '.json'}


LOCK_NAME = 'use.lock'   # パックの鍵のファイル（tools/sep_install.py の USE_LOCK）＝鍵を持つパックの物は移さない・写さない


def _du(p, skip=()):
    n = c = 0
    for root, _, files in os.walk(p):
        for f in files:
            if skip and f == LOCK_NAME and _key(Path(root) / f) in skip:
                continue
            try:
                n += os.path.getsize(os.path.join(root, f))
                c += 1
            except OSError:
                pass
    return n, c


def _key(p):
    return os.path.normcase(os.path.normpath(str(Path(p).resolve())))


def _free(p):
    for q in (Path(p), *Path(p).parents):
        if q.exists():
            try:
                return shutil.disk_usage(q).free
            except OSError:
                return None
    return None


def _same_drive(a, b):
    return os.path.splitdrive(str(Path(a).resolve()))[0].lower() == os.path.splitdrive(str(Path(b).resolve()))[0].lower()


def _inside(a, b):
    """a が b の中（同じも含む）か"""
    a, b = Path(a).resolve(), Path(b).resolve()
    return a == b or b in a.parents


def running(ctx):
    return [j for j in ctx.JOBS.values() if j.get('state') == 'running']


def plan(ctx, new_dir):
    """引っ越しの見積もり → {old, new, bytes, files, free, same_drive, problems, warnings}"""
    cfg = config.load(ctx.CONFIG)
    old = config.work_dir(cfg)
    problems, warnings = [], []
    if old is None:
        problems.append(T('srv.move.dev', '開発の PC（リポジトリの out・cache を使っている）では作業フォルダを引っ越せません'))
        return {'old': None, 'new': str(new_dir or ''), 'bytes': 0, 'files': 0, 'free': None, 'same_drive': False,
                'problems': problems, 'warnings': warnings}
    s = str(new_dir or '').strip().strip('"')
    new = Path(os.path.expanduser(s)) if s else None
    size, count = _du(old) if old.exists() else (0, 0)
    if not new or not new.is_absolute():
        problems.append(T('srv.move.abs', '引っ越し先はドライブ名から書いてください（例 D:\\AutoNotePlotter）'))
    elif _inside(new, old) or _inside(old, new):
        problems.append(T('srv.move.nested', '引っ越し先を今の作業フォルダの中（または外側）にはできません'))
    elif new.exists() and any(new.iterdir()):
        problems.append(T('srv.move.notEmpty', '引っ越し先のフォルダが空ではありません（空のフォルダか、まだ無い名前を選んでください）'))
    elif (config.ROOT / 'runtime').is_dir() and _inside(new, config.ROOT):
        problems.append(T('srv.move.inApp', '引っ越し先をアプリのフォルダの中にはできません（アプリの更新で消えます）'))
    if not old.exists():
        problems.append(T('srv.move.noOld', '今の作業フォルダが見つかりません: {dir}', dir=old))
    same = bool(new) and new.is_absolute() and _same_drive(old, new)
    free = _free(new) if new and new.is_absolute() else None
    if new and not same and free is not None and free < size + 200e6:
        problems.append(T('srv.move.space', '引っ越し先のドライブの空き容量が足りません（要る量 約 {need}GB・空き {free}GB）',
                          need=f'{size / 1e9:.1f}', free=f'{free / 1e9:.1f}'))
    busy = running(ctx)
    if busy:
        problems.append(T('srv.move.busy', '作業中の物があります（作り直し・取り込み・インストール・書き出しが終わってから）'))
    elif old.exists():
        import setup   # noqa: E402  （app/ の中・音を分ける部品の鍵）
        for d in pack_dirs(cfg, old):
            h = setup.other_holder(ctx, str(d))
            if h:   # NLM などが作業フォルダの中の部品を使っている（鍵）
                problems.append(T('srv.move.packBusy', '{app}が音を分ける部品を使っています（{what}）。終わってから引っ越してください',
                                  app=setup.app_name(h['app']), what=setup.what_name(h['what'])))
                break
    warnings.append(T('srv.move.closeNlm', 'NLM でこのアプリの曲を開いている時は、先に NLM を閉じてください（NLM が古い場所に保存してしまうため）'))
    return {'old': str(old), 'new': str(new) if new else '', 'bytes': size, 'files': count, 'free': free, 'same_drive': same,
            'problems': problems, 'warnings': warnings}


def _variants(p):
    """場所の書き方（JSON の中の \\ を重ねた形・日本語を \\uXXXX にした形・/ の形・そのまま）。重なりは除かない（古い場所と新しい場所で
    対にするため。別々に除くと対がずれた）"""
    s = str(Path(p))
    out = []
    for x in (s, s.replace('\\', '/')):
        out += [json.dumps(x, ensure_ascii=False)[1:-1], json.dumps(x)[1:-1], x]
    return out


def rewrite_paths(root, old, new, cli=None, log=print):
    """root の中の .nlmf・.json に書かれた古い作業フォルダの場所を新しい場所に書き換える → 書き換えたファイルの数"""
    pairs = list(dict(zip(_variants(old), _variants(new))).items())   # 同じ書き方は 1 組に（対にしてから除く）
    n = 0
    for dirpath, _, files in os.walk(root):
        for f in files:
            p = Path(dirpath) / f
            if p.suffix.lower() not in TEXT_EXT:
                continue
            try:
                raw = p.read_bytes()
                text = raw.decode('utf-8-sig')
            except (OSError, UnicodeDecodeError):
                continue
            new_text = text
            for a, b in pairs:
                new_text = new_text.replace(a, b)
            if new_text == text:
                continue
            as_written = None
            if p.suffix.lower() == '.nlmf' and cli is not None:
                st = cli._state_path(p)
                try:
                    rec = json.loads(st.read_text(encoding='utf-8'))
                    as_written = rec.get('sha256') == cli._sha(p)
                except (OSError, ValueError):
                    as_written = False
            tmp = p.with_name(p.name + '.tmp')
            tmp.write_bytes((b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b'') + new_text.encode('utf-8'))
            os.replace(tmp, p)
            if as_written:
                st = cli._state_path(p)
                rec = json.loads(st.read_text(encoding='utf-8'))
                rec['sha256'] = cli._sha(p)
                st.write_text(json.dumps(rec), encoding='utf-8')
            n += 1
    log(T('srv.move.rewrote', 'ファイルの中の場所を書き換えた: {n} 個', n=n))
    return n


def _copy_tree(src, dst, job, total, skip=()):
    done = 0
    for root, dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in files:
            if job.get('cancel'):
                raise RuntimeError(T('srv.move.stopped', '止めました（引っ越し先のコピーは途中まで・元の作業フォルダはそのまま）'))
            s, d = Path(root) / f, dst / rel / f
            if skip and f == LOCK_NAME and _key(s) in skip:   # 鍵を持っているパックの use.lock は写さない
                continue
            shutil.copy2(s, d)
            done += d.stat().st_size
            job['progress'] = {'stage': 'copy', 'label': T('srv.move.copying', 'コピーしています'), 'done': done, 'total': total}


def pack_dirs(cfg, old):
    """作業フォルダ old の中にある音を分ける部品の置き場（自分の sep_dir・入れかけ sep_pending・案内ファイルの先）→ [Path]（resolve 済み・重なりは 1 つ）"""
    import setup   # noqa: E402  （app/ の中）
    pend = cfg.get('sep_pending')
    ptr = setup.read_pointer()
    out = []
    for c in (cfg.get('sep_dir'), pend.get('dir') if isinstance(pend, dict) else None, ptr['dir'] if ptr else None):
        if not isinstance(c, str) or not c:
            continue
        try:
            p = Path(c)
            if not p.is_absolute() or not _inside(p, old) or not p.is_dir():
                continue
            r = p.resolve()
        except OSError:
            continue
        if r not in out:
            out.append(r)
    return out


class _PackLocks:
    """作業フォルダの中のパックの鍵（引っ越す間・持ち主の様子は what＝remove＝古い置き場から無くなる）"""

    def __init__(self):
        self.locks = []   # [(置き場, PackLock)]

    def take(self, dirs):
        import setup   # noqa: E402
        m = setup._sep_mod()
        if m is None or not hasattr(m, 'PackLock'):
            return
        for d in dirs:
            lk = m.PackLock(d)
            got = lk.acquire('remove', setup.APP_NAME)
            inst = m.install_holder(d) if got else None
            if not got or inst:   # ほかのアプリが使っている（鍵・鍵を知らない版の道具の install.lock）
                h = inst or m.lock_holder(d) or {}
                lk.release()
                self.release()
                raise RuntimeError(T('srv.move.packBusy', '{app}が音を分ける部品を使っています（{what}）。終わってから引っ越してください',
                                     app=setup.app_name(setup._app_id(h.get('app')) or 'other'), what=setup.what_name(h.get('what'))))
            self.locks.append((d, lk))

    def dirs(self):
        return [d for d, _ in self.locks]

    def skip(self):
        return {_key(d / LOCK_NAME) for d, _ in self.locks}

    def release(self):
        locks, self.locks = self.locks, []
        for _, lk in locks:
            lk.release()


def _move_same_drive(old, new, keep, job):
    """同じドライブ: 中身を名前の変更で移す。鍵を持つパック（keep）とその親は丸ごと動かせない（中の use.lock を開いている＝Windows は
    親のフォルダの名前の変更を断る）＝フォルダを作って中身を 1 つずつ移す（use.lock は移さない）。失敗したら戻して OSError"""
    moved, made = [], []
    kept = {_key(k) for k in keep}

    def holds(c):   # c が鍵を持つパックか、その親
        r = _key(c)
        return any(k == r or k.startswith(r.rstrip(os.sep) + os.sep) for k in kept)

    def into(src, dst):
        for c in sorted(src.iterdir()):
            if c.name == LOCK_NAME and _key(src) in kept:
                continue
            t = dst / c.name
            if holds(c):
                if not t.exists():
                    t.mkdir()
                    made.append(t)
                into(c, t)
            else:
                os.rename(c, t)
                moved.append((c, t))

    children = sorted(old.iterdir())
    try:
        for i, c in enumerate(children):
            if c.name == LOCK_NAME and _key(old) in kept:
                continue
            t = new / c.name
            if holds(c):
                if not t.exists():
                    t.mkdir()
                    made.append(t)
                into(c, t)
            else:
                os.rename(c, t)
                moved.append((c, t))
            job['progress'] = {'stage': 'move', 'label': T('srv.move.moving', '移しています'), 'done': i + 1, 'total': len(children)}
    except OSError:
        for a, b in reversed(moved):   # 戻す
            try:
                os.rename(b, a)
            except OSError:
                pass
        for t in reversed(made):
            try:
                t.rmdir()
            except OSError:
                pass
        raise


def _prune(root):
    """root の中の空のフォルダを深い方から消し、空なら root も消す（同じドライブの引っ越しで鍵のために残したフォルダ）"""
    for r, _, _ in os.walk(root, topdown=False):
        try:
            os.rmdir(r)
        except OSError:
            pass


def start(ctx, b):
    pl = plan(ctx, b.get('new_dir'))
    if pl['problems']:
        raise ValueError(T('ui.sep', '・').join(pl['problems']))
    old, new = Path(pl['old']), Path(pl['new'])
    locks = _PackLocks()
    ptr = {}   # 引っ越す前の案内ファイル（read_pointer を通した物）

    def move(job):
        import setup   # noqa: E402
        locks.take(pack_dirs(config.load(ctx.CONFIG), old))   # 作業フォルダの中のパックの鍵（片付けの後まで持つ）
        ptr['before'] = setup.read_pointer()
        new.mkdir(parents=True, exist_ok=True)
        skip = locks.skip()
        if pl['same_drive']:
            try:
                _move_same_drive(old, new, locks.dirs(), job)
            except OSError as e:
                raise RuntimeError(T('srv.move.failed', '移せませんでした（{err}）。開いているファイルがあれば閉じてから（NLM・エクスプローラー等）。元の場所に戻しました', err=e))
        else:
            want, files = _du(old, skip) if skip else (pl['bytes'], pl['files'])
            _copy_tree(old, new, job, want, skip)
            size, count = _du(new)
            if count != files or size != want:
                raise RuntimeError(T('srv.move.mismatch', 'コピーした数・大きさが合いません（{got}/{want} 個）。元の作業フォルダはそのままです',
                                     got=count, want=files))
        job['log'] += (T('srv.move.moved', '移した: {n} 個・{gb}GB', n=pl['files'], gb=f'{pl["bytes"] / 1e9:.2f}') if pl['same_drive']
                       else T('srv.move.copied', 'コピーした: {n} 個・{gb}GB', n=pl['files'], gb=f'{pl["bytes"] / 1e9:.2f}')) + '\n'

    def fix(job):
        rewrite_paths(new, old, new, cli=getattr(ctx, 'cli', None), log=lambda s: job.__setitem__('log', job['log'] + s + '\n'))
        def changes(cfg):   # config.update が読んだ設定から（load が一瞬空を返すと、作業フォルダの中の部品の場所を直し損ねる）
            ch = {'work_dir': str(new)}
            for k in ('sep_dir',):
                v = cfg.get(k)
                if v and _inside(v, old):
                    ch[k] = str(new / Path(v).resolve().relative_to(old.resolve()))
            pend = cfg.get('sep_pending')
            if pend and pend.get('dir') and _inside(pend['dir'], old):
                ch['sep_pending'] = dict(pend, dir=str(new / Path(pend['dir']).resolve().relative_to(old.resolve())))
            return ch
        cfg = config.update(changes, ctx.CONFIG)
        ctx.OUT, ctx.CACHE = config.out_dir(cfg), config.cache_dir(cfg)
        job['log'] += T('srv.move.config', '設定を新しい作業フォルダにした: {dir}', dir=new) + '\n'
        _fix_pointer(job, ptr.get('before'), old, new)

    def clean(job):
        if not pl['same_drive']:   # 鍵を外す前に、古い置き場のパックを「入れ終わっていない」にする（外した後に、ほかのアプリが使い始めない）
            for d in locks.dirs():
                try:
                    (d / 'installed.json').unlink(missing_ok=True)
                except OSError:
                    pass
        locks.release()   # 鍵を外す（Windows では use.lock も消える）
        if pl['same_drive']:
            _prune(old)   # 鍵のために残したフォルダと、空になった元のフォルダ
            return
        job['progress'] = {'stage': 'clean', 'label': T('srv.move.cleaning', '元の作業フォルダを消しています'), 'done': 0, 'total': 0}
        shutil.rmtree(old, ignore_errors=True)
        if old.exists():
            job['log'] += T('srv.move.leftover', '元の作業フォルダを消しきれませんでした（開いているファイルがある等）。あとで手で消してください: {dir}', dir=old) + '\n'
        else:
            job['log'] += T('srv.move.cleaned', '元の作業フォルダを消した') + '\n'

    job = ctx.start_job(None, [(T('srv.move.step.move', '移す'), move), (T('srv.move.step.fix', 'ファイルの中の場所と設定を書き換える'), fix),
                               (T('srv.move.step.clean', '片付ける'), clean)], kind='move',
                        after=lambda job: locks.release(), old=str(old), new=str(new), started_at=time.time())
    return {'id': job['id']}


def _fix_pointer(job, before, old, new):
    """案内ファイル（NLM と共通の部品の置き場）が古い作業フォルダの中を指していれば、新しい置き場で書き直す（持ち主のアプリの名前・種類はそのまま）。
    引っ越す前に read_pointer で読んだ物（before）と、今の案内がまだ同じ置き場を指している時だけ（その間にほかのアプリが書き換えた物は触らない）"""
    import setup   # noqa: E402
    m, sd = setup._sep_mod(), setup.shared_dir()
    if not before or m is None or sd is None or not _inside(before['dir'], old):
        return
    try:
        cur = m._pointer_raw(sd) if hasattr(m, '_pointer_raw') else before
        if not cur or not setup.same_dir(cur['dir'], before['dir']):
            return
        nd = new / Path(before['dir']).resolve().relative_to(old.resolve())
        m.write_pointer(sd, str(nd), before['app'], before.get('variant'))
        job['log'] += T('srv.move.pointer', 'NLM と共通の部品の案内を新しい場所にした: {dir}', dir=nd) + '\n'
    except (OSError, ValueError) as e:
        job['log'] += T('srv.move.pointerFail', 'NLM と共通の部品の案内を書き直せませんでした（{err}）', err=e) + '\n'
