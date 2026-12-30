# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""もう作ってある曲の拍の目盛り（BPM・無音追加・テンポの変化 tempoParts）を替える時の、拍の番号の付け直し（2026-12-28・app/tempogrid.py が使う）。

目盛りを替えると同じ所の拍の番号が変わるので、元の音源の**同じ秒**に合わせ直す（元の音源の秒＝拍の時刻 − 無音追加）:
- 区間の指示・量のライン・自動の休み・マーカー（`edge`）: 拍の頭に置いてあった物は一番近い拍の頭へ。小節の頭に置いてあった物は、2 拍以内に新しい
  小節の頭があればそこへ（1 つの BPM の目盛りは途中から音とずれている＝人が狙った小節の頭へ）。
- 結果のファイルの全部の難易度のクリップ・ノーツ・ボム・壁・アーク・チェーン・ライト（`project`）: 1/4 拍の目盛りに置いてあった物は一番近い 1/4 拍へ・
  1/3 拍に置いてあった物は 1/3 拍へ・ほかの半端な所は秒のまま。並びの前後は入れ替えない・2 つを同じ拍に重ねない（重なる時は秒のまま）。
  手で直したクリップ・「固定」・利用者のクリップも中身ごと動かす（消さない）。作ったままのクリップは、作ったままと見分けられるように id（中身の
  指紋）を付け直す。曲の終わりを詰めてある Music の区間は、終わりの秒を保つ。
