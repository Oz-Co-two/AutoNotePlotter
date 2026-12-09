# 難易度の展開・NJS・★（開発メモ）

CLAUDE.md から移した、この領域の詳しい開発メモ（仕組み・経緯・数値・はまりどころ）。2026-12-05 に移した（移した時は文のまま・
その後の直しは git の履歴・移す前の CLAUDE.md はタグ `before-claude-md-slim-20261205`）。CLAUDE.md には、ここの概要と守る決まりだけを残してある。
**この領域のコードを直す前に読む。直した時、経緯・数値・詳しい説明はここに足す**（CLAUDE.md に足すのは決まりの 1 行だけ）。

書いてある事: 難易度の展開（派生）の作り方・難易度の名前と書き出す印・NJS と見え始める距離（JD）・作った譜面の★（nlm-rating）と★の物差しの組。

文中の「上の〜の行」「下の〜」は、移す前の CLAUDE.md の並びでの言い方（今は同じファイルの別の節か、ほかの開発メモにある・
どのファイルかは CLAUDE.md の「構成」の各節の頭）。

## automap/derive.py — 難易度の展開の作る側

- `automap/derive.py` — 難易度の展開の作る側（compose `--derive-from <基準> --ratio <割合>`・docs/アプリ仕様.md 17 節）。基準の今のノーツから、
  下は弱い打点から間引き（入れ子）・上は候補から足し、置き方は基準に寄せる（重み 0.5）。既定は `app/expand.default_plan`（割合は1段ごとに ±10% の足し算＝`diffs.STEP_PCT`・config の `expand_step_pct`・note の頭は `derive.ratio_note`・振りにくさは `library_setting.tough_default`・型の範囲は 2026-11-28 から行の振りにくさの段から＝`library_setting.tough_filters`（易しい難易度は易しい譜面の型を足す＝2026-11-18 案 3・数えない））。前の `derive.default_plan`（★の帯を段の数だけずらす）は 2026-11-26 に除いた。
  展開は派生ごとに写しで同時に作り、その難易度の中身・書き出す印・njsCfg の項目だけ本物へ入れ替える（`app/expand.py`・17 節）。間の派生は待たずに
  `--derive-with` で入れ子の相手の打点を見込む。振りにくさは派生も `--tough`（展開が派生ごとに渡す・区間の差は意思入れの表のまま届く）。
  **同じ音楽の区間（自動の同じ振り）は派生でもそろえる**（2026-11-11 利用者・docs/アプリ仕様.md 25 節）: 組は基準の報告の行（`--base-report`＝展開は
  写しの隣に報告が無いので渡す・無ければ結果のファイルの隣・それも無ければ選び直した組＝`rep_groups`）から、基準で手本と打点 9 割・置き方 8 割
  以上同じ回だけ（`check_groups`）。その回の打点に自動の同じ振りの印（`mark_groups`）→ 写す側の打点を手本にそろえ（`unify_groups`）・上は組の回の
  どこにも同じ所に足し（`_grow_groups`・どこかの回で足せない所はどの回にも足さない）・両手もどの回も同じ所（`_dbl_units`）・下は同じ振りと同じく
  どの回も同じ所を間引く → **組の回の中と回と回の間の片手の数の偶奇を足す・間引く前に戻す**（`keep_parity`・偶奇が変わると写す側の入りで
  両手の向きのそろい方が合わず NLM の振りの警告が 10 → 30 になった）・自動の組の手本の入りもそろい方を合わせる（`_motif_breath` の model_heads・基準も手本の箱の時は使う）。
  置き方は `_fix_motifs` が手本の回に写す。前は印を写さず、派生で手本と同じ置き方の回は 14〜65%・上は組の区間に足さなかった（Rain の Expert+ が
  曲の 61% に足せず目安の 54%）。報告の「同じ音楽の区間」の行は派生でそろえた組（`_derive_repeat_line`）。足りなかった訳は `_short_text`
  （1/4 拍の升の上限・足さない範囲・候補を使い切ったか）。
  **手本の箱（`--melody-box`）の派生は基準の小節の型を受け継ぐ**（2026-11-28）: 基準の作り直しが報告の終わりに小節の型の表（`derive.BARS_LINE`＝
  最後に使った型・箱かくじか・選んだ行の配置の段・小節の段・記号ごとの頭のテーマ・区間だけの時は外の小節は前の版の行）を書き、派生が読む
  （`parse_bars`・`inherit_bars`・`inherit_chosen`）。派生の段が基準より低い小節は型の段（箱＝行の段・くじ＝`melody.cycle_level`）が派生の段以下の時だけ・
  ほかは派生の段の箱の中で基準の型に一番近い型（`melody._prefer`）。受け継いだ小節は型を頭からたどらず、打点ごとに基準のその小節の同じ手・同じ側の
  一番近い振りを狙う（`__main__._swing_targets`・打点の数が違うと型の何番目かがずれた・同じ振りの打点も＝`DERIVE_SWING_MOTIF`＝基準が回にも箱の型を
  使う＝MOTIF_BOX）＝振りの順のやり直しは `DERIVE_RESET_W` 200。
  **振りの順のやり直しの減点は `__main__._reset_rule` の 1 か所**: 派生は曲全体（Style・先読みも同じ重み）で W_RESET・受け継いだ時は 200／基準（手本の箱）は打点ごと
  `RESET_BOX_W` 400（同じ振りの写す側・前の譜面に寄せる打点・残したノーツと、自動の組の手本の回の入り `RESET_BOX_HEAD` 4 拍は除く）。
  返り値＝自動の組の手本の入りも両手のそろい方を合わせるか（`_motif_breath` の model_heads＝派生と基準の手本の箱・前の作りは False）。
  入りの 1 小節を軽くするのと入りを合わせるのは組で（2026-11-28・docs/方針.md 6.49・重いままだと手本の区間を丸ごと片手で振り、
  左右反転の回がもう片方の手の 4〜14 秒の片手の続きとして写した・片方だけだと続きが残るか警告が増えた）。表の箱の小節は変え方の前の型も持つ（同じ振りの形 B が読む）。
  **`--drum-map` の派生の両手の数は前の作りにそろえる**: 基準が入れ替えた組を報告に書き（`DRUM_LINE`）、派生は入れ替える前に戻して（`drum_undo`）
  上乗せ無しで作った派生の両手の数を目安に（thin／thicken の `want_dbl`・偶奇の直しの後は `fit_doubles`＝組の回の中は変えず回と回の間は 2 つずつ）。
  どちらも表の行の無い報告（前の版の基準）は前の決め方。**報告の 2 つの行の形を変えたら parse_bars／parse_drum とテスト（tests/test_derive_box.py）も直す**。
  **くり返しのセット（`--rep-sets`）も派生でそろえる**（2026-11-30・`derive.SetLinks`・`__main__._derive_sets`・`DERIVE_SETS`・docs/方針.md 6.50）: 基準の報告の
  セットの表の組のうち基準で左右逆になった組（`_sets_derive_pairs`）の前の単位の拍 x と後ろの単位の拍 x+U（切った続きは合う部分）を「同じ所」で
  つなぎ（同じ音楽の区間の回の同じ所もたどる＝回の中のセットは写す側の回も一緒）、つながった位置の一番前を決め手に間引く・足す（`_sets_thin`・
  `_sets_grow`＝足す候補は決め手の位置だけ）・両手と片手も集まりごと（`_sets_units`）・前の単位の片手の数の偶奇を戻す（`keep_parity_sets`＝倍率を合わせる
  回ごと・同じ音楽の区間の組の手本の回と回と回の間の偶奇も集まりごとに戻す＝`keep_parity(skip=)` はセットの位置を直さないので・ほかの偶奇を崩さない集まりだけ）・ドラムで両手の数合わせ（`fit_doubles(sets=)`）は
  セットの位置を変えない。`--rep-sets` 無し・組の無い曲は前と 1 ビットも同じ（どの関数も `sets=None` が前の道）。

