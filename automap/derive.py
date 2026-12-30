# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""基準の譜面から上・下の難易度（派生）を作る（難易度の展開・docs/アプリ仕様.md 17 節）。
compose --derive-from（__main__._derive）と、アプリの展開の窓（既定の値＝app/expand._plan・量の決め方の説明 ratio_note はここ）が使う。

- 下の難易度は人の譜面と同じく基準の打点を弱い物から間引く（易しい難易度の打点の 97〜98% が1つ上にもある・1段で量 72〜86%・
  docs/方針.md 4 章）。上は拾った候補から打点を足す（amount.py の足す順）。置き方は基準に寄せながら流れの計算をし直す。
- 派生ごとに決めるのは、量（基準の1秒のノーツに対する割合・既定は1段ごとに ±10%＝diffs.ratio・アプリは app/config.local.json の
  expand_step_pct で刻みを変えられる）と型の範囲（既定は曲の設定のまま＝★全部・2026-11-26 から。易しい難易度は易しい譜面の型を足す＝
  app/expand._plan。前の既定＝曲の設定の★の帯を段の数だけずらす derive.default_plan は除いた）。
"""
import bisect
import copy
import json
import math

from . import amount, diffs, repeat, rhythm, stats

# 派生の型の範囲の既定（app/expand._plan）が易しい難易度の譜面の型を足す決まり
LOW_DIFF_ENOUGH = 30   # 前の選び方: 易しい難易度（Hard 以下）の譜面だけでこれだけ型があれば、絞り込みの難易度に足す（少なければ Expert／Expert+ のまま）
LOW_DIFFS = ('Easy', 'Normal', 'Hard')


def ratio_note(base, target, step_pct=None):
    """既定の量の決め方の説明（app/expand._plan の note の頭）"""
    n = diffs.steps(base, target)
    s = diffs.STEP_PCT if step_pct is None else float(step_pct)
    return f'量 {diffs.ratio(base, target, s):g} 倍（1段 {s:g}%' + (f'・{abs(n)}段{"下" if n < 0 else "上"}' if n else '') + '）'


# ---- 派生の打点（compose --derive-from・__main__ の派生の道） ----
# 人の譜面の難易度ごとの数（docs/方針.md 4 章・手元の譜面 930 曲の中央値）。派生は基準の数にこの比を掛けた所を目安にする
HUMAN = {
    'nps': {'Easy': 2.2, 'Normal': 3.0, 'Hard': 3.9, 'Expert': 4.9, 'ExpertPlus': 6.3},
    'double': {'Easy': 0.06, 'Normal': 0.09, 'Hard': 0.11, 'Expert': 0.14, 'ExpertPlus': 0.20},      # 両手同時（打点あたり）
    'quarter': {'Easy': 0.01, 'Normal': 0.02, 'Hard': 0.06, 'Expert': 0.15, 'ExpertPlus': 0.22},     # 打点の間が 1/4 拍
    'fast': {'Easy': 0.47, 'Normal': 0.34, 'Hard': 0.28, 'Expert': 0.20, 'ExpertPlus': 0.18},       # 同じ手の振りの間（速い方から1割・秒）
}
ANCHOR_W = 0.5        # 基準と同じ拍の打点を基準の置き方に寄せる重み（前の譜面に寄せる・決めの外を留めるのと同じ仕組み）。こだまの Expert で
                      # 同じ置き方 0.2＝20%・0.5＝33%・1.0＝51%（片手が交互 90・83・74%・基準 93%）。型の範囲を変えた分はテーマが勝つ
SLIDER_SEC = 0.07     # 同じ色がこれより短く続く物は1つの振り（__main__._kept_hits・stats と同じ）
MIN_GAP = 0.15        # compose の同じ手の振りの最短の間（秒・flow.Style の min_gap）。下の難易度は人の速い方から1割の比で広げる
TOL = 0.015           # 目安の量との差がこの割合より小さければ合わせ終わり
DBL_FREE = 0.5        # 両手にする打点の前後に空ける拍（rhythm と同じ・決めた両手でない時）
DBL_SEC = 0.12        # 〃（秒）
DBL_EVEN_SPAN = 16.0  # 足す両手と前後の両手の間の片手の打点を偶数個にする（この拍より離れた両手とは比べない）


def human_rel(base, target, key):
    """人の譜面の数の比（target ÷ base・HUMAN）"""
    h = HUMAN[key]
    return h[diffs.name_of(target)] / h[diffs.name_of(base)]


def min_gap(base, target):
    """派生の流れの計算の同じ手の振りの最短の間（秒）。下の難易度は人の速い方から1割の間の比で広げ、上は今のまま"""
    return round(MIN_GAP * max(1.0, human_rel(base, target, 'fast')), 3)


FAST_RUN = {'Expert': 2, 'ExpertPlus': 3}   # 量を増やした派生で、1/4 拍（ハネた曲は 1/3 拍）を同じ手で続けてよい打数。人の譜面の速い方から 1 割が
# 0.21 秒（repick.GAP）より短い 2 つだけ＝Easy〜Hard（0.28 秒〜）は増やしても許さない


def fast_run(target, ratio):
    """派生 target を基準の ratio 倍で作る時、足した打点の所で細かい目盛りを同じ手で続けてよい打数（1＝許さない・repick.loosen）"""
    return FAST_RUN.get(diffs.name_of(target), 1) if ratio > 1 + 1e-6 else 1


def swings(notes, tempo, slider_sec=SLIDER_SEC):
    """ノーツ → {拍（4 桁に丸め）: {手: (x, y, d)}}（赤青だけ。同じ色が slider_sec 秒以内に続く物＝スライダーの後ろ・重なりは1つの振り）"""
    by, last = {}, {}
    for n in sorted(notes, key=lambda n: (n['beat'], n['c'])):
        if n['c'] not in (0, 1):
            continue
        t = tempo.sec(n['beat'])
        if n['c'] in last and t - last[n['c']] < slider_sec:
            continue
        last[n['c']] = t
        by.setdefault(round(n['beat'], 4), {})[n['c']] = (n['x'], n['y'], n['d'])
    return dict(sorted(by.items()))


def strength_at(ons, kinds=('vocal', 'kick', 'snare', 'other')):
    """{拍（4 桁）: 一番強い打点の強さ}"""
    st = {}
    for k in kinds:
        for o in ons.get(k, []):
            b = round(o.beat, 4)
            st[b] = max(st.get(b, 0.0), o.s)
    return st


def accent_at(ons):
    """{拍（4 桁）: 歌・キック・スネアの強さの和}（両手にする所の強さ・intent のアレンジの形と同じ）"""
    st = {}
    for k in ('vocal', 'kick', 'snare'):
        for o in ons.get(k, []):
            b = round(o.beat, 4)
            st[b] = st.get(b, 0.0) + o.s
    return st


def motif_regions(auto, it):
    """同じ意思入れで選んだ自動の打点の同じ振りの印 → [(拍の始まり, 終わり, 印)]（区間は意思入れの表の区間・無ければ打点の最後まで）"""
    occ = {}
    for h in auto:
        m = getattr(h, 'motif', None)
        if m:
            k = (m.get('idx'), m.get('b0'))
            o = occ.setdefault(k, [m, h.beat])
            o[1] = max(o[1], h.beat)
    rs = (it or {}).get('ranges') or []
    out = []
    for (i, b0), (m, last) in occ.items():
        ok = isinstance(i, int) and 0 <= i < len(rs) and abs(float(rs[i]['b0']) - float(b0)) < 1e-6
        out.append((float(b0), float(rs[i]['b1']) if ok else last + 0.01, m))
    return sorted(out, key=lambda t: t[0])


REGION_KEYS = ('mods', 'min_gap', 'variety')            # 区間の指示の印（近くの自動の打点から写す）
POINT_KEYS = ('force_dbl', 'force_strong', 'reentry')   # その打点だけの印（同じ拍の自動の打点から写す）


def base_hits(at, auto, secs, ons, it=None):
    """基準の振り at（swings）→ 派生の元の打点（基準の打点そのもの・両手かは基準のまま）。同じ意思入れで選んだ自動の打点 auto の印を写す:
    同じ拍の物から区間・フレーズ・音の種類と強さ・山の音・途切れの戻り・強い打点・決めた両手、1拍以内の物から区間の指示の印
    （置き方・速さの上限・型の変わり方）、同じ振りの印は区間で（基準の打点が NLM で直されて自動の打点と違っても付く）"""
    from .amount import _sec_phr
    by = {round(h.beat, 4): h for h in auto}
    bs = sorted(by)
    st = strength_at(ons)
    # 自動の同じ振り（automap/repeat.py）の印は写さない: 基準の譜面にくり返しが入っていて、派生は基準の置き方に寄せる（写すと手本に合わせ
    # 直す力と基準に寄せる力がぶつかり、NLM の振りの警告と同じ決まりが出た）
    regs = [r for r in motif_regions(auto, it) if not r[2].get('auto')]
    out = []
    for b, f in at.items():
        h0 = by.get(b)
        if h0 is not None:
            h = rhythm.Hit(h0.beat, len(f), h0.sec_i, h0.phr_i, h0.src, h0.s, h0.midi, h0.accent)
            for k in POINT_KEYS:
                if hasattr(h0, k):
                    setattr(h, k, getattr(h0, k))
            src = h0
        else:
            si, pi = _sec_phr(secs, b)
            h = rhythm.Hit(b, len(f), si, pi, 'base', st.get(b, 0.3))
            j = bisect.bisect_left(bs, b)
            near = [by[x] for x in bs[max(0, j - 1):j + 1] if abs(x - b) <= 1.0 + 1e-6]
            src = min(near, key=lambda q: abs(q.beat - b)) if near else None
        if len(f) == 1 and getattr(h, 'force_dbl', False):
            h.force_dbl = False
        if src is not None:
            for k in REGION_KEYS:
                if hasattr(src, k):
                    setattr(h, k, getattr(src, k))
        for b0, b1, m in regs:
            if b0 - 1e-6 <= b < b1 - 1e-6:
                h.motif = dict(m)
                break
        out.append(h)
    return out


# ---- 同じ音楽の区間（自動の同じ振り・automap/repeat.py）を派生でもそろえる（2026-11-11 利用者「繰り返しの区間に対して、派生の場合も
# 基準のノーツ配置をベースにノーツを増やす事が出来ないだろうか」）。前は派生に印を写さず、上は組の区間に足さない・下は回ごとに別々に
# 間引く・置き方は回ごとに計算し直していた＝派生で手本と同じ置き方の回は 14〜65%（リズムも下では 65〜95%）・Rain の Expert+ は曲の 61% に
# 足せなかった。今は基準でそろっている回に印を付け、足す・間引くはどの回も同じ所（回の頭からの拍）・置き方は手本の回に写す（_fix_motifs）
REP_RHYTHM = 0.9   # 基準で手本の回と打点がこの割合以上同じ回だけそろえる（NLM で直した等で違う回は今まで通り自由に）
REP_PLACE = 0.8    # 〃 置き方（手・マス・向き。左右反転の回は手を入れ替えて反転）
MIRROR_D = {0: 0, 1: 1, 2: 3, 3: 2, 4: 5, 5: 4, 6: 7, 7: 6, 8: 8}   # 向きの左右反転（flow.MIRROR_D と同じ・flow は重いので読まない）


def _bar_end(bars, b0, n):
    """拍 b0 から n 小節後の拍（曲の小節の頭の並び bars・b0 が小節の頭でなければ 4 拍×n）"""
    i = bisect.bisect_left(bars, b0 - 1e-6)
    if i < len(bars) and abs(bars[i] - b0) < 1e-6 and i + n < len(bars):
        return float(bars[i + n])
    return b0 + 4.0 * n


def rep_groups(md, used, bars):
    """派生でそろえる組の元 → ([{'name', 'bars', 'occ': [(拍の始まり, 終わり)], 'kinds': ['model'|'same'|'mirror']}], 出どころ)。
    基準の報告（md）の「同じ音楽の区間」の行（repeat.parse_groups＝基準の打点はこの組で写した）・読めなければこの作り直しで同じ曲の流れから
    選び直した組（used＝repeat.apply が使った組・新しく作った基準と同じ）"""
    gs = repeat.parse_groups(md) if md else None
    if gs is not None:
        return [{'name': g['name'], 'bars': g['bars'], 'occ': [(o['b0'], _bar_end(bars, o['b0'], g['bars'])) for o in g['occ']],
                 'kinds': [o['kind'] for o in g['occ']]} for g in gs], '基準の報告'
    out = []
    for g in used or []:
        flip = g.get('flip', 0)
        out.append({'name': g['name'], 'bars': g['bars'], 'occ': [tuple(o) for o in g['occ']],
                    'kinds': ['model' if k == 0 else 'mirror' if k % 2 != flip else 'same' for k in range(len(g['occ']))]})
    return out, '曲の流れから選び直した組（基準の報告が読めない）'


def _span_of(at, a, b):
    return {round(x - a, 4): f for x, f in at.items() if a - 1e-6 <= x < b - 1e-6}


def occ_match(at, model, occ, kind):
    """振り at（swings の形）で、回 occ（拍の始まり, 終わり）が手本の回 model と同じ割合 → (打点（どちらかにある回の頭からの拍のうち
    両方にある割合）, 置き方（両方にある打点のノーツのうち手・マス・向きが同じ割合・kind＝'mirror' は手を入れ替えて左右反転）)"""
    m, o = _span_of(at, *model), _span_of(at, *occ)
    both = set(m) & set(o)
    n = ok = 0
    for x in both:
        for c, (cx, cy, d) in m[x].items():
            want = (1 - c, (3 - cx, cy, MIRROR_D.get(d, d))) if kind == 'mirror' else (c, (cx, cy, d))
            n += 1
            ok += o[x].get(want[0]) == want[1]
    return len(both) / max(1, len(set(m) | set(o))), ok / max(1, n)


def check_groups(groups, at):
    """基準の振り at で、回ごとに手本の回と同じか（打点・置き方）を確かめる → (そろえる組（手本と、同じだった回だけ）, 外した回
    [(組の名前, 回の拍, 打点の一致, 置き方の一致)])。手本に振りが無い組・同じ回が1つも無い組は使わない"""
    used, dropped = [], []
    for g in groups:
        (a0, b0), rest = g['occ'][0], list(zip(g['occ'][1:], g['kinds'][1:]))
        if not _span_of(at, a0, b0):
            continue
        keep = [((a0, b0), 'model')]
        for (a, b), kind in rest:
            rhy, pl = occ_match(at, (a0, b0), (a, b), kind)
            if rhy >= REP_RHYTHM - 1e-9 and pl >= REP_PLACE - 1e-9:
                keep.append(((a, b), kind))
            else:
                dropped.append((g['name'], a, rhy, pl))
        if len(keep) >= 2:
            used.append({'name': g['name'], 'bars': g['bars'], 'occ': [o for o, _ in keep], 'kinds': [k for _, k in keep]})
    return used, dropped


def group_mark(g, gi, k):
    """組 g（番号 gi）の k 回目の打点に付ける自動の同じ振りの印（repeat.apply と同じ形）"""
    return {'group': g['name'], 'key': g['name'], 'variant': 'a', 'mode': None, 'idx': repeat.IDX0 + gi, 'b0': g['occ'][k][0], 'occ': k,
            'mirror': g['kinds'][k] == 'mirror', 'auto': True}


def mark_groups(hits, groups):
    """そろえる組の回の打点に自動の同じ振りの印（ほかの同じ振りの印がある打点は触らない）"""
    for gi, g in enumerate(groups):
        for k, (a, b) in enumerate(g['occ']):
            m = group_mark(g, gi, k)
            for h in hits:
                if a - 1e-6 <= h.beat < b - 1e-6 and not getattr(h, 'motif', None):
                    h.motif = dict(m)
    return hits


def unify_groups(hits, groups, tempo, secs, avoid=()):
    """そろえる組の写す側の回の打点を手本の回と同じ所（回の頭からの拍）に: 手本に無い所の片手の打点は抜き、手本にあって無い所は足す
    （前後が詰まる・avoid の中なら足さない）。基準でも回どうしは 9 割以上同じ（check_groups）だが、基準の入りの前に足した打点などで少し
    違い、違う所では置き方を写せず回の中で振りの順が崩れた（BURN の Hard で NLM の振りの警告）→ (打点, 抜いた数, 足した数)"""
    hs = sorted(hits, key=lambda h: h.beat)
    in_avoid = lambda b: any(a - 1e-6 <= b < c - 1e-6 for a, c in avoid)
    drop, adds = set(), []
    for gi, g in enumerate(groups):
        (a0, e0) = g['occ'][0]
        model = {round(h.beat - a0, 4): h for h in hs if a0 - 1e-6 <= h.beat < e0 - 1e-6}
        for k, (a, b) in enumerate(g['occ'][1:], 1):
            mine = {round(h.beat - a, 4): h for h in hs if a - 1e-6 <= h.beat < b - 1e-6}
            for o, h in mine.items():
                if o not in model and h.hands == 1 and not getattr(h, 'kept', False):
                    drop.add(id(h))
                elif o in model and h.hands != model[o].hands:   # 両手・片手も手本に
                    h.hands = model[o].hands
                    h.force_dbl = getattr(model[o], 'force_dbl', False)
            for o, h0 in model.items():
                if o not in mine and a + o < b - 1e-6 and not in_avoid(a + o):
                    q = rhythm.Hit(a + o, h0.hands, *amount._sec_phr(secs, a + o), h0.src, h0.s, h0.midi, h0.accent)
                    q.motif = group_mark(g, gi, k)
                    adds.append(q)
    hs = [h for h in hs if id(h) not in drop]
    occ = sorted(h.beat for h in hs)
    need = {round(h.beat, 4): amount._need(h) for h in hs}
    free = _gaps_free(occ, need, tempo)
    n_add = 0
    for q in sorted(adds, key=lambda h: h.beat):
        if free(q.beat):
            hs.append(q)
            bisect.insort(occ, q.beat)
            need[round(q.beat, 4)] = amount._need(q)
            n_add += 1
    return sorted(hs, key=lambda h: h.beat), len(drop), n_add


def _in(h, a, b):
    return a - 1e-6 <= h.beat < b - 1e-6


def _flip_one(hs, before, cur, bef, members, sources, beat_of, tempo):
    """片手の打点の数の偶奇を1つ戻す（keep_parity の1か所分）。cur・bef＝{鍵: 打点}（今・足す／間引く前）・members(鍵)＝今の打点のうち
    その鍵の物（組はどの回も）・sources(鍵)＝前の打点のうちその鍵の物・beat_of(鍵)＝目盛りの強さを見る拍 → (打点, 直せたか)。
    弱い方から: 足した片手を1つ抜く → 片手を両手にした所を戻す → 間引いた片手を1つ戻す（前後が空いていれば）→ 両手を片手にした所を戻す"""
    added = [k for k, h in cur.items() if k not in bef and h.hands == 1]
    conv = [k for k, h in cur.items() if k in bef and h.hands == 2 and bef[k].hands == 1]
    gone = [k for k, h in bef.items() if k not in cur and h.hands == 1]
    undbl = [k for k, h in cur.items() if k in bef and h.hands == 1 and bef[k].hands == 2]
    if added:
        k = min(added, key=lambda k: (-amount._lvl(beat_of(k)), cur[k].s, -k))
        drop = {id(h) for h in members(k)}
        return [h for h in hs if id(h) not in drop], True
    if conv:
        for h in members(min(conv, key=lambda k: (cur[k].s, k))):
            h.hands, h.force_dbl = 1, False
        return hs, True
    if gone:
        free = _gaps_free(sorted(h.beat for h in hs), {round(h.beat, 4): amount._need(h) for h in hs}, tempo)
        for k in sorted(gone, key=lambda k: (amount._lvl(beat_of(k)), -bef[k].s, k)):
            src = sources(k)
            if src and all(free(h.beat) for h in src):
                return sorted(hs + [copy.copy(h) for h in src], key=lambda h: h.beat), True
    if undbl:
        for h in members(max(undbl, key=lambda k: (cur[k].s, -k))):
            h.hands = 2
        return hs, True
    return hs, False


def keep_parity(hits, before, groups, tempo, skip=None, head=None):
    """そろえる組の回の中と、回と回の間の片手の打点の数の偶奇を、足す・間引く前（before）と同じに戻す → (打点, 直した所の数)。
    head＝曲の頭の区切りの拍（parity_head・None＝見ない）: 曲の頭からそこまでの片手の数の偶奇も戻す（手ごとの曲の最初のノーツは振り下ろし＝
    基準も派生も同じ向きから始まるので、頭の区切りでの両手の振りの向きのそろい方を基準と同じにする・2026-12-13）。
    手はそれぞれ振りの向きを交互にするので、両手の向きのそろい方は片手の打点のたびに入れ替わる（_motif_breath）。写す側の回は手本の回の
    置き方に決めるので、手本の入りから写す側の入りまでの片手の数の偶奇が基準と変わると、写す側の入りでそろい方が合わず、振りの順が崩れた
    （回が切れ目なく続く所・Rain の拍 268 → 276 → 284 や 175 では入りの前を抜けない＝NLM の振りの警告）。組の回の中はどの回も同じ所を・
    回と回の間（組の印の無い打点）は1つずつ直す。最初の回より前・最後の回より後は直さない（決めた置き方が無い）。
    skip(打点) が真の打点では直さない（くり返しのセットの集まり＝keep_parity_sets が集まりごとに直す・数えるのは全部）"""
    hs = sorted(hits, key=lambda h: h.beat)
    n_fix = 0
    odd = lambda xs, a, b, ok=lambda h: True: sum(1 for h in xs if _in(h, a, b) and h.hands == 1 and ok(h)) % 2
    use = (lambda h: True) if skip is None else (lambda h: not skip(h))
    for g in groups:   # 組の回の中（手本の回で数え、どの回も同じ所を直す）
        a0, e0 = g['occ'][0]
        if odd(before, a0, e0) == odd(hs, a0, e0):
            continue
        cur = {round(h.beat - a0, 4): h for h in hs if _in(h, a0, e0) and use(h)}
        bef = {round(h.beat - a0, 4): h for h in before if _in(h, a0, e0) and use(h)}
        at = lambda xs, o: [h for h in xs for a, b in g['occ'] if _in(h, a, b) and abs(h.beat - a - o) < 1e-6]
        hs, ok = _flip_one(hs, before, cur, bef, lambda o: at(hs, o), lambda o: at(before, o), lambda o: a0 + o, tempo)
        n_fix += ok
    spans = sorted(o for g in groups for o in g['occ'])
    plain = lambda h: not getattr(h, 'motif', None) and use(h)
    for (_, a), (b, _) in zip(spans, spans[1:]):   # 回と回の間（数えるのは全部の片手・直すのは印の無い打点＝利用者の同じ振りも間引くと偶奇が変わる）
        if b <= a + 1e-6 or odd(before, a, b) == odd(hs, a, b):
            continue
        cur = {round(h.beat, 4): h for h in hs if _in(h, a, b) and plain(h)}
        bef = {round(h.beat, 4): h for h in before if _in(h, a, b) and plain(h)}
        hs, ok = _flip_one(hs, before, cur, bef, lambda x: [cur[x]], lambda x: [bef[x]], lambda x: x, tempo)
        n_fix += ok
    if head is not None and odd(before, HEAD0, head) != odd(hs, HEAD0, head):   # 曲の頭から最初の組の回まで（印の無い打点を直す）
        cur = {round(h.beat, 4): h for h in hs if _in(h, HEAD0, head) and plain(h)}
        bef = {round(h.beat, 4): h for h in before if _in(h, HEAD0, head) and plain(h)}
        hs, ok = _flip_one(hs, before, cur, bef, lambda x: [cur[x]], lambda x: [bef[x]], lambda x: x, tempo)
        n_fix += ok
    return hs, n_fix


HEAD0 = -1e6   # 曲の頭の区切りの始まり（parity_head の区間の頭＝どの打点より前）


def parity_head(groups, sets=None):
    """曲の頭の区切り＝最初の同じ音楽の区間の回・くり返しのセットの組の頭の一番前の拍（無ければ None）。派生は曲の頭から
    ここまでの片手の打点の数の偶奇を基準と同じに戻す（keep_parity・keep_parity_sets の head）。前は戻さず、足す・間引くで偶奇が
    変わると、流れの計算が手の最初の振りを振り上げにして合わせていた（手ごとの曲の最初のノーツは振り下ろし・__main__.FIRST_LIFT_W）"""
    starts = [g['occ'][0][0] for g in groups or []] + ([a for a, _ in sets.spans()] if sets is not None else [])
    return min(starts) if starts else None


def _gaps_free(occ, need, tempo):
    """amount.scale の free と同じ決まり（足す拍 b の前後の打点との間）＝ fn(b) → 足してよいか"""
    def free(b):
        i = bisect.bisect_left(occ, b - 0.75)
        while i < len(occ) and occ[i] <= b + 0.75:
            x = occ[i]
            nd = need.get(round(x, 4), 0.0)
            if abs(x - b) < max(amount.GAP_BEAT, nd) - 1e-6:
                return False
            if tempo is not None and abs(tempo.sec(x) - tempo.sec(b)) < (amount.DBL_SEC if nd else amount.GAP_SEC) - 1e-9:
                return False
            i += 1
        return True
    return free


def _grow_groups(hits, k, groups, cands, bars, secs, tempo, avoid=()):
    """同じ音楽の区間の組に打点を足す: 手本の回の小節ごとに打点の数を k 倍へ（amount.scale と同じ数え方・打点の無い小節は空のまま）。
    足す所は候補（cands＝amount.pool の形）を回の頭からの拍でまとめ、回の半分以上に音の立ち上がりがある所から（段・音のある回の数・強さの
    順）。どの回にも同じ所に足す（リズムのくり返しを崩さない）・どこかの回で前後が詰まる所には足さない・avoid（途切れ・NLM で直した所）の
    中の回には足さない → (打点, {'add': 足した打点の数, 'short': 足りなかった数（手本の回の数え）})"""
    st = {'add': 0, 'short': 0}
    if not groups:
        return hits, st
    hs = sorted(hits, key=lambda h: h.beat)
    occ = [h.beat for h in hs]
    need = {round(h.beat, 4): amount._need(h) for h in hs}
    free = _gaps_free(occ, need, tempo)
    in_avoid = lambda b: any(a - 1e-6 <= b < c - 1e-6 for a, c in avoid)
    added = []
    for gi, g in enumerate(groups):
        spans = g['occ']
        a0, e0 = spans[0]
        pooled = {}
        for c in cands:
            for j, (a, b) in enumerate(spans):
                if a - 1e-6 <= c[2] < b - 1e-6:
                    pooled.setdefault(round(c[2] - a, 4), {})[j] = c
        edges = [a0] + [x for x in bars if a0 + 1e-6 < x < e0 - 1e-6] + [e0]
        sup = (len(spans) + 1) // 2
        carry = 0.0
        for x0, x1 in zip(edges, edges[1:]):
            n_b = sum(1 for h in hs if x0 - 1e-6 <= h.beat < x1 - 1e-6)
            if not n_b:
                continue
            want_f = n_b * k + carry
            want = int(math.floor(want_f + 0.5))
            carry = want_f - want
            if want <= n_b:
                continue
            offs = [(o, d) for o, d in pooled.items() if x0 - a0 - 1e-6 <= o < x1 - a0 - 1e-6 and len(d) >= sup]
            offs.sort(key=lambda od: (min(c[0] for c in od[1].values()), -len(od[1]), -max(c[3].s for c in od[1].values()), od[0]))
            n = 0
            for o, d in offs:
                if n_b + n >= want:
                    break
                tg = [(j, a + o) for j, (a, b) in enumerate(spans) if a + o < b - 1e-6]
                # どこかの回で足せない所（途切れ・NLM で直した所・前後が詰まる）には、どの回にも足さない（1 つの回だけ打点が違うと置き方を
                # 写せず、回の中で振りの順が崩れた＝Rain の Expert で途切れにかかる回だけ足さず、NLM の振りの警告）
                if not tg or any(in_avoid(b) or not free(b) for _, b in tg):
                    continue
                best = min(d.values(), key=lambda c: (c[0], c[1]))[3]
                for j, b in tg:
                    on = d[j][3] if j in d else best
                    si, pi = amount._sec_phr(secs, b)
                    h = rhythm.Hit(b, 1, si, pi, on.kind, on.s, getattr(on, 'midi', 0.0))
                    h.motif = group_mark(g, gi, j)
                    added.append(h)
                    bisect.insort(occ, b)
                    need[round(b, 4)] = 0.0
                    st['add'] += 1
                n += 1
            st['short'] += max(0, want - n_b - n)
    return sorted(hs + added, key=lambda h: h.beat), st


def _bars_of(bars, end):
    edges = list(bars) + [end]
    return [(edges[i], edges[i + 1]) for i in range(len(edges) - 1) if edges[i + 1] > edges[i] + 1e-6]


def _prot(h, heads, firsts):
    """間引かない打点: 小節の頭・区間の頭（区間の最初の打点）・途切れの戻り・キックで決めた所・同じ振りの区間の最初・残したノーツ"""
    return (getattr(h, 'kept', False) or getattr(h, 'reentry', False) or getattr(h, 'force_strong', False)
            or round(h.beat, 4) in heads or id(h) in firsts)


def _del_key(h, st, fast=(), nest=None):
    """間引く順（小さい方から）: 両手のすぐ隣（fast＝同じ手が最短の間より速く続く打点）→ 間の難易度に無い打点・下の難易度にもある打点は
    後（nest＝(上, 下) の拍の集まり・入れ子にする）→ 目盛りの弱い所（3連符など → 1/4 拍 → 半拍の裏 → 拍の頭）・強さの弱い物・後ろの物"""
    b = round(h.beat, 4)
    up, lo = nest or (None, None)
    return (id(h) not in fast, up is None or b in up, lo is not None and b in lo, -amount._lvl(h.beat), h.s + st.get(b, 0.0), -h.beat)


def _fast_ids(hits, tempo, gap):
    """両手の前後 gap 秒より近い片手の打点の id（両手で両方の手が振った直後・直前なので、どちらの手でも同じ手が速く続く）"""
    hs = sorted(hits, key=lambda h: h.beat)
    out = set()
    for i, h in enumerate(hs):
        if h.hands != 1:
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(hs) and hs[j].hands == 2 and abs(tempo.sec(hs[j].beat) - tempo.sec(h.beat)) < gap - 1e-9:
                out.add(id(h))
    return out


def _thin_bars(hs, k, spans, heads, firsts, st, fast=(), nest=None):
    """小節ごとに打点の数を k 倍へ（両手と間引かない打点は残す・端数は次の小節へ送る）→ 消す打点の id の集まり。
    両手のすぐ隣（fast）は数によらず消す（下の難易度で同じ手が速く続かないように・ほかの小節の倍率は thin が合わせ直す）"""
    drop, carry, i = set(), 0.0, 0
    hs = sorted(hs, key=lambda h: h.beat)
    for a, b in spans:
        bh = []
        while i < len(hs) and hs[i].beat < b - 1e-6:
            if hs[i].beat >= a - 1e-6:
                bh.append(hs[i])
            i += 1
        if not bh:
            continue
        want_f = len(bh) * k + carry
        want = int(math.floor(want_f + 0.5))
        carry = want_f - want
        order = sorted((h for h in bh if h.hands == 1 and not _prot(h, heads, firsts)), key=lambda h: _del_key(h, st, fast, nest))
        n = max(0, len(bh) - want)
        for j, h in enumerate(order):
            if j < n or id(h) in fast:
                drop.add(id(h))
    return drop


# ---- くり返しのセット（--rep-sets・automap/nest.py・docs/方針.md 6.50）を派生でもそろえる（2026-11-30） ----
# 前は派生が基準の報告の表から左右逆の印を付けるだけで、間引く・足すは今まで通り（前の単位と後ろの単位で違う所を音の弱い順に）＝派生では
# 左右逆が崩れた（基準 Expert+ から下 1 段で、両方にある打点の左右逆 桃源郷 69%・基準でも派生でも左右逆の組 桃源郷 3/8）。
# 同じ音楽の区間の組（どの回も同じ所を間引く・足す・両手も同じ所・片手の数の偶奇を戻す）と同じ考えを、基準で左右逆になった組の前の単位と
# 後ろの単位（切った続きの最後の組は合う部分だけ）にもつなぐ: 「同じ所」は前の単位の拍 x と後ろの単位の拍 x+U・同じ音楽の区間の回どうしの
# 同じ拍（回の中にあるセットは写す側の回の同じ所も）をたどってつながった位置の集まり（SetLinks.comp）。集まりの一番前の位置が決め手
# （間引く・足すは決め手と同じに・できない所があればどれも元のまま）。セットを 1 つも通らない集まり（同じ音楽の区間だけ）は今まで通り。
G48 = 48   # 位置の目盛り（1/48 拍・nest・__main__._sets_at と同じ）


def _p48(b):
    return int(round(b * G48))


class SetLinks:
    """派生でそろえるくり返しのセットの組 pairs＝[(前の単位の頭 a, 単位の長さ U, 切った拍 cut)]（基準で手を入れ替えた左右逆になった組）と、
    派生でそろえる同じ音楽の区間の組 groups（check_groups）→ 「同じ所」の位置（1/48 拍）のつながり"""

    def __init__(self, pairs, groups=()):
        self.pairs = sorted((_p48(a), _p48(U), _p48(c)) for a, U, c in pairs)
        self.groups = list(groups)
        self.occ = [[(_p48(x), _p48(y)) for x, y in g['occ']] for g in groups]
        self._memo, self._all = {}, {}

    def _set_nb(self, p):
        out = []
        for a, U, c in self.pairs:
            if a <= p < a + U - c:
                out.append(p + U)
            elif a + U <= p < a + 2 * U - c:
                out.append(p - U)
        return out

    def _group_nb(self, p):
        out = []
        for occ in self.occ:
            for x, y in occ:
                if x <= p < y:
                    out += [x2 + p - x for x2, y2 in occ if x2 != x and x2 + p - x < y2]
                    break
        return out

    def comp(self, p):
        """位置 p とつながった位置の集まり（frozenset）か None（くり返しのセットのつながりを 1 つも通らない）"""
        if p in self._memo:
            return self._memo[p]
        seen, todo, via = {p}, [p], False
        while todo and len(seen) < 512:
            q = todo.pop()
            s_nb = self._set_nb(q)
            via = via or bool(s_nb)
            for r in s_nb + self._group_nb(q):
                if r not in seen:
                    seen.add(r)
                    todo.append(r)
        out = frozenset(seen) if via else None
        for q in seen:
            self._memo[q] = out
            self._all[q] = frozenset(seen)
        return out

    def comp_all(self, p):
        """位置 p とつながった位置の集まり（くり返しのセットを通らない＝同じ音楽の区間の回の同じ所だけの物も・偶奇を直す時の集まり）"""
        if p not in self._all:
            self.comp(p)
        return self._all[p]

    def linked(self, h):
        return self.comp(_p48(h.beat)) is not None

    def follower(self, b):
        """拍 b が集まりの決め手（一番前の位置）でない位置か（足す候補から外す＝決め手に足した物を写す）"""
        c = self.comp(_p48(b))
        return c is not None and _p48(b) != min(c)

    def spans(self):
        """組の前の単位 [(a, a+U)]（拍・片手の数の偶奇を見る所）"""
        return [(a / G48, (a + U) / G48) for a, U, c in self.pairs]


def _user_motif(h):
    m = getattr(h, 'motif', None)
    return bool(m) and not m.get('auto')


def _sets_members(hits, L):
    """打点 → [(集まり, その位置の打点の並び（拍の順）)]（セットの集まりだけ・集まりごとに 1 回）"""
    by = {}
    for h in hits:
        by.setdefault(_p48(h.beat), []).append(h)
    out, done = [], set()
    for p in sorted(by):
        if p in done:
            continue
        cp = L.comp(p)
        if cp is None:
            continue
        done |= cp
        out.append((cp, [h for q in sorted(cp) for h in by.get(q, ())]))
    return out


def _sets_thin(hits, drop, L, can_drop, fast=()):
    """間引き（_thin_once）のセットの集まり: 決め手（一番前の打点）を消す・どれかが両手のすぐ隣（fast）なら集まりのどれも消す（消せない打点が
    あればどれも残す）・ほかはどれも残す。利用者の同じ振り・残したノーツのある集まりは触らない"""
    drop = set(drop)
    for cp, mem in _sets_members(hits, L):
        if len(mem) < 2 or any(_user_motif(h) or getattr(h, 'kept', False) for h in mem):
            continue
        ids = {id(h) for h in mem}
        if (id(mem[0]) in drop or any(id(h) in fast for h in mem)) and all(can_drop(h) for h in mem):
            drop |= ids
        else:
            drop -= ids
    return drop


def _sets_units(units, hits, L, need):
    """両手・片手にする候補のまとまり units＝[(打点の並び, 強さ)] を、セットの集まりでつなぐ: 同じ集まりにかかるまとまりは 1 つに（強さは
    平均）。集まりの打点のうち need(打点) が真の物がどれもまとまりに入っていなければ、そのまとまりは使わない（集まりの一部だけ変えない）"""
    comp_of = {id(h): L.comp(_p48(h.beat)) for hs, _ in units for h in hs}
    par = list(range(len(units)))

    def root(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    first = {}
    for i, (hs, _) in enumerate(units):
        for h in hs:
            c = comp_of[id(h)]
            if c is not None:
                if c in first:
                    par[root(i)] = root(first[c])
                else:
                    first[c] = i
    by = {}
    for i in range(len(units)):
        by.setdefault(root(i), []).append(i)
    pos = {}
    for h in hits:
        pos.setdefault(_p48(h.beat), []).append(h)
    out = []
    for r, ix in by.items():
        hs = [h for i in ix for h in units[i][0]]
        cs = {comp_of[id(h)] for h in hs} - {None}
        if cs:
            got = {id(h) for h in hs}
            if any(need(q) and id(q) not in got for c in cs for p in c for q in pos.get(p, ())):
                continue
            hs = sorted(hs, key=lambda h: h.beat)
        out.append((hs, sum(units[i][1] for i in ix) / len(ix)))
    return out


def _sets_grow(out, orig, L, groups, secs, tempo, avoid=()):
    """足す（thicken）のセットの集まり: 決め手（一番前の位置）に足した打点は集まりの空いた位置のどれにも写す（どこかで前後が詰まる・avoid
    の中なら決め手のも抜く）・決め手に足していない集まりに足した打点は抜く → (打点, 足した数, 抜いた数)。orig＝足す前の打点の位置"""
    by = {}
    for h in out:
        by.setdefault(_p48(h.beat), h)
    added = sorted(p for p in by if p not in orig)
    rm, put, done = set(), [], set()
    in_avoid = lambda b: any(a - 1e-6 <= b < c - 1e-6 for a, c in avoid)
    for p in added:
        if p in done:
            continue
        cp = L.comp(p)
        if cp is None:
            continue
        done |= cp
        A = [q for q in cp if q in by and q not in orig]
        lead = min(cp)
        if lead in by and lead not in orig:
            put.append((lead, [q for q in sorted(cp) if q not in by], A))
        else:
            rm |= set(A)
    hs = [h for h in out if _p48(h.beat) not in rm]
    occ = sorted(h.beat for h in hs)
    need = {round(h.beat, 4): amount._need(h) for h in hs}
    free = _gaps_free(occ, need, tempo)
    n_add, n_rm = 0, len(rm)
    drop = set()
    for lead, E, A in put:
        bs = [q / G48 for q in E]
        if any(in_avoid(b) or not free(b) for b in bs):
            drop |= set(A)
            n_rm += len(A)
            continue
        h0 = by[lead]
        for b in bs:
            si, pi = amount._sec_phr(secs, b)
            h = rhythm.Hit(b, h0.hands, si, pi, h0.src, h0.s, getattr(h0, 'midi', 0.0))
            for gi, g in enumerate(groups):
                k = next((k for k, (x, y) in enumerate(g['occ']) if x - 1e-6 <= b < y - 1e-6), None)
                if k is not None:
                    h.motif = group_mark(g, gi, k)
                    break
            hs.append(h)
            bisect.insort(occ, b)
            need[round(b, 4)] = 0.0
            n_add += 1
    if drop:
        hs = [h for h in hs if _p48(h.beat) not in drop]
    return sorted(hs, key=lambda h: h.beat), n_add, n_rm


def keep_parity_sets(hits, before, L, tempo, groups=None, head=None):
    """片手の打点の数の偶奇を、足す・間引く前（before）と同じに戻す: くり返しのセットの組の前の単位（前の単位の頭から後ろの単位の頭まで＝
    手を入れ替えた左右逆は、後ろの単位の頭で両手の振りの向きのそろい方が前の単位の頭と合わないと置けない）と、同じ音楽の区間の組 groups の
    手本の回・回と回の間（keep_parity が見る所＝セットの位置は keep_parity では直さないので、ここで直す）。直すのは集まりごと（同じ所の
    どの位置も同じに・SetLinks.comp_all＝セットを通らない同じ音楽の区間の回の同じ所も）・直す所の中では奇数個・偶奇の合っているほかの見る所の
    中では偶数個の打点が変わる集まりだけ（ほかの偶奇を崩さない）→ (打点, 直した所の数)。groups＝None は L の組（SetLinks を作った時の組）。
    thin／thicken は倍率を合わせる回ごとに直してから量を測る（直す分も量に入れる＝前は後で直して打点が戻り、目安より 4% 多かった）。
    前は同じ音楽の区間の組の見る所を直さず（keep_parity はセットの位置を直さない）、手本の回の中にセットのある組で写す側の回の入りの
    そろい方が合わず、写す側の置き方が手本と離れた（ハロの Hard 100 → 94%）。head＝曲の頭の区切り（keep_parity と同じ・曲の頭からの区間も見る所に）"""
    groups = L.groups if groups is None else groups
    hs = sorted(hits, key=lambda h: h.beat)
    n_fix = 0
    odd = lambda xs, a, b: sum(1 for h in xs if _in(h, a, b) and h.hands == 1) % 2
    occ = sorted(o for g in groups for o in g['occ'])
    regs = L.spans() + [g['occ'][0] for g in groups] + [(x, y) for (_, x), (y, _) in zip(occ, occ[1:]) if y > x + 1e-6]
    if head is not None:
        regs.append((HEAD0, head))
    grp = L.comp_all
    for _ in range(2):
        bad = [i for i, r in enumerate(regs) if odd(before, *r) != odd(hs, *r)]
        if not bad:
            break
        for i in bad:
            a0, e0 = regs[i]
            if odd(before, a0, e0) == odd(hs, a0, e0):
                continue
            even = [(_p48(x), _p48(y)) for j, (x, y) in enumerate(regs) if j != i and odd(before, x, y) == odd(hs, x, y)]
            lo, hi = _p48(a0), _p48(e0)

            def ok_k(p, xs):
                ps = [_p48(h.beat) for h in xs if _p48(h.beat) in grp(p)]
                return (sum(1 for q in ps if lo <= q < hi) % 2 == 1
                        and all(sum(1 for q in ps if x <= q < y) % 2 == 0 for x, y in even))
            cur = {_p48(h.beat): h for h in hs if _in(h, a0, e0) and not _user_motif(h)}
            bef = {_p48(h.beat): h for h in before if _in(h, a0, e0) and not _user_motif(h)}
            # 位置ごとに 1 つの決め方（今と前の両方で同じ位置を外す＝足した・消したの見分けを変えない）: 今ある位置は今の打点で・前にあった位置は前の打点で
            el = {p for p in set(cur) | set(bef) if (p not in cur or ok_k(p, hs)) and (p not in bef or ok_k(p, before))}
            cur = {p: h for p, h in cur.items() if p in el}
            bef = {p: h for p, h in bef.items() if p in el}
            hs, ok = _flip_one(hs, before, cur, bef, lambda p: [h for h in hs if _p48(h.beat) in grp(p)],
                               lambda p: [h for h in before if _p48(h.beat) in grp(p)], lambda p: p / G48, tempo)
            n_fix += ok
    return hs, n_fix


def _units(hits):
    """同じ振りの打点をまとめる → (同じ振りでない打点, {まとまり: {区間の頭: [打点]}})"""
    free, mot = [], {}
    for h in hits:
        m = getattr(h, 'motif', None)
        if m and not getattr(h, 'kept', False):
            mot.setdefault(m.get('key'), {}).setdefault(m['b0'], []).append(h)
        else:
            free.append(h)
    return free, mot


def _off(h):
    return round(h.beat - h.motif['b0'], 4)


def _model(occs):
    """同じ振りのまとまりの手本にする回（打点の一番多い回・同じなら前の回）"""
    return min(occs.items(), key=lambda kv: (-len(kv[1]), kv[0]))


def _dbl_score(h, acc, heads, firsts):
    """両手のままにしたい強さ（小さい方から片手にする）"""
    return (acc.get(round(h.beat, 4), 0.0) + h.s + 0.5 * (amount._lvl(h.beat) == 0) + 1.0 * (round(h.beat, 4) in heads)
            + 2.0 * (id(h) in firsts or getattr(h, 'reentry', False)) + 1.0 * bool(getattr(h, 'force_dbl', False)))


def _thin_once(hits, k, dbl_share, spans, heads, st, acc, tempo, gap, nest=None, want_dbl=None, sets=None):
    """1回の間引き（倍率 k・両手の割合の目安 dbl_share・gap＝派生の同じ手の最短の間）→ (打点, 消した数, 片手にした両手の数)。
    sets＝くり返しのセットの組（SetLinks・None＝前と同じ）: 組の前の単位と後ろの単位は同じ所を消す・同じ所を片手にする"""
    fast = _fast_ids(hits, tempo, gap)
    free, mot = _units(hits)
    firsts, seen = set(), set()
    for h in sorted(free, key=lambda h: h.beat):
        if h.sec_i not in seen:
            seen.add(h.sec_i)
            firsts.add(id(h))
    drop = _thin_bars(free, k, spans, heads, firsts, st, fast, nest)
    mfirst = set()
    for key, occs in mot.items():   # 同じ振り: 手本にする回で消す所を決め、どの回も同じ所（区間の頭からの拍）を消す
        _, mh = _model(occs)
        mf = {id(min(mh, key=lambda h: h.beat))}
        # 回の中は小節で分けず1つにまとめて数える（短い区間が小節の境目をまたぐと、小節ごとの端数で消す所が決まり、入れ子の順が効かなかった）
        whole = [(min(h.beat for h in mh) - 1e-3, max(h.beat for h in mh) + 1e-3)]
        md = _thin_bars(mh, k, whole, heads, mf, st, fast, nest)
        offs = {_off(h) for h in mh if id(h) in md}
        for hs in occs.values():
            first = min(hs, key=lambda h: h.beat)
            mfirst.add(id(first))
            for h in hs:
                if _off(h) in offs and h is not first and not getattr(h, 'force_strong', False):
                    drop.add(id(h))
    if sets is not None:
        drop = _sets_thin(hits, drop, sets, lambda h: h.hands == 1 and id(h) not in mfirst and not _prot(h, heads, firsts), fast)
    out = [h for h in hits if id(h) not in drop]
    # 両手を片手に（人の譜面の両手の割合の比へ）: 弱い両手から。同じ振りの両手は、どの回も同じ所を
    own = [h for h in out if not getattr(h, 'kept', False)]
    n2, want2, conv = sum(h.hands == 2 for h in own), int(round(dbl_share * len(own))) if want_dbl is None else want_dbl, 0
    if n2 > want2:
        free2, mot2 = _units(out)
        cand = [([h], _dbl_score(h, acc, heads, firsts)) for h in free2 if h.hands == 2 and not getattr(h, 'kept', False)]
        for occs in mot2.values():
            by_off = {}
            for hs in occs.values():
                for h in hs:
                    if h.hands == 2:
                        by_off.setdefault(_off(h), []).append(h)
            for hs in by_off.values():
                cand.append((hs, sum(_dbl_score(h, acc, heads, set()) for h in hs) / len(hs) + 0.5))
        if sets is not None:   # くり返しのセットの集まりは、どの位置の両手も一緒に片手に（残したノーツの両手がある集まりは片手にしない）
            cand = _sets_units(cand, out, sets, lambda h: h.hands == 2)
        for hs, _ in sorted(cand, key=lambda t: (t[1], t[0][0].beat)):
            if n2 <= want2:
                break
            for h in hs:
                h.hands, h.force_dbl = 1, False
            n2 -= len(hs)
            conv += len(hs)
    return out, len(hits) - len(out), conv


def _copy(hits):
    return [copy.copy(h) for h in hits]


def _with_bonus(acc, dbonus):
    """両手の順の強さ（accent_at）にドラムの種類の上乗せ（drummap.bonus・--drum-map の時だけ）を足す"""
    if not dbonus:
        return acc
    return {k: acc.get(k, 0.0) + dbonus.get(k, 0.0) for k in set(acc) | set(dbonus)}


def thin(hits, ratio, bars, end, tempo, ons, base, target, nest=None, dbonus=None, want_dbl=None, sets=None):
    """下の難易度: 基準の打点を弱い物から間引く（小節ごとに同じ倍率・小節の頭・区間の頭・途切れの戻りは残す・同じ振りはどの回も同じ所を）。
    両手は人の譜面の両手の割合の比（HUMAN の double）で片手にする。1秒のノーツが基準の ratio 倍になるまで倍率を動かす。
    nest＝(上, 下): 基準との間の難易度（上）・下の難易度（下）の打点の拍の集まり（どちらも無ければ None）＝上に無い打点から・下にある打点は
    後に間引く（人の譜面は易しい難易度の打点の 97〜98% が1つ上にもある・NLM の譜面チェックの timingDifference）
    want_dbl＝両手を片手にする数の目安（--drum-map の派生＝前の作りの数・None＝人の譜面の両手の割合の比）
    sets＝くり返しのセットの組（SetLinks・--rep-sets の派生・None＝前と同じ）＝組の前の単位と後ろの単位は同じ所を間引く・片手にする
    → (打点, 報告の数 {target, before, after, k, del, conv, far, …})"""
    base_nps = amount.measure(hits, tempo)
    goal = base_nps * ratio
    nh = [h for h in hits if not getattr(h, 'kept', False)]
    dbl_share = sum(h.hands == 2 for h in nh) / max(1, len(nh)) * human_rel(base, target, 'double')
    spans = _bars_of(bars, end)
    heads = {round(a, 4) for a, _ in spans}
    st, acc = strength_at(ons), _with_bonus(accent_at(ons), dbonus)
    gap = min_gap(base, target)
    k, best, tried = ratio, None, []
    for _ in range(12):
        k = min(1.0, max(0.05, k))
        if any(abs(k - x) < 1e-6 for x in tried):
            break
        tried.append(k)
        out, nd, nc = _thin_once(_copy(hits), k, dbl_share, spans, heads, st, acc, tempo, gap, nest, want_dbl, sets)
        if sets is not None:   # くり返しのセットの組の前の単位の片手の数の偶奇（直す分も量に入れて倍率を合わせる）
            out, _ = keep_parity_sets(out, hits, sets, tempo)
        v = amount.measure(out, tempo)
        if best is None or abs(v - goal) < abs(best[1] - goal) - 1e-12:
            best = (out, v, k, nd, nc)
        if abs(v - goal) <= TOL * goal or v <= 0:
            break
        k = k * goal / v
    out, v, k, nd, nc = best
    return out, {'target': goal, 'before': base_nps, 'after': v, 'k': k, 'del': nd, 'conv': nc, 'add': 0, 'short': 0, 'dbl': 0,
                 'dbl_share': dbl_share, 'far': abs(v - goal) > amount.FAR * goal}


def _dbl_ok(h, hs, idx, tempo):
    """片手の打点 h を両手にしてよいか: 前後 1/2 拍（と 0.12 秒）に打点が無い・前後の両手との間の片手の打点が偶数個（DBL_EVEN_SPAN 拍まで）"""
    i = idx[id(h)]
    for j in (i - 1, i + 1):
        if 0 <= j < len(hs):
            q = hs[j]
            if abs(q.beat - h.beat) < DBL_FREE - 1e-6 or abs(tempo.sec(q.beat) - tempo.sec(h.beat)) < DBL_SEC:
                return False
    for step in (-1, 1):
        n, j = 0, i + step
        while 0 <= j < len(hs) and abs(hs[j].beat - h.beat) <= DBL_EVEN_SPAN:
            if hs[j].hands == 2:
                if n % 2:
                    return False
                break
            n += 1
            j += step
    return True


def _dbl_units(own, acc, in_avoid):
    """片手を両手にする候補のまとまり → [(打点の並び, 強さ)]（強い順に使う）。ふつうの打点は1つずつ・自動の同じ振りの組（派生でそろえる組）は
    回の頭からの拍が同じ打点をどの回もまとめて（どの回にもある所だけ）。利用者の同じ振りの打点は両手にしない（今まで通り）"""
    sc = lambda h: acc.get(round(h.beat, 4), 0.0) + 0.3 * (amount._lvl(h.beat) == 0)
    ok = lambda h: h.hands == 1 and amount._lvl(h.beat) <= 1 and not in_avoid(h.beat)
    units = [([h], sc(h)) for h in own if ok(h) and not getattr(h, 'motif', None)]
    n_occ, by = {}, {}
    for h in own:
        m = getattr(h, 'motif', None)
        if m and m.get('auto'):
            n_occ.setdefault(m['key'], set()).add(m['b0'])
            if ok(h):
                by.setdefault((m['key'], round(h.beat - m['b0'], 4)), []).append(h)
    for (key, _), hs in by.items():
        if len({h.motif['b0'] for h in hs}) == len(n_occ[key]):
            units.append((sorted(hs, key=lambda h: h.beat), sum(sc(h) for h in hs) / len(hs)))
    return sorted(units, key=lambda u: (-u[1], u[0][0].beat))


def thicken(hits, ratio, bars, end, tempo, ons, secs, base, target, avoid=(), groups=(), dbonus=None, want_dbl=None, sets=None):
    """上の難易度: 基準の打点は全部残し、拾った候補から打点を足す（amount.pool の段の順＝半拍の歌・キック・スネア・楽器 → 半拍の
    ハイハット → 1/4 拍・小節ごとに同じ倍率＝amount.scale）。片手の強い打点を両手に（人の譜面の両手の割合の比へ）。avoid＝足さない
    範囲（途切れ・利用者の同じ振りの区間・残したクリップ）。groups＝派生でそろえる同じ音楽の区間の組（check_groups・印は mark_groups）:
    組の回にはどの回も同じ所に足し（_grow_groups）、両手もどの回も同じ所を。want_dbl＝両手の数の目安（--drum-map の派生＝前の作りの数）。
    sets＝くり返しのセットの組（SetLinks・None＝前と同じ）＝組の前の単位と後ろの単位の同じ所に足す・同じ所を両手に → (打点, 報告の数)"""
    base_nps = amount.measure(hits, tempo)
    goal = base_nps * ratio
    nh = [h for h in hits if not getattr(h, 'kept', False)]
    dbl_share = min(0.35, sum(h.hands == 2 for h in nh) / max(1, len(nh)) * human_rel(base, target, 'double'))
    spans = [o for g in groups for o in g['occ']]
    in_g = lambda b: any(a - 1e-6 <= b < c - 1e-6 for a, c in spans)
    pool = amount.pool(ons, tempo, end, avoid)
    cands = [c for c in pool if not in_g(c[2])] if spans else pool   # 組の回の中は _grow_groups が（回ごとに別々に足さない）
    g_cands = [c for c in pool if in_g(c[2])]
    if sets is not None:   # くり返しのセットの集まりは決め手（一番前の位置）にだけ足し、ほかの位置へ写す（_sets_grow）
        cands = [c for c in cands if not sets.follower(c[2])]
        g_cands = [c for c in g_cands if not sets.follower(c[2])]
        orig = {_p48(h.beat) for h in hits}
    acc = _with_bonus(accent_at(ons), dbonus)
    in_avoid = lambda b: any(a - 1e-6 <= b < c - 1e-6 for a, c in avoid)
    k, best, tried = ratio, None, []
    for _ in range(12):
        k = min(amount.K_RANGE[1], max(1.0, k))
        if any(abs(k - x) < 1e-6 for x in tried):
            break
        tried.append(k)
        out, stg = _grow_groups(_copy(hits), k, groups, g_cands, bars, secs, tempo, avoid)
        out, sti = amount.scale(out, k, bars, end, cands, secs, tempo)
        sti = {'add': sti['add'] + stg['add'], 'short': sti['short'] + stg['short'], 'g_add': stg['add']}
        if sets is not None:
            out, s_add, s_rm = _sets_grow(out, orig, sets, groups, secs, tempo, avoid)
            sti['add'] += s_add - s_rm
            sti['s_add'] = s_add
        hs = sorted(out, key=lambda h: h.beat)
        idx = {id(h): i for i, h in enumerate(hs)}
        own = [h for h in hs if not getattr(h, 'kept', False)]
        n2, want2, nd = sum(h.hands == 2 for h in own), int(round(dbl_share * len(own))) if want_dbl is None else want_dbl, 0
        if n2 < want2:
            units = _dbl_units(own, acc, in_avoid)
            if sets is not None:   # セットの集まりはどの位置の片手も一緒に両手に（どこかの位置が両手にできなければどれもしない）
                units = sorted(_sets_units(units, own, sets, lambda h: h.hands == 1), key=lambda u: (-u[1], u[0][0].beat))
            for unit, _ in units:
                if n2 >= want2:
                    break
                done = []
                for h in unit:   # 1つずつ確かめて両手に（同じ組の回どうしが近いと、前の回を両手にしたことで後の回の偶奇が変わる）
                    if not _dbl_ok(h, hs, idx, tempo):
                        break
                    h.hands = 2
                    done.append(h)
                if len(done) < len(unit):
                    for h in done:
                        h.hands = 1
                    continue
                n2 += len(unit)
                nd += len(unit)
        if sets is not None:   # くり返しのセットの組の前の単位の片手の数の偶奇（直す分も量に入れて倍率を合わせる）
            hs, _ = keep_parity_sets(hs, hits, sets, tempo)
        v = amount.measure(hs, tempo)
        prev = best[1] if best else None
        if best is None or abs(v - goal) < abs(best[1] - goal) - 1e-12:
            best = (hs, v, k, sti, nd)
        if abs(v - goal) <= TOL * goal:
            break
        if prev is not None and abs(v - prev) < 1e-9 and v < goal:
            break   # 倍率を上げても増えない（拾える打点が足りない）
        nk = k * goal / v if v > 0 else k * 1.5
        if (nk > k and k >= amount.K_RANGE[1]) or (nk < k and k <= 1.0):
            break
        k = nk
    hs, v, k, sti, nd = best
    info = {'target': goal, 'before': base_nps, 'after': v, 'k': k, 'del': 0, 'conv': 0, 'add': sti['add'], 'short': sti['short'],
            'g_add': sti['g_add'], 'dbl': nd, 'dbl_share': dbl_share, 'far': abs(v - goal) > amount.FAR * goal}
    if info['far'] and v < goal:
        info['why'] = _short_why(hits, hs, tempo, pool, avoid)
    return hs, info


def _short_why(hits, out, tempo, pool, avoid):
    """足りなかった訳の数（報告の文の元）: 1/4 拍の升を全部埋めた時の1秒のノーツ・足さない範囲が曲に占める割合・拾った候補のうち使った数"""
    hs = [h for h in hits if tempo.sec(h.beat) >= amount.T_MIN]
    if len(hs) < 2:
        return {}
    b0, b1 = min(h.beat for h in hs), max(h.beat for h in hs)
    span = tempo.sec(b1) - tempo.sec(b0)
    cover = sum(max(0.0, min(c, b1) - max(a, b0)) for a, c in _merge_spans(avoid)) / max(1e-9, b1 - b0)
    got = {round(h.beat, 4) for h in out}
    return {'ceil': (b1 - b0) * 4 / span if span > 0 else 0.0, 'avoid': cover, 'pool': len(pool),
            'used': sum(1 for c in pool if round(c[2], 4) in got)}


def _merge_spans(spans):
    """重なる範囲をまとめる [(a, b)]"""
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


# ---- 流れの計算 ----
W_RESET = 60.0   # 派生の流れの計算の「休みの後で振りの順を戻す」減点（基準に寄せる重みがあると、休みの後で振りの順を戻して基準の
                 # 向きに合わせ、NLM の振りの警告が出た・こだまの Expert で 1）。1回目の計算の手と振りの向きのまま狙いを基準のマスに
                 # し直してもう一度計算する案は、同じ置き方の割合がほぼ変わらず（48.5〜72%）時間だけ倍になったので捨てた
                 # 30 → 60（2026-11-10）: 流れの計算の先読みが振りの順のやり直しを見込むようにしたら、こだまの Expert で 1（右手の拍 336→339・
                 # 間引いてできた 1.5 秒の間）。基準の作り直し（__main__.W_RESET）も 60


# ---- 報告の数 ----

def measures(notes, tempo):
    """ノーツ → {events, nps, double（打点あたり）, quarter（打点の間が 1/4 拍の割合）, gap_min・gap_q10（同じ手の振りの間の
    一番短い・速い方から1割・秒）}"""
    at = swings(notes, tempo)
    bs = sorted(at)
    r = {'events': len(bs), 'nps': stats.summarize(notes, tempo).get('nps', 0.0)}
    r['double'] = sum(len(f) == 2 for f in at.values()) / max(1, len(bs))
    gaps = [b - a for a, b in zip(bs, bs[1:])]
    r['quarter'] = sum(abs(g - 0.25) < 0.01 for g in gaps) / max(1, len(gaps))
    hg = []
    for c in (0, 1):
        ts = [tempo.sec(b) for b in bs if c in at[b]]
        hg += [y - x for x, y in zip(ts, ts[1:])]
    hg.sort()
    r['gap_min'] = hg[0] if hg else None
    r['gap_q10'] = hg[len(hg) // 10] if hg else None
    return r


def nest_pick(proj, base, target, extra=()):
    """入れ子にする相手の名前 (上, 下): 上＝基準と派生の間の難易度でノーツのある物（extra＝同じ展開で一緒に作る派生も数える）のうち
    派生に一番近い物・下＝派生より下の難易度でノーツのある物のうち一番近い物（extra は数えない＝1つずつ作る順では後で作る）。
    2026-11-02: 上を「基準に一番近い物」で選んでいた（Expert+ から Normal を作ると Expert に入れ子・間の Hard には入れ子にならない）のを、
    説明どおり派生に一番近い物に直した（NLM の timingDifference は1つ上の難易度と比べる）"""
    i, j = diffs.ORDER.index(diffs.name_of(target)), diffs.ORDER.index(diffs.name_of(base))
    has = lambda d: (diffs.key(d) in proj['difficulties'] and diffs.notes_in(proj['difficulties'][diffs.key(d)]))
    lo_i, hi_i = sorted((i, j))
    mid = [d for d in diffs.ORDER[lo_i + 1:hi_i] if d in extra or has(d)]
    below = [d for d in diffs.ORDER[:i] if has(d)] if i < j else []
    up = (mid[0] if i < j else mid[-1]) if mid else None
    return up, (below[-1] if below else None)


def same_place(base_at, notes, tempo):
    """派生のノーツのうち基準と同じ拍・手・マス・向きの割合（same）・同じ拍・手・マスの割合（cell）と、派生の打点のうち基準にもある割合（common）"""
    d = swings(notes, tempo)
    n = sum(len(f) for f in d.values())
    same = sum(1 for b, f in d.items() for c, v in f.items() if base_at.get(b, {}).get(c) == v)
    cell = sum(1 for b, f in d.items() for c, v in f.items() if (base_at.get(b, {}).get(c) or (None, None))[:2] == v[:2])
    common = sum(1 for b in d if b in base_at)
    return {'same': same / max(1, n), 'cell': cell / max(1, n), 'common': common / max(1, len(d)), 'events': len(d),
            'base_events': len(base_at)}


# ---- ドラムの種類で両手（--drum-map）の派生（2026-11-28） ----
# 前は基準の今の両手（スネアの所へ入れ替えた後）から間引く・足す順にスネアの上乗せ（dbonus）を足していた＝両手の位置が違うと、両手の隣の速い
# 片手の間引き・両手を足せる所（前後の空き・間の片手の偶奇）・同じ音楽の区間の偶奇の直しが変わり、派生の両手の数が前の作りとずれた
# （こだま Expert+ 204 → 193・BURN Hard 61 → 68）。→ 基準の作り直しが入れ替えた組を報告に書き（DRUM_LINE）、派生は基準の両手を入れ替える前に
# 戻して（drum_undo）上乗せ無しで同じ決まりで作った派生の両手の数（前の作りの数）を数え、基準の今の両手から上乗せ付きで作る派生をその数に
# そろえる（thin／thicken の want_dbl・同じ音楽の区間の偶奇の直しの後は fit_doubles）＝どこを両手にするかは今まで通り（下の難易度の両手は
# 基準の両手の拍・その種類の鳴っている所が残る）。行の無い報告（この印より前の版の基準）は前の決め方（上乗せだけ・数はそろえない）
DRUM_LINE = '- ドラムの種類で両手の入れ替え（作る側が読む・derive.parse_drum）: '


def drum_line(rep):
    """基準のドラムの種類で両手の報告の元（drummap.apply の rep）→ 報告の行（入れ替えた組）か ''"""
    if not rep or rep.get('moves') is None:
        return ''
    return DRUM_LINE + json.dumps([[list(x), list(y)] for x, y in rep['moves']], separators=(',', ':'))


def parse_drum(md):
    """報告の中身 → 入れ替えた組 [(片手にした拍の並び, 両手にした拍の並び)] か None（行が無い・読めない）"""
    for ln in (md or '').splitlines():
        if ln.startswith(DRUM_LINE):
            try:
                return [([float(b) for b in x], [float(b) for b in y]) for x, y in json.loads(ln[len(DRUM_LINE):])]
            except (ValueError, TypeError):
                return None
    return None


def _at_beats(hits):
    by = {}
    for h in hits:
        by.setdefault(round(h.beat, 4), h)
    return by


def drum_undo(hits, moves):
    """基準の打点（基準の今の譜面から）の両手を、基準の作り直しがドラムの種類で入れ替える前に戻す（同じ物を直す）: 組ごとに、両手にした拍が
    どれも両手・片手にした拍がどれも片手の時だけ（NLM で直した等で合わない組は戻さない）→ 戻した組の数"""
    by, n = _at_beats(hits), 0
    for xs, ys in moves:
        X, Y = [by.get(round(b, 4)) for b in xs], [by.get(round(b, 4)) for b in ys]
        if all(h is not None and h.hands == 1 for h in X) and all(h is not None and h.hands == 2 for h in Y):
            for h in Y:
                h.hands, h.force_dbl = 1, False
            for h in X:
                h.hands = 2
            n += 1
    return n


def _parity_zones(groups):
    """同じ音楽の区間の組の回 → (回の中か fn(拍), 偶奇の区切り fn(拍) → 回と回の間の番号（keep_parity が片手の数の偶奇を見る所）か None＝見ない所)"""
    spans = sorted(o for g in groups for o in g['occ'])
    inside = lambda b: any(a - 1e-6 <= b < c - 1e-6 for a, c in spans)
    gaps = [(x, y) for (_, x), (y, _) in zip(spans, spans[1:]) if y > x + 1e-6]
    return inside, lambda b: next((k for k, (x, y) in enumerate(gaps) if x - 1e-6 <= b < y - 1e-6), None)


def fit_doubles(hits, n, pre, groups, acc, tempo, lower, sets=None):
    """派生の両手の数を n（前の作り＝入れ替える前の両手で作った派生の数）に（--drum-map・2026-11-28）→ (打点, 変えた数)。
    多ければ弱い両手から片手に・少なければ強い所から両手に（間引く派生 lower は基準で両手だった拍だけ＝下の難易度の両手は基準の両手の拍・
    足す派生は片手を両手にしてよい所＝_dbl_ok）。同じ音楽の区間の組の回の中は変えない・回と回の間（keep_parity が片手の数の偶奇を見る所）は
    同じ間で 2 つずつ（偶奇をそのまま）・残したノーツ・利用者の同じ振り・途切れの戻り・キックで決めた所は変えない。
    sets＝くり返しのセットの組（SetLinks）＝組の前の単位と後ろの単位の打点も変えない（後ろの単位が前の単位の左右逆のまま）"""
    hs = sorted(hits, key=lambda h: h.beat)
    cur = sum(h.hands == 2 for h in hs)
    if n is None or cur == n:
        return hs, 0
    inside, zone = _parity_zones(groups) if groups else ((lambda b: False), (lambda b: None))
    fixed = lambda h: (getattr(h, 'kept', False) or getattr(h, 'reentry', False) or getattr(h, 'force_strong', False)
                       or (getattr(h, 'motif', None) and not h.motif.get('auto')) or inside(h.beat)
                       or (sets is not None and sets.linked(h)))
    sc = lambda h: acc.get(round(h.beat, 4), 0.0) + h.s + 0.3 * (amount._lvl(h.beat) == 0)
    if cur > n:   # 両手を片手に（弱い方から）
        cand = sorted((h for h in hs if h.hands == 2 and not fixed(h)), key=lambda h: (sc(h), h.beat))
    else:   # 片手を両手に（強い方から）
        was = {round(h.beat, 4) for h in pre if h.hands == 2}
        cand = sorted((h for h in hs if h.hands == 1 and not fixed(h) and (round(h.beat, 4) in was if lower else amount._lvl(h.beat) <= 1)),
                      key=lambda h: (-sc(h), h.beat))
    want = abs(cur - n)
    flip = (lambda h: setattr(h, 'hands', 1) or setattr(h, 'force_dbl', False)) if cur > n else (lambda h: setattr(h, 'hands', 2))
    done, wait = 0, {}
    idx = {id(q): i for i, q in enumerate(hs)}
    for h in cand:
        if done >= want:
            break
        if cur < n and not lower and not _dbl_ok(h, hs, idx, tempo):
            continue
        z = zone(h.beat)
        if z is None:
            flip(h)
            done += 1
        elif want - done >= 2 and z in wait:
            flip(wait.pop(z))
            flip(h)
            done += 2
        elif z not in wait:
            wait[z] = h
    # 残りが 1 つずつの間: 同じ間の弱い片手を 1 つ抜いて偶奇をそのままに（足す派生は基準に無い片手だけ・下の難易度は基準の打点の中から）
    drop = set()
    base_b = {round(h.beat, 4) for h in pre}
    for z, h in sorted(wait.items(), key=lambda kv: kv[1].beat):
        if done >= want:
            break
        sp = [q for q in hs if q is not h and q.hands == 1 and id(q) not in drop and not fixed(q) and zone(q.beat) == z
              and amount._lvl(q.beat) >= 2 and (lower or round(q.beat, 4) not in base_b)]
        if not sp:
            continue
        q = min(sp, key=lambda q: (sc(q), -q.beat))
        flip(h)
        drop.add(id(q))
        done += 1
    return [h for h in hs if id(h) not in drop], done


# ---- 派生は基準の小節の型を受け継ぐ（2026-11-28・--melody-box の時だけ＝無ければ前と 1 ビットも同じ答え） ----
# 前は派生が自分の打点（数が違う）で手本の箱を引き直し、基準と違う型になった（基準と同じ置き方のノーツ こだま Expert+ 43.6 → 28.2%）。
# 基準の作り直しが報告の終わりに小節ごとの型（最後に使った物＝手本の箱・くじ・案 k の後）を書き、派生はそれを読んで同じ小節に同じ型を使う。
# 派生の段（振りにくさ）が基準の段より低い（易しい）小節は、型の段（箱の型＝選んだ行の配置の段・くじの型＝melody.cycle_level）が派生の
# 段以下の時だけ受け継ぐ（ほかは派生が自分の段で引いた型＝基準と離れてよい・易しい難易度が難しくならない方を先に）。
# 表の行が無い報告（この印より前の版の基準）・形の版が違う表は受け継がない（派生が自分で引く＝前と同じ作り・報告に 1 行）。
# **報告の行の形（BARS_LINE・中身の JSON）は作る側が読む**＝変えたら parse_bars とテスト（tests/test_derive_bars.py）も直す
BARS_HEAD = '## 小節の型（展開の派生が受け継ぐ）'
BARS_LINE = '- 小節の型の表（作る側が読む・derive.parse_bars）: '
BARS_VER = 1


def _cyc_list(c):
    return [[int(x), int(y), int(d)] for x, y, d in c]


def _cyc_tuple(c):
    return [(int(x), int(y), int(d)) for x, y, d in c]


def bars_rows(bgd, bars, box=None, levels=None):
    """基準の小節ごとのテーマ（bgd＝{小節: (テーマの番号, {0: 左手の型, 1: 右手の型}, 変え方)}・最後に使った物）→ 表の行の元
    {小節: {b0, c0, c1, tfn, kind, lv, lb, skip, raw}}。box＝{小節: (配置の段（None＝段の無い表）, 型の外にした打点の拍[, 型（Theme・変え方の前）])}
    （手本の箱の型で置いた小節・型は同じ振りの形 B と派生の同じ振りが読む）・levels＝{小節: 小節の打点の段}"""
    box, levels = box or {}, levels or {}
    out = {}
    for i in sorted(bgd):
        if i >= len(bars):
            continue
        _, cyc, tfn = bgd[i]
        bx = box.get(i)
        raw = bx[2] if bx and len(bx) > 2 and bx[2] is not None else None
        out[i] = {'b0': float(bars[i]), 'c0': _cyc_tuple(cyc[0]), 'c1': _cyc_tuple(cyc[1]), 'tfn': tfn, 'kind': 'box' if bx else 'lot',
                  'lv': bx[0] if bx else None, 'lb': levels.get(i), 'skip': sorted(bx[1]) if bx else [],
                  'raw': (_cyc_tuple(raw.a), _cyc_tuple(raw.b)) if raw is not None else None}
    return out


def bars_line(rows, chosen, tough):
    """表の行の元（bars_rows・作り直さなかった小節は前の版の物と合わせた物）・記号ごとの頭のテーマ chosen（{記号: Theme}）・曲の段 tough
    → 報告の行の並び（節の見出し・表の行）。同じ型の組は 1 回だけ書く（cycles の番号）"""
    ix, cycs = {}, []
    out_rows = []
    def at(c0, c1):
        k = (tuple(map(tuple, c0)), tuple(map(tuple, c1)))
        if k not in ix:
            ix[k] = len(cycs)
            cycs.append([_cyc_list(c0), _cyc_list(c1)])
        return ix[k]
    for i in sorted(rows):
        r = rows[i]
        row = [i, round(r['b0'], 4), at(r['c0'], r['c1']), r['tfn'], r['kind'], r['lv'], r['lb'], [round(x, 4) for x in r['skip']]]
        if r.get('raw'):   # 箱の型（変え方の前・a＝右手の形・b）＝9 つ目
            row.append(at(*r['raw']))
        out_rows.append(row)
    ch = {name: [_cyc_list(th.a), _cyc_list(th.b), int(getattr(th, 'maps', 1) or 1), str(getattr(th, 'src', 'sym'))]
          for name, th in (chosen or {}).items()}
    d = {'v': BARS_VER, 'tough': tough, 'cycles': cycs, 'bars': out_rows, 'chosen': ch}
    return [BARS_HEAD, '', BARS_LINE + json.dumps(d, ensure_ascii=False, separators=(',', ':')), '']


def parse_bars(md):
    """報告の中身 → 小節の型の表 {tough, chosen: {記号: (a, b, maps, src)}, rows: {小節: 行の元（bars_rows の形）}} か None（行が無い・読めない・
    形の版が違う）"""
    for ln in (md or '').splitlines():
        if not ln.startswith(BARS_LINE):
            continue
        try:
            d = json.loads(ln[len(BARS_LINE):])
            if d.get('v') != BARS_VER:
                return None
            cycs = d['cycles']
            rows = {}
            for row in d['bars']:
                i, b0, ci, tfn, kind, lv, lb, skip = row[:8]
                c0, c1 = cycs[ci]
                raw = (_cyc_tuple(cycs[row[8]][0]), _cyc_tuple(cycs[row[8]][1])) if len(row) > 8 else None
                rows[int(i)] = {'b0': float(b0), 'c0': _cyc_tuple(c0), 'c1': _cyc_tuple(c1), 'tfn': tfn, 'kind': kind, 'lv': lv, 'lb': lb,
                                'skip': [float(x) for x in skip], 'raw': raw}
            ch = {name: (_cyc_tuple(a), _cyc_tuple(b), int(m), str(s)) for name, (a, b, m, s) in (d.get('chosen') or {}).items()}
            return {'tough': d.get('tough'), 'chosen': ch, 'rows': rows}
        except (ValueError, KeyError, TypeError, IndexError):
            return None
    return None


def merge_rows(now, prev, keep):
    """区間だけ・「ここから」の作り直し: 作り直さなかった小節（keep(拍の始まり, 終わり) が真）は前の版の表の行（prev＝parse_bars の rows）→ 行の元"""
    out = dict(now)
    for i, r in (prev or {}).items():
        if i in out and abs(out[i]['b0'] - r['b0']) < 1e-3 and keep(i):
            out[i] = r
    return out


def inherit_bars(tab, bgd, bars, lev_d=None):
    """基準の小節の型の表 tab（parse_bars）を派生の小節ごとのテーマ bgd（派生が自分で引いた物）に効かせる →
    (新しい bgd, {小節: 受け継いだ行の元}, {小節: 受け継がなかった訳 'tough'|'bar'})。
    lev_d＝fn(拍の始まり, 終わり) → 派生のその小節の打点の段（None＝段を使わない＝全部受け継ぐ）。派生の段が基準の小節の段（無ければ基準の
    曲の段・0）より低い小節は、型の段（箱の型＝選んだ行の配置の段・くじの型と段の無い表の箱の型＝melody.cycle_level（右手の形））が派生の
    段以下の時だけ。小節の頭が派生と違う小節（曲の解析が違う）は受け継がない"""
    from . import form, melody, theme
    out, got, miss = dict(bgd), {}, {}
    for i, r in sorted(tab['rows'].items()):
        if i >= len(bars) or abs(bars[i] - r['b0']) > 1e-3:
            miss[i] = 'bar'
            continue
        if lev_d is not None:
            b1 = bars[i + 1] if i + 1 < len(bars) else bars[i] + 4.0
            ld = lev_d(bars[i], b1)
            lb = r['lb'] if r['lb'] is not None else (tab.get('tough') or 0)
            if ld < lb:
                tl = r['lv'] if (r['kind'] == 'box' and r['lv'] is not None) else melody.cycle_level(r['c1'], theme.mirror(r['c0']))
                if tl > ld:
                    miss[i] = 'tough'
                    continue
        out[i] = (form.BAR_GID + i, {0: list(r['c0']), 1: list(r['c1'])}, r['tfn'])
        got[i] = r
    return out, got, miss


def inherit_chosen(tab, chosen, tough=None):
    """基準の記号ごとの頭のテーマ（同じ振り・小節のテーマの無い打点・報告の区間の表が使う）→ chosen（派生に無い記号は足さない）。
    tough＝派生の曲の段（None＝段を使わない）: 基準の曲の段より低い（易しい）派生は、型の段（melody.cycle_level）が派生の段以下の物だけ
    （易しい難易度の同じ振りに基準の型の範囲の難しい型を入れない＝前は易しい難易度の★が上がった）→ (chosen, 受け継いだ記号の数)"""
    from . import melody, theme
    out, n = dict(chosen), 0
    tb = tab.get('tough') or 0
    for name, (a, b, m, s) in (tab.get('chosen') or {}).items():
        if name not in out:
            continue
        if tough is not None and tough < tb and melody.cycle_level(a, b) > tough:
            continue
        out[name] = theme.Theme(list(a), list(b), m, s)
        n += 1
    return out, n


def inherit_text(tab, got, miss, n_bars, chosen=None):
    """派生の報告の行（受け継いだ小節の数・訳）"""
    if tab is None:
        return ('- 基準の小節の型: 基準の報告に小節の型の表が無い（この印より前の版の基準・形の版が違う）＝派生が自分の打点で引いた型'
                '（基準を作り直すと受け継ぐ）')
    nb = sum(1 for r in got.values() if r['kind'] == 'box')
    nt = sum(1 for w in miss.values() if w == 'tough')
    nm = sum(1 for w in miss.values() if w == 'bar')
    return (f'- 基準の小節の型を受け継いだ（--melody-box・2026-11-28）: 小節 {len(got)} / {n_bars}（手本の箱の型 {nb}・くじの型 {len(got) - nb}・'
            '小節の中は基準が置いた振りを狙う）'
            + (f'・受け継がなかった {nt}（派生の段が基準より低く、型の段が派生の段より上＝派生の段の箱の中で基準の型に一番近い型）' if nt else '')
            + (f'・小節の頭が基準の表と違う {nm}' if nm else '')
            + (f'・記号ごとの頭のテーマ（同じ振り）{chosen} / {len(tab.get("chosen") or {})}' if chosen is not None else ''))
