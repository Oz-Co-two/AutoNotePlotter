# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""多言語（言語パック）の土台（docs/アプリ仕様.md 27 節・2026-12-05 利用者と決めた・仕組みとはまりどころは docs/開発メモ/多言語.md）。

訳の当て方は NLM と同じ形: 記号のキー＋コードに日本語の既定の文。Python は T('srv.setup.noWork', '作業フォルダがまだ決まっていません')・
穴は T('k', '…{dir}…', dir=w)（NLM の tf）。画面（JS）は app/static/js/i18n-boot.js・i18n.js（t・tf・th・data-i18n）。
パックは平らな {"キー": "文"} の JSON（言語の記号＝ファイルの名前 en.json・ko.json・zh-Hant.json）。

- 同梱の訳: リポジトリの頭の lang/（en.json＝英語・ja.json＝キー → コードの日本語の既定の文＝tools/i18n/langcheck.py が作る物で手で直さない。
  実行の時、日本語はコードの既定の文を使う＝ja.json は訳の層にしない（キーの一覧・訳した数の「全部」・ひな形の日本語に使うだけ））。
  lang/ はコードの木の一部（配布物にも app/・automap/ と並べて入る・tools/dist/build_embed.py の SRC_DIRS）＝config.ROOT から読む
  （配布物のふりでも同じ場所・同梱物の data/・parts/ とは違う）。
- 利用者のパック: config.lang_dir()（設定ファイルと同じ場所の lang/・開発の PC は app/lang.local/）。同梱の訳を利用者の場所へ写さない
  （NLM は初回に写し、後で昔の文が残る問題を表で受けている＝それを最初から避ける）。読む時に重ねるだけ。
- 重ね方（上が勝つ）: 選んだ言語 X の利用者のパック → 同梱の X →（X が日本語でなければ）利用者の en → 同梱の en → コードの日本語の既定の文。
  利用者が en.json・ja.json を置けば同梱の文を言い換えられる。
- 言語の決め方: 環境変数 AUTOMAP_LANG（確かめ・テスト用・'auto' は設定を見ずに OS で）→ 設定の lang（config.update で書く・無い・'auto' は
  OS の表示言語＝日本語なら ja・ほかは en）。選んだ言語のパックが無くなっていたら OS で決める。自動で選ぶのは ja・en だけ。
  言語はサーバー全体で 1 つ（1 人で使う手元のアプリ）・切り替えは設定に書いて画面を読み込み直す。
- 守り（外から入れるファイル）: 文字だけ。頭がオブジェクトでない・大きすぎるファイルは読まない。値は文字列だけ・'<' を含む値・長すぎる値・
  形の違うキーは捨てる（画面は innerHTML に入れる所を必ずエスケープする＝th）。'//' で始まるキーは注釈・空の値は「訳していない」。
  アプリがパックをネットから取りに行く事はしない。
- 予約のキー: lang.name（一覧に出す名前・その言語の字で）・lang.author（作者）・lang.for（合わせたアプリの版）。訳の数には入れない。
- 控え（songcache など）に訳した文を入れない（言語を切り替えると前の言語の文が残る）。

