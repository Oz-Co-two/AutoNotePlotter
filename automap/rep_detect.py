# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""すぐ後ろのくり返しを音楽から見つける（くり返しのセット・compose --rep-sets・docs/方針.md 6.50・2026-11-29〜30 の試し 5〜14 で決めた形）。
→ [(拍の始まり, 単位の長さ（拍）, 回数, 一致, 手がかり)]。使うのは __main__ の _sets_before（くり返しのセットの段）だけ。

作り:
1. 1/4 拍の升ごとの特徴を分けた音から作る: ドラムの帯ごとの立ち上がりの強さ（キック 30〜150Hz・スネア 180〜2500Hz・ハイハット 6〜11kHz）・
   その他の楽器とベースの立ち上がりとクロマ（音名＝オクターブの取り違えに強い・曲全体の平均の形を引く＝music と同じ）・歌の音符
   （onsets の vocal＝立ち上がりと音名。高さは音名だけ使う＝YIN のオクターブの取り違えが効かない）。分けた音のフォルダの
   rep_features.npz に控える（鍵＝FEAT_VER・BPM・無音追加・分けた音の更新時刻と大きさ・歌の音符の指紋＝feat_key）。
2. ずらしての自己の似方: 升 i と i+l（l＝2〜16 拍・1 拍刻みと 32 拍・±1 升のずれを許す）の似方を流れごとに足し込み（前から数えた和）、
   区間 [s, s+l) と [s+l, s+2l) の似方を流れごとに出す（クロマは cos を両方鳴っている升の重みで・片方だけ鳴る升は外れに数える／
   立ち上がりは ±1 升を許した重なり）。伴奏の和音（その他・ベース）は流れの信頼（曲の中でどれだけはっきりくり返せるか）で重みを変える。
3. 旋律（歌・その他・ベース）の似方が要（ドラムだけのくり返しは曲のどこにでもある＝取らない）。歌が両方にある時は歌の似方が届かなければ
   取らない（伴奏が 1 小節でくり返していても歌が A B なら 1 小節ではない）。打点の並び（実際に打つ片手・両手）がはっきりくり返し、
   ドラムも合い旋律が食い違わない所も取る（打点の道）。歌が無い所は伴奏の立ち上がりの並びとドラムのくり返しでも取る（伴奏のリズムの道）。
4. 単位は基本の周期: その所で合う長さのうち一番短い物（その倍の長さの一致がはっきり上なら倍＝A A' の形）。2・4・8・16・32 拍以外
   （3・6 拍など）と小節の頭からずれた始まりは、一致のしきいを上げ・3 回以上か一致がとても高い時だけ。
5. 途切れ（music の breaks）・区間の境目（bounds）をまたがない（区間の境目が単位の境目に乗る時・4 小節以上の単位で隣の単位の同じ所にも
   区間の境目がある時は通す）・歌の伸ばしの途中から始めない。重ならないように一致の高い順に選び、重なる物は重ならない回だけに縮める。
6. 選んだ続きは、ベースが隣の単位とも続きの最初の単位とも同じ間は後ろへ延ばす（64 拍まで）。
7. 「後の候補」（今までの決まりで選んだ物の後・空いた所だけに足す＝前の検出は消さない）: 歌がはっきり合う所（伴奏の和音が違っても）・
   8 小節の単位・区間の境目をまたいでも一致がはっきり高い組・歌の伸ばしの途中でも区間の頭の所。一致がはっきり高い長い歌の続きは、中に
   すっぽり入る短い検出（1 小節以下）を取りのけて置く。
8. 切った続き: 4・8 小節の単位で 2 回目の頭から「単位−cut」拍が前の単位の同じ所と合う時は、2 回目の終わりの cut 拍を除いた続きにする
   （くり返しの 2 回目の終わりだけアレンジが違う所＝cut は LAST_CUT・cut_beats）。中に入る短い検出（1 小節以下）は取りのけて置く。

