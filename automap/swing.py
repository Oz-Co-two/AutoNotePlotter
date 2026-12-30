# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""ハネた曲（シャッフル）の見分けと、裏を 1/3 拍に置くための「名前の拍」（compose --swing・アプリの作り直しは必ず付ける・2026-12-28・
docs/開発メモ/音と曲の解析.md「打点の選び直し」）。

ドラムがハネている曲（judge＝打点の候補のドラムを 1/12 拍ごとに数える）だけに効く。ハネていない曲では何もしない。
**名前の拍**: 打点を選ぶ・リズムの型・くり返し・量の目安・手本の箱などは 1/4 拍の目盛りで動く（位置を 1/4 拍の升で引く所が多い）。そこで
compose の中では、ハネた裏を 1/4 拍の目盛りの名前で運ぶ: 本当の 1/3 拍＝名前の 1/4 拍・本当の 2/3 拍＝名前の 3/4 拍（拍の頭と半拍はそのまま・
間はまっすぐつなぐ＝どの拍も行って戻せる・real／name）。秒は本当の拍から（Tempo）＝流れの計算・近さの決まりは本当の時刻で動く。
.nlmf を読む時に名前へ、書く時に本当の拍へ直す（直すのは __main__ の読み書きの所だけ）。どの裏に打つかは repick.py が選ぶ。
"""
import json
import math
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- 名前の拍

NAMES, REALS = (0.0, 0.25, 0.5, 0.75, 1.0), (0.0, 1 / 3, 0.5, 2 / 3, 1.0)
SNAP = 1e-3           # 名前の拍が 1/4 拍の目盛りにこれより近ければ、ちょうどその拍に（.nlmf の拍は小数 6 桁）


def _bend(b, xs, ys):
    i = math.floor(b + 1e-9)
    f = b - i
    k = 0 if f < xs[1] else 1 if f < xs[2] else 2 if f < xs[3] else 3
    return i + ys[k] + (f - xs[k]) * (ys[k + 1] - ys[k]) / (xs[k + 1] - xs[k])


def real(b):
    """名前の拍 → 本当の拍"""
    return _bend(float(b), NAMES, REALS)


def name(b):
    """本当の拍 → 名前の拍"""
    x = _bend(float(b), REALS, NAMES)
    q = round(x * 4) / 4
    return q if abs(x - q) < SNAP else x


HALF = 0.08           # 半拍に置く時に足す減点（拍）＝半拍のすぐ近く（±0.04 拍ほど）で鳴る音だけを半拍とみる


def snap(b, lam=0.0):
    """本当の拍 b をハネた目盛り（拍の頭・1/3・2/3）へ → 名前の拍。lam＝裏に置く減点（拍）。ハネた曲では半拍に打つ音はまれ＝半拍は最後に"""
    i = math.floor(b)
    return i + min(((abs(b - i - r) + c, n) for r, n, c in ((0, 0.0, 0.0), (1, 1.0, 0.0), (2 / 3, 0.75, lam), (1 / 3, 0.25, lam), (0.5, 0.5, 2 * lam + HALF))),
                   key=lambda x: x[0])[1]


def to_name(notes):
    """ノーツ [{'beat', …}] の写し（拍を名前の拍に）"""
    return [dict(n, beat=name(n['beat'])) for n in notes]


def to_real(notes):
    """ノーツ [{'beat', …}] の写し（拍を本当の拍に）"""
    return [dict(n, beat=real(n['beat'])) for n in notes]


def spans(ranges):
    """区間 [(拍の始まり, 終わり)…] を名前の拍に"""
    return [(name(a), name(b)) for a, b in ranges]


def table(it):
    """意思入れの表（intent.load の答え）の拍を名前の拍に（区間の端が拍の頭・半拍なら同じ数のまま）"""
    if not it:
        return it
    out = dict(it, ranges=[dict(r, b0=name(r['b0']), b1=name(r['b1'])) for r in it.get('ranges') or []])
    if it.get('line'):
        out['line'] = [dict(p, b=name(p['b'])) for p in it['line']]
    return out


class Tempo:
    """名前の拍 → 秒・その所の BPM（nlmf.TempoMap と同じ口）"""

    def __init__(self, base):
        self.base = base

    def sec(self, b):
        return self.base.sec(real(b))

    def bpm_at(self, b):
        return self.base.bpm_at(real(b))


# ---------------------------------------------------------------- ハネているか

STRONG = 0.4          # 数えるドラムの打点の強さの下限
MIN_HITS = 40         # 数えた打点がこれより少なければ決めない（ハネていない）
SHARE = 0.08          # 1/3・2/3 拍の打点の割合の下限
TIMES_Q, TIMES_H = 3, 2   # 1/3・2/3 が 1/4・3/4 の何倍・半拍（と、16 分がハネた曲の 1/6・5/6）の何倍あればハネた曲か
HEAD_SHARE = 0.3      # 拍の頭の割合の下限（目盛りの合っていない曲を拾わない）


def counts(ons):
    """打点の候補（onsets.json の onsets か rhythm.analyze の答え）→ ドラムの打点の数 {third（1/3・2/3 拍）, quarter（1/4・3/4）, half（1/2）,
    six（1/6・5/6）, head（拍の頭）, all, back（2/3 拍の方が 1/3 拍より多いか）}。1/12 拍ごとに数える"""
    f = lambda o, k: o[k] if isinstance(o, dict) else getattr(o, k)  # noqa: E731
    b = np.array([f(o, 'raw') for k in ('kick', 'snare', 'hihat') for o in ons.get(k) or [] if f(o, 's') >= STRONG], float)
    h = np.bincount((b % 1 * 12 + 0.5).astype(int) % 12, minlength=12)
    return {'third': int(h[4] + h[8]), 'quarter': int(h[3] + h[9]), 'half': int(h[6]), 'six': int(h[2] + h[10]),
            'head': int(h[11] + h[0] + h[1]), 'all': int(h.sum()), 'back': bool(h[8] >= h[4])}


def judge(ons):
    """打点の候補 → (ハネた曲か, 数)。1/3・2/3 拍の打点が 1/4・3/4 の TIMES_Q 倍以上・半拍と 1/6・5/6 のそれぞれ TIMES_H 倍以上・全体の SHARE 以上で、
    拍の頭が HEAD_SHARE 以上（1/3・5/6 と半拍に打つ「16 分がハネた曲」・目盛りの合っていない曲・途中でテンポがずれる曲は当たらない）"""
    n = counts(ons)
    ok = (n['all'] >= MIN_HITS and n['third'] >= max(TIMES_Q * n['quarter'], TIMES_H * n['half'], TIMES_H * n['six'], SHARE * n['all'])
          and n['head'] >= HEAD_SHARE * n['all'] and n['back'])
    return ok, n


def judge_stems(stems, bpm, lead_ms, tp=None):
    """分けた音のフォルダの控え（onsets.json）だけで見る → ハネた曲か（控えが無い・BPM か無音追加かテンポの目盛り tp（nlmf.TempoMap.key）が違う・
    読めない＝None）。アプリの知らせ用"""
    try:
        d = json.loads((Path(stems) / 'onsets.json').read_text(encoding='utf-8'))
        if float(d['key']['bpm']) != float(bpm) or d['key']['lead_ms'] != lead_ms or d['key'].get('tp') != tp:
            return None
        return judge(d['onsets'])[0]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def has_thirds(notes, mark=''):
    """基準の譜面 notes（本当の拍）が 1/3 拍で作られているか: 1/3・2/3 拍のノーツが 1/4・3/4 拍より多い。どちらも無ければ作り方の字 mark で決める"""
    f = [n['beat'] % 1 for n in notes]
    near = lambda *xs: sum(any(abs(v - x) < 0.01 for x in xs) for v in f)  # noqa: E731
    t, q = near(1 / 3, 2 / 3), near(0.25, 0.75)
    return t > q or (t == q and '--swing' in (mark or ''))
