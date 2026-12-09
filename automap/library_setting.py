# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""曲ごとのライブラリの設定の形（新しい曲の既定と、前の形の設定の読み替え・2026-11-09）。

軽い部品（標準の部品と rating_scale だけを読む）: サーバーは曲を開くたびに作業ファイルを読み（server.load_work）、ここで読み替える。
書き出し・数える所（automap/library_use.py）は作る処理の部品（style・theme・intent）を読むので、サーバーの頭や曲のデータの控えの
作り方の版（app/songcache.py）に入れないよう分けた。library_use からも同じ名前で使える（library_use.DEFAULT 等）。

型は BeatLeader のランク譜面の型のデータベースだけから作る（前の「今の型」＝手元の譜面から作った cache/themes.json と、出どころの
手元の譜面の選びは除いた・docs/除いた物.md）。設定の無い曲・出どころに手元の譜面がある前の形の設定はランク譜面へ読み替える。

**曲の設定は★で絞らない**（2026-11-26 利用者「★で絞るのをやめよう。今まで作ってきた譜面も、再作成時には★全部から選ぶように変更して
しまって良い」・docs/ライブラリ仕様.md 6.14）: ★の帯で絞っても作った譜面の★は ±0.2 しか動かず、★全部の方が曲どうしのかぶりが減った
（3 振りの並びの重なり 34.9% → 30.6%）。新しい曲の既定に★は無く（★全部）、今ある作業ファイル・履歴の版の設定の★の帯は読む時に外す
（migrate_work＝server.load_work・versions._ver_work＝前の版と今の作業ファイルの両方から外れる＝「変えた所だけ」は前の譜面に寄せたまま
★全部の型から選ぶ）。

**振りにくさのつまみ**（2026-11-26 利用者「効いていない 3 つの欄を振りにくさに置き換える」・docs/ライブラリ仕様.md 6.15）: 曲の設定の
「置き方の難しさ」（library.hard）・展開の行の「置き方の難しさ」と★の帯・区間の指示と別の案の★の帯を、振りにくさの段（TOUGH_STEPS・
−2〜+3）にまとめた。曲全体は作業ファイルの place.tough（無ければ 0）→ compose --tough（app/library.place_extra）・展開の行は
expand.targets[].tough（無ければ tough_default）・区間の指示は set.tough＝曲の段からの差（作る側が曲の段＋差を TOUGH_STEPS の端で止める）。
前の設定は読む時に読み替える（migrate_work）: library.hard の一番下（やさしいまで）→ place.tough −1・ほかは外すだけ／展開の行の hard の
一番下 → その行の tough を既定より 1 段下・行の★の帯は外して既定に／区間の set.band（段の数）→ set.tough（[下, 上] の帯は外す）。

**置き方の決まりの 2 つのチェックも振りにくさにまとめた**（同じ日・利用者「チェックをなくし、振りにくさの段に集約する」・docs/方針.md 6.41）:
曲全体の「横の振りを入れる」（place.side）・「両手同時の斜めのずれを許す」（place.skew）は段 +2・+3 が受け持つ（automap/flow.py の TOUGH の
kskew・kside）。作業ファイル・履歴の版に残った place.side・place.skew は読む時に外す（migrate_work＝両方から外れる＝外れただけでは
「変えた所だけ」が前の譜面に寄せるのをやめない）。段ごとに何が変わるかの表は TOUGH_GUIDE（画面の振りにくさの欄の下）。

