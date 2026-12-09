# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""英語の画面に日本語が残らないための決まり（2026-12-06・docs/開発メモ/多言語.md の「作り物の答えと決まった言葉」）:
- 決めの場所・珍しさ・難しさの言葉（作り直しの報告の表の字＝automap/kime.py・library_db）は、画面（app/static/js/check.js の KW）で
  今の言語に読み替える＝作る側に言葉を足したら読み替えの表にも足す（報告は訳さない＝次の作り直しが読み戻す）。
- 確かめの入口（#sutest・#asktest・#uptest など）の作り物の答えは、本物の道でサーバーが訳して返す字を本物と同じキーで引く
  （作り物だけ日本語が残らない・チュートリアルの英語の画像に写る）。キーと既定の文が本物と同じかは tools/i18n/langcheck.py が見る"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from automap import kime, library_db  # noqa: E402

JS = ROOT / 'app' / 'static' / 'js'


def _kw_words():
    """check.js の KW（決めの言葉 → t(キー, 既定の文)）→ {言葉: (キー, 既定の文)}"""
    s = (JS / 'check.js').read_text(encoding='utf-8')
    m = re.search(r'const KW = \(\) => \(\{(.*?)\}\);', s, re.S)
    assert m, 'check.js に KW が無い'
    return {w: (k, d) for w, k, d in re.findall(r"'([^']+)': t\('([^']+)', '([^']+)'\)", m.group(1))}


def test_kime_words_all_mapped():
    """作る側の決めの場所（SCORE＋指示した区間）・頻度の区分（RARITY）・難しさ（HARD）が全部、画面の読み替えの表にある"""
    words = _kw_words()
    want = set(kime.SCORE) | {'指示した区間'} | set(library_db.RARITY) | set(library_db.HARD) | set(kime.TIERS)
    assert want - set(words) == set(), f'check.js の KW に足りない言葉: {sorted(want - set(words))}'
    # 既定の文はその言葉そのもの（日本語の画面は報告の字のまま＝前と同じ）
    assert all(w == d for w, (k, d) in words.items()), [w for w, (k, d) in words.items() if w != d]


def test_kime_words_in_kime_source():
    """「指示した区間」は kime.py の場所の言葉（Place の 2 つ目）として今も使われている（使われなくなったら表から外す）"""
    assert "'指示した区間'" in (ROOT / 'automap' / 'kime.py').read_text(encoding='utf-8')


def test_kime_words_have_english():
    en = json.loads((ROOT / 'lang' / 'en.json').read_text(encoding='utf-8'))
    words = _kw_words()
    miss = [k for k, _ in words.values() if not en.get(k)]
    assert miss == [], miss
    jp = re.compile(r'[ぁ-ヺー-ヿ㐀-鿿]')
    assert [k for k, _ in words.values() if jp.search(en[k])] == []


def _fixture(name, start, end=None):
    s = (JS / name).read_text(encoding='utf-8')
    i = s.index(start)
    return s[i:s.index(end, i) if end else len(s)]


def test_fixtures_use_server_keys():
    """作り物の答えの字が本物（サーバー・道具）と同じキーで引かれている（日本語を直に書いていない）"""
    su = _fixture('setup.js', '// ---- 確かめ（#sutest')
    for key in ('srv.setup.noWork', 'sep.stage.download', 'srv.move.closeNlm', 'srv.lib.box.none', 'sep.miss.ngWhy', 'sep.miss.appUpdate'):
        assert f"'{key}'" in su, key
    for ja in ('作業フォルダがまだ決まっていません', '部品をダウンロードする（PyTorch・Demucs ほか）', 'NLM でこのアプリの曲を開いている時は'):
        # 日本語は t(キー, 既定の文) の既定の文としてだけ出る
        for m in re.finditer(re.escape(ja), su):
            assert re.search(r"t\('[a-z.A-Z]+', '$", su[max(0, m.start() - 60):m.start()]), ja
    up = _fixture('update.js', 'export async function selfTest')
    assert "'srv.up.notFound'" in up and "'srv.up.network'" in up
    notes = re.search(r'const notes = \[(.*?)\];', up, re.S).group(1)
    assert notes.count('ja: [') == notes.count('en: ['), '作り物の変更点の版ごとに英語も'
    main = _fixture('main.js', "if (location.hash.startsWith('#asktest')", "askGenerate();")
    assert 'wholeTest(' in main and not re.search(r"wholeTest\('", main), '#asktest の訳は本物と同じ形（pending.whyOf）から作る'
