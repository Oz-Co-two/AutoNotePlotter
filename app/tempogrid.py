# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""曲のテンポの目盛り（一定か、揺れに合わせるか・2026-12-28 利用者・docs/アプリ仕様.md 29 節）。server.py の connect() が routes(ctx) を呼んでつなぐ
（ctx＝server モジュール）。画面は static/js/tempo.js（上の目盛りの見出しの列の「BPM …」のボタンと窓・取り込みの窓の中の選び）。

- 目盛りは 2 通り: **一定**（1 つの BPM と無音追加）と **揺れに合わせる**（automap/tempo_find.py が分けた音から推定したテンポの変化 tempoParts）。
  推定は分けた音のフォルダの tempo.json に控える（一度調べれば次からは読むだけ）。自動では替えない＝取り込みの時（app/importer.py）か、この窓で
  利用者が選ぶ。決めた事は同じフォルダの tempo_choice.json に。
- 耳で確かめる音: 曲だけの tempo_music.flac（tempo_find.write_music・/audio/・決めたら消す）と、2 通りの拍の時刻（tempo_find.beat_times）。クリックは
  画面が鳴らす（js/tempo.js の mixer・曲とクリックの音量を別々に変えられる・2026-12-30 利用者）。
- 替える（switch）: ① 今の結果のファイルを履歴に控える ② 曲の構成を新しい目盛りで解析し直し（NLM の「目盛りが変わった」を出さない）、小節の頭を
  測り直す ③ 結果のファイルの全部の難易度・マーカーと、作業ファイルの区間・量のラインを、元の音源の同じ秒に合わせ直す（automap/regrid.py＝何も
  消さない）④ 替えた版も履歴に。その後の作り直し（基準の難易度の全部・前の譜面に寄せない）は、画面がいつもの口（/api/generate）で続けて呼ぶ。
  前に戻すのは履歴から（versions.restore は、目盛りの違う版をファイルごと戻す）か、この窓で「一定」を選ぶ。
- 結果のファイルの無い曲・作業中（busy）・NLM で Music を並べ替えた曲は断る。

受け口:
  GET  /api/tempo?file=           今の様子（state）
  POST /api/tempo/look {file}     推定して、聞き比べの音を作る（作業 kind='tempo'）→ {id}
  POST /api/tempo/switch {file, to: 'flat'|'warp'}   目盛りを替える（作業 kind='tempo'）→ {id}
  POST /api/tempo/keep {file}     一定のまま使う（知らせの印を消す）
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from automap import diffs, lazy, nlmf, regrid  # noqa: E402
from automap.i18n import T  # noqa: E402  （画面に出る文は呼ぶ時に訳す・キーの頭 srv.tempo.）
TF = lazy.Module('automap.tempo_find')   # numpy を読む物は使う時に（起動を遅くしない）
rhythm = lazy.Module('automap.rhythm')
music = lazy.Module('automap.music')
audio = lazy.Module('automap.audio')

C = None   # server モジュール
KIND = 'tempo'
CHOICE = 'tempo_choice.json'
MUSIC = 'tempo_music.flac'
OLD_MUSIC = ('tempo_flat.flac', 'tempo_warp.flac')   # 前の形（クリックを重ねた音 2 つ・開発の間だけ）＝残っていれば一緒に消す
TITLE = {'warp': 'テンポの揺れに合わせた', 'flat': '一定のテンポに戻した'}   # 履歴の「したこと」（控えは日本語・versions.title_text が訳す）


# ---- 分けた音のフォルダの控え ----

def _read(path):
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def found_of(stems, bpm=None, lead_ms=None):
    """推定の控え（tempo.json）→ 結果か None（まだ調べていない・分けた音が変わった・版が古い）。bpm・lead_ms を渡すと、その一定の目盛りから
    推定した物だけ"""
    k = (_read(Path(stems) / 'tempo.json') or {}).get('key')   # 控えの無い曲（ほとんど）で重い部品を読まない
    if not isinstance(k, dict):
        return None
    return TF.read(stems, k.get('bpm') if bpm is None else bpm, k.get('lead_ms') if bpm is None else lead_ms)


