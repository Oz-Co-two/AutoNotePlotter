# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""型のデータベースの絞り込み（compose の --library）→ 型のデータベースの書き出し（docs/ライブラリ仕様.md 4 節・6.7）。
compose の --library・アプリ（app/library.py の振りにくさの段から＝library_setting.tough_filters）が使う。
型は BeatLeader のランク譜面の型のデータベースだけから作る（2026-11-09 利用者「古い所からは作らず、リリース用の BeatLeader のメインの
データベースからだけの作成に絞り込んでよい」）。前の「今の型」（手元の譜面から作った cache/themes.json・設定の無い曲）と、出どころの
手元の譜面の選びは除いた（docs/除いた物.md）。

- 絞り込み＝library_db.export_themes の絞り込み（diffs・freq・rarity。無い項目は絞らない）。出どころは
  ランク譜面に固定（sources=['ranked']・normalize）。2026-11-28 から作業ファイルの library（曲ごとのライブラリの設定）は使わない＝アプリは
  振りにくさの段から決めた絞り込みを渡す（library_setting.TOUGH_TYPES）。**曲の設定は★で絞らない**（2026-11-26 利用者・作業ファイルの★の帯は読む時に外す＝
  library_setting.all_stars・migrate_work）。stars（★の帯）が来るのは展開の行で選んだ帯だけ（区間の指示・別の案の★の帯＝band_filters・export_band・band_lift は 2026-11-26 に除いた）。設定の無い曲・前の形の設定（出どころに手元の譜面 local がある）は migrate_filters
  （automap/library_setting.py）で
  ランク譜面へ読み替える（設定の無い曲は新しい曲の既定 DEFAULT・ほかは出どころだけ ranked に。ランク譜面だけの設定はそのまま）。
- データベースが使えない PC・版が合わない・絞り込みの中で使える型が少なすぎる時は止める（export が Unavailable＝「型のデータベースが
  使えない（理由）」。compose はその字を出して止まる＝アプリの作り直し・取り込み・展開の記録に出る）。
- 書き出しには、選んだ譜面の打ち方の割合（diff_stats の斜め・外側の列・上の段…）を library.stats として足す（style.targets が使う）。
- **年の絞り込みは無くした**（2026-11-28 利用者「どの年の型も使う」・前の時期の自動 years＝'auto'・年の一覧 year_set・決め方の版 auto_v・
  auto_years・resolve は除いた＝docs/除いた物.md）。来ても normalize と export が外す（年で絞らない）。
