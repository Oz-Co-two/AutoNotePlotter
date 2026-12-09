# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""組ごとに包んだ訳のファイルをまとめる（docs/開発メモ/多言語.md の「訳のファイルのまとめ方」・2026-12-05）。

組の役は自分の worktree の lang/en.json に自分のキーの頭のキーだけを足し、`langcheck.py --write`・`--mark-checked` で lang/ja.json と
lang/checked/en.json を作る。ブランチをまとめる時、この 3 つのファイルは JSON の行の並びでぶつかる（末尾の「,」など）＝git の答えは使わず、
これでキーごとに足し合わせて書き直す:

  1. まとめ役の worktree で `git merge --no-commit <組のブランチ>`（コードのぶつかりは手で直す・lang/ の 3 つはぶつかってもそのまま）
  2. `python tools/i18n/merge.py <組のブランチ> [<組のブランチ> …]`
     → 今の木の lang/en.json と lang/checked/en.json（ぶつかりの印で読めなければ HEAD の物）に、各ブランチ（か worktree のフォルダ）が
       分かれた所（merge-base）から変えた・足した・消したキーだけを入れる（キーごとの 3 方向のまとめ＝組が触っていないキーは今のまま）。
       同じキーを両方が違う字に変えていれば止める（どちらかの組と相談して直す）。
     → lang/ja.json はコードから作り直す（langcheck の --write）・最後に langcheck で確かめる（見直し・過不足が無いこと）
  3. `git add lang/` → テスト → コミット
標準の部品だけ。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = ('lang/en.json', 'lang/checked/en.json')
HEAD_KEYS = ('lang.name', 'lang.author', 'lang.for')


def _load_tool():
    import importlib.util
    spec = importlib.util.spec_from_file_location('anp_langcheck', Path(__file__).resolve().parent / 'langcheck.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _parse(raw):
    try:
        d = json.loads(raw)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def read(src, rel, root=ROOT):
    """src＝worktree のフォルダかブランチ・コミット → その rel の JSON（無ければ {}・読めなければ None）"""
    p = Path(src)
    if p.is_dir():
        f = p / rel
        return _parse(f.read_text(encoding='utf-8-sig')) if f.is_file() else {}
    r = subprocess.run(['git', 'show', f'{src}:{rel}'], cwd=root, capture_output=True)
    if r.returncode:
        return {}
    return _parse(r.stdout.decode('utf-8-sig'))


def current(rel, root=ROOT):
    """今の木の rel（ぶつかりの印で読めなければ HEAD の物）"""
    f = root / rel
    d = _parse(f.read_text(encoding='utf-8-sig')) if f.is_file() else {}
    return d if d is not None else (read('HEAD', rel, root) or {})


def base_of(src, root=ROOT):
    """src（ブランチ・コミット・worktree のフォルダ）と今の HEAD が分かれたコミット（無ければ None＝分かれた所が分からない）"""
    rev = src
    if Path(src).is_dir():
        r = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=src, capture_output=True, text=True)
        if r.returncode:
            return None
        rev = r.stdout.strip()
    r = subprocess.run(['git', 'merge-base', 'HEAD', rev], cwd=root, capture_output=True, text=True)
    return r.stdout.strip() or None if not r.returncode else None


def union(ours, others, rel):
    """キーごとの 3 方向のまとめ: others＝[(名前, 分かれた所の物, その物)]。その物が分かれた所から変えたキーだけを入れる（今も同じに変えて
    いれば同じ・今が分かれた所のままなら入れる・今も違う字に変えていればぶつかり）→ (まとめた物, [ぶつかり])"""
    out, clash = dict(ours), []
    for name, base, theirs in others:
        if theirs is None:
            clash.append(f'{name}: {rel} を読めない')
            continue
        base = base or {}
        for k in set(theirs) | set(base):
            b, t, o = base.get(k), theirs.get(k), out.get(k)
            if t == b or o == t:
                continue
            if o == b:
                if t is None:
                    out.pop(k, None)
                else:
                    out[k] = t
            else:
                clash.append(f'{rel} の {k}: 今は {o!r}・{name} は {t!r}（分かれた所は {b!r}）')
    return out, clash


def write(d, rel, root=ROOT):
    head = {k: d[k] for k in HEAD_KEYS if k in d}
    body = {k: d[k] for k in sorted(d) if k not in head}
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(dict(head, **body), ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description='組ごとの訳のファイル（lang/en.json・lang/checked/en.json）をキーごとにまとめ、lang/ja.json を作り直す')
    ap.add_argument('srcs', nargs='+', help='組のブランチ・コミット・worktree のフォルダ')
    a = ap.parse_args(argv)
    clashes = []
    merged = {}
    bases = {s: base_of(s) for s in a.srcs}
    for rel in FILES:
        d, c = union(current(rel), [(s, read(bases[s], rel) if bases[s] else {}, read(s, rel)) for s in a.srcs], rel)
        merged[rel] = d
        clashes += c
    if clashes:
        print('\n'.join('NG ' + c for c in clashes))
        return 1
    for rel, d in merged.items():
        write(d, rel)
    tool = _load_tool()
    cat, _ = tool.collect()
    tool.write_ja(cat)
    probs = tool.problems()
    print(f'まとめた: en.json {len(merged["lang/en.json"])} 個・確かめの控え {len(merged["lang/checked/en.json"])} 個・lang/ja.json {len(cat)} 個のキー')
    for p in probs:
        print('NG', p)
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
