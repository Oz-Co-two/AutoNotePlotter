# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""NLM の .nlmf の名前（クリップ名・マーカー名）に書く・名前から読む「字の約束」（2026-12-05・多言語の準備）。

日本語を打てない人のために、日本語の字（固定・ここから・ドラム・※）に英数字の別名を足した。読む側はどの言語の画面でもいつも両方を受け、
書く側は画面の言語で 2 通りに書き分ける（日本語の時は前と 1 バイトも変えない）。書く字は言語パックから取らずここの定数
（外の言語パックの数だけ読む字が増えると、読む側の決まりが閉じない）。詳しくは docs/開発メモ/意思入れと作り直し.md の
「名前の字の約束と英数字の別名」。

| 約束 | 日本語の字 | 別名 |
|---|---|---|
| クリップを残す | 名前に「固定」を含む | タグ `#keep` |
| ここから後ろだけ作り直す（マーカー） | 名前に「ここから」を含む | タグ `#fromhere`・`#from-here` |
| ドラムと楽器に打つ（マーカー） | 区切った一語の「ドラム」 | タグ `#drums`・`#drum` |
| 歌（マーカー・前の印の範囲を終わらせる） | 区切った一語の「歌」 | タグ `#vocals`・`#vocal` |
| 抑える（マーカー・効きは除いた） | 区切った一語の「静」 | 無し |
| 盛り上げる（マーカー・効きは除いた） | 名前に「★」を含む | 無し |
| 人のコメント（マーカー） | 前後の空白を除いた名前の頭が「※」 | 頭が `//` |
| 作ったクリップの名前の頭 | 「自動」 | `Auto`（後ろが空白か終わり） |
| サビ（区間の名前） | 「サビ」を含む | 単語の `chorus`（Pre-chorus を除く） |

言葉の印（ドラム・歌・静・2026-12-05）は、名前全体がそれだけか、空白（全角も）・記号（SEPS）・★・「ここから」・別名のタグで区切られた
一語の時だけ印とみる（「サビ ドラム」「サビ・ドラム」「サビ（ドラム）」「★ドラム」）。別の言葉の一部（ドラムソロ・歌い出し・静か・歌詞・
ドラムなし・ドラムサビ）は印とみず、名前をそのまま区間の名前にする（前は含むで見ていて、「静か」が区間「か」＋静になった）。
印と読まなかった物は unread_marks が返す（compose の報告の 1 行）。区切って書いた時に残る空の括弧・余った区切りは区間の名前から除く。
★（含む）・※（頭）・ここから（含む）・クリップ名の固定（含む）は前のまま。

別名の見分け方: 比べる前に NFKC と casefold（全角の「＃ＫＥＥＰ」・大文字も通す）・`#語` のタグは前後が語の続き（\\w）でない時だけ当てる
（block・clock・keeper・prefixed・#drumroll には当たらない）・名前のどこにあってもよい・当たったタグは区間の名前から外す（日本語の字と同じ扱い）。
★・静（効きは除いた）には別名を足さない。

