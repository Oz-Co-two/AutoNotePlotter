# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""打点の選び直し（compose --repick・アプリの作り直しは必ず付ける・2026-12-28・docs/開発メモ/音と曲の解析.md「打点の選び直し」）。

自動で選んだ打点（rhythm.choose_hits とリズムの型）を、分けた音の打点の強さ（根拠）で選び直す。利用者が遊んで・聞いて良いと言った試しの決まり:
- 歌の音符を子音の立ち上がりで直してから選ぶ（voice_fix）: 伸ばしの揺れで切れた音符をまとめ、遅れた頭を寄せ、抜けた言葉を足す。
- 拍の頭は、元からある所と、ドラムがほかの音と一緒に強く鳴る所に打つ。裏は歌かドラムのはっきりした所だけ（pick）。
- くり返しの回どうしでそろえ（agree・even・agree_hands）、詰まった裏と曲が終わった後の音を外す（thin）。
- 量: 根拠の境（K）を動かして、選び直す前の打点の数（量の目安があればそれに合わせた数）に合わせる（fit）＝根拠の強い順に足し引きする。
- 同じ手は曲の速さ・振りにくさの段で決まる間より近づけない（hand_gap・generate）。
**利用者の指示で打点を決めた区間（lock）は触らない**: 元の選び方で作った打点のまま指示を効かせる。
ハネた曲（swing.judge・--swing）は裏の目盛りが 1/3・2/3 拍。この部品の口の拍はどれも名前の拍（swing.py・ハネていない曲は本当の拍と同じ）で、
中で本当の拍に直して選ぶ。--repick も --swing も無ければ、この部品は通らない（前と 1 ビットも同じ）。
"""
import copy
import dataclasses
import json
import re
from pathlib import Path

import numpy as np

from . import audio, nlmf, swing

VER = 1                # 控え（repick.json）の版。打点の強さ・歌の音符の直しの決まりを変えたら上げる
CACHE = 'repick.json'
EPS = 1e-6

# ---------------------------------------------------------------- 打点の強さ（根拠）

NFFT, NMEL = 2048, 128
LATE_MS = 30.0        # 打点の強さの山は耳の拍より遅く出る（曲の解析の song_analysis/tempo.py の LEAD_BIAS_MS と同じ）
STRONG_PCT = 60       # 値 1 の境: 打点の強さの山のこのパーセンタイル
PEAK_MIN = 0.7        # 控える山の値の下限


def _mel_bank():
    """メルの帯の重み [(始まりの周波数の番号, 重みの並び)]（Slaney の式・0〜SR/2 を NMEL 個・面積をそろえる）"""
    lin, log = 200 / 3, np.log(6.4) / 27
    knee = 1000 / lin
    mel = lambda f: knee + np.log(f / 1000) / log if f >= 1000 else f / lin  # noqa: E731
    m = np.linspace(0, mel(audio.SR / 2), NMEL + 2)
    hz = np.where(m >= knee, 1000 * np.exp(log * (m - knee)), lin * m)
    f = np.fft.rfftfreq(NFFT, 1 / audio.SR)
    out = []
    for a, c, b in zip(hz, hz[1:], hz[2:]):
        w = np.maximum(0, np.minimum((f - a) / (c - a), (b - f) / (b - c))) * (2 / (b - a))
        i = np.nonzero(w)[0]
        out.append((int(i[0]), w[i[0]:i[-1] + 1]) if len(i) else (0, np.zeros(1)))
    return out


def strength(y):
    """音 → 打点の強さ（コマごと・HOP＝audio.HOP）: メルの帯の dB の増え方の平均。行列の掛け算（@）は使わない＝スレッドの数で答えが変わらない"""
    pad = np.concatenate([np.zeros(NFFT // 2, np.float32), y, np.zeros(NFFT // 2, np.float32)])
    win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(NFFT) / NFFT)).astype(np.float32)
    fr = np.lib.stride_tricks.sliding_window_view(pad, NFFT)[::audio.HOP]
    bank = _mel_bank()
    S = np.zeros((len(fr), NMEL))
    for a in range(0, len(fr), 2048):
        P = np.abs(np.fft.rfft(fr[a:a + 2048] * win, axis=1)) ** 2
        for k, (lo, w) in enumerate(bank):
            S[a:a + 2048, k] = (P[:, lo:lo + len(w)] * w).sum(axis=1)
    db = 10 * np.log10(np.maximum(1e-10, S))
    db = np.maximum(db, db.max() - 80)
    d = np.maximum(0, db[1:] - db[:-1]).mean(axis=1)
    e = np.concatenate([np.zeros(1 + NFFT // (2 * audio.HOP)), d])[:len(fr)]
    k = max(3, int(audio.FPS)) | 1   # 前後 1 秒の平均より上だけ・強い方から 5% の値で割る
    e = np.maximum(e - np.convolve(e, np.ones(k) / k, mode='same'), 0)
    return e / max(float(np.percentile(e[e > 0], 95)) if (e > 0).any() else 1.0, 1e-9)


def stem_peaks(path):
    """分けた音 → 打点 [[秒, 値]]（値 1＝その音の強い打点の境）"""
    e = strength(audio.load_mono(path))
    i = np.nonzero((e[1:-1] > e[:-2]) & (e[1:-1] >= e[2:]) & (e[1:-1] > 0))[0] + 1
    if not len(i):
        return []
    th = max(float(np.percentile(e[i], STRONG_PCT)), 1e-9)
    return [[round(k / audio.FPS - LATE_MS / 1000, 4), round(float(e[k]) / th, 3)] for k in i if e[k] >= PEAK_MIN * th]


# ---------------------------------------------------------------- 歌の音符

LEAD, LATE, GAP = 0.16, 0.03, 0.25   # 立ち上がりは音符の頭の 160ms 前〜30ms 後・前の声と 250ms 以上空いた静かな歌い出しは残す


def voice_fix(notes, peaks, beat, loud=None):
    """歌の音符 notes（audio.vocal_notes の形）を子音の立ち上がり peaks [(秒, 強さ)]（強さ 1＝歌の立ち上がりの 95 番目の値）で直す: 拍の途中で
    立ち上がりの無い音符は前の声の続き（伸ばしの揺れ・しゃくり上げ）＝まとめる・頭が遅れた物は立ち上がりへ寄せる・音符になっていない強い
    立ち上がりは足す。cont・dip の印は変えない（変えると後の間引きが効かず裏が 5 割増えた）。
    beat＝音の秒 → 拍・loud(秒)＝そのすぐ後に声が聞こえるか（無ければ足さない） → (直した音符, {'merged', 'moved', 'added'} の数)"""
    n_mg = n_mv = n_add = 0
    own = {}   # 音符の番号 → その立ち上がり
    for t, _ in peaks:
        c = [(abs(x['t0'] - t), i) for i, x in enumerate(notes) if -LATE <= x['t0'] - t <= LEAD]
        if c:
            i = min(c)[1]
            if i not in own or abs(notes[i]['t0'] - own[i]) > abs(notes[i]['t0'] - t):
                own[i] = t
    out = []
    for i, x in enumerate(notes):
        x = dict(x)
        if i in own:
            if x['t0'] - own[i] > 0.06:
                x['t0'] = own[i] + 0.03
                n_mv += 1
            out.append(x)
        elif out and x['t0'] - out[-1]['t1'] < GAP and 0.15 < beat(x['t0']) % 1 < 0.85:
            out[-1]['t1'] = max(out[-1]['t1'], x['t1'])
            n_mg += 1
        else:
            out.append(x)
    if loud and out:
        ts, base, used = np.array([x['t0'] for x in out]), list(out), set(own.values())
        for t, h in peaks:
            if h < 1.3 or t in used or np.abs(ts - t).min() <= 0.12 or not loud(t):
                continue
            j = int(np.searchsorted(ts, t))
            nx = base[j] if j < len(base) else None
            end = min(t + 0.15, (nx['t0'] if nx else t + 0.2) - 0.01)
            out.append({'t0': t + 0.01, 't1': end, 'midi': (nx or base[-1])['midi'], 'cont': False, 'dip': 99.0, 's': 0.65})
            n_add += 1
    out.sort(key=lambda x: x['t0'])
    return out, {'merged': n_mg, 'moved': n_mv, 'added': n_add}


def voice_peaks(path):
    """歌の子音の立ち上がり [[秒, 強さ]] と、その直後に声が聞こえるかを返す関数"""
    y = audio.load_mono(path)
    nov = audio.band_flux(audio.stft_mag(y), 150, 5000)
    pk, _ = audio.pick_peaks(nov, gap=0.08, k=1.2)
    q = max(float(np.percentile(nov, 95)), 1e-9)

    def db(a, b):
        s = y[max(0, int(a * audio.SR)):int(b * audio.SR)]
        return 20 * np.log10(np.sqrt((s ** 2).mean()) + 1e-9) if len(s) and b * audio.SR < len(y) else -99.0
    f = np.array([db(k * 0.05, k * 0.05 + 0.05) for k in range(int(len(y) / audio.SR / 0.05) - 1)])
    top = np.percentile(f[f > -80], 90) if (f > -80).any() else 0.0
    return ([[round(float(k / audio.FPS), 4), round(float(nov[k] / q), 3)] for k in pk],
            lambda t: max(db(t + 0.02, t + 0.07), db(t + 0.07, t + 0.12)) > top - 18)




def measure(stems, bpm, lead_ms, tempo=None):
    """分けた音 → {'peaks': {'d','b','o','v': [[秒, 値]]}, 'notes': 直した歌の音符, 'fix': 直した数}。repick.json に控える（鍵は onsets.json と同じ・
    書くのは audio.write_json）。tempo＝テンポの変わる曲の目盛り（nlmf.TempoMap・歌の音符の直しが拍の位置を見る）"""
    from . import rhythm
    stems = Path(stems)
    cp = stems / CACHE
    key = nlmf.with_tp({'ver': VER, 'onsets': rhythm.CACHE_VER, 'bpm': bpm, 'lead_ms': lead_ms, 'src': rhythm.stems_src(stems)}, tempo)
    if cp.exists():
        try:
            d = json.loads(cp.read_text(encoding='utf-8'))
            k = d['key']
            if all(k.get(x) == key.get(x) for x in ('ver', 'onsets', 'bpm', 'lead_ms', 'tp')) and rhythm.same_src(k.get('src'), key['src']):
                return d
        except (OSError, ValueError, KeyError, TypeError, AttributeError):   # 読めない控えは作り直す
            pass
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:   # 互いに関係しない重い所を同時に（rhythm.analyze と同じ）
        f_p = {k: ex.submit(stem_peaks, stems / f'{n}.flac') for k, n in (('d', 'drums'), ('b', 'bass'), ('o', 'other')) if (stems / f'{n}.flac').exists()}
        f_n = ex.submit(audio.vocal_notes, stems / 'vocals.flac')
        vp, loud = voice_peaks(stems / 'vocals.flac')
        notes, fix = voice_fix(f_n.result(), vp, lambda t: audio.sec_to_beat(t, bpm, lead_ms, tempo), loud)
        peaks = {**{k: [] for k in 'dbo'}, **{k: f.result() for k, f in f_p.items()}, 'v': vp}
    d = {'key': key, 'peaks': peaks, 'notes': notes, 'fix': fix}
    audio.write_json(cp, d, ensure_ascii=False)
    return d


def fixed_vocal(stems, bpm, lead_ms, ons, info, tempo=None):
    """直した歌の音符（measure）→ 歌の打点の候補 [rhythm.Onset]（ons・info＝rhythm.analyze の答え＝まとめる時に見る楽器・ドラムのずれ）"""
    from . import rhythm
    bias = (info.get('drum_bias_ms') or 0) / 1000 * bpm / 60
    return rhythm.vocal_onsets(measure(stems, bpm, lead_ms, tempo)['notes'], lambda t: audio.sec_to_beat(t, bpm, lead_ms, tempo), bias, bpm,
                               [o for q in ('kick', 'snare', 'hihat', 'other') for o in ons[q]], tempo)[0]


# ---------------------------------------------------------------- 根拠と点数（拍は本当の拍）

WIN = 0.045                          # 拍の位置からこの秒以内の打点を根拠にする
# 境（K＝1 の時）。点数＝値÷境（下の score）で、K 以上の所に打つ
VOICE_NEW, VOICE_HAD, DRUM_NEW, DRUM_HAD = 1.6, 1.0, 1.3, 1.0   # 裏を打つ歌・ドラムの値（新しく足す・元から打っていた）
BASS_NEW, BASS_HAD = 3.0, 2.0        # ドラムを根拠に裏を打つ時に要るベースの値
VOICE_HEAD = 1.3                     # 歌だけで拍の頭を打つ値
LIFT = 0.75                          # 盛り上がる所の裏の境の倍
BEFORE_STRONG, BEFORE_BOTH = 0.3, 0.45   # 強い拍・両手同時の直前（拍）
OFF_GAP = 0.45                       # 裏どうしの最短（拍）
SURE = 1.5                           # 裏の値（歌＋ドラム）がこれ以上なら強い拍の直前でも置く
TIGHT, TIGHT_VOICE = 0.15, 1.5       # 裏が拍の頭とこの秒より近いのは、この値以上の歌が拍の頭の直前にある時だけ
# 量を増やす時（K が 1 より小さい）だけ使う、弱い根拠の点数（K＝1 では打たない＝点数の上限 WEAK_MAX）
WEAK_MAX, WEAK, OTHER = 0.9, 0.7, 2.0   # ドラムだけ・その他の楽器だけ（値 OTHER で 1）の裏は WEAK 倍・拍の頭のすぐ後の裏も WEAK 倍・裏どうしが近い所も
BASE_HEAD, BAR_HEAD = 4.0, 4.0       # 元からある拍の頭・小節の頭に足す点数＝量を減らす時に最後まで残る
K_RANGE = (0.3, 12.0)                # 境の倍の範囲

_off = lambda b: 0.05 < b % 1 < 0.95   # 裏か（拍の頭でない）  # noqa: E731


class Evidence:
    """拍の位置の根拠の値: at('d'|'b'|'o'|'v', 本当の拍)＝±WIN 秒の中の一番強い打点（無ければ 0）。peaks＝{'d': [[元の音源の秒, 値]]…}・
    sec＝本当の拍 → 元の音源の秒"""

    def __init__(self, peaks, sec):
        self.t = {k: np.array([a for a, _ in sorted(v)]) for k, v in peaks.items()}
        self.v = {k: np.array([s for _, s in sorted(v)]) for k, v in peaks.items()}
        self.sec, self.memo = sec, {}

    def at(self, k, b):
        q = (k, round(b * 4800))
        if q not in self.memo:
            t = float(self.sec(b))
            i, j = np.searchsorted(self.t[k], [t - WIN, t + WIN + 1e-9])
            self.memo[q] = float(self.v[k][i:j].max()) if j > i else 0.0
        return self.memo[q]

    def head(self, b):
        """拍の頭の点数: ドラムがほかの音と一緒に強く鳴る・歌がはっきり入る（1 以上＝必ず打つ）"""
        d, v = self.at('d', b), self.at('v', b)
        return max(min(d, max(self.at('b', b), self.at('o', b), v / 0.9)), v / VOICE_HEAD)

    def strong(self, b):
        """強い拍: ドラムがほかの音と一緒に鳴る"""
        d, v = self.at('d', b), self.at('v', b)
        return min(d, max(self.at('b', b), self.at('o', b), v / 0.9)) >= 1


def scores(base, ev, b0, b1, offs, sec, lifted=lambda b: False, bars=(), tight=True):
    """打つ候補の拍 → 点数 {本当の拍: (点数, すぐ前の拍の頭に打つ時の点数, すぐ後ろの拍の頭に打つ時の点数)}（K 以上に打つ・拍の頭はどれも同じ）。
    base＝元の打点 {拍: 手の数}・offs＝裏の位置（拍の端数）・bars＝小節の頭の拍・tight＝拍の頭と詰まる裏の点数を下げる（1 回目は下げない＝1 回目に
    外すと、後のくり返しの段が別の所を埋めて打点が増えた）"""
    out, tol = {}, 0.2 if len(offs) == 2 else 0.05   # ハネた目盛りは、1/4 拍・半拍へ寄せて選んだ元の打点を近い 1/3・2/3 拍とみる
    bar = {round(b, 3) for b in bars}
    for b in range(int(np.ceil(b0 - EPS)), int(np.floor(b1 + EPS)) + 1):
        s = ev.head(b)
        if any(abs(x - b) < 0.05 for x in base):
            s += BASE_HEAD + (BAR_HEAD if round(b, 3) in bar else 0.0)
        if s > 0:
            out[float(b)] = (s, s, s)
    for b in range(int(np.floor(b0)), int(np.floor(b1)) + 1):
        lift = LIFT if lifted(b + 0.5) else 1.0
        for f in offs:
            t = b + f
            if not b0 - EPS <= t <= b1 + EPS:
                continue
            had = any(abs(x - t) < tol and int(np.floor(x + EPS)) == b and _off(x) for x in base)
            v, d, bs = ev.at('v', t), ev.at('d', t), ev.at('b', t)
            vn, dn, bn = (VOICE_HAD, DRUM_HAD, BASS_HAD) if had else (VOICE_NEW, DRUM_NEW, BASS_NEW)
            s = max(v / vn, min(d / dn, bs / bn))
            s = max(s, min(WEAK_MAX, WEAK * max(d / dn, ev.at('o', t) / OTHER)))
            nx = float(b + 1)
            s = s / lift + (0.001 if had else 0.0)
            after = before = s
            if nx - t < BEFORE_STRONG and ev.strong(nx):
                before = min(s, (v + d) / SURE / lift)
            if tight and sec(t) - sec(b) < TIGHT:
                after = min(WEAK_MAX, WEAK * min(s, v / TIGHT_VOICE))
            if tight and sec(nx) - sec(t) < TIGHT:
                before = min(before, v / TIGHT_VOICE)
            if s > 0:
                out[t] = (s, after, before)
    return out


def pick(sc, base, k=1.0):
    """点数 sc（scores）が k 以上の拍を選ぶ → 拍の集まり。拍の頭 → 裏の強い順。両手同時の直前には置かない・裏どうしは OFF_GAP より近づけない
    （量を増やす時だけ、とても強い裏は並べる）"""
    use = {t for t, s in sc.items() if not _off(t) and s[0] >= k - EPS}
    offs = {t: min(s, a if float(np.floor(t)) in use else s, b if float(np.floor(t)) + 1 in use else s) for t, (s, a, b) in sc.items() if _off(t)}
    both = {float(round(b)) for b, h in base.items() if h == 2 and abs(b - round(b)) < 0.05} & use
    for t, s in sorted(((t, s) for t, s in offs.items() if s >= k - EPS), key=lambda c: (-c[1], c[0])):
        if any(0 < b - t < BEFORE_BOTH for b in (float(np.floor(t)) + 1,) if b in both):
            continue
        near = any(abs(x - t) < OFF_GAP - EPS and _off(x) for x in use)
        if not near or min(s, WEAK_MAX) * WEAK >= k:
            use.add(t)
    return use


# ---------------------------------------------------------------- くり返しの回どうし・両手

def twins(ts, families):
    """拍 ts のうち、くり返しの同じ所にある拍の組 [[拍…]…]。families＝[[(始まり, 終わり)…]…]（同じ音楽の区間の回・くり返しのセットの単位）。
    どれかの回に打点のある所は、ほかの回の同じ所も（打点が無くても）組に入れる"""
    key = lambda b: round(b * 48)  # noqa: E731
    up, val = {}, {key(t): t for t in ts}

    def top(k):
        while up.setdefault(k, k) != k:
            k = up[k]
        return k
    todo = list(ts)
    while todo:
        t = todo.pop()
        for occ in families:
            for a, z in occ:
                if not a - EPS <= t < z - EPS:
                    continue
                for a2, z2 in occ:
                    u = a2 + t - a
                    if u >= z2 - EPS or key(u) == key(t):
                        continue
                    if key(u) not in val:
                        val[key(u)] = u
                        todo.append(u)
                    up[top(key(u))] = top(key(t))
    out = {}
    for k, t in val.items():
        out.setdefault(top(k), []).append(t)
    return [sorted(v) for v in out.values() if len(v) > 1]


def agree(got, ev, families, both=(), k=1.0):
    """選んだ打点 got を、くり返しの回どうしでそろえる（回ごとに別々に足し引きすると、左右反転のくり返しが崩れた）: どれかの回で選んだ所は、
    ほかの回にもはっきりした音（裏は歌かドラム）があれば全部の回で打つ。無い回が残る裏は、根拠の弱い回から外す。強い拍はいつも残す。
    both＝両手同時の拍（その直前には足さない）・k＝境の倍"""
    got = set(got)
    for ms in twins(sorted(got), families):
        on = [t for t in ms if any(abs(t - x) < 0.01 for x in got)]
        off = [t for t in ms if t not in on]
        if not off:
            continue
        head = not _off(ms[0])
        some = lambda t: max(ev.at(q, t) for q in ('dov' if head else 'dv')) >= k  # noqa: E731
        free = lambda t: head or not (any(0 < b - t < BEFORE_BOTH for b in both)  # noqa: E731
                                      or any(abs(x - t) < OFF_GAP - EPS and _off(x) for x in got))
        if all(some(t) and free(t) for t in off):
            got |= {float(round(t)) if head else float(t) for t in off}
        elif not head:
            for t in on:
                x = min(got, key=lambda x: (abs(x - t), x))
                if ev.at('v', x) + ev.at('d', x) < SURE * k:
                    got.discard(x)
    return got


def trim(got, ev, k=1.0, sec=None):
    """余計な打点を外す: 回どうしでそろえた時に足した詰まった裏（拍の頭のすぐ後・歌のはっきりしない直前）と、曲の最後のドラムのほかに何も
    鳴っていない打点（拍手・片付けの音・後ろから）"""
    heads = {t for t in got if not _off(t)}
    out = set(got)
    for t in sorted(got):
        if _off(t):
            v, a, b = ev.at('v', t), float(np.floor(t)), float(np.floor(t)) + 1
            if (a in heads and sec(t) - sec(a) < TIGHT and min(WEAK_MAX, WEAK * v / TIGHT_VOICE) < k) or (
                    b in heads and sec(b) - sec(t) < TIGHT and v / TIGHT_VOICE < k):
                out.discard(t)
    for t in sorted(out, reverse=True):
        if ev.at('d', t) < 1 or max(ev.at('v', t), ev.at('b', t) / 2, ev.at('o', t) / 2) >= 1:
            break
        out.discard(t)
    return out


def _gap(gap):
    """同じ手の最短の間（秒の数か、拍 → 秒の関数＝テンポの変わる曲）→ 関数"""
    return gap if callable(gap) else lambda t: gap


def settle(base, got, ev, sec, gap, off_both=False):
    """選んだ打点 → {拍: 手の数}。両手同時の後 gap 秒以内（前は pick の決まり）の裏は、根拠がとても強ければ両手同時を片手に・ほかは裏を外す
    （両手を振ったばかりの手で打つ事になる）。off_both＝元が両手の裏は両手のまま（ハネた裏は片手だけ）"""
    out, gap = {}, _gap(gap)
    for t in sorted(got):
        h = next((n for b, n in base.items() if abs(b - t) < 0.05), 1)
        out[t] = 1 if _off(t) and not off_both else h
    ts = sorted(out)
    for a, b in zip(ts, ts[1:]):
        if a in out and b in out and max(out[a], out[b]) == 2 and sec(b) - sec(a) < gap(b) - EPS:
            off = b if _off(b) else a
            if out[off] == 2 or ev.at('v', off) + ev.at('d', off) >= 2 * SURE:
                out[a] = out[b] = 1
            else:
                del out[off]
    ts = sorted(out)   # 3 打が gap 秒に入る所は、手を交互にしても同じ手が近すぎる＝弱い方の裏を外す
    for a, b, c in zip(ts, ts[1:], ts[2:]):
        if a in out and b in out and c in out and sec(c) - sec(a) < gap(c) - EPS:
            offs = [t for t in (a, b, c) if _off(t)]
            if offs:
                del out[min(offs, key=lambda t: ev.at('v', t) + ev.at('d', t))]
    return out


def even(hands, families, ev, sec, gap):
    """くり返しの同じ所の打点の有り無しを、最後に全部の回でそろえる（agree の後も、強い裏・trim・settle で片方の回だけに残る所があり、写す側の
    手本どおりが 98 → 82〜89% に落ちた）: 拍の頭は全部の回に足す。裏は、無い回にも歌かドラムの音があり、前後が空いていれば足し、そうでなければ
    全部の回から外す。曲の最後（外した終わりの音）には足さない"""
    end, gap = max(hands, default=0.0), _gap(gap)

    def free(t):
        if any(abs(x - t) < OFF_GAP - EPS and _off(x) for x in hands):
            return False
        a, b = max((x for x in hands if x < t - EPS), default=-9.0), min((x for x in hands if x > t + EPS), default=1e9)
        return ((a < 0 or sec(t) - sec(a) >= (gap(t) if hands[a] == 2 else TIGHT) - EPS)
                and (b > 1e8 or not (hands[b] == 2 and b - t < BEFORE_BOTH)))
    for ms in twins(sorted(hands), families):
        have = {m: t for m in ms for t in hands if abs(t - m) < 0.01}
        miss = [m for m in ms if m not in have]
        if not miss or not have:
            continue
        head = not _off(ms[0])
        if all(m <= end and (head or (max(ev.at('v', m), ev.at('d', m)) > 0 and free(m))) for m in miss):
            for m in miss:
                hands[float(round(m)) if head else m] = 1
        elif not head:
            for t in have.values():
                del hands[t]


DBL_MOST = 1.2         # くり返しの回で両手をそろえる時の両手の数の上限（自動で両手にした数の倍・良かった 2 曲は 1.0〜1.2）


def agree_hands(hands, families, sec, gap, most=None):
    """くり返しの同じ所の両手・片手をそろえる: 1 つでも両手で、全部の回の前後が空いていれば全部両手に（空いていない回があれば触らない＝
    いつも片手にそろえると両手が半分に減った）。most＝両手の数の上限: 両手がもうこれより多い時は、多い方（同じ数なら片手）にそろえる"""
    ts, gap = sorted(hands), _gap(gap)
    at = {t: i for i, t in enumerate(ts)}
    n = sum(v == 2 for v in hands.values())

    def room(t):
        i = at[t]
        return ((i == 0 or (t - ts[i - 1] >= BEFORE_BOTH and sec(t) - sec(ts[i - 1]) >= gap(t) - EPS))
                and (i + 1 == len(ts) or sec(ts[i + 1]) - sec(t) >= gap(t) - EPS))
    for ms in twins(ts, families):
        have = [t for t in ts if any(abs(t - m) < 0.01 for m in ms)]
        if len({hands[t] for t in have}) < 2:
            continue
        k = sum(hands[t] == 2 for t in have)
        if most is not None and n + len(have) - k > most and 2 * k <= len(have):
            to = 1
        elif all(room(t) for t in have):
            to = 2
        else:
            continue
        n += (len(have) if to == 2 else 0) - k
        for t in have:
            hands[t] = to


def fewer(hands, both, ev, families, hold=lambda t: False):
    """両手同時を both（前の選び方の両手の拍）の数まで減らす: 前に両手でなかった拍・根拠の弱い所から片手に。くり返しの同じ所は一緒に・
    hold(拍)＝触らない所"""
    n = sum(v == 2 for v in hands.values())
    if n <= len(both):
        return
    ts = [t for t in hands if hands[t] == 2]
    grp = {}
    for ms in twins(ts, families):
        g = [t for t in ts if any(abs(t - m) < 0.01 for m in ms)]
        for t in g:
            grp[t] = g
    old = lambda t: any(abs(t - b) < 0.05 for b in both)  # noqa: E731
    rank = lambda g: (sum(map(old, g)) / len(g), max(ev.head(t) for t in g), g[0])  # noqa: E731
    for g in sorted({tuple(grp.get(t, [t])) for t in ts}, key=rank):
        if any(map(hold, g)) or n - len(g) < len(both) - len(g) / 2:   # 減らしすぎる組は残す
            continue
        for t in g:
            hands[t] = 1
        n -= len(g)


def refill(hands, both, ev, sec, gap, copies=(), more=False, hold=lambda t: False):
    """hands {拍: 手の数} の両手同時が both（自動で両手にした拍）の数より少なければ、both の拍のうち前後が空いた所を根拠の強い順に両手へ戻す
    （copies＝置き方まで写すくり返しの回の中は、回どうしで食い違うので触らない）。more＝足りなければ、ほかの強い拍の頭（ドラムがほかの音と一緒に
    鳴る所）も・hold(拍)＝触らない所"""
    ts, gap = sorted(hands), _gap(gap)
    need = len(both) - sum(v == 2 for v in hands.values())
    c = []
    for i, t in enumerate(ts):
        old = any(abs(t - b) < 0.05 for b in both)
        if hands[t] == 2 or t % 1 or hold(t) or not (old or (more and ev.strong(t))) or any(a - EPS <= t < z - EPS for occ in copies for a, z in occ):
            continue
        prev, nxt = ts[i - 1] if i else -9.0, ts[i + 1] if i + 1 < len(ts) else 1e9
        if t - prev >= BEFORE_BOTH and (i == 0 or sec(t) - sec(prev) >= gap(t)) and (nxt > 1e8 or sec(nxt) - sec(t) >= gap(t)):
            c.append((not old, -ev.at('d', t) - ev.at('o', t), t))
    for *_, t in sorted(c)[:max(0, need)]:
        hands[t] = 2


# ---------------------------------------------------------------- 同じ手の間

GAP = 0.21                           # 同じ手の最短（秒）の基準＝71〜143 BPM で半拍（とそれより長い間）だけを許す所
HALF_K = 0.96                        # 同じ手で続けてよい目盛り（半拍・増やした派生は 1/4 拍）のこの倍まで詰める
GAP_MIN = 0.15                       # 下限（compose の全体の最短 flow.Style.min_gap と同じ・試作1 で決めた値＝腕の限界ではない）。濃い譜面では low_gap で下がる
LOW_FROM, LOW_PER, LOW_END = 6.5, 90.0, 0.10   # 頼んだ濃さ（1 秒のノーツ）がこれを超えると、1 ノーツごとに 1/90 秒ずつ・ここまで下げる（人のランク譜面から）
KEPT_W = 10.0                        # 決めた置き方の重みがこれ以上の打点＝残したノーツ（間の決まりを掛けない）
FAST_W, FAST_WANT = 12.0, 30.0       # 同じ手が間より近い所の減点の倍（flow.Style.w_fast_set）・残った所で逆の手を求める重み（Event.want_w）


def low_gap(nps):
    """頼んだ濃さ（1 秒のノーツの数）→ 同じ手の間の下限（秒）。人のランク譜面 3,002 の「同じ手の速い方から 1%」の、濃さごとの中央値に合わせた線
    （6.5 まで 0.15・7.7 で 0.136・9.5 で 0.117・11 から 0.10）"""
    return round(min(GAP_MIN, max(LOW_END, GAP_MIN - (nps - LOW_FROM) / LOW_PER)), 4)


def hand_gap(bpm, tough=0, third=False, fine=False, low=GAP_MIN):
    """同じ手の最短の間（秒）を、曲の BPM と「同じ手で続けてよい目盛り」で決める。続けてよいのは半拍（GAP より長くはしない＝143 BPM より速い曲で半拍
    ちょうどまで縮む）。71 BPM より遅い曲は 1/4 拍でも GAP より長い＝止めない。fine＝量を増やした所（loosen）: 1 つ細かい目盛り（1/4 拍・ハネた曲
    third は 1/3 拍）まで。low＝下限（ふつう GAP_MIN・濃い譜面は low_gap）より短くはしない＝0.15 秒なら 1/4 拍は 100 BPM・1/3 拍は 133 BPM まで。
    振りにくさの段 −1 以下は GAP のまま（速い連打を作らない）・+2 以上は、いつも GAP_MIN まで許す（それより短いのは、ほかの段と同じ目盛り・同じ所だけ）"""
    if (tough or 0) <= -1:
        return GAP
    g = min(GAP_MIN if (tough or 0) >= 2 else GAP, GAP if third else max(low, min(GAP, HALF_K * 30 / bpm)))
    step = fine_step(bpm, third)
    return max(low, min(g, HALF_K * step)) if fine and step >= low - EPS else g


def fine_step(bpm, third=False):
    """半拍（ハネた曲は 2/3 拍）より 1 つ細かい目盛りの長さ（秒）: 1/4 拍・ハネた曲は 1/3 拍"""
    return 60 / bpm / (3 if third else 4)


def loosen(events, have, run, grew=lambda b: True):
    """量を増やした所で、細かい目盛りの同じ手を許す打点の拍の集まり（hand_gap の fine）: すぐ前の打点と GAP より近く、どちらかが足した打点
    （have＝増やす前の打点の拍 に無い）の所＝増やした分だけ効く・元のままの所は元と同じ遊びやすさ。続けては run 打まで（1 以下＝許さない）・
    grew(拍)＝量を増やした所か（量のラインは所ごと）"""
    out, n, pv = set(), 0, None
    for e in events if run > 1 else ():
        ok = (pv is not None and e.sec - pv.sec < GAP - EPS and n < run - 1 and grew(e.beat)
              and (round(e.beat, 4) not in have or round(pv.beat, 4) not in have))
        n = n + 1 if ok else 0
        if ok:
            out.add(round(e.beat, 4))
        pv = e
    return out


class Aim:
    """頼んだ濃さ（1 秒のノーツの数）と、それで決まる同じ手の間の下限・ゆるめる所。できた譜面の濃さでなく頼んだ数を見る（量の目安・展開の割合・量の
    ラインという設定の数だけで決まる＝指示を少し変えた作り直しで動かない・拾える音が足りなくて届かない曲でも狙いに合う）。
    nps＝頼んだ濃さ・auto＝増やす前の濃さ・run＝細かい目盛りを同じ手で続けてよい打数（1＝Easy〜Hard＝何も変えない）・line(拍)＝量のラインの倍"""

    def __init__(self, nps, auto, run, line=None, have=()):
        self.nps, self.auto, self.run, self.line, self.have = nps, auto, run, line or (lambda b: 1.0), have

    def low(self, b):
        return low_gap(self.nps * self.line(b)) if self.run > 1 else GAP_MIN

    def grew(self, b):
        return self.nps * self.line(b) > self.auto * (1 + 1e-6)

    def loose(self, events):
        return loosen(events, self.have, self.run, self.grew)


AIM_LINE = '- 同じ手の間の狙い: '


def aim_nps(md):
    """基準の報告 → 頼んだ濃さ（行が無い＝増やしていない＝None）。展開の派生が受け継ぐ"""
    m = re.search(re.escape(AIM_LINE) + r'頼んだ量 1秒 ([\d.]+)', md or '')
    return float(m[1]) if m else None


def fast_pairs(notes, sec, gap):
    """同じ手が gap(後の打点の拍) 秒より近い所 → {後の打点の拍: 手}。notes＝[{'beat','c'}]・sec＝{拍: 秒}"""
    at, out = {round(b, 4): t for b, t in sec.items()}, {}
    for c in (0, 1):
        bs = sorted({round(n['beat'], 4) for n in notes if n['c'] == c})
        for a, b in zip(bs, bs[1:]):
            if a in at and b in at and at[b] - at[a] < gap(b) - EPS:
                out[b] = c
    return out


def generate(run, events, bpm, third=False, floor=0.0, tried=None, notes_of=lambda r: r[0], loose=(), low=lambda b: GAP_MIN):
    """流れの計算 run(打点の印の並び) を、同じ手が hand_gap より近づかないように呼ぶ → run の答え。近い 2 打は受け渡しの計画（同じ手で続ける）に
    入れない・まだ近い所は後の打点に逆の手を求めて計算し直す（減らなければ前の答え）。利用者の速さの指示（min_gap）のある打点はその値のまま。
    渡された events は変えない（写しで計算する）。bpm＝数か、拍 → BPM の関数（テンポの変わる曲）・floor＝流れの計算の全体の最短の間（flow.Style.min_gap・派生の下の難易度は長い）・
    tried＝計算し直しても減らなかった組の控え（同じ作り直しの中で何度も呼ばれる＝同じ組はもう試さない）・loose＝細かい目盛りまで許す拍（loosen）・
    low(拍)＝その所の下限（濃い譜面は GAP_MIN より短い・Aim）。速さの上限 +1 の指示（GAP_MIN より短い値）は、下限の方が短ければそちら"""
    out, t0, gap = [], -99.0, {}
    bpm_at = bpm if callable(bpm) else lambda b: bpm
    tried = set() if tried is None else tried
    for e in events:
        free, lo = e.min_gap or (e.fix and (e.fix_w or 0) >= KEPT_W), low(e.beat)
        own = min(e.min_gap, lo) if e.min_gap and e.min_gap < GAP_MIN else e.min_gap
        g = gap[round(e.beat, 4)] = own or (0.0 if free else hand_gap(bpm_at(e.beat), e.tough, third, round(e.beat, 4) in loose, lo))
        x = {'min_gap': own} if own != e.min_gap else {} if free or (floor >= g - EPS and g >= GAP_MIN - EPS) else {'min_gap': g}
        if e.sec - t0 < g and (e.want is not None or e.hoflex is not None):
            x.update(want=None, want_w=None, hoflex=None)
        t0 = e.sec
        out.append(_copy(e, x))
    near, secs = (lambda b: gap.get(b, 0.0)), {e.beat: e.sec for e in out}
    res = run(out)
    both = [e.sec for e in out if e.hands == 2]
    for _ in range(3):
        bad = fast_pairs(notes_of(res), secs, near)
        # 逆の手にすれば直る物だけ（片手どうし。両手同時のすぐ後は、どちらの手でも近い＝選んだ打点の側の事）
        can = {round(e.beat, 4) for e in out if round(e.beat, 4) in bad and e.hands == 1 and not e.fix
               and not any(0 < e.sec - s < near(round(e.beat, 4)) - EPS for s in both)}
        key = tuple(sorted(can))
        if not can or key in tried:
            break
        nxt = [_copy(e, dict(want=1 - bad[round(e.beat, 4)], want_w=FAST_WANT, hoflex=None)) if round(e.beat, 4) in can else e for e in out]
        r2 = run(nxt)
        if len(fast_pairs(notes_of(r2), secs, near)) >= len(bad):
            tried.add(key)
            break
        out, res = nxt, r2
    return res


def _copy(e, g):
    """打点の印の写し（項目の外の印も持っていく）"""
    c = dataclasses.replace(e, **g)
    for k, v in vars(e).items():
        if k not in c.__dataclass_fields__:
            setattr(c, k, v)
    return c


# ---------------------------------------------------------------- 作り直し 1 回の中の状態

THIRDS, QUARTERS = (1 / 3, 2 / 3), (0.25, 0.5, 0.75)
LOCK = ('source', 'amount', 'snare', 'kick', 'fill', 'hands', 'rest', 'keep', 'motif', 'vsnap')   # 打点を決める指示（intent.HIT_KEYS＋歌を拍に寄せる）


class Repick:
    """拍はどの口でも名前の拍（swing.py）。third＝ハネた曲（裏は 1/3・2/3 拍）・k＝境の倍を決めて渡す（None＝選び直す前の数に合わせる）・
    tough＝曲の振りにくさの段"""

    def __init__(self, d, bpm, lead_ms, tempo, third=False, k=None, tough=0):
        self.third, self.k, self.fix, self.bpm = third, k, d['fix'], bpm
        self.real, self.name = (swing.real, swing.name) if third else (float, float)
        self.sec = lambda b: tempo.sec(b) - lead_ms / 1000   # 本当の拍 → 元の音源の秒
        self.ev = Evidence(d['peaks'], self.sec)
        self.gap = hand_gap(bpm, tough, third)   # 報告に出す数（曲の BPM）
        self.gap_at = self.gap if tempo.flat else (lambda t: hand_gap(tempo.bpm_at(t), tough, third))   # 本当の拍 → その所の同じ手の最短
        self.tempo = tempo
        self.lifts, self.both, self.moves, self.bars = [], [], [], []
        self.tough = tough

    def aim(self, low):
        """濃い譜面の下限 low(名前の拍)（Aim.low）を、打点を選ぶ段の同じ手の間にも使う"""
        self.gap_at = lambda t: hand_gap(self.tempo.bpm_at(t), self.tough, self.third, low=low(self.name(t)))

    def start(self, hits, sections, plan, bars):
        """自動で選んだ打点（rhythm.choose_hits の直後）から、盛り上がる区間と両手同時にした拍を控える"""
        self.lifts = [(s.b0, s.b1) for i, s in enumerate(sections) if plan[i].get('dbl', 0) >= 2]
        self.both, self.bars = [h.beat for h in hits if h.hands == 2], [float(b) for b in bars]

    def _chain(self, k, sc, base, both, fam, cop, last, hold):
        got = pick(sc, base, k)
        if last:
            got = trim(agree(got, self.ev, fam, [b for b, h in base.items() if h == 2], k) if fam else got, self.ev, k, self.sec)
        hands = settle(base, got, self.ev, self.sec, self.gap_at, not self.third)
        if last:   # 打点の有り無し → 途中の段で減った両手同時の順に回どうしでそろえてから、両手を自動で決めた数まで戻す
            even(hands, cop, self.ev, self.sec, self.gap_at)
            agree_hands(hands, fam, self.sec, self.gap_at, (DBL_MOST if self.third else 1.0) * len(both))
        if last or not self.third:
            refill(hands, both, self.ev, self.sec, self.gap_at, cop, more=not self.third, hold=hold)
        if not self.third:
            fewer(hands, both, self.ev, fam, hold)
        return hands

    def apply(self, hits, secs, families=(), copies=(), lock=(), want=None, last=False):
        """打点を選び直す。1 回目（自動の打点・量の目安の直後）: くり返し・型はここで選んだ打点から作られる。2 回目（last・型を選ぶ直前・
        families＝くり返しの回・単位の範囲）: くり返しの写し等で根拠の無い所へ来た打点を外し、抜けた強い拍を足して、回どうしをそろえる。
        copies＝families のうち置き方まで写す物（同じ音楽の区間の回・くり返しのセットの単位）＝打点の有り無しをぴったりそろえる・
        lock＝利用者の指示で打点を決めた区間（触らない）・want＝lock の外の {'notes': ノーツの数の目標（None＝境の倍 1）, 'both': 両手の拍の目安
        （前の選び方の両手・None＝自動の両手）, 'old': 前の選び方の打点 {拍: 強さ}（境を下げても足りない時に足す元）}"""
        if not hits:
            return hits
        locked = lambda b: any(x - EPS <= b < y - EPS for x, y in lock)  # noqa: E731
        fam, cop = ([[(self.real(a), self.real(z)) for a, z in occ] for occ in x or ()] for x in (families, copies))
        at = {round(h.beat, 4): h for h in hits}
        base = {self.real(b): h.hands for b, h in at.items()}
        if want and want.get('both') is not None:   # ふつうの曲: 前の選び方で両手の拍は両手から始める（打点が無ければ足す）
            base = {**{b: 1 if b % 1 < 0.01 and not locked(b) else n for b, n in base.items()}, **{float(b): 2 for b in want['both']}}
        sc = scores(base, self.ev, self.real(secs[0].b0), self.real(secs[-1].b1 - EPS), THIRDS if self.third else QUARTERS, self.sec,
                    lambda b: any(a <= b < z for a, z in self.lifts), self.bars, tight=last)
        k = self.k or 1.0
        want = dict({'notes': None, 'both': None, 'old': {}}, **(want or {}))
        both = self.both if want['both'] is None else [self.real(b) for b in want['both']] + [
            t for t, n in base.items() if n == 2 and locked(self.name(t))]   # 両手の数と場所の目安（lock の中は今のまま数える）
        chain = lambda k: self._chain(k, sc, base, both, fam, cop, last, lambda t: locked(self.name(t)))  # noqa: E731
        count = lambda hands: sum(n for t, n in hands.items() if not locked(self.name(t)))  # noqa: E731
        hands = chain(k)
        if want['notes'] is not None and self.k is None:
            k, hands = _fit(chain, count, want['notes'], hands)
            short = want['notes'] - count(hands)
            if short > 0.01 * want['notes']:
                top_up(hands, {self.real(b): s for b, s in want['old'].items()}, short, cop, self.sec, self.gap_at, lambda t: locked(self.name(t)))
        marks = [h for h in hits if getattr(h, 'motif', None)]
        mine, used, new = [h for h in hits if locked(h.beat)], set(), []
        if self.third:
            mine = _apart(mine)
        for t in sorted(hands):
            nm = self.name(t)
            q = round(nm, 4)
            if locked(nm):
                continue
            used.add(q)
            h = at.get(q)
            if h is None and self.third and nm % 1:   # 元が半拍・もう片方の裏の打点なら、それを移す
                h = next((at[x] for x in (round(np.floor(nm) + f, 4) for f in (0.5, 0.25, 0.75)) if x in at and x not in used and abs(x - nm) < 0.3), None)
            if h is None:
                h = self._new(nm, t, hands[t], secs, families, marks)
                if h is None:
                    continue
            else:
                h = copy.copy(h)
                h.beat, h.hands = nm, hands[t]
            new.append(h)
        out = sorted(mine + _beside(new, mine), key=lambda h: h.beat)
        a, z = {round(h.beat, 4) for h in hits}, {round(h.beat, 4) for h in out}
        self.moves.append({'before': len(a), 'after': len(z), 'add': len(z - a), 'del': len(a - z), 'k': k, 'want': want['notes'],
                           'got': sum(h.hands for h in out if not locked(h.beat)), 'lock': len(mine)})
        return out

    def _new(self, nm, t, hands, secs, families, marks):
        """新しく足す打点（同じ音楽の区間の中なら、その回の印も＝写す側は手本の置き方に合わせる）"""
        from . import rhythm
        i = next((i for i, s in enumerate(secs) if s.b0 - EPS <= nm < s.b1 - EPS), None)
        if i is None:
            return None
        ph = next((j for j, (a, z) in enumerate(secs[i].phrases) if a - EPS <= nm < z - EPS), 0)
        v, d = self.ev.at('v', t), self.ev.at('d', t)
        h = rhythm.Hit(nm, hands, i, ph, 'vocal' if v >= d else 'kick', min(1.0, 0.4 + 0.2 * max(v, d)))
        for a, z in ((a, z) for occ in families or () for a, z in occ if a - EPS <= nm < z - EPS):
            m = next((m.motif for m in marks if m.motif.get('b0') == a and a - EPS <= m.beat < z), None)
            if m:
                h.motif = m
                break
        return h


def top_up(hands, old, need, families, sec, gap, hold=lambda t: False):
    """境を一番下げてもノーツが need 足りない時（量の目安がとても多い曲）、前の選び方の打点 old {拍: 強さ} のうち選ばれなかった物を、強い順に片手で足す。
    くり返しの同じ所は一緒に・どの打点からも 1/4 拍より近くない所・両手同時の前後は 1/2 拍と gap 秒を空ける・hold(拍)＝触らない所"""
    gap = _gap(gap)

    def free(t):
        return not hold(t) and all(abs(x - t) >= (0.45 if n == 2 else 0.24) and (n == 1 or abs(sec(x) - sec(t)) >= gap(t) - EPS) for x, n in hands.items()
                                   if abs(x - t) < 1)
    left = {t: s for t, s in old.items() if not any(abs(x - t) < 0.05 for x in hands)}
    grp, seen = [], set()
    for ms in twins(sorted(left), families):
        g = [t for t in left if any(abs(t - m) < 0.01 for m in ms)]
        if len(g) == len(ms):   # どの回にもある物だけ
            grp.append(g)
        seen |= set(g)
    grp += [[t] for t in left if t not in seen]
    for g in sorted(grp, key=lambda g: (-sum(left[t] for t in g) / len(g), g[0])):
        if need <= 0:
            break
        if all(map(free, g)):
            for t in g:
                hands[t] = 1
            need -= len(g)


def _fit(chain, count, want, hands):
    """境の倍 k を動かして、count(chain(k)) を want に一番近づける → (k, 答え)"""
    best = (abs(count(hands) - want), 1.0, hands)
    lo, hi = K_RANGE
    lo, hi = (lo, 1.0) if count(hands) < want else (1.0, hi)
    for _ in range(9):
        k = (lo * hi) ** 0.5
        h = chain(k)
        n = count(h)
        if abs(n - want) < best[0]:
            best = (abs(n - want), k, h)
        if n < want:
            hi = k
        else:
            lo = k
        if best[0] <= 0.005 * want:
            break
    return best[1], best[2]


def _beside(new, mine):
    """選び直した打点 new のうち、利用者の指示の区間の打点 mine と詰まる物（1/4 拍より近い・両手同時の前後 1/2 拍）を外す・片手に"""
    out = []
    for h in new:
        near = [m for m in mine if abs(m.beat - h.beat) < 0.5 - EPS]
        if any(abs(m.beat - h.beat) < 0.25 - EPS or m.hands == 2 for m in near):
            continue
        if near and h.hands == 2:
            h.hands = 1
        out.append(h)
    return out


def _apart(hits):
    """利用者の指示で選んだ打点のうち、半拍と 1/3・2/3 拍（本当は 1/6 拍＝詰まりすぎ）が並ぶ所は弱い方を外す（決めた両手は残す）"""
    out = []
    for h in sorted(hits, key=lambda h: h.beat):
        if out and h.beat - out[-1].beat < 0.26 and 0.5 in (h.beat % 1, out[-1].beat % 1):
            a, b = out[-1], h
            weak = min((x for x in (a, b) if not getattr(x, 'force_dbl', False)), key=lambda x: (x.s, x.beat % 1 != 0.5), default=None)
            if weak is a:
                out.pop()
            elif weak is b:
                continue
        out.append(h)
    return out


def onsets_swung(ons, bpm, tempo=None):
    """ハネた曲の打点の候補を名前の拍に: ハネた目盛り（swing.snap）へ寄せ直す（区間の指示・量・足す派生が選ぶ元）。歌とベースは迷ったら拍の頭へ
    （rhythm.snap_vocals と同じ強さ）。半拍で鳴るドラム・楽器の音は候補から外す（量を増やす段は半拍を 1/3 拍より先に使う＝少ない半拍の音が
    全部選ばれ、上への展開で増えたノーツの 4 割が半拍になった）"""
    from . import rhythm
    lam = lambda v: rhythm.vocal_prior_ms(v) / 1000 * v / 60
    at = (lambda o: bpm) if tempo is None else (lambda o: tempo.bpm_at(o.raw))
    out = {k: [dataclasses.replace(o, beat=swing.snap(o.raw, lam(at(o)) if k in ('vocal', 'bass') else 0.0), raw=swing.name(o.raw)) for o in v]
           for k, v in ons.items()}
    return {k: v if k == 'vocal' else [o for o in v if o.beat % 1 != 0.5] for k, v in out.items()}


LINE = '- 打点の選び直し（--repick）: '
SWING_LINE = '- ハネた曲（--swing）: '


def report_lines(rp, notes, n=None):
    """報告の行の並び（人が読むだけ）。notes＝できた譜面のノーツ（名前の拍）・n＝ハネの判定の数（ハネた曲だけ）"""
    if rp is None:
        return []
    mv = '・'.join(f'{m["before"]} → {m["after"]}（足し {m["add"]}・抜き {m["del"]}・境の倍 {m["k"]:.2f}'
                  + (f'・ノーツの目標 {m["want"]:g} → {m["got"]}' if m['want'] is not None else '') + '）' for m in rp.moves)
    out = [LINE + f'歌の音符の直し まとめた {rp.fix["merged"]}・頭を直した {rp.fix["moved"]}・足した {rp.fix["added"]}・打点 {mv}'
           + (f'・指示の区間の打点 {rp.moves[-1]["lock"]} はそのまま' if rp.moves and rp.moves[-1]['lock'] else '') + f'・同じ手の最短 {rp.gap:.3f} 秒']
    if rp.third:
        thirds = sum(abs(x['beat'] % 1 - 0.25) < 1e-3 or abs(x['beat'] % 1 - 0.75) < 1e-3 for x in notes)
        out.append(SWING_LINE + (f'裏を 1/3 拍の目盛りに置いた。ドラムの打点 {n["all"]} のうち 1/3・2/3 拍 {n["third"]}・1/4・3/4 拍 {n["quarter"]}・'
                                 f'半拍 {n["half"]}・' if n else '') + f'1/3・2/3 拍のノーツ {thirds}（この報告の拍は、決めの表のほかは 1/3 拍を .25・2/3 拍を .75 と書く）')
    return out
