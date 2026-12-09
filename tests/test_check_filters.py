# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""区間の点検（app/check.py）: 人の譜面の選び方＝くじが型を取る譜面と同じ（曲の振りにくさの段から＝library_setting.tough_filters・2026-11-28。
前の曲ごとのライブラリの設定・時期の自動・新しい曲の既定は除いた）"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))


def test_filters_follow_the_tough_step():
    import check
    from automap import library_setting as LS
    f, label = check._filters(0)
    assert f == LS.tough_filters(0) == {'sources': ['ranked'], 'diffs': ['Expert', 'ExpertPlus']} and '振りにくさ 0' in label
    f2, label2 = check._filters(-2)
    assert f2['diffs'] == ['Hard', 'Expert'] and '振りにくさ -2' in label2 and 'Hard・Expert の譜面' in label2
    assert check._filters(None)[0] == f   # 数でない段は 0
