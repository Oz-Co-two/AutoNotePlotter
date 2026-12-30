# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""テンポの揺れ・段差・坂を見つけて、NLM のテンポパート（.nlmf の tempoParts）の目盛りにする（2026-12-28・規則と計算だけ・
docs/開発メモ/音と曲の解析.md「テンポの変わる曲の目盛り」。調べと試作はブランチ tempo-parts の tools/tempo_parts.py）。

- `hint`＝曲の解析（元の音源だけ・音を分けるのと同時に動く）の中で先に見る安い手がかり: 今の 1 つの BPM の目盛りから、所ごとに拍がどれだけ
  ずれて見えるか。小さい曲（ほとんどの曲）は下の推定をしない＝取り込みが延びない。
- `find`＝分けた音から推定する: 候補の目盛り（今の 1 つの BPM・段差と坂のやり方・拍を追うやり方の細かさ 2 通り）を作り、打点の強さの位相の合い方
  （`lock_score`）が良い方を時間ごとに継ぐ。継いだ拍が跳ぶ曲は、拍の間の変わり方に罰を付けて 1 本で追い直す（`smooth_beats`）。
  曲の全部の位相の点が 1 つの BPM より良くならなければ「付けない」（verdict 'none'・`_better`）。
- 出す目盛り: BPM＝曲の主な BPM（拍の間の中央）・parts＝[[拍, BPM]…]（拍 0 から）・lead_ms＝無音追加（拍 0 は音の頭より前）。
- 自動では使わない（利用者が選ぶ・app/importer.py と app/tempogrid.py）。推定が苦手なのは、前奏のテンポが自由な曲・数秒ごとに速さが変わる曲。
- `write_music`・`beat_times`＝耳で確かめる用の曲の音と拍の時刻（クリックは画面が鳴らす）。打点の強さの山は耳の拍より LEAD_BIAS 遅く出る分を推定の
  中で引いてある＝クリックは目盛りの時刻ちょうどに置く（NLM・ANP の切る音・ノーツの時刻と同じ）。

使い方（別のプロセスで動かす）: python -m automap.tempo_find <分けた音> --bpm B --lead-ms L --json 出力.json
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

from .nlmf import TempoMap

VER = 1                # 控え（tempo.json）の版。推定の決まりを変えたら上げる
FILE = 'tempo.json'    # 分けた音のフォルダの控え
SR, HOP = 22050, 128
FPS = SR / HOP
LEAD_BIAS = 0.030      # 打点の強さの山は耳の拍より遅く出る（automap/song_analysis/tempo.py の LEAD_BIAS_MS と同じ）
# 拍を追うやり方
RANGE = 0.12           # テンポを探す幅（今の BPM の ±12%）
WIN, STEP = 8.0, 0.5   # テンポの道の窓（秒）
LAM = 60.0             # テンポの道: log(BPM) の変化 0.01 あたりの罰
TIGHT = 400            # beat_track の tightness
SNAP = 0.035           # 拍を一番強い打点へ寄せる幅（秒）
HUBER = 0.025          # 当てはめで外れた拍を弱める境（秒）
P_SEGS = (6000.0, 3000.0)   # 折れ目 1 つの罰（重み×ms²）の候補。1500 は点が変わらず、折れ目だけ増えて揺れた
P_BAR = 1500.0         # 小節の頭でない所の折れ目に足す罰
W_STRONG = 0.25        # この重み以上の拍＝確かな拍
GAP_BEATS = 6          # 確かな拍がこの拍の数以上空いた所は、前後のテンポで拍の数を数え直す
RECOUNT_TOL = 0.75     # 追った拍の数が前後のテンポの数とこれより違えば数え直す
MIN_SEG = 16           # 1 区分の最少の拍の数
AGC_SEC, AGC_FLOOR = 6.0, 0.08   # 打点の強さの局所のそろえ（静かな前奏でも拍が見えるように）
# 段差と坂のやり方
SW_WIN, SW_HOP = 6.0, 0.5    # テンポの道の窓（秒）
SW_BINS = 480                # 1 オクターブ（log2）の刻み（0.144%）
SW_A, SW_SMALL = 0.25, 3.0   # 小さな変化（SW_SMALL% まで・坂と揺れ）1% あたりの罰
SW_J = 3.0                   # 大きな跳び 1 回の罰（段）
SW_PRIOR = 0.5               # 今の BPM の系統から離れる罰（三連の格子の 3:4・2:3 の取り違えへ移りにくく。1.0 は本物の段を壊した）
FLAT_TOL, FLAT_MIN = 0.006, 6.0   # 平らな所とみるテンポの幅（割合）・最短（秒）
HARM = ((1, 1.0), (2, 0.6), (4, 0.3))   # 位相の点数の倍音と重み（1 倍＝拍の表裏も決める）
LOCK_GAIN = 0.02             # 区分: 位相の点数がこれだけ良くならなければ今の BPM に戻す
GAIN_SONG = 0.05             # 曲全体: 位相の点数が、一定の目盛り（無音追加だけを SLIDE 拍まで動かした一番良い物）よりこれだけ良くならなければ付けない
#   （一定の曲で 0.03〜0.04 の取り違えがあった・無音追加が 20〜30ms ずれているだけの曲を、テンポが変わる曲と取り違えない）
GAIN_HALF = 0.04             # 同じく、半拍のずれを見ない点数（倍音 2・4 だけ）の伸び。静かな所で拍が半拍ずれただけの目盛りは、半拍の目盛りでは
#   前と同じ所を指す＝1 つの BPM のままでよい（一定の曲の取り違え 4 曲は −0.09〜+0.01・本物は 0.07 以上）
SLIDE = 0.125
MAIN_CLASS = 0.01            # 主なテンポが今の BPM と 3:4・4:3 の関係（倍・半分にそろえて・この割合以内）なら付けない（三連の格子の取り違え）
MERGE_MS = 2.0               # 拍ごとのパートをまとめてよい拍の時刻のずれ（ms）
KICK_W = 1.0                 # 位相を測る強さに足すキック（ドラムの 150Hz まで）の重み＝拍の表と裏をキックで決める
SAME_TEMPO = 0.0015          # 今の BPM（倍・半分）とこれ以内の区分は同じテンポ
# 候補を継ぐ
BLEND_STEP = 0.5      # 選ぶ刻み（秒）
BLEND_WIN = 10.0      # 打点の強さをそろえる幅（秒）
BLEND_PEN = 1.0       # 継ぎ目 1 つの罰（位相の点×秒）
BLEND_MS = 12.0       # この ms より離れた拍どうしは継がない
# なめらかに拍を追う（継いだ目盛りが跳ぶ曲の逃げ道）
SMOOTH_UP = 4            # 時刻の細かさ（打点の強さのコマの何分の 1 か）
SMOOTH_RANGE = (0.85, 1.17)   # 今の BPM の周りで許す拍の間
SMOOTH_LAM, SMOOTH_MU = 400.0, 20.0   # 隣との間の比の対数の 2 乗の罰・今の BPM からの離れの罰
SMOOTH_FIT = 4           # 拍の時刻をならす幅（前後の拍の数）
SMOOTH_MERGE = 8.0       # テンポパートをまとめるずれ（ms・細かくすると 300 個近くになった）
JUMP, JUMP_MAX = 0.08, 3      # 隣の拍との間の比（対数）がこれより大きい所を跳びと数え、この数以上ならなめらかな方を使う