def choose(stems, to, by='user'):
    """決めた事を控える（to＝'flat' か 'warp'・by＝'user'（利用者が選んだ）か 'auto'（確認なしの取り込みで一定のまま進めた＝知らせを残す））"""
    audio.write_json(Path(stems) / CHOICE, {'to': to, 'by': by, 'at': time.strftime('%Y-%m-%dT%H:%M:%S')})


def make_clicks(stems):
    """聞き比べの曲の音を書く"""
    TF.write_music(Path(stems) / MUSIC, stems)


def drop_clicks(stems):
    for f in (MUSIC, *OLD_MUSIC):
        try:
            (Path(stems) / f).unlink(missing_ok=True)
        except OSError:   # 鳴らしている間は消せない＝残っても害は無い（次に作る時に上書き）
            pass


def view_of(name, stems, d):
    """推定の結果 → 画面の選び（js/tempo.js の picker）が要る物: verdict・flat {bpm, lead_ms}・warp {bpm, lead_ms, n（区分の数）, lo, hi}・
    off（一定の目盛りのずれ [[秒, ms]…]）・worst [秒, ms]・rough（拍が跳んで追い直した＝念入りに聞くとよい）・clicks
    （聞き比べの音 {music: 曲の場所, beats: {flat, warp}＝拍の時刻の並び（番号が 4 の倍数＝小節の頭）} か None＝まだ無い）"""
    if d is None:
        return None
    out = {'verdict': d['verdict'], 'flat': {'bpm': d['key']['bpm'], 'lead_ms': d['key']['lead_ms']}}
    if d['verdict'] != 'parts':
        return out
    lo, hi = d.get('range') or (d['bpm'], d['bpm'])
    off, k, clicks = d.get('off') or [], d['key'], None
    if (Path(stems) / MUSIC).is_file():
        dur = TF.seconds_of(stems) or (off[-1][0] + 8 if off else 0)
        clicks = {'music': f'/audio/{name}/{MUSIC}', 'beats': {'flat': TF.beat_times(nlmf.TempoMap(k['bpm']), k['lead_ms'], dur),
                                                                'warp': TF.beat_times(nlmf.tempo_key(d['bpm'], d['parts']), d['lead_ms'], dur)}}
    out.update(warp={'bpm': d['bpm'], 'lead_ms': d['lead_ms'], 'n': len(d['parts']), 'lo': lo, 'hi': hi}, off=off,
               worst=max(off, key=lambda q: abs(q[1]), default=None), rough='なめらか' in (d.get('used') or {}),
               clicks=clicks)
    return out


# ---- 今の様子 ----

def _grid(proj):
    """(nlmf.TempoMap, 無音追加 ms)"""
    off = ((proj.get('graph') or {}).get('song') or {}).get('offset') or 0
    return nlmf.tempo_of(proj), (round(-off * 1000) if off < 0 else 0)


def _same(tm, lead_ms, d):
    """目盛り tm・無音追加 lead_ms が、推定 d の揺れに合わせた目盛りと同じか"""
    a, b = tm.key() or [], d['parts']
    return (abs(tm.bpm - d['bpm']) < 1e-6 and abs(lead_ms - d['lead_ms']) < 0.6 and len(a) == len(b)
            and all(abs(x[0] - y[0]) < 1e-6 and abs(x[1] - y[1]) < 1e-6 for x, y in zip(a, b)))


def _flat_of(proj, stems):
    """推定の元にする・戻る先の一定の目盛り (bpm, lead_ms): 今が一定ならそのまま・変わる曲は控えの元の目盛り・無ければ曲の解析の推定"""
    tm, lead_ms = _grid(proj)
    if tm.flat:
        return tm.bpm, lead_ms
    d = found_of(stems)
    if d:
        return d['key']['bpm'], d['key']['lead_ms']
    t = (proj.get('analysis') or {}).get('tempo') or {}
    return (round(float(t['bpm']), 2), int(round(float(t.get('lead_ms') or 0)))) if t.get('bpm') else (tm.bpm, lead_ms)