重い部品を読まない（標準の部品＋automap.config だけ）。
"""
import json
import os
import re
import threading
import time
from pathlib import Path

from automap import config

BUNDLED = config.ROOT / 'lang'          # 同梱の訳（コードの木の中）
CATALOG = 'ja.json'                      # キー → コードの日本語の既定の文（tools/i18n/langcheck.py が作る）
ENV = 'AUTOMAP_LANG'
AUTO = 'auto'
JA, EN = 'ja', 'en'
JA_NAME = '日本語'
CODE_RE = re.compile(r'[A-Za-z0-9_-]{1,32}')          # 言語の記号＝ファイルの名前（.json の前）
KEY_RE = re.compile(r'[A-Za-z0-9.]{1,120}')            # キー（英数字と点だけ）
RESERVED = ('lang.name', 'lang.author', 'lang.for')
MAX_FILE = 4 * 1024 * 1024     # パック 1 つの大きさの上限（ひな形の注釈を入れても足りる）
MAX_VALUE = 4000               # 1 つの値の長さの上限
HOLE_RE = re.compile(r'\{([A-Za-z0-9_]+)\}')

_source = None                 # 設定ファイルの場所を返す関数（サーバーは server.CONFIG を渡す・無ければ config.path()）
_lock = threading.RLock()
_packs = {}                    # ファイルの場所 → ((更新時刻, 大きさ), 読んだパック)
_state = {'key': None, 'lang': JA, 'dict': {}}
MEMO_SEC = 0.5                 # 設定・パックのファイルが変わったかを確かめ直すまでの秒（state・0＝毎回確かめる＝テスト）
_memo = {'id': None, 'until': 0.0}


def config_source(fn):
    """設定ファイルの場所を返す関数を決める（app/server.py が `lambda: CONFIG`＝テストが差し替えた場所も読む）"""
    global _source
    _source = fn


def cfg_path(p=None):
    if p is not None:
        return Path(p)
    return Path(_source()) if _source else config.path()


def user_dir(p=None):
    """利用者のパックの置き場（automap/config.lang_dir）"""
    return config.lang_dir(cfg_path(p))


# ---- パックを読む ----

def check_name(name):
    """'ko.json' → 'ko'（言語の記号）か None（形が違う＝読まない・入れない）"""
    s = str(name or '')
    if not s.lower().endswith('.json'):
        return None
    code = s[:-5]
    return code if CODE_RE.fullmatch(code) else None


def parse(raw):
    """パックのバイト列 → {'values': {キー: 文}, 'meta': {予約のキー: 文}, 'problems': [捨てた訳], 'error': 読めない訳か None}"""
    out = {'values': {}, 'meta': {}, 'problems': [], 'error': None}
    if len(raw) > MAX_FILE:
        out['error'] = 'too-big'
        return out
    try:
        d = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        out['error'] = 'not-json'
        return out
    if not isinstance(d, dict):
        out['error'] = 'not-object'
        return out
    for k, v in d.items():
        if not isinstance(k, str) or k.startswith('//'):
            continue
        if not KEY_RE.fullmatch(k):
            out['problems'].append((k[:60], 'key'))
        elif not isinstance(v, str):
            out['problems'].append((k, 'type'))
        elif v == '':
            continue                       # 訳していない
        elif '<' in v:
            out['problems'].append((k, 'lt'))   # innerHTML に入る所があるので捨てる（正しい訳に < は要らない）
        elif len(v) > MAX_VALUE:
            out['problems'].append((k, 'long'))
        elif k in RESERVED:
            out['meta'][k] = v
        else:
            out['values'][k] = v
    return out


def _read(path):
    """パックのファイル（更新時刻と大きさで覚える）→ parse の答え（読めなければ error）"""
    try:
        st = path.stat()
    except OSError:
        return None
    sig = (st.st_mtime_ns, st.st_size)
    with _lock:
        got = _packs.get(str(path))
        if got and got[0] == sig:
            return got[1]
    if st.st_size > MAX_FILE:
        pack = {'values': {}, 'meta': {}, 'problems': [], 'error': 'too-big'}
    else:
        try:
            pack = parse(path.read_bytes())
        except OSError:
            pack = {'values': {}, 'meta': {}, 'problems': [], 'error': 'unreadable'}
    with _lock:
        _packs[str(path)] = (sig, pack)
    return pack


def _scan(d):
    """フォルダの中のパック → {記号: 場所}（形の違う名前・ひな形 template.<記号>.json は読まない）"""
    out = {}
    try:
        with os.scandir(d) as it:
            for e in it:
                code = check_name(e.name)
                if code and e.is_file():
                    out[code] = Path(e.path)
    except OSError:
        pass
    return out


def _sig(d):
    """フォルダの中のパックの (名前, 更新時刻, 大きさ)（変わったら作り直す鍵）"""
    out = []
    try:
        with os.scandir(d) as it:
            for e in it:
                if check_name(e.name) and e.is_file():
                    st = e.stat()
                    out.append((e.name, st.st_mtime_ns, st.st_size))
    except OSError:
        pass
    return tuple(sorted(out))


def bundled():
    """同梱のパック {記号: 場所}（ja.json＝キーの一覧は訳の層にしない）"""
    return {k: v for k, v in _scan(BUNDLED).items() if k != JA}


def user(p=None):
    return _scan(user_dir(p))


def catalog():
    """キー → コードの日本語の既定の文（lang/ja.json）"""
    pack = _read(BUNDLED / CATALOG)
    return dict(pack['values']) if pack else {}


def own(code, p=None):
    """その言語だけの訳（利用者のパックが同梱より勝つ・ほかの言語へは落ちない）→ (値, 予約のキー, 捨てた訳の数, 読めないパックの訳)"""
    vals, meta, probs, errs = {}, {}, 0, []
    layers = [bundled().get(code), user(p).get(code)]   # 後ろが勝つ
    for f in layers:
        if f is None:
            continue
        pk = _read(f) or {'values': {}, 'meta': {}, 'problems': [], 'error': 'unreadable'}
        if pk['error']:
            errs.append(pk['error'])
        vals.update(pk['values'])
        meta.update(pk['meta'])
        probs += len(pk['problems'])
    return vals, meta, probs, errs


# ---- 言語を決める ----

def _ui_langid():
    """OS の表示言語（Windows の LANGID）か None（テストは差し替える）"""
    try:
        import ctypes
        return int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    except (AttributeError, OSError, ValueError, ImportError):
        return None


def os_lang():
    """OS の表示言語で決める言語（日本語なら ja・ほかは en）"""
    lid = _ui_langid()
    if lid is None:
        import locale
        loc = (locale.getlocale()[0] or os.environ.get('LANG') or '').lower()
        return JA if loc.startswith(('ja', 'japanese')) else EN
    return JA if (lid & 0x3FF) == 0x11 else EN


def available(code, p=None):
    """選べる言語か（日本語・同梱のパック・利用者のパック）"""
    return code == JA or code in bundled() or code in user(p)


def setting(p=None):
    """設定の lang（無い・形が違う＝'auto'）"""
    v = config.load(cfg_path(p)).get('lang')
    return v if isinstance(v, str) and (v == AUTO or CODE_RE.fullmatch(v)) else AUTO


def current(p=None):
    """今の言語の記号"""
    env = os.environ.get(ENV) or ''
    if env and env != AUTO and CODE_RE.fullmatch(env) and available(env, p):
        return env
    s = AUTO if env == AUTO else setting(p)
    if s != AUTO and available(s, p):
        return s
    return os_lang()


def layers(code, p=None):
    """重ねる順（勝つ方から）の場所の並び"""
    b, u = bundled(), user(p)
    out = [u.get(code), b.get(code) if code != JA else None]
    if code != JA:
        out += [u.get(EN), b.get(EN)]
    seen, res = set(), []
    for f in out:
        if f is not None and str(f) not in seen:
            seen.add(str(f))
            res.append(f)
    return res


def merged(code, p=None):
    """その言語で引く辞書（重ねた後・日本語の既定の文は入らない）"""
    d = {}
    for f in reversed(layers(code, p)):
        pk = _read(f)
        if pk:
            d.update(pk['values'])
    return d


def _key(p):
    cp = cfg_path(p)
    try:
        st = cp.stat()
        cs = (st.st_mtime_ns, st.st_size)
    except OSError:
        cs = None
    return (str(cp), cs, os.environ.get(ENV) or '', _sig(user_dir(p)), _sig(BUNDLED))


def _memo_id(p):
    """確かめ直しを省いてよいかの鍵（ファイルに触らずに決まる物だけ: 設定の場所の元・AUTOMAP_LANG）"""
    if p is not None:
        src = str(p)
    elif _source:
        src = str(_source())
    else:
        src = os.environ.get('AUTOMAP_CONFIG') or ''
    return src, os.environ.get(ENV) or ''


def state(p=None):
    """(今の言語, 引く辞書)。設定・パックのファイルが変わった時だけ作り直す。ファイルが変わったかの確かめ（設定の stat・パックのフォルダ 2 つ）は
    1 回 1ms ほどかかるので、同じ設定の場所・同じ AUTOMAP_LANG で続けて呼ぶ間は MEMO_SEC ごとに 1 回だけ（T を何十回も呼ぶ受け口・報告のため）。
    言語を選ぶ・パックを入れる（choose・install・template・forget）はすぐ確かめ直させる"""
    mid = _memo_id(p)
    if MEMO_SEC:
        with _lock:
            if _state['key'] is not None and _memo['id'] == mid and time.monotonic() < _memo['until']:
                return _state['lang'], _state['dict']
    k = _key(p)
    with _lock:
        if _state['key'] == k:
            _memo.update(id=mid, until=time.monotonic() + MEMO_SEC)
            return _state['lang'], _state['dict']
    code = current(p)
    d = merged(code, p)
    with _lock:
        _state.update(key=k, lang=code, dict=d)
        _memo.update(id=mid, until=time.monotonic() + MEMO_SEC)
    return code, d


def recheck():
    """次の state で、ファイルが変わったかを必ず確かめ直させる（設定・パックを書いた直後）"""
    with _lock:
        _memo.update(id=None, until=0.0)


def lang(p=None):
    return state(p)[0]


def child_env(env=None, p=None):
    """別のプロセス（作り直し・取り込み・展開の compose 等）へ渡す環境変数: 今の言語を AUTOMAP_LANG に入れる（子は設定・パックを読み直さずに
    同じ言語で書く・作った名前の字 namewords.ui_lang も）。env＝元の環境変数（無ければ今の os.environ）→ 写し"""
    e = dict(os.environ if env is None else env)
    e[ENV] = lang(p)
    return e


def cli_lang(p=None):
    """コマンド（python -m automap compose・python -m automap.new_project）を AUTOMAP_LANG 無しで動かした時の言語: 設定で言語を選んで
    あればそれ・自動（選んでいない）なら日本語（OS の表示言語によって書く字が変わらない＝前と 1 バイトも同じ答え）。アプリが起こす
    プロセスはいつも AUTOMAP_LANG を受け取る（child_env）"""
    s = setting(p)
    return s if s != AUTO and available(s, p) else JA


def fill(s, vars):
    """{name} を値に（1 回で・値の中の {…} は読み直さない・知らない穴はそのまま）"""
    if not vars:
        return s
    return HOLE_RE.sub(lambda m: str(vars[m.group(1)]) if m.group(1) in vars else m.group(0), s)


def T(key, default, **vars):
    """サーバーの文: 今の言語の訳（無ければコードの日本語の既定の文）。穴は {name}＝T(key, default, name=値)"""
    try:
        s = state()[1].get(key) or default
    except Exception:   # noqa: BLE001  （訳が読めなくても日本語で動く）
        s = default
    return fill(s, vars)


def Tk(key, default, **vars):
    """T と同じ（キーを変数で渡す所＝tools/i18n/langcheck.py は拾わない）。キーと既定の文を別の場所（音を分ける部品の道具
    tools/sep_install.py の TEXT＝langcheck が拾う）に持つ文を訳す時だけ使う（app/setup.py の _tr）"""
    return T(key, default, **vars)


# ---- 一覧・選ぶ・入れる・ひな形（app/langpack.py の受け口） ----

def listing(p=None):
    """選べる言語の一覧（日本語・同梱・利用者のパック）→ [{code, name, author, for, translated, total, bundled, user, problems, error}]"""
    cat = catalog()
    total = len(cat)
    out = [{'code': JA, 'name': JA_NAME, 'author': None, 'for': None, 'translated': total, 'total': total, 'bundled': True,
            'user': JA in user(p), 'problems': 0, 'error': None, 'builtin': True}]
    codes = sorted(set(bundled()) | set(user(p)))
    for code in codes:
        if code == JA:
            continue
        vals, meta, probs, errs = own(code, p)
        out.append({'code': code, 'name': meta.get('lang.name') or code, 'author': meta.get('lang.author'), 'for': meta.get('lang.for'),
                    'translated': sum(1 for k in vals if k in cat), 'total': total, 'bundled': code in bundled(), 'user': code in user(p),
                    'problems': probs, 'error': errs[0] if errs else None})
    return out


def status(p=None):
    code, _ = state(p)
    return {'lang': code, 'setting': setting(p), 'env': os.environ.get(ENV) or None, 'os': os_lang(), 'list': listing(p),
            'dir': str(user_dir(p))}


def choose(code, p=None):
    """設定の lang を書く（'auto'＝自動に戻す）→ status"""
    code = str(code or AUTO)
    if code != AUTO:
        if not CODE_RE.fullmatch(code) or not available(code, p):
            raise ValueError(T('srv.lang.noPack', 'その言語のパックがありません: {lang}', lang=code[:40]))
    config.update({'lang': None if code == AUTO else code}, cfg_path(p))
    recheck()
    return status(p)


def install(src, p=None):
    """パックのファイル（この PC の場所）を利用者の置き場へ入れる（同じ記号の物は置き換える）→ {code, name, translated, total, problems, replaced}。
    場所はファイルに触る前に確かめる（ネットワークの場所＝UNC は断る・名前の形・大きさ）。中身は parse と同じ決まりで確かめてから写す"""
    s = str(src or '').strip().strip('"').strip()
    if not s:
        raise ValueError(T('srv.lang.noFile', 'ファイルを選んでください'))
    if s.startswith(('\\\\', '//')):
        raise ValueError(T('srv.lang.unc', '言語パックはこの PC のドライブに置いてください（ネットワークの場所は使えません）'))
    f = Path(s)
    code = check_name(f.name)
    if code is None:
        raise ValueError(T('srv.lang.badName', 'ファイルの名前は、言語を表す英数字の名前にしてください（例 ko.json・zh-Hant.json・使える字は英数字と - _）: {name}',
                           name=f.name[:80]))
    if not f.is_absolute() or not f.is_file():
        raise ValueError(T('srv.lang.notFound', 'ファイルが見つかりません: {path}', path=s[:300]))
    if f.stat().st_size > MAX_FILE:
        raise ValueError(T('srv.lang.tooBig', 'ファイルが大きすぎます（{mb}MB まで）', mb=MAX_FILE // (1024 * 1024)))
    raw = f.read_bytes()
    pk = parse(raw)
    if pk['error']:
        raise ValueError(T('srv.lang.notPack', '言語パックの形ではありません（このアプリの言語パックの JSON ではない）'))
    cat = catalog()
    n = sum(1 for k in pk['values'] if k in cat)
    if not n and not pk['meta']:
        raise ValueError(T('srv.lang.empty', 'このアプリの訳が 1 つも入っていません'))
    d = user_dir(p)
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f'{code}.json'
    replaced = dst.exists()
    tmp = dst.with_name(dst.name + '.tmp')
    tmp.write_bytes(raw)
    os.replace(tmp, dst)
    recheck()
    return {'code': code, 'name': pk['meta'].get('lang.name') or code, 'translated': n, 'total': len(cat),
            'problems': len(pk['problems']), 'replaced': replaced}


def template(code=None, p=None):
    """訳す人に渡すひな形（パックと同じ形の 1 つの JSON）を利用者の置き場に書く → {path, keys}。
    キーごとに直前に注釈の行 "//<キー>": "ja: <日本語> ｜ en: <英語>" を置き、値は選んだ言語の今の訳か空（注釈のキーと空の値は読み飛ばす
    ＝そのままパックとして読める）。名前は template.<記号>.json（点が 2 つ＝パックとしては読まない・訳したら <記号>.json に名前を変える）"""
    from automap import version
    code = code or lang(p)
    if not CODE_RE.fullmatch(str(code)):
        raise ValueError(T('srv.lang.noPack', 'その言語のパックがありません: {lang}', lang=str(code)[:40]))
    cat = catalog()
    en, _, _, _ = own(EN, p)
    vals, meta, _, _ = own(code, p)
    doc = {
        '//about': 'Auto Note Plotter language pack template / 言語パックのひな形',
        '//howto': ('Fill in the empty values in your language, rename this file to <code>.json (e.g. ko.json) and install it from '
                    '"Setup" > "6. Language". Lines starting with // are notes. Do not use the "<" character. '
                    'Keep {name} placeholders and {b}...{/b} marks as they are. ／ 空の値を訳して、名前を <記号>.json（例 ko.json）に変え、'
                    '「準備と設定」の「言語」からインストールします。// で始まる行は注釈。「<」は使えません。{name} の穴と {b}…{/b} の印はそのまま残します。'),
        'lang.name': meta.get('lang.name', '' if code != EN else 'English'),
        'lang.author': meta.get('lang.author', ''),
        'lang.for': version.VERSION,
    }
    for k in sorted(cat):
        doc['//' + k] = f'ja: {cat[k]} ｜ en: {en.get(k, "")}'
        doc[k] = vals.get(k, '')
    d = user_dir(p)
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f'template.{code}.json'
    tmp = dst.with_name(dst.name + '.tmp')
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(tmp, dst)
    return {'path': str(dst), 'keys': len(cat)}


def forget():
    """覚えた物を捨てる（テスト用）"""
    with _lock:
        _packs.clear()
        _state.update(key=None, lang=JA, dict={})
        _memo.update(id=None, until=0.0)