## automap/diffs.py — 難易度の名前・並び・書き出す印

- `automap/diffs.py` — 難易度の名前・並び・足す（`ensure`＝書き出す印も）・移す（`move`＝中身ごと・NJS・書き出す印・current も）・派生の報告の
  場所（`report_path`＝`<結果>.<難易度>.report.md`）。書き出す印は `graph.out.diffs` と infoGraph の set の節の `data.diffs`（両方そろえる）。
  **印の決まり**（2026-11-03・NLM で開くと基準の Hard が書き出し対象でなかった）: 空（`{}`）＝NLM ではどれも書き出さない（元のプロジェクトは NLM の
  新しいプロジェクトと同じく空）。アプリがノーツを書いた基準（作り直し・展開）は、まだ誰も決めていなければ付ける（`mark_default`・NLM で外した 0 は
  触らない）・派生は作った時に付ける・置き直し（`move`）は決めていない印を決めていないまま移す（前は「外す」と書いた）。

## automap/njs.py — NJS と見え始める距離（JD）

- `automap/njs.py` — NJS を★・BPM・難易度の式で決める（ランク譜面・20 節）。compose が書いた難易度の njsCfg に {njs, offset, auto} を書く（auto と違う＝
  NLM で利用者が決めた値は上書きしない）。好みのずらしは config の `njs_offset`。展開は基準の NJS も同じ決まりで書く（`app/expand.base_njs`・
  NJS の仕組みより前に作った基準は空＝NLM の既定 10 のまま遊ばれた・置き直した基準はアプリの値なら移した先の式で書き直す）。
  **3D で決めた基準の NJS**（`app/njsbase.py`＋preview.js の「譜面に使う」・2026-11-09・docs/アプリ仕様.md 24 節）: 作業ファイルの `njs.base`＝基準に
  そのまま書く・派生は 基準の値＋（派生の式 − 基準の式）（compose `--njs-base`・`--njs-base-formula`）。派生の元にする基準は最後に決めた方＝NLM で
  直した値＞3D で決めた値＞式（`njs.base_value`）。作業ファイルの njs.base は NLM の値に書き換えない（元に戻すが作業ファイル全体を戻すので
  NLM の値を消してしまう）。式の★はその式の速さで測り直す（`njs.settle`＝★は NJS で少し変わる）。確かめは `#njtest`（=on・=lock）。
  **見え始める距離（JD）**（2026-11-10・20 節）: NJS を書く時（`njs.apply`・`put`）に、その NJS で難易度ごとの狙いの JD（`njs.JD_TARGET`＝2023 年以降の
  ランク譜面の中央値・`tools/library_build/jd_table.py` で測り直す）になるオフセットも書く（`fix_jd`・印は `auto_offset`＝offset が違えば NLM で
  決めた値＝触らない・印が無く 0＝まだ誰も決めていない）。ゲームは見え始める所を 4 拍前から数えて 18m を超える間は半分にする＝オフセット 0 の
  ままだと BPM の低い曲で NJS の小さな違いで JD が倍・半分に跳ぶ（ストロボ BPM 101 の NJS 15.1 と 15.2 で 35.9m と 18.1m）。基準の作り直しと
  曲を開いた時（POST `/api/njs/jd`）は、アプリが NJS を書いた難易度（auto の印）の全部を整える（`fix_all`）。3D は NJS を変えると、アプリの
  オフセットなら狙いの JD を保つ（preview.js の `jdTarget`＝`njs.target_jd` と同じ決まり・確かめは `#jdtest=15.1,15.2&song=曲名`）。★はオフセットで変わらない。