軽い部品（標準ライブラリだけ・アプリのサーバー・versions.py が頭で読む）。
"""
import os
import re
import unicodedata

_CODE_RE = re.compile(r'[A-Za-z0-9_-]{1,32}')


def ui_lang():
    """今の画面の言語の記号（'ja' かそれ以外・2026-12-05 に言語の土台 automap/i18n.py につないだ）。書く字を言語で変える所は全部ここを通す
    （テストは引数 lang か、この関数の差し替えで 'en' の道を確かめる）。
    - 環境変数 AUTOMAP_LANG があればそれ（アプリが起こす別のプロセス＝作り直し・取り込み・展開は i18n.child_env で今の画面の言語を受け取る＝
      子のプロセスで設定・パックを読み直して違う答えにならないように、パックがあるかは見ない）。
    - 無ければ i18n.lang()（アプリのサーバーの中＝設定の lang・自動は OS の表示言語）。コマンド（python -m automap）は main が先に
      AUTOMAP_LANG を決める（i18n.cli_lang＝設定で選んだ言語・自動なら日本語）。
    i18n は使う時に読む（このモジュールは軽い部品のまま）"""
    env = os.environ.get('AUTOMAP_LANG') or ''
    if env and env != 'auto' and _CODE_RE.fullmatch(env):
        return env
    try:
        from automap import i18n
        return i18n.lang()
    except Exception:   # noqa: BLE001  （言語が分からなくても日本語で書く＝前と同じ）
        return 'ja'


def is_ja(lang=None):
    return str(ui_lang() if lang is None else lang).lower().startswith('ja')


# ---- 日本語の字（前のまま） ----
APP_LABEL = '自動'   # 作ったクリップの名前の頭（日本語の画面で書く字）
KEEP_WORD = '固定'   # クリップの名前に入れると、作り直しでも残す
TAGS = ('★', '静', 'ドラム', '歌', 'ここから')   # マーカーの名前に入れる人の書き込み（区間は切らない）。ここから＝その拍から後ろだけ作り直す
WORDS = ('静', 'ドラム', '歌')   # 言葉の印（区切った一語の時だけ・TAGS の一部）
SUBSTR = ('★', 'ここから')   # 含むで見る印（前のまま）
COMMENT = '※'   # マーカーの名前の頭＝人のコメント（区間を切らない・報告に出す）
OPEN, CLOSE = '(（[［「【『〔〈《', ')）]］」】』〕〉》'
SEPS = '・、，,/／＋+-－_＿:：|｜;；。.~〜～!！?？&＆=＝*＊' + OPEN + CLOSE   # 言葉の印を区切る記号（ほかに空白・★）

# ---- 別名（英数字・どの言語の画面でもいつも受ける） ----
APP_LABEL_EN = 'Auto'   # 日本語でない画面で書く作ったクリップの名前の頭
KEEP_TAG = '#keep'      # 日本語でない画面で「区間を固定」が足す字
COMMENT_EN = '//'
ALIASES = {'ドラム': ('drums', 'drum'), '歌': ('vocals', 'vocal'), 'ここから': ('fromhere', 'from-here')}   # マーカーのタグ（# の後ろの語）→ 日本語の字
SECTION_EN = {'イントロ': 'Intro', 'Aメロ': 'Verse', 'Bメロ': 'Pre-chorus', 'サビ': 'Chorus', '間奏': 'Interlude', 'Cメロ': 'Bridge',
              'アウトロ': 'Outro'}   # 解析の区間の名前 → NLM の英語の画面の名前（NLM の js/analysis/song-analysis.js の AUTO_NAMES と lang/en.json の ana.nm.*）


def _tag_re(words):
    alt = '|'.join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return re.compile(rf'(?<![\w#])#(?:{alt})(?![\w-])')


_KEEP_RE = _tag_re(['keep'])
_ALIAS_RE = _tag_re([w for ws in ALIASES.values() for w in ws])
_ALIAS_OF = {w: k for k, ws in ALIASES.items() for w in ws}
_AUTO_RE = re.compile(r'auto(?:\s|$)')
_CHORUS_RE = re.compile(r'(?<![\w-])chorus(?![^\W\d])')   # 単語の chorus（Chorus 2・Chorus2・Last chorus）。Pre-chorus・choruses は除く


def _fold(s):
    """一字ずつ NFKC と casefold → (畳んだ文字列, 畳んだ字ごとの元の位置)。元の名前から当たった所だけを外すため一字ずつ畳む"""
    out, pos = [], []
    for i, c in enumerate(s):
        f = unicodedata.normalize('NFKC', c).casefold()
        out.append(f)
        pos += [i] * len(f)
    return ''.join(out), pos


def _cut(s, spans, rep=''):
    for a, b in sorted(spans, reverse=True):
        s = s[:a] + rep + s[b:]
    return s


def _spans(rx, s):
    f, pos = _fold(s)
    return [(pos[m.start()], pos[m.end() - 1] + 1, m.group(0)[1:]) for m in rx.finditer(f)]


# ---- 読む ----

def is_comment(name):
    """マーカーの名前が人のコメントか（前後の空白を除いた頭が「※」か「//」・全角の「／／」も）"""
    s = str(name or '').strip()
    return s.startswith(COMMENT) or unicodedata.normalize('NFKC', s).strip().startswith(COMMENT_EN)