**画面に出る字は今の言語で**（多言語・2026-12-05・docs/開発メモ/多言語.md）: 段の名前（TOUGH_TEXT）・短い説明（TOUGH_TIP）・段の表（TOUGH_GUIDE・
TYPES_GUIDE）・型の集まりの説明（types_text）は、読むたびに automap.i18n.T で今の言語の字にする（_Lazy・_LazySeq＝今までどおり辞書・
並びとして読める・日本語の字は前と同じ）。作業ファイルに入る字（区間の dropped＝DROPPED_TEXT・前の設定の HARD_LOW）は訳さない（控え）。
"""
import json
from collections.abc import Mapping, Sequence

from automap.i18n import T

from . import rating_scale


class _Lazy(Mapping):
    """値を読むたびに今の言語の字にする辞書（{キー: 字を返す関数}・言語を切り替えても前の言語が残らない・引いた値の T だけを呼ぶ）"""

    def __init__(self, fns):
        self._fns = fns

    def __getitem__(self, k):
        return self._fns[k]()

    def __iter__(self):
        return iter(self._fns)

    def __len__(self):
        return len(self._fns)


class _LazySeq(Sequence):
    """読むたびに fn() で作り直す並び（_Lazy の並び版）"""

    def __init__(self, fn):
        self._fn = fn

    def __getitem__(self, i):
        return self._fn()[i]

    def __iter__(self):
        return iter(self._fn())

    def __len__(self):
        return len(self._fn())


_B = rating_scale.BANDS   # ★の段の境目（★の物差しの一部）
# 既定の絞り込み（compose の --library が無い時・library_use.normalize(None)）＝振りにくさ 0 のくじの型の集まり（tough_filters(0)・BeatLeader の
# ランク譜面・Expert／Expert+・★全部・年は全部）。前の時期の自動（AUTO・AUTO_V＝決め方の版・前の決め方の DEFAULT_V1）と前の既定
# （LEGACY_DEFAULT＝2020 年以降）は 2026-11-28 に年の絞り込みと一緒に除いた（利用者「年の絞り込みは無くす」・docs/除いた物.md）
DEFAULT = {'sources': ['ranked'], 'diffs': ['Expert', 'ExpertPlus']}
# ---- 振りにくさ（2026-11-26・docs/ライブラリ仕様.md 6.15・docs/方針.md 6.38） ----
# 段の一覧はここだけ（画面は /api/library の tough_steps・tough_text を読む）。作る側の段ごとの重み（automap/flow.py の TOUGH）と同じ段で
# あることは tests/test_tough.py が確かめる（段を足す・外す時は両方を直す）
TOUGH_STEPS = (-2, -1, 0, 1, 2, 3)


TOUGH_TEXT = _Lazy({-2: lambda: T('srv.lib.tough.m2', 'かなり素直'), -1: lambda: T('srv.lib.tough.m1', '素直'),
                    0: lambda: T('srv.lib.tough.0', 'ふつう'), 1: lambda: T('srv.lib.tough.p1', '少し動く'),
                    2: lambda: T('srv.lib.tough.p2', '動く'), 3: lambda: T('srv.lib.tough.p3', 'よく動く')})   # 段の名前（読むたびに今の言語）


# 段のボタンに重ねた時の短い説明（下の表 TOUGH_GUIDE と同じ中身を 1 行で・表を変えたらここも。0 に近い隣の段から変わる行の言葉が
# その段の説明に出ているかは tests/test_tough.py・2026-11-27 に表と食い違っていた段を直した）
TOUGH_TIP = _Lazy({
    -2: lambda: T('srv.lib.tip.m2', '−1 に加えて、同時ノーツの高さもそろえる'),
    -1: lambda: T('srv.lib.tip.m1', '移動・上の段の振り下ろし・上の段が続くのを減らす'),
    0: lambda: T('srv.lib.tip.0', '既定（横の振りと両手同時の斜めのずれは入れない）'),
    1: lambda: T('srv.lib.tip.p1', '移動と同時ノーツの高さの違いを増やす・大きな曲がりも少し'),
    2: lambda: T('srv.lib.tip.p2', '+1 に加えて、大きな曲がりを増やし、手首の苦しい斜めと両手同時の斜めのずれも少し・決めを増やす'),
    3: lambda: T('srv.lib.tip.p3', '+2 に加えて、大きな曲がりと手首の苦しい斜めをもっと・横の振りも少し（上の段の振り下ろしはごく少し）・両手同時の斜めのずれは人の Expert くらい')})
TOUGH_DIFF = (-2, -1, 1, 2)   # 区間の指示（set.tough＝曲の段からの差）で選べる値（0＝そのまま＝付けない）
# 段ごとに何が変わるかの表（2026-11-26 利用者「振りにくさの段の下に、何が抜ける・何が入るかが段のボタンと対応付けて分かる表示」・
# 画面は量と難しさの窓・取り込みの基本設定（tunePanel）と展開の窓が /api/library の tough_guide を読む）。行＝置き方の種類・升＝(種類, 字[, 説明])。
# 種類: less＝段 0 より減らす・base＝段 0 と同じ・more＝増やす・off＝入れない（段 0 も）・on＝入る。字は段 0 との違い（段 0 が基準）。
# 作る側の重み（automap/flow.py の TOUGH・automap/kime.py の TOUGH_MORE_FROM・TOUGH_TOP_FROM）と向き（減らす・同じ・増やす）が食い違わないかは
# tests/test_tough.py が確かめる（重みを変えたらここも直す）。字の強さ（少し・もっと）は 6 曲 × 種 3 で数えた割合から（docs/方針.md 6.40・6.41）
# 字は読むたびに今の言語（_tough_guide・TOUGH_GUIDE は _LazySeq＝今までどおり並びとして読める）
def _tough_guide():
    b0 = ('base', T('srv.lib.g.same', 'ふつう'))
    less, more = ('less', T('srv.lib.g.less', '減らす')), ('more', T('srv.lib.g.more', '増やす'))
    avoid, never = ('off', T('srv.lib.g.avoid', '避ける')), ('off', T('srv.lib.g.never', '入れない'))
    return (
        {'key': 'move', 'name': T('srv.lib.g.move.name', '大きな移動'), 'tip': T('srv.lib.g.move.tip', '1 振りごとの腕の移動（マスの離れ）'),
         'cells': {-2: less, -1: less, 0: b0, 1: more, 2: more, 3: more}},
        {'key': 'turn90', 'name': T('srv.lib.g.turn90.name', '大きな曲がり'), 'tip': T('srv.lib.g.turn90.tip', '前の振りから 90° 曲がる振り（真逆へ戻らない）'),
         'cells': {-2: b0, -1: b0, 0: b0, 1: ('more', T('srv.lib.g.someMore', '少し増やす')), 2: more,
                   3: ('more', T('srv.lib.g.muchMore', 'もっと増やす'))}},
        {'key': 'topdn', 'name': T('srv.lib.g.topdn.name', '上の段の振り下ろし'),
         'tip': T('srv.lib.g.topdn.tip', '一番上の段で上から下へ切る振り（遊んだ記録で一番点を落とした置き方・段 0 でも少なめ）'),
         'cells': {-2: less, -1: less, 0: b0, 1: b0, 2: b0,
                   3: ('more', T('srv.lib.g.tiny', 'ごく少し'),
                       T('srv.lib.g.topdn.p3', '重みは足すが、作った譜面では段 0 とほとんど変わらない（3 曲とも 0 本・前の作りでも 0〜4 本）'))}},
        {'key': 'topagain', 'name': T('srv.lib.g.topagain.name', '上の段が続く'), 'tip': T('srv.lib.g.topagain.tip', '同じ手が続けて上の段まで振り上げる'),
         'cells': {-2: less, -1: less, 0: b0, 1: b0, 2: b0, 3: b0}},
        {'key': 'prow', 'name': T('srv.lib.g.prow.name', '両手同時の高さの違い'), 'tip': T('srv.lib.g.prow.tip', '両手同時の 2 つのノーツの段がそろわない'),
         'cells': {-2: less, -1: b0, 0: b0, 1: more, 2: more, 3: more}},
        {'key': 'strain', 'name': T('srv.lib.g.strain.name', '手首の苦しい斜め'), 'tip': T('srv.lib.g.strain.tip', '右手の ↘ ↖・左手の ↙ ↗（手首を外へひねる斜め）'),
         'cells': {-2: b0, -1: b0, 0: b0, 1: b0, 2: ('more', T('srv.lib.g.someMore', '少し増やす')), 3: more}},
        {'key': 'skew', 'name': T('srv.lib.g.skew.name', '両手同時の斜めのずれ'),
         'tip': T('srv.lib.g.skew.tip', '両手同時の 2 本の向きが 45°・135° ずれる組（↓ と ↘ など・見分けにくく切りにくい）。'
                  '平行・ハの字・V の字・上下はどの段でも入る。区間の指示「両手の向き」を付けた所はそちらが勝つ'),
         'cells': {-2: avoid, -1: avoid, 0: avoid, 1: avoid,
                   2: ('more', T('srv.lib.g.someIn', '少し入る'), T('srv.lib.g.skew.p2', '両手同時の組の 5% ほど（6 曲で数えた）')),
                   3: ('on', T('srv.lib.g.in', '入る'), T('srv.lib.g.skew.p3', '両手同時の組の 20% ほど（人の Expert くらい）'))}},
        {'key': 'side', 'name': T('srv.lib.g.side.name', '横の振り'),
         'tip': T('srv.lib.g.side.tip', '真横（← →）に切る振り。入れない段では、型にある横は同じ振りの側の隣の斜めに変えて使う。'
                  '区間の指示「横の振り」を付けた所はそちらが勝つ'),
         'cells': {-2: never, -1: never, 0: never, 1: never, 2: never,
                   3: ('more', T('srv.lib.g.someIn', '少し入る'), T('srv.lib.g.side.p3', '振りの 1〜3%（3 曲で数えた・人の Hard は 3%）'))}},
        {'key': 'kime', 'name': T('srv.lib.g.kime.name', '決め'), 'tip': T('srv.lib.g.kime.tip', '珍しい型の「決め」（曲の 1 回だけの所に置く珍しい並び）'),
         'cells': {-2: b0, -1: b0, 0: b0, 1: b0, 2: ('more', T('srv.lib.g.more', '増やす'), T('srv.lib.g.kime.p2', '数と間を増やし、難しい型も選ぶ')),
                   3: ('more', T('srv.lib.g.more', '増やす'), T('srv.lib.g.kime.p3', '数と間を増やし、難しい型・上の段の振り下ろしのある型も選ぶ'))}},
    )


TOUGH_GUIDE = _LazySeq(_tough_guide)
TOUGH_KINDS = ('less', 'base', 'more', 'off', 'on')
# ---- 振りにくさの段 → くじの型の集まり（2026-11-28 利用者「ライブラリの窓の『難易度（Expert／Expert+）』『型の頻度』は選択肢として出さない＝
# 振りにくさの段に組み込む」・docs/方針.md 6.46） ----
# 段ごとに、くじ（automap/lottery.py・決め＝kime も同じ）が型を取るランク譜面の難易度（diffs）と、盛り上がりで決まる珍しさの段のずらし
# （lift＝lottery.depth・compose --rarity-lift）。段 0＝今までの新しい曲の既定（Expert・Expert+・盛り上がりで よくある〜ごく珍しい）と同じ
# 型の集まり（年の絞り込みは同じ日に無くした＝どの年の型も）。− は易しい譜面・定番寄り、＋ は難しい譜面・珍しい型まで（手本の箱の配置の段
# ＝melody.apply の tough と同じ向き）。決めるのは曲の段（place.tough）と展開の行の段（区間の差 set.tough はくじの型の集まりを変えない＝くじは
# 曲ごとに 1 回引く・区間の差は流れの計算の重み・手本の箱の配置の段・決めの難しい型が受け持つ）。展開の Hard 以下の派生は、その難易度までの
# 易しい譜面の型も足す（tough_filters の target＝2026-11-18 案 3 のまま）。画面の段の表の下の 2 行は tough_types（向きは tests/test_tough.py）
TOUGH_TYPES = {
    -2: {'diffs': ('Hard', 'Expert'), 'lift': -2},
    -1: {'diffs': ('Expert', 'ExpertPlus'), 'lift': -1},
    0: {'diffs': ('Expert', 'ExpertPlus'), 'lift': 0},
    1: {'diffs': ('Expert', 'ExpertPlus'), 'lift': 1},
    2: {'diffs': ('ExpertPlus',), 'lift': 1},
    3: {'diffs': ('ExpertPlus',), 'lift': 2},
}
LOW_DIFFS = ('Easy', 'Normal', 'Hard')   # 展開の派生で、その難易度までの易しい譜面の型も足す難易度（derive.LOW_DIFFS と同じ）
_DT = {'Easy': 'Easy', 'Normal': 'Normal', 'Hard': 'Hard', 'Expert': 'Expert', 'ExpertPlus': 'Expert+'}


_RARE_TEXT = _Lazy({-2: lambda: T('srv.lib.types.m2', 'もっと定番寄り'), -1: lambda: T('srv.lib.types.m1', '定番寄り'), 0: lambda: '',
                    1: lambda: T('srv.lib.types.p1', '珍しい型も'), 2: lambda: T('srv.lib.types.p2', 'もっと珍しい型も')})   # くじの珍しさのずらし（lift）→ 字


def _types_guide():   # 段の表の下に足す 2 行（TOUGH_GUIDE と同じ形・升は段 0 との違い）
    he, ep, po = T('srv.lib.ty.hardExpert', 'Hard と Expert'), T('srv.lib.ty.expertPlus', 'Expert と Expert+'), T('srv.lib.ty.plusOnly', 'Expert+ だけ')
    rr, one = _RARE_TEXT, T('srv.lib.ty.rare.p1', 'どの所も 1 段珍しい型まで')
    return (
        {'key': 'tsrc', 'name': T('srv.lib.ty.src.name', '型を取る譜面'),
         'tip': T('srv.lib.ty.src.tip', 'くじで型を選ぶランク譜面の難易度（段 0＝Expert と Expert+＝今までの新しい曲の既定と同じ・年は全部）。'
                  '展開の Hard 以下の派生は、その難易度までの易しい譜面の型も足す'),
         'cells': {-2: ('less', he), -1: ('base', ep), 0: ('base', ep), 1: ('base', ep), 2: ('more', po), 3: ('more', po)}},
        {'key': 'trare', 'name': T('srv.lib.ty.rare.name', '型の珍しさ'),
         'tip': T('srv.lib.ty.rare.tip', 'くじの型の珍しさ（段 0＝静かな所は「よくある」まで・一番の山は「ごく珍しい」まで）を段ごとにずらす。'
                  '手本の箱の型は、その段より上の配置を入れない（別の絞り込み）'),
         'cells': {-2: ('less', rr[-2], T('srv.lib.ty.rare.m2', 'どの所も 2 段定番寄り（静かな所・ふつうの所は定番だけ・一番の山でも「やや珍しい」まで）')),
                   -1: ('less', rr[-1], T('srv.lib.ty.rare.m1', 'どの所も 1 段定番寄り')), 0: ('base', T('srv.lib.g.same', 'ふつう')),
                   1: ('more', rr[1], one), 2: ('more', rr[1], one),
                   3: ('more', rr[2], T('srv.lib.ty.rare.p3', 'どの所も 2 段珍しい型まで（静かな所も「珍しい」まで）'))}},
    )


TYPES_GUIDE = _LazySeq(_types_guide)


def tough_filters(step, target=None):
    """振りにくさの段 → くじの型の絞り込み（compose --library・library_use.normalize の形）。target＝展開の派生の難易度（Hard 以下は、その難易度まで
    の易しい譜面の型も足す）・None＝基準の作り直し"""
    ds = set(TOUGH_TYPES[tough_of(step)]['diffs'])
    if target in LOW_DIFFS:
        ds |= {d for d in LOW_DIFFS if DIFF_ORDER.index(d) >= DIFF_ORDER.index(target)}
    return {'sources': ['ranked'], 'diffs': [d for d in DIFF_ORDER if d in ds]}


def tough_lift(step):
    """振りにくさの段 → くじの盛り上がりの珍しさの段のずらし（compose --rarity-lift）"""
    return TOUGH_TYPES[tough_of(step)]['lift']


def types_text(step, target=None):
    """振りにくさの段 → 型の集まりの短い説明（画面の展開の行・作り直しの記録）「Hard・Expert の譜面・定番寄り」"""
    f = tough_filters(step, target)
    lf = tough_lift(step)
    rr = _RARE_TEXT.get(lf, '')
    ds = T('srv.lib.types.dsep', '・').join(_DT[d] for d in f['diffs'])
    return T('ui.sep', '・').join(x for x in (T('srv.lib.types.maps', '{diffs} の譜面', diffs=ds), rr) if x)


def tough_types():
    """/api/library の tough_types: {rows: 段の表の下の 2 行（tough_guide と同じ形）, steps: {'段': {diffs, lift, text}}, low_diffs}"""
    rows = []
    for r in _types_guide():
        rows.append({'key': r['key'], 'name': r['name'], 'tip': r['tip'],
                     'cells': {str(k): [r['cells'][k][0], r['cells'][k][1], r['cells'][k][2] if len(r['cells'][k]) > 2 else ''] for k in TOUGH_STEPS}})
    return {'rows': rows, 'low_diffs': list(LOW_DIFFS),
            'steps': {str(k): {'diffs': list(TOUGH_TYPES[k]['diffs']), 'lift': TOUGH_TYPES[k]['lift'], 'text': types_text(k)} for k in TOUGH_STEPS}}


SET_DROPPED = ('rare', 'variety')   # 区間の指示で除いた項目（読む時に外す・compose は効かせず報告の「除いた指示」へ・2026-11-28 型の幅＝利用者「今の指定では
# 意味をなしていない」・型の変わり方＝「あまり重要な指示ではないので、この機会に取り除こう」）。腕の高さ +1（上げる側）も除いた＝height が正の時だけ（set_dropped）


def set_dropped(st):
    """区間の指示（set）の除いた項目の名前の並び（SET_DROPPED のうち有る物）"""
    if not isinstance(st, dict):
        return []
    h = st.get('height')
    return [k for k in SET_DROPPED if k in st] + (['height'] if isinstance(h, (int, float)) and not isinstance(h, bool) and h > 0 else [])


def drop_set(st):
    """区間の指示（set）から除いた項目を外した物（無ければ同じ物）"""
    return {k: v for k, v in st.items() if k not in set_dropped(st)} if set_dropped(st) else st


PLACE_DROPPED = ('side', 'skew')   # 作業ファイルの place から読む時に外す項目（置き方の決まりのチェック・2026-11-26 に振りにくさの段へ）


def tough_guide():
    """振りにくさの段の表（/api/library の tough_guide）: {rows: [{key, name, tip, cells: {'段': [種類, 字, 説明]}}]}（段は TOUGH_STEPS だけ）"""
    rows = []
    for r in _tough_guide():
        cells = {}
        for k in TOUGH_STEPS:
            c = r['cells'][k]
            cells[str(k)] = [c[0], c[1], c[2] if len(c) > 2 else '']
        rows.append({'key': r['key'], 'name': r['name'], 'tip': r['tip'], 'cells': cells})
    return {'rows': rows}
HARD_LOW = 'やさしい'         # 前の「置き方の難しさ」の一番下の段（library_db.HARD[0]・軽い部品なので字で持つ）
DIFF_ORDER = ('Easy', 'Normal', 'Hard', 'Expert', 'ExpertPlus')   # diffs.ORDER と同じ（軽い部品なので写し・tests が同じかを見る）


def tough_of(v, default=0):
    """振りにくさの値 → TOUGH_STEPS の端で止めた整数（数でない・bool は default）"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    return int(max(TOUGH_STEPS[0], min(TOUGH_STEPS[-1], round(v))))


