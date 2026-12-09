# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""型の出た場所ごとの歌の音符の表（メロディの箱の元・試し・2026-11-27・automap/melody.py）を作る。

使い方: python -I tools/library_build/melody_places.py --manifest <manifest.json> --out <melody_places.sqlite> [--db <library.sqlite>]
- manifest＝過去の曲の一覧（曲ごとに key・stems_dir（onsets.json のあるフォルダ）・map_dir（譜面のフォルダ）・hash（型のデータベースの版）・
  bpm・ok）。リストか {songs|items: [...]} か {key: {...}}。ok が偽の曲・onsets.json の無い曲・型のデータベースに版の無い曲は飛ばす。
- 型のデータベース（library_db と同じ場所・読むだけ）から、その版の Standard の Expert／Expert+ のランクの難易度の型（片手の型・両手の組）の
  出た範囲（occurrences.spans・回ごとの片手の振りの間 gaps）を読み、4 拍の小節（拍 0 からの 4 拍ごと）に切る（範囲と半分以上重なる小節）。
- 人の譜面の拍と音源の秒の合わせ方は tools/library_music.py と同じ（拍 0＝音源の頭・_songTimeOffset のある譜面は使わない）。
  onsets.json の拍は作った時の BPM・無音追加（key の bpm・lead_ms）から秒に戻して譜面の BPM の拍にする。
