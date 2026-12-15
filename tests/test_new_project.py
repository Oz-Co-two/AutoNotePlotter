# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""新しい曲の元のプロジェクトを NLM を使わずに作る（automap/new_project.py）と、アプリの曲の取り込み（app/importer.py）"""
import json
import re
import sys
import types
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from automap import new_project as NP
from automap import nlmf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'app'))
import nlm_project  # noqa: E402
import importer  # noqa: E402

# NLM の保存の項目の並び（buildProjectText）
NLM_KEYS = ['format', 'version', 'savedAt', 'bpm', 'tempoParts', 'current', 'musicBeat', 'musicSegs', 'songDeleted', 'noteRed', 'noteBlue',
            'laserRed', 'laserBlue', 'markers', 'notesLanes', 'lightLanes', 'info', 'infoGraph', 'njsCfg', 'coverData', 'chainCurveGlobal',
            'chromaPalette', 'laneStates', 'view', 'analysis', 'graph', 'difficulties']


def _analysis(bpm=128.0, lead=215):
    secs = [{'start': 2.0, 'end': 34.0, 'label': 'S1', 'count': 2, 'chorus': False, 'name': 'Aメロ'},
            {'start': 34.0, 'end': 66.0, 'label': 'S2', 'count': 1, 'chorus': True, 'name': 'サビ'},
            {'start': 66.0, 'end': 70.0, 'label': 'S3', 'count': 1, 'chorus': False, 'name': '間奏'},
            {'start': 70.0, 'end': 98.0, 'label': 'S4', 'count': 2, 'chorus': False, 'name': '間奏'},
            {'start': 98.0, 'end': 130.0, 'label': 'S5', 'count': 1, 'chorus': False, 'name': ''}]
    return {'v': 1, 'tempo': {'bpm': bpm, 'lead_ms': float(lead)}, 'structure': {'sub': 4, 'sections': secs, 'segments': [], 'chorus': ['B']},
            'names': {}, 'grid': {'bpm': bpm, 'leadMs': lead, 'tp': [], 'mb': 0, 'ms': None, 'song': 'x.flac'}}


def _wav(path, sec=1.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.zeros((int(44100 * sec), 2), dtype='float32'), 44100)
    return path


def test_safe_name():
    """ファイル名に使う名前: Windows で使えない文字と「.」は _（アプリはファイル名の最初の「.」より前を曲の名前とみる）・終わりの点は落とす"""
    assert NP.safe_name('a/b:c*d?') == 'a_b_c_d_'
    assert NP.safe_name('Oz.') == 'Oz' and NP.safe_name('Mr. Blue') == 'Mr_ Blue'
    assert NP.safe_name('  ') == 'song' and NP.safe_name('CON') == 'CON_' and NP.safe_name('曲 名') == '曲 名'


# ---- タグの文字化けの読み直し（new_project.fix_tag・2026-12-07） ----
# ID3v2 の文字コードの印が ISO-8859-1 なのに中身が Shift_JIS の MP3（2009 年ごろのソフトで付けた物）を、soundfile・ffprobe は latin-1 として読む。
# 例のバイトは実物のタグ（ダリア・ファイターの曲名・ジャンル・作曲者）と、漢字 1 字の曲名
SJIS_TAGS = {'ダリア': '83 5f 83 8a 83 41', 'ファイター': '83 74 83 40 83 43 83 5e 81 5b', 'J ポップ': '4a 20 83 7c 83 62 83 76',
             'アンジェラ・アキ': '83 41 83 93 83 57 83 46 83 89 81 45 83 41 83 4c', '愛': '88 a4'}