def place_tough(w):
    """作業ファイル（の写し）の曲の振りにくさ（place.tough・無ければ 0）"""
    pl = (w or {}).get('place') if isinstance(w, dict) else None
    return tough_of(pl.get('tough')) if isinstance(pl, dict) else 0


def tough_default(base, diff, b=0):
    """展開の派生 diff の既定の振りにくさ（基準 base の段＝b）: 基準より易しい難易度は 1 段下がるごとに −1（下限 TOUGH_STEPS の一番下）・
    基準と同じか難しい難易度は b のまま"""
    i, j = _diff_idx(base), _diff_idx(diff)
    return tough_of(b - (i - j)) if j < i else tough_of(b)


def _diff_idx(d):
    """難易度の名前（ExpertPlus・Expert+・'ExpertPlusStandard.dat' 等）→ DIFF_ORDER の番号（分からなければ Expert+）"""
    s = str(d or 'ExpertPlus').lower()
    if s.startswith('expertplus') or s.startswith('expert+'):
        return DIFF_ORDER.index('ExpertPlus')
    for i, k in enumerate(DIFF_ORDER):
        if s.startswith(k.lower()):
            return i
    return DIFF_ORDER.index('ExpertPlus')


def all_stars(f):
    """曲のライブラリの設定 → ★の帯を外した物（★全部・2026-11-26）。★の帯が無ければ同じ物（辞書でない物もそのまま）"""
    if isinstance(f, dict) and 'stars' in f:
        return {k: v for k, v in f.items() if k != 'stars'}
    return f