# ---------------------------------------------------------------- 音と打点の強さ


def _flat(e):
    k = max(3, int(FPS) | 1)
    return np.maximum(e - np.convolve(e, np.ones(k) / k, mode='same'), 0)


def _norm(e):
    f = _flat(e)
    pos = f[f > 0]
    s = np.percentile(pos, 95) if len(pos) else 1.0
    return f / max(float(s), 1e-9)


def _agc(x, sec=AGC_SEC, floor=AGC_FLOOR):
    """静かな所（ピアノだけの前奏など）でも拍が見えるよう、前後 sec 秒の 90 パーセンタイルの山で割る（全体の floor 倍より小さくはしない）"""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    k = max(3, int(sec * FPS))
    loc = uniform_filter1d(maximum_filter1d(x, size=max(3, int(0.5 * FPS))), size=k)
    g = np.percentile(x[x > 0], 95) if (x > 0).any() else 1.0
    return x / np.maximum(loc, floor * g)


def load_stems(stems):
    """分けた音 → {drums・bass・other: 波形（SR・モノラル）}（3 つを同時に読む）"""
    import librosa
    from concurrent.futures import ThreadPoolExecutor
    names = ('drums', 'bass', 'other')
    with ThreadPoolExecutor(3) as ex:
        ys = dict(zip(names, ex.map(lambda n: librosa.load(str(Path(stems) / f'{n}.flac'), sr=SR, mono=True)[0], names)))
    n = min(len(v) for v in ys.values())
    return {k: v[:n] for k, v in ys.items()}


def envelopes(ys):
    """波形 → (打点の強さ（ドラム＋0.5×ベース＋0.7×ほか）, それにキックを足した物＝位相を測る用)"""
    import librosa
    from concurrent.futures import ThreadPoolExecutor
    f = lambda y, **k: _norm(librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP, **k))
    f(ys['drums'][:SR * 2])   # numba の準備を先に 1 回（同時に始めると同じ準備を何度もする）
    with ThreadPoolExecutor(4) as ex:
        d, b, o, k = (ex.submit(f, ys['drums']), ex.submit(f, ys['bass']), ex.submit(f, ys['other']),
                      ex.submit(f, ys['drums'], fmax=150, n_mels=16))
        env = d.result() + 0.5 * b.result() + 0.7 * o.result()
        kick = k.result()[:len(env)]
    return env, env + KICK_W * np.r_[kick, np.zeros(len(env) - len(kick))]


def tmap_beats(tm, lead, dur):
    """目盛り → 拍の時刻（元の音源の秒・拍 0 から曲の終わりの 1 拍先まで）"""
    t = tm.sec(np.arange(0, 20001, dtype=float)) - lead
    return t[:int(np.searchsorted(t, dur + 1, side='right')) + 1]


# ---------------------------------------------------------------- 拍を追うやり方（録音が揺れる曲に強い）

def tempo_path(env, bpm0):
    bpms = bpm0 * np.exp(np.linspace(np.log(1 - RANGE), np.log(1 + RANGE), 241))
    W, S = int(WIN * FPS), int(STEP * FPS)
    han = np.hanning(W)
    t = np.arange(W) / FPS
    basis = [np.exp(-2j * np.pi * np.outer(bpms * h / 60.0, t)) for h in (1, 2, 4)]
    cent, M, Q = [], [], []
    for s in range(0, max(1, len(env) - W + 1), S):
        seg = env[s:s + W]
        if len(seg) < W:
            break
        seg = seg * han
        tot = seg.sum()
        if tot < 1e-6:
            sc = np.ones(len(bpms))
        else:
            sc = sum(np.abs(b @ seg) for b in basis) / tot
            sc = sc / np.median(sc)
        cent.append((s + W / 2) / FPS)
        M.append(sc)
        Q.append(float(sc.max()))
    M = np.array(M)
    L = np.log(M)
    lb = np.log(bpms)
    D = LAM * 100 * np.abs(lb[:, None] - lb[None, :])
    dp = L[0].copy()
    bp = np.zeros(M.shape, int)
    idx = np.arange(len(bpms))
    for i in range(1, len(M)):
        cand = dp[None, :] - D
        bp[i] = np.argmax(cand, axis=1)
        dp = cand[idx, bp[i]] + L[i]
    path = np.zeros(len(M), int)
    path[-1] = int(np.argmax(dp))
    for i in range(len(M) - 1, 0, -1):
        path[i - 1] = bp[i, path[i]]
    return np.array(cent), bpms[path], np.array(Q)


def track(tenv, genv, cent, tb):
    """拍を追う（tenv＝局所のそろえをした強さ）。拍ごとに ±SNAP の一番強い打点へ寄せる。
    戻り値: 時刻・重み（全体のそろえの強さ genv から＝静かな所の拍は当てはめに効かない）"""
    import librosa
    ft = np.arange(len(tenv)) / FPS
    per_frame = np.interp(ft, cent, tb)
    _, beats = librosa.beat.beat_track(onset_envelope=tenv, sr=SR, hop_length=HOP, bpm=per_frame, tightness=TIGHT,
                                       trim=False, units='frames')
    r = int(SNAP * FPS)
    t, s = [], []
    for f in beats:
        a, b = max(0, f - r), min(len(tenv), f + r + 1)
        i = a + int(np.argmax(tenv[a:b]))
        t.append(i / FPS)
        s.append(float(genv[max(0, i - 2):i + 3].max()))
    t, s = np.array(t), np.array(s)
    pos = s[s > 0]
    ref = np.percentile(pos, 50) if len(pos) else 1.0
    w = np.clip(s / max(ref, 1e-9), 0, 1.5) ** 2
    return t, w


def recount(t, w, strong=W_STRONG, gap=GAP_BEATS, tol=RECOUNT_TOL):
    """拍の番号（追った拍の順）を、静かな所（強い拍が gap 拍以上続けて無い所）の前後の測れたテンポから数え直す。
    追った拍の数が前後のテンポから決まる数と tol 拍より違えば、前後のテンポの数（整数）にする。戻り値: 番号・直した所"""
    K = len(t)
    n = np.arange(K).astype(float)
    st = np.nonzero(w >= strong)[0]
    fixes = []
    if len(st) < 4:
        return n, fixes
    shift = 0
    for i in range(1, len(st)):
        a, b = st[i - 1], st[i]
        if b - a < gap:
            continue
        pa = st[max(0, i - 9):i]
        pb = st[i:i + 9]
        per = []
        for q in (pa, pb):
            if len(q) >= 3:
                per.append((t[q[-1]] - t[q[0]]) / (q[-1] - q[0]))
        if not per:
            continue
        p = float(np.mean(per))
        est = (t[b] - t[a]) / p
        if abs((b - a) - est) > tol:
            d = int(round(est)) - int(b - a)
            if d:
                shift += d
                fixes.append({'sec': round(float(t[a]), 2), 'to_sec': round(float(t[b]), 2), 'tracked': int(b - a), 'est': round(float(est), 2), 'shift': d})
        n[b:] = np.arange(b, K) + shift
    return n, fixes