# 日本語と言える物（かな・漢字だけ・全角の字が 2 字以上続く・半角カナに全角の・）
SJIS_MORE = ['千本桜', '紅蓮華 (TV size)', '東京 (Remix)', '第2章', 'フラッシュ', 'ｱﾝｼﾞｪﾗ・ｱｷ', 'ＬＯＶＥ', '手紙 ～拝啓 十五の君へ～']
# 印の付いた欧文の字（latin-1 で正しい物）＝変えない
LATIN1_OK = ['Beyoncé', 'Café del Mar', 'Sigur Rós', 'Mötley Crüe', 'Pokémon', 'Señor', 'Ångström', 'Björk', 'naïve', 'über', 'Æon',
             'Æ', 'Ñ', 'Amélie', 'Zoë', 'Crème brûlée', 'Ça va', 'ça va', 'él es', 'São Paulo', 'Coração', 'Façade', 'Déjà vu', 'Straße',
             'Motörhead', 'Blue Öyster Cult', 'Hüsker Dü', 'Queensrÿche', 'Måneskin', 'Ólafur Arnalds', 'Þú', 'élève', 'Noël', 'ÅÄÖ', 'ÉTÉ',
             '«Hello»', '¡Hola!', '½ Way', '© 2020']


def _latin1(text, enc='cp932'):
    """enc で書いたバイトを latin-1 として読んだ字（soundfile・ffprobe が返す化けた形）"""
    return text.encode(enc).decode('latin-1')


@pytest.mark.parametrize('want, hexs', list(SJIS_TAGS.items()))
def test_fix_tag_reads_sjis(want, hexs):
    """化けた字（Shift_JIS のバイトを latin-1 で読んだ物）→ 日本語に読み直す"""
    s = bytes.fromhex(hexs).decode('latin-1')
    assert s != want and NP.fix_tag(s) == want


@pytest.mark.parametrize('want', SJIS_MORE)
def test_fix_tag_reads_sjis_more(want):
    assert NP.fix_tag(_latin1(want)) == want


@pytest.mark.parametrize('text', LATIN1_OK)
def test_fix_tag_keeps_latin1(text):
    """latin-1 で正しい欧文の字は変えない（é＋m が漢字 1 字になる Pokémon・外字になる Rós・半角カナになる Æ・読めない Beyoncé 等）"""
    assert NP.fix_tag(text) == text


@pytest.mark.parametrize('text', ['手紙 ～拝啓 十五の君へ～', 'ダリア', 'Dvořák', 'Łódź', 'café ダリア', 'Angela Aki', 'ANSWER', '', 'J-POP'])
def test_fix_tag_keeps_unicode_and_ascii(text):
    """U+0100 以上を含む字（UTF-16・UTF-8 で正しく書かれたタグ）と ASCII だけの字は変えない"""
    assert NP.fix_tag(text) == text


@pytest.mark.parametrize('text', ['Don’t Stop', '‘Round Midnight', 'It’s', 'Tom’s Diner', '“Hello”', 'Rock ‘’ Roll', 'Beyoncé’s', '‘A’ Side',
                                  'Love™', 'Moby – Porcelain', '…Baby One More Time'])
def test_fix_tag_keeps_cp1252(text):
    """Windows の欧文（cp1252）を latin-1 の印で書いた物（’ が漢字の 1 バイト目になる）も変えない"""
    s = _latin1(text, 'cp1252')
    assert NP.fix_tag(s) == s


def test_fix_tag_unsure_stays():
    """日本語と言い切れない物はそのまま（漢字 1 字と欧文の字・半角カナだけ）＝曲名は取り込みの窓で直せる"""
    for w in ('愛 (Remix)', 'Love愛', 'ﾀﾞﾘｱ'):
        s = _latin1(w)
        assert NP.fix_tag(s) == s


def test_audio_info_fixes_tags(tmp_path, monkeypatch):
    """audio_info はタグの字を soundfile・ffprobe のどちらの道も読み直す（空白を落とす前に＝「ュ」の 2 バイト目 0x85 は空白とみなされる）"""
    class FakeSF:   # soundfile が latin-1 として読んだタグ
        def __init__(self, path):
            self.title, self.artist = _latin1('フラッシュ') + ' ', 'Angela Aki'
            self.frames, self.samplerate, self.channels, self.format = 44100, 44100, 2, 'MPEG'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setitem(sys.modules, 'soundfile', types.SimpleNamespace(SoundFile=FakeSF))
    monkeypatch.setattr(NP, '_ffprobe', lambda: None)
    i = NP.audio_info(tmp_path / 'x.mp3')
    assert (i['title'], i['artist'], i['soundfile']) == ('フラッシュ', 'Angela Aki', True)

    def no_sf(path):
        raise RuntimeError('読めない')
    out = json.dumps({'format': {'duration': '461.4', 'tags': {'TITLE': _latin1('ダリア'), 'ARTIST': _latin1('アンジェラ・アキ')}},
                      'streams': [{'sample_rate': '44100', 'channels': 2}]})   # ffprobe も latin-1 として読んで UTF-8 で返す
    monkeypatch.setitem(sys.modules, 'soundfile', types.SimpleNamespace(SoundFile=no_sf))
    monkeypatch.setattr(NP, '_ffprobe', lambda: 'ffprobe')
    monkeypatch.setattr(NP.subprocess, 'run', lambda *a, **k: types.SimpleNamespace(stdout=out.encode('utf-8')))
    i = NP.audio_info(tmp_path / 'x.m4a')
    assert (i['title'], i['artist'], i['seconds'], i['soundfile']) == ('ダリア', 'アンジェラ・アキ', 461.4, False)