def state(p):
    """{file, exists, busy, ok, why, now: {kind: 'flat'|'warp', ours（ここで推定した目盛りか）, bpm, lead_ms, n, lo, hi}, found（view_of か None＝
    まだ調べていない）, notice（揺れが見つかったのに、利用者がまだ選んでいない）, moves（替える前に伝える数）}"""
    out = {'file': p.name, 'exists': p.exists(), 'busy': C.busy(p.name), 'ok': False, 'why': '', 'found': None, 'notice': False}
    if not p.exists():
        return dict(out, why=T('srv.tempo.noFile', '結果のファイルがまだ無い曲のテンポは変えられません（先に作り直してください）'))
    proj, name = nlmf.load(p), C.song_of(p)
    stems = Path(C.CACHE) / name
    tm, lead_ms = _grid(proj)
    v = [q[1] for q in tm.key() or []]
    d = found_of(stems, *_flat_of(proj, stems))
    out['now'] = {'kind': 'flat' if tm.flat else 'warp', 'bpm': tm.bpm, 'lead_ms': lead_ms, 'n': len(v), 'lo': min(v, default=tm.bpm), 'hi': max(v, default=tm.bpm),
                  'ours': bool(d and not tm.flat and _same(tm, lead_ms, d))}
    if out['now']['ours']:   # 短いつなぎの区分を除いた幅（選びの欄と同じ数）
        out['now']['lo'], out['now']['hi'] = d['range']
    out['found'] = view_of(name, stems, d)
    out['notice'] = bool(tm.flat and d and d['verdict'] == 'parts' and (_read(stems / CHOICE) or {}).get('by') != 'user')
    if not (stems / 'drums.flac').exists():
        return dict(out, why=T('srv.tempo.noStems', '分けた音が無いので調べられません'))
    if not regrid.can(proj, C.song_seconds(p)):
        return dict(out, why=T('srv.tempo.moved', 'NLM で Music の並びを変えてあるので、ここではテンポを変えられません'))
    cs, lights = regrid.counts(proj)
    base = diffs.key(C.base_diff(p))
    b = cs.get(base) or {}
    out['moves'] = {'edited': b.get('edited', 0), 'fixed': b.get('fixed', 0), 'user': b.get('user', 0) + b.get('legacy', 0), 'lights': lights,
                    'others': [diffs.TEXT[x['diff']] for x in reversed(diffs.listing(proj)) if x['key'] != base and x['notes']],
                    'ranges': len(C.load_work(p).get('ranges') or [])}
    return dict(out, ok=True)


# ---- 調べる ----

def _say(job, text):
    job['log'] += text.rstrip('\n') + '\n'


