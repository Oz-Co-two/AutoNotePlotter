# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""NLM（Non-Linear Mapper）と共通の部品（tools/sep_install.py の節「両アプリ共通の約束」・2026-12-13）の突き合わせ:
NLM の separator/sep_install.py と、共通の節の字が同じか・部品の一覧（FILES（埋め込み用の Python を除く）・WEIGHTS・MIN_VERSIONS・LIBS・PIP・
TORCH・DEMUCS・HF_REV・LOCK_ID・PACK_FORMAT・PY_VER・VARIANTS・KEY_FILES）が同じか。SIZES（それぞれのアプリで測った大きさ）は比べない。

環境変数 NLM_ROOT（NLM のリポジトリの場所）がある時だけ動く（公開するので場所をコードに書かない）。NLM のファイルは読むだけ
（import しない＝__pycache__ を作らない・ast で読む）。片方で一覧・共通の節を直したら、もう片方も同じ日に同じ版へ。
  NLM_ROOT=<NLM の場所> .venv/Scripts/python.exe -m pytest -q tests/test_sep_shared.py
"""
import ast
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ANP_TOOL = ROOT / 'tools' / 'sep_install.py'
NLM_REL = Path('separator') / 'sep_install.py'
BEGIN = '# ---------------------------------------------------------------- 両アプリ共通の約束'
END = '# ---------------------------------------------------------------- 入れる\n'
NAMES = ('FILES', 'WEIGHTS', 'MIN_VERSIONS', 'LIBS', 'PIP', 'TORCH', 'DEMUCS', 'HF_REV', 'LOCK_ID', 'PACK_FORMAT', 'PY_VER', 'VARIANTS', 'KEY_FILES')
ONLY_NLM = {'FILES': ('python',)}   # NLM の一覧にだけある物（埋め込み用の Python＝ANP は配布物の runtime/ から作る）


def _text(p):
    return Path(p).read_bytes().decode('utf-8').replace('\r\n', '\n')


def shared_section(src):
    """共通の節（見出しの行から「入れる」の見出しの前まで）"""
    i, j = src.index(BEGIN), src.index(END)
    assert i < j
    return src[i:j]


def lists(src):
    """道具の頭の一覧 → {名前: 値}（字で書いた物は literal_eval・LOCK_ID は式の形）"""
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id in NAMES:
            name = n.targets[0].id
            try:
                v = ast.literal_eval(n.value)
            except ValueError:
                v = ast.dump(n.value)   # f 文字列（LOCK_ID）
            for k in ONLY_NLM.get(name, ()):
                if isinstance(v, dict):
                    v.pop(k, None)
            out[name] = v
    return out


def test_section_markers_in_anp():
    """ANP の道具に共通の節がある（NLM が無くても見る）"""
    src = _text(ANP_TOOL)
    sec = shared_section(src)
    for name in ('def shared_dir', 'def read_pointer', 'def write_pointer', 'def drop_pointer', 'class PackLock', 'def lock_holder',
                 'def install_holder', 'def hold', 'LIGHT_REPO = ', 'LIGHT_REV = ', 'LIGHT_FILES = [', 'def light_dir'):
        assert name in sec, name
    assert set(lists(src)) == set(NAMES)


@pytest.mark.skipif(not os.environ.get('NLM_ROOT'), reason='NLM_ROOT が無い（NLM の道具と突き合わせる時だけ）')
def test_same_as_nlm():
    nlm = Path(os.environ['NLM_ROOT']) / NLM_REL
    assert nlm.is_file(), nlm
    a, b = _text(ANP_TOOL), _text(nlm)
    assert shared_section(a) == shared_section(b), '共通の節の字が NLM と違う（NLM の separator/sep_install.py から写し直す）'
    la, lb = lists(a), lists(b)
    diff = [n for n in NAMES if la.get(n) != lb.get(n)]
    assert not diff, f'一覧が NLM と違う: {diff}（同じ日に同じ版へそろえる）'