def test_markers_same_rule_as_nlm_project():
    """マーカーは NLM で作る時（tools/nlm_project.markers_from_analysis）と同じ決まり（同じ名前が続く区間は1つ・名前が無ければ記号）"""
    an = _analysis()
    assert NP.markers_from_analysis(an) == nlm_project.markers_from_analysis(an)
    assert [m['name'] for m in NP.markers_from_analysis(an)] == ['Aメロ', 'サビ', '間奏', 'S5']


def test_build_like_nlm_new_project(tmp_path):
    """NLM が新しいプロジェクトで保存するのと同じ形: 項目の並び・既定の Hard と作る難易度（空）・BPM・無音追加（offset＝−秒）・
    曲名とアーティスト（3か所）・音源の場所・追加ノードの id とつながり・数は JS の書き方"""
    au = _wav(tmp_path / '01 song.wav')
    p = NP.build(au, _analysis(128.0, 215), title='曲', artist='誰か')
    assert list(p) == NLM_KEYS
    assert p['bpm'] == 128 and isinstance(p['bpm'], int) and p['info']['_beatsPerMinute'] == 128
    assert p['graph']['song'] == {'nx': 310, 'ny': 360, 'name': '01 song.wav', 'offset': -0.215, 'nativePath': str(au.resolve())}
    assert list(p['difficulties']) == ['hardstandard.dat', 'expertplusstandard.dat'] and p['current'] == 'ExpertPlusStandard.dat'
    assert all(not d['sections'] and not d['notes'] for d in p['difficulties'].values())
    assert p['info']['_songName'] == p['infoGraph']['nodes']['m1']['data']['name'] == p['graph']['extra'][0]['data']['_songName'] == '曲'
    assert p['info']['_songAuthorName'] == p['infoGraph']['nodes']['m1']['data']['artist'] == '誰か'
    x1, x2 = (x['id'] for x in p['graph']['extra'])
    assert re.fullmatch(r'x1[0-9a-z]{4}', x1) and re.fullmatch(r'x2[0-9a-z]{4}', x2)
    assert [e['fromId'] for e in p['graph']['edges'] if e['sig'] in ('info', 'cover')] == [x1, x2]
    assert p['markers'][0] == {'beat': 2, 'name': 'Aメロ'} and p['analysis']['grid']['leadMs'] == 215
    q = NP.build(au, _analysis(129.5, 0), title='t', artist='', diff='Hard')
    assert q['bpm'] == 129.5 and q['graph']['song']['offset'] == 0 and list(q['difficulties']) == ['hardstandard.dat']
    assert NP.js_numbers({'a': [1.0, -0.0, 0.25]}) == {'a': [1, 0, 0.25]}


