# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""テスト全体の下ごしらえ（並べて流す決まり・CLAUDE.md の「テスト・実行」・決めた経緯は docs/開発メモ/テストと環境.md）

- 既定で並べて流す（pytest.ini の -n auto＝pytest-xdist）。1 本で流すのは -n 0（--pdb の時は部品が自分で 1 本にする）。
- 働き手の数（auto・pytest_xdist_auto_num_workers）: 全部の時は物理コアの 4/3（psutil・開発の PC は 12 → 16）。選んだテストの見込み
  （前回の時間の合計）が短い時は減らす: 4 秒未満は並べない・それ以上は見込み÷3 秒の本数（起動の分の方が長い）。テストを 1 つだけ
  指した時（tests/x.py::test_y）も並べない。環境変数 PYTEST_XDIST_AUTO_NUM_WORKERS があればその数（見込みで減らさない）。
  働き手の計算のスレッドは 1 本（pytest_configure）。
- 配り方（pytest_xdist_make_scheduler）: 前回落ちたテスト（.pytest_cache の cache/lastfailed）を一番先に、ほかは前回かかった時間
  （automap/durations・終わるたびに書き足す）の長い順に 1 件ずつ。働き手は「走っている 1 件＋次の 1 件」を持つので、長いテストの
  後ろに控える次の 1 件は短いテストにする（長い物を控えさせると、一番長い曲の解析の後ろに 5 秒のテストが並び全体が延びた）。
  初めて流す時（控えが無い）・知らないテストは並びの順（知らない物は 1 秒と見る）。
- 曲の解析の答え合わせ（tests/test_song_analysis.py）を控えで済ませた時は、かかった時間を控えに書かない（計算した時の長さのまま＝
  計算し直す回も一番先に配る）。控えで済ませたか・計算したかは出力の終わりに 1 行ずつ（pytest_terminal_summary）。
- PC 全体のテストの順番待ち（_wait_turn・_beat・pytest_cmdline_main）: 共通の部品がある PC だけ、ほかのプロジェクトの重いテストと重ならない
  ように並ぶ（無ければすぐ流れる）。終了コード 75＝始められなかった（流していない）・124＝固まったとみなして止めた。