_PH = '\x00'   # 外した印の跡（区切りとして数える）
_EMPTY_RE = re.compile('[' + re.escape(OPEN) + r'][\s' + re.escape(SEPS.translate({ord(c): None for c in OPEN + CLOSE})) + ']*['
                       + re.escape(CLOSE) + ']')


def _is_sep(c):
    return c.isspace() or c in SEPS


def _pieces(s):
    """名前 → [('w', 語) | ('s', 区切りの続き) | ('x', '')（外した印の跡）]"""
    out = []
    for c in s:
        k = 'x' if c == _PH else 's' if _is_sep(c) else 'w'
        if k != 'x' and out and out[-1][0] == k:
            out[-1] = (k, out[-1][1] + c)
        else:
            out.append((k, '' if k == 'x' else c))
    return out


def _drop_empty(s):
    """空の括弧（中が空白・区切りだけ）を除く（入れ子も）"""
    while True:
        t = _EMPTY_RE.sub('', s)
        if t == s:
            return s
        s = t


def _gap(items, keep=None):
    """語と語の間（keep＝None）・頭（keep＝開き括弧）・終わり（keep＝閉じ括弧）の区切り。印を外した所だけ直す（空の括弧・余った区切りを除く）"""
    text = ''.join(t for k, t in items if k == 's')
    if not any(k == 'x' for k, _ in items):
        return text
    text = _drop_empty(text)
    if keep is not None:
        return ''.join(c for c in text if c in keep)   # 頭・終わり: 残った語の括弧だけ
    if not text.strip():
        return ' ' if text else ''
    return re.sub(r'([^\s])(?:\s*\1)+', r'\1', re.sub(r'\s+', ' ', text))   # 「A・ドラム・B」→「A・B」


def _split_marker(name):
    """コメントでない名前 → (区間の名前, 書き込みの集まり, 印と読まなかった言葉の集まり)"""
    s, got = name, set()
    for t in SUBSTR:   # ★・ここから（含む・前のまま）
        if t in s:
            got.add(t)
            s = s.replace(t, _PH)
    sp = _spans(_ALIAS_RE, s)   # 別名のタグ
    if sp:
        got |= {_ALIAS_OF[w] for _, _, w in sp}
        s = _cut(s, [(a, b) for a, b, _ in sp], _PH)
    items = _pieces(s)
    unread = set()
    for i, (k, t) in enumerate(items):
        if k == 'w' and t in WORDS:   # 言葉の印（区切った一語）
            got.add(t)
            items[i] = ('x', '')
        elif k == 'w':
            unread |= {w for w in WORDS if w in t}
    if not any(k == 'x' for k, _ in items):
        return name, got, unread
    ws = [i for i, (k, _) in enumerate(items) if k == 'w']
    if not ws:
        return '', got, unread
    out = [_gap(items[:ws[0]], OPEN)]
    for a, b in zip(ws, ws[1:]):
        out += [items[a][1], _gap(items[a + 1:b])]
    out += [items[ws[-1]][1], _gap(items[ws[-1] + 1:], CLOSE)]
    return ''.join(out).strip(), got, unread


