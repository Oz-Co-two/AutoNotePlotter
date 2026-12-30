# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""曲ごとの「量と難しさ」（2026-11-28 利用者・前の「ライブラリ」の窓・docs/アプリ仕様.md 12 節）: 作業ファイルの量の目安（amount）と
振りにくさ（place.tough）を compose の引数にする。型の範囲（くじが型を取るランク譜面の難易度・型の珍しさ）は振りにくさの段から決まる
（automap/library_setting.TOUGH_TYPES）＝画面で選ばない。server.py の connect() が routes(ctx) を呼んでつなぐ（compose の引数は ctx.COMPOSE_EXTRA）。

- 型は BeatLeader（と BL に無い ScoreSaber）のランク譜面の型のデータベースだけから作る（前の「今の型」・手元の譜面は除いた・docs/除いた物.md）。
  データベースが無い・版が合わない PC: 受け口は available=false と理由を返す（画面に出す）。作り直しは compose が「型のデータベースが
  使えない（理由）」を出して止まる（library_use.export）。
- **年・難易度・型の頻度・外れの割合・★の帯・置き方の難しさは画面で選ばない**（2026-11-26〜28 利用者）: 年は全部の年・難易度と型の頻度は
  振りにくさの段から（compose_extra・type_extra）・外れの割合はどの人も 10%（WILD・設定の type_wild は読まない）。作業ファイル・履歴の版に
  残った前の設定（library・展開の行の library と over）は読む時に外す（library_setting.migrate_work）。前の「テーマに使える型」の数（/api/library/count）と
  型が足りない時の了承（_judge・画面の ensureOk）は、選ぶ絞り込みが無くなったので除いた（docs/除いた物.md）。
- **振りにくさ**（2026-11-26・docs/ライブラリ仕様.md 6.15）: 段（library_setting.TOUGH_STEPS・−2〜+3）。曲全体は作業ファイルの place.tough
  （無ければ 0）→ compose --tough（place_extra・0 は足さない）＋くじの型の集まり（compose_extra の --library・pick_extra の --rarity-lift）。
  展開の派生は行の段（type_extra）。/api/library の tough_steps・tough_text・tough_tip・tough_diff（区間の指示の差）・tough_guide（段ごとに
  何が変わるかの表）・tough_types（段の表の下の 2 行＝型を取る譜面・型の珍しさ）を画面が読む。
- 量の目安（作業ファイルの amount・docs/アプリ仕様.md 8 節の 9）: {mode: 'band', stars: [下, 上]}＝その★の帯の人の譜面の1秒のノーツの
  中央値・{mode: 'nps', nps: 数}＝直接。無い・{mode: 'auto'}＝今のまま。compose に --nps-target（数）と --nps-from（説明）を渡す
  （amount_extra・別の案の作り直しにも効く）。