- 小節の歌の音符（強さ 0.3 以上・melody.S_MIN）が melody.MIN_NOTES より少ない小節は入れない。同じ曲・型・小節は 1 つ。
- 書き終わってから置き換える（作っている間も前の表は読める）。manifest が増えたら全部作り直す（数秒）。
"""
import argparse
import json
import math
import os
import sqlite3
import sys
import time
import zlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))   # library_themes（--seen の型のそろえ方）
from automap import library_db as DB  # noqa: E402
from automap import melody as M  # noqa: E402

SCHEMA = """
CREATE TABLE info (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE songs (key TEXT PRIMARY KEY, hash TEXT, map_id INTEGER, bpm REAL, places INTEGER, why TEXT);
CREATE TABLE places (id INTEGER PRIMARY KEY, song TEXT, map_id INTEGER, diff_id INTEGER, difficulty TEXT, kind TEXT, pkey TEXT,
  w0 REAL, wlen REAL, gap REAL, notes TEXT, hits TEXT, bpm REAL, src TEXT, UNIQUE (song, kind, pkey, w0));
CREATE INDEX places_song ON places (song);
"""


def entries(man):
    """manifest の中身 → [{key, stems_dir, map_dir, hash, bpm, ok…}]"""
    if isinstance(man, dict):
        for k in ('songs', 'items', 'entries'):
            if isinstance(man.get(k), list):
                return man[k]
        return [dict(v, key=v.get('key', k)) for k, v in man.items() if isinstance(v, dict)]
    return list(man or [])


def _info_offset(map_dir):
    """譜面のフォルダの Info.dat の _songTimeOffset（読めなければ 0）"""
    if not map_dir:
        return 0.0
    for n in ('Info.dat', 'info.dat'):
        p = Path(map_dir) / n
        if p.exists():
            try:
                return float(json.loads(p.read_bytes().decode('utf-8-sig')).get('_songTimeOffset') or 0)
            except (OSError, ValueError):
                return 0.0
    return 0.0


def vocal_of(stems_dir, bpm_map):
    """onsets.json の歌の音符 → [{beat, midi, length, s}]（譜面の BPM の拍・拍 0＝音源の頭）。無ければ None"""
    p = Path(stems_dir) / 'onsets.json'
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding='utf-8'))
    key = d.get('key') or {}
    bpm_on, lead = float(key.get('bpm') or bpm_map), float(key.get('lead_ms') or 0)
    k = bpm_map / bpm_on
    out = []
    for v in (d.get('onsets') or {}).get('vocal') or []:
        t = v['beat'] * 60 / bpm_on - lead / 1000
        out.append({'beat': t * bpm_map / 60, 'midi': v.get('midi') or 0, 'length': (v.get('length') or 0) * k, 's': v.get('s') or 0})
    return out


def windows(s0, s1, gap):
    """型の出た範囲（最初の振りの拍・最後の振りの拍・片手の振りの間）→ 範囲と半分以上重なる 4 拍の小節の頭の拍"""
    e = s1 + max(gap or 0, 0)
    out = []
    for m in range(int(math.floor(s0 / M.BAR)), int(math.floor(max(e - 1e-6, s0) / M.BAR)) + 1):
        w0 = m * M.BAR
        if min(e, w0 + M.BAR) - max(s0, w0) >= M.BAR / 2 - 1e-6:
            out.append(w0)
    return out


def _swings(con, did):
    """難易度の両手の振り（swings の表）→ ({拍: 両手か（1・2）}（同じ拍の両手は 2）, {手: [(拍, (x, y, d))]})"""
    c, sw = Counter(), {}
    for hand, data in con.execute('SELECT hand, data FROM swings WHERE diff_id = ?', (did,)):
        sw[hand] = [(float(s[0]), (s[1], s[2], s[3])) for s in json.loads(zlib.decompress(data))]
        for b, _ in sw[hand]:
            c[round(b, 3)] += 1
    return c, sw


def _key(cyc):
    return json.dumps([[int(v) if float(v).is_integer() else v for v in s] for s in cyc], separators=(',', ':'))


def seen_types(sw, hand_keys):
    """くり返していない所でも、続く 4 振りが片手の型（hand_keys＝型のデータベースの片手の型の鍵）と同じ並びの所 →
    [(型の鍵, 最初の振りの拍, 最後の振りの拍, 振りの間)]（--seen・人がその場所でその型の動きを 1 周使った）"""
    import library_themes as LT
    out = []
    for hand, seq in sw.items():
        for k in range(len(seq) - 3):
            w = seq[k:k + 4]
            if any(s[2] == 8 for _, s in w):
                continue
            ps = [LT.parity(hand, s[2]) for _, s in w]
            if None in ps or any(ps[i] == ps[i + 1] for i in range(3)):
                continue
            cyc = LT.canon([LT.to_r(hand, s) for _, s in w])
            if not cyc:
                continue
            key = _key(cyc)
            if key in hand_keys:
                gs = sorted(w[i + 1][0] - w[i][0] for i in range(3))
                out.append((key, w[0][0], w[-1][0], gs[1]))
    return out


def song_places(con, e, ranks=('Expert', 'ExpertPlus'), seen=None):
    """1 曲 → (map_id, bpm, [場所の行], 飛ばした訳か None)。e に diff（例 ExpertPlus）があればその難易度だけ・ランクかは見ない
    （好きな作者の譜面＝手元の譜面・2026-11-27）。無ければ Expert／Expert+ のランクの難易度。seen＝片手の型の鍵の集まり（--seen）が
    あれば、くり返していない所で型と同じ並びの 4 振りの所も場所に（src 'seen'）"""
    h = (e.get('hash') or '').lower()
    row = con.execute('SELECT id, bpm FROM maps WHERE lower(hash) = ? ORDER BY ord LIMIT 1', (h,)).fetchone() if h else None
    if not row:
        return None, None, [], '型のデータベースに版が無い'
    mid, bpm = row
    bpm = float(bpm or e.get('bpm') or 0)
    if bpm <= 0:
        return mid, None, [], 'BPM が無い'
    md = e.get('map_dir') or (str(Path(e['song']).parent) if e.get('song') else None)   # 一覧に譜面のフォルダが無ければ音源の隣
    if abs(_info_offset(md)) > 1e-6:
        return mid, bpm, [], '_songTimeOffset がある'
    voc = vocal_of(e.get('stems_dir') or e.get('stems') or '', bpm)
    if voc is None:
        return mid, bpm, [], 'onsets.json が無い'
    ss = 'COALESCE(d.ss_ranked, 0)' if DB._has_col(con, 'diffs', 'ss_ranked') else '0'
    rk = f'AND (d.bl_ranked = 1 OR {ss} = 1)'
    if e.get('diff'):
        ranks, rk = (e['diff'],), ''
    q = (f"SELECT d.id, d.difficulty, p.kind, p.key, o.spans, o.gaps FROM diffs d JOIN occurrences o ON o.diff_id = d.id "
         f"JOIN patterns p ON p.id = o.pattern_id WHERE d.map_id = ? AND d.characteristic = 'Standard' AND d.difficulty IN ({','.join('?' * len(ranks))}) "
         f"{rk} AND d.err IS NULL AND p.kind IN ('hand', 'pair') ORDER BY d.id, o.first, p.id")
    out, hc, items = [], {}, []
    for did, rank, kind, pkey, spans, gaps in con.execute(q, (mid, *ranks)):
        if did not in hc:
            hc[did] = _swings(con, did)
        sp, gs = json.loads(spans or '[]'), json.loads(gaps or '[]')
        items += [(did, rank, kind, pkey, s0, s1, gs[k] if k < len(gs) else 0, 'run') for k, (s0, s1) in enumerate(sp)]
    if seen is not None:
        q2 = (f"SELECT d.id, d.difficulty FROM diffs d WHERE d.map_id = ? AND d.characteristic = 'Standard' "
              f"AND d.difficulty IN ({','.join('?' * len(ranks))}) {rk} AND d.err IS NULL ORDER BY d.id")
        for did, rank in con.execute(q2, (mid, *ranks)).fetchall():
            if did not in hc:
                hc[did] = _swings(con, did)
            items += [(did, rank, 'hand', key, s0, s1, g, 'seen') for key, s0, s1, g in seen_types(hc[did][1], seen)]
    for did, rank, kind, pkey, s0, s1, g, src in items:
        if True:
            for w0 in windows(s0, s1, g):
                ns = M.bar_notes(voc, w0, w0 + M.BAR)
                if len(ns) < M.MIN_NOTES:
                    continue
                notes = [[round(x, 4), round(m, 2), round(ln, 4), round(s, 3)] for x, m, ln, s in ns]
                hs = [[round(b - w0, 4), min(2, n)] for b, n in sorted(hc[did][0].items()) if w0 - 1e-6 <= b < w0 + M.BAR - 1e-6]
                out.append((mid, did, rank, kind, pkey, w0, M.BAR, g, json.dumps(notes, separators=(',', ':')),
                            json.dumps(hs, separators=(',', ':')), bpm, src))
    return mid, bpm, out, None


def build(manifest, out_path, db=None, log=print, playlist=None, sample=None, seed=1, seen=False):
    """manifest＝一覧のファイル（複数可・前の一覧の曲が勝つ＝同じ版（hash）・同じ key は 1 つ）・sample＝種 seed で N 曲に間引く（測り用）・
    seen＝くり返していない所で片手の型と同じ並びの 4 振りの所も場所に"""
    import random
    t0 = time.time()
    mans = [manifest] if isinstance(manifest, (str, Path)) else list(manifest)
    es, got_k = [], set()
    for mf in mans:
        for e in entries(json.loads(Path(mf).read_text(encoding='utf-8'))):
            if not (e.get('ok', True) and e.get('key')) or (playlist and playlist not in (e.get('playlists') or [e.get('playlist')])):
                continue
            k = (e.get('hash') or '').lower() or e['key']
            if k in got_k or e['key'] in got_k:
                continue
            got_k |= {k, e['key']}
            es.append(e)
    if sample and sample < len(es):
        pick = set(random.Random(seed).sample(range(len(es)), sample))
        es = [e for i, e in enumerate(es) if i in pick]
    src = DB.open_db(db)
    hand_keys = {k for (k,) in src.execute("SELECT key FROM patterns WHERE kind = 'hand'")} if seen else None
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + '.tmp')
    if tmp.exists():
        tmp.unlink()
    dst = sqlite3.connect(tmp)
    dst.executescript(SCHEMA)
    n_pl, n_ok, skipped = 0, 0, {}
    for e in es:
        try:
            mid, bpm, rows, why = song_places(src, e, seen=hand_keys)
        except (OSError, ValueError, KeyError) as ex:
            mid, bpm, rows, why = None, None, [], f'読めない（{ex}）'
        before = dst.total_changes
        dst.executemany('INSERT OR IGNORE INTO places (song, map_id, diff_id, difficulty, kind, pkey, w0, wlen, gap, notes, hits, bpm, src) '
                        'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        [(e['key'], *r) for r in rows])
        got = dst.total_changes - before
        dst.execute('INSERT OR REPLACE INTO songs VALUES (?,?,?,?,?,?)', (e['key'], e.get('hash'), mid, bpm, got, why))
        if why:
            skipped[why] = skipped.get(why, 0) + 1
        else:
            n_ok += 1
        n_pl += got
    info = {'version': M.VERSION, 'playlist': playlist, 'sample': sample, 'seen': bool(seen), 'built_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'manifest': [str(m) for m in mans], 'db': str(DB.db_path(db)),
            'library_built_at': DB.info_of(src).get('built_at'), 'songs': n_ok, 'places': n_pl, 'bar': M.BAR, 'min_notes': M.MIN_NOTES,
            'skipped': skipped}
    dst.executemany('INSERT INTO info VALUES (?,?)', [(k, json.dumps(v, ensure_ascii=False)) for k, v in info.items()])
    dst.commit()
    dst.close()
    src.close()
    os.replace(tmp, out_path)
    log(f'場所の表: 曲 {n_ok}（一覧 {len(es)}・飛ばした {skipped}）・場所 {n_pl} → {out_path}（{time.time() - t0:.1f} 秒）')
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--manifest', required=True, action='append', help='一覧（何度でも・前の一覧の曲が勝つ）')
    ap.add_argument('--out', required=True)
    ap.add_argument('--db', default=None, help='型のデータベース（無ければ library_db と同じ決まり）')
    ap.add_argument('--playlist', default=None, help='一覧のうちこのプレイリストの曲だけ（曲ごとの playlists・playlist）')
    ap.add_argument('--sample', type=int, default=None, help='曲を N 曲に間引く（測り用・--seed）')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--runs-only', action='store_true', help='場所を型のくり返された範囲だけに（既定は、くり返していない所でも続く 4 振りが '
                                                           '片手の型と同じ並びの所も入れる＝2026-11-27 の測りで場所 10 倍・6 曲の効く小節 25 → 39%%）')
    a = ap.parse_args()
    build(a.manifest, a.out, a.db, playlist=a.playlist, sample=a.sample, seed=a.seed, seen=not a.runs_only)


if __name__ == '__main__':
    main()
