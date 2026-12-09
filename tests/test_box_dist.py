# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""配る手本の箱の表（tools/library_build/make_box_dist.py・2026-11-28・docs/ライブラリ仕様.md 6.17）: 元の表（melody_full.py --out）と
読む側から見て同じ答え（全部の行・問い合わせ・melody.apply）・辿れる物が無いかの確かめ・配布物に入れる所（build_embed）・準備の窓（setup.box_state）"""
import json
import random
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / 'tools' / 'library_build'), str(ROOT / 'tools' / 'dist'), str(ROOT / 'app')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from automap import config, form, make_mark, melody, theme  # noqa: E402

A = [[3, 0, 1], [3, 0, 0], [3, 0, 1], [3, 0, 0]]
B = [[2, 0, 1], [2, 1, 0], [2, 0, 1], [2, 1, 0]]
C = [[3, 1, 6], [3, 1, 4], [3, 1, 6], [3, 1, 4]]


def _agg(n=60, seed=3):
    """手本の全部の所の行（melody_full.build が集める形＝鍵 (ioi, hands, mask, iv, bpm, a, b, omask, oiv, dseq, acc) → 場所の数）"""
    rng = random.Random(seed)
    cyc = [[[max(0, min(3, x + dx)), y, d] for x, y, d in c] for dx in (0, -1, 1) for c in (A, B, C)]
    agg = {}
    for k in range(n):
        a, b = rng.choice(cyc), rng.choice(cyc)
        v = ([True] * 4, rng.choice(([2, 2, 3], [2, 1, 3], [1, 2, 3], [-2, -2, -3]))) if k % 3 != 1 else None
        o = ([True] * 4, rng.choice(([2, 2, 3], [2, 3, 3]))) if k % 3 != 0 else None
        ioi = [12, 12, 12] if k % 7 else [6, 6, 12]
        key = (json.dumps(ioi), json.dumps([1, 1, 1, 1]), json.dumps(v[0]) if v else None, json.dumps(v[1]) if v else None,
               rng.choice((115.0, 120.0, 125.0, 200.0)), json.dumps(a, separators=(',', ':')), json.dumps(b, separators=(',', ':')),
               json.dumps(o[0]) if o else None, json.dumps(o[1]) if o else None, rng.choice(('KSKS', 'KKSS', None)), json.dumps([2, 2, 1, 2]))
        agg[key] = agg.get(key, 0) + rng.randrange(1, 4)
    return agg


def _src(tmp_path, name='box_c8.sqlite', max_chain=8):
    """元の表（melody_full.write_shapes＋reindex＝本物と同じ作り方・つながりを max_chain で切る）"""
    import melody_full as MF
    agg = _agg()
    lvs = {k: (i % 6) - 2 for i, k in enumerate(agg)}
    placed = {}
    for k, n in agg.items():
        placed[(k[5], k[6])] = placed.get((k[5], k[6]), 0) + n
    p = tmp_path / name
    MF.write_shapes(agg, lvs, placed, p, 3, max_chain=max_chain, log=lambda *a: None)
    MF.reindex(p, log=lambda *a: None, fresh=True)
    return p


def _voc(ns, b0=0):
    return [{'beat': b0 + x, 'midi': m, 'length': 0.4, 's': 1.0} for x, m in ns]


UP = [(0, 60), (1, 62), (2, 64), (3, 67)]


def test_make_same_answers(tmp_path):
    """配る表は読む側から見て元と同じ（全部の行・型・問い合わせ・melody.apply の答え・作り方の印の字）・辿れる物が無い"""
    import make_box_dist as D
    src = _src(tmp_path)
    assert D.src_problems(src) == []
    out = tmp_path / 'dist' / melody.BOX_FILE
    info = D.make(src, out, log=lambda *a: None)
    assert info['dist']['version'] == D.DIST_VERSION and info['max_chain'] == D.MAX_CHAIN
    assert D.problems(out) == []
    assert D.check(src, out, log=lambda *a: None) == []
    assert melody.box_problem(out) is None
    # 作り直しの答え（melody.apply）も同じ・作り方の印の字は名前の外が同じ
    blocks = [form.Block(0, 8, 0, 2, group='A', base='A', level=2, tension=0.5, vocal=True),
              form.Block(8, 16, 2, 4, group='B', base='B', level=2, tension=0.5, vocal=False)]
    mu = {'bars': [0, 4, 8, 12], 'lab': {'mel': [0, 1, -1, -1], 'acc': [0, 1, 2, 3], 'drum': [0, 0, 0, 0]}}
    hits = [SimpleNamespace(beat=float(k), hands=1) for k in range(16)]
    ons = {'kick': [{'beat': float(b), 's': 1.0} for b in range(0, 16, 2)], 'snare': [{'beat': float(b), 's': 0.9} for b in range(1, 16, 2)]}
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(4)}
    lib = {'hands': [{'cycle': A, 'maps': 5, 'rarity': '定番', 'freq': '定番'}], 'pairs': [], 'songs': 100}
    try:
        got = []
        for path in (src, out):
            res = []
            for seed in range(1, 6):
                for tough in (None, {h.beat: -2 for h in hits}, {h.beat: 3 for h in hits}):
                    g, rep, over, rar = melody.apply(bgd, blocks, mu, _voc(UP) + _voc(UP, 4), hits, lib, 0, seed, path, bpm=120,
                                                     other=_voc(UP, 8), ons=ons, tough=tough, tough0=0)
                    res.append(json.dumps([sorted((k, repr(v)) for k, v in g.items()), rep.get('used'), rep.get('by_cue'),
                                           sorted((k, v.key()) for k, v in over.items())], default=repr))
            got.append(res)
        assert got[0] == got[1] and any(json.loads(x)[1] for x in got[0])   # 箱で決めた小節がある（比べが空でない）
    finally:
        melody.forget()
    a, b = make_mark.box_text(src), make_mark.box_text(out)
    assert a.replace(src.name, '') == b.replace(out.name, '') and out.name in b


def _copy(out, tmp_path, name):
    p = tmp_path / name
    p.write_bytes(out.read_bytes())
    return p


def test_problems_catch_traceable_and_versions(tmp_path):
    """配る表の確かめ（make_box_dist.problems）: 決まった物の外の表・info の項目・字の形・行の順・配布の形の版・切った長さ・作り方の版を見つける"""
    import make_box_dist as D
    src = _src(tmp_path)
    out = tmp_path / 'ok' / melody.BOX_FILE
    D.make(src, out, log=lambda *a: None)
    assert D.problems(out) == []

    def broken(name, *sql, info=None):
        p = _copy(out, tmp_path, name)
        con = sqlite3.connect(p)
        for q in sql:
            con.execute(q)
        for k, v in (info or {}).items():
            con.execute('INSERT OR REPLACE INTO info VALUES (?, ?)', (k, json.dumps(v, ensure_ascii=False)))
        con.commit()
        con.close()
        return D.problems(p)
    assert any('表が決まった物でない' in x for x in broken('t.sqlite', 'CREATE TABLE songs (name TEXT)'))
    assert any('決まった物の外の項目' in x for x in broken('i.sqlite', info={'playlist': 'だれかの曲'}))
    assert any('数の外の値' in x for x in broken('n.sqlite', info={'songs': '曲の名前'}))
    assert any('数の外の値' in x for x in broken('n2.sqlite', info={'cue_rows': {'曲の名前': 1}}))
    assert any('作った日' in x for x in broken('b.sqlite', info={'built_at': 'Song - Mapper'}))
    assert any('consts' in x for x in broken('s.sqlite', info={'consts': dict(json.loads(json.dumps(melody.full_consts())), song='x')}))
    assert any('決まった形でない字' in x for x in broken('a.sqlite', "UPDATE shapes_t SET a = 'Song Title - Mapper' WHERE id = 1"))
    assert any('決まった形でない字' in x for x in broken('d.sqlite', "UPDATE dict_ioi SET s = 'abc123' WHERE id = 1"))
    assert any('辞書に無い物' in x for x in broken('k.sqlite', 'UPDATE shapes_t SET ioi = 9999 WHERE id = 1'))
    assert any('中身の順でない' in x for x in broken('o.sqlite', 'UPDATE shapes_t SET id = -1 WHERE id = (SELECT MAX(id) FROM shapes_t)'))
    assert any('決まった範囲でない' in x for x in broken('r.sqlite', 'UPDATE shapes_t SET lv = 9 WHERE id = 1'))
    assert any('配布の形の版' in x for x in broken('v.sqlite', info={'dist': {'version': D.DIST_VERSION + 1}}))
    assert any('つながりを切った長さ' in x for x in broken('c.sqlite', info={'max_chain': 12}))
    assert any('作り方の版が合わない' in x for x in broken('f.sqlite', info={'full_ver': melody.FULL_VER + 1}))
    assert any('索引の版' in x for x in broken('x.sqlite', info={'index': melody.INDEX_VER + 1}))
    assert D.problems(tmp_path / 'none.sqlite') and 'が無い' in D.problems(tmp_path / 'none.sqlite')[0]
    # 元の表の確かめ: 切っていない表・もう配る形の表は元にしない・同じ場所に書かない
    assert any('つながりを切った長さ' in x for x in D.src_problems(_src(tmp_path, 'all.sqlite', max_chain=0)))
    assert any('もう配布の形' in x for x in D.src_problems(out))
    with pytest.raises(SystemExit):
        D.make(src, src, log=lambda *a: None)


def test_build_embed_box(tmp_path):
    """配布物を作る台本（build_embed）: 配る表の既定の場所は設定の melody_box の隣の melody-box.sqlite・配る形でない表は入れない"""
    import build_embed as BE
    import make_box_dist as D
    assert BE.BOX_NAME == melody.BOX_FILE
    assert BE.box_source({}) is None
    assert BE.box_source({'melody_box': str(tmp_path / 'final' / 'box_c8.sqlite')}) == tmp_path / 'final' / melody.BOX_FILE
    assert BE.box_source({'melody_box': str(tmp_path / 'final' / melody.BOX_FILE)}) == tmp_path / 'final' / melody.BOX_FILE
    src = _src(tmp_path)
    assert any('配布の形の版' in x for x in BE.box_problems(src))   # 元の表（配る形でない）は入れない
    out = tmp_path / melody.BOX_FILE
    D.make(src, out, log=lambda *a: None)
    assert BE.box_problems(out) == []


def test_setup_box_state(tmp_path, monkeypatch):
    """準備の窓（setup.box_state）: 設定の melody_box の表 → 使える（配る形・曲の数）／無い・版が違う → 使えない訳（作り直しが止まる字）／
    設定で切った（false）→ ok・off。揃っているか（ready）に入る"""
    import make_box_dist as D
    import setup
    src = _src(tmp_path)
    out = tmp_path / melody.BOX_FILE
    D.make(src, out, log=lambda *a: None)
    cfgp = tmp_path / 'config.json'

    def with_box(v):
        cfgp.write_text(json.dumps({'melody_box': v}), encoding='utf-8')
        monkeypatch.setenv('AUTOMAP_CONFIG', str(cfgp))
        return setup.box_state()
    st = with_box(str(out))
    assert st['ok'] and st['dist'] and st['songs'] == 3 and st['rows'] and not st['bundled'] and st['why'] is None
    st = with_box(str(src))
    assert st['ok'] and not st['dist']   # 開発の PC の元の表もそのまま使える（作り直しの答えは同じ）
    st = with_box(str(tmp_path / 'none.sqlite'))
    assert not st['ok'] and '手本の箱の表が無い' in st['why']
    assert with_box(False) == {'ok': True, 'off': True, 'path': None}
    # 同梱の場所（配布物のふり＝config.app_root()/data）
    monkeypatch.setattr(config, 'app_root', lambda: tmp_path)
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data' / melody.BOX_FILE).write_bytes(out.read_bytes())
    cfgp.write_text('{}', encoding='utf-8')
    st = setup.box_state()
    assert st['ok'] and st['bundled'] and st['dist']
