# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""メロディで小節のテーマを決める＝手本の箱（2026-11-27 利用者・2026-11-28 にアプリの作り直しの既定＝新しい作り・compose の引数が無ければ
前と 1 ビットも同じ＝比べ・テストの道）。アプリは必ず --melody-box（表の場所は box_path・使えなければ box_problem の字で止まる）。

「ほかの曲の似た場所」（compose --melody-box <場所の表>・設定 melody_box）: 利用者「作りたい曲のメロディーの運びと似ている場所が、
過去の曲（人の譜面のある曲）に何か所かある。その場所のノーツ配置は互いに違ってよい。その中からくじで 1 つ選んで置けば、音楽の展開に合った型を
選べるのではないか」。測る役の結果（利用者のプレイリスト＝好きな作者 6 人の 96 曲）: 同じ作者のほかの曲でメロディが近い場所から引くと置き方の
一致が +3.6pt（違う作者 +0.2pt）＝手本は好きな作者の譜面（場所の表は tools/library_build/melody_places.py・manifest でどの曲かを決める）。
- 場所の表: 型の出た範囲を 4 拍の小節に切り、その小節の歌の音符（頭からの拍・高さ・長さ・強さ）・人の譜面の打点（頭からの拍・両手か）・BPM・型。
- 作る曲の小節（box_sigs＝打点の間と両手か・打点の歌の高さの差の並び）と場所が近い（place_near）場所で使われた型を、近い順に違う型を
  BOX_N 個まで＝その小節の箱。箱 ∩ 珍しさの段（lottery.depth）∩ 置ける形（lottery.candidates）。箱が MIN_BOX より小さければ今のテーマのまま。
