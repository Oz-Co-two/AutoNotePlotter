# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""くり返しのセット（compose --rep-sets・docs/方針.md 6.50・2026-11-29〜30 の試し 7〜14 で決めた形）: 音楽から見つけたすぐ後ろのくり返し
（automap/rep_detect.py の続き＝同じ単位が n 回続く所）を、頭から 2 つずつの「セット」（元と左右逆）に組み、セットの 2 つ目を 1 つ目の
左右逆（手を入れ替えた鏡写し）にする。

1. 使い方（plan）: 続きの単位ごとに、同じ音楽の区間（repeat の組）の回の中か外かを見て切る。組の回の中の続きは手本の回の座標に移し
   （手本で作って写す側の回へは組の写しで渡す）、組の回の境目をまたぐ単位・切って 1 回だけになった単位は捨てる。組の外の続きは
   そのまま 1 回だけの「組」（g＝'外'）として同じ決まりで置く。手本の回の境目をまたいでもその先がどの回にもかからない続きは捨てずに
   曲の座標で使う（またいだ続き・手本の回の中の分は写す側の回へ写る）。続きの終わりのすぐ後（ENTRY_GAP 拍の中）にほかの回の頭が
   ある時は使わない（入りの前を空ける）。組の中の候補は手本の回で見つけた物を先に・一致の高い順・長い順・重ならない物だけ。
2. セット（role）: 続き n 回の単位を頭から 2 つずつのセットに: セットの 1 つ目＝元（2 セット目からは新しい置き方）・2 つ目＝その左右逆。
   4 回＝元・逆・新・新の逆／6 回＝元・逆・新・逆・新・逆。n が奇数で 1 つ余る時は、最後の単位を直前の単位の左右逆（3 回は元・逆・元・
   5 回は元・逆・新・逆・新）。2 回は元・逆。組 (単位 j → 単位 j+1) の役: 'mir'＝後ろの単位を前の単位の左右逆に（印と小節の型の左右入れ替え）／
   'new'＝新しいセットの頭＝打点（リズム・片手／両手）だけ前の単位にそろえ、左右逆の印は付けない（小節の型は __main__._sets_new_bars が別の型に）。
3. 打点（align）: 似方が FULL 以上なら後ろの単位の打点の位置と片手／両手を前の単位にそろえる（足りない打点は前の単位の写し・余る打点は
   抜く・ただし強い歌の打点は残す）。それより弱ければ強い位置（両手・拍の頭）だけそろえる。前の単位の片手の打点の数が奇数なら
   （手を入れ替えた左右逆はどう割り振っても置けない）弱い裏の片手を 1 つ抜く（組の外の続きは、抜けない時は片手 1 つと後ろの同じ所を
   両手に・拍の頭の弱い片手を抜く）。そろえを諦めた組は打点を元に戻す（使わない続きは譜面を変えない）。変えない: 残したノーツ・選び直した
   打点（picked）・区間の入り（lead）・意思入れの区間・利用者の同じ振り。
4. 印（mark）: 流れの計算の前に、後ろの単位の打点に Event.echo＝単位の長さ（1 単位前の手を入れ替えた左右反転に寄せる）。
   1 回目の計算の後（check）、前の単位が片手寄り（左右逆にすると片手だけの単位の交代になる）・後ろの単位が片手だけ・前の単位が左右対称の
   交互だけ（反転してもふつうの交互）・左右逆で片手だけの単位の交代ができた単位は印を外す。
5. 切った続き（rep_detect の LAST_CUT）: 最後の単位 n−1＝[s+(n−1)L, s+nL) のうち [s+(n−1)L, s+nL−cut) だけが前の単位の頭からの所の
   くり返し（合う部分）・[s+nL−cut, s+nL) は切った終わり（続きの外と同じ＝ふつうに新しく置く）。続きの全体は [s, s+nL−cut)。
   plans の組のうち切った続きの最後の組だけ細目に 'cut'（続きの全部の組に 'ccut'）・CUT[(a, U)]＝cut。前の単位の片手の数の偶奇は
   前の単位の全部（B の頭までの振りの数で両手の向きのそろい方が決まる）。