def song_filters(f):
    """曲のライブラリの設定 → ★の帯と置き方の難しさ（hard）を外した物（2026-11-26・置き方の難しさは振りにくさに置き換えた）。
    外す物が無ければ同じ物（辞書でない物もそのまま）"""
    if isinstance(f, dict) and ('stars' in f or 'hard' in f):
        return {k: v for k, v in f.items() if k not in ('stars', 'hard')}
    return f


def migrate_filters(f):
    """前の形の絞り込み → 今の形（compose の --library）: 無い・空は既定（DEFAULT の写し）・出どころに手元の譜面（local）がある・出どころが
    無い（両方）は、出どころだけランク譜面に（手元の譜面だけの印 include_own・on_beatsaver も外す）。ランク譜面だけの設定はそのまま返す
    （年の項目は library_use.normalize・export が外す）"""
    if not f or not isinstance(f, dict):
        return json.loads(json.dumps(DEFAULT))
    if list(f.get('sources') or []) == ['ranked']:
        return f
    g = {k: v for k, v in f.items() if k not in ('include_own', 'on_beatsaver')}
    g['sources'] = ['ranked']
    return g


TARGET_DROPPED = ('library', 'over', 'mode')   # 展開の行から読む時に外す項目（型の範囲・型の頻度 over.freq／rarity・置き方の難しさ over.hard・前の行の種類）


