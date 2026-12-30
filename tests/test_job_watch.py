# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""作業（/api/job）の見張り: 1 回の失敗でやめない（js/store.js の ask・askJob）・二重に走らせない（js/importer.js の poll）・作業の流れが項目を足している
最中でも答えが返る（server.job_view）。動きは見えない Edge で確かめた（docs/開発メモ/アプリの画面と窓.md「作業の見張り」）＝ここは形だけ"""
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
JS = ROOT / 'app' / 'static' / 'js'


def _js(name):
    return (JS / name).read_text(encoding='utf-8')


def test_watchers_use_the_retrying_reader():
    """1 回の失敗で見張りをやめる読み方（api('GET', '/api/job?id=…') を直に）を足さない。失敗しても自分で取り直し続ける窓だけ直に読んでよい"""
    own = {'bsexport.js', 'setup.js'}   # 失敗のたびに setTimeout(tick) で取り直す
    for f in JS.glob('*.js'):
        s = f.read_text(encoding='utf-8')
        direct = re.findall(r"""(?:api|call)\('GET', ['`]/api/job\?id=[^\n]*""", s)
        assert not direct or (f.name in own and all('setTimeout(tick' in x for x in direct)), (f.name, direct)
    for f in ('importer.js', 'main.js', 'expand.js', 'versions.js', 'tempo.js', 'update.js'):
        assert 'askJob(' in _js(f), f


def test_ask_gives_up_only_on_4xx_or_repeated_failures():
    s = _js('store.js')
    m = re.search(r'const ASK = \{timeout: (\d+), give: (\d+), tries: (\d+), wait: (\d+)\}', s)
    timeout, give, tries, wait = map(int, m.groups())
    assert give >= 10000 and tries >= 3 and wait <= 1000 and timeout >= 5000
    assert 'e.status >= 400 && e.status < 500' in s and '{status: r.status}' in s


def test_import_poll_is_single_and_survives_view_errors():
    s = _js('importer.js')
    body = s[s.index('async function poll()'):s.index('function paint(j)')]
    assert 'my = ++TURN' in body and 'askJob(jb.id, {mine})' in body
    assert body.index('try { paint(j); } catch') < body.index('timer = setTimeout(poll, 1000)')   # 描く所の例外の後でも次の回を予約する


def test_job_view_while_the_job_is_adding_items():
    """作業の流れが項目を足す・外す間に読んでも RuntimeError（dictionary changed size during iteration）にならない＝答えが必ず返る"""
    import server
    j, stop, bad = {f'k{i}': i for i in range(300)} | {'state': 'running'}, threading.Event(), []

    def churn():
        i = 0
        while not stop.is_set():
            j[f'x{i % 50}'] = i
            j.pop(f'x{(i + 25) % 50}', None)
            i += 1

    old = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    th = threading.Thread(target=churn, daemon=True)
    th.start()
    try:
        for _ in range(3000):
            try:
                assert server.job_view(j)['state'] == 'running'
            except RuntimeError as e:
                bad.append(str(e))
    finally:
        stop.set()
        th.join()
        sys.setswitchinterval(old)
    assert not bad, (len(bad), bad[0])
