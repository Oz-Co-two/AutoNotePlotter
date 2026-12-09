# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""ドラムの種類で両手にする所を決める（compose --drum-map・2026-11-27・2026-11-28 にアプリの作り直しの既定＝新しい作り・引数が無ければ
前と 1 ビットも同じ答え＝比べ・テストの道）。ドラムの種類で段の試し（--drum-rows・drum_rows）は 2026-11-28 に除いた（docs/除いた物.md）。

利用者「打つ時刻は音楽に合っているが、ノーツ運びが音楽と合っていない」。人の譜面（利用者が音楽に合っていると言う作者 6 人の 96 曲・
ほか 144 曲）と作った譜面を測ると、差が出たのは旋律の高さではなくドラムの種類 → 置き方だった（曲の中でドラムの種類が両手の所を
どれだけ決めているか＝小節の中の位置をそろえた条件付きの相互情報量の並べ替えとの差: 好きな作者 9.9%・ほか 6.8%・作った譜面 3.7%）。
作った譜面の両手は小節の頭・真ん中の位置で決まり（rhythm.choose_hits・form.plan）、同じ位置ならドラムが鳴っていてもいなくても同じだった。
人は小節の中の位置をそろえても、キック・スネアの所で両手が多い。向きは曲ごとに違ってよい（この曲はスネア、あの曲はキック）が、曲の中で一貫する。

決め方:
1. 曲の両手の種類（キックかスネア）を 1 つ決める: 両手にできる打点（前後 1/2 拍が空いている）のうち、その種類がはっきり鳴っている
   （強さ S_STRONG 以上）数の多い方。2 つの数が近い（少ない方が CLOSE 倍以上）時は曲の名前と種で選ぶ（曲どうしで向きが散る）。
   種類は測りと同じ順（スネア → キック → ハイハット）で 1 つ＝キックの所はスネアが鳴っていない所。
2. 両手の数は変えずに、どの打点を両手にするかを入れ替える（remap）: その種類の鳴っていない両手を片手に、同じ区間（同じ組）の
   その種類の鳴っている片手の打点を両手に、1 対 1 で（区間ごとの両手の数が切った時とちょうど同じ＝難しくしない・盛り上がりを消さない）。
   入れ替える先は、曲の中でその種類がよく鳴る小節の中の位置 → 小節の頭・真ん中・拍の頭・裏 → 強さの順（同じ位置にそろいやすい）。
   入れ替えられる所が無ければ今の決め方のまま（ドラムが無い・弱い区間）。
3. 動かさない両手: 区間の頭（ドラムが鳴っている時）・途切れの戻り・意思入れの打点と区間・残したノーツ（人の ★ の山の音は 2026-11-28 に
   ★の効きと一緒に除いた）。
4. 入れ替える単位（_units）: 自動の同じ振り（repeat）の回は、回の頭からの拍が同じ打点をどの回も一緒に・続けて左右反転のセット
   （echo.unify）の中は、セットの頭からの拍が同じ打点をどのセットも一緒に（回どうし・セットどうしの両手の位置がそろったまま。
   セットの中の 1 対 1 の入れ替えは片手の打点の数を変えない＝手を入れ替えた反転を置ける偶奇のまま）。入れ替えは同じ区間に同じ数ずつ
   かかる単位どうしだけ。