def parse_marker(name):
    """マーカーの名前 → (区間の名前（書き込みだけなら ''）, [書き込み])。例: '★サビ' → ('サビ', ['★'])・'ドラム' → ('', ['ドラム'])・
    'サビ（ドラム）' → ('サビ', ['ドラム'])・'ドラムソロ' → ('ドラムソロ', [])・'Chorus #drums' → ('Chorus', ['ドラム'])。
    「※」「//」で始まる名前は人のコメント（区間を切らない・報告に出す）→ ('', [名前])。書き込みは日本語の字と別名のタグを同じ字に
    そろえ、TAGS の順に並べる"""
    name = str(name or '').strip()
    if is_comment(name):
        return '', [name]
    nm, got, _ = _split_marker(name)
    return nm, [t for t in TAGS if t in got]


def unread_marks(markers):
    """言葉の印（ドラム・歌・静）を含むのに印と読まなかったマーカー（別の言葉の一部・ドラムソロ等）→ [(拍, 名前, [言葉])]（拍の順）。
    compose の報告の 1 行（印にしたい時は区切って書く、という案内）"""
    out = []
    for m in markers or []:
        if not isinstance(m, dict) or not isinstance(m.get('beat'), (int, float)) or isinstance(m.get('beat'), bool):
            continue
        name = str(m.get('name') or '').strip()
        if is_comment(name):
            continue
        ws = _split_marker(name)[2]
        if ws:
            out.append((float(m['beat']), name, [w for w in WORDS if w in ws]))
    return sorted(out, key=lambda r: r[0])


def regen_from(markers):
    """「ここから」（#fromhere）のマーカーの拍（一番前の物・無ければ None）。その拍より前は結果のファイルのまま残し、後ろだけ作り直す。
    作る側（rhythm.regen_from）とアプリ（versions._marker_from）の 1 か所"""
    bs = [float(m['beat']) for m in markers or [] if isinstance(m, dict) and isinstance(m.get('beat'), (int, float))
          and not isinstance(m.get('beat'), bool) and 'ここから' in parse_marker(m.get('name'))[1]]
    return min(bs) if bs else None


def has_keep(label):
    """クリップの名前に「固定」か #keep がある（作ったクリップを作り直しでも残す）"""
    s = str(label or '')
    return KEEP_WORD in s or bool(_KEEP_RE.search(_fold(s)[0]))


def is_app_label(label):
    """作ったクリップの名前の頭（「自動」か Auto＋空白・終わり）。id の条件は nlmf.is_app_clip が別に見る"""
    s = str(label or '')
    return s.startswith(APP_LABEL) or bool(_AUTO_RE.match(_fold(s)[0]))


def is_chorus(name):
    """区間の名前がサビか（「サビ」を含む・単語の chorus）"""
    s = str(name or '')
    return 'サビ' in s or bool(_CHORUS_RE.search(_fold(s)[0]))


# ---- 書く ----

def app_label(lang=None):
    """作ったクリップの名前の頭（日本語の画面＝「自動」・ほか＝Auto）"""
    return APP_LABEL if is_ja(lang) else APP_LABEL_EN


def keep_word(lang=None):
    """「区間を固定」がクリップの名前に足す字（日本語の画面＝「固定」・ほか＝#keep）"""
    return KEEP_WORD if is_ja(lang) else KEEP_TAG


def section_name(name, lang=None):
    """解析の区間の名前 → マーカーに書く名前（日本語の画面＝そのまま・ほか＝NLM の英語の画面と同じ名前・表に無い名前はそのまま）"""
    return name if is_ja(lang) else SECTION_EN.get(name, name)


def drop_keep(name):
    """マーカーの名前から作ったクリップの名前を作る時に、固定の字（「固定」・#keep）だけを外す（入ったまま写すと、次の作り直しで
    作ったクリップが「固定」扱いで残ってしまった）。無ければ名前をそのまま返す（ほかの字は変えない）"""
    s = str(name or '')
    sp = _spans(_KEEP_RE, s)
    if not sp and KEEP_WORD not in s:
        return s
    s = _cut(s, [(a, b) for a, b, _ in sp]).replace(KEEP_WORD, '')
    return re.sub(r'\s{2,}', ' ', s).strip()