def migrate_work(w):
    """作業ファイル（の写し）の前の形の設定を今の形へ（server.load_work・versions._ver_work＝今の作業ファイルと履歴の版の両方・次に保存した
    時に書き換わる＝保存で消えるのは外した項目だけ）。読み替える物が無ければ同じ物（元は変えない）:
    - library（曲ごとのライブラリの設定＝年・難易度・型の頻度・★の帯・置き方の難しさ・出どころ）: 2026-11-28 に外す（利用者「年の絞り込みは
      無くす・難易度と型の頻度は振りにくさに組み込む」＝型の範囲は振りにくさの段から・TOUGH_TYPES）。hard が一番下（やさしいまで）なら
      place.tough −1（place.tough がもうあればそのまま・2026-11-26 の読み替え）・ほかは外すだけ
    - expand.targets: 行の型の範囲（library）・型の頻度と置き方の難しさ（over）・行の種類（mode＝前の★の帯・★全部・今の型）を外す
      （2026-11-28）。over.hard が一番下なら、その行の tough を既定（tough_default）より 1 段下に（行の tough がもうあればそのまま）
    - ranges: 区間の指示の set.band（段の数 n）→ set.tough n（曲の段からの差・TOUGH_DIFF の端で止める・set.tough がもうあればそのまま）・
      [下, 上] の帯は外すだけ。除いた項目（SET_DROPPED＝型の幅 set.rare・型の変わり方・腕の高さ +1・2026-11-28）は外す（区間は残す）
    - place: 置き方の決まりのチェック（side・skew＝PLACE_DROPPED）を外す（振りにくさの段 +2・+3 が受け持つ・残りが無ければ place ごと外す）
    前の版と今の作業ファイルの両方から同じ物が外れる＝外れただけでは「曲の全体の設定を変えた」にならない（versions._settings）"""
    if not isinstance(w, dict):
        return w
    out = w
    lib = w.get('library')
    if 'library' in w:
        out = {k: v for k, v in out.items() if k != 'library'}
    pl = w.get('place') if isinstance(w.get('place'), dict) else None
    if pl and any(k in pl for k in PLACE_DROPPED):
        pl = {k: v for k, v in pl.items() if k not in PLACE_DROPPED}
        out = dict(out, place=pl) if pl else {k: v for k, v in out.items() if k != 'place'}
        pl = pl or None
    if isinstance(lib, dict) and lib.get('hard') == HARD_LOW and not (pl and 'tough' in pl):
        out = dict(out, place=dict(pl or {}, tough=-1))
    ex = w.get('expand')
    if isinstance(ex, dict) and isinstance(ex.get('targets'), list):
        ts = [_migrate_target(t, out, ex) for t in ex['targets']]
        if any(a is not b for a, b in zip(ts, ex['targets'])):
            out = dict(out, expand=dict(ex, targets=ts))
    rs = w.get('ranges')
    if isinstance(rs, list):
        rs2 = [_migrate_range(r) for r in rs]
        if any(a is not b for a, b in zip(rs2, rs)):
            out = dict(out, ranges=rs2)
    return out