"""
import json
import sqlite3
from pathlib import Path

from automap.i18n import T

from . import library_db, rating_scale
# 既定の絞り込み（DEFAULT＝振りにくさ 0 のくじの型の集まり）・前の形の設定の読み替え（migrate_filters・migrate_work）は軽い部品に
# 分けた（サーバーが曲を開くたびに読む・automap/library_setting.py）。ここからも同じ名前で使える
from .library_setting import DEFAULT, all_stars, migrate_filters, migrate_work, song_filters  # noqa: F401

# ★の段の境目（★の物差しの一部＝automap/rating_scale.py）。★〜B[1]・B[1]〜B[2]・… 1段やさしく／難しく＝帯の両端をこの境目で1つずらす
_B = rating_scale.BANDS
NPS_FILTERS = {'sources': ['ranked'], 'years': [2020, 2026], 'diffs': ['Expert', 'ExpertPlus']}   # ★の帯の量の目安（band_nps）を数える束（前の DEFAULT のまま）


YEAR_KEYS = ('years', 'year_set', 'auto_v', 'auto_years')   # 前の年の絞り込みの項目（2026-11-28 に除いた＝来ても外す）


def no_years(f):
    """絞り込み → 年の項目（YEAR_KEYS）を外した物（年で絞らない）"""
    return {k: v for k, v in dict(f or {}).items() if k not in YEAR_KEYS}


MIN_THEMES = 8   # 絞り込みの中で使える型（theme.load_themes）がこれより少なければ止める（テーマを選べない・Unavailable）
SRC_TEXT = {('ranked',): 'ランク譜面', ('local',): '手元の譜面', ('local', 'ranked'): 'ランク譜面と手元の譜面'}
DIFF_TEXT = {'Expert': 'Expert', 'ExpertPlus': 'Expert+'}
ERRORS = (library_db.LibraryError, sqlite3.Error, OSError, ValueError, KeyError)


class Unavailable(Exception):
    """型のデータベースが使えない（無い・版が合わない・絞り込みの中で使える型が少なすぎる）。字は「型のデータベースが使えない（理由）」
    （compose は字を出して止まる・アプリの記録と画面に出る）"""


def filters_of(spec):
    """--library の中身（JSON の文字列か、JSON のファイルの場所）→ 絞り込み（library_db.export_themes の filters）"""
    if isinstance(spec, dict):
        return dict(spec)
    s = str(spec).strip()
    return json.loads(s if s.startswith('{') else Path(s).read_text(encoding='utf-8'))


def _pair(v, k):
    if not (isinstance(v, (list, tuple)) and len(v) == 2):
        raise ValueError(f'{k} は [下, 上]')
    lo, hi = (float(x) for x in v)
    return (hi, lo) if lo > hi else (lo, hi)


def normalize(f):
    """来た絞り込みを整える（知らない項目・空の項目は落とす。全部の頻度と難しさは「絞らない」・年の項目は 2026-11-28 から落とす）。出どころは
    ランク譜面に固定（sources=['ranked']・手元の譜面の選びは除いた）。None・空なら既定（DEFAULT＝振りにくさ 0 の型の集まり）"""
    if not f:
        f = DEFAULT
    if not isinstance(f, dict):
        raise ValueError('ライブラリの設定は辞書')
    out = {'sources': ['ranked']}
    if f.get('stars'):
        lo, hi = _pair(f['stars'], 'stars')
        out['stars'] = [int(x) if x.is_integer() else x for x in (lo, hi)]
    d = [x for x in f.get('diffs') or [] if x in ('Easy', 'Normal', 'Hard', 'Expert', 'ExpertPlus')]
    out['diffs'] = d or list(library_db.DEFAULT_DIFFS)
    if f.get('freq') in library_db.FREQ:   # 無い＝既定（曲の数に合わせたしきい値）・「珍しい」＝少ない曲にしか出ない型も（theme.thresholds）
        out['freq'] = f['freq']
    if f.get('rarity') in RARE_STEPS:   # 「やや珍しい（4 曲〜）」「珍しい（3 曲〜）」まで（2026-11-16・freq は「珍しい」＝書き出しは珍しいの全部）
        out['freq'] = library_db.FREQ[2]
        out['rarity'] = f['rarity']
    if f.get('hard') in library_db.HARD[:-1]:   # 「難しいまで」＝全部
        out['hard'] = f['hard']
    for k in ('mappers', 'exclude_mappers'):
        if f.get(k):
            out[k] = [str(x) for x in f[k]]
    if 'approx' in f and f['approx'] is not None:
        out['approx'] = bool(f['approx'])
    return out


RARE_STEPS = library_db.RARITY[2:4]   # 設定の rarity に入れる段（やや珍しい・珍しい）。定番・よくあるは freq・ごく珍しいは既定と「珍しい」
def level_of(f):
    """絞り込み → 使ってよい珍しさの段（library_db.RARITY の名前・くじで一番盛り上がる所の上限）。rarity があればそれ・freq の定番／よくあるはそのまま・
    無い（既定）・「珍しい」はごく珍しい（2 曲以上の全部・2026-11-16 利用者「5 段から選ぶ」）"""
    f = f or {}
    if f.get('rarity') in RARE_STEPS:
        return f['rarity']
    return f['freq'] if f.get('freq') in library_db.FREQ[:2] else library_db.RARITY[-1]


def label(f, short=False):
    """絞り込み → 日本語の説明（short＝短い物「ランク Expert・Expert+」）。None・空は既定。年は 2026-11-28 から絞らない（書かない）"""
    if not f:
        f = DEFAULT
    src = tuple(sorted(f.get('sources') or ('local', 'ranked')))
    st = f.get('stars')
    star = '' if not st else f'★〜{st[1]:g}' if st[0] <= 0 else f'★{st[0]:g}〜' if st[1] >= 99 else f'★{st[0]:g}〜{st[1]:g}'
    ds = '・'.join(DIFF_TEXT.get(d, d) for d in f.get('diffs') or library_db.DEFAULT_DIFFS)
    lv = f'{level_of(f)}まで' if f.get('freq') or f.get('rarity') else ''
    if short:
        return ' '.join(x for x in ({'ranked': 'ランク', 'local': '手元'}[src[0]] if len(src) == 1 else 'ランク＋手元', ds, star, lv) if x)
    parts = [SRC_TEXT.get(src, '・'.join(src)), ds + ' の譜面', '年は全部']
    if star:
        parts.append(star + ('（BeatLeader の★だけ）' if f.get('approx') is False else ''))
    if lv:
        parts.append('型の頻度は' + lv)
    if f.get('mappers'):
        parts.append('作者 ' + '・'.join(f['mappers']))
    if f.get('exclude_mappers'):
        parts.append('除く作者 ' + '・'.join(f['exclude_mappers']))
    return '・'.join(parts)


def available(path=None):
    """データベースが使えるか → (使える, 使えない理由, info)。開いたらすぐ閉じる（開いたままだと build_db.py が置き換えられない）"""
    try:
        con = library_db.open_db(path)
    except ERRORS as e:
        return False, str(e), {}
    try:
        return True, '', library_db.info_of(con)
    finally:
        con.close()


def brief(st):
    """diff_stats の全部のまとめ → 曲の個性の目標に使う割合（下の段・上の段・外側の列・斜め（点を除いた向きの中）・1秒のノーツの中央値）"""
    a = (st or {}).get('all')
    if not a:
        return None
    d = a.get('dir_mean') or {}
    v, g, s = d.get('up', 0) + d.get('down', 0), d.get('diag', 0), d.get('side', 0)
    tot = (v + g + s) or 1
    col, row = a.get('col_mean') or [0.25] * 4, a.get('row_mean') or [1 / 3] * 3
    nps = a.get('nps_q1_med_q3')
    return {'diffs': st.get('diffs'), 'songs': st.get('songs'), 'bottom': round(row[0], 4), 'top': round(row[2], 4),
            'outer': round(col[0] + col[3], 4), 'diag': round(g / tot, 4), 'side': round(s / tot, 4),
            'nps': nps[1] if nps else None}


# ---- 量の目安（作業ファイルの amount → compose --nps-target・automap/amount.py・docs/アプリ仕様.md 8 節の 9） ----
# 型のデータベースが使えない PC の参考＝データベースがある時と同じ決め方（NPS_FILTERS の中央値）。★の物差しの一部（automap/rating_scale.py）
NPS_REF = rating_scale.NPS_REF
NPS_BANDS = tuple([a, b] for a, b in zip(_B[:5], _B[1:6]))   # 画面で選べる★の帯
NPS_RANGE = (1.0, 16.0)   # 直接入れる1秒のノーツの数の範囲


def amount_of(a):
    """作業ファイルの amount → {'mode': 'band', 'stars': [下, 上]}・{'mode': 'nps', 'nps': 数}・None（自動＝今のまま・使えない値）"""
    if not isinstance(a, dict):
        return None
    if a.get('mode') == 'band':
        s = a.get('stars')
        if isinstance(s, (list, tuple)) and len(s) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in s):
            lo, hi = sorted(float(x) for x in s)
            if hi > lo:
                return {'mode': 'band', 'stars': [int(x) if x.is_integer() else x for x in (lo, hi)]}
        return None
    if a.get('mode') == 'nps':
        v = a.get('nps')
        if isinstance(v, (int, float)) and not isinstance(v, bool) and NPS_RANGE[0] <= v <= NPS_RANGE[1]:
            return {'mode': 'nps', 'nps': round(float(v), 2)}
    return None


def amount_short(a):
    """量の目安（amount_of の形・None＝自動）→ 短い説明（画面の library.js の amountShort と同じ: 自動・1秒 5.5・★〜8・★6〜8）。
    画面に出す字（今の言語・報告に書く字は amount_target）"""
    a = amount_of(a) if a is not None else None
    if not a:
        return T('ui.auto', '自動')
    if a['mode'] == 'nps':
        return T('srv.lib.amt.nps', '1秒 {n}', n=f'{a["nps"]:.1f}')
    lo, hi = a['stars']
    return f'★〜{hi:g}' if lo <= 0 else f'★{lo:g}〜{hi:g}'


def band_nps(stars):
    """★の帯 [下, 上] → (人の譜面の1秒のノーツの中央値, 譜面の数（参考の値は None）)。型のデータベースの diff_stats（出どころ・年・難易度は
    DEFAULT＝ランク譜面・2020 年以降・Expert／Expert+。曲のライブラリの設定とは別＝型と量は別）。使えない PC・帯に譜面が無い時は
    NPS_REF（同じ帯が無ければ帯の真ん中で参考の値を線でつなぐ）"""
    lo, hi = float(stars[0]), float(stars[1])
    try:
        st = library_db.diff_stats(dict(NPS_FILTERS, stars=[lo, hi]))
        q = ((st or {}).get('all') or {}).get('nps_q1_med_q3')
        if q and q[1]:
            return round(float(q[1]), 2), st.get('diffs')
    except ERRORS:
        pass
    ref = NPS_REF.get((lo, hi))
    if ref is None:
        import numpy as np
        xs = sorted(NPS_REF)
        ref = float(np.interp((lo + min(hi, 14)) / 2, [(a + b) / 2 for a, b in xs], [NPS_REF[k] for k in xs]))
    return round(ref, 2), None


def amount_target(a):
    """作業ファイルの amount → (目安の1秒のノーツの数, 報告に出す出どころの説明) か None（自動＝今のまま）"""
    a = amount_of(a)
    if not a:
        return None
    if a['mode'] == 'nps':
        return a['nps'], '曲の設定で直接'
    v, n = band_nps(a['stars'])
    lo, hi = a['stars']
    band = f'★〜{hi:g}' if lo <= 0 else f'★{lo:g}〜{hi:g}'
    return v, (f'{band} の人の譜面 {n} 難易度の中央値' if n else f'{band} の人の譜面の中央値（参考の値・型のデータベースが使えない）')


def export(spec, pick='fit'):
    """絞り込み → 型（library_db.export_themes の形＋library.stats）。使えない（データベースが無い・版が合わない・使える型が MIN_THEMES より
    少ない）時は Unavailable（止める・前は cache/themes.json に戻して作っていた）。年の項目が来ても年は絞らない（no_years・2026-11-28）。
    pick＝型の選び方（'lottery'＝使える型はくじの候補＝選んだ段までの 2 曲以上の型で数える・2026-11-17 くじに一本化）"""
    from . import theme
    f0 = filters_of(spec)
    f = no_years(f0)
    try:
        lib = library_db.export_themes(f)
        if pick == 'lottery':
            from . import lottery
            n = lottery.level_counts(lib)[library_db.RARITY.index(level_of(f0))]
        else:
            n = len(theme.load_themes(lib))
        if n < MIN_THEMES:
            raise ValueError(T('srv.lib.use.few', '絞り込み（{what}）の中で使える型が {n} しか無い・曲 {songs}＝振りにくさの段を変える（型の集まりは段で決まる）',
                               what=label(f, True), n=n, songs=lib.get('songs')))
        lib['library']['stats'] = brief(library_db.diff_stats(f))
    except ERRORS as e:
        raise Unavailable(T('srv.lib.use.na', '型のデータベースが使えない（{err}）', err=e)) from e
    return lib


def describe(lib):
    """報告に出す「型の出どころ」の文（compose の報告。後ろに「・型 N」が付く）"""
    from . import theme
    L = lib.get('library') or {}
    hm, pm = theme.thresholds(lib)
    s = (f'型のデータベース（{label(L.get("filters"))}）の曲 {lib.get("songs")}・片手の型 {len(lib.get("hands") or [])}・'
         f'両手の組 {len(lib.get("pairs") or [])}・1回だけの並び {len(lib.get("once") or [])}'
         f'（テーマに使うのは片手の型 {hm} 曲以上・両手の組 {pm} 曲以上）')
    st = L.get('stats')
    if st:
        s += (f'。選んだ譜面の割合: 斜め {st["diag"]:.0%}・外側の列 {st["outer"]:.0%}・上の段 {st["top"]:.0%}'
              + (f'・1秒のノーツ {st["nps"]:g}' if st.get('nps') else '') + '（曲の個性の目標をこの分ずらす）')
    if L.get('built_at'):
        s += f'。データベースを作った日 {str(L["built_at"])[:10]}'
    return s


def counts(f):
    """数（比べ・道具用・2026-11-28 から画面には出さない）: 曲・片手の型・両手の組・1回だけの並び・テーマに使える型（theme.load_themes）・
    選んだ譜面の割合。f が空なら既定（年は絞らない）"""
    from . import theme
    f = no_years(f or DEFAULT)
    lib = library_db.export_themes(f)
    hm, pm = theme.thresholds(lib)
    from . import lottery
    return {'source': 'db', 'songs': lib.get('songs'), 'hands': len(lib['hands']), 'pairs': len(lib['pairs']),
            'once': len(lib.get('once') or []), 'themes': len(theme.load_themes(lib)), 'min': [hm, pm],
            'lot_levels': lottery.level_counts(lib), 'level': level_of(f),   # くじの候補の数（段ごと）・選んだ段（2026-11-17）
            'stats': brief(library_db.diff_stats(f)), 'built_at': (lib.get('library') or {}).get('built_at')}


# ---- ★の帯の並べ方・名前（tools/library_build/update_rating.py の比べの表。画面の★の帯の欄は 2026-11-26 に振りにくさへ置き換えた） ----
def band_choices(b):
    """★の段の境目 → 画面で直接選べる帯（ライブラリの窓の帯＋一番上）"""
    return ([0, b[2]], [0, b[3]], [b[1], b[3]], [b[2], b[4]], [b[3], b[5]], [b[4], b[6]])


def stars_text(st):
    """★の帯 [下, 上] → 「★〜8」「★6〜10」「★10〜」（None は「★全部」）"""
    if not st or (st[0] <= 0 and st[1] >= 99):
        return '★全部'
    lo, hi = st
    return f'★〜{hi:g}' if lo <= 0 else f'★{lo:g}〜' if hi >= 99 else f'★{lo:g}〜{hi:g}'
