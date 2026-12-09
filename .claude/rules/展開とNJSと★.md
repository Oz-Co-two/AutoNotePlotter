---
paths:
  - "automap/derive.py"
  - "automap/diffs.py"
  - "automap/njs.py"
  - "automap/rating.py"
  - "automap/rating_scale.py"
  - "automap/rating_scale.json"
  - "tools/library_build/jd_table.py"
  - "tests/test_derive.py"
  - "tests/test_derive_box.py"
  - "tests/test_diffs.py"
  - "tests/test_njs.py"
  - "tests/test_njs_base.py"
  - "tests/test_rating.py"
  - "tests/test_rating_scale.py"
---
# 難易度の展開・NJS・★に触る時

直す前に `docs/開発メモ/展開とNJSと★.md` を読む（まだ読んでいなければ今読む）。難易度の展開（派生）の作り方・難易度の名前と書き出す印・NJS と見え始める距離（JD）・作った譜面の★と★の物差しの組について、仕組み・経緯・はまりどころが書いてある。守る決まりの一覧は CLAUDE.md の「構成」。

- `automap/derive.py` → 見出し「automap/derive.py — 難易度の展開の作る側」（同じ音楽の区間・小節の型の受け継ぎ・報告の行・やり直しの減点・くり返しのセット）
- `automap/diffs.py` → 「automap/diffs.py — 難易度の名前・並び・書き出す印」
- `automap/njs.py`・`tools/library_build/jd_table.py` → 「automap/njs.py — NJS と見え始める距離（JD）」
- `automap/rating.py` → 「automap/rating.py — 作った譜面の★」と「BeatLeader の★の版（PPv4・PPv4.1）」
- `automap/rating_scale.py`・`automap/rating_scale.json` → 「automap/rating_scale.py — ★の物差しの組」
- 展開の窓と派生ごとの引数 `app/expand.py`・振りにくさの既定 `automap/library_setting.py` はアプリの受け持ち（`docs/開発メモ/アプリの画面と窓.md` も見る）。派生が読むくり返しのセットの表は `docs/開発メモ/くり返し.md`。

直した後: 守る決まりが増えたら CLAUDE.md に 1 行、経緯・数値・詳しい説明は開発メモに足す。