compose は打点の段の続けて左右反転・同じ音楽の区間の写しの後（全体の量のラインの前）で 1 回だけ。前は写しの前に区間ごとに選び直し、
写しの多数決・奇数直しで両手の数が BURN −16%・ストロボ −37%・U&I +8% と変わった。曲の両手の種類は、量の目安・意思入れの前の
自動の打点で決める（基準と派生で同じ種類）。
派生（難易度の展開）は、基準の両手を片手にする順・片手を両手にする順に、その種類の鳴っている所の上乗せ（bonus＝derive.thin／thicken の
dbonus）を足す＝派生でも同じ種類の所に両手が残る・足される。
"""
import hashlib
from bisect import bisect_left, bisect_right

KINDS = ('kick', 'snare')   # 両手の種類の候補
ORDER = ('snare', 'kick', 'hihat')   # 打点のドラムの種類（測りと同じ順）
NEAR = 1 / 16       # 打点とドラムの立ち上がりが合う幅（拍）
S_ON = 0.3          # 鳴っている（測りと同じ）
S_STRONG = 0.5      # はっきり鳴っている
FREE = 0.5          # 両手同時の前後の空き（rhythm.choose_hits と同じ）
CLOSE = 0.75        # 2 つの種類の数がこの比より近ければ曲の名前と種で選ぶ
BONUS = (1.0, 0.5)  # 派生の上乗せ（はっきり鳴っている・鳴っている）
WEAK_SHARE = 0.8    # 両手の種類が打点のこの割合以上で鳴る曲は手がかりが弱い＝今の決め方のまま
HEAD_FREE = True    # ドラムの鳴っていない区間の頭の両手は動かす（5 曲で BURN だけ変わった）
EPS = 1e-6
TEXT = {'kick': 'キック', 'snare': 'スネア'}


class Look:
    """ドラムの立ち上がり（強さ S_ON 以上）を拍で引く"""

    def __init__(self, ons):
        self.b, self.s = {}, {}
        for k in ORDER:
            os_ = sorted((o for o in ons.get(k, []) if o.s >= S_ON), key=lambda o: o.beat)
            self.b[k] = [o.beat for o in os_]
            self.s[k] = [o.s for o in os_]

    def at(self, kind, beat):
        """その拍の 1/16 拍以内の kind の一番強い立ち上がり（無ければ 0）"""
        bs = self.b[kind]
        j, best = bisect_left(bs, beat - NEAR - EPS), 0.0
        while j < len(bs) and bs[j] <= beat + NEAR + EPS:
            best = max(best, self.s[kind][j])
            j += 1
        return best

    def kind(self, beat):
        """その拍のドラムの種類（スネア → キック → ハイハットの順に 1 つ・無ければ None）"""
        return next((k for k in ORDER if self.at(k, beat) > 0), None)

    def strength(self, kind, beat):
        """その拍の種類が kind ならその強さ（ほかの種類なら 0）"""
        return self.at(kind, beat) if self.kind(beat) == kind else 0.0


def _free(hs):
    """前後 FREE 拍に打点が無い打点の id（両手にしてよい所・rhythm.choose_hits と同じ決まり）"""
    out = set()
    for i, h in enumerate(hs):
        if (i == 0 or h.beat - hs[i - 1].beat >= FREE - EPS) and (i + 1 >= len(hs) or hs[i + 1].beat - h.beat >= FREE - EPS):
            out.add(id(h))
    return out


def _firsts(hs):
    seen = {}
    for h in hs:
        seen.setdefault(h.sec_i, id(h))
    return set(seen.values())


def _tier_off(off):
    """小節の頭からの拍 → 位置の強さ（小さいほど強い）: 小節の頭 0・真ん中 1・拍の頭 2・裏 3・ほか 4"""
    if abs(off) < EPS:
        return 0
    if abs(off - 2) < EPS:
        return 1
    if abs(off - round(off)) < EPS:
        return 2
    if abs(off * 2 - round(off * 2)) < EPS:
        return 3
    return 4


def _pos_tier(beat, bars):
    i = bisect_right(bars, beat + EPS) - 1
    return _tier_off((beat - bars[i]) if i >= 0 else beat)


def choose_kind(hits, look, name, seed=1):
    """曲の両手の種類 → (種類（ドラムが無ければ None）, {種類: はっきり鳴っている両手にできる打点の数}, 決めた訳)"""
    hs = sorted(hits, key=lambda h: h.beat)
    free = _free(hs)
    cnt = {k: sum(1 for h in hs if id(h) in free and look.strength(k, h.beat) >= S_STRONG) for k in KINDS}
    hi, lo = sorted(KINDS, key=lambda k: (-cnt[k], KINDS.index(k)))
    if cnt[hi] == 0:
        return None, cnt, 'ドラムが無い'
    share = sum(1 for h in hs if look.kind(h.beat) == hi) / len(hs)
    cnt['share'] = round(share, 2)
    if share >= WEAK_SHARE:   # ほとんどの打点で鳴る＝手がかりにならない（桃源郷 0.82・Joy to the love 0.83・人の譜面の曲の 9 割は 0.73 以下）
        return None, cnt, f'{TEXT[hi]}が打点の {share * 100:.0f}% で鳴る＝手がかりが弱い'
    if cnt[lo] >= CLOSE * cnt[hi]:
        v = int(hashlib.md5(f'{name}|{seed}'.encode('utf-8')).hexdigest(), 16)
        return KINDS[v % 2], cnt, '数が近い＝曲の名前と種で'
    return hi, cnt, '多い方'


def _units(hs, chains, avoid):
    """一緒に変える打点の組（モジュールの説明の 4.）→ [[打点]]。意思入れの打点・区間・残したノーツは入れない"""
    inside = lambda h: any(r0 - EPS <= h.beat < r1 - EPS for r0, r1 in avoid)
    # 続きの 4 つ目（cut）＝最後の単位の終わりの cut 拍は続きの外（くり返しのセットの切った続き・nest.chains）
    _cc = lambda c: c[3] if len(c) > 3 else 0.0
    in_chain = lambda h: any(c[0] - EPS <= h.beat < c[0] + c[1] * c[2] - _cc(c) - EPS for c in chains)

    def rkey(h):
        m = getattr(h, 'motif', None)
        return ('rep', m.get('key'), round(h.beat - m['b0'], 4)) if m and m.get('auto') else None
    bad = lambda h: (getattr(h, 'kept', False) or h.src in ('lead', 'kept') or inside(h)   # 選び直した打点（picked）も両手は入れ替える（打点は抜かない・2026-11-28）
                     or (getattr(h, 'motif', None) and not h.motif.get('auto')))
    idx = {}
    for h in hs:
        k = rkey(h)
        if k:
            idx.setdefault(k, []).append(h)

    def grow(group):   # 同じ振りの組のほかの回の同じ拍も
        out = {id(h): h for h in group}
        for h in group:
            for q in idx.get(rkey(h), ()):
                out[id(q)] = q
        return list(out.values())
    out, seen, used = [], set(), set()
    for c in chains:
        s, U, k = c[0], c[1], c[2]
        ct = _cc(c)
        units = [{round((h.beat - s - j * U) * 12): h for h in hs if s + j * U - EPS <= h.beat < s + (j + 1) * U - (ct if j == k - 1 else 0.0) - EPS}
                 for j in range(k)]
        for p in sorted(units[0]):
            if all(p in u for u in units[1:]):
                f = grow([u[p] for u in units])
                if not any(bad(q) or id(q) in used for q in f):
                    out.append(f)
                    used |= {id(q) for q in f}
    for h in hs:
        if in_chain(h) or id(h) in used:
            continue
        k = rkey(h) or ('one', id(h))
        if k in seen:
            continue
        seen.add(k)
        f = idx[k] if k[0] == 'rep' else [h]
        if not any(bad(q) or in_chain(q) or id(q) in used for q in f):
            out.append(f)
    return out


def remap(hits, ons, secs, bars, kind, chains=(), avoid=()):
    """両手の数を変えずに、両手をこの曲の種類（kind）の鳴っている所へ入れ替える（モジュールの説明の 2〜4.）→ (打点（同じ物を直す）, 報告)。
    secs＝区間（b0 で数える）・chains＝続けて左右反転の続き [(拍の始まり, セットの長さ, セットの数)]・avoid＝利用者の意思入れの区間"""
    hs = sorted(hits, key=lambda h: h.beat)
    # moves＝入れ替えた組 [(片手にした拍の並び, 両手にした拍の並び)]（展開の派生が入れ替える前の両手に戻して作ってから同じ入れ替えをする・
    # derive.drum_undo／drum_redo・2026-11-28）
    rep = {'kind': kind, 'dbl': sum(h.hands == 2 for h in hs), 'moved': 0, 'on_before': 0, 'on_after': 0, 'moves': []}
    if kind is None:
        return hits, rep
    look = Look(ons)
    on = lambda h: look.strength(kind, h.beat) >= S_ON
    rep['on_before'] = sum(h.hands == 2 and on(h) for h in hs)
    b0s = [x.b0 for x in secs] or [0.0]
    sec_of = lambda b: max(0, bisect_right(b0s, b + EPS) - 1)
    free, firsts = _free(hs), _firsts(hs)
    keep = lambda h: (getattr(h, 'reentry', False) or getattr(h, 'force_strong', False)   # 人の ★ の山の音（accent）は 2026-11-28 に★の効きと一緒に除いた
                      or (id(h) in firsts and not (HEAD_FREE and look.kind(h.beat) is None)))
    off_of = lambda b: (b - bars[max(0, bisect_right(bars, b + EPS) - 1)]) if bars else b
    freq = {}   # 曲の中でその種類がよく鳴る小節の中の位置（両手にできる片手の打点で数える）
    for h in hs:
        if id(h) in free and on(h):
            p = round(off_of(h.beat) * 12)
            freq[p] = freq.get(p, 0) + 1
    groups = {}   # 同じ区間に同じ数ずつかかる単位どうし
    for u in _units(hs, chains, avoid):
        cnt = {}
        for h in u:
            cnt[sec_of(h.beat)] = cnt.get(sec_of(h.beat), 0) + 1
        groups.setdefault(tuple(sorted(cnt.items())), []).append(u)
    share = lambda u: sum(on(h) for h in u) / len(u)
    strength = lambda u: sum(look.strength(kind, h.beat) for h in u) / len(u)
    for us in groups.values():
        xs = [u for u in us if all(h.hands == 2 for h in u) and not any(keep(h) for h in u) and share(u) < 1]
        ys = [u for u in us if all(h.hands == 1 for h in u) and all(id(h) in free for h in u) and share(u) > 0]
        if not xs or not ys:
            continue
        xs.sort(key=lambda u: (share(u), strength(u), u[0].beat))
        ys.sort(key=lambda u: (-share(u), -freq.get(round(off_of(u[0].beat) * 12), 0), _pos_tier(u[0].beat, bars), -strength(u), u[0].beat))
        for x, y in zip(xs, ys):
            if share(y) <= share(x):
                break
            for h in x:
                h.hands = 1
            for h in y:
                h.hands = 2
            rep['moved'] += len(x)
            rep['moves'].append((sorted(round(h.beat, 4) for h in x), sorted(round(h.beat, 4) for h in y)))
    rep['on_after'] = sum(h.hands == 2 and on(h) for h in hs)
    return hits, rep


def apply(hits, ons, bars, name, seed=1, secs=None, avoid=(), kind=None, chains=()):
    """種類を決めて（kind＝choose_kind の答え・無ければここで）remap → (打点, 報告)。secs が無ければ打点の sec_i で区間を数える"""
    look = Look(ons)
    kind, cnt, why = kind or choose_kind(hits, look, name, seed)
    if secs is None:
        from types import SimpleNamespace
        firsts = {}
        for h in sorted(hits, key=lambda h: h.beat):
            firsts.setdefault(h.sec_i, h.beat)
        secs = [SimpleNamespace(b0=b) for _, b in sorted(firsts.items(), key=lambda kv: kv[1])]
    hits, rep = remap(hits, ons, secs, bars, kind, chains, avoid)
    rep.update(count=cnt, why=why)
    return hits, rep


def bonus(ons, kind):
    """派生の両手の順の上乗せ {拍（4 桁）: 上乗せ}（その種類の鳴っている所・derive.thin／thicken の dbonus）"""
    if kind is None:
        return None
    look = Look(ons)
    out = {}
    for b in look.b[kind]:
        s = look.strength(kind, b)
        if s > 0:
            v = BONUS[0] if s >= S_STRONG else BONUS[1]
            out[round(b, 4)] = max(out.get(round(b, 4), 0.0), v)
    return out


def report_line(rep):
    if not rep:
        return ''
    if rep['kind'] is None:
        return f'- ドラムの種類で両手（--drum-map）: {rep.get("why") or "ドラムが無い"}ので今の決め方のまま'
    c = rep['count']
    if rep.get('derive'):
        return (f'- ドラムの種類で両手（--drum-map）: 派生は基準と同じ決め方で両手の種類 **{TEXT[rep["kind"]]}**（{rep["why"]}・'
                f'キック {c["kick"]}・スネア {c["snare"]}）。両手を片手にする順・片手を両手にする順に、その種類の鳴っている所の上乗せ')
    return (f'- ドラムの種類で両手（--drum-map）: この曲の両手は **{TEXT[rep["kind"]]}**（{rep["why"]}・両手にできる打点のうち'
            f'はっきり鳴っている キック {c["kick"]}・スネア {c["snare"]}）。両手の数は変えずに入れ替えた（両手 {rep["dbl"]}・入れ替えた両手 '
            f'{rep["moved"]}・{TEXT[rep["kind"]]}の鳴っている所の両手 {rep["on_before"]} → {rep["on_after"]}）')
