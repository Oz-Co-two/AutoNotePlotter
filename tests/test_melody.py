# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""メロディで小節のテーマを決める＝手本の箱（automap/melody.py・tools/library_build/melody_places.py・melody_full.py・compose --melody-box・
2026-11-28 からアプリの作り直しの既定＝melody.box_path・box_problem）"""
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools' / 'library_build'))
sys.path.insert(0, str(ROOT / 'app'))
from automap import form, lottery, melody, theme  # noqa: E402

UP = [(0, 60, 0.5, 1), (1, 62, 0.5, 1), (2, 64, 0.5, 1), (3, 67, 0.5, 1)]
DOWN = [(0, 67, 0.5, 1), (1, 64, 0.5, 1), (2, 62, 0.5, 1), (3, 60, 0.5, 1)]
OFF = [(0.5, 50, 0.25, 1), (1.5, 70, 0.25, 1), (2.5, 50, 0.25, 1), (3.5, 70, 0.25, 1)]   # 裏拍の跳び
BEAT_HITS = [[0, 1], [1, 1], [2, 1], [3, 1]]


def _voc(ns, b0=0):
    return [{'beat': b0 + x, 'midi': m, 'length': ln, 's': s} for x, m, ln, s in ns]


def _hits(hs, b0=0):
    return [SimpleNamespace(beat=b0 + x, hands=h) for x, h in hs]


def test_box_sigs_and_place_near():
    """続く打点 4 つの形: 移調しても同じ・逆の運び・両手かの違い・テンポの比の外は近くない"""
    a = melody.box_sigs(_voc(UP), _hits(BEAT_HITS), 0, 4, first=True)[0]
    up5 = melody.box_sigs(_voc([(x, m + 5, ln, s) for x, m, ln, s in UP]), _hits(BEAT_HITS), 0, 4, first=True)[0]
    assert melody.place_near(a, 120, up5, 120) == pytest.approx(0.0)
    near = melody.box_sigs(_voc([(0, 60, .5, 1), (1, 63, .5, 1), (2, 65, .5, 1), (3, 67, .5, 1)]), _hits(BEAT_HITS), 0, 4)[0]
    assert melody.place_near(a, 120, near, 120) == pytest.approx(2 / 3)
    dn = melody.box_sigs(_voc(DOWN), _hits(BEAT_HITS), 0, 4)[0]
    assert melody.place_near(a, 120, dn, 120) is None
    assert melody.place_near(a, 120, up5, 200) is None
    dbl = melody.box_sigs(_voc(UP), _hits([[0, 1], [1, 1], [2, 1], [3, 2]]), 0, 4)[0]
    assert melody.place_near(a, 120, dbl, 120) == (None if melody.BOX_HANDS else pytest.approx(0.0))   # 両手かを見る時だけ違う
    assert melody.box_sigs(_voc(OFF), _hits(BEAT_HITS), 0, 4) == []   # 打点の高さが分からない
    two = melody.box_sigs(_voc(UP + [(x + 4, m, ln, s) for x, m, ln, s in UP]), _hits(BEAT_HITS + [[x + 4, 1] for x, _ in BEAT_HITS]), 0, 8)
    assert len(two) == 5


def test_windows():
    """型の出た範囲 → 半分以上重なる 4 拍の小節"""
    import melody_places as MP
    assert MP.windows(0, 6, 1) == [0, 4]
    assert MP.windows(5, 6, 1) == [4]         # 5〜7＝小節 4〜8 と 2 拍（半分）
    assert MP.windows(5.5, 6, 1) == []        # 1.5 拍だけ


def _table(tmp_path, rows):
    """rows＝[(曲, kind, key, 歌の音符, 打点, BPM)]"""
    import melody_places as MP
    p = tmp_path / 'mp.sqlite'
    con = sqlite3.connect(p)
    con.executescript(MP.SCHEMA)
    con.execute("INSERT INTO info VALUES ('version', ?)", (json.dumps(melody.VERSION),))
    for i, (song, kind, key, notes, hits, bpm) in enumerate(rows):
        con.execute('INSERT INTO places (song, map_id, diff_id, difficulty, kind, pkey, w0, wlen, gap, notes, hits, bpm) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                    (song, 1, 1, 'Expert', kind, key, 4.0 * i, 4.0, 1.0, json.dumps([list(n) for n in notes]), json.dumps(hits), bpm))
    con.commit()
    con.close()
    return p


A = [[2, 0, 1], [3, 1, 5], [2, 0, 1], [3, 2, 0]]
B = [[1, 0, 6], [3, 2, 0], [1, 0, 6], [3, 1, 5]]
C = [[2, 0, 1], [2, 2, 0], [2, 0, 1], [3, 1, 5]]


def _tk(x):
    return melody.theme_key('hand', json.dumps(x))


def test_box_near_and_rhythm(tmp_path):
    """近い場所の違う型・リズム・テンポの合わない場所と遠い運びは入れない・使ってよい型の外は入れない"""
    p = _table(tmp_path, [('s1', 'hand', json.dumps(A), UP, BEAT_HITS, 120), ('s2', 'hand', json.dumps(B), DOWN, BEAT_HITS, 120),
                          ('s3', 'hand', json.dumps(C), UP, BEAT_HITS, 220), ('s4', 'hand', json.dumps(C), UP, [[0, 1], [.5, 1], [1, 1], [1.5, 1]], 120),
                          ('s5', 'hand', json.dumps(B), UP, BEAT_HITS, 130)])
    t = melody.load(p)
    assert t['n_songs'] == 4   # s4 は打点の高さの分かる所が 2 つだけ＝場所にならない
    th = {_tk(x): theme.Theme([tuple(s) for s in x], [tuple(s) for s in x], 3, 'sym') for x in (A, B, C)}
    sg = melody.box_sigs(_voc(UP), _hits(BEAT_HITS), 0, 4, first=True)[0]
    got = melody.box(sg, 120, t, th)
    assert sorted(x[1].key() for x in got) == sorted(th[_tk(x)].key() for x in (A, B))
    only_a = {_tk(A): th[_tk(A)]}
    assert [x[1].key() for x in melody.box(sg, 120, t, only_a)] == [th[_tk(A)].key()]
    assert len(melody.box(sg, None, t, th)) == 3   # テンポを見ない時は s3 も入る


def test_load_version(tmp_path):
    p = _table(tmp_path, [])
    con = sqlite3.connect(p)
    con.execute("UPDATE info SET v = '99' WHERE k = 'version'")
    con.commit()
    con.close()
    with pytest.raises(melody.TableError):
        melody.load(p)
    with pytest.raises(melody.TableError):
        melody.load(tmp_path / 'none.sqlite')


def test_drum_cue_when_no_vocal(tmp_path):
    """歌の高さが取れない小節は、ドラムの種類の並び（打点ごとにキック・スネア・ハイハット）が同じ手本の場所の置き方で決める・
    手がかりの数が報告の元に出る・ドラムの形は曲の音圧によらない（強さの形は 4 つの中の割合）"""
    import melody_full as MF
    on = melody.Onsets({'kick': [{'beat': 0.0, 's': 1.0}, {'beat': 2.0, 's': 0.9}], 'snare': [{'beat': 1.0, 's': 0.8}, {'beat': 3.0, 's': 0.8}],
                        'hihat': [{'beat': b, 's': 0.5} for b in (0.0, 1.0, 2.0, 3.0)]})
    ds, acc = melody.drum_shape(on, [0.0, 1.0, 2.0, 3.0])
    assert ds == 'KSKS' and acc == (2, 2, 2, 2)
    p = tmp_path / 'full.sqlite'
    con = sqlite3.connect(p)
    con.executescript(MF.SHAPES)
    con.executemany("INSERT INTO info VALUES (?, ?)", [('version', json.dumps(melody.VERSION)), ('kind', '"shapes"'), ('songs', '3')])
    for a, b in ((A, B), (B, C), (C, A)):
        con.execute('INSERT INTO shapes (ioi, hands, mask, iv, bpm, a, b, n, omask, oiv, dseq, acc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                    (json.dumps([12, 12, 12]), json.dumps([1, 1, 1, 1]), None, None, 120.0, json.dumps(a), json.dumps(b), 1, None, None, 'KSKS', '[2,2,2,2]'))
    con.commit()
    con.close()
    blocks = [form.Block(0, 4, 0, 1, group='A', base='A', level=2, tension=0.5, vocal=False)]
    mu = {'bars': [0], 'lab': {'mel': [-1], 'acc': [0], 'drum': [0]}}
    hits = [SimpleNamespace(beat=float(b), hands=1) for b in range(4)]
    ons = {'kick': [{'beat': 0.0, 's': 1.0}, {'beat': 2.0, 's': 1.0}], 'snare': [{'beat': 1.0, 's': 0.9}, {'beat': 3.0, 's': 0.9}]}
    bgd = {0: (form.BAR_GID, {0: [], 1: []}, 'base')}
    g, rep, over, _ = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons)
    assert set(over) == {0} and rep['by_cue'] == {'d': 1} and rep['inter_used'] == 1
    old = melody.CUES
    try:
        melody.CUES = ('v',)
        _, rep_v, over_v, _ = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons)
    finally:
        melody.CUES = old
    assert not over_v


def test_shapes_table_and_shift(tmp_path):
    """手本の全部の所の表（曲・位置を持たない shapes の形）: 置き方から直に作ったテーマが箱に入る・珍しさの段を見ない・
    頭の 4 打点で箱ができなければ 1 打点ずらす（頭の打点は型の外＝rep['skip']）・表に曲や位置の列が無い"""
    import melody_full as MF
    p = tmp_path / 'full.sqlite'
    con = sqlite3.connect(p)
    con.executescript(MF.SHAPES)
    con.executemany("INSERT INTO info VALUES (?, ?)", [('version', json.dumps(melody.VERSION)), ('kind', '"shapes"'), ('songs', '3')])
    up = [12, 12, 12]   # 打点の間（1/12 拍）・UP の高さの差は 2・2・3
    for k, (a, b) in enumerate(((A, B), (B, C), (C, A))):
        con.execute('INSERT INTO shapes (ioi, hands, mask, iv, bpm, a, b, n) VALUES (?,?,?,?,?,?,?,?)',
                    (json.dumps(up), json.dumps([1, 1, 1, 1]), json.dumps([True] * 4), json.dumps([2, 2, 3]), 120.0, json.dumps(a), json.dumps(b), 1))
    con.commit()
    cols = [r[1] for r in con.execute('PRAGMA table_info(shapes)')]
    con.close()
    assert not {'song', 'w0', 'diff_id', 'hash', 'key'} & set(cols)
    t = melody.load(p)
    assert t['full'] and t['n_songs'] == 3 and len(t['themes']) == 3
    # 小節の頭に 1 つ余分な打点（拍 0）・続く 4 つ（拍 0.5〜3.5…）が UP の運び＝1 打点ずらすと合う
    blocks = [form.Block(0, 8, 0, 2, group='A', base='A', level=2, tension=0.5, vocal=True)]
    mu = {'bars': [0, 4], 'lab': {'mel': [0, 1], 'acc': [0, 1], 'drum': [0, 0]}}
    vocal = _voc([(0.0, 50, 0.25, 1), (0.5, 60, .5, 1), (1.5, 62, .5, 1), (2.5, 64, .5, 1), (3.5, 67, .4, 1)])
    hits = [SimpleNamespace(beat=b, hands=1) for b in (0.0, 0.5, 1.5, 2.5, 3.5)]
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(2)}
    g, rep, over, rar = melody.apply(bgd, blocks, mu, vocal, hits, _lib(A), 0, 5, p, bpm=120)
    assert set(over) == {0} and over[0].src == 'place' and rar[over[0].key()] == '手本の置き方'
    assert rep['skip'] == {0.0} and rep['shift_bars'] == 1
    old = melody.BOX_SHIFT
    try:
        melody.BOX_SHIFT = 0
        g0, rep0, over0, _ = melody.apply(bgd, blocks, mu, vocal, hits, _lib(A), 0, 5, p, bpm=120)
    finally:
        melody.BOX_SHIFT = old
    assert not over0 and not rep0.get('skip')


def _shape_rows(n=30, seed=3):
    """手本の全部の所の表の行（同じリズムの鍵に、歌・その他の楽器・ドラムの手がかりと近さ・テンポ・数の違う置き方を混ぜる・別のリズムの行も）"""
    import random
    rng = random.Random(seed)
    cyc = [[[max(0, min(3, x + dx)), y, d] for x, y, d in c] for dx in (0, -1, 1) for c in (A, B, C)]
    rows = []
    for k in range(n):
        a, b = rng.choice(cyc), rng.choice(cyc)
        v = (json.dumps([True] * 4), json.dumps(rng.choice(([2, 2, 3], [2, 1, 3], [1, 2, 3], [-2, -2, -3])))) if k % 3 != 1 else (None, None)
        o = (json.dumps([True] * 4), json.dumps(rng.choice(([2, 2, 3], [2, 3, 3])))) if k % 3 != 0 else (None, None)
        ioi = [12, 12, 12] if k % 7 else [6, 6, 12]
        rows.append((json.dumps(ioi), json.dumps([1, 1, 1, 1]), *v, rng.choice((118.0, 120.0, 125.0, 200.0)), json.dumps(a), json.dumps(b),
                     rng.randrange(1, 4), *o, rng.choice(('KSKS', 'KKSS', None)), json.dumps([2, 2, 1, 2])))
    return rows


def _shapes(tmp_path, name, rows, index):
    """手本の全部の所の表（melody_full.SHAPES の形）を作る（index＝melody_full.reindex で索引と見出しを付ける）"""
    import melody_full as MF
    p = tmp_path / name
    con = sqlite3.connect(p)
    con.executescript(MF.SHAPES)
    con.executemany("INSERT INTO info VALUES (?, ?)", [('version', json.dumps(melody.VERSION)), ('kind', '"shapes"'), ('songs', '3'),
                                                       ('places', json.dumps(sum(r[7] for r in rows)))])
    con.executemany('INSERT INTO shapes (ioi, hands, mask, iv, bpm, a, b, n, omask, oiv, dseq, acc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', rows)
    con.commit()
    con.close()
    if index:
        MF.reindex(p, log=lambda *a: None, fresh=True)
    return p


def _norm(x):
    """比べるために集合を並べる・Theme は鍵に"""
    if isinstance(x, theme.Theme):
        return ('T', x.key(), x.maps, x.src)
    if isinstance(x, (set, frozenset)):
        return ('S', sorted(map(_norm, x), key=repr))
    if isinstance(x, dict):
        return ('D', [(k, _norm(v)) for k, v in sorted(x.items(), key=lambda kv: repr(kv[0]))])
    if isinstance(x, (list, tuple)):
        return (type(x).__name__, [_norm(v) for v in x])
    return x


def test_indexed_table_same_answer(tmp_path, capsys):
    """手本の全部の所の表の索引（2026-11-28）: 索引で小節ごとに要る行だけ引いても、全部を読んだ時と同じ箱・同じ型・同じ報告の元
    （歌・その他の楽器・ドラムの手がかり・近さが同じ物どうしのくじ・テンポの比の外・別のリズムの行）。索引の無い表は知らせを出して全部を読む"""
    rows = _shape_rows()
    p_ix = _shapes(tmp_path, 'ix.sqlite', rows, True)
    p_no = _shapes(tmp_path, 'no.sqlite', rows, False)
    blocks = [form.Block(0, 8, 0, 2, group='A', base='A', level=2, tension=0.5, vocal=True),
              form.Block(8, 16, 2, 4, group='B', base='B', level=2, tension=0.5, vocal=False)]
    mu = {'bars': [0, 4, 8, 12], 'lab': {'mel': [0, 1, -1, -1], 'acc': [0, 1, 2, 3], 'drum': [0, 0, 0, 0]}}
    vocal = _voc(UP, 0) + _voc(OFF, 4)
    other = _voc(UP, 4) + _voc(UP, 8)
    hits = [SimpleNamespace(beat=float(k), hands=1) for k in range(16)]
    ons = {'kick': [{'beat': float(b), 's': 1.0} for b in range(0, 16, 2)], 'snare': [{'beat': float(b), 's': 0.9} for b in range(1, 16, 2)]}
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(4)}
    try:
        t = melody.load(p_ix)
        assert t.get('lazy') is not None and t['notes'] == [] and t['places'] == sum(r[7] for r in rows) and t['n_songs'] == 3
        assert bool(t['idx']['o']) and bool(t['idx']['d'])
        got, used, cues = [], [], set()
        for path in (p_ix, p_no):
            res = []
            for seed in range(1, 9):
                g, rep, over, rar = melody.apply(bgd, blocks, mu, vocal, hits, _lib(A), 0, seed, path, bpm=120, other=other, ons=ons)
                res.append(_norm((g, rep, over, rar)))
                used.append(rep['used'])
                cues |= set(rep['by_cue'])
            got.append(res)
        assert got[0] == got[1]
        assert min(used) > 0 and cues == {'v', 'o', 'd'}   # 3 つの手がかりのどれでも箱で決めた
        sg = melody.box_sigs(vocal, hits, 0, 4, first=True)[0]
        for bpm in (None, 120, 150):
            boxes = []
            for path in (p_ix, p_no):
                t = melody.load(path)
                boxes.append([(d, th.key()) for d, th in melody.box(sg, bpm, t, t['themes'], tie=(1, 'x'))])
            assert boxes[0] == boxes[1] and boxes[0]
        lz = melody.load(p_ix)
        keys_lz = list(lz['themes'])
        fu = melody.load(p_no)
        assert keys_lz == list(fu['themes']) and len(keys_lz) == len(fu['themes'])
        assert fu.get('lazy') is None and any('索引が無い' in x for x in fu['notes']) and any('見出し' in x for x in fu['notes'])
        err = capsys.readouterr().err
        assert '--reindex' in err and 'no.sqlite' in err
        rep = melody.apply(bgd, blocks, mu, vocal, hits, _lib(A), 0, 1, p_no, bpm=120, other=other, ons=ons)[1]
        assert any('メロディの箱の表の知らせ' in x for x in melody.report_lines(rep, p_no))
        rep = melody.apply(bgd, blocks, mu, vocal, hits, _lib(A), 0, 1, p_ix, bpm=120, other=other, ons=ons)[1]
        assert not any('知らせ' in x for x in melody.report_lines(rep, p_ix))
    finally:
        melody.forget()


def test_table_header_check(tmp_path):
    """表の見出し（作り方の版・比べ方の定数）が今と合わない表は読まない（作り直しが要る）・--reindex も断る・鍵の字の形が違う表は索引を付けない"""
    import melody_full as MF
    rows = _shape_rows(9)
    p = _shapes(tmp_path, 'h.sqlite', rows, True)
    con = sqlite3.connect(p)
    info = dict(con.execute('SELECT k, v FROM info'))
    con.close()
    assert json.loads(info['full_ver']) == melody.FULL_VER and json.loads(info['index']) == melody.INDEX_VER
    head = json.loads(info['consts'])
    assert head['BOX_HITS'] == melody.BOX_HITS and head['FULL_MAX_MOVE'] == melody.FULL_MAX_MOVE and head['BPM_BAND'] == MF.BPM_BAND
    assert json.loads(info['cue_rows']) == {'v': sum(1 for r in rows if r[2]), 'o': sum(1 for r in rows if r[8]), 'd': sum(1 for r in rows if r[10])}
    assert not any(str(tmp_path) in v or 'h.sqlite' in v for v in info.values())   # 場所・名前は入れない

    def put(k, v):
        con = sqlite3.connect(p)
        con.execute('INSERT OR REPLACE INTO info VALUES (?, ?)', (k, json.dumps(v)))
        con.commit()
        con.close()
        melody.forget()
    try:
        put('consts', dict(head, BOX_HITS=5))
        with pytest.raises(melody.TableError, match='作り直す'):
            melody.load(p)
        with pytest.raises(SystemExit):
            MF.reindex(p, log=lambda *a: None)
        put('consts', head)
        put('full_ver', melody.FULL_VER + 1)
        with pytest.raises(melody.TableError, match='作り方の版'):
            melody.load(p)
        put('full_ver', melody.FULL_VER)
        assert melody.load(p).get('lazy') is not None
        melody.forget()
        q = _shapes(tmp_path, 'odd.sqlite', [(r[0].replace(' ', ''),) + r[1:] for r in rows], False)
        with pytest.raises(SystemExit, match='字の形'):
            MF.reindex(q, log=lambda *a: None)
        pl = _table(tmp_path, [('s1', 'hand', json.dumps(A), UP, BEAT_HITS, 120)])   # 型の範囲の場所の表（小さい・索引を使わない）は知らせを出さない
        assert melody.load(pl)['notes'] == [] and melody.table_notes(pl) == []
    finally:
        melody.forget()


def test_other_notes_cache(tmp_path, monkeypatch):
    """その他の楽器の高さの控え: 鍵に other.flac の更新時刻と大きさ（分け直したら作り直す）・前の鍵の控えは other.flac より後の物だけ使う・
    other.flac が無ければ控え（無ければ []）・一時ファイルを残さない"""
    import os
    from automap import audio
    calls = []
    monkeypatch.setattr(audio, 'vocal_notes', lambda src, **k: calls.append(src) or [{'t0': 1.0, 't1': 2.0, 'midi': 60.0, 's': 0.9}])
    sd = tmp_path / 'stems'
    sd.mkdir()
    flac = sd / 'other.flac'
    flac.write_bytes(b'x' * 10)
    cp = sd / 'other_notes.json'
    a = melody.other_notes(sd, 120.0, 0, cp)
    assert len(calls) == 1 and a and json.loads(cp.read_text(encoding='utf-8'))['key']['src'] == [flac.stat().st_mtime_ns, 10]
    assert melody.other_notes(sd, 120.0, 0, cp) == a and len(calls) == 1   # 控えのまま
    flac.write_bytes(b'y' * 12)   # 分け直した
    assert melody.other_notes(sd, 120.0, 0, cp) == a and len(calls) == 2
    old = {'key': {'ver': melody.OTHER_VER, 'bpm': 120.0, 'lead_ms': 0}, 'notes': [{'beat': 9.0, 'midi': 50.0, 'length': 1.0, 's': 1.0}]}
    cp.write_text(json.dumps(old), encoding='utf-8')
    st = flac.stat()
    os.utime(cp, ns=(st.st_mtime_ns + 10 ** 9, st.st_mtime_ns + 10 ** 9))   # 分けた音より後に書いた前の鍵の控え
    assert melody.other_notes(sd, 120.0, 0, cp) == old['notes'] and len(calls) == 2
    assert json.loads(cp.read_text(encoding='utf-8'))['key']['src'] == [st.st_mtime_ns, 12]   # 今の鍵で書き直した
    cp.write_text(json.dumps(old), encoding='utf-8')
    os.utime(cp, ns=(st.st_mtime_ns - 10 ** 9, st.st_mtime_ns - 10 ** 9))   # 分けた音より前の控え
    assert melody.other_notes(sd, 120.0, 0, cp) == a and len(calls) == 3
    flac.unlink()
    assert melody.other_notes(sd, 120.0, 0, cp) == a and len(calls) == 3   # 分けた音が無ければ控え
    assert melody.other_notes(sd, 120.0, 0, sd / 'none.json') == []
    assert melody.other_notes(sd, 121.0, 0, cp) == []
    assert not list(sd.glob('*.tmp'))


def _song():
    """2 まとまり（同じ記号 A）× 2 小節・歌あり。小節 0・1 は違う歌の記号、2・3 は 0・1 と同じ（同じ音楽）"""
    blocks = [form.Block(0, 8, 0, 2, group='A', base='A', level=2, tension=0.5, vocal=True),
              form.Block(8, 16, 2, 4, group='A', base='A', level=2, tension=0.5, vocal=True)]
    mu = {'bars': [0, 4, 8, 12], 'lab': {'mel': [0, 1, 0, 1], 'acc': [0, 1, 0, 1], 'drum': [0, 0, 0, 0]}}
    vocal = _voc(UP, 0) + _voc(UP, 8) + _voc(OFF, 4) + _voc(OFF, 12)
    hits = [SimpleNamespace(beat=float(k), hands=1) for k in range(16)]
    return blocks, mu, vocal, hits


def _lib(*cycs):
    return {'hands': [{'cycle': c, 'maps': 5, 'rarity': '定番', 'freq': '定番'} for c in cycs], 'pairs': [], 'songs': 100}


def test_apply_same_music_same_type(tmp_path):
    """同じ音楽の小節は同じ型・種で決まる・箱が小さい（高さの分からない）小節は元のテーマのまま・報告の行"""
    p = _table(tmp_path, [(f's{k}', 'hand', json.dumps(c), UP, BEAT_HITS, 120) for k, c in enumerate((A, B, C))])
    blocks, mu, vocal, hits = _song()
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(4)}
    lib = _lib(A, B, C)
    g1, rep, over, rar = melody.apply(bgd, blocks, mu, vocal, hits, lib, 4, 123, p, bpm=120)
    assert set(over) == {0, 2}
    assert over[0].key() == over[2].key()
    assert g1[1] == bgd[1] and g1[3] == bgd[3]
    assert g1[0][0] == form.BAR_GID and g1[0][2] == 'base'
    assert rep['used'] == 2 and rep['draws'] == 1 and rep['few_notes'] == 2
    g2, rep2, over2, _ = melody.apply(bgd, blocks, mu, vocal, hits, lib, 4, 123, p, bpm=120)
    assert {i: t.key() for i, t in over2.items()} == {i: t.key() for i, t in over.items()}
    lines = melody.report_lines(rep, p, sec=lambda b: b / 2)
    assert lines[0].startswith('- メロディの箱') and '2' in lines[0]
    bt = lottery.bar_themes(blocks, mu, {'A': [theme.Theme([(2, 0, 1)], [(2, 0, 1)], 1, 'sym')] * 6}, over)
    assert bt[0].key() == over[0].key() and bt[1].a == [(2, 0, 1)]


def test_slots_and_bar_themes_agree():
    """小節ごとのテーマの回し方（form.slots・ドラムの型で切り替える試し＝--drum-switch は 2026-11-28 に除いた）: 1 小節ごとに順に回し、
    同じまとまりの中の同じ音楽の小節は前と同じ番号。form.mix_guides と lottery.bar_themes（報告の数え）は同じ小節に同じテーマ"""
    b = form.Block(0, 24, 0, 6, group='A', base='A', level=2, tension=0.5, vocal=True)
    mu = {'bars': [0, 4, 8, 12, 16, 20], 'lab': {'mel': [0, 1, 0, 3, 4, 5], 'acc': [0, 1, 0, 3, 4, 5], 'drum': [0, 0, 0, 1, 1, 0]}}
    assert form.slots(b, mu, 6) == {0: 0, 1: 1, 2: 0, 3: 2, 4: 3, 5: 4}
    seq = {'A': [theme.Theme([(2, 0, 1), (k % 3 + 1, 1, 5)], [(2, 0, 1), (k % 3 + 1, 1, 5)], 3, 'sym') for k in range(6)]}
    g = form.mix_guides([b], mu, seq)
    bt = lottery.bar_themes([b], mu, seq)
    assert all(g[i][1][1] == theme.transform(bt[i], 'base')[0] for i in range(6))


def test_pick_extra_melody(monkeypatch, tmp_path):
    """新しい作り（2026-11-28）: 設定に何も書かなくても compose に --melody-box <同梱の場所>（melody.box_path）と --drum-map。設定の melody_box
    （場所）はその場所を渡す（ファイルが無くても渡す＝compose が止まる）・melody_box: false／drum_map: false は切る（比べ用・画面に出さない）。
    くじでも前の選び方でも足す。除いた試しの設定（melody_self・drum_switch・drum_rows）は見ない"""
    import library as app_library
    from automap import config, melody
    bundled = config.app_root() / 'data' / melody.BOX_FILE
    sets = ['--rep-sets', '--repick', '--swing']   # くり返しのセット（2026-11-30 から新しい作り）・打点の選び直し・ハネた曲の裏は 1/3 拍（2026-12-28）・箱の型どおりは渡さない（library.SETS_BOX_FOLLOW＝None・2026-11-30）
    monkeypatch.setattr(config, 'load', lambda *a, **k: {})
    assert app_library.melody_extra() == ['--melody-box', str(bundled), '--drum-map', *sets]
    p = tmp_path / 'mp.sqlite'
    p.write_bytes(b'')
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': str(p)})
    assert app_library.melody_extra() == ['--melody-box', str(p), '--drum-map', *sets]
    monkeypatch.setattr(app_library, 'pick_state', lambda: {'mode': 'lottery', 'wild': 0.1})
    assert app_library.pick_extra(None, {'library': None})[-(3 + len(sets)):] == ['--melody-box', str(p), '--drum-map', *sets]
    monkeypatch.setattr(app_library, 'pick_state', lambda: {'mode': 'fit', 'wild': 0.1})
    assert app_library.pick_extra(None, {'library': None}) == ['--melody-box', str(p), '--drum-map', *sets]
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': str(tmp_path / 'none.sqlite')})
    assert app_library.melody_extra()[:2] == ['--melody-box', str(tmp_path / 'none.sqlite')]
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': ''})
    assert app_library.melody_extra() == ['--melody-box', str(bundled), '--drum-map', *sets]
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'drum_map': False, 'rep_sets': False, 'repick': False, 'swing': False})
    assert app_library.melody_extra() == []
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'melody_self': True, 'drum_switch': True, 'drum_rows': True})
    assert app_library.melody_extra() == ['--drum-map', *sets]
    # くり返しのセットだけ切る・箱の型どおりを切る（0）・手で書いた倍（3＝前の既定）・ほかの倍・比べ用の寄せ方
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'rep_sets': False})
    assert app_library.melody_extra() == ['--drum-map', '--repick', '--swing']
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'swing': False})   # ハネた曲だけ切る
    assert app_library.melody_extra() == ['--drum-map', '--rep-sets', '--repick']
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'box_follow': 0})
    assert app_library.melody_extra() == ['--drum-map', *sets]
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'box_follow': 3})
    assert app_library.melody_extra() == ['--drum-map', *sets, '--box-follow', '3']
    monkeypatch.setattr(config, 'load', lambda *a, **k: {'melody_box': False, 'box_follow': 2, 'rep_sets_anchor': True})
    assert app_library.melody_extra() == ['--drum-map', *sets, '--rep-sets-anchor', '--box-follow', '2']


def test_box_problem_stops_with_clear_words(tmp_path):
    """手本の箱の表をアプリの作り直しに使えない訳（melody.box_problem・compose はこの字で止まる）: 無い・壊れた・形の版・表の種類・
    作り方の版（FULL_VER）・配置の段で絞れない。使える表は None"""
    assert '手本の箱の表が無い' in melody.box_problem(tmp_path / 'none.sqlite')
    bad = tmp_path / 'bad.sqlite'
    bad.write_bytes(b'not a database' * 10)
    assert '読めない' in melody.box_problem(bad)
    good = _lv_table(tmp_path, 'good.sqlite', _lv_rows(40))
    assert melody.box_problem(good) is None

    def with_info(name, **kv):
        q = tmp_path / name
        q.write_bytes(good.read_bytes())
        con = sqlite3.connect(q)
        for k, v in kv.items():
            con.execute('UPDATE info SET v = ? WHERE k = ?', (json.dumps(v), k))
        con.commit()
        con.close()
        return q
    assert '形の版が合わない' in melody.box_problem(with_info('v.sqlite', version=melody.VERSION + 1))
    assert '手本の全部の所の表でない' in melody.box_problem(with_info('k.sqlite', kind='places'))
    assert '作り方の版が合わない' in melody.box_problem(with_info('f.sqlite', full_ver=melody.FULL_VER + 1))
    assert '振りにくさの段を使えない' in melody.box_problem(with_info('l.sqlite', lv=melody.LV_VER + 1))


def test_draw_bar_skips_bars_with_directives(tmp_path):
    """同じ音楽の鍵は、打点を変える指示の区間（avoid）にかからない最初の小節の打点で箱を引く（全部にかかれば最初の小節）。
    最初の小節を休みにしても、離れた同じ鍵の小節の型は変わらない（2026-11-28）"""
    p = _table(tmp_path, [(f's{k}', 'hand', json.dumps(c), UP, BEAT_HITS, 120) for k, c in enumerate((A, B, C))])
    blocks, mu, vocal, hits = _song()
    assert melody.draw_bars(blocks, mu) == {('A', ('L', 0)): (0, 4), ('A', ('L', 1)): (4, 8)}
    assert melody.draw_bars(blocks, mu, avoid=[(0, 4)])[('A', ('L', 0))] == (8, 12)
    assert melody.draw_bars(blocks, mu, avoid=[(0, 4), (8, 12)])[('A', ('L', 0))] == (0, 4)   # 全部にかかれば最初の小節
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(4)}
    lib = _lib(A, B, C)
    _, _, over, _ = melody.apply(bgd, blocks, mu, vocal, hits, lib, 4, 123, p, bpm=120)
    rest = [h for h in hits if not 0 <= h.beat < 4]   # 最初の小節を休みに
    _, rep1, over1, _ = melody.apply(bgd, blocks, mu, vocal, rest, lib, 4, 123, p, bpm=120)
    assert 2 not in over1 and rep1['few_notes'] == 4   # 前の作り: 最初の小節の打点が無く、同じ鍵の小節も箱を使えない
    _, rep2, over2, _ = melody.apply(bgd, blocks, mu, vocal, rest, lib, 4, 123, p, bpm=120, avoid=[(0, 4)])
    assert over2[2].key() == over[2].key() and rep2['rows'][0][0] == 8
    assert set(rep2['bar']) == {0, 2} and rep2['bar'][2]['cue'] == 'v' and rep2['bar'][2]['skip'] == set()



def test_recount_counts_placed_bars(tmp_path):
    """recount は実際に箱の型で置いた小節（__main__ が流れの計算の打点から決める）で数え直す・報告の行に替わった小節の数"""
    p = _table(tmp_path, [(f's{k}', 'hand', json.dumps(c), UP, BEAT_HITS, 120) for k, c in enumerate((A, B, C))])
    blocks, mu, vocal, hits = _song()
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(4)}
    _, rep, _, _ = melody.apply(bgd, blocks, mu, vocal, hits, _lib(A, B, C), 4, 123, p, bpm=120)
    assert rep['used'] == 2 and rep['by_cue'] == {'v': 2} and set(rep['bar']) == {0, 2}
    assert '替わった' not in melody.report_lines(rep, p)[0]
    melody.recount(rep, {2: rep['bar'][2]})
    assert rep['used'] == 1 and rep['picked'] == 2 and rep['by_cue'] == {'v': 1}
    assert '替わった 1' in melody.report_lines(rep, p)[0]


def test_steps_draw_other_types_from_the_same_box(tmp_path):
    """別の案（step＝案 k）は同じ箱から案ごとに別の型を引く（同じ k なら同じ答え・箱が使えない小節は同じく使えない）"""
    cyc = [[[2, 0, 1], [3, 1, k % 8], [2, 0, 1], [3, 2, 0]] for k in range(8)]
    p = _table(tmp_path, [(f's{k}', 'hand', json.dumps(c), UP, BEAT_HITS, 120) for k, c in enumerate(cyc)])
    blocks, mu, vocal, hits = _song()
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(4)}
    lib = _lib(*cyc)
    got = {k: melody.apply(bgd, blocks, mu, vocal, hits, lib, 4, 123, p, bpm=120, step=k) for k in range(6)}
    assert all(set(g[2]) == {0, 2} for g in got.values())
    assert len({g[2][0].key() for g in got.values()}) > 1   # 案ごとに別の型
    again = melody.apply(bgd, blocks, mu, vocal, hits, lib, 4, 123, p, bpm=120, step=3)
    assert again[2][0].key() == got[3][2][0].key()


# ---- 振りにくさの段で箱を絞る（2026-11-28・melody.apply の tough・melody_full.place_level・docs/方針.md 6.45） ----

def _lv_rows(n=400, seed=5, keep=None):
    """配置の段（melody_full.place_level）・珍しさ（pn）つきの行（同じリズムとドラムの鍵・両手の 4 振りは右手の形の振り下ろし側から交互・
    4 振りとも両手同時）。keep＝段 → 入れる行の上限（足りない段を作る）"""
    import random
    import melody_full as MF
    rng = random.Random(seed)
    fw, bw = (1, 1, 1, 6, 7), (0, 0, 0, 4, 5)   # 右手の形の振り下ろし側・振り上げ側の向き（横はたまに）
    rows, seen, per = [], set(), {}

    def d_of(i):
        if rng.random() < 0.02:
            return 2 if i % 2 == 0 else 3
        return rng.choice(fw if i % 2 == 0 else bw)
    def one():
        x0 = rng.randrange(4)
        return [[max(0, min(3, x0 + rng.choice((0, 0, 0, 1, -1, 2)))), rng.randrange(2) if i % 2 == 0 else rng.choice((0, 1, 1, 2)), d_of(i)]
                for i in range(4)]
    while len(rows) < n:
        a = one()
        r = rng.random()
        b = one() if r < 0.15 else [list(s) for s in a]   # 多くは左右対称（両手同時でも段違い・斜めのずれ無し）
        if 0.15 <= r < 0.4:
            b[0][1] = 1 - b[0][1]   # 段違い
        ab = [a, b]
        k = json.dumps(ab)
        if k in seen:
            continue
        seen.add(k)
        lv = MF.place_level(ab[0], ab[1], [0, 1, 2, 3], [0, 1, 2, 3])
        if keep is not None and per.get(lv, 0) >= keep.get(lv, 10 ** 9):
            continue
        per[lv] = per.get(lv, 0) + 1
        rows.append((json.dumps([12, 12, 12]), json.dumps([1, 1, 1, 1]), None, None, 120.0, json.dumps(ab[0]), json.dumps(ab[1]),
                     rng.randrange(1, 4), None, None, 'KSKS', json.dumps([2, 2, 2, 2]), lv, rng.randrange(5)))
    return rows


def _lv_table(tmp_path, name, rows, lv=True):
    import melody_full as MF
    p = tmp_path / name
    con = sqlite3.connect(p)
    con.executescript(MF.SHAPES)
    info = [('version', json.dumps(melody.VERSION)), ('kind', '"shapes"'), ('songs', '3')] + ([('lv', json.dumps(melody.LV_VER))] if lv else [])
    con.executemany('INSERT INTO info VALUES (?, ?)', info)
    con.executemany('INSERT INTO shapes (ioi, hands, mask, iv, bpm, a, b, n, omask, oiv, dseq, acc, lv, pn) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
    con.commit()
    con.close()
    MF.reindex(p, log=lambda *a: None, fresh=True)
    return p


def _drum_song(nb=8):
    """歌の無い nb 小節（どれも違う記号）・打点は毎拍（4 拍ごとに両手）・キックとスネアの交互（ドラムの手がかり KSKS）"""
    blocks = [form.Block(0, 4 * nb, 0, nb, group='A', base='A', level=2, tension=0.5, vocal=False)]
    mu = {'bars': [4.0 * i for i in range(nb)], 'lab': {'mel': [-1] * nb, 'acc': list(range(nb)), 'drum': [0] * nb}}
    hits = [SimpleNamespace(beat=float(k), hands=2 if k % 4 == 0 else 1) for k in range(4 * nb)]
    ons = {'kick': [{'beat': float(b), 's': 1.0} for b in range(0, 4 * nb, 2)], 'snare': [{'beat': float(b), 's': 0.9} for b in range(1, 4 * nb, 2)]}
    bgd = {i: (form.BAR_GID + i, {0: [], 1: []}, 'base') for i in range(nb)}
    return blocks, mu, hits, ons, bgd


def test_place_level_and_pn():
    """配置の段（振りにくさの段の表の向き）: 横→+3・斜めのずれ／苦しい斜め 2 つ／90° 2 つ→+2・90° か苦しい斜め 1 つ→+1・3 マスの移動／
    振り上げが 2 つとも上の段→0・段違い→−1・どれも無い→−2。珍しさ pn＝置かれた回数 1・2・3〜4・5〜9・10〜"""
    import melody_full as MF
    t, no = [0, 1, 2, 3], [10, 11, 12, 13]   # 両手同時・同時なし
    plain = [[1, 0, 1], [1, 1, 0], [1, 0, 1], [1, 1, 0]]   # 縦の上下だけ
    assert MF.place_level(plain, plain, t, t) == -2
    assert MF.place_level(plain, [[1, 1, 1], [1, 0, 0], [1, 1, 1], [1, 0, 0]], t, t) == -1   # 段違い
    assert MF.place_level(plain, [[1, 1, 1], [1, 0, 0], [1, 1, 1], [1, 0, 0]], t, no) == -2   # 同時でなければ段違いでない
    assert MF.place_level([[0, 0, 1], [3, 0, 0], [1, 0, 1], [1, 1, 0]], plain, t, t) == 0     # 3 マスの移動
    assert MF.place_level([[1, 0, 1], [1, 2, 0], [1, 0, 1], [1, 2, 0]], plain, no, t) == 0    # 振り上げが 2 つとも上の段
    assert MF.place_level([[1, 0, 6], [1, 1, 4], [1, 0, 1], [1, 1, 0]], plain, no, t) == 1    # 90°（↙ → ↖）と苦しい斜め（↖）1 つ
    assert MF.place_level([[1, 0, 6], [1, 1, 4], [1, 0, 6], [1, 1, 4]], plain, no, t) == 2    # 90° 3 つ
    assert MF.place_level([[1, 0, 7], [1, 1, 4], [1, 0, 1], [1, 1, 0]], plain, no, t) == 2    # 苦しい斜め 2 つ
    assert MF.place_level(plain, [[1, 0, 6], [1, 1, 0], [1, 0, 1], [1, 1, 0]], t, t) == 2     # 両手同時の斜めのずれ（↓ と ↙ の左右反転）
    assert MF.place_level([[1, 0, 2], [1, 1, 0], [1, 0, 1], [1, 1, 0]], plain, no, t) == 3    # 横
    assert [MF.pn_of(n) for n in (1, 2, 3, 4, 5, 9, 10, 99)] == [0, 1, 2, 2, 3, 3, 4, 4]


def test_box_tough_filters_and_raises(tmp_path):
    """小節の段以下の配置だけ箱に入る・足りない段は 1 つずつ上げて探す（報告の元に段ごとの小節・上げた小節）・段の向き（上の段ほど難しい配置）・
    区間の差の小節だけ別に引く・表に段が無い・tough が無い時は絞らない（前と同じ答え）"""
    rows = _lv_rows()
    p = _lv_table(tmp_path, 'lv.sqlite', rows)
    lvmap = {theme.Theme([tuple(s) for s in json.loads(r[5])], [tuple(s) for s in json.loads(r[6])], 1, 'place').key(): r[12] for r in rows}
    blocks, mu, hits, ons, bgd = _drum_song()
    try:
        mean = {}
        for L in (-2, -1, 0, 1, 2, 3):
            got = []
            for seed in range(1, 13):
                g, rep, over, _ = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, seed, p, bpm=120, ons=ons,
                                               tough={h.beat: L for h in hits}, tough0=L)
                assert rep['tough'] == 'on' and set(over) == set(range(8))
                got += [lvmap[th.key()] for th in over.values()]
                assert all(x['lv'] == L and x['got'] == L for x in rep['bar'].values())
            assert max(got) <= L
            mean[L] = sum(got) / len(got)
        assert mean[-2] < mean[0] < mean[2] < mean[3]   # 段を上げるほど難しい配置
        # 区間の差: 前の 4 小節だけ段 −2（鍵は (鍵, 段)＝その小節だけ別に引く）
        tg = {h.beat: (-2 if h.beat < 16 else 0) for h in hits}
        g, rep, over, _ = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons, tough=tg, tough0=0)
        assert all(lvmap[over[i].key()] <= (-2 if i < 4 else 0) for i in over)
        base = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons, tough={h.beat: 0 for h in hits}, tough0=0)[2]
        assert all(over[i].key() == base[i].key() for i in range(4, 8))   # 段の変わらない小節は同じ型
        # 足りない段は上げて探す: 段 −2 の配置が MIN_BOX より少ない表
        few = _lv_table(tmp_path, 'few.sqlite', _lv_rows(keep={-2: melody.MIN_BOX - 1}))
        g, rep, over, _ = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, few, bpm=120, ons=ons, tough={h.beat: -2 for h in hits}, tough0=-2)
        assert set(over) == set(range(8)) and all(x['got'] == -1 for x in rep['bar'].values())
        melody.recount(rep, rep['bar'])
        assert rep['lv_bars'] == {-2: 8} and rep['lv_up'] == 8
        assert '段を上げて探した小節 8' in melody.report_lines(rep, few)[0]
        # 絞らない: tough 無し＝段の無い表と同じ答え・段の無い表に tough を渡すと「絞っていない」の知らせ
        nolv = _lv_table(tmp_path, 'nolv.sqlite', rows, lv=False)
        a0 = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons)
        a1 = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, nolv, bpm=120, ons=ons, tough={h.beat: -2 for h in hits}, tough0=-2)
        assert _norm(a0[2]) == _norm(a1[2]) and a0[1]['tough'] is None and a1[1]['tough'] == 'no_lv'
        assert '絞っていない' in melody.report_lines(a1[1], nolv)[0]
    finally:
        melody.forget()


def test_entry_weight_prefers_easy_entries_and_stays_local(tmp_path, monkeypatch):
    """小節のつなぎ目（BOX_ENTRY_K・既定は 1＝切）: 入れると入り（ENTRY_IDX の振り）が縦の型を先に引く・前の小節を見ない＝1 つの小節の打点を
    変えても、ほかの小節の型は変わらない（指示を変えた所から後ろへ伝わらない）・切れば前と同じ答え"""
    rows = _lv_rows()
    p = _lv_table(tmp_path, 'en.sqlite', rows)
    blocks, mu, hits, ons, bgd = _drum_song()
    nv = lambda th: sum(1 for c in (th.a, th.b) for j in melody.ENTRY_IDX if c[j][2] not in (0, 1))
    run = lambda hs, seed: melody.apply(bgd, blocks, mu, [], hs, _lib(A), 0, seed, p, bpm=120, ons=ons)[2]
    try:
        assert melody.BOX_ENTRY_K == 1.0
        off = [nv(th) for seed in range(1, 9) for th in run(hits, seed).values()]
        monkeypatch.setattr(melody, 'BOX_ENTRY_K', 4.0)
        on = [nv(th) for seed in range(1, 9) for th in run(hits, seed).values()]
        assert sum(on) < sum(off)
        a = run(hits, 3)
        b = run([h for h in hits if h.beat != 2.0], 3)   # 小節 0 の打点を 1 つ抜く（その小節のリズムが変わる）
        assert all(a[i].key() == b[i].key() for i in range(1, 8))
    finally:
        melody.forget()


def test_cycle_level_is_place_level_without_simultaneous_swings():
    """振りの拍の分からない型の段（melody.cycle_level・展開の派生が基準の型を受け継ぐか決める）＝両手が同時に振らない時の place_level と同じ"""
    import melody_full as MF
    no = ([0, 1, 2, 3], [10, 11, 12, 13])
    rows = _lv_rows(120)
    for r in rows:
        a, b = json.loads(r[5]), json.loads(r[6])
        assert melody.cycle_level(a, b) == MF.place_level(a, b, *no)
    plain = [[1, 0, 1], [1, 1, 0], [1, 0, 1], [1, 1, 0]]
    assert melody.cycle_level(plain, plain) == -2
    assert melody.cycle_level([[1, 0, 2], [1, 1, 0]], plain) == 3


def test_box_reports_the_level_of_the_chosen_row_and_prefers_a_near_theme(tmp_path):
    """箱の型にした小節の報告の元に、選んだ行の配置の段（tlv＝基準の報告の小節の型の表へ・展開の派生が読む）。prefer（派生が基準の型を受け継が
    ない小節）があれば、箱の中でその型に一番近い型（無ければ前と同じ答え）"""
    rows = _lv_rows()
    p = _lv_table(tmp_path, 'lv.sqlite', rows)
    lvmap = {theme.Theme([tuple(s) for s in json.loads(r[5])], [tuple(s) for s in json.loads(r[6])], 1, 'place').key(): r[12] for r in rows}
    blocks, mu, hits, ons, bgd = _drum_song()
    try:
        g, rep, over, _ = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons, tough={h.beat: 1 for h in hits}, tough0=1)
        assert all(rep['bar'][i]['tlv'] == lvmap[th.key()] for i, th in over.items())
        x = theme.Theme([(1, 0, 1), (1, 1, 0), (1, 0, 1), (1, 1, 0)], [(1, 0, 1), (1, 1, 0), (1, 0, 1), (1, 1, 0)], 1, 'x')
        g2, rep2, over2, _ = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons, tough={h.beat: 1 for h in hits}, tough0=1,
                                          prefer={i: x for i in range(8)})
        assert set(over2) == set(over) and all(theme._similar(over2[i], x) >= theme._similar(over[i], x) for i in over)
        assert any(over2[i].key() != over[i].key() for i in over)
        same = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons, tough={h.beat: 1 for h in hits}, tough0=1, prefer={})
        assert _norm(same[2]) == _norm(over)   # 近づけたい型が無い小節は前と同じくじ
        bx = [(0.0, theme.Theme([(0, 0, 1)], [(0, 0, 1)], 1, 's')), (0.0, x), (0.0, theme.Theme([(1, 0, 1)], [(1, 0, 1)], 1, 's'))]
        assert melody._prefer(bx, 0, {5: x}, 5) == 1 and melody._prefer(bx, 2, None, 5) == 2 and melody._prefer(bx, 2, {4: x}, 5) == 2
    finally:
        melody.forget()


def test_old_table_version_reads_without_levels(tmp_path):
    """前の版（作り方の版 1・段の列が無い）の表は読めるが段で絞らない（知らせ）・知らない版は読まない"""
    rows = [r[:12] for r in _lv_rows(40)]
    p = _shapes(tmp_path, 'v1.sqlite', rows, True)
    con = sqlite3.connect(p)
    con.execute("INSERT OR REPLACE INTO info VALUES ('full_ver', '1')")
    con.commit()
    con.close()
    try:
        t = melody.load(p)
        assert not t['lv'] and any('段の列が無い前の版' in x for x in t['notes'])
        blocks, mu, hits, ons, bgd = _drum_song(2)
        rep = melody.apply(bgd, blocks, mu, [], hits, _lib(A), 0, 3, p, bpm=120, ons=ons, tough={h.beat: 0 for h in hits}, tough0=0)[1]
        assert rep['tough'] == 'no_lv'
    finally:
        melody.forget()


# ---- 表だけからつなげて戻せる長さを切る（2026-11-28・melody_full.py --max-chain・docs/方針.md 6.46） ----

def _song_rows_chain(n=120, seed=4):
    """作り物の 1 曲の続く場所の行（打点 1 つずつずれた本物の続き・置き方はほかと重ならない＝表だけで長く 1 つに決まってつながる）
    → [行の鍵]（melody_full の build と同じ形の鍵）"""
    import random
    rng = random.Random(seed)
    who = [rng.choice(('R', 'L', 'R', 'L', 'RL')) for _ in range(n + 8)]
    sw = {h: [[rng.randrange(4), rng.randrange(3), rng.randrange(8)] for _ in range(2 * n + 16)] for h in 'RL'}
    ia, pos = {'R': 0, 'L': 0}, []   # 打点ごとの、その時点の両手の次の振りの番号
    for w in who:
        pos.append(dict(ia))
        for h in w:
            ia[h] += 1
    ds = [rng.choice('KSH-') for _ in who]
    keys = []
    for k in range(n):
        hands = [2 if len(who[k + j]) == 2 else 1 for j in range(4)]
        a = sw['R'][pos[k]['R']:pos[k]['R'] + 4]
        b = sw['L'][pos[k]['L']:pos[k]['L'] + 4]
        keys.append((json.dumps([12, 12, 12]), json.dumps(hands), None, None, 120.0, json.dumps(a), json.dumps(b), None, None,
                     ''.join(ds[k:k + 4]), json.dumps([2, 2, 2, 2])))
    return keys


def test_cut_chains_breaks_long_runs_without_overlap(tmp_path):
    """1 曲の長い本物の続きは表だけで長く 1 つに決まってつながる → --max-chain N で、どの行から前後へたどっても N つなぎまで・
    抜いた所の前後の残した行は打点 4 つ離れる（重ならない）・残した行の数（n）と珍しさ（pn＝切る前の回数）は変えない・切らなければ前と同じ表"""
    import melody_full as MF
    keys = _song_rows_chain()
    agg = {k: 1 for k in keys}
    agg[keys[10]] = 3   # 場所の多い行は抜きにくい
    assert MF.chain_stats(set(agg))['max'] >= 100
    log = []
    cut, info = MF.cut_chains(agg, 6, log=lambda *a: None, cut_log=log)
    left = set(agg) - cut
    assert MF.chain_stats(left)['max'] <= 6 and info['after']['max'] <= 6 and info['before']['max'] >= 100
    pos = {k: i for i, k in enumerate(keys)}
    assert log and all(y is None or pos[y] - pos[x] == MF.CUT_GAP + 1 for x, gone, y in log)
    assert keys[10] in left and len(cut) < len(keys) * 0.5
    lvs = {k: -2 for k in agg}
    placed = {}
    for k, n in agg.items():
        placed[(k[5], k[6])] = placed.get((k[5], k[6]), 0) + n
    p0, p1 = tmp_path / 'c0.sqlite', tmp_path / 'c6.sqlite'
    i0 = MF.write_shapes(agg, lvs, placed, p0, 1, log=lambda *a: None)
    i1 = MF.write_shapes(agg, lvs, placed, p1, 1, max_chain=6, log=lambda *a: None)
    assert i0['rows'] == len(agg) and i0['max_chain'] == 0 and 'chain' not in i0
    assert i1['rows'] == len(left) and i1['max_chain'] == 6 and i1['chain']['after']['max'] <= 6
    rd = {}
    for p in (p0, p1):
        con = sqlite3.connect(p)
        rd[p] = {(a, b): (n, pn) for a, b, n, pn in con.execute('SELECT a, b, n, pn FROM shapes ORDER BY id')}
        con.close()
    r0, r1 = rd[p0], rd[p1]
    assert all(r1[k] == r0[k] for k in r1) and r1[(keys[10][5], keys[10][6])][0] == 3