def _migrate_target(t, w, ex):
    """展開の行 1 つの読み替え（migrate_work・w は曲の設定を読み替えた後の作業ファイル）: TARGET_DROPPED を外す・over.hard の一番下は行の
    tough を既定より 1 段下に。変える物が無ければ同じ物"""
    if not isinstance(t, dict) or not any(k in t for k in TARGET_DROPPED):
        return t
    over = t.get('over') if isinstance(t.get('over'), dict) else {}
    u = {k: v for k, v in t.items() if k not in TARGET_DROPPED}
    if over.get('hard') == HARD_LOW and 'tough' not in u:
        base = w.get('diff') or ex.get('base') or 'ExpertPlus'
        u['tough'] = tough_of(tough_default(base, u.get('diff'), place_tough(w)) - 1)
    return u


DROPPED_TEXT = {'rare': '型の幅', 'variety': '型の変わり方', 'height': '腕の高さ（上げる側）', 'band': '★の帯（★の範囲）'}
# 読み替えで区間の指示から外した項目の画面の名前（区間の dropped＝画面の一覧の札と帯に「除いた指示（今は効かない）」・2026-11-30）。
# 作業ファイルに入る字（控え）なので訳さない（日本語のまま入れる・画面は js/library.js の droppedName で今の言語の字にして出せる）。
# dropped は区間の上の項目（set の外）＝作る側（server.intent_table・compose・intent）は読まない・「変えた所だけ」の比べ（intent.changed_ranges
# の set）にも入らない。外した後の作業ファイルを保存すると set からは消える＝dropped は画面が保存の時に持ち回る（store.js の setWork・workBody）