- 受け口: GET /api/library（使えるか・振りにくさの段と表・量の目安の★の帯ごとの1秒のノーツの中央値）。
"""
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from automap import library_setting as LS  # noqa: E402
from automap import library_use as LU  # noqa: E402

_CACHE, _LOCK = {}, threading.Lock()   # 量の目安の★の帯の中央値（データベースのファイルの更新時刻が変われば捨てる）
C = None   # server モジュール（routes で受け取る）
# 外れの割合（どの人も同じ・2026-12-06 利用者「今回の版を入れたら一律 10%」）: 前の版（v1.1.0 まで）の窓で設定に入った type_wild は読まない
# （欄を外した後も、変えていた人だけその値が画面から戻せないまま効いていた）。設定の項目は消さずに残す。比べは compose の --wild を直に
WILD = 0.1
# くり返しのセット（--rep-sets）と一緒に入れる「箱の型どおり」（--box-follow）の倍。None＝入れない（2026-11-30 に既定から外した＝前からの
# 試しの切り替えに戻した・設定に box_follow: 3 と手で書いた時だけ渡す）: 試し 14 は前の作りの譜面に寄せて作ったので ×3 は周りに効いていな
# かった＝アプリの全部作り直すに ×3 を掛けると利用者が見た物と違い、9 曲×種 8 で左右逆・同じ手 3+・3 振りの種類・★がどれも切った方が
# 良かった（docs/方針.md 6.50）。速い所の片手と反転を外す 2 つ（0.25 秒）も --rep-sets では効かない＝入れない
SETS_BOX_FOLLOW = None


def _filters_arg(f):
    return ['--library', json.dumps(f, ensure_ascii=False, separators=(',', ':'))]


def compose_extra(p, w):
    """基準の作り直し（server の COMPOSE_EXTRA）: 曲の振りにくさの段（place.tough）のくじの型の絞り込みを compose に --library
    （library_setting.tough_filters・段 0＝Expert と Expert+＝今までの新しい曲の既定と同じ・年は全部）。作業ファイルの library は使わない"""
    return _filters_arg(LS.tough_filters(LS.place_tough(w)))


def pick_state():
    """型の選び方（どの曲にも効く・設定の type_pick）→ {mode: 'lottery'|'fit', wild}。
    2026-11-17 にくじへ一本化（利用者「前の選び方をやめる」）＝既定はくじ。設定に type_pick: "fit" と手で書いた時だけ前の選び方（比べ用の抜け道・
    画面には出さない）。外れの割合はいつも WILD（10%・設定の type_wild は読まない＝2026-12-06）"""
    from automap import config
    cfg = config.load()
    return {'mode': 'fit' if cfg.get('type_pick') == 'fit' else 'lottery', 'wild': WILD}


def _pick_args(tough):
    """くじの引数（--pick lottery・--wild・--rarity-lift＝振りにくさの段から）＋新しい作りの引数（melody_extra）"""
    st = pick_state()
    mb = melody_extra()
    if st['mode'] != 'lottery':
        return mb
    lf = LS.tough_lift(tough)
    return ['--pick', 'lottery', '--wild', f'{st["wild"]:g}'] + (['--rarity-lift', str(lf)] if lf else []) + mb


def pick_extra(p, w):
    """型の選び方（基準の作り直し・区間だけ・別の案＝server の COMPOSE_EXTRA）: 設定の type_pick が 'lottery'（既定）なら compose に --pick lottery・
    --wild（いつも WILD＝10%）・--rarity-lift（曲の振りにくさの段から＝library_setting.tough_lift・0 は足さない）。'fit' は何も足さない＝前の選び方。
    どちらも新しい作り（melody_extra）を足す"""
    return _pick_args(LS.place_tough(w))


def type_extra(tough, target=None):
    """取り込みの最初の譜面・展開の派生: 振りにくさの段 tough（target＝展開の派生の難易度＝Hard 以下は易しい譜面の型も足す）の
    --library（tough_filters）＋くじの引数（pick_extra と同じ・段は tough）＋新しい作り"""
    return _filters_arg(LS.tough_filters(tough, target)) + _pick_args(tough)


def melody_extra():
    """新しい作り（2026-11-28 利用者「前の作り（くじだけ）は終わらせて新しい作りに完全に切り替える」・docs/方針.md 6.47）: アプリの作り直しは
    必ず --melody-box <表>（手本の箱・表の場所は automap/melody.box_path＝設定の melody_box → 無ければ同梱の data/melody-box.sqlite）と
    --drum-map（ドラムで両手）。設定に何も書かなくても入る。比べ用に設定へ手で書いた時だけ切れる（melody_box: false・drum_map: false・
    画面には出さない＝くじの type_pick: "fit" と同じ扱い）。表が無い・版が合わない時も渡す（黙って前の作りにしない＝compose が
    melody.box_problem の字で止まる）。pick_extra を通る所（基準の作り直し・区間だけ・別の案・取り込みの最初の譜面・展開の派生）の全部に効く"""
    from automap import config, melody
    cfg = config.load()
    p = melody.box_path(cfg)
    out = ['--melody-box', str(p)] if p is not None else []
    if cfg.get('drum_map') is not False:
        out.append('--drum-map')
    sets = cfg.get('rep_sets') is not False
    if sets:   # くり返しのセット（--rep-sets・2026-11-30 から新しい作り・手で false と書いた時だけ切れる＝比べ用）
        out.append('--rep-sets')
    if cfg.get('repick') is not False:   # 打点の選び直し（--repick・2026-12-28 から新しい作り・手で false と書いた時だけ切れる＝比べ用）
        out.append('--repick')
    if cfg.get('swing') is not False:   # ハネた曲だけ裏を 1/3 拍に（--swing・2026-12-28・手で false と書いた時だけ切れる＝比べ用）。ほかの曲は渡しても前と同じ
        out.append('--swing')
    if cfg.get('rep_sets_anchor') is True:   # 比べ用（試しの作り方: 作り方の印が違っても前の譜面に寄せてくり返しの所だけ自由に・画面には出さない）
        out.append('--rep-sets-anchor')
    # 2026-11-28 手本の外の 20 譜面の比べからの試し（どれも手で書いた時だけ・画面には出さない・無ければ前と同じ）
    if cfg.get('dbl_scale') is False:   # 量の目安で打点を増やした倍率に両手も合わせるのを切る（--no-dbl-scale・既定は入り＝2026-11-28 利用者が採用）
        out.append('--no-dbl-scale')
    for key, arg in (('erun_min_sec', '--erun-min-sec'), ('echo_min_sec', '--echo-min-sec'), ('box_follow', '--box-follow')):   # 数の切り替え（0・無し＝切）
        v = cfg.get(key)
        if key == 'box_follow' and v is None and sets and SETS_BOX_FOLLOW:   # くり返しのセットと一緒の既定（SETS_BOX_FOLLOW・今は None＝入れない）
            v = SETS_BOX_FOLLOW
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            out += [arg, f'{v:g}']
    if cfg.get('box_follow_echo') is True:   # 箱の型どおりの時、続けて左右反転の重みも同じ倍に（--box-follow-echo）
        out.append('--box-follow-echo')
    if cfg.get('ease_inner') in ('up31', 'keep'):   # 軽くする時の 2 列目の下げ先（--ease-inner）
        out += ['--ease-inner', cfg['ease_inner']]
    return out


def place_extra(p, w, tough=None):
    """振りにくさ（作業ファイルの place.tough・量と難しさの窓・2026-11-26）: 0 以外 → --tough N。無い・0＝既定＝何も足さない。
    基準の作り直し・別の案・取り込みの最初の譜面・展開の派生に効く。tough＝振りにくさを上書き（展開の派生は行の段・app/expand.py）。
    前の「置き方の決まり」の 2 つのチェック（place.side・place.skew → --allow-side・--allow-skew）は同じ日に振りにくさの段 +2・+3 へ
    まとめた＝渡さない（作業ファイルに残っていても読む時に外す＝library_setting.migrate_work。compose の 2 つの引数は比べ・テスト用に残る）"""
    t = LS.place_tough(w) if tough is None else LS.tough_of(tough)
    return ['--tough', str(t)] if t else []


def amount_extra(p, w):
    """作業ファイルに量の目安があれば compose に --nps-target（1秒のノーツの数）と --nps-from（報告に出す出どころ）。無ければ何も足さない＝今のまま"""
    t = LU.amount_target((w or {}).get('amount'))
    return ['--nps-target', f'{t[0]:g}', '--nps-from', t[1]] if t else []


def amount_bands():
    """量の目安の★の帯ごとの人の譜面の1秒のノーツの中央値 → [{name, stars, nps, diffs（参考の値は None）}]"""
    out = []
    for s in LU.NPS_BANDS:
        v, n = LU.band_nps(s)
        out.append({'name': f'〜{s[1]}' if s[0] <= 0 else f'{s[0]}〜{s[1]}', 'stars': list(s), 'nps': v, 'diffs': n})
    return out


def _stamp():
    try:
        p = LU.library_db.db_path()
        return str(p), p.stat().st_mtime
    except (LU.library_db.LibraryError, OSError):
        return None


def _memo(key, fn):
    st = _stamp()
    with _LOCK:
        if _CACHE.get('_stamp') != st:
            _CACHE.clear()
            _CACHE['_stamp'] = st
        if key in _CACHE:
            return _CACHE[key]
    v = fn()
    with _LOCK:
        _CACHE[key] = v
    return v


def info(q=None):
    """GET /api/library: データベースが使えるか（使えない理由）・量の目安（nps_range・amount_bands）・振りにくさの段と表（tough_info）"""
    ok, err, inf = LU.available()
    out = {'available': ok, 'error': err, 'nps_range': list(LU.NPS_RANGE), **tough_info()}
    out['amount_bands'] = _memo('_amount', amount_bands)
    if ok:
        out['built_at'] = inf.get('built_at')
        out['dist'] = bool((inf or {}).get('dist'))   # 配布用のライブラリ＝ランク譜面だけ（手元の譜面は入っていない・make_dist.py）
        out['ss'] = bool((inf or {}).get('ss_diffs'))   # ScoreSaber だけのランク譜面も入っている（2026-11-16・build_db.py の ss_ranked）
    import setup   # noqa: E402  （app/setup.py・手本の箱の表の様子＝準備の窓と同じ・2026-11-28）
    out['box'] = setup.box_state()   # 使えない（無い・版が合わない）と作り直しが止まる＝窓の頭に出す
    return out


def tough_info():
    """振りにくさの段（画面の欄・説明）: tough_steps（−2〜+3）・tough_text（段の名前）・tough_tip（段の短い説明）・tough_diff（区間の指示＝曲の段からの差）・
    tough_guide（段ごとに何が変わるかの表＝library_setting.TOUGH_GUIDE）・tough_types（表の下の 2 行＝くじの型の集まり・段ごとの難易度と
    珍しさのずらし＝library_setting.tough_types）"""
    return {'tough_steps': list(LS.TOUGH_STEPS), 'tough_text': {str(k): v for k, v in LS.TOUGH_TEXT.items() if k in LS.TOUGH_STEPS},
            'tough_tip': {str(k): v for k, v in LS.TOUGH_TIP.items() if k in LS.TOUGH_STEPS}, 'tough_diff': list(LS.TOUGH_DIFF),
            'tough_guide': LS.tough_guide(), 'tough_types': LS.tough_types()}


def _guard(fn):
    """受け答えの中の思わぬ失敗も 400（server は ValueError・FileNotFoundError・KeyError だけを 400 にする）"""
    def w(arg):
        try:
            return fn(arg)
        except (ValueError, FileNotFoundError, KeyError):
            raise
        except Exception as e:   # noqa: BLE001
            raise ValueError(f'{type(e).__name__}: {e}')
    return w


def routes(ctx):
    """({GET のパス: fn(問い合わせ)}, {POST のパス: fn(本文)})。compose の引数の口（ctx.COMPOSE_EXTRA）にも登録する"""
    global C
    C = ctx
    for fn in (compose_extra, amount_extra, pick_extra, place_extra):   # compose_extra＝くじの型の絞り込み・amount_extra＝量の目安・pick_extra＝くじと新しい作り・place_extra＝振りにくさ
        if fn not in ctx.COMPOSE_EXTRA:
            ctx.COMPOSE_EXTRA.append(fn)
    return ({'/api/library': _guard(info)}, {})