def test_save_and_cover(tmp_path):
    """保存は NLM と同じ書き方（BOM なし・詰めた JSON・savedAt はミリ秒）で nlmf.load で読める。カバー画像は set_export と同じ形で、
    プロジェクトの隣へ写す（同じ名前で中身が違う物は上書きしない）"""
    au = _wav(tmp_path / 'a.wav')
    img = tmp_path / 'src' / 'Cover.JPG'
    img.parent.mkdir()
    img.write_bytes(b'\xff\xd8\xff\xe0 jpeg')
    out = tmp_path / 'out' / '曲.nlmf'
    out.parent.mkdir()
    p = NP.make(au, out, _analysis(), title='曲', artist='', cover=img, log=lambda s: None)
    raw = out.read_bytes()
    assert raw.startswith(b'{"format":"nlmf","version":2,"savedAt":"') and b'\n' not in raw
    assert re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z', nlmf.load(out)['savedAt'])
    assert (tmp_path / 'out' / '曲.jpg').read_bytes() == img.read_bytes()
    c1 = p['infoGraph']['nodes']['c1']['data']
    assert c1 == {'name': '曲.jpg', 'nativePath': str((tmp_path / 'out' / '曲.jpg').resolve())}
    assert next(x for x in p['graph']['extra'] if x['kind'] == 'cover')['name'] == '曲.jpg'
    assert list(p['coverData']) == ['c1'] and p['coverData']['c1'].startswith('data:application/octet-stream;base64,')
    # 試聴の区間は最初のサビの頭（拍 34・BPM 128＝15.94 秒）から 10 秒（set_export の auto と同じ）。サビが無ければ NLM の既定の 12 秒。
    # 入れるのは元の音源の秒＝拍の時刻から無音追加を引いた秒（NLM の試聴ノードと同じ・書き出す時に NLM が無音追加を足す）
    want = round(34 * 60 / 128 - NP.lead_sec(p), 2)
    assert NP.lead_sec(p) > 0 and want < 15.94
    assert p['info']['_previewStartTime'] == want and p['infoGraph']['nodes']['p1']['data'] == {'start': want, 'dur': 10}
    q = NP.build(au, _analysis())
    q['markers'] = [m for m in q['markers'] if m['name'] != 'サビ']
    assert NP.set_preview(q) == 12 and q['infoGraph']['nodes']['p1']['data']['start'] == 12
    other = tmp_path / 'src' / 'folder.jpg'
    other.write_bytes(b'\xff\xd8 other')
    assert NP.set_cover(p, out, other).name == '曲.cover.jpg' and (tmp_path / 'out' / '曲.jpg').read_bytes() == img.read_bytes()
    assert NP.set_cover(p, out, img).name == '曲.jpg'
    assert NP.cover_candidates(au) == [] and NP.cover_candidates(img)[0].endswith('Cover.JPG')


def test_make_with_analysis_on_synthetic_audio(tmp_path):
    """合成の音（120 BPM の打ち込み・8 小節ごとに和音が変わる）で、曲の解析から元のプロジェクトまで通る"""
    sr, bpm, sec = 44100, 120.0, 40.0
    t = np.arange(int(sr * sec)) / sr
    y = np.zeros_like(t)
    for k in range(int(sec * bpm / 60)):
        i = int(k * 60 / bpm * sr)
        n = min(len(y) - i, 2000)
        y[i:i + n] += np.exp(-np.arange(n) / 300) * (1.0 if k % 2 == 0 else 0.5) * np.sin(2 * np.pi * 120 * np.arange(n) / sr)
    roots = [220.0, 174.6, 261.6, 196.0]
    for b in range(int(sec / 16) + 1):
        a, e = int(b * 16 * sr), min(len(y), int((b + 1) * 16 * sr))
        f = roots[b % 4]
        y[a:e] += 0.15 * sum(np.sin(2 * np.pi * f * m * t[a:e]) for m in (1, 1.25, 1.5))
    au = tmp_path / 'synth.wav'
    sf.write(str(au), (y / np.abs(y).max() * 0.8).astype('float32'), sr)
    out = tmp_path / 'synth.nlmf'
    p = NP.make(au, out, title='合成', artist='', log=lambda s: None)
    q = nlmf.load(out)
    assert abs(q['bpm'] - 120) < 1 and q['analysis']['grid']['bpm'] == q['bpm'] and q['analysis']['structure']['sections']
    assert q['markers'] == NP.markers_from_analysis(q['analysis']) and p['graph']['song']['name'] == 'synth.wav'


def _nlm_pairs(n):
    ys = ROOT / 'cache' / 'yama_set.json'
    if not ys.exists():
        return []
    out = []
    for s in json.loads(ys.read_text(encoding='utf-8')):
        pj = ROOT / 'out' / 'yama' / f'{s["name"]}.nlmf'
        if pj.exists() and Path(s['src']).exists():
            out.append((pj, s['src']))
        if len(out) >= n:
            break
    return out