"""
import json
import math
import os
import sys
from pathlib import Path

import pytest

# 並べて流す時、働き手のプロセスは起動の文を標準入力から UTF-8 で受け取るが、Windows の子のプロセスは標準入力を cp932 で
# 読むので、フォルダ名の日本語（リポジトリの置き場など）が化けて起動できない（execnet の gateway_bootstrap）。アプリも子の
# プロセスには同じ値を渡している（app/server.py・expand.py・importer.py）。
os.environ['PYTHONIOENCODING'] = 'utf-8'
# 画面とサーバーの文の言語は日本語に決める（OS の表示言語・利用者の設定の lang で答えが変わらないように・automap/i18n.py）。
# 言語の決め方を確かめるテスト（tests/test_i18n.py）は monkeypatch で外す
os.environ['AUTOMAP_LANG'] = 'ja'


@pytest.fixture(scope='session', autouse=True)
def _sep_shared(tmp_path_factory):
    """NLM と共通の部品の案内ファイル（app/setup.py の shared_dir・tools/sep_install.py の「両アプリ共通の約束」）の置き場を一時フォルダへ
    （利用者の本物の %LOCALAPPDATA%\\StemSeparatorPack を読まない・書かない。テストが起こす子のプロセスにも届く）。
    案内を書く・消すを確かめるテストは、自分の一時フォルダを monkeypatch.setenv で渡す"""
    old = os.environ.get('AUTOMAP_SEP_SHARED')
    os.environ['AUTOMAP_SEP_SHARED'] = str(tmp_path_factory.mktemp('sep-shared'))
    yield
    if old is None:
        os.environ.pop('AUTOMAP_SEP_SHARED', None)
    else:
        os.environ['AUTOMAP_SEP_SHARED'] = old


_HOLD = r'''
import importlib.util, sys
spec = importlib.util.spec_from_file_location('sep_install', sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
lk = m.PackLock(sys.argv[2])
print('held' if lk.acquire(sys.argv[3], sys.argv[4]) else 'busy', flush=True)
sys.stdin.readline()
'''


@pytest.fixture
def pack_holder():
    """ほかのプロセス（NLM の代わり）がパックの鍵（tools/sep_install.py の PackLock）を持つ → hold(置き場, what, app) で起こし、stop(pr) で止める
    （止めると OS が鍵を外す）。テストの終わりに残りを止める"""
    import subprocess
    import sys
    tool = Path(__file__).resolve().parents[1] / 'tools' / 'sep_install.py'
    procs = []

    def hold(d, what='separate', app='nlm'):
        # venv の python.exe は本物の Python を子として起こす（止めても子が残り、鍵を持ち続ける）＝もとの Python を直に（標準の部品だけ使う）
        py = getattr(sys, '_base_executable', None) or sys.executable
        pr = subprocess.Popen([py, '-I', '-B', '-c', _HOLD, str(tool), str(d), what, app], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        procs.append(pr)
        line = pr.stdout.readline().strip()
        assert line == 'held', line
        return pr

    def stop(pr):
        if pr.poll() is None:
            pr.kill()
        pr.wait(timeout=15)
    hold.stop = stop
    yield hold
    for pr in procs:
        stop(pr)

DUR_KEY = 'automap/durations'
SHORT = 0.5      # これより短いテストは重さ 0（同じ重さは並びの順のまま・長いテストの後ろに控える次の 1 件に使う）
UNKNOWN = 1.0    # 控えに無いテスト（足したばかり）の見込み
_ran = {}        # このセッションでかかった時間（準備・本体・後始末の合計）
_collected = None   # このセッションで集めたテスト（全部を流した時に控えから今は無いテストを落とすため）


def _durations(config):
    cache = getattr(config, 'cache', None)
    return (cache.get(DUR_KEY, {}) if cache else {}) or {}


_memo_lines = []    # 曲の解析の答え合わせ（tests/test_song_analysis.py）の結果の 1 行（控えで済ませたか・計算したか）
_memo_hits = set()  # 控えで済ませたテスト＝かかった時間を控えに書かない（計算した時の長さのまま＝次も一番先に配る）


def pytest_runtest_logreport(report):
    _beat()   # 順番待ちの見張り役へ、テストが進んだ印（働き手も取りまとめ役も）
    _ran[report.nodeid] = _ran.get(report.nodeid, 0.0) + report.duration
    if report.when == 'call':
        for k, v in getattr(report, 'user_properties', ()) or ():
            if k == 'automap_memo':
                _memo_lines.append(v)
            elif k == 'automap_memo_hit' and v:
                _memo_hits.add(report.nodeid)


def pytest_terminal_summary(terminalreporter):
    """曲の解析の答え合わせを控えで済ませたかを終わりに出す（-q でも出る）"""
    for line in sorted(_memo_lines):
        terminalreporter.write_line(line)


def pytest_collection_finish(session):
    global _collected
    if not hasattr(session.config, 'workerinput'):
        _collected = {it.nodeid for it in session.items}   # 1 本で流した時（並べた時は配り役が覚える）


def _whole(config):
    """選ばずに全部を流す指定か"""
    o = config.option
    return (not (o.keyword or o.markexpr or getattr(o, 'lf', False) or getattr(o, 'deselect', None))
            and {Path(a).resolve() for a in config.args} == {(Path(config.rootpath) / t).resolve() for t in config.getini('testpaths')})


def pytest_sessionfinish(session):
    """かかった時間を控えに書き足す（取りまとめ役だけ。働き手は自分の分しか知らない）。全部を流した時は、今は無いテスト
    （消した・名前を変えた）を控えから落とす（残すと、選んだテストの見込み・--lf の見込みが狂う）"""
    config = session.config
    cache = getattr(config, 'cache', None)
    if not cache or hasattr(config, 'workerinput') or not _ran:
        return
    d = _durations(config)
    d.update({k: round(v, 3) for k, v in _ran.items() if not (k in _memo_hits and k in d)})
    if _collected and _whole(config):
        d = {k: v for k, v in d.items() if k in _collected}
    cache.set(DUR_KEY, d)


# ---- PC 全体のテストの順番待ち（docs/開発メモ/テストと環境.md「順番待ち」） ----
# テストが 1 件終わった印（_beat）が何秒途切れたら固まったとみなすか。2026-12-28 の測り（全部・16 本）の一番長い 1 件: 普段 23 秒
# （test_derive_end_to_end・曲の解析を計算する回も同じ＝解析は 14 秒・--cov も 23 秒）・Numba の控えが無い最初の 1 回 60 秒・
# NUMBA_DISABLE_JIT=1 で流れの計算を測る回 111 秒（test_flow_same.py）。最初の 1 回かは前もって分からないので、普段も 60 秒の 3 倍にする
WATCHDOG_SECS = 180
WATCHDOG_NOJIT_SECS = 300


def _wait_turn(project, **options):
    """PC 全体のテストの順番待ち（共通の部品 test-queue がある PC だけ）。部品があれば、順番を取ってこのコマンドを子として流し、
    その終了コードで終わる。部品が無い・壊れている時は何もせずに戻る＝今までどおり流れる。
    部品の場所は、環境変数 TEST_QUEUE_HOME か、利用者のフォルダの .test-queue（1 行目に場所を書いたファイル）で決める"""
    import importlib.util
    import os
    import sys
    homes = [os.environ.get("TEST_QUEUE_HOME")]
    code = None
    try:
        try:
            with open(os.path.join(os.path.expanduser("~"), ".test-queue"), encoding="utf-8-sig") as f:
                homes.append(f.readline().strip())
        except FileNotFoundError:
            pass
        path = next((p for p in (os.path.join(h, "testqueue.py") for h in homes if h) if os.path.isfile(p)), None)
        if path:
            spec = importlib.util.spec_from_file_location("testqueue", path)
            part = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(part)
            code = part.gate(project, **options)
    except Exception as e:
        print(f"[順番待ち] 部品が使えないので、順番を待たずにそのまま流す（{type(e).__name__}: {e}）", file=sys.stderr, flush=True)
    if code is not None:
        sys.exit(code)


def _beat(watchdog=None, max_sec=None):
    """テストが進んだ印を出す。順番待ちを通っていない時は何もしない（部品が無くても、残った環境変数でも、落ちない）。
    watchdog を渡すと、印が何秒途切れたら止めるかを、そこから変える（0＝取り下げて、申請が無い時の見方に戻す）。
    変えた値は、呼んだプロセスが生きている間だけ効く"""
    import os
    place = os.environ.get("TEST_QUEUE_BEAT")
    if not place:
        return
    try:
        if watchdog is not None:
            with open(os.path.join(place, str(os.getpid())), "w") as f:
                f.write(f"{watchdog} {max_sec or ''}")
        os.utime(os.path.join(place, "beat"))
    except (OSError, ValueError):
        pass


def _no_turn(config):
    """並ばせない流し方か: テストを流さない指定・無いファイルを指した（すぐ間違いで終わる）・人が画面で操作する物"""
    o = config.option
    if (o.collectonly or o.help or o.version or o.markers or o.showfixtures or o.show_fixtures_per_test or o.setupplan
            or getattr(o, 'cacheshow', None)):
        return True
    # --pdb・--trace: 入力を待つ間、列をふさぎ、印が途切れて止められてしまう。1 本で流れるので重くない（--pdb に -n 4 などは部品が断る）。
    # 順番待ちを通した子には標準入力が届かない（pytest がふさいでいる間に起こすため）ので、breakpoint() で止める時も --pdb を付ける
    if o.usepdb or (o.trace and not getattr(o, 'numprocesses', None)):
        return True
    # -f（ファイルを見張って流し続ける）は終わらない。部品が別の Python の中（python -c）でこのフックをもう一度呼ぶので、そこでも並ばない
    if getattr(o, 'looponfail', False) or sys.argv[0] == '-c':
        return True
    inv = Path(config.invocation_params.dir)
    return not getattr(o, 'pyargs', False) and any(not (inv / a.partition('::')[0]).exists() for a in config.args)


def pytest_cmdline_main(config):
    """取りまとめ役だけが順番を待つ。部品があれば、ここから先（出力・.pytest_cache への書き込み）は子のプロセスだけが進む。
    働き手の数を決める部品の同じフック（tryfirst）はこの前に済むが、読むだけで、子が始まる時に決め直す。
    小さいテスト（light）の申請はしない: 重いテストの横で流れると .pytest_cache の lastfailed・automap/durations を取り合い、
    後から終わった方が、もう片方の落ちた記録や時間を消す"""
    if hasattr(config, 'workerinput') or _no_turn(config):
        return
    nojit = os.environ.get('NUMBA_DISABLE_JIT', '0') not in ('', '0')
    whole = _whole(config)
    kind = ''.join(('全部' if whole else '一部', '・1 本' if whole and not getattr(config.option, 'numprocesses', None) else '',
                    '・カバレッジ' if config.pluginmanager.hasplugin('_cov') else '', '・Numba なし' if nojit else ''))
    # --cov の時、カバレッジの部品はもう測り始めていて、起こす子も測る印を環境変数に入れている。流し直す子は自分で測り始めるので、
    # 渡すと 2 重に測る。並ばずに戻った時（子・部品が無い PC）は元に戻す
    cov = os.environ.pop('COVERAGE_PROCESS_CONFIG', None) if config.pluginmanager.hasplugin('_cov') else None
    try:
        _wait_turn('ANP', kind=kind, watchdog=WATCHDOG_NOJIT_SECS if nojit else WATCHDOG_SECS)
    finally:
        if cov is not None:
            os.environ['COVERAGE_PROCESS_CONFIG'] = cov


THREAD_VARS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMBA_NUM_THREADS')


def pytest_configure(config):
    """並べて流す時、働き手の計算の部品（numpy の BLAS・numba）のスレッドは 1 本に（働き手ごとにコアの数だけ立てて取り合うと、
    一番長い曲の解析が 1 本の時より 1.5 倍遅くなった。1 本で流す時の解析の速さはほぼ同じ）。働き手は起動の時の環境を受け継ぐ"""
    if getattr(config.option, 'numprocesses', None) and not hasattr(config, 'workerinput'):
        for k in THREAD_VARS:
            os.environ.setdefault(k, '1')


AUTO_RATIO = 4 / 3   # 全部の時の働き手＝物理コアの 4/3（決めた時の測りは下）
SMALL_EST = 4.0      # 見込みがこれより短い選び方は並べない（秒）
PER_WORKER = 3.0     # それより長い時は見込み÷これ の本数
# 働き手の数を決めた時の測り（2026-11-09・静かな時・626 本）: 12 本 30.7〜31.8 秒・16 本 27.9〜28.6 秒・20 本 29.7 秒。
# 20 本より多いと、一番長い曲の解析（構成・1 本で 20 秒ほど）が同じコアのもう片方と取り合って 23 秒に延び、働き手を 1 つずつ起こす分
# （1 つ 0.09 秒）とテストを集める取り合いで最初のテストまでが 3.0 → 4.2 秒に延びる。前に「論理コアの 24 は少し遅かった」のも同じ理由。
# 小さい選び方（1 本・4 本・12 本）: test_nlmf 1.3・2.0・2.8 秒／test_intent 4.3・5.2・5.8 秒／test_kime 7.6・4.3・5.5 秒。


def _cache_value(config, key):
    """.pytest_cache の値を直に読む（働き手の数を決める時は config.cache がまだ無い）。-p no:cacheprovider の時は None"""
    try:
        d = Path(os.path.expandvars(config.getini('cache_dir'))).expanduser()
    except ValueError:
        return None
    if not d.is_absolute():
        d = Path(config.rootpath) / d
    try:
        return json.loads((d / 'v' / key).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _selected(config, durs):
    """選んだテストの nodeid（前回の時間の控えにある物）。見込めない選び方（-m・控えに無いファイル・場所の外）は None"""
    if getattr(config.option, 'markexpr', ''):
        return None
    root = Path(config.rootpath).resolve()
    inv = Path(config.invocation_params.dir)
    picked = set()
    for a in config.args:
        path, sep, rest = a.partition('::')
        p = Path(path)
        try:
            rel = (p if p.is_absolute() else inv / p).resolve().relative_to(root).as_posix()
        except (OSError, ValueError):
            return None
        if sep:
            want = f'{rel}::{rest}'
            hit = {k for k in durs if k == want or k.startswith(want + '[') or k.startswith(want + '::')}
            picked |= hit or {want}   # 控えに無い 1 件（足したばかり）は知らない物として数える
        else:
            pre = rel + ('::' if rel.endswith('.py') else '/')
            hit = {k for k in durs if rel in ('.', '') or k.startswith(pre)}
            if not hit:
                return None   # 控えに無いファイル・フォルダ＝何件あるか分からない
            picked |= hit
    kw = getattr(config.option, 'keyword', '')
    if kw:
        try:
            from _pytest.mark.expression import Expression
            expr = Expression.compile(kw)
        except Exception:   # noqa: BLE001
            return None

        def keep(nid):
            names = [n.lower() for n in nid.replace('/', '::').split('::')]
            return expr.evaluate(lambda s, **_: any(s.lower() in n for n in names))

        picked = {k for k in picked if keep(k)}
    if getattr(config.option, 'lf', False):
        failed = {k for k in (_cache_value(config, 'cache/lastfailed') or {}) if _alive(root, k)}
        if picked & failed:   # 落ちた物が今は無い（名前を変えた・消した）時は pytest も全部を流す
            picked &= failed
    return picked


def _alive(root, nodeid):
    """そのテストが今もありそうか（ファイルがあり、関数の定義が書いてある。控えには消した・名前を変えたテストも残る）"""
    path, _, rest = nodeid.partition('::')
    name = rest.split('::')[-1].split('[')[0]
    try:
        return f'def {name}(' in (root / path).read_text(encoding='utf-8')
    except OSError:
        return False


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config):
    """-n auto の働き手の数（冒頭の説明）。環境変数 PYTEST_XDIST_AUTO_NUM_WORKERS があれば部品の既定（その数）"""
    if os.environ.get('PYTEST_XDIST_AUTO_NUM_WORKERS'):
        return None
    args = [a for a in config.args if not a.startswith('-')]
    single = len(args) == 1 and '::' in args[0]   # テストを 1 つだけ指した（parametrize の物は控えにある数で見込む）
    try:
        import psutil
        phys = psutil.cpu_count(logical=False) or os.cpu_count() or 1
        logical = psutil.cpu_count() or phys
    except ImportError:
        logical = os.cpu_count() or 1
        phys = max(1, logical // 2)
    cap = max(1, min(logical, round(phys * AUTO_RATIO)))
    durs = _cache_value(config, DUR_KEY) or {}
    sel = _selected(config, durs)
    if sel is None:
        return 0 if single else cap
    est = sum(durs.get(k, UNKNOWN) for k in sel)
    if est < SMALL_EST or len(sel) <= 1:
        return 0
    return max(2, min(cap, len(sel), math.ceil(est / PER_WORKER)))


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_make_scheduler(config, log):
    if config.getoption('dist') != 'load':
        return None   # --dist loadfile 等は部品の物
    from xdist.scheduler import LoadScheduling

    durs = _durations(config)
    failed = set((config.cache.get('cache/lastfailed', {}) if getattr(config, 'cache', None) else {}) or {})

    def weight(nodeid):
        d = durs.get(nodeid)
        return UNKNOWN if d is None else (0.0 if d < SHORT else d)

    class LongFirst(LoadScheduling):
        """前回落ちた物を先に・長い順に 1 件ずつ配る。働き手には「走っている 1 件＋次の 1 件」を持たせ（部品の決まり＝次の 1 件が
        届くまで走り出さない）、走っている（次に走る）物が長ければ次の 1 件は短いテスト（並びの一番後ろ）、短ければ残りの一番長い物"""

        def __init__(self, config, log=None):
            super().__init__(config, log)
            if self.maxschedchunk is None:
                self.maxschedchunk = 1
            self.w = {}
            self.first = set()

        def _send_one(self, node):
            q = self.node2pending[node]
            ahead = q[-1] if q else None   # 送る物はこれの後ろに並ぶ
            tail = self.pending[-1]
            short_behind_long = ahead is not None and self.w.get(ahead, UNKNOWN) > 0 and self.w.get(tail, UNKNOWN) == 0
            i = self.pending.pop(-1 if short_behind_long else 0)
            q.append(i)
            node.send_runtest_some([i])

        def schedule(self):
            assert self.collection_is_completed
            if self.collection is not None:
                return super().schedule()   # 働き手が後から増えた時
            if not self._check_nodes_have_same_collection():
                self.log('**Different tests collected, aborting run**')
                return
            col = self.collection = next(iter(self.node2collection.values()))
            global _collected
            _collected = set(col)
            if not col:
                return
            self.w = {i: weight(col[i]) for i in range(len(col))}
            self.first = {i for i in range(len(col)) if col[i] in failed}
            # 前回落ちた物が先・同じ組の中は長い順・同じ重さは並びの順のまま
            self.pending[:] = sorted(range(len(col)), key=lambda i: (i not in self.first, -self.w[i]))
            for _ in range(2):
                for node in self.nodes:
                    if self.pending:
                        self._send_one(node)
            if not self.pending:
                for node in self.nodes:
                    node.shutdown()

        def check_schedule(self, node, duration=0):
            """1 件終わるたびに 1 件足す（部品の既定は残りの数から何件かまとめて送る＝長い物の後ろに長い物が並ぶ）"""
            if node.shutting_down:
                return
            if self.pending:
                if len(self.node2pending[node]) < 2:
                    self._send_one(node)
            else:
                node.shutdown()

    return LongFirst(config, log)


# ---- 試験用の固定の★の物差し（automap/rating_scale.py） ----
# ★の帯の決まり・NJS の式の決まりを確かめるテストは今の物差しの数に頼らない＝tools/library_build/update_rating.py で物差しを更新しても
# テストを直さなくてよい。使う所は pytestmark = pytest.mark.usefixtures('pinned_scale')
PINNED_NJS = {'stars': {'base': 8.57, 'x': 0.538, 'bpm': 0.0117, 'diff': {'Easy': 0.0, 'Normal': 1.09, 'Hard': 2.03, 'Expert': 2.97, 'ExpertPlus': 3.61}},
              'nps': {'base': 9.56, 'x': 0.685, 'bpm': 0.0069, 'diff': {'Easy': 0.0, 'Normal': 0.94, 'Hard': 1.64, 'Expert': 2.55, 'ExpertPlus': 3.38}}}


@pytest.fixture
def pinned_scale(monkeypatch):
    from automap import library_use as LU, njs, rating_scale as RS
    monkeypatch.setattr(RS, 'MOVED', {})
    monkeypatch.setattr(LU, 'NPS_BANDS', ([0, 4], [4, 6], [6, 8], [8, 10], [10, 12]))
    monkeypatch.setattr(LU, 'NPS_REF', {(0, 4): 3.1, (4, 6): 4.2, (6, 8): 5.7, (8, 10): 7.4, (10, 12): 9.3})
    monkeypatch.setattr(njs, 'COEF', PINNED_NJS)


@pytest.fixture(autouse=True)
def _i18n_recheck_every_call(monkeypatch):
    """訳の辞書は、設定・パックのファイルが変わったかを毎回確かめ直す（automap/i18n.py の MEMO_SEC＝本番は 0.5 秒ごと）。
    テストは設定・パックを書いた直後に読むので、覚えを切る（覚えそのものは tests/test_i18n.py の test_state_memo が見る）"""
    import sys
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    from automap import i18n
    monkeypatch.setattr(i18n, 'MEMO_SEC', 0)
    i18n.recheck()
