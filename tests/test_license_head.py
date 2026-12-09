# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""ソースファイルの頭のライセンスの 1 行（tools/license_head.py・GPLv3 7 条の追加の条項の知らせ・docs/開発メモ/配布と道具.md）:
git が管理している対象のファイルには入っている・入れない物（写した物・MIT の道具）には入っていない・入れない物の一覧が実際の場所を指している・
置き方の決まり（足す 1 行の外は変えない・BOM・行の終わり・シバン・doctype・@echo off・何度流しても 1 行）"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _tool():
    spec = importlib.util.spec_from_file_location('license_head_tool', ROOT / 'tools' / 'license_head.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


LH = _tool()
FIX = 'tools/license_head.py --write を流す'


def _git_files():
    files = LH.tracked(ROOT)
    if files is None:
        pytest.skip('git が使えない・リポジトリでない（配布物など）')
    return files


def test_tracked_sources_have_the_line():
    files = _git_files()
    tg = LH.targets(ROOT, files)
    assert tg, '対象のファイルが 1 つも無い（KINDS・EXCLUDE を確かめる）'
    bad = {}
    for f in tg:
        st, _ = LH.fix(f, (ROOT / f).read_bytes())
        if st != 'ok':
            bad[f] = st
    head = dict(list(bad.items())[:20])
    assert not bad, f'ライセンスの 1 行が無い・決まった所に無いファイルが {len(bad)} 個（{FIX}・misplaced は手で直す）: {head}'


def test_excluded_sources_do_not_have_the_line():
    files = _git_files()
    ex = LH.excluded_files(ROOT, files)
    assert ex, '入れない物が 1 つも見つからない（EXCLUDE の名前を確かめる）'
    has = [f for f in ex if LH.TEXT.encode('ascii') in (ROOT / f).read_bytes()]
    assert not has, f'入れない物（写した物・MIT の道具＝1 バイトも変えない）に 1 行が入っている: {has}'


def test_exclude_entries_point_to_real_places():
    """名前を変えた・消した時に気づく（/ で終わる物はフォルダ・ほかはファイル）"""
    gone = [e for e in LH.EXCLUDE if not ((ROOT / e).is_dir() if e.endswith('/') else (ROOT / e).is_file())]
    assert not gone, f'EXCLUDE（tools/license_head.py）が無い場所を指している: {gone}'


def test_line_is_ascii_and_the_same_text():
    assert LH.TEXT == 'License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md'
    for ext in LH.KINDS:
        LH.line_for('x' + ext).decode('ascii')


@pytest.mark.parametrize('name, before, after', [
    ('a.py', b'"""doc"""\nimport x\n', b'# {T}\n"""doc"""\nimport x\n'),
    ('a.py', b'"""doc"""\r\nimport x\r\n', b'# {T}\r\n"""doc"""\r\nimport x\r\n'),
    ('a.py', b'#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n"""d"""\n', b'#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n# {T}\n"""d"""\n'),
    ('a.py', b'# -*- coding: utf-8 -*-\nx = 1\n', b'# -*- coding: utf-8 -*-\n# {T}\nx = 1\n'),
    ('a.py', b'#!/usr/bin/env python\nx = 1\n', b'#!/usr/bin/env python\n# {T}\nx = 1\n'),
    ('a.py', b'\xef\xbb\xbf"""d"""\r\n', b'\xef\xbb\xbf# {T}\r\n"""d"""\r\n'),
    ('a.py', b'', b'# {T}\n'),
    ('a.js', b'// head\nimport {x} from "./y.js";\n', b'// {T}\n// head\nimport {x} from "./y.js";\n'),
    ('a.cs', b'using System;\r\n', b'// {T}\r\nusing System;\r\n'),
    ('a.css', b':root { --a: 1; }\n', b'/* {T} */\n:root { --a: 1; }\n'),
    ('a.css', b'@charset "utf-8";\r\nbody {}\r\n', b'@charset "utf-8";\r\n/* {T} */\r\nbody {}\r\n'),
    ('a.html', b'<!doctype html>\r\n<html>\r\n', b'<!doctype html>\r\n<!-- {T} -->\r\n<html>\r\n'),
    ('a.html', b'<!DOCTYPE html>\n<html>\n', b'<!DOCTYPE html>\n<!-- {T} -->\n<html>\n'),
    ('a.bat', b'@echo off\r\nrem \x93\xfa\x96\x7b\x8c\xea\r\nstart x\r\n', b'@echo off\r\nrem {T}\r\nrem \x93\xfa\x96\x7b\x8c\xea\r\nstart x\r\n'),
    ('a.js', b'x();', b'// {T}\nx();'),
])
def test_insert_rules(name, before, after):
    want = after.replace(b'{T}', LH.TEXT.encode('ascii'))
    st, got = LH.fix(name, before)
    assert st == 'add' and got == want
    assert LH.fix(name, got) == ('ok', got)          # 2 回流しても 2 行にならない


def test_cannot_place_and_misplaced():
    assert LH.fix('a.bat', b'echo on\r\n') == ('noplace', b'echo on\r\n')
    moved = b'"""d"""\n# ' + LH.TEXT.encode('ascii') + b'\n'
    assert LH.fix('a.py', moved) == ('misplaced', moved)


def test_excluded_names():
    assert LH.excluded('automap/song_analysis/tempo.py') and LH.excluded('app/static/blreplay/index.html')
    assert LH.excluded('tools/separate.py') and not LH.excluded('tools/separate_x.py') and not LH.excluded('automap/flow.py')