def test_same_as_projects_made_with_nlm():
    """NLM で作った元のプロジェクト（tools/nlm_project.py make）と、同じ解析の結果から作った物が全く同じ（保存の時刻と追加ノードの
    id のでたらめの4文字は除く）。曲と NLM で作った元のプロジェクトがある環境だけ。解析そのものが同じ答えになるのは test_song_analysis"""
    pairs = _nlm_pairs(8)
    if not pairs:
        pytest.skip('NLM で作った元のプロジェクトと音源が無い')
    for pj, src in pairs:
        nl = _as_new_nlm(nlmf.load(pj))
        assert NP.compare(NP.build(src, nl['analysis']), nl) == [], pj.name


def _as_new_nlm(nl):
    """NLM d8e2349（2026-11-15）より前に作ったプロジェクトは、難易度の土台に lightTranslationEventBoxGroups が無い（前の雛形 EMPTY_V3 に
    無かった・v3.2.0 で必須）。今の NLM の雛形と同じく足してから比べる（compare は項目の順を見ない）。今の NLM で作った物とは足さずに
    全く同じ（2026-11-15 に TORIHADA を見えない NLM で作り直して確かめた）"""
    for d in (nl.get('difficulties') or {}).values():
        b = d.get('base')
        if isinstance(b, dict) and 'lightTranslationEventBoxGroups' not in b:
            b['lightTranslationEventBoxGroups'] = []
    return nl


# ---- 音源の場所（NLM が開いただけで読める場所・2026-11-03 案 A） ----

def test_nlm_readable_same_rule_as_nlm():
    """NLM の native_paths._path_kind が 'local' の物だけ（ドライブ名から始まる絶対パス）。UNC・デバイスパス・相対は読めない"""
    for p in ('C:\\a.mp3', 'z:/music/a.mp3', 'D:\\音楽\\曲.flac'):
        assert NP.nlm_readable(p), p
    for p in ('\\\\NAS01\\home\\music\\a.mp3', '//nas/share/a.mp3', '\\\\?\\C:\\a.mp3', '\\\\.\\UNC\\nas\\s\\a.mp3', 'a.mp3', 'C:a.mp3', '\\a.mp3'):
        assert not NP.nlm_readable(p), p


def test_local_audio_copies_and_reuses(tmp_path, monkeypatch):
    """NLM が読めない場所の音源は stems/source/<同じ名前> へ写す（書きかけは残さない）・2回目は使い回す。読める場所ならそのまま"""
    au = _wav(tmp_path / 'nas' / '06.曲.wav')
    stems = tmp_path / 'cache' / '曲'
    assert NP.local_audio(au, stems) == au and not (stems / 'source').exists()   # 手元（ドライブ名から）＝写さない
    monkeypatch.setattr(NP, 'nlm_readable', lambda p: False)
    log = []
    got = NP.local_audio(au, stems, log=log.append)
    assert got == stems / 'source' / '06.曲.wav' and got.read_bytes() == au.read_bytes() and '写した' in log[-1]
    assert [p.name for p in (stems / 'source').iterdir()] == ['06.曲.wav']   # .part は残らない
    assert NP.local_audio(au, stems, log=log.append) == got and '写しを使う' in log[-1]


