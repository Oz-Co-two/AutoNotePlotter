# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""取り込みの窓と曲のテンポの窓: 中身が窓より高い時も、押すボタンの列（.impFoot・.tpFoot）が窓の下に留まる（2026-12-30・docs/開発メモ/アプリの画面と窓.md）"""
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / 'app' / 'static'


def rule(css, sel):
    """セレクタ 1 つの決まりの中身（同じセレクタが何度あっても全部をつなぐ）→ {項目: 値}"""
    text = re.sub(r'/\*.*?\*/', '', (STATIC / css).read_text(encoding='utf-8'), flags=re.S)
    got = [m[1] for m in re.findall(r'([^{}]+)\{([^{}]*)\}', text) if sel in [s.strip() for s in m[0].split(',')]]
    assert got, f'{css} に {sel} が無い'
    return dict((k.strip(), v.strip()) for k, v in (d.split(':', 1) for d in ';'.join(got).split(';') if ':' in d))


@pytest.mark.parametrize('css, foot, body', [('importer.css', '.imp .impFoot', '.imp .dlgBody'), ('tempo.css', '.tpFoot', '.tpBody')])
def test_foot_sticks(css, foot, body):
    f, b = rule(css, foot), rule(css, body)
    assert (f['position'], f['bottom'], f['background']) == ('sticky', '0', 'var(--panel)')   # 地の色が無いと、流れる中身が透ける
    pad = b.get('padding-bottom') or b['padding'].split()[-1]
    assert pad == '0'   # 余白を中身の側が持つと、列の下に中身がのぞく


def test_only_one_foot_sticks_while_choosing_tempo():
    assert rule('importer.css', '.imp .impTempo:not([hidden])~section .impFoot')['position'] == 'static'


def test_speed_choice_above_cover():
    """低い窓でも「音の分け方」が初めから見えるように、カバー画像より上に置く"""
    js = (STATIC / 'js' / 'importer.js').read_text(encoding='utf-8')
    assert 0 < js.index('id="impSpeed"') < js.index('id="impCovers"')