軽い部品（numpy を読まない・アプリのサーバーが使う）。
"""
import copy
import math

from . import nlmf

GRIDS = {'quarter': (0.0, 0.25, 0.5, 0.75, 1.0), 'third': (0.0, 1 / 3, 0.5, 2 / 3, 1.0)}
ON = 2e-3          # 目盛りに乗っているとみる幅（拍）
BAR_REACH = 2.0    # 小節の頭へ寄せてよい距離（拍）
APART = 0.02       # 並びの隣どうしの最短（拍・これより近ければ重なったとみる）


def _near(x, grid):
    i = math.floor(x)
    return i + min(GRIDS[grid], key=lambda g: abs(x - i - g))


def _kind(b):
    """拍 b が乗っている目盛り: 'quarter'（1/4 拍・拍の頭も）・'third'（1/3 拍）・None（半端な所）"""
    if abs(b * 4 - round(b * 4)) < 4 * ON:
        return 'quarter'
    return 'third' if abs(b * 3 - round(b * 3)) < 3 * ON else None


class Mapper:
    """前の目盛り old（nlmf.TempoMap）と無音追加 lead0（秒）→ 新しい目盛り new・lead1。bars0・bars1＝前と新しい目盛りの小節の頭の拍（無ければ
    拍の頭だけを見る）・dur＝元の音源の長さ（秒）"""

    def __init__(self, old, lead0, new, lead1, bars0=(), bars1=(), dur=None):
        self.old, self.new, self.lead0, self.lead1 = old, new, lead0, lead1
        self.bars0, self.bars1 = [float(b) for b in bars0 or ()], [float(b) for b in bars1 or ()]
        self.dur = dur

    def raw(self, b):
        """同じ秒の新しい拍（寄せない）"""
        return self.new.beat(self.old.sec(b) - self.lead0 + self.lead1)

    def end(self, tempo, lead):
        """作ったクリップを敷く曲の終わりの拍（作り直しと同じ＝音源の長さ＋無音追加を 4 拍にそろえる）"""
        return math.ceil(tempo.beat(self.dur + lead) / 4) * 4

    def edge(self, b):
        """区間の端・マーカー・量のラインの点の新しい拍（0 より前にはしない）"""
        b = float(b)
        if b <= ON:
            return 0.0
        x = self.raw(b)
        if self.bars0 and self.bars1 and min(abs(b - q) for q in self.bars0) < ON:
            q = min(self.bars1, key=lambda q: abs(q - x))
            if abs(q - x) <= BAR_REACH:
                return q
        if abs(b - round(b)) < ON:
            return float(max(0, round(x)))
        return max(0.0, _near(x, 'quarter') if _kind(b) == 'quarter' else round(x, 3))

    def table(self, beats):
        """拍の集まり → {前の拍: 新しい拍}（並びの前後を保ち、重ねない）"""
        out, last = {}, None
        for b in sorted(set(beats)):
            x, k = self.raw(b), _kind(b)
            y = _near(x, k) if k else x
            if last is not None and y < last + APART:   # 前の物と重なる・追い越す＝秒のまま（それでも近ければ最短だけ空ける）
                y = max(x, last + APART)
            if abs(b) < 1e-9 and y < 0.5:   # 曲の頭（クリップの始まり）は動かさない
                y = 0.0
            out[b] = last = nlmf._r(y)
        return out


# ---- 作業ファイル ----

def work(w, m):
    """作業ファイル（意思入れ）の拍を新しい目盛りへ → (新しい写し, 潰れて 1 拍より短くなったので 1 拍に延ばした区間の数)"""
    w, short = copy.deepcopy(w), 0
    for r in w.get('ranges') or []:
        a, z = m.edge(r['b0']), m.edge(r['b1'])
        if z - a < 1:
            z, short = a + 1.0, short + 1
        r['b0'], r['b1'] = a, z
    for k in w.get('line') or []:
        k['b'] = m.edge(k['b'])
    ar = w.get('auto_rest')
    if isinstance(ar, dict) and ar.get('b') is not None:
        ar['b'] = m.edge(ar['b'])
    return w, short


# ---- 結果のファイル ----

_LIGHT = {'lights': (0,)}
_IDX = {**nlmf.BEAT_IDX, **_LIGHT}          # クリップの中身とフラットの、拍の項目の場所
_FLAT = {**{k: k for k in nlmf.FLAT_N}, 'lightEvents': 'lights'}


def _items(st):
    """難易度の中の、拍を持つ物 [(拍の足し, タプル, 種類)]（クリップの中身は頭の拍を足す）"""
    for s in st.get('sections') or []:
        b0 = float(s.get('beat') or 0)
        for key, arr in (s.get('content') or {}).items():
            if key in _IDX:
                yield from ((b0, a, key) for a in arr or [] if isinstance(a, list) and a and a[0] is not None)
    for flat, key in _FLAT.items():
        yield from ((0.0, a, key) for a in st.get(flat) or [] if isinstance(a, list) and a and a[0] is not None)


def _beats(st):
    out = set()
    for s in st.get('sections') or []:
        b0 = float(s.get('beat') or 0)
        out |= {b0, b0 + float(s.get('len') or 0)}
    for off, a, key in _items(st):
        for i in _IDX[key]:
            if i < len(a) and a[i] is not None:
                out.add(off + a[i])
        if key == 'walls' and len(a) > 3 and a[3] is not None:
            out.add(off + a[0] + a[3])
    return {round(b, 6) for b in out}


def _move(off0, off1, a, key, T):
    """タプル a の拍を付け直す（off0・off1＝前と新しいクリップの頭の拍）"""
    at = lambda b: T[round(b, 6)]  # noqa: E731
    if key == 'walls' and len(a) > 3 and a[3] is not None:   # 壁は終わりの秒も保つ
        a[3] = nlmf._r(at(off0 + a[0] + a[3]) - at(off0 + a[0]))
    for i in _IDX[key]:
        if i < len(a) and a[i] is not None:
            a[i] = nlmf._r(at(off0 + a[i]) - off1)


def difficulty(st, dkey, m, app=()):
    """1 つの難易度の拍を付け直す（その場で）。app＝作ったままのクリップの id（付け直した中身の指紋にする）"""
    T = m.table(_beats(st))
    at = lambda b: T[round(b, 6)]  # noqa: E731
    e0, e1 = (m.end(m.old, m.lead0), m.end(m.new, m.lead1)) if m.dur else (None, None)
    flat = [(a, _FLAT[f]) for f in _FLAT for a in st.get(f) or [] if isinstance(a, list) and a and a[0] is not None]
    for s in st.get('sections') or []:
        b0, z0 = float(s.get('beat') or 0), float(s.get('beat') or 0) + float(s.get('len') or 0)
        b1, z1 = at(b0), at(z0)
        for key, arr in (s.get('content') or {}).items():
            if key in _IDX:
                for a in arr or []:
                    if isinstance(a, list) and a and a[0] is not None:
                        _move(b0, b1, a, key, T)
        if e0 is not None and z0 >= e0 - 1e-6 and nlmf.is_app_clip(s):   # 曲の終わりまで敷いたクリップは、新しい終わりまで
            z1 = max(z1, float(e1))
        s['beat'], s['len'] = nlmf._r(b1), nlmf._r(z1 - b1)
        if s.get('id') in app:
            s['id'] = nlmf.clip_id(dkey, s)
    for a, key in flat:
        _move(0.0, 0.0, a, key, T)
    for v in (st.get('base') or {}).values():   # 読み書きしない v3 の項目（色のブースト等 [{b, …}]）
        for q in v if isinstance(v, list) else ():
            if isinstance(q, dict) and isinstance(q.get('b'), (int, float)):
                q['b'] = nlmf._r(m.raw(q['b']))


def project(proj, m, bpm, parts, analysis=None):
    """結果のファイルの中身 → 新しい目盛りの写し。bpm・parts＝新しい目盛り（[[拍, BPM]…]・一定なら空）・analysis＝新しい目盛りの曲の解析
    （analyze_song.regrid・無ければ今の物のまま＝NLM が解析し直しを勧める）"""
    from . import tail
    p = copy.deepcopy(proj)
    segs = _music(proj, m) if proj.get('musicSegs') else None
    trimmed = tail.is_trimmed(*segs) if segs else False
    for dkey, st in (p.get('difficulties') or {}).items():
        app = {s.get('id') for s in nlmf.note_clips(st) if nlmf.is_app_clip(s) and s['id'] == nlmf.clip_id(dkey, s)}
        difficulty(st, dkey, m, app)
    p['bpm'], p['tempoParts'] = bpm, [{'beat': b, 'bpm': v} for b, v in parts or []]
    p.setdefault('graph', {}).setdefault('song', {})['offset'] = -m.lead1 or 0
    if isinstance(p.get('info'), dict):
        p['info']['_beatsPerMinute'] = bpm
    for q in p.get('markers') or []:
        if isinstance(q, dict) and isinstance(q.get('beat'), (int, float)):
            q['beat'] = m.edge(q['beat'])
    if segs:   # 曲の終わりを詰めてある: 終わりの秒（元の音源の秒）を保つ。元の長さのままなら切っていない 1 本に
        end = tail.end_of(segs[0]) - m.lead0
        p['musicSegs'] = [{'beat': 0, 'off': 0, 'dur': tail.num(end + m.lead1)}] if trimmed else None
        p['musicBeat'] = 0
    v = p.get('view')
    if isinstance(v, dict) and isinstance(v.get('beat'), (int, float)):
        v['beat'] = nlmf._r(max(0.0, m.raw(v['beat'])))
    if analysis is not None:
        p['analysis'] = analysis
    return p


def _music(proj, m):
    from . import tail
    segs, off0 = tail.segs_of(proj, m.dur)
    return segs, off0, m.dur


def can(proj, dur):
    """目盛りを替えられる結果のファイルか（NLM で Music を並べ替え・ずらした曲は、拍と元の音源の秒の対応が 1 つでない＝扱わない）"""
    from . import tail
    st = tail.state(proj, dur)
    return bool(st and st['ok'])


def counts(proj):
    """替える前に伝える数: {base を含む難易度ごと: 作ったまま・手で直した・固定・利用者のクリップ・ノーツ}・ライトの数"""
    out, lights = {}, 0
    for dkey, st in (proj.get('difficulties') or {}).items():
        cls = nlmf.classify(proj, dkey)[0]
        n = {k: sum(1 for _, s in cls if s == k) for k in ('app', 'edited', 'fixed', 'user', 'legacy')}
        lights += len(st.get('lightEvents') or [])
        out[dkey] = dict(n, notes=len(st.get('notes') or []))
    return out, lights
