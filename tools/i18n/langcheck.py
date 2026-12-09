# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""多言語の確かめの道具（docs/開発メモ/多言語.md・2026-12-05）。

コードから訳のキーと日本語の既定の文を全部拾って lang/ja.json を作り、英語（lang/en.json）と突き合わせる:
  - 拾う所: 画面の JS（app/static/js/ の、./i18n.js から読み込んでいるファイル）の t・tf・th・index.html の data-i18n（字）・data-i18n-t（title）・
    data-i18n-ph（placeholder）・Python（app/・automap/ の、automap.i18n の T を読み込んでいるファイル）の T・MIT の道具（tools/sep_install.py）の
    文の表 TEXT（英語も表が元＝--write で lang/en.json へ写す）。
    キーと既定の文は文字のまま書く（変数・足し算は拾えない＝落とす）。
  - 落とす物: 同じキーで違う既定の文・キーの形（英数字と点）・既定の文や英語に '<'・en.json に足りない／余るキー・穴 {name} の食い違い・
    飾りの印（{b}…{/b} 等）の対が合わない・lang/ja.json がコードと違う（--write で作り直す）。
  - 見直し: 英語を確かめた時の日本語の控え（lang/checked/en.json）と今の日本語が違うキー＝英語の見直しが要る（--review で一覧・確かめたら
    --mark-checked で控えを今の日本語に）。見直しが残っているとテスト（tests/test_i18n.py）が落ちる。

使い方（リポジトリの頭で）:
  python tools/i18n/langcheck.py                 確かめる（問題があれば一覧と終了コード 1）
  python tools/i18n/langcheck.py --write         lang/ja.json をコードから作り直してから確かめる
  python tools/i18n/langcheck.py --review        英語の見直しが要るキー（日本語の前と今・今の英語）
  python tools/i18n/langcheck.py --missing       en.json に足りないキー（日本語つきの JSON の形で）
  python tools/i18n/langcheck.py --mark-checked [キー ...]   英語を確かめた（キーを書かなければ全部）＝控えを今の日本語に