def bar_phase(ys, beats, num, win=32):
    """小節の頭の位置（拍の番号 num の 4 で割った余り）を和音の変わり目（other＋bass のクロマ）で。戻り値: 拍ごとの位置（窓の多数決）と確かさ"""
    import librosa
    C = librosa.feature.chroma_cqt(y=ys['other'] + ys['bass'], sr=SR, hop_length=HOP * 4)
    fr = np.clip(np.round(beats * FPS / 4).astype(int), 0, C.shape[1] - 1)
    cols = []
    for i in range(len(fr)):
        e = fr[i + 1] if i + 1 < len(fr) else fr[i] + 1
        cols.append(C[:, fr[i]:max(fr[i] + 1, e)].mean(axis=1))
    Cb = np.stack(cols, axis=1)
    Cb = Cb / (np.linalg.norm(Cb, axis=0, keepdims=True) + 1e-9)
    chg = np.r_[0, 1 - np.sum(Cb[:, 1:] * Cb[:, :-1], axis=0)]
    K = len(beats)
    md = np.asarray(num).astype(int) % 4
    ph = np.zeros(K, int)
    conf = np.zeros(K)
    for k in range(K):
        a, b = max(0, k - win // 2), min(K, k + win // 2)
        v = np.array([chg[a:b][md[a:b] == r].mean() if (md[a:b] == r).any() else 0 for r in range(4)])
        ph[k] = int(np.argmax(v))
        srt = np.sort(v)
        conf[k] = float((srt[-1] - srt[-2]) / (srt[-1] + 1e-9))
    return ph, conf


def _seg_costs(n, y, w):
    """区分 [i, j) の直線の重み付き二乗誤差（ms²）を前もって足し込んだ表から O(1) で"""
    cs = lambda a: np.r_[0, np.cumsum(a)]  # noqa: E731
    yy = y * 1000.0
    return cs(w), cs(w * n), cs(w * n * n), cs(w * yy), cs(w * n * yy), cs(w * yy * yy)


def _sse(C, m, j):
    """区分 [i, j)（i＝0〜m−1 の全部）の直線の誤差"""
    W, Sn, Snn, Sy, Sny, Syy = (c[j] - c[:m] for c in C)
    with np.errstate(divide='ignore', invalid='ignore'):
        mn, my = Sn / W, Sy / W
        vn = Snn - W * mn * mn
        cny = Sny - W * mn * my
        vy = Syy - W * my * my
        v = np.maximum(0.0, vy - np.where(vn > 1e-12, cny * cny / vn, 0.0))
    return np.where(W <= 1e-12, 0.0, v)


def dp_breaks(n, y, w, okbar, p_seg, p_bar=P_BAR, minlen=MIN_SEG):
    """つながりを見ない区分（直線ごと）の DP。点 0 は拍 0 の固定点。戻り値: 区分の頭の点の添え字"""
    C = _seg_costs(n, y, w)
    N = len(n)
    F = np.full(N + 1, np.inf)
    F[0] = 0.0
    prev = np.zeros(N + 1, int)
    pen = p_seg + np.where(np.asarray(okbar, bool), 0.0, p_bar)   # 折れ目の罰（小節の頭でなければ足す・頭の区分は無し・終わりが短すぎる所は不可）
    pen[max(1, N - minlen + 1):] = np.inf
    pen[0] = 0.0
    for j in range(minlen, N + 1):
        m = j - minlen + 1
        c = F[:m] + _sse(C, m, j) + pen[:m]
        i = int(np.argmin(c))
        F[j], prev[j] = c[i], i
    out, j = [], N
    while j > 0:
        i = prev[j]
        out.append(i)
        j = i
    return sorted(out)[1:]


def _design(n, breaks):
    """つながった折れ線: y = y0 + Σ p_j × (区分 j の中で進んだ拍の数)。breaks は拍の番号"""
    edges = [0.0] + list(breaks) + [np.inf]
    X = np.zeros((len(n), len(edges) - 1))
    for j in range(len(edges) - 1):
        X[:, j] = np.clip(n - edges[j], 0, edges[j + 1] - edges[j])
    return X


def fit_cont(n, y, w, y0, breaks, iters=4):
    """拍 0 を y0 に固定したつながった折れ線を Huber の重みで当てはめる。戻り値: (区分ごとの 1 拍の秒, 重み×ms² の合計, 残差)"""
    X = _design(n, breaks)
    wr = w.copy()
    for _ in range(iters):
        sw = np.sqrt(wr)
        p, *_ = np.linalg.lstsq(X * sw[:, None], (y - y0) * sw, rcond=None)
        r = (X @ p + y0 - y)
        a = np.abs(r)
        wr = w * np.where(a <= HUBER, 1.0, HUBER / np.maximum(a, 1e-9))
    r_ms = r * 1000.0
    a = np.abs(r_ms)
    h = HUBER * 1000.0
    cost = float(np.sum(w * np.where(a <= h, a * a, 2 * h * a - h * h)))
    return p, cost, r


def select(n, y, w, y0, okbar_of, p_seg, p_bar=P_BAR):
    """DP の折れ目 → つながった形で罰に見合わない折れ目を外す → 前後 6 拍で動かして良い所へ"""
    m = w > 0
    okb = np.array([okbar_of(v) for v in n])
    nn = np.r_[0.0, n[m]]
    yy = np.r_[y0, y[m]]
    ww = np.r_[1e4, w[m]]
    ok = np.r_[True, okb[m]]
    bi = dp_breaks(nn, yy, ww, ok, p_seg, p_bar)
    breaks = [float(nn[i]) for i in bi]

    def total(br):
        _, c, _ = fit_cont(n, y, w, y0, br)
        return c + len(br) * p_seg + sum(0 if okbar_of(b) else p_bar for b in br)

    cur = total(breaks)
    while breaks:   # 外す
        best = None
        for i in range(len(breaks)):
            br = breaks[:i] + breaks[i + 1:]
            c = total(br)
            if best is None or c < best[0]:
                best = (c, br)
        if best[0] <= cur:
            cur, breaks = best
        else:
            break
    for _ in range(2):   # 動かす
        for i in range(len(breaks)):
            lo = breaks[i - 1] + MIN_SEG if i > 0 else MIN_SEG
            hi = breaks[i + 1] - MIN_SEG if i + 1 < len(breaks) else n.max() - MIN_SEG
            for d in range(-6, 7):
                b = breaks[i] + d
                if d == 0 or not (lo <= b <= hi):
                    continue
                br = breaks[:i] + [b] + breaks[i + 1:]
                c = total(br)
                if c < cur - 1e-6:
                    cur, breaks = c, br
    return breaks


def follow(env, tenv, ys, bpm0, lead):
    """拍を追うやり方 → 細かさ（P_SEGS）ごとの目盛り [TempoMap]（無音追加は今のまま）"""
    cent, tb, _ = tempo_path(tenv, bpm0)
    t, w = track(tenv, env, cent, tb)
    y = t - LEAD_BIAS
    num, _ = recount(t, w)
    # 拍の番号の起点: 最初の確かな拍の所で今の目盛り（1 つの BPM・拍 0＝無音追加）の番号に合わせる（テンポが一定の曲は今と同じ番号）
    st = np.nonzero(w >= W_STRONG)[0]
    first = st[:8] if len(st) else np.arange(min(8, len(t)))
    n = num + int(round(float(np.median((y[first] + lead) * bpm0 / 60.0 - num[first]))))
    keep = n >= 1   # 拍 0 より前（無音追加の中）に来た拍は使わない
    t, w, y, n = t[keep], w[keep], y[keep], n[keep]
    if len(t) < 2 * MIN_SEG:
        return []
    ph, _ = bar_phase(ys, t, n)
    okbar = lambda b: int(round(b)) % 4 == ph[int(np.clip(np.searchsorted(n, b), 0, len(t) - 1))]
    out = []
    for ps in P_SEGS:
        br = select(n, y, w, -lead, okbar, p_seg=ps)
        p, _, _ = fit_cont(n, y, w, -lead, br)
        out.append(TempoMap(round(60.0 / float(p[0]), 3), [{'beat': float(b), 'bpm': round(60.0 / float(q), 3)} for b, q in zip(br, p[1:])]))
    return out


# ---------------------------------------------------------------- 段差と坂のやり方
# 手元のランク譜面で、テンポが段・坂で変わる曲は拍を追う所（裏拍・半拍ずれ）が崩れ、探す幅 ±12% にも収まらなかった。そこで拍を 1 つずつ追わずに、
# ①1 オクターブに畳んだ広い範囲のテンポの道（倍・半分は同じ系統・大きな跳びは一定の罰）→ ②平らな所ごとに一定の BPM と拍の位相を位相の合い方で
# 当てはめる → ③境目は「段」（短いつなぎのパートで位相を合わせる）か「坂」（道のテンポを積分した拍ごとのパート）の良い方 → ④区分ごとに、位相の
# 合い方が今の 1 つの BPM より良くなければ戻す

def fold_path(env, bpm0, weak=0.15):
    """1 オクターブに畳んだテンポの道（Viterbi・円）。戻り値: 窓の中央の拍の時刻・ほどいた log2(BPM)・窓の強さ（中央値との比）"""
    nb = SW_BINS
    lb = math.log2(bpm0) + np.arange(nb) / nb - 0.5
    bpms = 2.0 ** lb
    W, S = int(SW_WIN * FPS), int(SW_HOP * FPS)
    t = np.arange(W) / FPS
    han = np.hanning(W)
    starts = list(range(0, max(1, len(env) - W + 1), S))
    X = np.stack([env[s:s + W] * han for s in starts], axis=1)
    tot = X.sum(axis=0)
    sc = np.zeros((nb, len(starts)))
    for h in (1, 2, 4):
        B = np.exp(-2j * np.pi * np.outer(bpms * h / 60.0, t))
        sc += np.abs(B @ X)
    sc = sc / np.maximum(tot, 1e-9)
    L = np.log(np.maximum(sc, 1e-12) / np.maximum(np.median(sc, axis=0, keepdims=True), 1e-12))
    mt = float(np.median(tot[tot > 0])) if (tot > 0).any() else 1.0
    L[:, tot < weak * mt] = 0.0
    L -= SW_PRIOR * np.abs(np.arange(nb) / nb - 0.5)[:, None]
    idx = np.arange(nb)
    d = np.abs(idx[:, None] - idx[None, :])
    d = np.minimum(d, nb - d)
    pct = d * (100.0 * math.log(2) / nb)
    D = np.where(pct <= SW_SMALL, SW_A * pct, SW_J + SW_A * SW_SMALL)
    dp = L[:, 0].copy()
    bp = np.zeros((len(starts), nb), np.int32)
    for i in range(1, len(starts)):
        cand = dp[None, :] - D
        bp[i] = np.argmax(cand, axis=1)
        dp = cand[idx, bp[i]] + L[:, i]
    path = np.zeros(len(starts), int)
    path[-1] = int(np.argmax(dp))
    for i in range(len(starts) - 1, 0, -1):
        path[i - 1] = bp[i, path[i]]
    lp = lb[path]
    lu = lp.copy()
    for i in range(1, len(lu)):
        lu[i] = lu[i - 1] + ((lp[i] - lp[i - 1] + 0.5) % 1.0 - 0.5)
    cent = (np.array(starts) + W / 2) / FPS - LEAD_BIAS
    return cent, lu, tot / mt


def find_flats(lu, tol=FLAT_TOL, min_sec=FLAT_MIN):
    """平らな所（道のテンポが中央値から tol 以内で min_sec 以上続く所）→ [(窓の頭, 窓の終わり)]"""
    tl = math.log2(1 + tol)
    runs, i, n = [], 0, len(lu)
    while i < n:
        j = i + 1
        med = lu[i]
        while j < n and abs(lu[j] - med) <= tl:
            j += 1
            if (j - i) % 4 == 0:
                med = float(np.median(lu[i:j]))
        runs.append((i, j))
        i = j
    keep = [(a, b) for a, b in runs if (b - a) * SW_HOP >= min_sec]
    out = []
    for a, b in keep:
        if out and abs(np.median(lu[a:b]) - np.median(lu[out[-1][0]:out[-1][1]])) <= tl:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def _zs(x, tau, b):
    return [np.sum(x * np.exp(-2j * np.pi * h * (b / 60.0) * tau)) for h, _ in HARM]


def _lock_of(zs, phi):
    return sum(w * np.real(z * np.exp(2j * np.pi * h * phi)) for (h, w), z in zip(HARM, zs))


def fit_grid(x, tau, b0, span=0.012):
    """一定のテンポの目盛り（BPM と拍の位相）を、位相の合い方（倍音 1・2・4 の重み付き）で当てはめる。拍＝(k + φ)×60/BPM。
    戻り値: BPM・φ・点数（Σx で割った値）"""
    m = x > 0
    x, tau = x[m], tau[m]
    if len(x) < 8:
        return b0, 0.0, 0.0
    tot = float(x.sum())

    def coh(bs):
        out = np.zeros(len(bs))
        for c in range(0, len(bs), 16):
            ph = np.outer(bs[c:c + 16] / 60.0, tau)
            for h, w in HARM:
                out[c:c + 16] += w * np.abs(np.exp(-2j * np.pi * h * ph) @ x)
        return out

    bs = b0 * np.exp(np.linspace(-span, span, 121))
    b = float(bs[int(np.argmax(coh(bs)))])
    bs = b * np.exp(np.linspace(-2.5 * span / 120, 2.5 * span / 120, 41))
    b = float(bs[int(np.argmax(coh(bs)))])
    zs = _zs(x, tau, b)
    phis = np.arange(1000) / 1000.0
    sc = _lock_of(zs, phis)
    i = int(np.argmax(sc))
    return b, float(phis[i]), float(sc[i] / tot)


def grid_beats(b, phi, lo, hi):
    p = 60.0 / b
    k0, k1 = math.ceil(lo / p - phi - 1e-9), math.floor(hi / p - phi + 1e-9)
    return (np.arange(k0, k1 + 1) + phi) * p


def lock_score(beats, x, tau, lo=-1e9, hi=1e9, harm=HARM):
    """拍の時刻の並び → 位相の点数（拍の間は線形・Σx で割る）と Σx"""
    beats = np.asarray(beats)
    if len(beats) < 2:
        return 0.0, 0.0
    m = (tau >= max(lo, beats[0])) & (tau <= min(hi, beats[-1]))
    if not m.any():
        return 0.0, 0.0
    X = np.interp(tau[m], beats, np.arange(len(beats)))
    xs = x[m]
    s = sum(w * np.sum(xs * np.cos(2 * np.pi * h * X)) for h, w in harm)
    tot = float(xs.sum())
    return (float(s) / tot if tot > 1e-9 else 0.0), tot


def ramp_beats(ta, tb, cent, bpm_path, ref=None):
    """坂: ta から tb まで、道のテンポを積分して拍を並べる（拍の数は整数・tb にちょうど届くよう伸び縮み）。ta・tb を含む。
    ref＝両端の区分の BPM の平均（道の高さ＝倍・半分をそれにそろえる）"""
    ts = np.arange(ta, tb + 1e-9, 0.005)
    if len(ts) < 2:
        return np.array([ta, tb])
    r = np.interp(ts, cent, bpm_path) / 60.0
    if ref:
        r = r * 2.0 ** round(math.log2(ref / 60.0 / float(np.mean(r))))
    ph = np.r_[0.0, np.cumsum((r[1:] + r[:-1]) / 2 * np.diff(ts))]
    ph = ph * ((tb - ta) / (ts[-1] - ta) if ts[-1] > ta else 1.0)
    n = max(1, int(round(ph[-1])))
    ph = ph * (n / ph[-1]) if ph[-1] > 0 else ph
    out = np.interp(np.arange(n + 1), ph, ts)
    out[0], out[-1] = ta, tb
    return out


def _join(gA, gB, tA, tB, x, tau, cent, bpm_path, floor_t):
    """区分 A（目盛り gA=(BPM, φ)・当てはめた所の終わり tA）と区分 B（gB・始まり tB）のつなぎ。段と坂の候補から位相の点数の良い物を。
    戻り値: (A の最後の拍の時刻 τa, つなぎの中の拍（τa・τb を含まない）, B の最初の拍の時刻 τb, 種類)"""
    pA, pB = 60.0 / gA[0], 60.0 / gB[0]
    pm = (pA + pB) / 2
    z0, z1 = min(tA, tB) - 2 * pA, max(tA, tB) + 2 * pB
    a_all = grid_beats(gA[0], gA[1], max(floor_t + pA, z0 - 8 * pA), z1 + 4 * pA)
    b_all = grid_beats(gB[0], gB[1], z0 - 4 * pB, z1 + 8 * pB)
    best = None

    def seq(ta, mid, tb):
        a = a_all[a_all <= ta + 1e-9]
        b = b_all[b_all >= tb - 1e-9]
        return np.r_[a, mid, b]

    # 段: A の拍 τa の後に B の拍 τb（間は等しい間隔のつなぎ）
    for ta in a_all[(a_all >= z0) & (a_all <= z1)]:
        nb_ = b_all[b_all > ta + 0.4 * pm]
        if not len(nb_):
            continue
        tb = float(nb_[0])
        m = max(1, int(round((tb - ta) / pm)))
        mid = ta + (tb - ta) * np.arange(1, m) / m
        s, _ = lock_score(seq(ta, mid, tb), x, tau, z0, z1)
        if best is None or s > best[0]:
            best = (s, float(ta), mid, tb, 'step')
    # 坂: 当てはめた所の端の近く（前後 3 拍）どうしを、道のテンポでつなぐ
    if tB - tA >= 3.0 and abs(math.log(gB[0] / gA[0])) >= 0.01:
        ca = a_all[np.argsort(np.abs(a_all - tA))[:7]]
        cb = b_all[np.argsort(np.abs(b_all - tB))[:7]]
        for ta in ca:
            for tb in cb:
                if tb - ta < 2 * pm:
                    continue
                rb = ramp_beats(float(ta), float(tb), cent, bpm_path, ref=math.sqrt(gA[0] * gB[0]))
                s, _ = lock_score(seq(ta, rb[1:-1], tb), x, tau, z0, z1)
                if best is None or s > best[0] + 0.005:
                    best = (s, float(ta), rb[1:-1], float(tb), 'ramp')
    if best is None:
        return None
    return best[1], best[2], best[3], best[4]


def assemble(pieces, x, tau, dur, cent, bpm_path):
    """区分の目盛りとつなぎ → 拍の時刻の並び（拍 0 は 0 秒以前の最初の拍＝無音追加はその分）と、つなぎの種類"""
    g0 = pieces[0]
    p0 = 60.0 / g0['b']
    beats = list(grid_beats(g0['b'], g0['phi'], -p0 + 1e-6, 1e-6)[:1])
    joins = []
    cur_lo = beats[0]
    for j in range(len(pieces) - 1):
        A, B = pieces[j], pieces[j + 1]
        r = _join((A['b'], A['phi']), (B['b'], B['phi']), A['t1'], B['t0'], x, tau, cent, bpm_path, cur_lo)
        if r is None:
            continue
        ta, mid, tb, kind = r
        a = grid_beats(A['b'], A['phi'], cur_lo + 1e-6, ta + 1e-6)
        beats += list(a) + list(mid)
        beats.append(tb)
        cur_lo = tb
        A['_g'], B['_g'] = True, True
        joins.append({'t': round(ta, 2), 'kind': kind, 'n': len(mid) + 1})
        pieces[j + 1]['_start'] = tb
    last = pieces[-1]
    beats += list(grid_beats(last['b'], last['phi'], cur_lo + 1e-6, dur + 60.0 / last['b']))
    beats = np.array(beats)
    keep = np.r_[True, np.diff(beats) > 1e-3]
    return beats[keep], joins


def beats_to_parts(beats, merge_ms=MERGE_MS):
    """拍の時刻 → [(拍の番号, BPM)]（同じ間隔が続く所は 1 つ・拍の時刻のずれが merge_ms 以内ならまとめる）"""
    out, s, K = [], 0, len(beats) - 1
    while s < K:
        e = s + 1
        while e < K:
            P = (beats[e + 1] - beats[s]) / (e + 1 - s)
            dev = np.abs(beats[s:e + 2] - (beats[s] + P * np.arange(e + 2 - s))).max()
            if dev * 1000 > merge_ms:
                break
            e += 1
        P = (beats[e] - beats[s]) / (e - s)
        out.append((s, 60.0 / P))
        s = e
    merged = []
    for b, v in out:
        if merged and abs(v / merged[-1][1] - 1) < 1e-5:
            continue
        merged.append((b, v))
    return merged


def steps(env, tenv, bpm0, lead0, dur):
    """段差と坂のやり方 → 拍の時刻の並び（元の音源の秒・頭は 0 秒以前の最後の拍）。env＝キックも足した打点の強さ・tenv＝局所をそろえた強さ"""
    tau = np.arange(len(env)) / FPS - LEAD_BIAS
    cent, lu, _ = fold_path(tenv, bpm0)
    pieces, half = [], SW_WIN / 4
    for a, b in find_flats(lu):
        t0, t1 = cent[a] - half, cent[b - 1] + half
        if t1 - t0 < 3.0:
            continue
        m = (tau >= t0) & (tau < t1)
        b_init = float(2 ** np.median(lu[a:b]))
        b_init *= 2.0 ** -round(math.log2(b_init / bpm0))   # 今の BPM の高さ（倍・半分）に畳む＝拍の表裏はこの高さで決める
        bb, phi, _ = fit_grid(env[m], tau[m], b_init)
        bc = bpm0 * 2 ** round(math.log2(bb / bpm0))
        phic = (-lead0 * bc / 60.0) % 1.0   # 今の目盛りの拍＝−無音追加 + k×60/BPM
        sc_c, _ = lock_score(grid_beats(bc, phic, t0 - 1, t1 + 1), env, tau, t0, t1)
        sc_n, _ = lock_score(grid_beats(bb, phi, t0 - 1, t1 + 1), env, tau, t0, t1)
        rev = sc_n < sc_c + LOCK_GAIN   # 今の 1 つの BPM より良くなければ戻す
        pieces.append({'t0': float(t0), 't1': float(t1), 'b': bc if rev else bb, 'phi': phic if rev else phi, 'reverted': rev, 'bc': bc, 'phic': phic})
    if not any(not p['reverted'] and abs(p['b'] / p['bc'] - 1) >= SAME_TEMPO for p in pieces):
        # テンポの変わる区分が無い曲（段差だけ）: 区分の位相の曲全体で共通のずれを消して今の無音追加に合わせ（遊んで確かめてある・位相だけを動かすと
        # ラテンの裏のキック等に乗る）、残る跳びのうち 1/4 拍の倍数（裏の打ち方の取り違え）も今の位相へ戻す
        ds = [((p['phi'] - p['phic']) + 0.5) % 1.0 - 0.5 for p in pieces]
        ws = [p['t1'] - p['t0'] for p in pieces]
        o = np.argsort(ds)
        g = float(np.array(ds)[o][np.searchsorted(np.cumsum(np.array(ws)[o]), sum(ws) / 2)]) if pieces else 0.0
        for p, d in zip(pieces, ds):
            e = ((d - g) + 0.5) % 1.0 - 0.5
            if p['reverted'] or abs(e) < 0.03 or abs(e * 4 - round(e * 4)) < 0.08:
                p.update(b=p['bc'], phi=p['phic'], reverted=True)
            else:
                p.update(phi=(p['phic'] + e) % 1.0)
    merged = []
    for p in pieces:   # 同じ目盛りに戻った隣どうしはまとめる
        q = merged[-1] if merged else None
        if q and abs(p['b'] / q['b'] - 1) < 1e-6 and abs(((p['phi'] - q['phi']) + 0.5) % 1 - 0.5) < 1e-3:
            q['t1'] = p['t1']
            continue
        merged.append(dict(p))
    pieces = merged or [{'t0': 0.0, 't1': dur, 'b': bpm0, 'phi': (-lead0 * bpm0 / 60.0) % 1.0}]
    beats, _ = assemble(pieces, env, tau, dur, cent, 2.0 ** lu)
    while beats[0] > 1e-9:   # 拍 0 は 0 秒以前の最後の拍（無音追加＝0〜1 拍）
        beats = np.r_[beats[0] - (beats[1] - beats[0]), beats]
    while len(beats) > 2 and beats[1] <= 1e-9:
        beats = beats[1:]
    parts = beats_to_parts(beats)   # テンポパートにした後の拍（2ms まで丸める）で比べる・継ぐ
    return tmap_beats(TempoMap(parts[0][1], [{'beat': float(b), 'bpm': round(v, 4)} for b, v in parts]), -float(beats[0]), dur)


# ---------------------------------------------------------------- 候補の目盛りを時間ごとに継ぐ
# 段差のやり方が前半で良く、拍を追うやり方が後半で良い曲があった。位相の点の良い方を時間ごとに選ぶ（Viterbi）。移れるのは 2 つの目盛りの拍が
# ほぼ重なる所だけ＝継ぎ目で拍が跳ばない・半拍ずれた目盛りへは移れない

def blend_path(grids, x, tau):
    """候補の目盛り（拍の時刻の並び）の list と打点の強さ → 選んだ候補の番号（BLEND_STEP ごと）・刻みの時刻・候補ごとの点（同じ刻み）"""
    from scipy.ndimage import uniform_filter1d
    nb = max(1, int(math.ceil((tau[-1] - tau[0]) / BLEND_STEP)))
    ix = np.minimum(((tau - tau[0]) / BLEND_STEP).astype(int), nb - 1)
    mass = np.bincount(ix, x, nb)
    k = max(1, int(round(BLEND_WIN / BLEND_STEP)))
    loc = uniform_filter1d(mass, k, mode='nearest')
    loc = np.maximum(loc, 0.05 * max(float(np.median(loc)), 1e-9))
    pts = []
    for g in grids:
        X = np.interp(tau, g, np.arange(len(g)))
        num = np.bincount(ix, x * sum(w * np.cos(2 * np.pi * h * X) for h, w in HARM), nb)
        num[np.bincount(ix, (tau < g[0]) | (tau > g[-1]), nb) > 0] = 0.0
        pts.append(num / loc * BLEND_STEP)
    pts = np.array(pts)
    t = tau[0] + (np.arange(nb) + 0.5) * BLEND_STEP
    K = len(grids)
    near = np.zeros((K, nb))   # 刻みごとの、候補の一番近い拍の時刻
    for i, g in enumerate(grids):
        near[i] = g[np.clip(np.searchsorted(g, t), 0, len(g) - 1)]
    back = np.zeros((K, nb), int)
    cur = pts[:, 0].copy()
    for q in range(1, nb):
        nxt = np.empty(K)
        for j in range(K):
            c = []
            for i in range(K):
                if i == j:
                    c.append(cur[i])
                    continue
                gi, r = grids[i], near[j, q]
                m = int(np.clip(np.searchsorted(gi, r), 1, len(gi) - 1))
                d = min(abs(gi[m] - r), abs(gi[m - 1] - r)) * 1000
                c.append(cur[i] - BLEND_PEN - 0.05 * d if d <= BLEND_MS else -1e9)
            b = int(np.argmax(c))
            back[j, q], nxt[j] = b, c[b] + pts[j, q]
        cur = nxt
    path = [int(np.argmax(cur))]
    for q in range(nb - 1, 0, -1):
        path.append(int(back[path[-1], q]))
    return np.array(path[::-1]), t, pts / BLEND_STEP


def blend_beats(grids, path, t):
    """選んだ候補どおりに拍の時刻をつなぐ → 拍の時刻・継ぎ目 [(秒, 前の候補, 後の候補, ずれ ms)]"""
    out, joins, cur = list(grids[path[0]]), [], int(path[0])
    for q in range(1, len(path)):
        j = int(path[q])
        if j == cur:
            continue
        g = grids[j]
        r = g[int(np.clip(np.searchsorted(g, t[q]), 0, len(g) - 1))]
        a = np.asarray(out)
        i = int(np.argmin(np.abs(a - r)))
        joins.append((round(float(r), 2), cur, j, round(float(a[i] - r) * 1000, 1)))
        out = out[:i] + [float(v) for v in g[g >= r - 1e-9]]
        cur = j
    return np.array(out), joins


# ---------------------------------------------------------------- なめらかに拍を追う
# 継いだ目盛りで 1 拍だけ 240 BPM・95 BPM になる曲があり（拍が半拍ぶん跳んで、後の 30 秒が裏になった）、生演奏でそれは起きない。
# 隣の拍との間の変わり方に罰を付けて、曲の全部を 1 本で追う

def jumps_of(beats):
    """拍の間が隣と急に変わる所の数"""
    return int((np.abs(np.diff(np.log(np.diff(beats)))) > JUMP).sum())


def _smooth_dp(x, p0, p1, lam, mu, pc):
    n, K = len(x), p1 - p0 + 1
    D, back = np.full((n, K), -1e18), np.zeros((n, K), np.int16)
    for t in range(n):
        for k in range(K):
            p = p0 + k
            if t < p:
                D[t, k], back[t, k] = x[t], -1
                continue
            best, j = -1e18, -1
            for q in range(max(0, k - 12), min(K, k + 13)):
                d = np.log((p0 + q) / p)
                v = D[t - p, q] - lam * d * d
                if v > best:
                    best, j = v, q
            c = np.log(p / pc)
            D[t, k], back[t, k] = best + x[t] - 1.0 - mu * c * c, j
    return D, back


_DP = None


def _dp():
    """_smooth_dp の Numba 版（使う時に準備する・2 回目からは控え）"""
    global _DP
    if _DP is None:
        import numba
        _DP = numba.njit(cache=True)(_smooth_dp)
    return _DP


def smooth_beats(env, bpm0):
    """打点の強さ env（FPS）→ 拍の時刻（音の秒・なめらか）"""
    env = np.asarray(env, float)
    m = np.convolve(env, np.ones(int(8 * FPS)) / int(8 * FPS), 'same')
    x = np.minimum(env / (m + 0.15 * env.mean() + 1e-9), 6.0)   # 静かな所も同じ重みで
    x = np.maximum(np.maximum(x, 0.7 * np.r_[0, x[:-1]]), 0.7 * np.r_[x[1:], 0])
    x = np.interp(np.arange(len(x) * SMOOTH_UP) / SMOOTH_UP, np.arange(len(x)), x)
    fps = FPS * SMOOTH_UP
    pc = 60 / bpm0 * fps
    p0, p1 = int(pc * SMOOTH_RANGE[0]), int(pc * SMOOTH_RANGE[1])
    D, back = _dp()(x, p0, p1, SMOOTH_LAM, SMOOTH_MU, pc)
    a = len(x) - int(pc)
    t, k = np.unravel_index(D[a:].argmax(), D[a:].shape)
    t, out = t + a, []
    while True:
        out.append(t / fps - LEAD_BIAS)
        j = back[t, k]
        if j < 0:
            break
        t, k = t - (p0 + k), j
    b = np.array(out[::-1])
    n = np.arange(len(b))
    fit = []
    for i in n:   # 1 打ごとの揺れ（±10ms ほど）をならす: 前後の拍に山形の重みで 2 次の線
        j = n[max(0, i - SMOOTH_FIT):i + SMOOTH_FIT + 1]
        w = 1 - np.abs(j - i) / (SMOOTH_FIT + 1)
        fit.append(np.polyfit(j - i, b[j], 2 if len(j) > 4 else 1, w=np.sqrt(w))[-1])
    return np.array(fit)


def head_beats(beats, phase):
    """拍 0 が音の頭より前で小節の頭になるように、前へ拍を足す・余りを切る。phase＝beats[0] の小節の中の位置（0〜3）"""
    p = float(np.median(np.diff(beats[:9])))
    k = max(0, int(np.ceil(beats[0] / p - 1e-9)))
    k += (phase - k) % 4
    return np.r_[beats[0] - p * np.arange(k, 0, -1), beats]


# ---------------------------------------------------------------- まとめ

def find(stems, bpm0, lead0, say=lambda s: None):
    """分けた音・今の 1 つの BPM と無音追加（秒）→ {'verdict': 'parts'（揺れに合わせた目盛りの方が良い）|'none', 'bpm', 'parts': [[拍, BPM]…],
    'lead_ms', 'scores': 位相の点 [今, 新しい目盛り], 'used': 使った候補の割合, 'jumps', 'off_ms': 今の目盛りから一番ずれる所（ms・拍 1 つ分の中で）,
    'off': [[元の音源の秒, ずれ ms]…]（8 秒ごと）, 'range': [一番遅い BPM, 一番速い BPM]（区分の長さ 4 拍以上）}"""
    bpm0, lead0 = float(bpm0), float(lead0)
    ys = load_stems(stems)
    env, x = envelopes(ys)
    say('打点の強さを測った')
    tenv, dur = _agc(env), len(env) / FPS
    tau = np.arange(len(env)) / FPS - LEAD_BIAS
    names, grids = ['一定'], [tmap_beats(TempoMap(bpm0), lead0, dur)]
    names.append('段差')
    grids.append(steps(x, tenv, bpm0, lead0, dur))
    say('段差・坂を探した')
    for ps, tm in zip(P_SEGS, follow(env, tenv, ys, bpm0, lead0)):
        names.append(f'追う{int(ps)}')
        grids.append(tmap_beats(tm, lead0, dur))
    say('拍を追った')
    path, t, _ = blend_path(grids, x, tau)
    beats, joins = blend_beats(grids, path, t)
    s0, s1 = lock_score(grids[0], x, tau)[0], lock_score(beats, x, tau)[0]
    used = {n: round(float((path == k).mean()), 3) for k, n in enumerate(names) if (path == k).any()}
    out = {'verdict': 'none', 'bpm': bpm0, 'parts': [], 'lead_ms': int(round(lead0 * 1000)), 'scores': [round(s0, 4), round(s1, 4)], 'used': used}
    if s1 < s0 + GAIN_SONG or not _better(beats, grids[0], x, tau, 60 / bpm0):
        return out
    jumps, merge = jumps_of(beats), MERGE_MS
    if jumps >= JUMP_MAX:   # 1 拍だけ 240 BPM 等になる（拍が半拍ぶん跳ぶ）＝生演奏では起きない → なめらかに追い直す
        say('拍が跳ぶので、なめらかに追い直す')
        b = smooth_beats(env, float(60 / np.median(np.diff(beats))))
        ph, _ = bar_phase(ys, b, np.arange(len(b)), win=2 * len(b))   # 小節の頭は曲の全部で 1 つ
        beats, merge = head_beats(b, int(-ph[0]) % 4), SMOOTH_MERGE
        out['used'], s1 = {'なめらか': 1.0}, lock_score(beats, x, tau)[0]
    parts = [[float(b), round(float(v), 3)] for b, v in beats_to_parts(beats - beats[0], merge)]
    lead_ms = int(round(float(-beats[0]) * 1000))
    bpm = round(float(60 / np.median(np.diff(beats))), 1)
    r = 2.0 ** ((math.log2(bpm / bpm0) + 0.5) % 1.0 - 0.5)
    if min(abs(math.log(r / 0.75)), abs(math.log(r * 0.75))) <= MAIN_CLASS:
        return dict(out, used=used, scores=[round(s0, 4), round(float(s1), 4)])
    off = offsets(grids[0], tmap_beats(TempoMap(bpm, [{'beat': b, 'bpm': v} for b, v in parts]), lead_ms / 1000, dur), dur)
    wide = [v for (b, v), (e, _) in zip(parts, parts[1:] + [[len(beats) - 1.0, 0]]) if e - b >= 4] or [v for _, v in parts]
    return dict(out, verdict='parts', bpm=bpm, parts=parts, lead_ms=lead_ms, scores=[round(s0, 4), round(float(s1), 4)], jumps=jumps,
                off=off, off_ms=max((abs(o) for _, o in off), default=0), range=[min(wide), max(wide)])


def _better(new, old, x, tau, per):
    """新しい拍 new が、一定の拍 old より本当に良いか: 無音追加を動かした一定の目盛りより GAIN_SONG 良く、半拍のずれを見ない点数でも GAIN_HALF 良い"""
    half = HARM[1:]
    slid = max(lock_score(old + c * per, x, tau)[0] for c in np.linspace(-SLIDE, SLIDE, 26))
    return (lock_score(new, x, tau)[0] >= slid + GAIN_SONG
            and lock_score(new, x, tau, harm=half)[0] >= lock_score(old, x, tau, harm=half)[0] + GAIN_HALF)


def mid_of(a, dur, every=8.0):
    """a 秒からの区切りの中央（秒）。曲の終わりをまたぐ区切りは、曲の終わりまでの中央"""
    return round(float(a + min(every, dur - a) / 2), 1)


def seconds_of(stems):
    """分けた音の長さ（秒・見出しだけ読む・読めなければ 0）"""
    import soundfile as sf
    try:
        return float(sf.info(str(Path(stems) / 'drums.flac')).duration)
    except (OSError, RuntimeError):
        return 0.0


def trim_off(d, dur):
    """控えの結果 d のずれの表の最後の点を、曲の終わりまでの中央に（2026-12-30 より前の控えは a+4 秒のままで、曲の長さ dur を超え得た。
    推定の答えは同じなので VER は上げない）。直してある物に掛けても同じ"""
    off = d.get('off')
    if off and off[-1][0] // 8 * 8 < dur:
        d['off'] = off[:-1] + [[mid_of(off[-1][0] // 8 * 8, dur), off[-1][1]]]
    return d


def offsets(old, new, dur, every=8.0):
    """今の 1 つの BPM の拍 old が、新しい目盛りの一番近い拍 new からどれだけずれるか（正＝今の拍が遅い）[[元の音源の秒, ms]…]（every 秒ごとの
    中央・最後の区切りは曲の終わりまでの中央）"""
    old = old[(old >= 0) & (old <= dur)]
    j = np.clip(np.searchsorted(new, old), 1, len(new) - 1)
    near = np.where(np.abs(new[j] - old) < np.abs(new[j - 1] - old), new[j], new[j - 1])
    out = []
    for a in np.arange(0, dur, every):
        m = (old >= a) & (old < a + every)
        if m.any():
            out.append([mid_of(a, dur, every), int(round(float(np.median(old[m] - near[m])) * 1000))])
    return out


# ---------------------------------------------------------------- 先に見る安い手がかり（曲の解析の中・元の音源だけ）

HINT_MIN = 0.13        # この伸びしろ以上の曲だけ、分けた音で推定する（手元の一定の曲 80 のうち越えるのは 11・テンポの変わる 10 曲はどれも 0.17 以上）
HINT_WIN = 6.0         # 窓（秒）
HINT_BEND = 0.03       # 窓の中で探すテンポの違い（±3%）


def hint(env, bpm, lead_ms, fps=FPS):
    """打点の強さ env（曲の解析の onset_env・打楽器成分）と今の目盛り → 所ごとに拍の位相とテンポを少し動かした時の、位相の点の伸びしろ（曲の平均）。
    テンポの変わらない曲は小さい。推定（find）が「付ける」になる見込みのない曲を先に外す（境は HINT_MIN）"""
    x = _norm(np.asarray(env, float))
    beat = (np.arange(len(x)) / fps - LEAD_BIAS + lead_ms / 1000) * bpm / 60
    W, S = int(HINT_WIN * fps), int(HINT_WIN / 2 * fps)
    bend = np.linspace(-HINT_BEND, HINT_BEND, 13)
    phis = np.arange(48) / 48
    rot = [np.exp(2j * np.pi * h * phis) for h, _ in HARM]
    gain = tot = 0.0
    for s in range(0, max(1, len(x) - W + 1), S):
        w, b = x[s:s + W], beat[s:s + W]
        m = w > 0
        w, b = w[m], b[m]
        if len(w) < 8:
            continue
        d = b - b.mean()
        best = -9.0
        for k in bend:
            zs = [np.sum(w * np.exp(-2j * np.pi * h * (b + k * d))) for h, _ in HARM]
            best = max(best, float(np.max(sum(c * np.real(z * r) for (_, c), z, r in zip(HARM, zs, rot)))))
        now = float(sum(c * np.sum(w * np.cos(2 * np.pi * h * b)) for h, c in HARM))
        gain, tot = gain + best - now, tot + float(w.sum())
    return gain / tot if tot > 0 else 0.0


# ---------------------------------------------------------------- 耳で確かめる音

def write_music(out, stems):
    """聞き比べの曲の音: 分けた音を足した物（元の音源と同じ時刻）の FLAC。クリックは画面が拍の時刻（beat_times）に鳴らす＝音量を別々に変えられる。
    一時ファイルに書いてから置き換える"""
    import os
    from concurrent.futures import ThreadPoolExecutor

    import soundfile as sf
    names = ('drums', 'bass', 'other', 'vocals')
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda k: sf.read(str(Path(stems) / f'{k}.flac'), dtype='float32', always_2d=True), names))
    sr, size = got[0][1], min(len(y) for y, _ in got)
    y = sum(y[:size] for y, _ in got) * 0.8
    top = float(np.abs(y).max())
    out = Path(out)
    tmp = out.with_name(f'{out.name}.{os.getpid()}.tmp')
    sf.write(str(tmp), y * (0.99 / top) if top > 0.99 else y, sr, format='FLAC', subtype='PCM_16')
    os.replace(tmp, out)


def beat_times(tempo, lead_ms, dur):
    """目盛り tempo（nlmf.TempoMap）の拍の時刻（元の音源の秒＝拍の時刻 − 無音追加）の並び。並びの番号＝拍の番号（4 の倍数が小節の頭）＝
    曲より前の拍（負の秒）も抜かない"""
    return [round(float(g), 4) for g in tmap_beats(tempo, lead_ms / 1000, dur) if g < dur]


# ---------------------------------------------------------------- 控え

def read(stems, bpm, lead_ms):
    """分けた音のフォルダの控え（tempo.json）→ 推定の結果（無い・今の分けた音の物でない・元にした目盛り（bpm・無音追加）が違えば None）"""
    from . import rhythm
    try:
        d = json.loads((Path(stems) / FILE).read_text(encoding='utf-8'))
        k = d['key']
        ok = (k['ver'] == VER and abs(k['bpm'] - float(bpm)) < 1e-6 and abs(k['lead_ms'] - lead_ms) < 0.6 and rhythm.same_src(k.get('src'), rhythm.stems_src(stems)))
        return trim_off(d, seconds_of(stems)) if ok else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def run(stems, bpm, lead_ms, say=lambda s: None):
    """推定して控える（もうあれば読むだけ）→ 結果"""
    from . import audio, rhythm
    d = read(stems, bpm, lead_ms)
    if d is None:
        t = time.time()
        key = {'ver': VER, 'bpm': float(bpm), 'lead_ms': lead_ms, 'src': rhythm.stems_src(stems)}
        d = dict(find(stems, bpm, lead_ms / 1000, say), key=key)
        d['took'] = round(time.time() - t, 1)
        audio.write_json(Path(stems) / FILE, d)
    return d


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    import warnings
    warnings.filterwarnings('ignore')
    ap = argparse.ArgumentParser(prog='tempo_find', description='テンポの揺れ・段差を見つけて目盛りにする')
    ap.add_argument('stems', help='分けた音のフォルダ（結果は tempo.json に控える）')
    ap.add_argument('--bpm', type=float, required=True, help='今の 1 つの BPM')
    ap.add_argument('--lead-ms', type=float, default=0, help='今の無音追加（ms）')
    a = ap.parse_args(argv)
    d = run(a.stems, a.bpm, int(round(a.lead_ms)), lambda s: print(s, flush=True))
    print(f'{d["verdict"]} BPM {d["bpm"]}・区分 {len(d["parts"])}・無音追加 {d["lead_ms"]} ms・位相の点 {d["scores"][0]:+.3f} → {d["scores"][1]:+.3f}・{d["took"]} 秒')


if __name__ == '__main__':
    main()
