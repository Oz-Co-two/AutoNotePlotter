# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""チュートリアルの日本語版（docs/tutorial.md）と英語版（docs/tutorial.en.md）がそろっているかを見る（2026-12-06）。

- 頭の互いへの案内（日本語版は English: …・英語版は 日本語: …）
- 見出し（## と ###）の数と、章ごとの節（###）の数
- 表の数・表ごとの行の数・列の数・番号（①②…）の並び
- 画像の名前の並び（日本語版は images/tutorial/・英語版は images/tutorial-en/ に同じ名前）
- 文書の中のリンクが切れていない（見出しへの #…＝GitHub が見出しから作るアンカー・ほかの文書とその中の見出し）

- 文が使う画像のファイルがある・置き場に使っていない画像が無い（README の画像も）

日本語版の章・節・表・画像を足したら、英語版にも同じ所へ足す（画像は言語ごとの画面で撮る）。"""
import re
import unicodedata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'
JA = DOCS / 'tutorial.md'
EN = DOCS / 'tutorial.en.md'
IMG = {JA: 'images/tutorial/', EN: 'images/tutorial-en/'}


def _text(p):
    return p.read_text(encoding='utf-8')


def _slug(head):
    """GitHub が見出しから作るアンカー（小文字にして、文字・数字・- _ だけを残し、空白を - に）"""
    out = []
    for ch in head.strip().lower():
        if ch == ' ':
            out.append('-')
        elif ch in '-_' or unicodedata.category(ch)[0] in 'LMN':
            out.append(ch)
    return ''.join(out)


def _heads(text):
    """[(段, 見出しの字)]（# の数＝段）"""
    return [(len(m.group(1)), m.group(2).strip()) for m in re.finditer(r'^(#{1,6})[ \t]+(.+?)[ \t]*$', text, re.M)]


def _anchors(text):
    """文書の見出しのアンカーの集まり（同じ名前の 2 つ目からは -1・-2）"""
    seen, out = {}, set()
    for _, h in _heads(text):
        s = _slug(h)
        n = seen.get(s, 0)
        out.add(s if n == 0 else f'{s}-{n}')
        seen[s] = n + 1
    return out


def _tables(text):
    """表（| で始まる行の続き）の一覧"""
    out, cur = [], []
    for ln in text.splitlines() + ['']:
        if ln.startswith('|'):
            cur.append(ln)
        elif cur:
            out.append(cur)
            cur = []
    return out


def _numbers(table):
    """表の頭の列の番号（①②…）の並び"""
    cells = [ln.strip().strip('|').split('|')[0].strip() for ln in table[2:]]
    return [c for c in cells if re.fullmatch(r'[①-⑳]', c)]


def _images(text):
    return re.findall(r'!\[[^\]]*\]\(([^)\s]+)\)', text)


def _links(text):
    """画像でないリンクの行き先"""
    return [m.group(1) for m in re.finditer(r'(?<!!)\[[^\]]*\]\(([^)\s]+)\)', text)]


def test_heads_point_to_each_other():
    assert 'English: [tutorial.en.md](tutorial.en.md)' in _text(JA).splitlines()[:5]
    assert '日本語: [tutorial.md](tutorial.md)' in _text(EN).splitlines()[:5]


def test_same_headings():
    hj, he = _heads(_text(JA)), _heads(_text(EN))
    for lv in (1, 2, 3):
        assert sum(1 for l, _ in hj if l == lv) == sum(1 for l, _ in he if l == lv), f'{"#" * lv} の見出しの数が違う'

    def per_chapter(hs):
        out = []
        for lv, h in hs:
            if lv == 2:
                out.append([re.match(r'(\d+)\.', h).group(1) if re.match(r'\d+\.', h) else '', 0])
            elif lv == 3 and out:
                out[-1][1] += 1
        return out

    assert per_chapter(hj) == per_chapter(he), '章の番号と章ごとの節（###）の数が違う'


def test_same_tables():
    tj, te = _tables(_text(JA)), _tables(_text(EN))
    assert len(tj) == len(te), '表の数が違う'
    for i, (a, b) in enumerate(zip(tj, te), 1):
        assert len(a) == len(b), f'{i} 番目の表の行の数が違う（日本語版「{a[0]}」）'
        assert a[0].count('|') == b[0].count('|'), f'{i} 番目の表の列の数が違う（日本語版「{a[0]}」）'
        assert _numbers(a) == _numbers(b), f'{i} 番目の表の番号の並びが違う（日本語版「{a[0]}」）'


def test_same_images():
    ij, ie = _images(_text(JA)), _images(_text(EN))
    assert ij and all(p.startswith(IMG[JA]) for p in ij)
    assert all(p.startswith(IMG[EN]) for p in ie), '英語版の画像は images/tutorial-en/ に置く'
    assert [p[len(IMG[JA]):] for p in ij] == [p[len(IMG[EN]):] for p in ie], '画像の名前の並びが違う'


@pytest.mark.parametrize('doc', [JA, EN], ids=['ja', 'en'])
def test_images_exist(doc):
    """文が使う画像は全部あり、置き場に使っていない画像を残していない（README の画像もここから）"""
    used = {p[len(IMG[doc]):] for p in _images(_text(doc))}
    have = {p.name for p in (DOCS / IMG[doc]).glob('*.png')}
    assert used - have == set(), f'{doc.name} が使う画像が無い'
    assert have - used == set(), f'{IMG[doc]} に使っていない画像がある'
    for readme in (ROOT / 'README.md', ROOT / 'README.en.md'):
        for p in _images(_text(readme)):
            if not re.match(r'[a-z]+:', p):
                assert (ROOT / p).exists(), f'{readme.name} の画像 {p} が無い'


@pytest.mark.parametrize('doc', [JA, EN], ids=['ja', 'en'])
def test_links_resolve(doc):
    text = _text(doc)
    mine = _anchors(text)
    bad = []
    for target in _links(text):
        if re.match(r'[a-z]+:', target):   # https: など外のページは見ない
            continue
        path, _, frag = target.partition('#')
        if not path:
            if frag not in mine:
                bad.append(target)
            continue
        p = (doc.parent / path)
        if not p.exists():
            bad.append(target)
        elif frag and p.suffix == '.md' and frag not in _anchors(_text(p)):
            bad.append(target)
    assert bad == [], f'{doc.name} のリンクが切れている'


def test_same_inner_links():
    """見出しへのリンクの数も同じ（日本語版で足した章の案内を英語版で落としていない）"""
    def inner(t):
        return [x for x in _links(t) if x.startswith('#')]
    assert len(inner(_text(JA))) == len(inner(_text(EN)))


def test_slug_follows_github():
    """アンカーの作り方（GitHub と同じ決まり）の見本"""
    assert _slug('4. できた譜面を見る・聞く') == '4-できた譜面を見る聞く'
    assert _slug('前の版に戻す（履歴）') == '前の版に戻す履歴'
    assert _slug('8. Make other difficulties (Create difficulties)') == '8-make-other-difficulties-create-difficulties'
    assert _slug('NJS and jump distance') == 'njs-and-jump-distance'
