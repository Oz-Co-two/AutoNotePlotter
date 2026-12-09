# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""人の譜面のテンポの区分（手本の全部の所の表に BPM が途中で変わる譜面も入れる・2026-11-28 利用者「テンポが変わるやつも型として利用できる気がする」）。

譜面のファイルの「ノーツの拍が何の BPM の拍か」は形式で違う（Beat Saber・BeatLeader の読み込みと同じ・automap/rating.py の決まり）:
- v3（bpmEvents [{b, m}]）・v2 の _events の _type 100（_floatValue＝BPM）: ノーツの拍はその所の BPM の拍（区分ごとに秒へ）＝src 'local'。
  最初の区分（拍 0 から最初の変化まで）は Info.dat の BPM。
- v2 の _customData._BPMChanges／_bpmChanges・頭の _BPMChanges（エディタだけの物・ゲームと BeatLeader は読まない）: ノーツの拍は
  Info.dat の BPM の拍のまま（秒＝拍×60/BPM）。目盛りはエディタの区分＝src 'editor'（_time は Info.dat の BPM の拍）。
- 型の拍（grid）＝その所の BPM の拍（local はファイルの拍のまま・editor は区分ごとに直す）。秒 ↔ 型の拍は区分ごと。
区分の種類（kind）: 'const'＝秒の出し方が Info.dat の BPM と同じ・'grid'＝どの区分も Info.dat の BPM の簡単な比（倍・半分・3/2 等＝目盛り合わせ）・
'change'＝それ以外（本当に変わる）。標準ライブラリだけ（manifest を作る台本からも読む）。"""
import bisect
import json
from pathlib import Path

RATIOS = (2.0, 0.5, 4.0, 0.25, 1.5, 2 / 3, 3.0, 1 / 3, 4 / 3, 0.75)   # 目盛り合わせとみる Info.dat の BPM との比
RATIO_TOL = 0.005   # 比の許し（割合）
BPM_EPS = 1e-3      # 同じ BPM とみる差


def load_json(p):
    return json.loads(Path(p).read_bytes().decode('utf-8-sig'))


def events_of(d):
    """難易度のファイルの中身 → (src, [(拍, BPM)])。src は 'local'（v3・v2 の type 100）・'editor'（v2 のエディタの区分）・'none'"""
    if 'colorNotes' in d or 'version' in d:
        ev = [(float(e.get('b', 0) or 0), float(e['m'])) for e in d.get('bpmEvents') or [] if e.get('m')]
        return ('local' if ev else 'none'), ev
    ev = [(float(e.get('_time', 0) or 0), float(e['_floatValue'])) for e in d.get('_events') or []
          if e.get('_type') == 100 and e.get('_floatValue')]
    if ev:
        return 'local', ev
    cd = d.get('_customData') or {}
    for src in (d.get('_BPMChanges'), cd.get('_BPMChanges'), cd.get('_bpmChanges')):
        if src:
            ev = [(float(e.get('_time', 0) or 0), float(e.get('_BPM') or e.get('_bpm') or e.get('m') or 0)) for e in src]
            ev = [(b, m) for b, m in ev if m > 0]
            if ev:
                return 'editor', ev
    return 'none', []


def make(base, src, ev, editor_time='global'):
    """Info.dat の BPM・src・[(拍, BPM)] → {'src', 'kind', 'base', 'segs': [[ファイルの拍, 型の拍, 秒, BPM], …]}。
    editor_time（src 'editor' の時だけ）: 区分の _time が 'global'＝Info.dat の BPM の拍（ノーツと同じ）・'local'＝エディタの目盛りの拍
    （エディタで違う＝譜面ごとにノーツが目盛りに乗る方を選ぶ・pick_editor）"""
    base = float(base)
    ev = sorted((b, m) for b, m in ev if m > 0)
    segs = [[0.0, 0.0, 0.0, base]]
    loc = src == 'editor' and editor_time == 'local'
    for b, m in ev:
        last = segs[-1]
        if b <= last[1 if loc else 0] + 1e-9:   # 同じ拍（拍 0 を含む）の変化はその区分の BPM を置き換える
            last[3] = m
            continue
        if abs(m - last[3]) < BPM_EPS:
            continue
        if loc:   # _time＝エディタの目盛りの拍・ファイルの拍＝Info.dat の BPM の拍
            sec = last[2] + (b - last[1]) * 60.0 / last[3]
            gb, b = b, sec * base / 60.0
        elif src == 'editor':   # _time もファイルの拍（Info.dat の BPM の拍）
            sec = b * 60.0 / base
            gb = last[1] + (b - last[0]) * last[3] / base
        else:
            sec = last[2] + (b - last[0]) * 60.0 / last[3]
            gb = b
        segs.append([b, gb, sec, m])
    merged = [segs[0]]
    for s in segs[1:]:   # 置き換えで同じ BPM が続いた所をまとめる
        if abs(s[3] - merged[-1][3]) < BPM_EPS:
            continue
        merged.append(s)
    segs = merged
    if len(segs) == 1 and abs(segs[0][3] - base) < BPM_EPS:
        kind = 'const'
    elif all(abs(s[3] - base) < BPM_EPS or any(abs(s[3] / base / r - 1) < RATIO_TOL for r in RATIOS) for s in segs):
        kind = 'grid'
    else:
        kind = 'change'
    out = {'src': src if kind != 'const' else 'none', 'kind': kind, 'base': base,
           'segs': [[round(x, 6) for x in s] for s in segs]}
    if src == 'editor' and kind != 'const':
        out['editor_time'] = editor_time
    return out


def on_grid(beats, tol=0.02):
    """拍が 1/4 拍か 1/3 拍の目盛り（±tol 拍）に乗る割合（無ければ None）"""
    if not beats:
        return None
    ok = 0
    for b in beats:
        f = b - (b // 1)
        if min(abs(f * 4 - round(f * 4)) / 4, abs(f * 3 - round(f * 3)) / 3) <= tol:
            ok += 1
    return ok / len(beats)


def gap_grid(beats, tol=0.01, span=4.0):
    """続く打点の間（span 拍まで）が 1/24 拍の倍数（1/4・1/3・1/8・1/6 拍の目盛り・±tol 拍）になる割合（無ければ None）。
    拍の頭の位置によらない（譜面全体が目盛りから一定にずれている譜面も多い＝目盛りに乗る割合では測れない）"""
    bs = sorted({round(b, 4) for b in beats})
    gs = [b - a for a, b in zip(bs, bs[1:]) if b - a <= span]
    if not gs:
        return None
    return sum(1 for g in gs if abs(g * 24 - round(g * 24)) / 24 <= tol) / len(gs)


def pick_editor(base, ev, file_beats):
    """エディタの区分（ゲームは読まない＝秒は Info.dat の BPM のまま）の目盛りの読み方を、続く打点の間が目盛りに一番乗る物に:
    区分を見ない（ファイルの拍のまま＝const）・_time がファイルの拍（global）・_time がエディタの目盛りの拍（local）。同じくらい（差 0.02 以内）なら
    この順に先の物（エディタで _time の意味が違い、区分がノーツと合っていない譜面もある）→ (make の形, 乗る割合)"""
    cands = [make(base, 'none', [])] + [make(base, 'editor', ev, et) for et in ('global', 'local')]
    best, best_r = None, -1.0
    for t in cands:
        tm = Tempo(t)
        r = gap_grid([tm.file_to_grid(f) for f in file_beats]) or 0.0
        if r > best_r + 0.02:
            best, best_r = t, r
    return best, best_r


def read(map_dir, filename, base):
    """譜面のフォルダ・難易度のファイル名・Info.dat の BPM → make の形"""
    p = Path(map_dir) / filename
    if not p.exists():
        for q in Path(map_dir).iterdir():
            if q.name.lower() == filename.lower():
                p = q
                break
    src, ev = events_of(load_json(p))
    return make(base, src, ev)


class Tempo:
    """make の形 → 拍と秒の変換（ファイルの拍 → 型の拍・秒 ↔ 型の拍・その所の BPM・区分の境目）"""

    def __init__(self, t):
        self.t = t
        self.base = float(t['base'])
        self.editor = t.get('src') == 'editor'
        self.segs = [tuple(float(x) for x in s) for s in t['segs']]
        self._fb = [s[0] for s in self.segs]
        self._gb = [s[1] for s in self.segs]
        self._sec = [s[2] for s in self.segs]
        self.bounds = self._gb[1:]

    @staticmethod
    def _i(xs, v):
        return max(0, bisect.bisect_right(xs, v + 1e-9) - 1)

    def file_to_grid(self, f):
        fb, gb, _, bpm = self.segs[self._i(self._fb, f)]
        return gb + (f - fb) * (bpm / self.base if self.editor else 1.0)

    def sec_to_grid(self, t):
        _, gb, sec, bpm = self.segs[self._i(self._sec, t)]
        return gb + (t - sec) * bpm / 60.0

    def grid_to_sec(self, g):
        _, gb, sec, bpm = self.segs[self._i(self._gb, g)]
        return sec + (g - gb) * 60.0 / bpm

    def file_to_sec(self, f):
        if self.editor:
            return f * 60.0 / self.base
        return self.grid_to_sec(self.file_to_grid(f))

    def seg(self, g):
        return self._i(self._gb, g)

    def bpm_at(self, g):
        return self.segs[self.seg(g)][3]

    def crosses(self, g0, g1):
        """型の拍 g0 から g1 までの間（g0 は含まない・g1 は含む）に区分の境目があるか"""
        return any(g0 + 1e-6 < b <= g1 + 1e-6 for b in self.bounds)