"""
import copy

EPS = 1e-6
FULL = 0.72              # 似方がこれ以上なら後ろの単位の打点を全部前の単位にそろえる（それより下は両手と拍の頭だけ）
VOC_KEEP = 0.6           # 後ろの単位にだけある歌の打点で、強さがこれ以上なら抜かない
ENTRY_GAP = 4.0          # 回の境目をまたいだ続きの終わりからこの拍の中にほかの回の頭があれば使わない（入りの前を空ける）
HEAD_FRAC = 0.25         # 続きの頭の単位が手本の回の頭をまたいでもよい割合（回の前にはみ出す分÷単位の長さ）
ALT_LONG = 6.0           # 16 拍以上の単位は、片手の単位の交代を単位のつなぎ目の前後この拍だけで見る（単位の中の交代は前の単位にもあった物）
REP = {}                 # 直前の align の数（報告）
DET_CUT = []             # 直前の検出の続きごとの cut（__main__._sets_cuts が入れる・det と同じ並び・切っていなければ 0）
CUT = {}                 # (round(a, 4), U) → cut（plans の組のうち切った続きの最後の組・手本の座標）


def reset():
    """作り直しの頭で前の状態を消す（同じプロセスで続けて作る時に前の曲の cut を残さない）"""
    REP.clear()
    DET_CUT.clear()
    CUT.clear()


def det_cut(ci):
    """検出の続き ci の cut（切っていなければ 0）"""
    return float(DET_CUT[ci]) if 0 <= ci < len(DET_CUT) and DET_CUT[ci] else 0.0


def pcut(det):
    """plans の組の細目 → その組の cut（0＝切っていない）"""
    return float(det.get('cut') or 0.0) if isinstance(det, dict) else 0.0


def cut_at(a, U):
    """組 (a, U)（手本の座標）の cut（0＝切っていない）"""
    return CUT.get((round(float(a), 4), float(U)), 0.0) if CUT else 0.0


def _g48(b, b0):
    return round((b - b0) * 48)


def _sec_phr(secs, b):
    from . import repeat
    return repeat._sec_phr(secs, b)


def _room_all(hs, h):
    return all(abs(o.beat - h.beat) >= 0.5 - EPS for o in hs if o is not h and abs(o.beat - h.beat) < 0.6)


def _parity_ok(det):
    """偶奇の合わせ（_parity_fix）を使ってよい組＝組の外の続き（組の回の中の続き・回の境目をまたいだ続きは使わない）"""
    d = det if isinstance(det, dict) else {}
    return d.get('from_occ') is None and not d.get('straddle')


def _parity_fix(hs, A_, a, U, B, mode, frozen):
    """偶奇合わせ（弱い裏の片手を抜けない時）→ (やり方, 拍) か None。hs・打点を直す"""
    ones = [h for h in A_ if h.hands == 1 and not frozen(h)]
    # (1) 片手 1 つを両手に（後ろの単位の同じ所も・前後 1/2 拍が空いている所・拍の頭を先に・強い方を先に）
    c1 = []
    for h in ones:
        q = _g48(h.beat, a)
        y = B.get(q)
        if y is None or y not in hs or y.hands != 1 or frozen(y):
            continue
        if not (_room_all(hs, h) and _room_all(hs, y)):
            continue
        c1.append((q % 48 != 0, q % 24 != 0, -h.s, q, h, y))
    if c1:
        c1.sort(key=lambda x: x[:4])
        _, _, _, q, h, y = c1[0]
        h.hands = 2
        y.hands = 2
        return ('dbl', float(h.beat))
    # (2) 拍の頭の弱い片手（強い歌でない）を抜く（全部そろえる時は後ろの単位の同じ所も）
    c2 = sorted((h for h in ones if not (str(h.src).startswith('vocal') and h.s >= VOC_KEEP)), key=lambda h: (h.s, h.beat))
    if c2:
        x = c2[0]
        q = _g48(x.beat, a)
        hs.remove(x)
        y = B.get(q)
        if mode == 'full' and y is not None and y in hs:
            hs.remove(y)
        return ('drop_on', float(x.beat))
    return None


def align(hits, plans, secs, frozen, blocked=None):
    """打点をそろえる（モジュールの説明の 3.）→ (打点, 数)。plans の pairs に 'mode'（full・strong・skip）を足す。blocked(x, y)＝[x, y) が
    利用者の意思入れの区間にかかるか（休みの区間には打点が無い＝frozen だけでは見つからない・指示が勝つ＝その組はそろえない）"""
    hs = sorted(hits, key=lambda h: h.beat)
    rep = {'pairs': 0, 'full': 0, 'strong': 0, 'skip': {}, 'added': 0, 'removed': 0, 'hands': 0, 'kept_voc': 0, 'parity': 0, 'parity_bad': 0}
    _K = ('added', 'removed', 'hands', 'kept_voc', 'parity')

    def seg(x, y):
        return [h for h in hs if x - EPS <= h.beat < y - EPS]

    def roomy(h, pool):
        return all(abs(o.beat - h.beat) >= 0.5 - EPS for o in pool if o is not h)

    work, joined = _join(plans)   # 回の境目をまたいだ続きは、かかる組の手本の回の続きと一緒にそろえる
    for P in work:
        m0, m1 = P['occ'][0]
        dbl_before = sum(h.hands == 2 for h in seg(m0, m1))
        # 内側（短い単位）から＝後ろの単位が前の単位の写しになった前の単位を、外側の写しの元に
        new_pairs = []
        for (a, U, sc, why, det, depth) in sorted(P['pairs'], key=lambda p: (p[1], p[0])):
            _cut = pcut(det)   # 切った続きの最後の組は、後ろの単位の合う部分 [a+U, a+2U−cut) と前の単位の頭からの同じ所だけ
            A_ = seg(a, a + U)
            B_ = seg(a + U, a + 2 * U - _cut)
            _c0 = tuple(rep[k] for k in _K)
            rep['pairs'] += 1
            if not A_ or not B_ or any(frozen(h) for h in A_ + B_) or (blocked is not None and blocked(a, a + 2 * U - _cut)):
                rep['skip']['frozen' if A_ and B_ else 'empty'] = rep['skip'].get('frozen' if A_ and B_ else 'empty', 0) + 1
                new_pairs.append((a, U, sc, why, det, depth, 'skip'))
                continue
            _snap = (list(hs), {id(h): h.hands for h in hs})   # そろえを諦めた時に戻す控え（打点の並びと片手／両手）
            mode = 'full' if sc >= FULL else 'strong'
            A = {_g48(h.beat, a): h for h in (seg(a, a + U - _cut) if _cut else A_)}
            B = {_g48(h.beat, a + U): h for h in B_}
            _pf = None
            if mode == 'full':
                for q in sorted(set(B) - set(A)):
                    h = B[q]
                    if str(h.src).startswith('vocal') and h.s >= VOC_KEEP:
                        rep['kept_voc'] += 1
                        continue
                    hs.remove(h)
                    del B[q]
                    rep['removed'] += 1
                want = set(A)
            else:
                want = {q for q in A if A[q].hands == 2 or q % 48 == 0}
                for q in list(B):
                    if B[q].hands == 2 and (q not in A or A[q].hands == 1):
                        B[q].hands = 1
                        rep['hands'] += 1
            for q in sorted(want - set(B)):
                h0 = A[q]
                nh = copy.copy(h0)
                nh.beat = h0.beat + U
                nh.sec_i, nh.phr_i = _sec_phr(secs, nh.beat)
                if hasattr(nh, 'picked'):
                    nh.picked = False
                hs.append(nh)
                B[q] = nh
                rep['added'] += 1
            hs.sort(key=lambda h: h.beat)
            Bl = list(B.values())
            for q in want:
                if q in B and B[q].hands != A[q].hands:
                    if A[q].hands == 2 and not roomy(B[q], Bl + list(seg(a + U - 0.5, a + 2 * U + 0.5))):
                        continue
                    B[q].hands = A[q].hands
                    rep['hands'] += 1
            # 片手の数の偶奇（前の単位の片手が奇数だと手を入れ替えた左右逆を置けない）。新しいセットの頭は左右逆にしない＝見ない
            A_ = seg(a, a + U)
            n1 = sum(h.hands == 1 for h in A_)
            if n1 % 2 and not (isinstance(det, dict) and det.get('role') == 'new'):
                cand = sorted((h for h in A_ if h.hands == 1 and _g48(h.beat, a) % 48 and not frozen(h)
                               and not (str(h.src).startswith('vocal') and h.s >= VOC_KEEP)), key=lambda h: (h.s, h.beat))
                if cand:
                    x = cand[0]
                    q = _g48(x.beat, a)
                    hs.remove(x)
                    y = B.get(q)
                    if mode == 'full' and y is not None and y in hs:
                        hs.remove(y)
                    rep['parity'] += 1
                elif _parity_ok(det) and (_pf := _parity_fix(hs, A_, a, U, B, mode, frozen)):
                    rep.setdefault('parity_fix', {})
                    rep['parity_fix'][_pf[0]] = rep['parity_fix'].get(_pf[0], 0) + 1
                else:
                    rep['parity_bad'] += 1
                    new_pairs.append((a, U, sc, why, det, depth, 'skip'))
                    # 諦めた組は、そろえで足した・抜いた・片手⇔両手にした打点を元に戻す（使わない続きは譜面を変えない）
                    hs[:] = _snap[0]
                    for h in hs:
                        h.hands = _snap[1][id(h)]
                    for i, k in enumerate(_K):
                        rep[k] = _c0[i]
                    rep['undone'] = rep.get('undone', 0) + 1
                    continue
            rep[mode] += 1
            for h in seg(a, a + 2 * U - _cut):
                h.in_set = True
            new_pairs.append((a, U, sc, why, det, depth, mode))
        P['pairs'] = sorted(new_pairs)
        # 手本の回の両手の数を、そろえる前に戻す: そろえて結んだ打点の組（前の単位と後ろの単位の同じ所・入れ子も）ごとに、
        # どれも片手（前後 1/2 拍が空いている）→ 両手／どれも両手 → 片手（写す側の回も手本の写しなので同じに戻る）
        par = {}

        def root(x):
            while par.get(x, x) != x:
                x = par[x]
            return x
        for (a, U, sc, why, det, depth, mode) in P['pairs']:
            if mode == 'skip':
                continue
            _cut = pcut(det)   # 合う部分だけ結ぶ
            A = {_g48(h.beat, a): h for h in seg(a, a + U - _cut)}
            B = {_g48(h.beat, a + U): h for h in seg(a + U, a + 2 * U - _cut)}
            for q in set(A) & set(B):
                ra, rb = root(id(A[q])), root(id(B[q]))
                if ra != rb:
                    par[rb] = ra
        mh = seg(m0, m1)
        orb = {}
        for h in mh:
            orb.setdefault(root(id(h)), []).append(h)
        d = sum(h.hands == 2 for h in mh) - dbl_before
        rep.setdefault('dbl_fix', [0, 0, 0])   # (戻したい数, 戻した数, 戻せなかった数)
        rep['dbl_fix'][0] += abs(d)
        allh = hs

        def room(h):
            return all(abs(o.beat - h.beat) >= 0.5 - EPS for o in allh if o is not h and abs(o.beat - h.beat) < 0.6)
        if d < 0:
            cand = [o for o in orb.values() if all(h.hands == 1 and not frozen(h) and room(h) for h in o)]
            cand.sort(key=lambda o: (-sum(h.s for h in o) / len(o), o[0].beat))
        elif d > 0:
            cand = [o for o in orb.values() if all(h.hands == 2 and not frozen(h) for h in o)]
            cand.sort(key=lambda o: (sum(h.s for h in o) / len(o), o[0].beat))
        else:
            cand = []
        # 単位の中の片手の数の偶奇を変えないように、同じ単位の並びにかかる組は 2 つずつ・どの単位にもかからない打点は 1 つずつ
        live = [p for p in P['pairs'] if p[6] != 'skip']

        def sig(o):
            s = set()
            for h in o:
                for (a, U, *_r) in live:
                    if a - EPS <= h.beat < a + U - EPS:
                        s.add(('A', a, U))
                    elif a + U - EPS <= h.beat < a + 2 * U - pcut(_r[2]) - EPS:   # 切った終わりは組に入れない
                        s.add(('B', a, U))
            return frozenset(s)
        by = {}
        for o in cand:
            by.setdefault(sig(o), []).append(o)
        steps = []
        for sg, os_ in by.items():
            if not sg:
                steps += [list(o) for o in os_]
            else:
                steps += [os_[i] + os_[i + 1] for i in range(0, len(os_) - 1, 2)]
        steps.sort(key=lambda hs_: (-sum(h.s for h in hs_) / len(hs_)) if d < 0 else (sum(h.s for h in hs_) / len(hs_)))
        left = abs(d)
        for o in steps:
            if left <= 0:
                break
            if len(o) > left + 1:
                continue
            for h in o:
                h.hands = 2 if d < 0 else 1
            left -= len(o)
            rep['dbl_fix'][1] += len(o)
        rep['dbl_fix'][2] += max(0, left)
    for M in joined:   # 一緒にそろえた組を元の続きに分け直す（組の役 mode は付いたまま）
        for part, ids in M['_parts']:
            part['pairs'] = [p for p in M['pairs'] if id(p[4]) in ids]
    REP['align'] = rep
    return hs, rep


def _join(plans):
    """回の境目をまたいだ続き（straddle）を、かかる組の手本の回の続き（組の plan）と 1 つにまとめた並び → (並び, まとめた物)。
    手本の回の両手の数を戻す範囲（dbl_fix）は手本の回とまたいだ続きを合わせた所"""
    gp = {P['g']: P for P in plans if P['g'] != '外'}
    by = {}
    for P in plans:
        if P.get('straddle'):
            g = next((nm for nm in P['straddle'] if nm in gp), None)
            if g is not None:
                by.setdefault(g, []).append(P)
    if not by:
        return plans, []
    work, joined, skip = [], [], {id(Q) for qs in by.values() for Q in qs}
    for P in plans:
        if id(P) in skip:
            continue
        if P['g'] in by:
            qs = by[P['g']]
            lo = min([P['occ'][0][0]] + [Q['occ'][0][0] for Q in qs])
            hi = max([P['occ'][0][1]] + [Q['occ'][0][1] for Q in qs])
            M = {'g': P['g'], 'occ': [(lo, hi)], 'pairs': list(P['pairs']) + [p for Q in qs for p in Q['pairs']],
                 '_parts': [(X, {id(p[4]) for p in X['pairs']}) for X in [P] + qs]}
            work.append(M)
            joined.append(M)
        else:
            work.append(P)
    return work, joined


def chains(plans):
    """ドラムで両手（drummap）に渡す続き: 続いた（skip でない）単位の並びごとに (始まり, U, 回数[, cut])（切った続きは最後の単位を
    合う部分だけ一緒に変える）。長い物を先に（drummap は先に取った打点を後の続きに入れない）"""
    out = []
    for P in plans:
        ps = sorted((p for p in P['pairs'] if p[6] != 'skip'), key=lambda p: (p[1], p[0]))
        run = None
        for a, U, *_r in ps:
            if run and abs(run[0] + run[1] * (run[2] - 1) - a) < EPS and run[1] == U and len(run) == 3:
                run[2] += 1
            else:
                if run:
                    out.append(tuple(run))
                run = [float(a), float(U), 2]
            if pcut(_r[2]):
                run.append(pcut(_r[2]))
        if run:
            out.append(tuple(run))
    return sorted(out, key=lambda c: -c[1] * c[2])


def spans_b(plans):
    """手本の回と写す側の回の、セットの組の所（後ろの単位の合う部分まで）"""
    out = []
    for P in plans:
        m0 = P['occ'][0][0]
        for a, U, sc, why, det, depth, mode in P['pairs']:
            if mode == 'skip':
                continue
            _cut = pcut(det)   # 切った終わりは続きの外と同じ
            for o0, o1 in P['occ']:
                x = o0 + (a - m0)
                out.append((x, x + 2 * U - _cut))
            out += map_spans(P, a, a + 2 * U - _cut)   # 回の境目をまたいで使った続き（手本の回の中の分は写す側の回へも）
    return out


def map_spans(P, x, y):
    """回の境目をまたいで使った続き（P['maps']＝[(手本の頭, 手本の終わり, 写す側の回までのずれ)]）の [x, y) のうち、手本の回の中の分を
    写す側の回へ移した区間（無い時は空）"""
    out = []
    for m0, m1, d in P.get('maps') or ():
        u, v = max(x, m0), min(y, m1)
        if v > u + EPS:
            out.append((u + d, v + d))
    return out


def regions(plans):
    out = []
    for P in plans:
        for a, U, sc, why, det, depth, mode in P['pairs']:
            if mode != 'skip':
                out.append((a, a + 2 * U - pcut(det)))   # 切った終わりは入れない
    return out


def mark(events, plans):
    """流れの計算の前: 後ろの単位の打点に Event.echo（1 単位前の同じ拍に同じ片手／両手がある打点だけ）→ [(a, U, 印の数, [打点])]"""
    eb = {round(e.beat * 48): e for e in events}
    out = []
    # 外側（長い単位）を先に付け、内側で上書きしない＝打点ごとに一番短い単位の印
    allp = []
    for P in plans:
        for p in P['pairs']:
            if p[6] != 'skip' and not is_new(p):   # 新しいセットの頭には左右逆の印を付けない
                allp.append(p)
    for a, U, sc, why, det, depth, mode in sorted(allp, key=lambda p: -p[1]):
        got = []
        _bE = a + 2 * U - pcut(det)   # 切った続きの最後の組は後ろの単位の合う部分だけ
        for p, e in eb.items():
            if not ((a + U) * 48 - 0.5 <= p < _bE * 48 - 0.5):
                continue
            r = eb.get(p - round(U * 48))
            if r is None or r.hands != e.hands or (e.fix and not getattr(e, 'anchored', False)):
                continue
            e.echo = U
            e.want, e.want_w, e.hoflex, e.loop, e.erun = None, None, None, None, None
            got.append(e)
        out.append((a, U, len(got), got))
    return out


def _at(gen):
    at = {}
    for n in gen:
        at.setdefault(round(n['beat'] * 48), {})[n['c']] = (n['x'], n['y'], n['d'])
    return at


MD = {0: 0, 1: 1, 2: 3, 3: 2, 4: 5, 5: 4, 6: 7, 7: 6, 8: 8}   # 向きの左右逆


def shape(at, b0, U):
    """単位の形 → {'dbl': 両手の数, 'hands': 片手の手の並び, 'sym': 左右対称（手を入れ替えた鏡写しが元と同じ形）か, 'one': 片手だけか, …}"""
    seq = [(p, h) for p, h in sorted(at.items()) if b0 * 48 - 0.5 <= p < (b0 + U) * 48 - 0.5]
    hands = [next(iter(h)) for p, h in seq if len(h) == 1]
    dbl = sum(len(h) == 2 for p, h in seq)
    cells = {c: sorted(v for p, h in seq for cc, v in h.items() if cc == c) for c in (0, 1)}
    mir = {1 - c: sorted((3 - x, y, MD.get(d, d)) for x, y, d in cells[c]) for c in (0, 1)}
    sym = mir[0] == cells[0] and mir[1] == cells[1]
    one = dbl == 0 and len(hands) >= 3 and len(set(hands)) == 1
    run = best = 0
    for i, x in enumerate(hands):
        run = run + 1 if i and x == hands[i - 1] else 1
        best = max(best, run)
    dom = max(hands.count(0), hands.count(1)) / len(hands) if hands else 0.0
    alt = len(hands) >= 2 and all(p != q for p, q in zip(hands, hands[1:]))
    return {'dbl': dbl, 'hands': hands, 'sym': sym, 'one': one, 'run': best, 'n': len(seq), 'dom': dom, 'alt': alt}


def check(marked, gen):
    """計算の後: 印を外す単位 → [(a, U, 訳)]。片手寄り（片手の 3/4 以上が同じ手・4 つ以上）の前の単位は、左右逆にすると
    片手だけの単位の交代（右右右右｜左左左左）になる・左右対称で交互だけの片手は反転してもふつうの交互にしか見えない"""
    at = _at(gen)
    undo = []
    for a, U, n, evs in marked:
        if not n:
            continue
        _cut = cut_at(a, U)   # 切った続きの最後の組は合う部分の長さで見る
        Um = U - _cut if _cut else U
        sA = shape(at, a, Um)
        sB = shape(at, a + U, Um)
        oh_ = sA['one'] or (len(sA['hands']) >= 4 and sA['dom'] >= 0.75)
        if oh_ and not sA['one'] and len(sA['hands']) == 4 and sA['run'] <= 2:
            oh_ = False   # 片手 4 つで同じ手が 2 つまでしか続かない前の単位（右右左右 → 左左右左）は片手だけの交代にならない＝外さない
        if oh_:
            undo.append((a, U, 'onehand'))
        elif sB['one']:
            undo.append((a, U, 'b_onehand'))
        elif sA['dbl'] == 0 and sA['sym'] and sA['alt']:
            undo.append((a, U, 'plain'))
        elif _alt_long(at, a, U, _cut) if U >= 16 - EPS else _alt_in(at, a - 1.0, a + 2 * U - _cut + 1.0):
            undo.append((a, U, 'alt'))   # 片手だけの単位の交代（同じ手 3 つ以上 → もう片方の手 3 つ以上）ができた
    return undo


def _alt_in(at, b0, b1):
    """[b0, b1) に片手だけの単位の交代（同じ手の片手が 3 つ以上続き、すぐ後ろでもう片方の手の片手が同じくらいの数 ±1 続く）があるか"""
    seq = [h for p, h in sorted(at.items()) if b0 * 48 - 0.5 <= p < b1 * 48 - 0.5]
    runs, i = [], 0
    while i < len(seq):
        if len(seq[i]) != 1:
            i += 1
            continue
        c = next(iter(seq[i]))
        j = i
        while j < len(seq) and len(seq[j]) == 1 and c in seq[j]:
            j += 1
        runs.append((i, j, c))
        i = j
    return any(a1 == x0 and ca != cb and a1 - a0 >= 3 and x1 - x0 >= 3 and abs((a1 - a0) - (x1 - x0)) <= 1
               for (a0, a1, ca), (x0, x1, cb) in zip(runs, runs[1:]))


def _alt_long(at, a, U, cut=0.0):
    """長い単位（16 拍以上）の片手の単位の交代は、左右逆で新しくできる所＝前の単位と後ろの単位のつなぎ目・後ろの単位の終わりの前後だけで見る
    （単位の中の交代は前の単位にもあった物の左右逆＝左右逆にしたからできた物ではない）。切った続きの最後の組の終わりは合う部分の終わり"""
    W = ALT_LONG
    e = a + 2 * U - cut
    return _alt_in(at, a + U - W, a + U + W) or _alt_in(at, e - W, e + 1.0)   # 終わりは前からの見る所（後ろ 1 拍）まで


SRC_WORD = {'vc': '歌', 'vo': '歌', 'oc': '伴奏の和音', 'oo': '伴奏', 'bc': 'ベースの和音', 'bo': 'ベース', 'ol': '楽器のリズム',
            'hr': '打点のリズム', 'dk': 'ドラム', 'ds': 'ドラム', 'dh': 'ドラム'}


def why_of(src):
    return SRC_WORD.get(str(src), str(src))


def role(j, n):
    """続き n 回の j 番目の組（単位 j+1 を単位 j から）の役 → 'mir' か 'new'（モジュールの説明の 2.）"""
    if j % 2 == 0:
        return 'mir'
    if n % 2 == 1 and j == n - 2:
        return 'mir'
    return 'new'


def unit_roles(n):
    """続き n 回の単位ごとの役 → [(役, セットの番号)]。役: 'base'＝元（セット 0）・新しい置き方（セット 1 から）／'mir'＝セットの元の左右逆／
    'again'＝左右逆の左右逆（セットの元と同じ形＝奇数の余り）"""
    out = [('base', 0)]
    for j in range(n - 1):
        if role(j, n) == 'new':
            out.append(('base', out[-1][1] + 1))
        else:
            out.append(('mir' if out[-1][0] in ('base', 'again') else 'again', out[-1][1]))
    return out


def is_new(p):
    """plans の組（a, U, 一致, 訳, 細目, 深さ[, mode]）が新しいセットの頭（打点だけそろえる）か"""
    return isinstance(p[4], dict) and p[4].get('role') == 'new'


def _role_of(j, n):
    """plans の細目に足す役（role・組の番号 j・単位の役 unit・セットの番号 set）"""
    ro = unit_roles(n)
    return {'role': role(j, n), 'j': j, 'unit': ro[j + 1][0], 'set': ro[j + 1][1]}


def _units(s, U, n, occs, usable, cut=0.0):
    """続きの単位ごと → (切り方の種類, 曲の座標で使ってよいか, かかる組の名前)。切った続きの最後の単位は合う部分だけ"""
    out = []
    for j in range(int(n)):
        x, y = s + j * U, s + (j + 1) * U
        if cut and j == int(n) - 1:
            y -= cut
        c = None
        for nm, k, o0, o1, m0, m1 in occs:
            if o0 - EPS <= x and y <= o1 + EPS:
                c = (nm, k, o0, m0)
                break
        hit = [(nm, k) for nm, k, o0, o1, m0, m1 in occs if x < o1 - EPS and y > o0 + EPS]
        if c is None:
            c = 'cross' if hit else 'out'
        ok = all(k == 0 and usable.get(nm) for nm, k in hit)
        out.append((c, ok, sorted({nm for nm, k in hit})))
    return out


def plan(det, groups, used_ok, ext=()):
    """検出の続き → (plans, 記録, 使い方の記録 use)。plans＝[{'g': 組の名前（組の外は '外'）, 'occ': [(b0, b1)], 'pairs': [(a, U, 一致,
    訳, 細目, 深さ)], 'straddle'?: かかる組, 'maps'?: 写す側の回へのずれ}]（モジュールの説明の 1.・2.）。ext＝ext_occ で組の回を足して置いた続き"""
    occs = [(g['name'], k, float(o[0]), float(o[1]), float(g['occ'][0][0]), float(g['occ'][0][1])) for g in groups for k, o in enumerate(g['occ'])]
    usable = {g['name']: bool(used_ok(g)) for g in groups}
    gby = {g['name']: g for g in groups}
    chains_, log_e = [], []
    extd = {x[0]: x for x in ext}
    CUT.clear()   # 組の cut は作り直すたびに付け直す
    for ci, (s, U, n, r, src) in enumerate(det):
        n = int(n)
        _cut = det_cut(ci)   # 切った続き（最後の単位の終わりの cut 拍は続きに入らない）
        if ci in extd:   # 組の回を足して置いた続き（ext_occ）
            e_ = extd[ci]
            use_x = {'ci': ci, 'j0': e_[4], 'j1': e_[4] + 1, 's': float(s + e_[4] * U), 'U': float(U), 'm': 2, 'r': float(r), 'kind': 'extocc',
                     'g': e_[1], 'k': None, 'ms': float(s + e_[4] * U), 'gs': [e_[1]], 'by': None, 'sub': None, 'st': 'used'}
            chains_.append({'ci': ci, 'det': (s, U, n, r, src), 'pieces': [], 'strad': [], 'ext': use_x})
            continue
        units = _units(s, U, n, occs, usable, _cut)
        pieces = []
        j = 0
        while j < n:
            e = j
            while e + 1 < n and units[e + 1][0] == units[j][0]:
                e += 1
            m, c, a = e - j + 1, units[j][0], s + j * U
            kind = 'cross' if c == 'cross' else ('single' if m < 2 else ('out' if c == 'out' else 'in'))
            p = {'ci': ci, 'j0': j, 'j1': e, 's': float(a), 'U': float(U), 'm': m, 'r': float(r), 'src': src, 'kind': kind, 'k': 0, 'ms': float(a)}
            if c not in ('cross', 'out'):
                p.update(g=c[0], k=c[1], ms=float(c[3] + (a - c[2])))
            if _cut and e == n - 1:   # 最後の単位を含む切れ端
                p['cut'] = _cut
            pieces.append(p)
            j = e + 1
        strad = []
        disc = [False] * n
        for p in pieces:
            if p['kind'] in ('cross', 'single'):
                for x in range(p['j0'], p['j1'] + 1):
                    disc[x] = True
        j = 0
        while j < n:
            if not units[j][1]:
                j += 1
                continue
            e = j
            while e + 1 < n and units[e + 1][1]:
                e += 1
            # 頭は手本の回の中に収まる単位から（回の前の単位・回の頭をまたぐ単位から始めない＝手本の回の中の単位の役を変えない）

            def _head_ok(x):   # 手本の回の頭をまたぐ単位でも、回の前にはみ出すのが単位の HEAD_FRAC 以下なら頭にしてよい
                ux = s + x * U
                pre = [o0 - ux for nm, k, o0, o1, m0, m1 in occs if k == 0 and ux < o0 - EPS and o0 < ux + U - EPS]
                return bool(pre) and max(pre) <= HEAD_FRAC * U + EPS
            f = next((x for x in range(j, e + 1) if (isinstance(units[x][0], tuple) and units[x][0][1] == 0) or _head_ok(x)), None)
            if f is not None and f > j:
                j = f
            heads = [o0 for nm, k, o0, o1, m0, m1 in occs]
            end_ = s + (e + 1) * U
            if _cut and e == n - 1:   # 切った続きの終わりは合う部分の終わり
                end_ -= _cut
            near_head = any(end_ - EPS <= h0 < end_ + ENTRY_GAP - EPS for h0 in heads)
            if near_head and f is not None and e - j + 1 >= 2 and any(disc[j:e + 1]):
                log_e.append({'s': float(s + j * U), 'U': float(U), 'n': e - j + 1, 'what': f'回の境目をまたいだ続きの終わりのすぐ後（{ENTRY_GAP:g} 拍の中）に回の頭がある（使わない）'})
            if not near_head and f is not None and e - j + 1 >= 2 and any(disc[j:e + 1]):
                gs = sorted({nm for x in range(j, e + 1) for nm in units[x][2]})
                strad.append({'ci': ci, 'j0': j, 'j1': e, 's': float(s + j * U), 'U': float(U), 'm': e - j + 1, 'r': float(r), 'src': src,
                              'kind': 'straddle', 'gs': gs, 'ms': float(s + j * U), 'k': 0})
                if _cut and e == n - 1:
                    strad[-1]['cut'] = _cut
            j = e + 1
        chains_.append({'ci': ci, 'det': (s, U, n, r, src), 'pieces': pieces, 'strad': strad})
    on = {(c['ci'], x['j0']) for c in chains_ for x in c['strad']}
    log, use = list(log_e), []
    for _round in range(20):
        cand, outs, dropped = [], [], []
        for c in chains_:
            act = [x for x in c['strad'] if (c['ci'], x['j0']) in on]
            cover = {j for x in act for j in range(x['j0'], x['j1'] + 1)}
            cand += act
            for p in c['pieces']:
                pj = set(range(p['j0'], p['j1'] + 1))
                if pj <= cover:
                    continue
                if pj & cover:   # 一部だけ回の境目をまたいだ続きに入った切れ端（捨てる種類だけ）＝残りを捨てる
                    q = dict(p, j0=min(pj - cover), j1=max(pj - cover))
                    q['m'] = q['j1'] - q['j0'] + 1
                    q['s'] = float(c['det'][0] + q['j0'] * c['det'][1])
                    if 'cut' in q and q['j1'] != p['j1']:   # 最後の単位を含まない残り
                        q.pop('cut')
                    dropped.append(q)
                    continue
                if p['kind'] == 'in':
                    if not usable.get(p['g']):
                        dropped.append(dict(p, kind='unusable'))
                    else:
                        cand.append(p)
                elif p['kind'] == 'out':
                    outs.append(p)
                else:
                    dropped.append(p)
        # 重ならない物を選ぶ（組の中は手本の回で見つけた物を先に・一致の高い順・長い順）。回の境目をまたいだ続きは組の中の続きを全部選んだ後（空いている所だけ）。
        # ただし組の中の続きが、またいだ続きの手本の回の中の分と同じ単位の並び（同じ長さ・単位の頭がそろう・中に収まる＝写す側の回で見つけた同じ続き）なら、
        # またいだ続きの方を使う（その続きを回の外まで延ばした物）
        acts = [x for x in cand if x['kind'] == 'straddle']
        sub = []

        def _subsumed(p):
            for x in acts:   # 切った続きの終わりは合う部分の終わり（cut を引く）
                if p['U'] == x['U'] and abs(((p['ms'] - x['s']) / x['U']) - round((p['ms'] - x['s']) / x['U'])) < EPS \
                        and x['s'] - EPS <= p['ms'] and p['ms'] + p['U'] * p['m'] - p.get('cut', 0.0) <= x['s'] + x['U'] * x['m'] - x.get('cut', 0.0) + EPS:
                    return x
            return None
        keep_c = []
        for x in cand:
            y = _subsumed(x) if x['kind'] != 'straddle' else None
            if y is not None:
                sub.append(dict(x, by=(y['ci'], y['j0']), sub=True))
            else:
                keep_c.append(x)
        cand = sorted(keep_c, key=lambda x: (x['kind'] == 'straddle', x['k'] != 0, -x['r'], -x['U'] * x['m'], x['ms']))
        took, lost = [], []
        for x in cand:
            lo, hi = x['ms'], x['ms'] + x['U'] * x['m'] - x.get('cut', 0.0)   # 切った続きは合う部分の終わりまで
            hit = next((t for t in took if lo < t['ms'] + t['U'] * t['m'] - t.get('cut', 0.0) - EPS and hi > t['ms'] + EPS), None)
            if hit is not None:
                lost.append(dict(x, by=(hit['ci'], hit['j0'])))
                continue
            took.append(x)
        back = [x for x in lost if x['kind'] == 'straddle']
        if not back:
            lost += sub
            break
        for x in back:   # 選べなかった「またいだ続き」は外して今までの切り方に戻す
            on.discard((x['ci'], x['j0']))
            log.append({'s': x['s'], 'U': x['U'], 'n': x['m'], 'what': '回の境目をまたいだ続きがほかの続きと重なる（今までの切り方に戻した）'})
    plans = []

    def _cutd(x, j, d):   # 切った続きの組の細目に ccut（続きの全部の組）・cut（最後の組だけ）
        if x.get('cut'):
            d['ccut'] = x['cut']
            if j == x['m'] - 2:
                d['cut'] = x['cut']
        return d
    for g in groups:
        ins = sorted((x for x in took if x['kind'] == 'in' and x['g'] == g['name']), key=lambda x: (x['ms'], x['U'], x['m'], x['r'], x['src'], x['k']))
        pairs = []
        for x in ins:
            for j in range(x['m'] - 1):
                pairs.append((x['ms'] + j * x['U'], x['U'], x['r'], why_of(x['src']),
                              _cutd(x, j, dict({'src': x['src'], 'chain': (x['ms'], x['U'], x['m']), 'from_occ': x['k'], 'ci': x['ci'], 'j0': x['j0']}, **_role_of(j, x['m']))), 0))
        if pairs:
            plans.append({'g': g['name'], 'occ': [tuple(o) for o in g['occ']], 'pairs': pairs, 'rows': []})
    for x in sorted(outs + [x for x in took if x['kind'] == 'straddle'], key=lambda x: x['s']):
        s, U, m = x['s'], x['U'], x['m']
        extra = {'straddle': x['gs']} if x['kind'] == 'straddle' else {}
        pairs = [(s + j * U, U, x['r'], why_of(x['src']), _cutd(x, j, dict({'src': x['src'], 'chain': (s, U, m), 'from_occ': None, 'ci': x['ci'], 'j0': x['j0']},
                                                                           **_role_of(j, m), **extra)), 0)
                 for j in range(m - 1)]
        P = {'g': '外', 'occ': [(s, s + U * m - x.get('cut', 0.0))], 'pairs': pairs, 'rows': []}
        if x['kind'] == 'straddle':
            P['straddle'] = x['gs']
            P['maps'] = [(float(gby[nm]['occ'][0][0]), float(gby[nm]['occ'][0][1]), float(o[0]) - float(gby[nm]['occ'][0][0]))
                         for nm in x['gs'] for o in gby[nm]['occ'][1:]]
        plans.append(P)
    W = {'cross': '組の回の境目をまたぐ単位（捨てた）', 'single': '境目で切って 1 回だけ（使わない）', 'unusable': '組を使えない（同じ振り・打点が無い）'}
    for x in dropped:
        log.append({'s': x['s'], 'U': x['U'], 'n': x['m'], 'what': W.get(x['kind'], x['kind'])})
    for x in lost:
        log.append({'g': x.get('g'), 's': x['ms'], 'U': x['U'], 'n': x['m'], 'what': f"ほかの回の続きと重なる（回 {x['k'] + 1}）"})
    for st, xs in (('used', took), ('used', outs), ('lost', lost), ('dropped', dropped)):
        for x in xs:
            d = {k: x.get(k) for k in ('ci', 'j0', 'j1', 's', 'U', 'm', 'r', 'kind', 'g', 'k', 'ms', 'gs', 'by', 'sub')}
            d['st'] = st
            if x.get('cut'):
                d['cut'] = x['cut']
            use.append(d)
    use += [c['ext'] for c in chains_ if c.get('ext')]
    use.sort(key=lambda x: (x['ci'], x['j0']))
    for P in plans:   # 組 (a, U) → cut（手本の座標・__main__ と見直しが読む）
        for p in P['pairs']:
            if isinstance(p[4], dict) and p[4].get('cut'):
                CUT[(round(float(p[0]), 4), float(p[1]))] = float(p[4]['cut'])
    return plans, log, use


def ext_occ(det, groups, free_ok, flip_of):
    """続きの単位が組の回（手本・写す側）とぴったり同じで、すぐ後ろの単位がどの回にもかからない時は、その単位を組の回として
    足す（種類は前の単位の左右逆＝手本・同じの後ろは左右反転、左右反転の後ろは同じ）。写しで打点も置き方も前の回（＝手本の写し）から渡る。
    free_ok(b0, b1)＝その所の打点を組の写しで置き換えてよいか（利用者の指示・残したノーツ・同じ振りが無い）。groups を直す（occ に足し・
    回ごとの種類 occ_kinds・flip）→ [(続きの番号, 組, 足した回, 種類, 単位の番号)]"""
    out = []
    occs = lambda: [(g['name'], k, float(o[0]), float(o[1])) for g in groups for k, o in enumerate(g['occ'])]
    for ci, (s, U, n, r, src) in enumerate(det):
        for j in range(int(n) - 1):
            if det_cut(ci) and j + 1 == int(n) - 1:   # 後ろの単位が切った最後の単位（組の回の長さに足りない）＝足さない
                continue
            x, y = s + j * U, s + (j + 1) * U
            hit = next(((nm, k) for nm, k, o0, o1 in occs() if abs(o0 - x) < EPS and abs(o1 - y) < EPS), None)
            if hit is None:
                continue
            nx0, nx1 = y, y + U
            if any(nx0 < o1 - EPS and nx1 > o0 + EPS for nm, k, o0, o1 in occs()) or not free_ok(nx0, nx1):
                continue
            g = next(g for g in groups if g['name'] == hit[0])
            m0, m1 = map(float, g['occ'][0])
            if abs((m1 - m0) - U) > EPS:
                continue
            fl = flip_of(g)
            kinds = [g.get('occ_kinds', [None] * len(g['occ']))[k] or ('model' if k == 0 else ('mirror' if k % 2 != fl else 'same')) for k in range(len(g['occ']))]
            kinds.append('same' if kinds[hit[1]] == 'mirror' else 'mirror')
            g['occ'] = [tuple(o) for o in g['occ']] + [(nx0, nx1)]
            g['occ_kinds'] = kinds
            g['flip'] = fl
            out.append((ci, g['name'], (nx0, nx1), kinds[-1], j))
            break
    return out