- 同じ音楽の小節は同じ型（記号・まとまりの中の同じくり返しの記号ごとに 1 回だけ引く）。くじは場所ごと（lottery.draw＝種と場所の名前）。
**近さの決め方は place_near だけ**（定数は SELF_*・BOX_*）。同じ曲の中のメロディの組（--melody-self）・ドラムの型で切り替え（--drum-switch）の
試しは 2026-11-28 に除いた（docs/除いた物.md）。
"""
import json
import math
import os
import sqlite3
import sys
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace

from automap.i18n import T   # 表が使えない訳（TableError・box_problem）は画面と作り直しの記録に出る＝今の言語（docs/開発メモ/多言語.md）

VERSION = 2      # 場所の表の形の版（tools/library_build/melody_places.py の info.version と同じでなければ読まない・2＝人の譜面の打点と BPM）
BAR = 4.0        # 場所の表の小節の長さ（拍・人の譜面は 4 拍の目盛りで切る）
S_MIN = 0.3      # 歌の音符の強さの下限（style.features と同じ）
MIN_NOTES = 2    # 場所の表に入れる小節の歌の音符の下限
BOX_N = 12       # 箱の大きさ（近い順に違う型を何個まで・lottery.BOX と同じ）
MIN_BOX = 3      # 箱がこれより小さければ今の小節のテーマのまま
BOX_TOL = 2.0    # 打点の高さの差の並びの違いの平均（半音）の上限（測る役の「近い」＝2 半音以内）
TEMPO = (0.8, 1.25)   # テンポの比の許し（測る役の「リズムが合う」）
BOX_HITS = 4     # 比べる単位＝続く打点 4 つ（測る役の単位＝同じ手の 4 振りに近い長さ・小節まるごとだと 96 曲でも候補がほぼ無かった）
BOX_ALL_POS = False   # 作る曲の小節の中の続く打点 4 つを全部の位置で比べて箱を合わせる（False＝頭に一番近い 1 か所）
BOX_SHIFT = 1         # 作る曲の小節で比べる続く打点 4 つの始まり＝頭の打点から何個ずらすまで（1＝頭の 1 打点は型の外＝流れの計算に任せる・2026-11-27 利用者）
FULL_MAX_MOVE = 3     # 手本の全部の所の表（melody_full）で、同じ手の続く振りの移動（マスの縦横の和）の上限
BOX_HANDS = False     # リズムに両手かの並びも入れるか（False＝打点の間だけ・2026-11-27 の測りで 6 曲の効く小節 39 → 59%・向きの側は流れの計算が決める）


def _merge(boxes):
    """小節の中の位置ごとの箱 → 型ごとに一番近い近さで合わせた近い順の箱（BOX_N 個まで）"""
    best = {}
    for bx in boxes:
        for d, th in bx:
            k = th.key()
            if k not in best or d < best[k][0]:
                best[k] = (d, th)
    return sorted(best.values(), key=lambda x: (x[0], x[1].key()))[:BOX_N]


def box_sigs(vocal, hits, b0, b1, first=False, starts=None):
    """小節 [b0, b1) の続く打点 BOX_HITS 個ごとの (リズム＝打点の間と両手か, (高さの分かる打点の並び, 高さの差の並び))（高さの分かる打点が
    SELF_MIN 以上の物だけ）。first＝頭に一番近い 1 つだけ（作る曲の小節＝型は小節の頭からたどり直す）・無ければ場所の表の小節の全部。
    starts＝始まりの打点の番号の並び（作る曲の小節＝(0, 1…BOX_SHIFT)）→ [(番号, 形)]"""
    ns = bar_notes(vocal, b0, b1)
    hs = sorted((h.beat - b0, int(h.hands)) for h in hits if b0 - 1e-6 <= h.beat < b1 - 1e-6)
    out = []
    if not ns:
        return out
    for k in (range(0, len(hs) - BOX_HITS + 1) if starts is None else [s for s in starts if s + BOX_HITS <= len(hs)]):
        w = hs[k:k + BOX_HITS]
        ps = [hit_pitch(ns, x) for x, _ in w]
        if sum(1 for p in ps if p is not None) < SELF_MIN:
            continue
        pp = [p for p in ps if p is not None]
        rhythm = (tuple(int(round((b - a) * SELF_Q)) for (a, _), (b, _) in zip(w, w[1:])), tuple(h for _, h in w) if BOX_HANDS else ())
        sg = ((rhythm, BOX_HITS), (tuple(p is not None for p in ps), tuple(b - a for a, b in zip(pp, pp[1:]))))
        out.append((k, sg) if starts is not None else sg)
        if first:
            break
    return out


def bar_notes(vocal, b0, b1):
    """歌の音符（onsets.json の vocal＝{beat, midi, length, s}）→ 小節 [b0, b1) の [(小節の頭からの拍, 高さ, 長さ, 強さ)]（強さ S_MIN 以上）"""
    return [(v['beat'] - b0, float(v['midi']), float(v.get('length') or 0), float(v['s'])) for v in vocal
            if b0 - 1e-6 <= v['beat'] < b1 - 1e-6 and v['s'] >= S_MIN and v.get('midi', 0) > 0]


# ---- 歌の次の手がかり（2026-11-27 利用者「歌の無い所も、その他の楽器の音楽を使って当て込んでほしい」「曲のボリュームも多少うまく使えると」） ----
CUES = ('v', 'o', 'd')   # 箱を作る手がかりの順: 歌の高さ → その他の楽器の高さ → ドラムの種類の並び（手本の全部の所の表の 3 つ目の形だけ o・d がある）
CUE_TEXT = {'v': '歌の高さ', 'o': 'その他の楽器の高さ', 'd': 'ドラムの種類の並び'}
OTHER_VER = 1
OTHER_MIN_LEN = 0.125    # その他の楽器の音符の長さの下限（拍・短い物は和音の揺れ）
DRUM_SNAP = 0.125        # 打点のドラムの種類・強さ＝始まりがこの拍以内の打点の候補
DRUM_KINDS = (('kick', 'K'), ('snare', 'S'), ('hihat', 'H'))   # 1 打点に 1 字（先の種類が勝つ・無ければ '-'）
ACC_KINDS = ('kick', 'snare', 'hihat', 'other', 'bass', 'vocal')
BOX_TIE_MIX = True       # 近さが同じ候補どうしは種と場所から決まる重み付きのくじで並べる（False＝表の行の順・2026-11-27）
BOX_EASE = True          # 箱の型に theme.tf_ease を掛ける（False＝人が置いたまま・試し・compose --box-follow・2026-11-28: 表の配置の上段 20.9%・
                         # ↓ の次の ↑ 80%・外の上 20% が軽くすると 11%・69%・31% になり、作った譜面の値そのものだった）
BOX_ACCENT = False       # 箱の中の並べ替え: 近さが同じなら打点 4 つの強さの形（acc）が近い順（2026-11-27 の 6 曲で曲の中の変化が 5 曲で減り・NLM の警告 3 → 5＝切る・切ると表の行の順）


def other_notes(stem_dir, bpm, lead_ms, cache_path=None, tempo=None):
    """分けた音の「その他」（other.flac）から歌と同じやり方で高さの流れ（audio.vocal_notes）→ [{beat, midi, length, s}]（長さ OTHER_MIN_LEN 拍以上）。
    cache_path があればそこに控える（作る曲は分けた音のフォルダの other_notes.json・onsets.json の形と版は変えない）。other.flac が無ければ []
    （控えがあればそれ）。控えの鍵に other.flac の更新時刻と大きさ（src・2026-11-28＝分け直したら作り直す）。前の鍵（src が無い）の控えは、
    other.flac より後に書いた物だけ使って今の鍵で書き直す。書くのは一時ファイルから置き換え（展開の派生が同時に書く・読む）。
    tempo＝テンポの変わる曲の目盛り（nlmf.TempoMap・鍵の tp・無ければ bpm で一定）"""
    from . import nlmf
    tempo = tempo or nlmf.TempoMap(bpm)
    base = nlmf.with_tp({'ver': OTHER_VER, 'bpm': bpm, 'lead_ms': lead_ms}, tempo)
    src = Path(stem_dir) / 'other.flac'
    try:
        st = src.stat()
    except OSError:
        st = None
    key = dict(base, src=[st.st_mtime_ns, st.st_size]) if st else None
    if cache_path:
        try:
            cp = Path(cache_path)
            d = json.loads(cp.read_text(encoding='utf-8'))
            got = d.get('key')
            if got == key or (st is None and isinstance(got, dict) and {k: v for k, v in got.items() if k != 'src'} == base):
                return d['notes']
            if st is not None and got == base and cp.stat().st_mtime_ns >= st.st_mtime_ns:   # 前の鍵の控え（分けた音より後に書いた物）
                _write_atomic(cp, {'key': key, 'notes': d['notes']})
                return d['notes']
        except (OSError, ValueError, KeyError, AttributeError):
            pass
    if st is None:
        return []
    from . import audio
    out = []
    for x in audio.vocal_notes(src, layered=False):   # 歌の決まり（重ねた歌の所）は使わない＝控え・箱の表と同じ拾い方のまま
        ln = tempo.beats(x['t0'] + lead_ms / 1000.0, x['t1'] + lead_ms / 1000.0) if not tempo.flat else (x['t1'] - x['t0']) * bpm / 60
        if ln >= OTHER_MIN_LEN:
            out.append({'beat': round(audio.sec_to_beat(x['t0'], bpm, lead_ms, tempo), 4), 'midi': round(x['midi'], 2), 'length': round(ln, 4), 's': round(x['s'], 3)})
    if cache_path:
        _write_atomic(Path(cache_path), {'key': key, 'notes': out})
    return out


def _write_atomic(path, obj):
    """JSON を同じフォルダの一時ファイルに書いてから置き換える（置き換えられなければ控えないだけ）"""
    tmp = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    try:
        tmp.write_text(json.dumps(obj), encoding='utf-8')
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


class Onsets:
    """打点の候補（onsets.json の onsets）を種類ごとの拍の並び（強さ S_MIN 以上）にして、打点の近くを速く引く"""

    def __init__(self, ons):
        import bisect
        self._bis = bisect
        self.k = {}
        for kind, lst in (ons or {}).items():
            xs = sorted((float(o['beat']), float(o.get('s') or 0)) for o in lst if (o.get('s') or 0) >= S_MIN)
            self.k[kind] = ([b for b, _ in xs], [s for _, s in xs])

    def near(self, kind, b):
        """種類 kind の、拍 b から DRUM_SNAP 以内の打点の強さの一番大きい物（無ければ None）"""
        bs, ss = self.k.get(kind, ([], []))
        i = self._bis.bisect_left(bs, b - DRUM_SNAP - 1e-9)
        best = None
        while i < len(bs) and bs[i] <= b + DRUM_SNAP + 1e-9:
            best = ss[i] if best is None else max(best, ss[i])
            i += 1
        return best


def drum_shape(on, beats):
    """続く打点の拍 beats（4 つ）→ (ドラムの種類の並び＝1 打点に 1 字（DRUM_KINDS の先の種類が勝つ・無ければ '-'）,
    強さの形＝打点ごとの一番強い候補の、4 つの中の一番に対する割合を 3 段（2＝0.75 以上・1＝0.4 以上・0）)。曲の音圧によらない"""
    seq, st = [], []
    for b in beats:
        lab = '-'
        for kind, ch in DRUM_KINDS:
            if on.near(kind, b) is not None:
                lab = ch
                break
        seq.append(lab)
        st.append(max([v for v in (on.near(kk, b) for kk in ACC_KINDS) if v is not None] or [0.0]))
    m = max(st) or 1.0
    return ''.join(seq), tuple(2 if s >= 0.75 * m else 1 if s >= 0.4 * m else 0 for s in st)


def bar_cues(vocal, other, on, hits, b0, b1, starts):
    """作る曲の小節の、始まりの打点ごとの手がかり → [(番号, {v: 歌の形, o: その他の楽器の形, d: ドラムの形, acc: 強さの形})]"""
    hs = sorted((h.beat, int(h.hands)) for h in hits if b0 - 1e-6 <= h.beat < b1 - 1e-6)
    vs = dict(box_sigs(vocal, hits, b0, b1, starts=starts)) if vocal else {}
    os_ = dict(box_sigs(other, hits, b0, b1, starts=starts)) if other else {}
    out = []
    for k in starts:
        if k + BOX_HITS > len(hs):
            continue
        w = hs[k:k + BOX_HITS]
        rhythm = (tuple(int(round((y - x) * SELF_Q)) for (x, _), (y, _) in zip(w, w[1:])), tuple(h for _, h in w) if BOX_HANDS else ())
        ds, acc = drum_shape(on, [x for x, _ in w]) if on is not None else (None, None)
        out.append((k, {'v': vs.get(k), 'o': os_.get(k), 'd': ((rhythm, BOX_HITS), ds) if ds and ds != '-' * BOX_HITS else None, 'acc': acc}))
    return out


def place_near(sa, bpm_a, sb, bpm_b):
    """作る曲の小節の形 sa（BPM bpm_a）と場所の形 sb（BPM bpm_b）の近さ（打点の高さの差の並びの違いの平均・半音）か None（近くない）。
    （どちらも box_sigs＝続く打点 BOX_HITS 個）。リズムが同じ（打点の間・両手か）・高さの分かる打点の並びが同じ・テンポの比が TEMPO の中・
    違いの平均が BOX_TOL 以内（移調しても同じ）"""
    if sa[0] != sb[0] or sa[1][0] != sb[1][0]:
        return None
    if bpm_a and bpm_b and not TEMPO[0] <= bpm_b / bpm_a <= TEMPO[1]:
        return None
    ds = [abs(a - b) for a, b in zip(sa[1][1], sb[1][1])]
    if len(ds) < SELF_MIN - 1:
        return None
    v = sum(ds) / len(ds)
    return v if v <= BOX_TOL + 1e-9 else None


# ---- 場所の表 ----

_TABLE = {}


class TableError(Exception):
    pass


def theme_key(kind, key):
    """場所の表の型（patterns.kind・key＝型のデータベースと同じ）→ theme.Theme.key()（片手の型は左右対称＝(c, c)・両手の組は (a, b)）"""
    if kind == 'pair':
        a, b = key.split('|')
        return (tuple(map(tuple, json.loads(a))), tuple(map(tuple, json.loads(b))))
    c = tuple(map(tuple, json.loads(key)))
    return (c, c)


# 手本の全部の所の表（kind 'shapes'・tools/library_build/melody_full.py の --out）の見出しと索引（2026-11-28）: 前は表を全部読んで
# 作り直しのプロセスごとに 12.4 秒・1.18GB かかった（1,023 曲・53 万行）→ 小節の鍵（リズムと、高さの分かる打点の並び｜ドラムの種類の並び）が
# 同じ行だけを索引で引く（引いた行は覚える・近さは引いた行で数える）。同じ鍵の中は表の行の順（ORDER BY id）＝全部を読んだ時と同じ行・同じ順・同じ答え。
FULL_VER = 2     # 手本の全部の所の表の作り方の版（表の info の full_ver・melody_full.py の作り方を変えたら上げる＝今ある表は作り直し）
# 2＝行ごとの配置の段（lv）と珍しさ（pn）の列（2026-11-28）。前の版 1 の表（FULL_OLD・列が無い）は読めるが振りにくさの段で絞らない（知らせ）
FULL_OLD = (1,)
INDEX_VER = 1    # 表の索引の版（表の info の index・tools/library_build/melody_full.py --reindex が付ける）
LV_VER = 1       # 配置の段の決め方の版（表の info の lv・melody_full.place_level を変えたら上げる・違う表は段で絞らない＝知らせ）
PN_BINS = (1, 2, 3, 5, 10)   # 珍しさ pn の区切り（配置の置かれた回数 1・2・3〜4・5〜9・10〜 → 0〜4）
FULL_CUES = {'v': ('shapes_v', 'mask', 'iv'), 'o': ('shapes_o', 'omask', 'oiv'), 'd': ('shapes_d', 'dseq', None)}   # 手がかり → (索引, 鍵の列, 高さの差の列)


def full_consts():
    """手本の全部の所の表を作った決まりのうち、作る側（compose）と表で一致が要る定数（表の info の consts・読む時に比べる）。
    BOX_TOL・TEMPO・BOX_N・MIN_BOX・BOX_HANDS は読む時に効かせる（表に焼き込んでいない＝変えても表を作り直さなくてよい）"""
    return {'BAR': BAR, 'BOX_HITS': BOX_HITS, 'SELF_Q': SELF_Q, 'SELF_MIN': SELF_MIN, 'SELF_SNAP': SELF_SNAP, 'S_MIN': S_MIN,
            'FULL_MAX_MOVE': FULL_MAX_MOVE, 'OTHER_VER': OTHER_VER, 'OTHER_MIN_LEN': OTHER_MIN_LEN, 'DRUM_SNAP': DRUM_SNAP,
            'DRUM_KINDS': [list(x) for x in DRUM_KINDS], 'ACC_KINDS': list(ACC_KINDS)}


def index_sql(cols):
    """表の索引を作る文（鍵の列がある手がかりだけ・鍵の無い行は入れない）"""
    return [f'CREATE INDEX IF NOT EXISTS {name} ON shapes (ioi, {col}) WHERE {col} IS NOT NULL'
            for name, col, _ in FULL_CUES.values() if col in cols]


def _full_head(info):
    """手本の全部の所の表の見出し（作り方の版・比べ方の定数）を確かめる → 知らせ（見出しの無い前の表）。合わなければ TableError（作り直しが要る）"""
    if 'full_ver' not in info:
        return ['見出し（作り方の版・比べ方の定数）が無い前の表＝今の作り方と合うかを確かめられない'
                '（tools/library_build/melody_full.py --reindex <表> で付ける）']
    if info.get('full_ver') != FULL_VER and info.get('full_ver') not in FULL_OLD:
        raise TableError(T('srv.lib.box.tblFull', '手本の表の作り方の版が合わない（表 {got}・この版は {want}）→ tools/library_build/melody_full.py で表を作り直す',
                           got=info.get('full_ver'), want=FULL_VER))
    got = info.get('consts') or {}
    bad = [T('srv.lib.box.tblConst', '{k} 表 {got}・今 {now}', k=k, got=got.get(k), now=v)
           for k, v in json.loads(json.dumps(full_consts())).items() if got.get(k) != v]
    if bad:
        raise TableError(T('srv.lib.box.tblConsts', '手本の表を作った決まりが今と合わない（{list}）→ tools/library_build/melody_full.py で表を作り直す',
                           list=T('ui.sep', '・').join(bad)))
    if info.get('full_ver') in FULL_OLD:
        return [f'配置の段の列が無い前の版の表（作り方の版 {info.get("full_ver")}）＝振りにくさの段で箱を絞らない'
                '（tools/library_build/melody_full.py で作り直すと絞れる）']
    return []


def lv_ok(info, cols):
    """表の行の配置の段（lv）・珍しさ（pn）で絞れるか（列があり、段の決め方の版が今と同じ）"""
    return 'lv' in cols and 'pn' in cols and info.get('lv') == LV_VER


def _index_why(con, info, cols):
    """索引で引けない訳（引ければ None）"""
    if info.get('index') != INDEX_VER or not isinstance(info.get('cue_rows'), dict) or 'places' not in info:
        return ('索引が無い' if 'index' not in info else f'索引の版が違う（表 {info.get("index")}・この版は {INDEX_VER}）')
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    miss = [name for name, col, _ in FULL_CUES.values() if col in cols and name not in have]
    return f'索引が無い（{"・".join(miss)}）' if miss else None


class _Themes(Mapping):
    """索引で引く表の型 {Theme.key(): Theme}: 引いた行の型は覚える。並べる・数える・引いていない型を見る時は表の全部の型を読む
    （全部を読んだ時と同じ型・同じ順＝表の行の順で最初に出た物）"""

    def __init__(self, lz):
        self.lz, self.got, self.full = lz, {}, False

    def __contains__(self, tk):
        return tk in self.got or (not self.full and tk in self._all())

    def __getitem__(self, tk):
        try:
            return self.got[tk]
        except KeyError:
            if self.full:
                raise
            return self._all()[tk]

    def __iter__(self):
        return iter(self._all())

    def __len__(self):
        return len(self._all())

    def _all(self):
        if not self.full:
            out = {}
            try:
                for a, b in self.lz.con.execute('SELECT a, b FROM shapes ORDER BY id'):
                    tk = self.lz.theme_of(a, b)
                    if tk not in out:
                        out[tk] = self.got[tk]
            except sqlite3.Error as e:
                raise TableError(T('srv.lib.box.tblRead', '場所の表が読めない: {err}', err=e)) from e
            self.got, self.full = out, True
        return self.got


class _Cue:
    """索引で引く表の手がかり 1 つ（'v'・'o'・'d'）: 全部を読んだ時の index・idx[手がかり] と同じ口（get(鍵) → [(形, BPM, 型の鍵, 数, 強さの形)]）"""

    def __init__(self, lz, cue):
        self.lz, self.cue = lz, cue

    def __bool__(self):
        return self.lz.rows_n.get(self.cue, 0) > 0

    def get(self, key, default=()):
        rows = self.lz.rows(self.cue, key)
        if not rows:
            return default
        return [(sg, pb, self.lz.theme_of(a, b), cnt, tuple(json.loads(ac)) if ac else None, lv, pn) for sg, pb, a, b, cnt, ac, lv, pn in rows]


class _Lazy:
    """手本の全部の所の表（索引あり）: 小節の鍵ごとに要る行だけを表から引く（引いた行・型は覚える・表のファイルはつないだまま）"""

    def __init__(self, con, info, cols):
        self.con = con
        self.rows_n = {c: int((info.get('cue_rows') or {}).get(c) or 0) if col in cols else 0 for c, (_, col, _v) in FULL_CUES.items()}
        self.cache, self.tks = {}, {}
        self.themes = _Themes(self)
        self.lv = lv_ok(info, cols)   # 行の配置の段・珍しさで絞れる（無ければ行の段・珍しさは None）

    def close(self):
        try:
            self.con.close()
        except sqlite3.Error:
            pass

    def rows(self, cue, key):
        """鍵 (リズム, 高さの分かる打点の並び｜ドラムの種類の並び) の行 → [(形, BPM, a の字, b の字, 数, 強さの形の字, 配置の段, 珍しさ)]（表の行の順・覚える）。
        形は全部を読んだ時と同じ（'v'・'o'＝(リズム, (高さの分かる打点の並び, 高さの差の並び))・'d'＝鍵）"""
        ck = (cue, key)
        got = self.cache.get(ck)
        if got is None:
            got = self.cache[ck] = self._fetch(cue, key)
        return got

    def _fetch(self, cue, key):
        try:
            r, m = key
            (ioi, hands), hits = r
        except (TypeError, ValueError):
            return []
        # 全部を読んだ時の鍵は ((表の打点の間, 表の両手か if BOX_HANDS else ()), BOX_HITS)・高さの分かる打点の並び（空の行は入れない）
        if hits != BOX_HITS or (not BOX_HANDS and hands != ()) or not m or not self.rows_n.get(cue):
            return []
        _, col, vcol = FULL_CUES[cue]
        # 表の鍵の列は json.dumps の字（melody_full.py が書く・--reindex が確かめる）＝作る曲の鍵も同じ字にして引く（打点の間は整数・並びは真偽）
        q = (f'SELECT {vcol or "NULL"}, bpm, a, b, n, acc, {"lv, pn" if self.lv else "NULL, NULL"} FROM shapes WHERE ioi = ? AND {col} = ?'
             + (' AND hands = ?' if BOX_HANDS else '') + ' ORDER BY id')
        args = [json.dumps(list(ioi)), m if cue == 'd' else json.dumps(list(m))] + ([json.dumps(list(hands))] if BOX_HANDS else [])
        try:
            res = self.con.execute(q, args).fetchall()
        except sqlite3.Error as e:
            raise TableError(T('srv.lib.box.tblRead', '場所の表が読めない: {err}', err=e)) from e
        if cue == 'd':
            return [(key, pb, a, b, cnt, ac, lv, pn) for _, pb, a, b, cnt, ac, lv, pn in res]
        return [((r, (m, tuple(json.loads(iv)))), pb, a, b, cnt, ac, lv, pn) for iv, pb, a, b, cnt, ac, lv, pn in res]

    def theme_of(self, a, b):
        """行の置き方の字 → Theme.key()（型は themes に覚える・全部を読んだ時と同じ作り方）"""
        tk = self.tks.get((a, b))
        if tk is None:
            from . import theme
            th = theme.Theme([tuple(s) for s in json.loads(a)], [tuple(s) for s in json.loads(b)], 1, 'place')
            tk = self.tks[(a, b)] = th.key()
            self.themes.got.setdefault(tk, th)
        return tk

    def table(self, info, notes):
        v = _Cue(self, 'v')
        return {'index': v, 'idx': {'v': v, 'o': _Cue(self, 'o') if self.rows_n['o'] else {}, 'd': _Cue(self, 'd') if self.rows_n['d'] else {}},
                'places': int(info.get('places') or 0), 'n_songs': int(info.get('songs') or 0), 'info': info, 'full': True,
                'themes': self.themes, 'lazy': self, 'notes': notes, 'lv': self.lv}


def _remember(k, out):
    forget()
    _TABLE[k] = out
    return out


# ---- 表の場所（2026-11-28・新しい作り＝手本の箱とドラムで両手に切り替えた・アプリの作り直しは必ずこの表を使う） ----
BOX_FILE = 'melody-box.sqlite'   # 配布物に入れる手本の箱の表の名前（同梱物の data/ の中・型のライブラリの data/library-dist.sqlite と同じ置き場）


def box_path(cfg=None):
    """アプリが compose に渡す手本の箱の表の場所: 設定の melody_box（場所の字）→ 無ければ同梱の場所（config.app_root()/data/BOX_FILE＝
    配布物のふりは同梱物の場所・型のライブラリの library_db.BUNDLED と同じ考え方）。設定が false＝切る（比べ用・画面に出さない＝前の作りの
    くじだけ・くじの type_pick: "fit" と同じ扱い）→ None。ファイルが無くても場所を返す（compose が box_problem の字で止まる）"""
    from . import config
    c = config.load() if cfg is None else cfg
    v = c.get('melody_box')
    if v is False:
        return None
    if isinstance(v, str) and v.strip():
        return Path(v.strip())
    return config.app_root() / 'data' / BOX_FILE


def box_problem(path):
    """手本の箱の表をアプリの作り直しに使えない訳（使えれば None）: 無い・読めない・形の版（VERSION）が違う・手本の全部の所の表（kind 'shapes'）で
    ない・作り方の版（FULL_VER）が違う・作った決まり（full_consts）が違う・配置の段（lv）で絞れない。字は画面と作り直しの記録に出る＝使う人の言葉で
    （今の言語・automap.i18n.T）"""
    p = Path(path)
    if not p.is_file():
        return T('srv.lib.box.none', '手本の箱の表が無い（{path}）', path=p)
    try:
        con = sqlite3.connect(f'file:{p.as_posix()}?mode=ro', uri=True)
        try:
            info = {a: json.loads(b) for a, b in con.execute('SELECT k, v FROM info')}
            cols = {r[1] for r in con.execute('PRAGMA table_info(shapes)')}
        finally:
            con.close()
    except (sqlite3.Error, ValueError) as e:
        return T('srv.lib.box.bad', '手本の箱の表が読めない（{name}・{err}）', name=p.name, err=e)
    if info.get('version') != VERSION:
        return T('srv.lib.box.ver', '手本の箱の表の形の版が合わない（{name}・表 {got}・この版は {want}）', name=p.name, got=info.get('version'), want=VERSION)
    if info.get('kind') != 'shapes':
        return T('srv.lib.box.kind', '手本の箱の表が手本の全部の所の表でない（{name}・{kind}）', name=p.name, kind=info.get('kind'))
    if info.get('full_ver') != FULL_VER:
        return T('srv.lib.box.full', '手本の箱の表の作り方の版が合わない（{name}・表 {got}・この版は {want}）', name=p.name, got=info.get('full_ver'), want=FULL_VER)
    try:
        _full_head(info)
    except TableError as e:
        return T('srv.lib.box.head', '{err}（{name}）', err=e, name=p.name)
    if not lv_ok(info, cols):
        return T('srv.lib.box.lv', '手本の箱の表で振りにくさの段を使えない（{name}・配置の段の決め方の版 表 {got}・この版は {want}）',
                 name=p.name, got=info.get('lv'), want=LV_VER)
    return None


def table_notes(path):
    """覚えた表の知らせ（見出し・索引が無い等・load が標準エラーにも出した物）"""
    for (pp, *_), t in _TABLE.items():
        if pp == str(Path(path)):
            return list(t.get('notes') or [])
    return []


def forget():
    """覚えた表を忘れる（索引で引く表はつないだままのファイルを閉じる）"""
    for t in _TABLE.values():
        if t.get('lazy') is not None:
            t['lazy'].close()
    _TABLE.clear()


def load(path):
    """場所の表 → {index: {(リズム, 高さの分かる打点の並び): [(高さの差の並び, BPM, Theme.key(), 曲)]}, places, n_songs, info, notes}（ファイルごとに覚える）。
    手本の全部の所の表は見出し（作り方の版・定数）を確かめ（合わなければ TableError）、索引があれば小節ごとに要る行だけ引く（index・idx は同じ口・
    'lazy'）。索引・見出しが無い表は知らせ（notes・標準エラー）を出して全部を読む（前の読み方）"""
    p = Path(path)
    try:
        st = p.stat()
    except OSError as e:
        raise TableError(T('srv.lib.box.tblNone', '場所の表が無い: {path}', path=p)) from e
    k = (str(p), st.st_mtime_ns, st.st_size)
    if k in _TABLE:
        return _TABLE[k]
    con = sqlite3.connect(f'file:{p.as_posix()}?mode=ro', uri=True, check_same_thread=False)
    lazy, tnotes = None, []
    try:
        info = {a: json.loads(b) for a, b in con.execute('SELECT k, v FROM info')}
        if info.get('version') != VERSION:
            raise TableError(T('srv.lib.box.tblVer', '場所の表の版が合わない（{got}・この版は {want}）→ tools/library_build/melody_places.py で作り直す',
                               got=info.get('version'), want=VERSION))
        full = info.get('kind') in ('full', 'shapes')
        if info.get('kind') == 'shapes':   # 曲・作者・位置を持たない形（tools/library_build/melody_full.py の --out）
            cols = {r[1] for r in con.execute('PRAGMA table_info(shapes)')}
            tnotes = _full_head(info)
            why = _index_why(con, info, cols)
            if why is None:
                lazy = _Lazy(con, info, cols)
            else:
                tnotes.append(f'{why} → 表を全部読む（遅い・作り直しのたびに 10 秒ほど・tools/library_build/melody_full.py --reindex <表> で索引を付ける）')
                more = ', omask, oiv, dseq, acc' if 'dseq' in cols else ', NULL, NULL, NULL, NULL'   # 歌の次の手がかりの列（無い表は歌だけ）
                more += ', lv, pn' if lv_ok(info, cols) else ', NULL, NULL'   # 配置の段・珍しさ（無い表は段で絞らない）
                rows = con.execute(f'SELECT a, b, ioi, hands, mask, iv, bpm, n{more} FROM shapes ORDER BY id').fetchall()
        else:
            rows = con.execute('SELECT a, b, wlen, notes, hits, bpm, song FROM places4 ORDER BY id' if full else
                               'SELECT kind, pkey, wlen, notes, hits, bpm, song FROM places ORDER BY id').fetchall()
    except sqlite3.Error as e:
        raise TableError(T('srv.lib.box.tblRead', '場所の表が読めない: {err}', err=e)) from e
    finally:
        if lazy is None:
            con.close()
    for x in tnotes:
        print(f'メロディの箱の表（{p.name}）: {x}', file=sys.stderr, flush=True)
    if lazy is not None:
        return _remember(k, lazy.table(info, tnotes))
    from . import theme
    index, kc, songs, n, themes = {}, {}, set(), 0, {}
    idx = {'v': index, 'o': {}, 'd': {}}
    lv_t = False
    if info.get('kind') == 'shapes':
        lv_t = lv_ok(info, cols)
        for a_, b_, ioi, hands, mask, iv, bpm, cnt, omask, oiv, dseq, acc, lv, pn in rows:
            th = theme.Theme([tuple(s) for s in json.loads(a_)], [tuple(s) for s in json.loads(b_)], 1, 'place')
            tk = th.key()
            themes.setdefault(tk, th)
            r = ((tuple(json.loads(ioi)), tuple(json.loads(hands)) if BOX_HANDS else ()), BOX_HITS)
            ac = tuple(json.loads(acc)) if acc else None
            mk = json.loads(mask) if mask else None
            if mk:
                sg = (r, (tuple(mk), tuple(json.loads(iv))))
                index.setdefault((r, sg[1][0]), []).append((sg, bpm, tk, cnt, ac, lv, pn))
            om = json.loads(omask) if omask else None
            if om:
                sg = (r, (tuple(om), tuple(json.loads(oiv))))
                idx['o'].setdefault((r, sg[1][0]), []).append((sg, bpm, tk, cnt, ac, lv, pn))
            if dseq:
                idx['d'].setdefault((r, dseq), []).append(((r, dseq), bpm, tk, cnt, ac, lv, pn))
            n += cnt
        rows = []
        songs = set(range(int(info.get('songs') or 0)))
    for kind, pkey, wlen, notes, hits, bpm, song in rows:
        voc = [{'beat': x, 'midi': m, 'length': ln, 's': s} for x, m, ln, s in json.loads(notes)]
        hs = [SimpleNamespace(beat=x, hands=h) for x, h in json.loads(hits or '[]')]
        # 手本の全部の所の場所は、その場所の頭の打点から続く 4 つだけ（置き方はそこから始まる）・型の範囲の場所は小節の中の全部
        sgs = [s for _, s in box_sigs(voc, hs, 0.0, wlen or BAR, starts=[0])] if full else box_sigs(voc, hs, 0.0, wlen or BAR)
        if not sgs:
            continue
        tk = kc.get((kind, pkey))
        if tk is None:
            if full:   # 手本の全部の所: その場所の置き方（右手の形の両手の 4 振り）から直にテーマ
                th = theme.Theme([tuple(s) for s in json.loads(kind)], [tuple(s) for s in json.loads(pkey)], 1, 'place')
                tk = kc[(kind, pkey)] = th.key()
                themes[tk] = th
            else:
                tk = kc[(kind, pkey)] = theme_key(kind, pkey)
        for sg in sgs:
            index.setdefault((sg[0], sg[1][0]), []).append((sg, bpm, tk, 1, None, None, None))
        songs.add(song)
        n += 1
    out = {'index': index, 'idx': idx, 'places': n, 'n_songs': len(songs), 'info': info, 'full': full, 'themes': themes, 'notes': tnotes,
           'lv': lv_t}
    return _remember(k, out)


# ---- 作る曲の小節ごとの箱 ----

def _tie(tie, tk, k, cnt, w=1.0):
    """近さが同じ候補どうしの順（種と場所 tie・候補から決まる・同じ入力なら同じ答え）: 重み付きのくじ（−log u ÷ 数＝人がよく置いた形ほど先）。
    w＝重みの倍率（珍しさ・入りやすさ・1＝前と同じ答え）"""
    import hashlib
    u = (int.from_bytes(hashlib.sha256(repr((tie, tk, k)).encode('utf-8')).digest()[:8], 'big') + 1) / (2 ** 64 + 2)
    c = max(1, cnt or 1)
    return -math.log(u) / (c * w if w != 1.0 else c)


# ---- 振りにくさの段で箱を絞る（2026-11-28・apply の tough・docs/方針.md 6.45） ----
# 調べ役の結果: 箱から引く時に段を使っていなかった＝段 0 が前の作り（箱なし）よりきつく（90° の曲がり 0.2 → 1.3%）、段を変えても難しさが
# あまり動かなかった。よく置かれた配置ほど易しい（元の★・難易度とはほぼ無関係）。→ 行ごとの配置の段（lv・melody_full.place_level）が小節の
# 打点の段（曲の段＋区間の差＝flow.Event.tough と同じ）以下の行だけを箱に入れ、箱が MIN_BOX より小さければ段を 1 つずつ上げて探す（LV_TOP まで＝
# 絞らないのと同じ・それでも足りなければ今の小節のテーマ）
LV_TOP = 3           # 配置の段の一番上（flow.TOUGH_MAX と同じ）
BOX_PN_POW = {}      # 小節の段 → 珍しさのくじの重み（2 ** (値 × pn)・正＝よく置かれた配置を先に・負＝珍しい配置を先に）。無い段は 0＝人の置いた数のまま
# 小節のつなぎ目（2026-11-28・docs/方針.md 6.45）: 小節ごとに別々に引いた型のつなぎ目で 90° の曲がり・上の段の振り下ろしが出る（流れの計算は小節の
# 頭で新しい型の頭＝手の振りの向きに合う 0 番か 1 番の振りから入る）。前の小節の型に合わせると、指示を変えた所から後ろの小節へ型の変わりが
# 伝わる → 前の小節を見ずに「どの型からでも入りやすい入り方」の型を、近さが同じ候補のくじで先にする: 両手の型の入り（ENTRY_IDX の振り）の
# 縦（↑↓）でない振り 1 つごとに、くじの重みを BOX_ENTRY_K で割る（縦の入りは前の振りがどの向きでも 45° までの曲がり・斜めの入りは 3 回に 1 回 90°）。
# 1＝切る（前と同じ答え）
BOX_ENTRY_K = 1.0
ENTRY_IDX = (0, 1)


PLACE_T90 = 67   # 90° の曲がりの区切り（tools/library_build/melody_full.T90 と同じ）


def cycle_level(a, b):
    """型（右手の形の両手の振り a＝右手・b＝左手）の配置の段 −2〜+3: tools/library_build/melody_full.place_level と同じ決まりから、両手が
    同時に振る所（段違い・斜めのずれ）を除いた物（振りの拍の分からない型＝くじの型を、展開の派生の段と比べる・2026-11-28）。
    同時に振る所が無い配置なら place_level と同じ答え（tests/test_melody.py）"""
    from . import flow
    side = strain = t90 = big3 = top2 = 0
    for seq in (a, b):
        top2 += sum(1 for x, y, d in seq if y == 2 and flow.parity_of(flow.RIGHT, d) == flow.B) >= 2
        for i, (x, y, d) in enumerate(seq):
            side += d in (2, 3)
            strain += d in (7, 4)
            if i:
                px, py, pd = seq[i - 1]
                big3 += abs(px - x) + abs(py - y) >= 3
                t90 += 180 - flow.angle_between(pd, d) > PLACE_T90
    if side:
        return 3
    if strain >= 2 or t90 >= 2:
        return 2
    if t90 or strain:
        return 1
    if big3 or top2:
        return 0
    return -2


def entry_w(th):
    """型の入りやすさのくじの重みの倍率（BOX_ENTRY_K ** −(両手の入りの縦でない振りの数)）"""
    k = sum(1 for cyc in (th.a, th.b) for j in ENTRY_IDX if j < len(cyc) and cyc[j][2] not in (0, 1))
    return BOX_ENTRY_K ** -k


def _near(cue, sig, bpm, sg, pb):
    """箱の候補の近さ（'d'＝テンポの比だけ・ほかは place_near）か None"""
    if cue == 'd':
        return 0.0 if not (bpm and pb) or TEMPO[0] <= pb / bpm <= TEMPO[1] else None
    return place_near(sig, bpm, sg, pb)


def _cands(table, cue, key, sig, bpm, allowed, lv_max=None):
    """小節の鍵 key の行のうち、近さ（_near）と使ってよい型（allowed）の両方に合う物 → (同じ鍵の中の行の番号, 近さ, 型の鍵, 数, 強さの形, 珍しさ,
    配置の段)。行の番号は表の行の順（くじ _tie の場所）。索引で引く表は近さを先に見て合う行だけ型を作る（2 つの絞り込みの順は答えに効かない）。
    lv_max＝配置の段がこれより上の行は入れない（None・段の無い行は絞らない・行の番号は絞る前の番号のまま）"""
    lz = table.get('lazy')
    if lz is not None:
        for k, (sg, pb, a, b, cnt, acs, lv, pn) in enumerate(lz.rows(cue, key)):
            if lv_max is not None and lv is not None and lv > lv_max:
                continue
            d = _near(cue, sig, bpm, sg, pb)
            if d is None:
                continue
            tk = lz.theme_of(a, b)
            if tk in allowed:
                yield k, d, tk, cnt, (tuple(json.loads(acs)) if acs else None), pn, lv
        return
    ix = table.get('idx', {}).get(cue, {}) if cue != 'v' else table['index']
    for k, (sg, pb, tk, cnt, ac, lv, pn) in enumerate(ix.get(key, ())):
        if tk not in allowed or (lv_max is not None and lv is not None and lv > lv_max):
            continue
        d = _near(cue, sig, bpm, sg, pb)
        if d is not None:
            yield k, d, tk, cnt, ac, pn, lv


def box(sig, bpm, table, allowed, cue='v', acc=None, tie=None, lv_max=None, pn_pow=0.0, wfn=None, lvs=None):
    """作る曲の小節の手がかりの形 sig（cue＝'v' 歌・'o' その他の楽器＝box_sigs の形・'d' ドラム＝(リズム, 種類の並び)）・BPM・場所の表・
    使ってよい型 {Theme.key(): Theme}・強さの形 acc → 近い順の [(近さ, Theme)]（違う型・BOX_N 個まで）。並べ替え: 近さ → 強さの形の近さ
    （BOX_ACCENT・acc がある時）→ 近さが同じ物どうしは種と場所 tie から決まる重み付きのくじ（BOX_TIE_MIX・前は表の行の順＝置き方の字の順で
    字の先の置き方ばかりが入った）。lv_max＝配置の段がこれ以下の行だけ（振りにくさの段・None は絞らない）・pn_pow＝くじの重みに
    2 ** (pn_pow × 珍しさ)・wfn＝型 → くじの重みの倍率（入りやすさ）。lvs＝{Theme.key(): 箱に入れた行の配置の段} を書く先（派生が基準の
    型の段を読む・2026-11-28・答えは変えない）"""
    got = []
    mix = BOX_TIE_MIX and tie is not None
    for k, d, tk, cnt, ac, pn, lv in _cands(table, cue, (sig[0], sig[1] if cue == 'd' else sig[1][0]), sig, bpm, allowed, lv_max):
        da = sum(abs(x - y) for x, y in zip(acc, ac)) if BOX_ACCENT and acc and ac else 0
        w = 2.0 ** (pn_pow * pn) if pn_pow and pn is not None else 1.0
        if wfn is not None:
            w *= wfn(allowed[tk])
        got.append((d, da, _tie(tie, tk, k, cnt, w) if mix else k, tk, lv))
    got.sort(key=lambda x: x[:3])
    out, seen = [], set()
    for d, _, _, tk, lv in got:
        if tk in seen:
            continue
        seen.add(tk)
        out.append((d, allowed[tk]))
        if lvs is not None:
            lvs[tk] = lv
        if len(out) >= BOX_N:
            break
    return out


def _key_of(b, mu, i):
    """小節 i（まとまり b）の同じ音楽の鍵 (記号, くり返しの記号か、まとまりの中の位置)＝同じ鍵の小節は同じ型（apply）"""
    lab = mu['lab']['mel'][i] if b.vocal and mu['lab']['mel'][i] >= 0 else mu['lab']['acc'][i]
    return b.base, ('L', int(lab)) if lab >= 0 else ('P', i - b.i0)


def draw_bars(blocks, mu, avoid=()):
    """同じ音楽の鍵 → 箱を引く小節 (拍の始まり, 終わり): 鍵の小節のうち利用者の打点の指示の区間（avoid＝[(拍, 拍)]）にかからない最初の
    小節（全部にかかれば最初の小節＝前と同じ）。前はいつも鍵の最初の小節で、そこに指示を付けると離れた同じ鍵の小節の型まで引き直した（2026-11-28）。
    振りにくさの段で絞る時も、引く小節は段によらずここで決める（段ごとに引く小節を選ぶと、区間の振りにくさの差を付けた小節が鍵の最初の小節の時に
    外の同じ音楽の小節の引く小節が 2 回目へ動き、外の型まで引き直す）"""
    bars = mu.get('bars') or []
    hit = lambda b0, b1: any(r0 < b1 - 1e-6 and r1 > b0 + 1e-6 for r0, r1 in avoid)
    first, free = {}, {}
    for b in blocks:
        for i in range(b.i0, min(b.i1, len(bars))):
            k = _key_of(b, mu, i)
            e = (bars[i], bars[i + 1] if i + 1 < len(bars) else bars[i] + BAR)
            first.setdefault(k, e)
            if k not in free and not hit(*e):
                free[k] = e
    return {k: free.get(k, e) for k, e in first.items()}


def _bar_level(tough, tough0, hits):
    """打点の段 {拍(4 桁): 段}・打点の無い小節の段 tough0 → 小節 (拍, 拍) → 段（小節の打点の段の一番下＝易しい方）"""
    import bisect
    hs = sorted((round(h.beat, 4), tough.get(round(h.beat, 4), tough0)) for h in hits)
    xs = [b for b, _ in hs]

    def lev(b0, b1):
        i, j = bisect.bisect_left(xs, b0 - 1e-6), bisect.bisect_left(xs, b1 - 1e-6)
        return min((v for _, v in hs[i:j]), default=tough0)
    return lev


def apply(bgd, blocks, mu, vocal, hits, lib, level, seed, path, step=0, bpm=None, other=None, ons=None, avoid=(),
          tough=None, tough0=0, prefer=None, lift=0, tempo=None):
    """小節ごとのテーマ（form.mix_guides の bgd）の歌のある小節を、その小節のメロディの箱から種のくじで 1 つ選んだ型に置き換える。
    → (新しい bgd, 報告の元 {…}, {小節の番号: Theme}（lottery.bar_themes の over）, {Theme.key(): 珍しさの名前})。
    level＝選んだ珍しさの段（library_db.RARITY の番号）・lift＝盛り上がりの珍しさの段のずらし（lottery.depth・手本の全部の所の表では使わない）・
    vocal＝onsets.json の vocal（意思入れで変わらない）・hits＝打点（意思入れの後）・bpm＝作る曲の BPM（テンポの比を見る・None は見ない・
    tempo＝nlmf.TempoMap があれば箱を引く小節のテンポ）・other＝その他の楽器の高さの流れ（other_notes）・ons＝打点の候補（onsets.json の onsets＝ドラムの種類と強さ）。手がかりは CUES の順（表に有る物だけ）。
    step＝くじのずらし（0＝既定・別の案 k は k＝同じ箱から案ごとに別の型）・avoid＝利用者の打点の指示の区間（箱を引く小節を選ぶ＝draw_bars）。
    tough＝打点の振りにくさの段 {拍(4 桁): 段}（曲の段＋区間の差・__main__._hit_tough）・tough0＝打点の無い小節の段: 表に配置の段があれば、
    小節の段（打点の段の一番下）以下の配置だけを箱に入れ、箱が MIN_BOX より小さければ段を 1 つずつ上げて探す（None＝絞らない＝前と同じ）。
    段で絞る時は同じ音楽の鍵を (鍵, 段) にする（区間の振りにくさの差の小節は同じ引く小節の手がかりで別の絞り込み・同じ段の小節は今まで通り 1 回）。
    報告の元の bar＝{小節: {cue, shift, inter, skip, lv, got}}（箱の型にした小節ごと・__main__ が実際に置いた小節で数え直す＝recount）。
    prefer＝{小節: Theme}（展開の派生が基準の小節の型を受け継がない小節・2026-11-28）: 箱の中から、くじの代わりにその型に一番近い型（_prefer）"""
    from . import form, library_db, lottery, theme
    table = load(path)
    filt = tough is not None and bool(table.get('lv'))   # 振りにくさの段で絞る（表に配置の段がある時だけ）
    lev = _bar_level(tough, tough0, hits) if filt else None
    cands, rar = lottery.candidates(lib)
    chars = form.character(blocks)
    top = {}
    for b in blocks:
        c = chars[b.base]
        top[c] = max(top.get(c, 0), b.level)
    bars = mu.get('bars') or []
    out = dict(bgd)
    over, over_rar, picks = {}, {}, {}
    on = Onsets(ons) if ons is not None else None
    cues = [c for c in CUES if c == 'v' or table.get('idx', {}).get(c)]
    rep = {'bars': 0, 'vocal_bars': 0, 'used': 0, 'draws': 0, 'few_notes': 0, 'few_box': 0, 'sizes': [], 'near': [], 'rows': [],
           'by_cue': {}, 'inter_bars': 0, 'inter_used': 0, 'cues': cues, 'bar': {},
           'places': table['places'], 'songs': table['n_songs'], 'full': bool(table.get('full')),
           'tough': 'on' if filt else ('no_lv' if tough is not None else None)}
    at = draw_bars(blocks, mu, avoid)
    for b in blocks:
        d = lottery.depth(level, top.get(chars[b.base]), lift)
        # 手本の全部の所の表は、その場所の置き方から作ったテーマ＝珍しさの段は使わない（型のデータベースの型の一覧の外）
        allowed = table['themes'] if table.get('full') else {th.key(): th for th in cands if rar[th.key()] <= d}
        for i in range(b.i0, b.i1):
            if i >= len(bars):
                continue
            rep['bars'] += 1
            key = _key_of(b, mu, i)
            tag = key[1]
            b0 = bars[i]
            b1 = bars[i + 1] if i + 1 < len(bars) else b0 + BAR
            ns = bar_notes(vocal, b0, b1)
            want = lev(b0, b1) if filt else None   # この小節の振りにくさの段（段で絞る時）
            d0, d1 = at[key]   # 箱を引く小節（指示が無ければ鍵の最初の小節＝前と同じ・段によらない）
            bpm_d = bpm if tempo is None or bpm is None else tempo.bpm_at(d0)
            if filt:   # 段で絞る時は鍵ごと・段ごとに引く（同じ引く小節の手がかりで、段の違う小節は別の絞り込み）
                key = (key, want)
            dns = ns if (d0, d1) == (b0, b1) else bar_notes(vocal, d0, d1)
            # 箱を探す段: 小節の段から 1 つずつ上げる（LV_TOP＝絞らないのと同じ）・絞らない時は 1 回だけ（None）
            steps = list(range(max(-2, min(LV_TOP, want)), LV_TOP + 1)) if filt else [None]
            ppow = BOX_PN_POW.get(want, 0.0) if filt else 0.0
            ewf = entry_w if BOX_ENTRY_K != 1.0 else None   # 入りやすい型を先に（小節のつなぎ目）
            if len(ns) >= MIN_NOTES:
                rep['vocal_bars'] += 1
            if not b.vocal:
                rep['inter_bars'] += 1
            if key not in picks and (len(cues) > 1 or on is not None):   # 歌の次の手がかり（CUES の順・小節の頭から 1 打点ずらしまで）
                cs = bar_cues(vocal, other, on, hits, d0, d1, list(range(BOX_SHIFT + 1)))
                done = None
                any_sig = False
                lvd = {}   # 箱に入れた型の配置の段（選んだ型の段を報告の元に・派生が読む）
                for lv_max in steps:   # 段で絞る時は、同じ段で手がかり・ずらしを全部見てから段を上げる
                    for cue in cues:
                        for k_, c in cs:
                            if c.get(cue) is None:
                                continue
                            any_sig = True
                            lvd = {}
                            bx = box(c[cue], bpm_d, table, allowed, cue, c.get('acc'), tie=(seed, 'melody-box', b.base, tag, cue, k_, step),
                                     lv_max=lv_max, pn_pow=ppow, wfn=ewf, lvs=lvd)
                            if len(bx) >= MIN_BOX:
                                done = (cue, k_, bx, lv_max)
                                break
                        if done:
                            break
                    if done:
                        break
                if done is None:
                    picks[key] = ('few_box' if any_sig else 'few_notes', None)
                else:
                    cue, shift, bx, got = done
                    j = _prefer(bx, lottery.draw(seed, 'melody', b.base, tag, step).randrange(len(bx)), prefer, i)
                    picks[key] = ('ok', bx[j][1], shift, cue, got, lvd.get(bx[j][1].key()))
                    rep['shifted'] = rep.get('shifted', 0) + (1 if shift else 0)
                    rep['draws'] += 1
                    rep['sizes'].append(len(bx))
                    rep.setdefault('box_keys', set()).update(th.key() for _, th in bx)
                    rep['near'].append(bx[0][0])
                    if len(rep['rows']) < 12:
                        rep['rows'].append((d0, b.base, len(bx), bx[0][0], bx[j][0], bx[j][1]))
            if key not in picks:   # 同じ音楽の小節は引く小節のメロディで 1 回だけ引く
                if len(dns) < MIN_NOTES:
                    picks[key] = ('few_notes', None)
                else:
                    if BOX_ALL_POS:
                        sgs = [(0, s) for s in box_sigs(vocal, hits, d0, d1)]
                    else:
                        sgs = box_sigs(vocal, hits, d0, d1, starts=range(BOX_SHIFT + 1))
                    sg = sgs[0][1] if sgs else None
                    bx, shift, got = [], 0, None
                    lvd = {}
                    for lv_max in steps:
                        for k_, s in sgs:   # 頭から: 頭の 4 打点で箱ができなければ 1 つずらす（ずらした所の頭の打点は型の外）
                            lvd = {}
                            bx = _merge([box(s, bpm_d, table, allowed, tie=(seed, 'melody-box', b.base, tag, 'v', k_, step), lv_max=lv_max, pn_pow=ppow,
                                             wfn=ewf, lvs=lvd)])
                            shift, got = k_, lv_max
                            if len(bx) >= MIN_BOX or BOX_ALL_POS:
                                break
                        if BOX_ALL_POS:
                            bx, shift = _merge([box(s, bpm_d, table, allowed, lv_max=lv_max) for _, s in sgs]), 0
                        if len(bx) >= MIN_BOX:
                            break
                    if sg is None:   # 高さの分かる打点が少ない
                        picks[key] = ('few_notes', None)
                    elif len(bx) < MIN_BOX:
                        picks[key] = ('few_box', None)
                    else:
                        j = _prefer(bx, lottery.draw(seed, 'melody', b.base, tag, step).randrange(len(bx)), prefer, i)
                        picks[key] = ('ok', bx[j][1], shift, 'v', got, lvd.get(bx[j][1].key()))
                        rep['shifted'] = rep.get('shifted', 0) + (1 if shift else 0)
                        rep['draws'] += 1
                        rep['sizes'].append(len(bx))
                        rep.setdefault('box_keys', set()).update(th.key() for _, th in bx)
                        rep['near'].append(bx[0][0])
                        if len(rep['rows']) < 12:
                            rep['rows'].append((d0, b.base, len(bx), bx[0][0], bx[j][0], bx[j][1]))
            why, th = picks[key][:2]
            skip = set()
            if why == 'ok' and picks[key][2]:   # ずらした小節: 頭の打点（ずらした数だけ）は型の外＝流れの計算に任せる（__main__ が狙いを外す）
                hb = sorted(h.beat for h in hits if b0 - 1e-6 <= h.beat < b1 - 1e-6)
                skip = {round(x, 4) for x in hb[:picks[key][2]]}
                rep.setdefault('skip', set()).update(skip)
                rep['shift_bars'] = rep.get('shift_bars', 0) + 1
            if why != 'ok':
                rep[why] += 1
                continue
            cue = picks[key][3] if len(picks[key]) > 3 else 'v'
            rep['by_cue'][cue] = rep['by_cue'].get(cue, 0) + 1
            if not b.vocal:
                rep['inter_used'] += 1
            tfn = 'calm' if b.tension < form.QUIET else 'swap' if b.group.endswith("'") and th.a != th.b else 'base'
            a, bb = theme.transform(th, tfn, ease=BOX_EASE)   # 箱の型を軽くするか（--box-follow の試しは軽くしない）
            out[i] = (form.BAR_GID + i, {0: theme.mirror(bb), 1: a}, tfn)
            over[i] = th
            over_rar[th.key()] = '手本の置き方' if table.get('full') else library_db.RARITY[rar[th.key()]]
            rep['used'] += 1
            rep['bar'][i] = {'cue': cue, 'shift': picks[key][2], 'inter': not b.vocal, 'skip': skip, 'lv': want,
                             'got': picks[key][4] if len(picks[key]) > 4 else None,
                             'tlv': picks[key][5] if len(picks[key]) > 5 else None}   # 選んだ型の行の配置の段（派生が読む）
    return out, rep, over, over_rar


def _prefer(bx, j, prefer, i):
    """箱 bx（[(近さ, Theme)]）の中で、小節 i の近づけたい型（prefer[i]）に一番近い型の番号（theme._similar・同じなら くじの j・前の番号）。
    prefer が無い・その小節に無ければ j のまま"""
    pt = (prefer or {}).get(i)
    if pt is None:
        return j
    from . import theme
    return max(range(len(bx)), key=lambda t: (theme._similar(bx[t][1], pt), t == j, -t))


def recount(rep, placed):
    """報告の元を、実際に箱の型で置いた小節（placed＝{小節: apply の報告の元の bar の項目}・__main__ が流れの計算の打点から決める）で
    数え直す（2026-11-28・前は後から型の幅・同じ振りの写す側・前の別の案で替えた小節も数えた）。引いた回数・箱の大きさ・近さはそのまま"""
    rep['picked'] = rep['used']   # 箱の型にした小節（後から替えた物も）
    rep['used'] = len(placed)
    rep['by_cue'], rep['inter_used'], rep['shift_bars'] = {}, 0, 0
    rep['lv_bars'], rep['lv_up'] = {}, 0   # 振りにくさの段で絞った小節（段ごと）・段を上げて探した小節
    for x in placed.values():
        rep['by_cue'][x['cue']] = rep['by_cue'].get(x['cue'], 0) + 1
        rep['inter_used'] += 1 if x['inter'] else 0
        rep['shift_bars'] += 1 if x['shift'] else 0
        if x.get('lv') is not None:
            rep['lv_bars'][x['lv']] = rep['lv_bars'].get(x['lv'], 0) + 1
            rep['lv_up'] += 1 if (x.get('got') is not None and x['got'] > x['lv']) else 0
    return rep


# ---- 打点の高さ（手本の箱の形 box_sigs と手本の全部の所の表 tools/library_build/melody_full.py が使う） ----
# 同じ曲の中のメロディの組（出どころ B・compose --melody-self・self_sig・self_near・apply_self）は 2026-11-28 に除いた（効きが見えなかった・
# docs/方針.md 6.44・docs/除いた物.md）。下の SELF_* の名前は表の見出しの定数（full_consts）にも入っている＝名前を変えない
SELF_MIN = 3       # 高さの分かる打点の下限（高さの差が 2 つ以上）
SELF_Q = 12        # 打点の間をそろえる目盛り（1 拍を 12＝1/4 拍と 3 連符）
SELF_SNAP = 0.125   # 打点の高さ＝始まりがこの拍以内の歌の音符（無ければその時に鳴っている音符）


def hit_pitch(ns, x):
    """小節の歌の音符 [(頭からの拍, 高さ, 長さ, 強さ)] → 打点（頭からの拍 x）の高さ（始まりが SELF_SNAP 以内の音符・無ければ鳴っている音符・無ければ None）"""
    best = None
    for nx, m, ln, _ in ns:
        dd = abs(nx - x)
        if dd <= SELF_SNAP + 1e-9 and (best is None or dd < best[0]):
            best = (dd, m)
    if best:
        return best[1]
    on = [m for nx, m, ln, _ in ns if nx <= x + 1e-9 < nx + max(ln, 0.25)]
    return on[-1] if on else None


def _tough_text(rep):
    """報告の行の振りにくさの段で絞った所（作る側は読まない）"""
    if rep.get('tough') == 'no_lv':
        return '・**振りにくさの段で絞っていない**（表に配置の段の列が無い・段の決め方の版が違う＝表を作り直すと絞れる）'
    if rep.get('tough') != 'on':
        return ''
    lb = rep.get('lv_bars') or {}
    sg = lambda k: f'{k:+d}' if k else '0'
    return ('・振りにくさの段で絞った（配置の段が小節の段以下の行だけ・箱の型で置いた小節の段 '
            + ('・'.join(f'{sg(k)} {lb[k]}' for k in sorted(lb)) or '無し')
            + f'・箱が {MIN_BOX} より小さく段を上げて探した小節 {rep.get("lv_up", 0)}'
            + (f'・珍しさの重み {BOX_PN_POW}' if BOX_PN_POW else '') + '）')


def follow_line(targets, notes, bars):
    """報告の行（作る側は読まない）: 箱の型を割り当てて置いた小節（targets＝{小節: {0: 左手の型, 1: 右手の型}}・画面の座標の (x, y, d)）で、
    置いた振り（同じ手の 1/8 拍以内の続きは頭だけ）が型どおりの割合。小節の頭から型の頭に合わせた数と、型の回し方を一番合うように合わせた数
    （流れの計算は振りの向きの側をそろえるために型を回して入る）・その手の振りが全部型どおりの小節の割合。無ければ None"""
    from . import stats
    tup = [(n['beat'], n['c'], n['x'], n['y'], n['d']) for n in notes if n.get('c') in (0, 1)]
    sw = {c: stats.beat_swings(tup, c) for c in (0, 1)}
    edges = list(bars) + ([bars[-1] + BAR] if bars else [])
    n = head = rot = full = units = 0
    for i, cy in targets.items():
        if i + 1 >= len(edges):
            continue
        b0, b1 = edges[i], edges[i + 1]
        for c in (0, 1):
            cyc = [tuple(x) for x in cy.get(c) or []]
            seq = [tuple(s[1:4]) for s in sw[c] if b0 - 1e-6 <= s[0] < b1 - 1e-6]
            if not cyc or not seq:
                continue
            P = len(cyc)
            h = sum(seq[k] == cyc[k % P] for k in range(len(seq)))
            r = max(sum(seq[k] == cyc[(k + j) % P] for k in range(len(seq))) for j in range(P))
            n += len(seq); head += h; rot += r; units += 1; full += r == len(seq)
    if not n:
        return None
    return (f'- 箱の型どおりに置いた振り: 箱の型を割り当てて置いた小節 {len(targets)} の振り {n} のうち、型どおり {rot * 100 / n:.0f}%'
            f'（型の回し方を一番合うように合わせて・小節の頭から型の頭に合わせると {head * 100 / n:.0f}%）・その手の振りが全部型どおりの小節 '
            f'{full * 100 / max(1, units):.0f}%（左右の手ごと {units}）')


def report_lines(rep, path, sec=None):
    """報告の行（作る側は読まない＝形を変えてよい）"""
    from . import lottery
    sz = sorted(rep['sizes'])
    med = sz[len(sz) // 2] if sz else 0
    nr = sorted(rep['near'])
    lines = [f'- メロディの箱（試し・--melody-box {Path(path).name}・場所 {rep["places"]}・曲 {rep["songs"]}）: 小節 {rep["bars"]}'
             f'（歌の音符が {MIN_NOTES} 以上 {rep["vocal_bars"]}）のうち '
             f'箱の型を割り当てた小節 {rep["used"]}（{rep["used"] * 100 / max(1, rep["bars"]):.0f}%＝置いた振りが型どおりかは「箱の型どおりに置いた振り」の行・記号ごとに引いた {rep["draws"]} 回'
             + (f'・箱の型を選んだ {rep["picked"]} のうち型の幅・同じ振りの写す側・休みなどで替わった {rep["picked"] - rep["used"]}'
                if rep.get('picked', rep['used']) > rep['used'] else '') + '）・'
             f'今の小節のテーマのまま {rep["few_notes"] + rep["few_box"]}（歌の高さの分かる打点が少ない {rep["few_notes"]}・'
             f'近い場所の型が {MIN_BOX} より少ない {rep["few_box"]}）・箱の大きさの中央値 {med}（{BOX_N} まで）・一番近い場所の近さの中央値 '
             f'{nr[len(nr) // 2] if nr else 0:.2f} 半音（{BOX_TOL:g} まで）'
             + f'・1 打点ずらして決めた小節 {rep.get("shift_bars", 0)}（頭の打点は型の外）'
             + ('・手本の全部の所の置き方（型のデータベースの外・珍しさの段は使わない）' if rep.get('full') else '')
             + '・決めた手がかり ' + ('・'.join(f'{CUE_TEXT[c]} {rep["by_cue"].get(c, 0)}' for c in rep.get('cues', ['v'])))
             + f'・歌の無いまとまりの小節 {rep.get("inter_used", 0)} / {rep.get("inter_bars", 0)}' + ('・強さの形で並べ替え' if BOX_ACCENT else '')
             + f'・箱に入った置き方の種類 {len(rep.get("box_keys") or ())}' + ('・近さが同じ物は種と場所のくじ' if BOX_TIE_MIX else '')
             + _tough_text(rep)]
    lines += [f'- **メロディの箱の表の知らせ**（{Path(path).name}）: {x}' for x in table_notes(path)]
    if rep['rows']:
        lines.append('- メロディの箱で選んだ型（最初の 12・拍・記号・箱の大きさ・一番近い／選んだ場所の近さ・右手の型）: ' + '・'.join(
            f'拍 {b0:g}' + (f'（{lottery._mmss(sec(b0))}）' if sec else '') + f' {base} {n} {d0:.2f}/{d1:.2f} {lottery._cyc(th.a)}'
            for b0, base, n, d0, d1, th in rep['rows']))
    return lines