def test_import_copies_unreadable_audio_first(tmp_path, monkeypatch):
    """取り込み: NLM が読めない場所の音源は最初の段で写し、元のプロジェクトの音源の場所はその写し（NLM が開いただけで読む）"""
    ctx = _ctx(tmp_path)
    au = _wav(tmp_path / 'nas' / '06.曲.wav')
    monkeypatch.setattr(NP, 'nlm_readable', lambda p: False)
    steps = importer.plan(ctx, au, '曲', '曲', '', info={'soundfile': True})
    assert [s for s, _ in steps][:2] == ['音源を手元に写す', '音を分ける']
    (ctx.CACHE / '曲').mkdir()
    (ctx.CACHE / '曲' / 'separate.json').write_text('{}', encoding='utf-8')
    (ctx.CACHE / '曲' / 'analysis.json').write_text(json.dumps(_analysis()), encoding='utf-8')
    job = {'log': ''}
    steps[0][1](job)
    copy = ctx.CACHE / '曲' / 'source' / '06.曲.wav'
    assert copy.is_file() and '写した' in job['log']
    dict(steps)['元のプロジェクトを作る'](job)
    song = nlmf.load(ctx.OUT / '曲.nlmf')['graph']['song']
    assert song['nativePath'] == str(copy.resolve()) and song['name'] == '06.曲.wav'
    monkeypatch.setattr(NP, 'nlm_readable', lambda p: True)   # 読める場所なら段は増えない（今まで通り）
    assert [s for s, _ in importer.plan(ctx, au, '曲2', '曲2', '', info={'soundfile': True})][0] == '音を分ける'


# ---- アプリの曲の取り込み（app/importer.py） ----

def _ctx(tmp_path):
    out, cache = tmp_path / 'out', tmp_path / 'cache'
    out.mkdir()
    cache.mkdir()
    return types.SimpleNamespace(OUT=out, CACHE=cache, APP_KIND='intent-s1', JOBS={}, busy=lambda f: False)


def test_import_conflicts(tmp_path):
    """同じ名前の物: 結果のファイルがあれば取り込まない・元のプロジェクトと分けた音は中身を知らせて使い回す"""
    ctx = _ctx(tmp_path)
    assert importer.conflicts(ctx, '曲') == {'name': '曲', 'results': [], 'project': None, 'stems': None, 'blocked': False}
    NP.save(NP.build(_wav(tmp_path / 'x.wav'), _analysis(), title='曲', artist=''), ctx.OUT / '曲.nlmf')
    (ctx.CACHE / '曲').mkdir()
    (ctx.CACHE / '曲' / 'separate.json').write_text(json.dumps({'source': 'x.wav', 'seconds': 1.0, 'model': 'm'}), encoding='utf-8')
    c = importer.conflicts(ctx, '曲')
    assert c['project'] == {'file': '曲.nlmf', 'bpm': 128, 'lead': 215, 'song': 'x.wav', 'markers': 4} and c['stems']['source'] == 'x.wav'
    assert not c['blocked'] and not importer.conflicts(ctx, '曲2')['project']
    (ctx.OUT / '曲.intent-s1.nlmf').write_text('{}', encoding='utf-8')
    c = importer.conflicts(ctx, '曲')
    assert c['blocked'] and c['results'] == ['曲.intent-s1.nlmf']


def test_import_plan_reuses(tmp_path):
    """取り込みの段: 分けた音・元のプロジェクトがあれば使い回す（コマンドを動かさない）。カバー画像は使い回した時だけ別の段で結果のファイルへ。
    やめると次の段に入らない"""
    ctx = _ctx(tmp_path)
    au = _wav(tmp_path / 'x.wav')
    labels = [s for s, _ in importer.plan(ctx, au, '曲', '曲', '', info={'soundfile': True})]
    assert labels == ['音を分ける', '曲の解析', '元のプロジェクトを作る', '最初の譜面を作る']
    NP.save(NP.build(au, _analysis(), title='曲', artist=''), ctx.OUT / '曲.nlmf')
    (ctx.CACHE / '曲').mkdir()
    (ctx.CACHE / '曲' / 'separate.json').write_text('{}', encoding='utf-8')
    steps = importer.plan(ctx, au, '曲', '曲', '', cover=str(tmp_path / 'c.jpg'), info={'soundfile': True})
    assert [s for s, _ in steps][-1] == 'カバー画像を入れる'
    job = {'log': ''}
    for _, fn in steps[:3]:
        fn(job)
    assert job['log'].count('使い回') == 3
    job['cancel'] = True
    with pytest.raises(RuntimeError, match='やめた'):
        steps[3][1](job)


def test_progress_bar_collapse():
    """進み具合の棒（\\r で同じ行を書き直す）は最後の物だけ残す"""
    assert importer._collapse('a\n 10%|#\r 50%|##\r\nb') == 'a\n 50%|##\nb'
    assert importer._collapse('x\r') == 'x'