## automap/rating.py — 作った譜面の★

- `automap/rating.py` — 作った譜面の★（nlm-rating＝BeatLeader の★の近似）。.nlmf を NLM の書き出しと同じ形にして渡す（`python -m
  automap.rating <.nlmf>`）。場所は `NLM_RATING_EXE` か `app/config.local.json` の `nlm_rating_exe`。v2 の .dat のテンポの変化は `_events` の
  type 100 だけ（`_customData._BPMChanges` は BeatLeader も見ない・入れると★がずれた）。

## BeatLeader の★の版（PPv4・PPv4.1）

- **BeatLeader の★は 2026-10 に PPv4 に変わった**（https://beatleader.wiki/en/ranking/update4・docs/ライブラリ仕様.md 6.8）: Pass・Tech・Acc の
  計算と★の物差し（96% の精度での値）・譜面ごとの精度の曲線・短い譜面（75 秒未満）とノーツの少ない譜面（115 未満）の割り引き。PPv3 の★とは
  比べられない。合うのは nlm-rating **v0.2.0 から**（v0.1.0＝PPv3）。★の控えは nlm-rating の版ごと（アプリの `<out>/.rating/` は指紋に版を入れる・
  `fetch.py rate` は版が違えば測り直す＝exe を替えれば自然に測り直る）。本家の Acc はスコアから譜面ごとの倍率（×0.95〜1.10）が掛かるので、
  nlm-rating の★は本家と数 % ずれる（＝ランクされた直後に付く値）。
  **2026-11 に PPv4.1**（nlm-rating **v4.1.0**・版の上 2 つが本家の版・docs/ライブラリ仕様.md 6.11）: ★の低い側が大きく上がり（同じ譜面で中央 ×1.2・難易度の 28% が帯をまたぐ）、
  同じ数字の帯のままだと★〜6 の型が半分以下・★〜4 は空になったので、帯の境目を同じ割合の所（★5・6.5・8.5・10・12）へ動かした（利用者）。

## automap/rating_scale.py — ★の物差しの組

- `automap/rating_scale.py`＋`.json` — **★の物差しの組**: nlm-rating・型のデータベースの★・★から決めた数（NJS の式の係数・★の帯の境目・帯の 1 秒のノーツの参考の値）は同じ物差しでそろえて、
  **アプリの版と一緒に上げる**（2026-11-07 利用者・どれも配布物の中＝更新で丸ごと差し替わる）。そろっていないと `build_embed.py`・`checkset.py` が止まる。json は道具（`update_rating.py`）が書く＝手で直さない。
  ★の帯の数字をコード・画面に直接書かない（`rating_scale.BANDS`・量の目安の帯 `library_use.NPS_BANDS`・比べの表の `band_choices`）。前の境目の設定は `migrate_work`（`moved`）で読み替える（`server.load_work`・`versions._ver_work`）。