標準の部品だけ（automap を読み込まない）。
"""
import argparse
import ast
import html.parser
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LANG = ROOT / 'lang'
CHECKED = LANG / 'checked'
JS_DIR = ROOT / 'app' / 'static' / 'js'
HTML_FILES = (ROOT / 'app' / 'static' / 'index.html',)
# 文の表を自分で持つ MIT の道具（本体を読み込めない＝T を使えない・2026-12-05）: TEXT = {キー: (日本語, 英語)}。アプリが訳し直す文だけ拾う
# （sep.cli. の頭＝コマンドで動かした時だけ出る文は拾わない）。英語は道具の表が元＝lang/en.json はその写し（--write で写す・違えば落とす）
TOOL_FILES = (ROOT / 'tools' / 'sep_install.py',)
TOOL_SKIP = ('sep.cli.',)
PY_DIRS = (ROOT / 'app', ROOT / 'automap')
PY_SKIP = ('song_analysis',)          # 写したコード（触らない）
KEY_RE = re.compile(r'[A-Za-z0-9.]{1,120}')
HOLE_RE = re.compile(r'\{(/?[A-Za-z0-9_]+)\}')
PAIRS = ('b', 'i', 'small', 'code', 'sub', 'bad', 'ok')   # js/i18n-boot.js の印と同じ
SINGLES = ('br',)
MARKS = set(PAIRS) | set(SINGLES) | {'/' + m for m in PAIRS}
RESERVED = ('lang.name', 'lang.author', 'lang.for')
JS_CALLS = ('t', 'tf', 'th')


# ---- JS を字句に分ける（文字・注釈・正規表現・テンプレートを見分ける） ----

PUNCT_BEFORE_REGEX = set('(,=:[!&|?{};+-*%~^<>') | {None}
KEYWORDS_BEFORE_REGEX = {'return', 'typeof', 'case', 'do', 'else', 'in', 'of', 'new', 'delete', 'void', 'throw', 'yield', 'await'}
ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', 'b': '\b', 'f': '\f', 'v': '\v', '0': '\0'}


def _string(s, i, q):
    """s[i] が引用符 q → (値, 終わりの次)"""
    out, i = [], i + 1
    while i < len(s):
        c = s[i]
        if c == '\\':
            n = s[i + 1]
            if n == 'u':
                if s[i + 2] == '{':
                    j = s.index('}', i)
                    out.append(chr(int(s[i + 3:j], 16)))
                    i = j + 1
                else:
                    out.append(chr(int(s[i + 2:i + 6], 16)))
                    i += 6
                continue
            if n == 'x':
                out.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
                continue
            if n in '\r\n':   # 行の続き
                i += 2 + (n == '\r' and s[i + 2:i + 3] == '\n')
                continue
            out.append(ESCAPES.get(n, n))
            i += 2
            continue
        if c == q:
            return ''.join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError('閉じていない文字')


def tokens(s):
    """JS → [(種類, 値, 位置)]。種類: 'str'（文字・${} の無いテンプレート）・'tpl'（${} のあるテンプレート）・'id'・'p'（記号）"""
    out = []
    i, n = 0, len(s)
    prev = None

    def regex_ok():
        if prev is None:
            return True
        k, v = prev
        return (k == 'p' and v in PUNCT_BEFORE_REGEX and v not in (')', ']', '}')) or (k == 'id' and v in KEYWORDS_BEFORE_REGEX)

    def template(i):
        """s[i] == '`' → (値か None（${} がある）, 終わりの次)"""
        out_, i, dyn = [], i + 1, False
        while i < n:
            c = s[i]
            if c == '\\':
                v, _ = _string('"' + s[i:i + 2] + '"', 0, '"') if s[i + 1] not in 'ux' else (s[i:i + 2], 0)
                out_.append(v)
                i += 2
                continue
            if c == '`':
                return (None if dyn else ''.join(out_)), i + 1
            if c == '$' and s[i + 1:i + 2] == '{':
                dyn = True
                i = expr(i + 2)
                continue
            out_.append(c)
            i += 1
        raise ValueError('閉じていないテンプレート')

    def expr(i):
        """${ の中 → 対の } の次（中の字句も out に足す＝呼び出しも拾う）"""
        nonlocal prev
        depth = 0
        while i < n:
            j, tok = step(i)
            if tok and tok[0] == 'p' and tok[1] == '{':
                depth += 1
            elif tok and tok[0] == 'p' and tok[1] == '}':
                if depth == 0:
                    return j
                depth -= 1
            i = j
        raise ValueError('閉じていない ${')

    def step(i):
        nonlocal prev
        c = s[i]
        if c in ' \t\r\n':
            return i + 1, None
        if s.startswith('//', i):
            j = s.find('\n', i)
            return (n if j < 0 else j), None
        if s.startswith('/*', i):
            j = s.find('*/', i + 2)
            return (n if j < 0 else j + 2), None
        if c in '\'"':
            v, j = _string(s, i, c)
            tok = ('str', v, i)
        elif c == '`':
            v, j = template(i)
            tok = ('str', v, i) if v is not None else ('tpl', None, i)
        elif c == '/' and regex_ok():
            j, cls = i + 1, False
            while j < n:
                d = s[j]
                if d == '\\':
                    j += 2
                    continue
                if d == '[':
                    cls = True
                elif d == ']':
                    cls = False
                elif d == '/' and not cls:
                    break
                elif d == '\n':
                    raise ValueError(f'正規表現が読めない（{i}）')
                j += 1
            j += 1
            while j < n and (s[j].isalnum()):
                j += 1
            tok = ('p', 're', i)
        elif c.isalpha() or c in '_$':
            j = i
            while j < n and (s[j].isalnum() or s[j] in '_$'):
                j += 1
            tok = ('id', s[i:j], i)
        elif c.isdigit():
            j = i
            while j < n and (s[j].isalnum() or s[j] in '._'):
                j += 1
            tok = ('id', s[i:j], i)
        else:
            j = i + 1
            tok = ('p', c, i)
        out.append(tok)
        prev = (tok[0], tok[1])
        return j, tok

    while i < n:
        i, _ = step(i)
    return out


def js_entries(path, root=ROOT):
    """JS のファイル → ([(キー, 既定の文, 呼び方, 行)], [問題])。./i18n.js を読み込んでいないファイルは拾わない"""
    s = path.read_text(encoding='utf-8')
    if "from './i18n.js'" not in s:
        return [], []
    line = lambda pos: s.count('\n', 0, pos) + 1   # noqa: E731
    toks = tokens(s)
    got, bad = [], []
    for k, tok in enumerate(toks):
        if tok[0] != 'id' or tok[1] not in JS_CALLS:
            continue
        if k and toks[k - 1][0] == 'p' and toks[k - 1][1] == '.':
            continue
        if k + 1 >= len(toks) or toks[k + 1][:2] != ('p', '('):
            continue
        if k and toks[k - 1][0] == 'id' and toks[k - 1][1] in ('function', 'const', 'let', 'var'):
            continue
        a, c, d = (toks[k + 2] if k + 2 < len(toks) else None), (toks[k + 3] if k + 3 < len(toks) else None), (toks[k + 4] if k + 4 < len(toks) else None)
        e = toks[k + 5] if k + 5 < len(toks) else None
        ok = a and a[0] == 'str' and c and c[:2] == ('p', ',') and d and d[0] == 'str' and e and e[0] == 'p' and e[1] in (',', ')')
        if not ok:
            bad.append(f'{path.relative_to(root).as_posix()}:{line(tok[2])}: {tok[1]}() のキーと既定の文は文字のまま書く')
            continue
        got.append((a[1], d[1], tok[1], line(tok[2])))
    return got, bad


# ---- HTML ----

class _HtmlKeys(html.parser.HTMLParser):
    VOID = {'br', 'input', 'img', 'meta', 'link', 'hr', 'wbr', 'source', 'area', 'col', 'embed', 'param', 'track'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.got, self.bad = [], []
        self.open = []     # [(タグ, キー, [字], 子があったか, 行)]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        line = self.getpos()[0]
        for cur in self.open:
            cur[3] = True
        if 'data-i18n-t' in a:
            self.got.append((a['data-i18n-t'], a.get('title') or '', 'title', line))
        if 'data-i18n-ph' in a:
            self.got.append((a['data-i18n-ph'], a.get('placeholder') or '', 'ph', line))
        if tag in self.VOID:
            if 'data-i18n' in a:
                self.bad.append(f'index.html:{line}: data-i18n は中に字を書く要素に付ける（{tag}）')
            return
        self.open.append([tag, a.get('data-i18n'), [], False, line])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID and self.open:
            self.handle_endtag(tag)

    def handle_data(self, data):
        for cur in self.open:
            if cur[1]:
                cur[2].append(data)

    def handle_endtag(self, tag):
        while self.open:
            t, key, text, child, line = self.open.pop()
            if key:
                if child:
                    self.bad.append(f'index.html:{line}: data-i18n（{key}）の要素の中に別の要素がある（字だけを包む span に付ける）')
                else:
                    self.got.append((key, re.sub(r'\s+', ' ', ''.join(text)).strip(), 'text', line))
            if t == tag:
                break


def html_entries(path):
    p = _HtmlKeys()
    p.feed(path.read_text(encoding='utf-8'))
    p.close()
    return [(k, d, kind, line) for k, d, kind, line in p.got], p.bad


# ---- Python ----

def py_entries(path, root=ROOT):
    s = path.read_text(encoding='utf-8')
    if 'automap.i18n import T' not in s and 'from .i18n import T' not in s and 'from automap import i18n' not in s and path.name != 'i18n.py':
        return [], []
    got, bad = [], []
    rel = path.relative_to(root).as_posix()
    for node in ast.walk(ast.parse(s)):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == 'i18n' else None
        if name != 'T':
            continue
        a = node.args
        if len(a) < 2 or not all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in a[:2]):
            if path.name == 'i18n.py' and isinstance(f, ast.Name) and a and not isinstance(a[0], ast.Constant):
                continue   # T の中身（キーを受け取って引く所）
            bad.append(f'{rel}:{node.lineno}: T() のキーと既定の文は文字のまま書く')
            continue
        got.append((a[0].value, a[1].value, 'T', node.lineno))
    return got, bad


def tool_entries(path, root=ROOT):
    """道具の TEXT → ([(キー, 日本語, 'tool', 行)], {キー: 英語}, [問題])"""
    got, en, bad = [], {}, []
    rel = path.relative_to(root).as_posix()
    if not path.is_file():
        return got, en, bad
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if not (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'TEXT' for t in node.targets)
                and isinstance(node.value, ast.Dict)):
            continue
        for k, v in zip(node.value.keys, node.value.values):
            if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
                bad.append(f'{rel}:{node.lineno}: TEXT のキーは文字のまま書く')
                continue
            if k.value.startswith(TOOL_SKIP):
                continue
            if not (isinstance(v, ast.Tuple) and len(v.elts) == 2 and all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in v.elts)):
                bad.append(f'{rel}:{k.lineno}: TEXT の値は（日本語, 英語）の字の組: {k.value}')
                continue
            got.append((k.value, v.elts[0].value, 'tool', k.lineno))
            en[k.value] = v.elts[1].value
    return got, en, bad


def tool_en(root=ROOT):
    """道具の表の英語 {キー: 英語}"""
    out = {}
    for f in TOOL_FILES:
        out.update(tool_entries(root / f.relative_to(ROOT), root)[1])
    return out


# ---- 集める・確かめる ----

def collect(root=ROOT):
    """→ ({キー: {'ja': 既定の文, 'kinds': {呼び方}, 'at': [場所]}}, [問題])"""
    entries, bad = [], []
    for f in sorted((root / 'app' / 'static' / 'js').glob('*.js')):
        g, b = js_entries(f, root)
        entries += [(k, d, kind, f'{f.relative_to(root).as_posix()}:{ln}') for k, d, kind, ln in g]
        bad += b
    for f in HTML_FILES:
        f = root / f.relative_to(ROOT)
        g, b = html_entries(f)
        entries += [(k, d, kind, f'{f.relative_to(root).as_posix()}:{ln}') for k, d, kind, ln in g]
        bad += b
    for d in PY_DIRS:
        d = root / d.relative_to(ROOT)
        for f in sorted(d.rglob('*.py')):
            if any(x in f.parts for x in PY_SKIP) or '__pycache__' in f.parts:
                continue
            g, b = py_entries(f, root)
            entries += [(k, dd, kind, f'{f.relative_to(root).as_posix()}:{ln}') for k, dd, kind, ln in g]
            bad += b
    for f in TOOL_FILES:
        f = root / f.relative_to(ROOT)
        g, _, b = tool_entries(f, root)
        entries += [(k, dd, kind, f'{f.relative_to(root).as_posix()}:{ln}') for k, dd, kind, ln in g]
        bad += b
    cat = {}
    for k, d, kind, at in entries:
        if not KEY_RE.fullmatch(k) or k in RESERVED:
            bad.append(f'{at}: キーの形が違う（英数字と点だけ・予約のキーは使わない）: {k!r}')
            continue
        if '<' in d:
            bad.append(f'{at}: 既定の文に「<」がある（飾りは {{b}}…{{/b}} 等の印で・innerHTML に入れる所は th）: {k}')
        if not d:
            bad.append(f'{at}: 既定の文が空: {k}')
        e = cat.setdefault(k, {'ja': d, 'kinds': set(), 'at': []})
        if e['ja'] != d:
            bad.append(f'{at}: 同じキーで違う既定の文: {k}（{e["at"][0]} は {e["ja"]!r}・ここは {d!r}）')
        e['kinds'].add(kind)
        e['at'].append(at)
        if kind == 'th' and not balanced(d):
            bad.append(f'{at}: 既定の文の飾りの印の対が合わない: {k}')
        if kind != 'th' and {m.group(1) for m in HOLE_RE.finditer(d)} & MARKS:
            bad.append(f'{at}: 穴の名前に飾りの印の名前（{", ".join(sorted(PAIRS + SINGLES))}）を使わない: {k}')
    return cat, bad


def balanced(s):
    st = []
    for m in HOLE_RE.finditer(s):
        n = m.group(1)
        if n in PAIRS:
            st.append(n)
        elif n.startswith('/') and n[1:] in PAIRS:
            if not st or st.pop() != n[1:]:
                return False
    return not st


def holes(s):
    return sorted({m.group(1) for m in HOLE_RE.finditer(s)} - MARKS)


def read_json(p):
    try:
        d = json.loads(p.read_bytes().decode('utf-8-sig'))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def ja_doc(cat):
    return {k: cat[k]['ja'] for k in sorted(cat)}


def write_ja(cat, root=ROOT):
    p = root / 'lang' / 'ja.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(ja_doc(cat), ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')


def review(cat, root=ROOT):
    """英語の見直しが要るキー → [(キー, 確かめた時の日本語か None, 今の日本語)]"""
    done = read_json(root / 'lang' / 'checked' / 'en.json') or {}
    return [(k, done.get(k), cat[k]['ja']) for k in sorted(cat) if done.get(k) != cat[k]['ja']]


def problems(root=ROOT):
    """全部の問題（空なら通る）"""
    cat, bad = collect(root)
    ja = read_json(root / 'lang' / 'ja.json')
    if ja is None:
        bad.append('lang/ja.json が無い・読めない（tools/i18n/langcheck.py --write で作る）')
    elif ja != ja_doc(cat):
        diff = sorted(set(ja) ^ set(cat)) or [k for k in cat if ja.get(k) != cat[k]['ja']]
        bad.append(f'lang/ja.json がコードと違う（tools/i18n/langcheck.py --write で作り直す）: {", ".join(diff[:8])}{" …" if len(diff) > 8 else ""}')
    en = read_json(root / 'lang' / 'en.json')
    if en is None:
        bad.append('lang/en.json が無い・読めない')
        en = {}
    for k in ('lang.name',):
        if not en.get(k):
            bad.append(f'lang/en.json に {k} が無い')
    vals = {k: v for k, v in en.items() if not k.startswith('//') and k not in RESERVED}
    miss = [k for k in sorted(cat) if not vals.get(k)]
    extra = [k for k in sorted(vals) if k not in cat]
    if miss:
        bad.append(f'lang/en.json に足りないキー {len(miss)} 個: {", ".join(miss[:10])}{" …" if len(miss) > 10 else ""}（--missing で一覧）')
    if extra:
        bad.append(f'lang/en.json に余るキー（コードに無い）: {", ".join(extra[:10])}{" …" if len(extra) > 10 else ""}')
    for k, v in sorted(en.items()):
        if not isinstance(v, str):
            bad.append(f'lang/en.json の値が文字でない: {k}')
            continue
        if not k.startswith('//') and '<' in v:
            bad.append(f'lang/en.json に「<」がある（読む時に捨てられる）: {k}')
        if k in cat:
            if holes(v) != holes(cat[k]['ja']):
                bad.append(f'lang/en.json の穴が日本語と違う: {k}（日本語 {holes(cat[k]["ja"])}・英語 {holes(v)}）')
            if 'th' in cat[k]['kinds'] and not balanced(v):
                bad.append(f'lang/en.json の飾りの印の対が合わない: {k}')
            elif cat[k]['kinds'] != {'th'} and set(m.group(1) for m in HOLE_RE.finditer(v)) & MARKS:
                bad.append(f'lang/en.json に飾りの印があるが th で使っていない: {k}')
    for k, v in tool_en(root).items():   # 道具の英語が元（en.json は写し）
        if k in en and en[k] != v:
            bad.append(f'lang/en.json の英語が道具の表（TEXT）と違う（--write で写す）: {k}')
    rv = review(cat, root)
    if rv:
        bad.append(f'英語の見直しが要るキー {len(rv)} 個（日本語が英語を確かめた時と違う・--review で一覧・確かめたら --mark-checked）: '
                   f'{", ".join(k for k, _, _ in rv[:10])}{" …" if len(rv) > 10 else ""}')
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description='多言語の確かめ（キーの一覧 lang/ja.json・英語 lang/en.json・見直し）')
    ap.add_argument('--write', action='store_true', help='lang/ja.json をコードから作り直す')
    ap.add_argument('--review', action='store_true', help='英語の見直しが要るキーの一覧')
    ap.add_argument('--missing', action='store_true', help='en.json に足りないキー（JSON の形）')
    ap.add_argument('--mark-checked', nargs='*', metavar='KEY', help='英語を確かめた＝控えを今の日本語に（キーを書かなければ全部）')
    a = ap.parse_args(argv)
    cat, bad = collect()
    if a.write:
        write_ja(cat)
        print(f'lang/ja.json を書いた（{len(cat)} 個のキー）')
        te = tool_en()
        en = read_json(LANG / 'en.json') or {}
        if any(en.get(k) != v for k, v in te.items()):
            en.update(te)
            head = {k: en.pop(k) for k in RESERVED if k in en}
            (LANG / 'en.json').write_text(json.dumps(dict(head, **{k: en[k] for k in sorted(en)}), ensure_ascii=False, indent=1) + '\n',
                                         encoding='utf-8', newline='\n')
            print(f'lang/en.json に道具の表の英語を写した（{len(te)} 個）')
    if a.mark_checked is not None:
        p = CHECKED / 'en.json'
        done = read_json(p) or {}
        en = read_json(LANG / 'en.json') or {}
        keys = a.mark_checked or [k for k in cat if en.get(k)]
        for k in keys:
            if k not in cat:
                sys.exit(f'コードに無いキー: {k}')
            if not en.get(k):
                sys.exit(f'英語の無いキーは確かめられない: {k}')
            done[k] = cat[k]['ja']
        done = {k: v for k, v in sorted(done.items()) if k in cat}
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(done, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
        print(f'英語を確かめた印を付けた: {len(keys)} 個')
    if a.review:
        en = read_json(LANG / 'en.json') or {}
        for k, old, new in review(cat):
            print(f'{k}\n  前の日本語: {old!r}\n  今の日本語: {new!r}\n  今の英語  : {en.get(k)!r}')
        return 0
    if a.missing:
        en = read_json(LANG / 'en.json') or {}
        print(json.dumps({k: cat[k]['ja'] for k in sorted(cat) if not en.get(k)}, ensure_ascii=False, indent=1))
        return 0
    probs = problems()
    for p in probs:
        print('NG', p)
    if not probs:
        print(f'OK（キー {len(cat)} 個・英語も見直しも揃っている）')
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