def _migrate_range(r):
    """区間の指示 1 つの読み替え（set.band → set.tough・除いた項目 SET_DROPPED は外す）。外した項目の画面の名前は区間の dropped に足す
    （前からある dropped に続ける・同じ名前は 1 つ）。変える物が無ければ同じ物"""
    st = r.get('set') if isinstance(r, dict) else None
    gone = []
    if isinstance(st, dict) and set_dropped(st):
        gone = [DROPPED_TEXT[k] for k in set_dropped(st)]
        st = drop_set(st)
        r = dict(r, set=st)
    if isinstance(st, dict) and 'band' in st:
        s2 = {k: v for k, v in st.items() if k != 'band'}
        b = st['band']
        if 'tough' not in s2 and isinstance(b, (int, float)) and not isinstance(b, bool) and round(b):
            s2['tough'] = int(max(TOUGH_DIFF[0], min(TOUGH_DIFF[-1], round(b))))
        elif 'tough' not in s2 and isinstance(b, (list, tuple)):   # [下, 上] の★の範囲は外すだけ（振りにくさに読み替えられない）
            gone.append(DROPPED_TEXT['band'])
        r = dict(r, set=s2)
    if gone:
        was = [x for x in r.get('dropped') or [] if isinstance(x, str)]
        r = dict(r, dropped=was + [x for x in gone if x not in was])
    return r