def _run(job, cmd):
    """別のプロセスで動かし、出力を記録へ。やめる（server.cancel_job が job['proc'] を止める）と止まる"""
    from automap import i18n
    pr = subprocess.Popen([str(c) for c in cmd], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(i18n.child_env(), PYTHONIOENCODING='utf-8'),
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    job['proc'] = pr
    if job.get('cancel'):   # 始める前にやめていた
        pr.kill()
    try:
        for line in iter(pr.stdout.readline, b''):
            job['log'] += line.decode('utf-8', 'replace')
        pr.wait()
    finally:
        job.pop('proc', None)
    if pr.returncode:   # やめた時も（server.start_job が「やめた」にする）
        raise RuntimeError(T('srv.import.exitCode', '失敗した（終了コード {rc}）', rc=pr.returncode))


def find_cmd(stems, bpm, lead_ms):
    """推定のコマンド（結果は分けた音のフォルダの tempo.json・取り込みも使う）"""
    return [sys.executable, '-m', 'automap.tempo_find', stems, '--bpm', bpm, '--lead-ms', lead_ms]


def regrid_cmd(src, grid, base, out):
    """新しい目盛りで構成を解析し直すコマンド（grid＝目盛りの JSON・base＝前の解析の JSON・取り込みも使う）"""
    return [sys.executable, '-m', 'automap.analyze_song', src, '--regrid', grid, '--base', base, '--json', out]


def _check(p):
    st = state(p)
    if st['busy']:
        raise ValueError(T('ui.songBusy', 'この曲は今作り直している'))
    if not st['ok']:
        raise ValueError(st['why'])
    return st


def look(b):
    p = C.out_file(b['file'])
    _check(p)
    stems = Path(C.CACHE) / C.song_of(p)
    bpm, lead_ms = _flat_of(nlmf.load(p), stems)

    def clicks(job):
        d = found_of(stems, bpm, lead_ms)
        if d and d['verdict'] == 'parts':
            make_clicks(stems)
    return {'id': C.start_job(p.name, [(T('srv.tempo.step.find', 'テンポの揺れを調べる'), lambda job: _run(job, find_cmd(stems, bpm, lead_ms))),
                                       (T('srv.tempo.step.click', '聞き比べの音を作る'), clicks)], kind=KIND)['id']}


# ---- 替える ----

def _analysis(job, proj, stems, bpm, lead_ms, parts):
    """新しい目盛りの曲の解析（同じ目盛りの物が控えにあれば読むだけ・元のプロジェクトに解析が無ければ None）"""
    old = proj.get('analysis')
    if not old:
        return None
    path = stems / ('analysis.warp.json' if parts else 'analysis.flat.json')
    got = _read(path)
    g = (got or {}).get('grid') or {}
    if g.get('bpm') == bpm and g.get('leadMs') == lead_ms and (g.get('tp') or []) == (parts or []):
        return got
    src = ((proj.get('graph') or {}).get('song') or {}).get('nativePath')
    src = src if src and Path(src).is_file() else stems   # 元の音源が動かされていれば、分けた音を足した物で
    with tempfile.TemporaryDirectory(prefix='automap-tempo-') as td:
        grid, base = Path(td) / 'grid.json', Path(td) / 'base.json'
        grid.write_text(json.dumps({'bpm': bpm, 'lead_ms': lead_ms, 'parts': parts or []}), encoding='utf-8')
        base.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
        _run(job, regrid_cmd(src, grid, base, path))
    return _read(path)


def bars_of(stems, tm, lead_ms, dur):
    """この目盛りの小節の頭の拍（打点の候補と曲の中身を測る＝次の作り直しがそのまま使う控えになる）"""
    with audio.kept():
        rhythm.analyze(stems, tm.bpm, lead_ms, tempo=tm)
        ons = json.loads((Path(stems) / 'onsets.json').read_text(encoding='utf-8'))['onsets']
        return music.analyze(stems, ons, tm.bpm, lead_ms, int(tm.beat(dur + lead_ms / 1000)), tempo=tm)['bars']


def _bars_now(stems, tm, lead_ms):
    """今の目盛りの小節の頭（控えの曲の中身から・目盛りが違えば無し）"""
    d = _read(Path(stems) / 'music.json') or {}
    k = d.get('key') or {}
    return d.get('bars') or [] if (k.get('bpm'), k.get('lead_ms'), k.get('tp')) == (tm.bpm, lead_ms, tm.key()) else []


def move(p, bpm, parts, lead_ms, analysis=None, bars0=(), bars=()):
    """結果のファイルと作業ファイルを新しい目盛りへ（履歴の控えは呼ぶ側）→ (新しい作業ファイル, 短くなりすぎて 1 拍に延ばした区間の数)"""
    proj = nlmf.load(p)
    tm, lead0 = _grid(proj)
    m = regrid.Mapper(tm, lead0 / 1000, nlmf.tempo_key(bpm, parts), lead_ms / 1000, bars0, bars, C.song_seconds(p))
    new = regrid.project(proj, m, bpm, parts, analysis)
    w, short = regrid.work(C.load_work(p), m)
    if C.cli._edited_since_written(p):
        nlmf.save(new, p)   # NLM で直された後のファイル＝書いた時の指紋は残さない（作ったクリップかは id で見分ける）
        C.cli._state_path(p).unlink(missing_ok=True)
    else:
        C.cli._save(new, p)
    return C.save_work(p, w), short


def switch(b):
    import versions   # app/ の中
    p, to = C.out_file(b['file']), b.get('to')
    st = _check(p)
    if to not in ('flat', 'warp'):
        raise ValueError(T('srv.tempo.badTo', 'テンポは「一定」か「揺れに合わせる」のどちらかです'))
    proj, stems = nlmf.load(p), Path(C.CACHE) / C.song_of(p)
    bpm, lead_ms = _flat_of(proj, stems)
    parts, d = [], found_of(stems, bpm, lead_ms)
    if to == 'warp':
        if not (d and d['verdict'] == 'parts'):
            raise ValueError(T('srv.tempo.notFound', '先に「テンポの揺れを調べる」を押してください'))
        bpm, parts, lead_ms = d['bpm'], d['parts'], d['lead_ms']
    if st['now']['ours'] if to == 'warp' else st['now']['kind'] == 'flat':
        raise ValueError(T('srv.tempo.already', 'もうそのテンポになっています'))
    got = {}

    def measure(job):
        got['analysis'] = _analysis(job, proj, stems, bpm, lead_ms, parts)
        _say(job, T('srv.tempo.bars', '小節の頭を測り直している'))
        got['bars0'] = _bars_now(stems, *_grid(proj))   # 測り直すと控えが書き換わる＝先に読む
        got['bars'] = bars_of(stems, nlmf.tempo_key(bpm, parts), lead_ms, C.song_seconds(p))

    def put(job):
        w, short = move(p, bpm, parts, lead_ms, got['analysis'], got['bars0'], got['bars'])
        choose(stems, to)
        drop_clicks(stems)
        versions.snapshot(p, 'grid', TITLE[to], work=json.dumps(w, ensure_ascii=False), report='', dedupe=False, head=False)
        versions.drop_cands(p)
        _say(job, T('srv.tempo.done', '区間・量のライン・マーカー・全部の難易度を、曲の同じ所へ動かした'))
        if short:
            _say(job, T('srv.tempo.short', '1 拍より短くなった区間 {n} は 1 拍に延ばした', n=short))
    return {'id': C.start_job(p.name, [(T('srv.server.step.keep', '控え'), lambda job: versions.guard(p, versions.WHY_TEMPO)),
                                       (T('srv.tempo.step.ana', '新しいテンポで曲を測り直す'), measure), (T('srv.tempo.step.move', '指示とノーツを動かす'), put)],
                              kind=KIND, moving=True)['id']}   # moving＝作業ファイルの保存を断る（server の PUT /api/work）


def keep_flat(b):
    p = C.out_file(b['file'])
    stems = Path(C.CACHE) / C.song_of(p)
    choose(stems, 'flat')
    drop_clicks(stems)
    return state(p)


def _guard(fn):
    """思わぬ失敗も 400（server は ValueError・FileNotFoundError・KeyError だけを 400 にする）"""
    def w(arg):
        try:
            return fn(arg)
        except (ValueError, FileNotFoundError, KeyError):
            raise
        except Exception as e:   # noqa: BLE001
            raise ValueError(f'{type(e).__name__}: {e}')
    return w


def routes(ctx):
    """({GET のパス: fn(問い合わせ)}, {POST のパス: fn(本文)})"""
    global C
    C = ctx
    return ({'/api/tempo': _guard(lambda q: state(C.out_file(q['file'])))},
            {'/api/tempo/look': _guard(look), '/api/tempo/switch': _guard(switch), '/api/tempo/keep': _guard(keep_flat)})
