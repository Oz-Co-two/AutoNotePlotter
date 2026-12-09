# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""分けた音のフォルダの控え（onsets.json＝rhythm.analyze・music.json＝music.analyze）の鍵と書き方（2026-11-28）:
- music.json の鍵に歌の音符の指紋（music.vocal_sig）＝歌の拾い方を変えたら曲の中身も作り直す・同じなら使い回す（前は打点の候補の版を上げても
  古い歌から作った music.json を使い続け、控えを消すと答えが変わって「揺れた」ように見えた）
- 曲の中身・盛り上がりの繰り返し（hooks）の行列の掛け算は BLAS を使わない（music._gram）＝BLAS のスレッドの数によらず同じ答え
- onsets.json の鍵に分けた音の更新時刻と大きさ（rhythm.stems_src・cache_ok）＝分け直したら作り直す・写し（時刻を保つ）では作り直さない・
  src の無い前の形の控えはそのまま使う（その後に分け直したら気づく）
- 控えは一時ファイルから置き換えて書く（audio.write_json＝展開の派生が同じフォルダを同時に読み書きする）"""
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from automap import audio, music, rhythm

ROOT = Path(__file__).resolve().parent.parent
BPM, SR = 120.0, 22050


def _stems(d, secs=12.0, seed=5):
    """分けた音の作り物（拍ごとのドラム・歌の高さの並び・ベース・和音の伴奏）"""
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    t = np.arange(int(secs * SR)) / SR
    beat = 60 / BPM
    drums = np.zeros_like(t)
    for i in range(int(secs / beat * 2)):
        a = int(i * beat / 2 * SR)
        n = int((0.05 if i % 2 == 0 else 0.02) * SR)
        drums[a:a + n] += rng.normal(scale=0.4 if i % 4 == 0 else 0.15, size=len(drums[a:a + n]))
    voc = np.zeros_like(t)
    for i in range(int(secs / beat)):
        if i % 8 in (6, 7):
            continue
        a, b = int(i * beat * SR) + 200, int((i + 0.8) * beat * SR)
        voc[a:b] = 0.3 * np.sin(2 * np.pi * 220 * 2 ** ([0, 2, 4, 5, 7, 5, 4, 2][i % 8] / 12) * t[a:b])
    bass = 0.3 * np.sin(2 * np.pi * 55 * t) * (np.floor(t / beat) % 2 == 0)
    chords = np.floor(t / (4 * beat)) % 2
    other = 0.1 * (np.sin(2 * np.pi * np.where(chords, 261.6, 293.7) * t) + np.sin(2 * np.pi * 329.6 * t)) + 0.01 * rng.normal(size=len(t))
    for k, y in (('drums', drums), ('vocals', voc), ('bass', bass), ('other', other)):
        sf.write(d / f'{k}.flac', np.stack([y, y * 0.9], axis=1).astype(np.float32), SR)
    return int(secs * BPM / 60)


def _count(monkeypatch, mod, name):
    calls = []
    orig = getattr(mod, name)
    monkeypatch.setattr(mod, name, lambda *a, **k: calls.append(1) or orig(*a, **k))
    return calls


def _ons(d):
    return json.loads((d / 'onsets.json').read_text(encoding='utf-8'))['onsets']


def test_music_json_follows_vocal_notes(tmp_path, monkeypatch):
    """歌の音符（強さ 0.3 以上）が変われば曲の中身を作り直す・同じなら使い回す（2 回目は計算しない）・ほかの打点・弱い歌・前の鍵の控え"""
    d = tmp_path / 's'
    n = _stems(d)
    rhythm.analyze(d, BPM, 0)
    ons = _ons(d)
    assert any(v['s'] >= music.VOCAL_S for v in ons['vocal'])
    calls = _count(monkeypatch, music, '_analyze')
    a = music.analyze(d, ons, BPM, 0, n)
    assert len(calls) == 1 and a['key']['vocal'] == music.vocal_sig(ons)
    mt = (d / 'music.json').stat().st_mtime_ns
    assert music.analyze(d, ons, BPM, 0, n) == json.loads(json.dumps(a)) and len(calls) == 1   # 控えのまま
    assert (d / 'music.json').stat().st_mtime_ns == mt
    other = json.loads(json.dumps(ons))
    other['kick'] = other['kick'][1:]                                  # 曲の中身が使わない打点
    other['vocal'].append({'beat': 1.0, 'raw': 1.0, 'kind': 'vocal', 's': 0.1, 'midi': 61.0, 'length': 1.0, 'weak': False})   # 弱い歌
    assert music.vocal_sig(other) == music.vocal_sig(ons)
    music.analyze(d, other, BPM, 0, n)
    assert len(calls) == 1
    moved = json.loads(json.dumps(ons))
    v = next(v for v in moved['vocal'] if v['s'] >= music.VOCAL_S)
    v['raw'] += 0.25                                                   # 歌の拾い方を変えた（打点の候補の版を上げた等）
    b = music.analyze(d, moved, BPM, 0, n)
    assert len(calls) == 2 and b['key']['vocal'] != a['key']['vocal']
    assert json.loads((d / 'music.json').read_text(encoding='utf-8'))['key'] == b['key']
    old = dict(json.loads((d / 'music.json').read_text(encoding='utf-8')))
    old['key'] = {k: v for k, v in old['key'].items() if k != 'vocal'}  # 前の形の鍵（歌の指紋なし）
    (d / 'music.json').write_text(json.dumps(old), encoding='utf-8')
    music.analyze(d, moved, BPM, 0, n)
    assert len(calls) == 3
    (d / 'music.json').write_text('{"key": {', encoding='utf-8')         # 書きかけ・壊れた控えは作り直す
    music.analyze(d, moved, BPM, 0, n)
    assert len(calls) == 4 and not list(d.glob('*.tmp'))


HASH_PROG = r'''
import hashlib, json, sys
from pathlib import Path
from automap import audio, hooks, music
d, n = Path(sys.argv[1]), int(sys.argv[2])
ons = json.loads((d / 'onsets.json').read_text(encoding='utf-8'))['onsets']
with audio.kept():
    out = music._analyze(d, ons, 120.0, 0, n, {})
    F = music.beat_features(d, ons, 120.0, 0, n)
M, A, v = hooks._feats(F)
pairs = hooks._pairs(M, A, v)
h = hashlib.md5(json.dumps(out).encode())
for k in sorted(pairs):
    h.update(pairs[k][0].tobytes()); h.update(pairs[k][1].tobytes())
print(h.hexdigest())
'''


def test_same_answer_any_blas_threads(tmp_path):
    """曲の中身と盛り上がりの繰り返しの近さは BLAS のスレッドの数（環境変数・PC のコアの数）によらず同じビット。
    前の行列の掛け算（@）は 1・4 本で答えの最後の桁が変わった"""
    d = tmp_path / 's'
    n = _stems(d, secs=30.0)
    rhythm.analyze(d, BPM, 0)
    got = set()
    for t in ('1', '4'):
        env = dict(os.environ, PYTHONPATH=str(ROOT), OPENBLAS_NUM_THREADS=t, OMP_NUM_THREADS=t, PYTHONIOENCODING='utf-8')
        r = subprocess.run([sys.executable, '-B', '-c', HASH_PROG, str(d), str(n)], env=env, capture_output=True, text=True, cwd=str(ROOT))
        assert r.returncode == 0, r.stderr[-2000:]
        got.add(r.stdout.strip())
    assert len(got) == 1


def test_gram_is_x_at_y():
    """music._gram は X @ Y.T と同じ値（足す順だけが違う）・dtype もそろう"""
    rng = np.random.default_rng(3)
    X, Y = rng.normal(size=(37, 12)).astype(np.float32), rng.normal(size=(23, 12)).astype(np.float32)
    g = music._gram(X, Y)
    assert g.dtype == np.float32 and g.shape == (37, 23) and np.allclose(g, X @ Y.T, atol=1e-5)
    assert music._gram(X.astype(float), Y.astype(float)).dtype == np.float64


def test_no_matmul_in_music_and_hooks():
    """曲の中身・盛り上がりの繰り返しに行列の掛け算（@・np.dot・matmul）を足さない（足すなら music._gram を通す＝BLAS のスレッドの数で答えが変わる）"""
    for f in ('automap/music.py', 'automap/hooks.py'):
        tree = ast.parse((ROOT / f).read_text(encoding='utf-8'))
        bad = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.MatMult)]
        bad += [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in ('dot', 'matmul', 'einsum', 'tensordot', 'inner')]
        assert not bad, f'{f} の {bad} 行に行列の掛け算'


def test_onsets_follow_stems(tmp_path, monkeypatch):
    """打点の候補の鍵に分けた音の更新時刻と大きさ: 同じなら使い回す・分け直したら（大きさ・時刻）作り直す・時刻を保つ写し（copy2・引っ越し）と
    2 秒以内の時刻のずれ（FAT 等）では作り直さない"""
    d = tmp_path / 's'
    _stems(d)
    calls = _count(monkeypatch, audio, 'drum_onsets')
    a, _ = rhythm.analyze(d, BPM, 0)
    key = json.loads((d / 'onsets.json').read_text(encoding='utf-8'))['key']
    assert len(calls) == 1 and key['src'] == rhythm.stems_src(d) and set(key['src']) == set(rhythm.STEM_FILES)
    assert rhythm.analyze(d, BPM, 0)[0] == a and len(calls) == 1
    c = tmp_path / 'copy'
    shutil.copytree(d, c)   # 作業フォルダの引っ越し・写し（app/relocate.py も copy2 か同じドライブの名前の付け替え）
    rhythm.analyze(c, BPM, 0)
    assert len(calls) == 1
    st = (d / 'drums.flac').stat()
    os.utime(d / 'drums.flac', ns=(st.st_atime_ns, st.st_mtime_ns + 10 ** 9))   # 1 秒のずれ（時刻の丸まる写し）
    rhythm.analyze(d, BPM, 0)
    assert len(calls) == 1
    os.utime(d / 'drums.flac', ns=(st.st_atime_ns, st.st_mtime_ns + 60 * 10 ** 9))   # 分け直した（中身が同じでも時刻が違う）
    rhythm.analyze(d, BPM, 0)
    assert len(calls) == 2
    _stems(d, seed=6)   # 分け直した（中身・大きさが違う）
    b, _ = rhythm.analyze(d, BPM, 0)
    assert len(calls) == 3 and b != a
    assert rhythm.analyze(d, BPM, 0)[0] == b and len(calls) == 3
    (d / 'bass.flac').unlink()   # 分けた音の組が変わった
    rhythm.analyze(d, BPM, 0)
    assert len(calls) == 4 and 'bass' not in json.loads((d / 'onsets.json').read_text(encoding='utf-8'))['key']['src']


def test_old_onsets_kept(tmp_path, monkeypatch):
    """src の無い前の形の控えは計算し直さずに使う（ファイルにも触らない）。その後に分けた音を書き直した（控えより新しい）なら作り直す"""
    d = tmp_path / 's'
    _stems(d)
    rhythm.analyze(d, BPM, 0)
    p = d / 'onsets.json'
    old = json.loads(p.read_text(encoding='utf-8'))
    old['key'] = {k: v for k, v in old['key'].items() if k != 'src'}
    p.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
    newest = max(m for m, _ in rhythm.stems_src(d).values())
    os.utime(p, ns=(newest + 5 * 10 ** 9, newest + 5 * 10 ** 9))   # 分けた音より後に書いた控え（今ある控えの全部がこれ）
    raw = p.read_bytes()
    calls = _count(monkeypatch, audio, 'drum_onsets')
    rhythm.analyze(d, BPM, 0)
    assert not calls and p.read_bytes() == raw and p.stat().st_mtime_ns == newest + 5 * 10 ** 9
    # 曲のデータの先回り（app/songdata.prepare）も同じ決まり（rhythm.cache_ok）で待つのをやめる
    assert rhythm.cache_ok(d, old, BPM, 0, p) and not rhythm.cache_ok(d, old, BPM, 10, p) and not rhythm.cache_ok(d, old, 121.0, 0, p)
    st = (d / 'vocals.flac').stat()
    os.utime(d / 'vocals.flac', ns=(st.st_atime_ns, newest + 60 * 10 ** 9))   # 控えより後に分け直した
    rhythm.analyze(d, BPM, 0)
    assert len(calls) == 1 and 'src' in json.loads(p.read_text(encoding='utf-8'))['key']


def test_writes_replace(tmp_path, monkeypatch):
    """控えは同じフォルダの一時ファイルに書いてから置き換える。置き換えられない間（Windows でほかのプロセスが開いている）は待ってやり直し、
    だめなら控えないだけ（答えは返す・一時ファイルは残さない）"""
    d = tmp_path / 's'
    n = _stems(d)
    seen = []
    real = os.replace
    monkeypatch.setattr(audio.os, 'replace', lambda a, b: seen.append((Path(a).name, Path(b).name)) or real(a, b))
    rhythm.analyze(d, BPM, 0)
    music.analyze(d, _ons(d), BPM, 0, n)
    assert [b for _, b in seen] == ['onsets.json', 'music.json'] and all(a.endswith('.tmp') and a != b for a, b in seen)
    tries = []

    def busy(a, b):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(13, 'used by another process')
        return real(a, b)
    monkeypatch.setattr(audio.os, 'replace', busy)
    monkeypatch.setattr(audio.time, 'sleep', lambda s: None)
    assert audio.write_json(d / 'x.json', {'a': 1}) and len(tries) == 3 and json.loads((d / 'x.json').read_text(encoding='utf-8')) == {'a': 1}

    def never(a, b):
        raise PermissionError(13, 'used by another process')
    monkeypatch.setattr(audio.os, 'replace', never)
    (d / 'music.json').unlink()
    out = music.analyze(d, _ons(d), BPM, 0, n)
    assert out['bars'] and not (d / 'music.json').exists() and not list(d.glob('*.tmp'))


def test_music_ver_and_sig_shape():
    """鍵の歌の指紋は短い文字（控えの JSON に入れる）・同じ中身なら同じ（辞書の項目の順・ほかの項目によらない）"""
    ons = {'vocal': [{'raw': 1.5, 'length': 0.5, 'midi': 60.2, 's': 0.8, 'beat': 1.5, 'kind': 'vocal', 'weak': False}]}
    same = {'vocal': [{'kind': 'vocal', 's': 0.8, 'midi': 60.2, 'length': 0.5, 'raw': 1.5, 'beat': 2.0, 'weak': True}], 'kick': [{'raw': 1}]}
    assert music.vocal_sig(ons) == music.vocal_sig(same) and len(music.vocal_sig(ons)) == 16
    assert music.vocal_sig({}) == music.vocal_sig({'vocal': []}) == hashlib.sha1(b'[]').hexdigest()[:16]