決めた数の根拠（人の譜面の 21 曲で、その所で人のリズムもくり返す割合・偶然との比べ）は docs/方針.md 6.50。
行列の掛け算（BLAS）は使わない（升ごとの掛け算と足し算だけ＝PC のコアの数で答えが変わらない・music._gram と同じ訳）。
**特徴の作り方を変えたら FEAT_VER を上げる**（控えを使い続けない）。"""
import hashlib
import json
from bisect import bisect_left
from pathlib import Path

import numpy as np

G = 4                          # 1 拍の升の数
LAGS = list(range(2, 17))      # 単位の長さ（拍）
W_L = 32                       # 8 小節の単位（後の候補だけ・全体は 64 拍まで）
UNITS = LAGS + [W_L]           # 探す単位の長さ
STD = {2, 4, 8, 16, W_L}       # 小節に乗る長さ
W_MEL = {'vc': 3.0, 'vo': 2.0, 'oc': 1.5, 'oo': 1.0, 'bc': 1.0, 'bo': 0.5}
W_DRUM = {'dk': 1.0, 'ds': 1.0, 'dh': 0.5}
MEL_MIN_W = 2.0                # 旋律の流れの重みの合計の下限（鳴っている流れだけ）
# 長さごとの合わせた一致の下限（人の譜面の 21 曲で、その所で人のリズムもくり返す割合が偶然〔2 拍 27%・1 小節 28%・2 小節 35%・4 小節 17%〕の
# 2 倍ほどになる所: 1 小節 0.65 で 46〜62%・2 小節 0.68 で 46〜72%・4 小節 0.70 で 63%。2 拍は 0.80 でも 41%＝はっきりした所だけ。8 小節は 4 小節と同じ）
THR_L = {2: 0.80, 4: 0.65, 8: 0.68, 12: 0.72, 16: 0.70, W_L: 0.70}
THR_ODD = 0.78                 # 3・5・6・7 拍など小節に乗らない長さ
MEL_GAP = 0.04                 # 旋律の一致の下限＝合わせた一致の下限 − これ
VOC_VETO = 0.55                # 歌が両方にある時の歌の一致の下限
DRUM_THR = 0.45                # ドラムがある時のドラムの一致の下限
EXTRA_OFF = 0.08               # 小節の頭からずれた始まりの上乗せ
DOUBLE_K = 0.06                # 倍の長さを選ぶ一致の差
HIT_THR = 0.92                 # 打点の道: 打点の並び（片手か両手か）の一致の下限（2 拍は +0.05）
HIT_DRUM = 0.70                # その時のドラムの一致の下限
HIT_MEL_GAP = 0.06             # その時の旋律の一致の下限＝その長さのしきい − これ（食い違わない）
REL_LO, REL_HI, REL_MIN = 0.45, 0.80, 0.3   # 流れの信頼 → 重みの倍（REL_LO 以下で REL_MIN・REL_HI 以上で 1）
REL_Q = 80                     # 信頼＝その流れの一番高い似方の 80 番目の値（中央値だとくり返さない所の多い歌が下がった）
REL_STREAMS = ('oc', 'bc')     # 信頼で重みを変える流れ＝伴奏の和音だけ（歪んだギター・揺れるベース。全部の流れだと当たりが 65 → 60%）
MAX_SPAN = 32                  # くり返しの全体の長さの上限（拍・後の候補は 2 単位まで＝8 小節の単位なら 64 拍）
EPS = 1e-6
EDGE = 0.5                     # 区間の境目が単位の境目・小節の線に乗るとみる幅（拍）
# 後の候補（今までの決まりで選んだ後の空いた所だけ・前の検出は消さない）
V_THR = 0.70                   # 歌の道: 歌の一致の下限（手本に無い 21 曲の最初の組で人のリズムもくり返す割合が 1 小節 57%・2 小節 68%＝偶然の 2 倍）
V_DRUM = 0.60                  # その時のドラムの一致の下限（ドラムが無ければ見ない）
V_LMIN = 4                     # 2 拍の単位には使わない（手本に無い 21 曲で 36〜40%＝偶然 30% とほぼ同じ）
P_LMIN = 16                    # 隣の単位の同じ所にも区間の境目があれば通す単位の長さの下限（区間の並びも単位ごとにくり返す）
X_MARGIN = 0.05                # 区間の境目をまたぐ組は一致が長さのしきい＋これ以上（手本に無い 21 曲の組で 71〜79%・偶然 14〜34%）
X_MARGIN16 = 0.0               # 4 小節以上の単位の上乗せ（0〜.05 でも 59〜70%＝今取れる 4 小節の組 60〜62% と同じ）
X_LMIN = 8                     # 区間の境目をまたぐ組の単位の長さの下限
Z_LMIN = 16                    # 短い検出を取りのける長い続きの単位の長さの下限
Z_MARGIN = 0.15                # その時の平均の一致の上乗せ（4〜8 小節なら 0.85 以上）
Z_SMALL = 4                    # 取りのける短い検出の単位の長さの上限（拍）
Z_COVER = 0.5                  # 取りのける短い検出が長い続きを覆う割合の上限（それより多い＝短い周期が基本）
# 切った続き（2026-11-30・桃源郷 2:22〜 の 2 回目の終わりだけアレンジが違う所＝小節ごとの一致 0.88・0.82・0.73・0.39）
C_LS = {16, 32}                # 切った続きを探す単位の長さ
C_CUT = {8: [2], 16: [4], 32: [4, 8]}   # 単位ごとの切る長さ（短い方から・単位の 1/4 まで）
C_M = 0.05                     # 合う部分の一致の上乗せ（下限＋これ以上）
C_XM = 0.05                    # 合う部分が区間の境目をまたぐ時の上乗せ
C_US = 4                       # 取りのける短い検出の単位の長さの上限（拍）
C_UC = 0.5                     # 取りのける短い検出が続きを覆う割合の上限
C_UM = 0.05                    # 短い検出を取りのけて置く時の上乗せ
# 伴奏のリズムの道（歌の無い所・音の高さは見ない＝和音が変わる伴奏の型）
RIFF_TOL = 0.1                 # 拍（±1 升＝±1/4 拍の重なりだと密な伴奏はどこでも 1.0 になった）
RIFF_S = 0.25                  # 使う伴奏の立ち上がりの強さの下限
RIFF_MIN = 5                   # 1 小節あたりの立ち上がりの数の下限
RIFF_THR = 0.75                # 立ち上がりの並びの重なりの下限
RIFF_DRUM = 0.80               # その時のドラムの一致の下限
# 続きの延ばし（ベースの続き）: 選んだ続きの終わりから同じ単位で後ろへ、ベース（和音と立ち上がり）が隣の単位とも続きの最初の単位とも
# 同じ間は足す（歌が変わっても・単位の長さは旋律の証拠が決めた物＝伴奏だけで短い長さを選ぶ心配は無い）
E_LS = (4, 8, 16)              # 延ばす単位の長さ（2 拍は人のリズムと合わない＝続きの中でも 51%）
E_BASS = 0.70                  # 隣の単位とのベースの一致の下限
E_FAR = 0.70                   # 続きの最初の単位とのベースの一致の下限（少しずつ変わっていく物を続きとみない）
E_MAX = 64                     # 延ばした続きの全体の長さの上限（拍）
E_W = {'bc': 1.0, 'bo': 0.5}
FEAT_VER = 1                   # 特徴の控え（rep_features.npz）の版
FEAT_FILE = 'rep_features.npz'
LAST_CUT = []                  # 直前の detect の切った続き [{'s', 'L', 'n', 'cut', 'm', 'r_pre', 'src', 'path'＝'c'|'cu', 'nbad'}]
LAST_CUT_ABSORB = []           # 直前の detect で切った続きのために取りのけた短い検出 [((s, L, 2, cut), [検出])]
_REL = {}                      # 直前の detect の流れの信頼


# ---------- 特徴（升ごと） ----------

def _cells(nc, tm, lead):
    """升の頭の秒・升の長さの秒・打点の強さを見る幅（1/8 拍のコマの数）。長さと幅は、テンポの変わる曲（tm＝nlmf.TempoMap）だけ升ごとの配列"""
    from automap import audio
    b = np.arange(nc) / G
    bpm = tm.bpm_at(b)
    w = np.maximum(1, (60 / bpm / 8 * audio.FPS).astype(int)) if np.ndim(bpm) else max(1, int(60 / bpm / 8 * audio.FPS))
    return tm.sec(b) - lead, 60.0 / bpm / G, w


def _env_at(fl, tc, fps, w):
    from scipy.ndimage import maximum_filter1d
    idx = np.round(tc * fps).astype(int)
    ok = (idx >= 0) & (idx < len(fl))
    v = np.zeros(len(tc), np.float32)
    for q in np.unique(w):   # 一定の曲は 1 つ
        m = ok & (np.asarray(w) == q)
        v[m] = maximum_filter1d(fl, 2 * int(q) + 1)[idx[m]]
    return v


def _onset_env(v):
    """升の立ち上がりの強さ → 0〜1（下の 60% の値を床として引く＝いつも出ている小さな値でくり返しに見せない）"""
    v = np.asarray(v, np.float32)
    if not len(v) or v.max() <= 0:
        return np.zeros_like(v)
    fl = np.percentile(v, 60)
    v = np.maximum(v - fl, 0)
    top = np.percentile(v[v > 0], 95) if (v > 0).any() else 1
    return np.clip(v / (top + 1e-9), 0, 1).astype(np.float32)


def _chroma_cells(y, tc, cell_sec, lo=50, hi=2000):
    """（升, 12）の対数のクロマ（music._chroma_frames）を升の中で平均 → (X 正規化, 鳴っているか 0〜1)。前後の升でならさない
    （ならすと 21 曲の当たりが 65 → 60% に下がった）"""
    from automap import audio, music
    fr = music._chroma_frames(y, lo, hi)          # (コマ, 12) log
    fps = audio.SR / music.CH
    nc = len(tc)
    out = np.full((nc, 12), np.log(1e-6), np.float32)
    i0 = np.floor(tc * fps).astype(int)
    i1 = np.floor((tc + cell_sec) * fps).astype(int)
    for c in range(nc):
        a, b = i0[c], max(i0[c] + 1, i1[c])
        if a >= len(fr) or b <= 0:
            continue
        a = max(a, 0)
        out[c] = fr[a:min(b, len(fr))].mean(axis=0)
    e = np.log(np.exp(out).sum(axis=1) + 1e-9)    # 升の大きさ（対数）
    loud = np.percentile(e, 95)
    pres = np.clip((e - (loud - 9.0)) / 3.0, 0, 1).astype(np.float32)   # 一番大きい所から −9（約 −39dB）で 0・−6 で 1
    X = out - out[pres > 0.5].mean(axis=0, keepdims=True) if (pres > 0.5).any() else out.copy()
    X = X - X.mean(axis=1, keepdims=True)
    n = np.linalg.norm(X, axis=1, keepdims=True)
    X = np.where(n > 1e-6, X / np.maximum(n, 1e-9), 0).astype(np.float32)
    X[pres <= 0] = 0
    return X, pres


def _flux_cells(y, tc, w, lo, hi):
    from automap import audio
    mag = audio.stft_mag(y)
    fl = audio.band_flux(mag, lo, hi)
    fl = fl / (np.percentile(fl, 99) + 1e-9)
    return _onset_env(_env_at(fl, tc, audio.FPS, w))


def _vocal_rows(O):
    """特徴に使う歌の音符（強さ 0.15 以上で高さのある物）"""
    return [v for v in O.get('vocal', []) if float(v.get('s', 1)) >= 0.15 and v.get('midi')]


def feat_key(st, ons):
    """特徴の控えの鍵（版・BPM・無音追加・テンポの変わる曲だけ目盛り tp・分けた音の更新時刻と大きさ＝rhythm.stems_src・使う歌の音符の指紋）"""
    from automap import nlmf, rhythm
    key = ons['key']
    rows = [[v.get('raw', v['beat']), v.get('length'), v.get('midi'), v.get('s', 1), bool(v.get('weak'))] for v in _vocal_rows(ons['onsets'])]
    return nlmf.with_tp({'ver': FEAT_VER, 'bpm': float(key['bpm']), 'lead_ms': key.get('lead_ms', 0), 'src': rhythm.stems_src(st),
                         'vocal': hashlib.sha1(json.dumps(rows).encode('ascii')).hexdigest()[:16]}, nlmf.tempo_key(key['bpm'], key.get('tp')))


def _key_ok(old, now):
    """控えの鍵 old が今の鍵 now と同じか（分けた音は大きさが同じで時刻が rhythm.SRC_TOL_NS 以内＝写し・引っ越しでは作り直さない）"""
    from automap import rhythm
    if not isinstance(old, dict) or any(old.get(k) != now.get(k) for k in ('ver', 'bpm', 'lead_ms', 'vocal', 'tp')):
        return False
    a, b = old.get('src'), now['src']
    return (isinstance(a, dict) and set(a) == set(b)
            and all(a[k][1] == b[k][1] and abs(a[k][0] - b[k][0]) <= rhythm.SRC_TOL_NS for k in b))


def _load_feat(cp, key):
    """控え → 特徴（鍵が違う・読めない時は None＝作り直す）"""
    try:
        with np.load(cp, allow_pickle=False) as z:
            meta = json.loads(str(z['meta']))
            if not _key_ok(meta.get('key'), key):
                return None
            S = {nm: z['S_' + nm] for nm in meta['order']}
            P = {nm: z['P_' + nm] for nm in meta['porder']}
            vn = z['vnotes']
    except (OSError, ValueError, KeyError):
        return None
    vnotes = [(float(a), float(e), int(p), float(s)) for a, e, p, s in vn.tolist()]
    return {'bpm': meta['bpm'], 'lead': meta['lead'], 'nc': meta['nc'], 'S': S, 'P': P, 'K': dict(meta['K']), 'vnotes': vnotes}


def features(stems, ons=None):
    """分けた音のフォルダ → {bpm, lead, nc, S: {流れ: 配列}, K: {流れ: 'c'|'o'}, P: {流れ: 鳴っているか}, vnotes}。
    分けた音のフォルダの rep_features.npz に控える（鍵は feat_key・書くのは一時ファイルから置き換え＝audio.write_npz）"""
    from automap import audio, nlmf
    st = Path(stems)
    if ons is None:
        ons = json.loads((st / 'onsets.json').read_text(encoding='utf-8'))
    key = ons['key']
    bpm, lead = float(key['bpm']), key.get('lead_ms', 0) / 1000
    ck = feat_key(st, ons)
    cp = st / FEAT_FILE
    if cp.exists():
        f = _load_feat(cp, ck)
        if f is not None:
            return f
    O = ons['onsets']
    yd = audio.load_mono(st / 'drums.flac')
    dur = len(yd) / audio.SR
    tm = nlmf.tempo_key(bpm, key.get('tp'))   # テンポの変わる曲の目盛りは onsets.json の鍵から
    nb = int(tm.beat(dur + lead)) + 2
    nc = nb * G
    tc, cell_sec, w = _cells(nc, tm, lead)
    S, P, K = {}, {}, {}
    mag = audio.stft_mag(yd)
    for nm, lo, hi in (('dk', 30, 150), ('ds', 180, 2500), ('dh', 6000, 11000)):
        fl = audio.band_flux(mag, lo, hi)
        fl = fl / (np.percentile(fl, 99) + 1e-9)
        S[nm] = _onset_env(_env_at(fl, tc, audio.FPS, w))
        K[nm] = 'o'
    del mag, yd
    yo = audio.load_mono(st / 'other.flac')
    S['oc'], P['oc'] = _chroma_cells(yo, tc, cell_sec)
    K['oc'] = 'c'
    S['oo'] = _flux_cells(yo, tc, w, 150, 8000)
    K['oo'] = 'o'
    del yo
    yb = audio.load_mono(st / 'bass.flac')
    S['bc'], P['bc'] = _chroma_cells(yb, tc, cell_sec, 30, 400)
    K['bc'] = 'c'
    S['bo'] = _flux_cells(yb, tc, w, 30, 400)
    K['bo'] = 'o'
    del yb
    # 歌: 音符の音名（升を覆う長さ×強さ）・立ち上がり
    vc = np.zeros((nc, 12), np.float32)
    vo = np.zeros(nc, np.float32)
    vnotes = []
    for v in _vocal_rows(O):
        s = float(v.get('s', 1))
        a = float(v.get('raw', v['beat']))
        e = a + max(float(v.get('length') or 0), 0.25)
        vnotes.append((a, e, int(round(v['midi'])) % 12, s))
        c0 = int(round(a * G))
        if 0 <= c0 < nc:
            vo[c0] = max(vo[c0], s * (0.6 if v.get('weak') else 1.0))
        for c in range(max(0, int(np.floor(a * G))), min(nc, int(np.ceil(e * G)))):
            ov = min(e, (c + 1) / G) - max(a, c / G)
            if ov > 0:
                vc[c, vnotes[-1][2]] += ov * G * s
    from scipy.ndimage import uniform_filter1d
    vc = uniform_filter1d(vc, 3, axis=0)   # 前後 1 升でならす（歌の音符の区切りの揺れ）
    pv = np.clip(vc.sum(axis=1) * 1.5, 0, 1).astype(np.float32)
    n = np.linalg.norm(vc, axis=1, keepdims=True)
    S['vc'] = np.where(n > 1e-6, vc / np.maximum(n, 1e-9), 0).astype(np.float32)
    P['vc'] = pv
    K['vc'] = 'c'
    S['vo'] = vo
    K['vo'] = 'o'
    f = {'bpm': bpm, 'lead': lead, 'nc': nc, 'S': S, 'P': P, 'K': K, 'vnotes': vnotes}
    # 流れの並び（order）も控える＝読み直しても同じ並び（最初の流れを表の有無の見本に使う・_cut_try ほか）
    meta = {'key': ck, 'bpm': bpm, 'lead': lead, 'nc': nc, 'K': list(K.items()), 'order': list(S), 'porder': list(P)}
    audio.write_npz(cp, meta=np.array(json.dumps(meta)), vnotes=np.array(vnotes, np.float64).reshape(-1, 4),
                    **{'S_' + k: v for k, v in S.items()}, **{'P_' + k: v for k, v in P.items()})
    return f


# ---------- ずらしての似方 ----------

def _cum(x):
    return np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])


def lag_tables(f, lags=LAGS):
    """{(流れ, l拍): (分子の前からの和, 分母の前からの和, 鳴っている量 A の前からの和)}。似方＝窓の分子の和 ÷ 分母の和"""
    from scipy.ndimage import maximum_filter1d
    S, P, K, nc = f['S'], f['P'], f['K'], f['nc']
    T = {}
    for nm, x in S.items():
        for L in lags:
            l = L * G
            if l >= nc:
                continue
            if K[nm] == 'c':
                p = P[nm]
                best = np.zeros(nc - l, np.float32)
                for d in (-1, 0, 1):
                    j0 = l + d
                    ii = np.arange(max(0, -d), nc - l)
                    jj = ii + j0
                    ok = jj < nc
                    dot = np.zeros(nc - l, np.float32)
                    dot[ii[ok]] = (x[ii[ok]] * x[jj[ok]]).sum(axis=1)   # 升ごとの掛け算と足し算（BLAS を使わない）
                    best = np.maximum(best, dot)
                best = np.clip(best, 0, 1)
                pa, pb = p[:nc - l], p[l:]
                num = np.minimum(pa, pb) * best
                den = (pa + pb) / 2   # 片方だけ鳴る升は外れ（半分）＝音の長さの小さな違いで落とし過ぎない
                T[(nm, L)] = (_cum(num), _cum(den), _cum(np.minimum(pa, pb)))
            else:
                dil = maximum_filter1d(x, 3)
                a, b = x[:nc - l], x[l:]
                da, db = dil[:nc - l], dil[l:]
                num = np.minimum(a, db) + np.minimum(b, da)
                den = a + b
                T[(nm, L)] = (_cum(num), _cum(den), _cum(np.minimum(a, b) > 0.15))
    return T


def pair_sim(f, T, s, L):
    """[s, s+L) と [s+L, s+2L)（拍）→ {流れ: (似方, 鳴っている量, 分母の量)}"""
    c0, l = int(round(s * G)), L * G
    nc = f['nc']
    if c0 < 0 or c0 + 2 * l > nc:
        return None
    out = {}
    for nm in f['S']:
        t = T.get((nm, L))
        if t is None:
            continue
        num = t[0][c0 + l] - t[0][c0]
        den = t[1][c0 + l] - t[1][c0]
        both = t[2][c0 + l] - t[2][c0]
        out[nm] = (num / den if den > 1e-6 else None, both / l, den / l)
    return out


def pair_sim_far(f, T, s, L, n):
    """最初の単位 [s, s+L) と n 番目の単位の似方（ずらし n×L の表が無い時は None）"""
    Ln = L * n
    if (next(iter(f['S'])), Ln) not in T:
        return None
    c0, l = int(round(s * G)), L * G
    out = {}
    for nm in f['S']:
        t = T.get((nm, Ln))
        if t is None:
            continue
        num = t[0][c0 + l] - t[0][c0]
        den = t[1][c0 + l] - t[1][c0]
        both = t[2][c0 + l] - t[2][c0]
        out[nm] = (num / den if den > 1e-6 else None, both / l, den / l)
    return out


def score(ps, L):
    """流れごとの似方 → (合わせた一致, 旋律, 歌, ドラム, 手がかり, 打点の並び) か None（旋律が足りない）"""
    if ps is None:
        return None
    mel_w = mel_s = mel_w0 = 0.0
    best_src, best_w = None, 0
    rel = _REL.get('rel') or {}
    for nm, w0 in W_MEL.items():
        w = w0 * (rel.get(nm, 1.0) if nm in REL_STREAMS else 1.0)
        v = ps.get(nm)
        if v is None or v[0] is None:
            continue
        sim, both, act = v
        # 鳴っている: クロマ＝どちらかで鳴っている升が 1/4 以上（片方だけ鳴る升は外れに数える）・立ち上がり＝2 つの窓で強さの和が 3 以上
        ok = act >= 0.25 if nm[1] == 'c' else act * L * G >= 3.0
        if not ok:
            continue
        mel_w += w
        mel_w0 += w0
        mel_s += w * sim
        if w * sim > best_w:
            best_w, best_src = w * sim, nm
    if mel_w0 < MEL_MIN_W or mel_w <= 0:   # 鳴っている流れの量は信頼の倍の前の重みで見る
        return None
    M = mel_s / mel_w
    voc = None
    vc, vo = ps.get('vc'), ps.get('vo')
    if vc and vc[0] is not None and vc[2] >= 0.25:
        voc = (3 * vc[0] + 2 * ((vo[0] if vo and vo[0] is not None else 0.0))) / 5
    dw = ds = 0.0
    for nm, w in W_DRUM.items():
        v = ps.get(nm)
        if v is None or v[0] is None:
            continue
        if v[2] * L * G >= 2.0:
            dw += w
            ds += w * v[0]
    D = ds / dw if dw >= 1.0 else None
    tot = 0.75 * M + 0.25 * D if D is not None else M
    H = None
    hv, hdv = ps.get('hr'), ps.get('hd')
    if hv and hv[0] is not None and hv[2] * L * G >= 3.0:
        H = hv[0] if not (hdv and hdv[0] is not None and hdv[2] * L * G >= 1.5) else min(hv[0], hdv[0])
    return tot, M, voc, D, best_src, H


def riff_sim(f, s, L):
    """伴奏（その他の楽器）の立ち上がりの並び（onsets の other・拍のまま）: [s, s+L) と [s+L, s+2L) の ±RIFF_TOL 拍の重なり"""
    ol = f.get('olist')
    if ol is None:
        return None
    A = [x - s for x in ol[bisect_left(ol, s - EPS):bisect_left(ol, s + L - EPS)]]
    B = [x - s - L for x in ol[bisect_left(ol, s + L - EPS):bisect_left(ol, s + 2 * L - EPS)]]
    if len(A) < RIFF_MIN * L / 4 or len(B) < RIFF_MIN * L / 4:
        return None
    mA = sum(any(abs(a - b) <= RIFF_TOL for b in B) for a in A)
    mB = sum(any(abs(a - b) <= RIFF_TOL for a in A) for b in B)
    return (mA + mB) / (len(A) + len(B))


def riff_ok(ps, L, off, s=None, f=None):
    """伴奏のリズムの道: 歌が無い所で、伴奏の立ち上がりの並びとドラムがくり返す（音の高さは見ない＝和音が変わる伴奏の型）"""
    if ps is None or off or L not in (4, 8) or f is None:
        return False
    vc, vo = ps.get('vc'), ps.get('vo')
    if vc and vc[0] is not None and vc[2] >= 0.1:
        return False
    if vo and vo[2] * L * G >= 1.0:
        return False
    rs = riff_sim(f, s, L)
    if rs is None:
        return False
    dw = ds = 0.0
    for nm, w in W_DRUM.items():
        v = ps.get(nm)
        if v and v[0] is not None and v[2] * L * G >= 2.0:
            dw += w
            ds += w * v[0]
    if dw < 1.0 or ds / dw < RIFF_DRUM:
        return False
    return rs >= RIFF_THR


def _hit_path(sc, L, off):
    """打点の道: 打つリズム（片手・両手）がその長さでくり返し、ドラムも合い、旋律が食い違わない（歌があれば歌も）"""
    tot, M, voc, D, _, H = sc
    thr = THR_L.get(L, THR_ODD) + (EXTRA_OFF if off else 0)
    if L not in STD or off:
        return False
    if H < HIT_THR + (0.05 if L == 2 else 0):
        return False
    if D is None or D < HIT_DRUM:
        return False
    if voc is not None and voc < VOC_VETO:
        return False
    return M >= thr - HIT_MEL_GAP


def _voc_path(sc, L, off):
    """歌の道: 歌がはっきり合う（voc ≥ V_THR）・ドラムも合う（V_DRUM 以上か無い）・小節の頭から・4・8・16・32 拍 → 伴奏の和音が合わなくても取る
    （歌のくり返しに伴奏の和音の進みが重なる所＝同じ旋律を違う和音で歌う所）"""
    tot, M, voc, D, _, H = sc
    if off or L not in STD or L < V_LMIN:
        return False
    if voc is None or voc < V_THR:
        return False
    return D is None or D >= V_DRUM


def accept(sc, L, off):
    if sc is None:
        return False
    tot, M, voc, D, _, H = sc
    if H is not None and _hit_path(sc, L, off):
        return True
    thr = THR_L.get(L, THR_ODD) + (EXTRA_OFF if off else 0)
    if voc is not None and voc < VOC_VETO + (EXTRA_OFF if off else 0):
        return False
    if D is not None and D < DRUM_THR:
        return False
    if tot >= thr and M >= thr - MEL_GAP:
        return True
    return _voc_path(sc, L, off)


def accept_how(sc, L, off):
    """accept と同じ答え・通る時は 'n'（今までの決まり）か 'v'（歌の道だけで通る）"""
    if not accept(sc, L, off):
        return None
    tot, M, voc, D, _, H = sc
    if H is not None and _hit_path(sc, L, off):
        return 'n'
    thr = THR_L.get(L, THR_ODD) + (EXTRA_OFF if off else 0)
    return 'n' if tot >= thr and M >= thr - MEL_GAP else 'v'


def reliability(f, T, bars):
    """流れごとの信頼: 鳴っている小節の頭で 1・2・4 小節のずらしの一番高い似方の REL_Q 番目の値 → {流れ: 重みの倍}"""
    out = {}
    for nm in W_MEL:
        vals = []
        for b in bars:
            best = None
            for L in (4, 8, 16):
                ps = pair_sim(f, T, b, L)
                v = ps.get(nm) if ps else None
                if not v or v[0] is None:
                    continue
                ok = v[2] >= 0.25 if nm[1] == 'c' else v[2] * L * G >= 3.0
                if ok:
                    best = v[0] if best is None else max(best, v[0])
            if best is not None:
                vals.append(best)
        if len(vals) >= 8:
            r = float(np.percentile(vals, REL_Q))
            out[nm] = float(np.clip(REL_MIN + (1 - REL_MIN) * (r - REL_LO) / (REL_HI - REL_LO), REL_MIN, 1.0))
    return out


# ---------- 見つける ----------

def load(stems, ons=None, bounds=None, hits=None):
    """分けた音のフォルダ → 手がかり。bounds＝区間の境目の拍（またがない）・hits＝実際に打つ打点 [(拍, 片手1/両手2)]"""
    st = Path(stems)
    if ons is None or 'key' not in ons:
        ons = json.loads((st / 'onsets.json').read_text(encoding='utf-8'))
    mu = json.loads((st / 'music.json').read_text(encoding='utf-8')) if (st / 'music.json').exists() else {}
    f = features(st, ons)
    f = dict(f, S=dict(f['S']), K=dict(f['K']))
    for nm, kk in (('ol', 'other'), ('bl', 'bass')):
        x = np.zeros(f['nc'], np.float32)
        for v in (ons.get('onsets') or {}).get(kk, []):
            if float(v.get('s', 0)) >= 0.2:
                c = int(round(float(v.get('raw', v['beat'])) * G))
                if 0 <= c < f['nc']:
                    x[c] = 1.0
        f['S'][nm], f['K'][nm] = x, 'o'
    f['olist'] = sorted(float(v.get('raw', v['beat'])) for v in (ons.get('onsets') or {}).get('other', []) if float(v.get('s', 0)) >= RIFF_S)
    if hits:
        hr = np.zeros(f['nc'], np.float32)
        hd = np.zeros(f['nc'], np.float32)
        for b, hn in hits:
            c = int(round(b * G))
            if 0 <= c < f['nc']:
                hr[c] = max(hr[c], 1.0 if hn == 2 else 0.5)
                if hn == 2:
                    hd[c] = 1.0
        f['S']['hr'], f['K']['hr'] = hr, 'o'
        f['S']['hd'], f['K']['hd'] = hd, 'o'
    return {'f': f, 'bars': [float(b) for b in (mu.get('bars') or [])],
            'breaks': [(b['beat'], b['beat'] + b['len']) for b in (mu.get('breaks') or []) if b.get('len', 0) >= 0.5],
            'bounds': sorted(float(b) for b in (bounds or []))}


def cutters(cue):
    """→ (crosses(a, b, L)＝[a, b) が途切れ・区間の境目をまたぐか, in_held(s)＝歌の伸ばしの途中か)。crosses.offending＝またぐ区切りの並び"""
    f = cue['f']
    cuts = sorted({x for a, b in cue['breaks'] for x in (a, b)} | set(cue['bounds']))
    held = [(a, e) for a, e, _, _ in f['vnotes'] if e - a >= 1.0]
    pcuts = sorted(set(cue['bounds']))   # 区間の境目だけ（途切れは単位の境目でだけ通す）
    pset = set(pcuts) - {x for a, b in cue['breaks'] for x in (a, b)}

    def periodic(c, a, b, L):
        """区間の境目 c と同じ所（±L・±EDGE）に隣の単位でも区間の境目がある（続きの範囲 [a, b] の中）"""
        for c2 in (c - L, c + L):
            if a - EDGE - EPS <= c2 <= b + EDGE + EPS:
                j = bisect_left(pcuts, c2 - EDGE - EPS)
                if j < len(pcuts) and pcuts[j] <= c2 + EDGE + EPS:
                    return True
        return False

    def crosses(a, b, L=None, strict=False):
        """strict＝隣の単位の同じ所の区間の境目を通さない（今までの決まりだけ）"""
        i = bisect_left(cuts, a + EPS)
        while i < len(cuts) and cuts[i] < b - EPS:
            c = cuts[i]
            if not (L and min(abs(c - (a + k * L)) for k in range(1, int(round((b - a) / L)) + 1)) <= EDGE + EPS):   # 単位の境目に乗る区切りは通す
                if strict:
                    return True
                if not (L and L >= P_LMIN and c in pset and periodic(c, a, b, L)):
                    return True
            i += 1
        return False

    def in_held(s):
        return any(a <= s - 0.5 + EPS and e >= s + 0.5 - EPS for a, e in held)

    def offending(a0, b, s0, L, span_a):
        """(a0, b) の中で続き（始まり s0・単位 L・全体 [span_a, b]）をまたぐ区切り（単位の境目・隣の単位の同じ所の区間の境目を除く）→ [(拍, 途切れか)]"""
        out = []
        i = bisect_left(cuts, a0 + EPS)
        while i < len(cuts) and cuts[i] < b - EPS:
            c = cuts[i]
            k = round((c - s0) / L)
            on_unit = abs(c - (s0 + k * L)) <= EDGE + EPS
            if not on_unit and not (L >= P_LMIN and c in pset and periodic(c, span_a, b, L)):
                out.append((c, c not in pset))
            i += 1
        return out
    crosses.offending = offending
    return crosses, in_held


def detect(cue, end=None):
    """手がかり（load）→ 続き [(拍の始まり, 単位の長さ, 回数, 一致, 手がかり)]（始まりの順）。切った続きは LAST_CUT・cut_beats"""
    f = cue['f']
    T = lag_tables(f, UNITS)
    nc = f['nc']
    _REL.clear()
    _REL['rel'] = reliability(f, T, cue['bars'] or list(np.arange(0, nc / G, 4.0)))
    if end is None:
        end = nc / G
    bars = cue['bars'] or list(np.arange(0, end, 4.0))
    barset = {round(b, 3) for b in bars}
    crosses, in_held = cutters(cue)
    # 始まりの候補: 小節の頭・2 拍の単位は半小節も・旋律が休みの後に入る所（半拍に寄せる・上乗せあり）
    starts = {}
    for b in bars:
        starts[round(b, 3)] = False
        starts.setdefault(round(b + 2, 3), True)
    prev = -1e9
    for a, e, _, _ in sorted(f['vnotes']):
        if a - prev >= 1.0 - EPS:
            h = round(round(a * 2) / 2, 3)
            starts.setdefault(h, True)
        prev = max(prev, e)
    sc_memo = {}

    def sc_of(s, L):
        k = (round(s, 3), L)
        if k not in sc_memo:
            ps = pair_sim(f, T, s, L)
            sc_memo[k] = (score(ps, L), ps)
        return sc_memo[k]
    cands = []
    cut_cands = []           # 切った続きの候補 (s, L, _cut_try の答え)
    bset3 = {round(b, 3) for b in cue['bounds']}

    def run_at(s, L, off_L, late, allow_x=False):
        """s から長さ L の続き → (n, 一致の平均, 手がかり, off_L, 歌の道だけか, 区切りをまたいだか) か None。late＝後の候補の決まり
        （歌の道・8 小節の単位・隣の単位の同じ所の区間の境目）も使う・allow_x＝区間の境目をまたぐ組は一致がはっきり高い時だけ通す"""
        if L == W_L and not late:
            return None
        n, ms, src, nr, nv, nx = 1, [], {}, 0, 0, 0
        span_max = max(MAX_SPAN, 2 * L) if late else MAX_SPAN
        x_on = late and allow_x and L >= X_LMIN and not off_L
        while (n + 1) * L <= span_max and s + (n + 1) * L <= end + EPS:
            need_x = False
            if crosses(s, s + (n + 1) * L, L, strict=not late):
                if not x_on:
                    break
                # またぐ区切りがこの組で新しく入った所（最初の組は 2 つの単位とも）にあれば、この組の一致がはっきり高い時だけ通す・途切れは不可
                bad = crosses.offending(s if n == 1 else s + n * L, s + (n + 1) * L, s, L, s)
                if any(isb for c, isb in bad):
                    break
                need_x = bool(bad)
            r, ps = sc_of(s + (n - 1) * L, L)
            how = accept_how(r, L, off_L)
            if how == 'v' and not late:
                how = None
            if need_x and not (how == 'n' and r[0] >= THR_L.get(L, THR_ODD) + (X_MARGIN16 if L >= 16 else X_MARGIN)):
                break
            nx += need_x
            if how:
                nv += how == 'v'
            elif riff_ok(ps, L, off_L, s + (n - 1) * L, f):
                nr += 1
                r = (riff_sim(f, s + (n - 1) * L, L), None, None, None, 'ol', None)
            else:
                break
            if n > 1 and r[4] != 'ol':   # 最初の単位とも（ゆっくり変わっていく物をくり返しとみない）
                r0 = score(pair_sim_far(f, T, s, L, n), L)
                if r0 is not None and r0[0] < THR_L.get(L, THR_ODD) - 0.1:
                    break
            ms.append(r[0])
            src[r[4]] = src.get(r[4], 0) + 1
            n += 1
        if n < 2:
            return None
        if (L not in STD or off_L) and n < 3 and ms[0] < 0.85:   # はっきりした証拠がある時だけ
            return None
        if nr and nr == n - 1 and n < 3:   # 伴奏のリズムだけの続きは 3 回から
            return None
        return (n, sum(ms) / len(ms), max(src, key=src.get), off_L, nv > 0 and nv == n - 1, nx > 0)
    for s, off in sorted(starts.items()):
        if s < 0 or s >= end:
            continue
        held_only = False
        if in_held(s):
            # 区間の頭の所（小節の頭）は伸ばしの途中でも後の候補だけ作る（サビの頭の食った音・今までの候補は作らない）
            if not (round(s, 3) in bset3 and round(s, 3) in barset):
                continue
            held_only = True
        half = round(s - 2, 3) in barset
        per = {}
        for L in UNITS:
            off_L = not (round(s, 3) in barset or (half and L == 2))
            v = None if held_only else run_at(s, L, off_L, False)
            if v is not None:
                per[L] = v
            # 後の候補: 今までの決まりで通らない（か短い）続き（基本の周期の選びには入れない＝前の候補は変えない）
            w = run_at(s, L, off_L, True)
            if w is not None and (v is None or w[0] > v[0]):
                cands.append((s, L, w[0], w[1], w[2], w[3], 'v' if w[4] else 'p'))
            # 区間の境目をまたいで初めて長くなる続きは一番後（ほかの後の候補を全部置いた後の空いた所だけ）
            wx = run_at(s, L, off_L, True, allow_x=True)
            if wx is not None and wx[5] and wx[0] > max(v[0] if v else 0, w[0] if w else 0):
                cands.append((s, L, wx[0], wx[1], wx[2], wx[3], 'x'))
            # 切った続き: 最初の組がどの決まりでも取れない所は、2 回目の頭から合う所まで
            if L in C_LS and not off_L and not held_only and v is None and w is None and wx is None:
                cc = _cut_try(f, T, crosses, s, L, 1, end)
                if cc is not None:
                    cut_cands.append((s, L, cc))
        if not per:
            continue
        # 基本の周期: 一番短い長さ（倍の長さがはっきり上なら倍）
        Lmin = min(per)
        pick = Lmin
        for m in (2, 3, 4):
            Lm = Lmin * m
            if Lm in per and per[Lm][1] >= per[pick][1] + DOUBLE_K and per[Lm][0] >= 2:
                pick = Lm
        n, r, src, off_L = per[pick][:4]
        cands.append((s, pick, n, r, src, off_L, ''))
    # 一致の高い順（小節に乗る長さ・小節の頭を少し先に・長く覆う物を少し先に）・重なる物は重ならない回だけに縮める
    # 後の候補（'p'）はその後・歌の道だけの続き（'v'）・区間の境目をまたぐ続き（'x'）はもっと後（どれも空いた所だけに足す＝前の検出を覆って消さない）
    pr = lambda c: (c[3] + (0.03 if c[1] in STD else 0) + (0.03 if not c[5] else 0) + 0.02 * np.log2(c[1] * c[2] / 8)
                    - {'': 0, 'p': 10, 'v': 20, 'x': 30}[c[6]])
    cands.sort(key=lambda c: (-pr(c), c[0]))
    used, out = [], []

    def place(cs, out):
        for s, L, n, r, src, off_L, late in cs:
            if late in ('p', 'v', 'x') and L >= Z_LMIN and not off_L and r >= THR_L.get(L, THR_ODD) + Z_MARGIN and src in ('vc', 'vo'):
                # 一致がはっきり高い長い歌の続きは、その中にすっぽり入る短い検出（単位 Z_SMALL 拍以下）を取りのけて置く
                a, b = s, s + n * L
                inner = [k for k, (x, y) in enumerate(used) if x >= a - EPS and y <= b + EPS and out[k][1] <= Z_SMALL + EPS]
                rest = [(x, y) for k, (x, y) in enumerate(used) if k not in inner]
                cover = sum(used[k][1] - used[k][0] for k in inner) / (b - a)
                # 短い検出が長い続きのほとんどを覆う（短い周期が基本の周期）なら取りのけない
                if inner and cover <= Z_COVER + EPS and not any(a < y - EPS and b > x + EPS for x, y in rest):
                    keep = [k for k in range(len(used)) if k not in inner]
                    used[:] = [used[k] for k in keep]
                    out[:] = [out[k] for k in keep]
            ok = [j for j in range(n) if not any(s + j * L < y - EPS and s + (j + 1) * L > x + EPS for x, y in used)]
            # 続いている回だけ（最初の続き）
            run = []
            for j in ok:
                if run and j != run[-1] + 1:
                    break
                run.append(j)
            if len(run) < 2:
                continue
            s2, n2 = s + run[0] * L, len(run)
            if (L not in STD or off_L) and n2 < 3 and r < 0.85:
                continue
            used.append((s2, s2 + n2 * L))
            out.append((float(s2), float(L), int(n2), float(r), src))
        return out
    out = place([c for c in cands if not c[6]], out)
    out = _extend(f, T, out, used, barset, crosses, end, cue)
    # 後の候補は、今までの検出とその延ばしを全部置いた後の空いた所だけ
    out = place([c for c in cands if c[6]], list(out))
    LAST_CUT.clear()
    LAST_CUT_ABSORB.clear()
    out = _cut_place(cut_cands, out, used)   # 切った続き（一番後＝空いた所だけ・中の短い検出は取りのけてよい）
    out.sort()
    return out


# ---------- 切った続き（2026-11-30）: 最後の単位の終わりだけ違う組 ----------

def _sub_ps(f, T, s, lag, a, b):
    """[s+a, s+b) と [s+lag+a, s+lag+b)（拍）→ {流れ: (似方, 鳴っている量, 分母の量)}（pair_sim と同じ形・窓の長さで割る）"""
    c0, l = int(round(s * G)), int(round(lag * G))
    ca, cb = c0 + int(round(a * G)), c0 + int(round(b * G))
    w = cb - ca
    if ca < 0 or w <= 0 or cb + l > f['nc']:
        return None
    out = {}
    for nm in f['S']:
        t = T.get((nm, int(round(lag))))
        if t is None:
            continue
        num = t[0][cb] - t[0][ca]
        den = t[1][cb] - t[1][ca]
        both = t[2][cb] - t[2][ca]
        out[nm] = (num / den if den > 1e-6 else None, both / w, den / w)
    return out or None


def _cut_ok(sc, L, margin):
    """部分の窓の一致が 下限＋margin 以上・旋律 ≥ 下限−MEL_GAP・歌 ≥ VOC_VETO・ドラム ≥ DRUM_THR（打点の道・歌の道は使わない）"""
    if sc is None:
        return False
    tot, M, voc, D, _, H = sc
    thr = THR_L.get(L, THR_ODD)
    if voc is not None and voc < VOC_VETO:
        return False
    if D is not None and D < DRUM_THR:
        return False
    return tot >= thr + margin - EPS and M >= thr - MEL_GAP - EPS


def _cut_try(f, T, crosses, s, L, k, end):
    """続き（始まり s・単位 L）の単位 k−1 と k の組で、単位 k の頭から m＝L−cut 拍だけ合うか（cut は短い方から）→ dict か None。
    区切り: k＝1 は [s, s+L+m)・k ≥ 2 は [s+kL, s+kL+m) の中（単位の境目・隣の単位の同じ所の区間の境目を除く）。途切れは不可・
    区間の境目は 下限＋C_XM 以上の時だけ"""
    if (next(iter(f['S'])), L) not in T:
        return None
    base = s + (k - 1) * L
    thr = THR_L.get(L, THR_ODD)
    for cut in sorted(C_CUT.get(L, [])):
        m = L - cut
        if m <= 0 or s + k * L + m > end + EPS:
            continue
        sc = score(_sub_ps(f, T, base, L, 0, m), m)
        if not _cut_ok(sc, L, C_M):
            continue
        a0 = s if k == 1 else s + k * L
        bad = crosses.offending(a0, s + k * L + m, s, L, s)
        if any(isb for c, isb in bad):
            continue
        if bad and sc[0] < thr + C_XM - EPS:
            continue
        if k >= 2 and (next(iter(f['S'])), k * L) in T:   # 最初の単位とも（合う部分で・ゆっくり変わっていく物をくり返しとみない）
            r0 = score(_sub_ps(f, T, s, k * L, 0, m), m)
            if r0 is not None and r0[0] < thr - 0.1:
                continue
        return {'cut': cut, 'm': m, 'sc': sc, 'nbad': len(bad)}
    return None


def _cut_place(cs, out, used):
    """切った続きの候補を空いた所だけに置く（中にすっぽり入る短い検出だけと重なり、一致が下限＋C_UM 以上なら取りのけて）"""
    out = list(out)
    for s, L, cc in sorted(cs, key=lambda c: (-c[2]['sc'][0], c[0])):
        a, b = s, s + L + cc['m']
        hit = [k for k, (x, y) in enumerate(used) if a < y - EPS and b > x + EPS]
        path = 'c'
        if hit:
            if cc['sc'][0] < THR_L.get(L, THR_ODD) + C_UM - EPS:
                continue
            inner = [k for k in hit if used[k][0] >= a - EPS and used[k][1] <= b + EPS and out[k][1] <= C_US + EPS]
            cover = sum(used[k][1] - used[k][0] for k in inner) / (b - a)
            if len(inner) != len(hit) or cover > C_UC + EPS:
                continue
            LAST_CUT_ABSORB.append(((float(s), float(L), 2, cc['cut']), [out[k] for k in inner]))
            keep = [k for k in range(len(used)) if k not in inner]
            used[:] = [used[k] for k in keep]
            out[:] = [out[k] for k in keep]
            path = 'cu'
        used.append((a, b))
        tot, M, voc, D, src, H = cc['sc']
        out.append((float(s), float(L), 2, float(tot), src))
        LAST_CUT.append({'s': float(s), 'L': float(L), 'n': 2, 'cut': float(cc['cut']), 'm': float(cc['m']), 'r_pre': float(tot),
                         'src': src, 'path': path, 'nbad': cc['nbad']})
    return out


def cut_beats(d):
    """検出の 1 つ (s, L, n, r, src) → 最後の単位の終わりの、くり返しに入らない拍の数（0＝切っていない・直前の detect の LAST_CUT から）"""
    for x in LAST_CUT:
        if abs(x['s'] - float(d[0])) < 1e-6 and abs(x['L'] - float(d[1])) < 1e-6 and x['n'] == int(d[2]):
            return x['cut']
    return 0.0


# ---------- 続きの延ばし（ベースの続き） ----------

def _bass(ps, L):
    """ベースの和音（信頼の倍）と立ち上がりの一致・鳴っている流れの重みが 1 未満なら None"""
    if not ps:
        return None
    rel = _REL.get('rel') or {}
    sw = s = 0.0
    for nm, w0 in E_W.items():
        v = ps.get(nm)
        if v is None or v[0] is None:
            continue
        ok = v[2] >= 0.25 if nm[1] == 'c' else v[2] * L * G >= 3.0
        if not ok:
            continue
        w = w0 * (rel.get(nm, 1.0) if nm in REL_STREAMS else 1.0)
        sw += w
        s += w * v[0]
    return s / sw if sw >= 1.0 else None


def _far_bass(f, s, L, n, memo):
    """[s, s+L) と [s+nL, s+(n+1)L) のベースの一致（ずらし n×L の表はその時だけ作る）"""
    Ln = L * n
    if Ln not in memo:
        sub = {'S': {k: f['S'][k] for k in E_W}, 'P': f['P'], 'K': f['K'], 'nc': f['nc']}
        memo[Ln] = lag_tables(sub, [Ln])
    T2 = memo[Ln]
    c0, l = int(round(s * G)), L * G
    if c0 < 0 or c0 + l + Ln * G > f['nc']:
        return None
    ps = {}
    for nm in E_W:
        t = T2.get((nm, Ln))
        if t is None:
            continue
        num = t[0][c0 + l] - t[0][c0]
        den = t[1][c0 + l] - t[1][c0]
        both = t[2][c0 + l] - t[2][c0]
        ps[nm] = (num / den if den > 1e-6 else None, both / l, den / l)
    return _bass(ps, L)


def _extend(f, T, out, used, barset, crosses, end, cue):
    """選んだ続きをベースの続きで後ろへ延ばす（E_MAX 拍まで・途切れは単位の境目でだけ通す・区間の境目は小節の線の上なら通す・
    ほかの続きとは重ねない）。延ばす組はベースの決まりだけで決める（普通の決まりで通る組でも 32 拍の後ろはベースが続く時だけ）"""
    brk = sorted({x for a, b in cue['breaks'] for x in (a, b)})
    bnd = sorted(set(cue['bounds']))

    def e_crosses(a, b, L):
        on_unit = lambda c: min(abs(c - (a + k * L)) for k in range(1, int(round((b - a) / L)) + 1)) <= EDGE + EPS
        for c in brk:
            if a + EPS < c < b - EPS and not on_unit(c):
                return True
        for c in bnd:
            if a + EPS < c < b - EPS and not on_unit(c) and min(abs(c - x) for x in barset) > EDGE + EPS:
                return True
        return False
    memo = {}
    res = []
    for s, Lf, n, r, src in out:
        L = int(round(Lf))
        if L not in E_LS or round(s, 3) not in barset:
            res.append((s, Lf, n, r, src))
            continue
        j = n
        mine = (s, s + n * L)
        while (j + 1) * L <= E_MAX and s + (j + 1) * L <= end + EPS and not e_crosses(s, s + (j + 1) * L, L):
            x0, x1 = s + j * L, s + (j + 1) * L
            if any(x0 < y - EPS and x1 > x + EPS for x, y in used if (x, y) != mine):
                break
            a = _bass(pair_sim(f, T, s + (j - 1) * L, L), L)
            ok = a is not None and a >= E_BASS
            if ok:
                a0 = _far_bass(f, s, L, j, memo)
                ok = a0 is not None and a0 >= E_FAR
            if not ok:
                break
            j += 1
        if j > n:
            used[used.index(mine)] = (s, s + j * L)
        res.append((s, Lf, int(j), r, src))
    return res
