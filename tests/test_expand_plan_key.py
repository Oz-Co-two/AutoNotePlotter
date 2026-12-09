# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""難易度の展開の窓の派生の既定（2026-11-27）: 同じ画面のまま別の曲・変えた曲の設定で展開した時に、前の曲・前の設定の既定を使わない。
前は画面（app/static/js/expand.js）が既定を基準と刻みだけの鍵で覚えていて、U&I の派生が偽顔の年（2020・22〜24）で、桃源郷の派生が BURN の
時期と★の帯で作られた（どちらも同じ画面で直前に同じ基準・刻みで展開した曲）。2026-11-28 から派生の型の範囲は振りにくさの段で決まる＝
既定の元は曲の振りにくさ（place.tough）。画面の鍵は字で確かめ（Node を使わない）、サーバーの既定（POST /api/expand/plan）が曲ごとの
設定から作ることは呼んで確かめる"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
JS = (ROOT / 'app' / 'static' / 'js' / 'expand.js').read_text(encoding='utf-8')


def test_screen_plan_memo_is_per_song_and_setting():
    """派生の既定の覚え（PLAN）の鍵＝曲（S.file）・曲の振りにくさ（INFO.tough）・基準・刻み。PLAN を引く所は planKey だけを通す"""
    m = re.search(r'^const planKey = \(\) => `(.*)`;$', JS, re.M)
    assert m, 'expand.js の planKey が見つからない'
    key = m.group(1)
    for part in ('${S.file}', 'INFO.tough', '${X.base}', '${X.step}'):
        assert part in key, f'planKey に {part} が無い'
    uses = re.findall(r'PLAN\[([^\]]+)\]', JS)
    assert uses and all(u in ('key', 'planKey()') for u in uses), uses   # 基準と刻みで直に引く所を足さない
    assert re.search(r'\bkey = planKey\(\);', JS)   # loadPlans が覚える鍵も planKey


def test_screen_shows_last_result_only_for_its_song():
    """窓を開いた時の前の結果の表は、その結果を作った曲の時だけ（別の曲を開いたら出さない）"""
    assert 'RUN = Object.assign({id, t0: Date.now(), file: S.file}, meta)' in JS
    assert 'RES = Object.assign({file: RUN.file}, j)' in JS
    assert "RES && RES.file === S.file ? resultHTML(RES) : ''" in JS


@pytest.fixture
def two_songs(tmp_path, monkeypatch):
    """同じ基準（Expert）・違う振りにくさの 2 曲（A＝−1・B＝+2）"""
    import server
    import expand
    monkeypatch.setattr(server, 'OUT', tmp_path / 'out')
    monkeypatch.setattr(server, 'CACHE', tmp_path / 'cache')
    monkeypatch.setattr(server, 'CONFIG', tmp_path / 'config.local.json')
    (tmp_path / 'out').mkdir()
    expand.routes(server)
    toughs = {'A': -1, 'B': 2}
    for name, t in toughs.items():
        p = tmp_path / 'out' / f'{name}.intent-s1.nlmf'
        server.save_work(p, {'ranges': [], 'line': [], 'auto_rest': {'on': False, 'b': None}, 'diff': 'Expert', 'place': {'tough': t}})
    return expand, toughs


def test_server_plans_follow_each_song(two_songs):
    """同じ基準・刻みでも、既定の振りにくさと型の集まりはその曲の作業ファイルの振りにくさから（曲 A の既定を曲 B に使わない）"""
    from automap import library_setting as LS
    X, toughs = two_songs
    for name, t in toughs.items():
        r = X.plans({'file': f'{name}.intent-s1.nlmf', 'base': 'Expert', 'targets': ['ExpertPlus', 'Hard'], 'step_pct': 10})
        assert r['tough'] == t
        for d in ('ExpertPlus', 'Hard'):
            want = LS.tough_default('Expert', d, t)
            assert r['plans'][d]['tough'] == want and r['plans'][d]['types'] == LS.types_text(want, d)


def test_server_plans_follow_a_changed_setting(two_songs):
    """曲の振りにくさを変えた後の既定は新しい段から（前の段で覚えた既定を返さない）"""
    import server
    X, toughs = two_songs
    p = server.OUT / 'B.intent-s1.nlmf'
    ask = {'file': p.name, 'base': 'Expert', 'targets': ['Hard'], 'step_pct': 10}
    assert X.plans(ask)['plans']['Hard']['tough'] == 1
    server.save_work(p, dict(server.load_work(p), place={'tough': -2}))
    assert X.plans(ask)['plans']['Hard']['tough'] == -2
