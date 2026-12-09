// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 右の欄: 選んだ区間に付ける指示（意思入れ・docs/意思入れ.md 7節）と、付けた指示の一覧・自動の休み。
// 同じ振りの形をつないで直す（docs/アプリ仕様.md 15 節）: 同じ振りの回（A1 等）を帯・一覧で押すと、その形の全部の回を選び（S.sel）、欄はその形の
//   設定（＝各回の同じ振りの指示の motif 以外の項目・回ごとに違えば印）。「この形の指示を直す」で形の全部の回に同じ物を書く（1回の commit）。
//   同じ振りの欄（グループの名前・そのまま／アレンジ・アレンジの量）はグループ全部にそろえる。形で直しているかは S.edit から決める（formOf）。
//   確かめ用の入口: #ftest（&song=曲名）→ 結果を document.title に（下の ftest）。
import {S, $, fmt, SIGN, timeOf, beatOf, BEATS, barIdx, rangeText, on, emit, commit, newId, rangeKey, motifForms, formColor, formLabel,
        formRuns, formDiff, withoutMotif, formDeleteItems, undo, workBody, saveWork, stable, UI, lsGet, lsSet, locked, api,
        sourceList, sourceJoin, sourceText, layerOf, clashes, clashText, overlapIds, placeOf, TOUGH_MIN, TOUGH_MAX,
        droppedText, DROP_TIP, shortOf, shortText, shortHint, shortNudge} from './store.js';
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
import {toughText, TOUGH_NOTE} from './library.js';
import {P, play, pause, playRange, seek, busyPlaying} from './player.js';
import {draw, selectRange, showRange, menu, V as TV, laneBox, intentRows} from './timeline.js';
import * as hooks from './hooks.js';
import {t, tf, th} from './i18n.js';

// 振りにくさ（区間の指示 set.tough＝曲の段からの差・2026-11-26・前の★の帯の置き換え）: 段の名前は library.js（/api/library の tough_text）
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);   // 押した値と欄の値
// ボタンが付いているか（型の幅は 1・true・「ごく珍しい」を同じに＝別の案の「これにする」が付ける true でも「ごく珍しいまで」が付く）
const btnOn = (k, cur, v) => same(cur, v);
// 多言語（docs/開発メモ/多言語.md）: 欄の字は呼ぶ時に t で引く（言語は起動の間は変わらない＝1 回だけ作って覚える）。値（k・o の値）は作業ファイルの物＝訳さない
const toughNote = () => (typeof TOUGH_NOTE === 'function' ? TOUGH_NOTE() : TOUGH_NOTE);   // library.js の振りにくさの注意（字か、包んだ後の関数）
let CTRL_ = null;
export const CTRL = () => CTRL_ || (CTRL_ = [   // 区間の指示（g: 0 どこに打つか・1 どう置くか）。o＝押せる値（[値, 表示]）。押さない＝おまかせ
  {g: 0, k: 'source', n: t('insp.n.source', '元にする音'), o: [['vocal', t('ui.vocals', '歌')], ['drums', t('ui.drums', 'ドラム')], ['bass', t('ui.bass', 'ベース')],
     ['inst', t('ui.otherInst', 'その他の楽器')], ['vocal+drums', t('insp.o.vocalDrums', '歌＋ドラム')]],
   tip: t('insp.tip.source', '打点をどの音から拾うか（押さない＝おまかせ＝歌のある所は歌・無い所はドラムと楽器）。いくつでも重ねられる（押した音を全部使う・もう一度押すと外す）。「歌＋ドラム」は歌とドラムの2つだけにする。その他の楽器＝ギター・鍵盤など（ベースは入らない）')},
  {g: 0, k: 'amount', n: t('insp.n.amount', '量'), o: [-2, -1, 1, 2], tip: t('insp.tip.amount', '−2 1拍に1つまで・−1 強い打点を半拍まで・+1 弱い打点も＋空きをドラムで・+2 1/4拍まで')},
  {g: 0, k: 'snare', n: t('insp.n.snare', 'スネアに打つ'), o: [[1, t('insp.o.snare1', '1 強い所')], [2, t('insp.o.snare2', '2 全部・両手')]],
   tip: t('insp.tip.snare', 'スネア（「タン」の太鼓）の打点を必ずノーツに（2＝強いスネアは両手）')},
  {g: 0, k: 'kick', n: t('insp.n.kick', 'キックで決める'), o: [[1, t('insp.o.kick1', '1 頭・強い所')], [2, t('insp.o.kick2', '2 強いキック全部')]],
   tip: t('insp.tip.kick', 'キック（「ドン」の太鼓）の強い打点を両手の振り下ろしに')},
  {g: 0, k: 'fill', n: t('insp.n.fill', '空きを埋める'), o: [[true, t('insp.on', '入')]], tip: t('insp.tip.fill', '1拍以上ノーツの無い所に、ドラム・楽器の打点を足す')},
  {g: 0, k: 'vsnap', n: t('insp.n.vsnap', '歌を拍に寄せる'), o: [[true, t('insp.o.vsnapOn', '寄せる')], [false, t('insp.o.vsnapOff', '寄せない')]],
   tip: t('insp.tip.vsnap', '歌のタイミングが拍とずれて感じる所に。迷った歌の打点を、隣の目盛り（1/4 拍）でキック・スネアが鳴っていればそちらへ置き直す（ノーツは増やさない・細かさは 1/4 拍まで）。押さない＝おまかせ＝歌が目盛りからばらつく所だけ弱く寄せる・寄せない＝おまかせでも寄せない')},
  {g: 0, k: 'rest', n: t('insp.n.rest', '休み'), o: [[true, t('insp.on', '入')]], tip: t('insp.tip.rest', 'この区間はノーツを置かない')},
  {g: 0, k: 'keep', n: t('insp.n.keep', 'そのまま残す'), o: [[true, t('insp.on', '入')]],
   tip: t('insp.tip.keep', 'この区間は前の譜面（今の結果のファイル）のノーツをそのまま残す（NLM の「固定」と同じ強さ・ほかの指示は効かない）。一覧から消せば次の作り直しで作り直す')},
  {g: 1, k: 'hands', n: t('insp.n.hands', '両手'), o: [-1, 1, 2], tip: t('insp.tip.hands', '−1 自動の両手も無し・+1 小節の頭と真ん中・+2 強い打点は全部')},
  {g: 1, k: 'speed', n: t('insp.n.speed', '振りの速さの上限'), o: [-1, 1], tip: t('insp.tip.speed', '−1 同じ手は0.20秒以上空ける・+1 0.12秒まで（今は0.15秒）')},
  {g: 1, k: 'move', n: t('insp.n.move', '動きの大きさ'), o: [-1, 1, 2], tip: t('insp.tip.move', '1振りごとの腕の移動')},
  {g: 1, k: 'width', n: t('insp.n.width', '横の広がり'), o: [-1, 1], tip: t('insp.tip.width', '−1 内側の2列に・+1 4列を使い切る（両手を同時に外へも。指示が無ければランク譜面のふつう＝3列くらいに寄せる）')},
  // 手の開き（2026-11-26 利用者「手の開きを調整出来る意思入れ機能」・automap/flow.py の MOD_W['open']）: 横の広がりは片手ずつの使う列・こちらは両手が同時に開く所
  {g: 1, k: 'open', n: t('insp.n.open', '手の開き'), o: [[-1, t('insp.o.narrow', '狭く')], [1, t('insp.o.wide', '広く')]],
   tip: t('insp.tip.open', '両手が同時に左右の外へ開く所（両手同時で左手が左端・右手が右端／1 秒以内に両手がそれぞれ自分の外の列）。狭く＝減らす・広く＝増やす。押さない＝ふつう（ランク譜面くらい）。片手ずつの使う列は「横の広がり」')},
  // 腕の高さ: 上げる側（+1）は効いていなかったので 2026-11-28 に除いた（作業ファイルの物は読む時に外す）＝下げる側だけのボタン 1 つ（大技と同じ形）
  {g: 1, k: 'height', n: t('insp.n.height', '腕の高さ'), o: [[-1, t('insp.o.lower', '下げる')]], tip: t('insp.tip.height', '上の段を減らす（腕を上げすぎない）。押さない＝ふつう')},
  {g: 1, k: 'diag', n: t('insp.n.diag', '斜め'), o: [-1, 1], tip: t('insp.tip.diag', '斜めの振りを減らす・増やす')},
  // 切りやすさの決まり（2026-11-26 利用者「基本は切りやすく・意図的に難しくできる」）: 押さない＝振りにくさの段で決まる（+2 から両手同時の斜めのずれを
  // 少し・+3 で横の振りも＝automap/flow.py の TOUGH の kskew・kside・前の「置き方の決まり」のチェックは同じ日に段へまとめた）。区間の指示が勝つ（automap/intent.py の PLACE）
  {g: 1, k: 'side', n: t('insp.n.side', '横の振り'), o: [-1, 1, 2],
   tip: t('insp.tip.side', '真横（← →）に切る振り。−1 入れない・+1 増やす（型にある横はそのまま出す）・+2 できるだけ横（Alt を押しながら帯をドラッグして 1 拍だけ選ぶと「ここだけ横」）。押さない＝振りにくさの段のまま（+3 で少し入る・それより下は入れない＝型の横は同じ振りの側の隣の斜めに変える）')},
  {g: 1, k: 'pair', n: t('insp.n.pair', '両手の向き'), o: [-1, 1],
   tip: t('insp.tip.pair', '両手同時の 2 本の向きが 45°・135° ずれる組（↓ と ↘ など・見分けにくく切りにくい）。−1 避ける・+1 許す。押さない＝振りにくさの段のまま（+2 から少し入る・それより下は避ける＝平行・ハの字・V の字・上下だけ）')},
  {g: 1, k: 'turn', n: t('insp.n.turn', '向きの変わり方'), o: [-1, 1], tip: t('insp.tip.turn', '−1 真上・真下の往復・+1 45°曲げる振りを増やす')},
  // 型の変わり方（variety）は 2026-11-28 に除いた（利用者「あまり重要な指示ではないので、この機会に取り除こう」）
  {g: 1, k: 'bigmove', n: t('insp.n.bigmove', '大技'), o: [[true, t('insp.on', '入')]], tip: t('insp.tip.bigmove', '腕の交差・大きな跳びなどを少し許す')},
  // 型の幅（set.rare）は 2026-11-28 に除いた（利用者「今の指定では意味をなしていない」・作業ファイルの物は読む時に外す＝library_setting.SET_DROPPED）
  // 振りにくさ（2026-11-26 利用者「効いていない欄を振りにくさに置き換える」・前の「★の帯」の場所）: 値は曲の段（量と難しさの窓の「振りにくさ」＝
  // 作業ファイルの place.tough）からの差＝作る側が曲の段＋差を −2〜+3 で止める（automap/intent.py）
  {g: 1, k: 'tough', n: t('ui.tough', '振りにくさ'), o: [[-2, t('insp.o.toughM2', '2 段素直に')], [-1, t('insp.o.toughM1', '1 段素直に')], [1, t('insp.o.tough1', '1 段動かす')], [2, t('insp.o.tough2', '2 段動かす')]],
   tip: tf('insp.tip.tough', 'この区間の振りの曲がりと移動の大きさを、曲全体の振りにくさ（量と難しさの窓）から上げ下げする。素直＝移動・上の段の振り下ろし・上の段が続くのを減らす（2 段は同時ノーツの高さもそろえる）・動かす＝移動と同時ノーツの高さの違いを増やし、大きな曲がりも少し（2 段は大きな曲がりを増やし、手首の苦しい斜めも少し・決めも増やす）。この区間の段が +2 から両手同時の斜めのずれも少し、+3 で横の振りも少し入る（段ごとの違いは量と難しさの窓の表）。押さない＝曲全体のまま。同じ音楽の区間（帯「作った譜面」の下の端の印）の回に付けると、組の全部の回に効く（同じ音楽は同じ振り）。{note}', {note: toughNote()})},
  {g: 1, k: 'kime', n: t('insp.n.kime', '決め'), o: [[-1, t('insp.o.kimeOff', '入れない')], [1, t('insp.o.kimeOn', '入れる')]],
   tip: t('insp.tip.kime', '珍しい型の「決め」（1回だけの珍しい並び）を、この区間に入れる（曲の数の上限の外）・入れない。押さない＝既定（途切れの前・区間の変わり目などに自動）。派生の難易度には入らない')},
]);
const PRESETS = () => [
  [tf('insp.preset.flashy', '華やか {v}', {v: '−1'}), {hands: -1, move: -1, width: -1}], [tf('insp.preset.flashy', '華やか {v}', {v: '+1'}), {hands: 1, move: 1, width: 1}],
  [tf('insp.preset.flashy', '華やか {v}', {v: '+2'}), {hands: 2, move: 2, width: 1, diag: 1}],
  [tf('insp.preset.hard', '難しさ {v}', {v: '−2'}), {amount: -2, speed: -1, turn: -1, move: -1}], [tf('insp.preset.hard', '難しさ {v}', {v: '−1'}), {amount: -1, speed: -1, turn: -1}],
  [tf('insp.preset.hard', '難しさ {v}', {v: '+1'}), {amount: 1, turn: 1}], [tf('insp.preset.hard', '難しさ {v}', {v: '+2'}), {amount: 2, speed: 1, turn: 1, move: 1, bigmove: true, side: 1, pair: 1}],
];
// 札の短い字（timeline.js の summary と同じ字＝同じキー insp.ab.*）
const AB = {source: v => sourceText(v), amount: v => tf('insp.ab.amount', '量{v}', {v: SIGN(v)}),
  snare: v => tf('insp.ab.snare', 'スネア{v}', {v}), kick: v => tf('insp.ab.kick', 'キック{v}', {v}), fill: () => t('insp.ab.fill', '空き埋め'),
  vsnap: v => v ? t('insp.ab.vsnapOn', '歌を拍に') : t('insp.ab.vsnapOff', '歌を寄せない'), rest: () => t('insp.ab.rest', '休み'), keep: () => t('insp.ab.keep', 'そのまま残す'),
  hands: v => tf('insp.ab.hands', '両手{v}', {v: SIGN(v)}), speed: v => tf('insp.ab.speed', '速さ{v}', {v: SIGN(v)}),
  move: v => tf('insp.ab.move', '動き{v}', {v: SIGN(v)}), width: v => tf('insp.ab.width', '横{v}', {v: SIGN(v)}),
  open: v => v < 0 ? t('insp.ab.openNarrow', '開き狭く') : t('insp.ab.openWide', '開き広く'), height: v => tf('insp.ab.height', '高さ{v}', {v: SIGN(v)}),
  diag: v => tf('insp.ab.diag', '斜め{v}', {v: SIGN(v)}), turn: v => tf('insp.ab.turn', '向き{v}', {v: SIGN(v)}),
  side: v => tf('insp.ab.side', '横の振り{v}', {v: SIGN(v)}), pair: v => tf('insp.ab.pair', '両手の向き{v}', {v: SIGN(v)}),
  bigmove: () => t('insp.ab.bigmove', '大技'), tough: v => tf('insp.ab.tough', '振りにくさ{v}', {v: SIGN(v)}),
  kime: v => v > 0 ? t('insp.ab.kimeOn', '決め入れる') : t('insp.ab.kimeOff', '決め入れない')};
// 指示の札の字の一覧。noMotif＝同じ振りの字を出さない（形の回は形の札を別に出す・前は字の頭「同じ振り」で外していた＝言語で変わる）
export function summary(set, noMotif = false) {
  const out = CTRL().filter(c => set[c.k] !== undefined).map(c => AB[c.k](set[c.k]));
  if (set.variant != null) out.push(tf('insp.ab.variant', '案 {v}', {v: set.variant}));   // 別の案で選んだ案（versions.js の「これにする」が付ける）
  if (set.motif && !noMotif) { const m = set.motif, g = m.group;
    out.push(m.mode !== 'arrange' ? tf('insp.ab.motif', '同じ振り「{g}」', {g}) : m.extra == null ? tf('insp.ab.motifArr', '同じ振り「{g}」（アレンジ）', {g})
      : tf('insp.ab.motifArrN', '同じ振り「{g}」（アレンジ・量{n}）', {g, n: SIGN(m.extra)})); }
  if (set.comment) out.push(tf('insp.ab.comment', '※{c}', {c: set.comment}));
  return out;
}
const clean = p => { const o = JSON.parse(JSON.stringify(p)); if (o.motif && !o.motif.group) delete o.motif; return o; };
function warnings(p) {
  const w = [], others = ks => Object.keys(p).some(k => !ks.includes(k));
  if (p.rest && others(['rest', 'comment'])) w.push(t('insp.w.rest', '休みの区間にはほかの指示は効かない'));
  if (p.keep && others(['keep', 'comment'])) w.push(t('insp.w.keep', 'そのまま残す区間は前の譜面のまま（ほかの指示は効かない）'));
  if ((p.amount || 0) >= 1 && p.speed === -1) w.push(t('insp.w.speed', '量を増やすと速い振りが要る（振りの速さの上限 −1 とぶつかる）'));
  if (p.hands === -1 && (p.kick || p.snare === 2)) w.push(t('insp.w.hands', '両手 −1 と、両手を足すキック・スネア2 がぶつかる'));
  if (p.vsnap != null && p.source && !String(p.source).includes('vocal')) w.push(t('insp.w.vsnap', '歌を拍に寄せるのは歌の打点だけ（元にする音に歌が無いと効かない）'));
  if (p.motif && !p.motif.group) w.push(t('insp.w.group', '同じ振りのグループ名を入れる'));
  return w;
}

// 元にする音は重ねられる（2026-11-23 利用者「歌とドラムにさらにベースを足し込みたい」）: 歌・ドラム・ベース・その他の楽器はそれぞれ入れる・外す。
// 「歌＋ドラム」はその 2 つだけにする（同じなら外す）。値は '+' でつないだ物（並びは store.SOURCES の順・前の 'vocal+drums' と同じ形）
function toggleSource(v) {
  const cur = sourceList(S.panel.source), pick = sourceList(v);
  const next = pick.length > 1 ? (sourceJoin(cur) === sourceJoin(pick) ? [] : pick) : cur.includes(v) ? cur.filter(k => k !== v) : [...cur, v];
  const s = sourceJoin(next);
  if (s) S.panel.source = s; else delete S.panel.source;
}
const sourceOn = v => { const cur = sourceList(S.panel.source), pick = sourceList(v);
  return pick.length > 1 ? sourceJoin(cur) === sourceJoin(pick) : cur.includes(v); };
function row(c) {
  const btns = c.o.map(o => { const [v, label] = Array.isArray(o) ? o : [o, SIGN(o)];
    return `<button data-k="${c.k}" data-v='${JSON.stringify(v)}'>${esc(label)}</button>`; }).join('');
  const note = c.k === 'tough' ? '<span class="sub" id="iToughNote"></span>' : '';   // 振りにくさ: 曲の段 → この区間の段
  return `<div class="row${c.later ? ' later' : ''}" data-row="${c.k}" title="${esc(c.tip)}"><div class="nm">${esc(c.n)}</div><div class="bs">${btns}${note}</div></div>`;
}
export function build() {
  $('selBox').innerHTML = `
<section class="card">
 <div class="cardHead">${th('insp.selHead', '選んだ区間')}</div>
 <div id="iSel" class="selText"></div>
 <div class="bar wrap"><button id="iPlay">${th('insp.play', '▶ 選んだ所を再生')}</button><button id="iShow">${th('insp.show', 'ここを広げて見る')}</button><button id="iClear">${th('insp.clear', '選ぶのをやめる')}</button>
  <button id="iRegen" title="${th('insp.regenT', '選んだ区間だけ作り直す（外は今の譜面のまま・区間をまたぐクリップは境目で分ける）')}">${th('insp.regen', 'この区間だけ作り直す')}</button>
  <button id="iCands" title="${th('insp.candsT', '選んだ区間で別の案を作って見比べる')}">${th('insp.cands', '別の案を作る')}</button></div>
 <div class="hint">${th('insp.selHint', '帯をドラッグ（小節の頭にそろう・Alt で拍の頭・Shift で足す）／流れの表のまとまりをクリック（ダブルクリックで同じ記号を全部）。 付けた指示は帯「意思入れ」で端をドラッグ＝長さ・真ん中をドラッグ＝位置（拍の頭にそろう・Alt で小節の頭）')}</div>
</section>`;
  const box = $('insp');
  box.innerHTML = `
<section class="card">
 <div class="cardHead">${th('insp.head', '指示')} <span class="sub" id="iMode"></span></div>
 <div class="formBox" id="iForm"></div>
 <div class="bar wrap" id="iPresets"></div>
 <div class="row" id="iVarRow" title="${th('insp.varT', '別の案で選んだ案。作り直しても、この区間の小節のテーマは案のまま（置き方は前後とのつながりで少し変わり得る）。外す＝既定の作り方に戻す')}">
  <div class="nm">${th('insp.var', '別の案')}</div><div class="bs"><span id="iVarText"></span><button id="iVarDel">${th('ui.remove', '外す')}</button></div></div>
 <details open><summary>${th('insp.where', 'どこに打つか')}</summary>${CTRL().filter(c => c.g === 0).map(row).join('')}</details>
 <details open><summary>${th('insp.how', 'どう置くか')}</summary>${CTRL().filter(c => c.g === 1).map(row).join('')}</details>
 <details><summary>${th('insp.motifHead', '同じ振り・コメント')}</summary>
  <div class="row"><div class="nm">${th('insp.motif', '同じ振り')}</div><div class="bs"><input type="text" id="iMotif" placeholder="${th('insp.motifPh', 'グループ名（例 掛け声）')}" list="iMotifList"><datalist id="iMotifList"></datalist>
   <button data-mm="same">${th('insp.mmSame', 'そのまま')}</button><button data-mm="arrange">${th('insp.mmArr', 'アレンジ')}</button></div></div>
  <div class="row" id="iExtraRow"><div class="nm">${th('insp.extra', 'アレンジの量')}</div><div class="bs"><button data-mx="-1">${th('insp.mxM1', '−1 減らす')}</button><button data-mx="0">${th('insp.mx0', '0 同じ')}</button>
   <button data-mx="1">${th('insp.mx1', '+1 少し増やす')}</button><button data-mx="2">${th('insp.mx2', '+2 多く')}</button></div></div>
  <div class="hint">${th('insp.motifHint', '同じグループの区間には毎回同じ打点の並びと置き方。アレンジ＝1回目・3回目…が手本の形、2回目・4回目…がアレンジの形（その形どうしは同じ）。 アレンジの量は2つ目の形のノーツの数（手本と比べて・押さない＝+1）。形の回（A1 等）を押すと形の全部の回を選び、ここで変えて「この形の指示を直す」で全部の回にそろう （グループの名前・そのまま／アレンジ・アレンジの量はグループ全部に）。形の区間の中に別に付けた指示も、その形の全部に効く')}</div>
  <div class="row"><div class="nm"></div><div class="bs"><button id="iFind">${th('insp.find', '似た所を探す')}</button></div></div>
  <div id="iCand" class="cand"></div>
  <div class="row"><div class="nm">${th('insp.comment', 'コメント')}</div><div class="bs"><input type="text" id="iComment" placeholder="${th('insp.commentPh', '作る側への伝言（譜面には効かない）')}"></div></div>
 </details>
 <div class="warn" id="iDrop"></div>
 <div class="warn" id="iWarn"></div>
 <div class="bar act"><button class="main" id="iAdd">${th('insp.add', '選んだ区間に付ける')}</button><button id="iUpd">${th('insp.upd', 'この指示を直す')}</button><button id="iDel">${th('ui.delete', '消す')}</button><button id="iCancel">${th('ui.cancel', 'やめる')}</button></div>
</section>
<section class="card">
 <div class="cardHead">${th('insp.song', '曲全体')}</div>
 <div class="row"><div class="nm">${th('insp.autoRest', '自動の休み')}</div><div class="bs" id="iRest"></div></div>
 <div class="hint">${th('insp.lineHint', '量のライン: 帯の上でダブルクリック＝その小節から値を変える点（10% きざみ）・ドラッグで動かす・右クリックでなめらかにつなぐ／消す・Delete で消す・全部消すのは帯の見出しの「全部消す」')}</div>
</section>`;
  PRESETS().forEach(([n, v]) => { const b = document.createElement('button'); b.textContent = n; b.onclick = () => { Object.assign(S.panel, JSON.parse(JSON.stringify(v))); refresh(); }; $('iPresets').appendChild(b); });
  const rb = document.createElement('button'); rb.textContent = t('insp.allAuto', '全部おまかせ');   // 別の案の「案 k」は残す（外すのは「外す」）
  rb.onclick = () => { const v = S.panel.variant;
    S.panel = v != null ? {variant: v} : {}; refresh(); }; $('iPresets').appendChild(rb);
  box.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.k === 'source') { toggleSource(JSON.parse(b.dataset.v)); refresh(); }
    else if (b.dataset.k) { const k = b.dataset.k, v = JSON.parse(b.dataset.v); if (btnOn(k, S.panel[k], v)) delete S.panel[k]; else S.panel[k] = v; refresh(); }
    if (b.dataset.mm) { const g = $('iMotif').value.trim(), m = b.dataset.mm;
      if (S.panel.motif && S.panel.motif.mode === m) delete S.panel.motif; else S.panel.motif = Object.assign(S.panel.motif || {}, {group: g, mode: m}); refresh(); }
    if (b.dataset.mx != null) { const v = +b.dataset.mx;   // アレンジの量（アレンジの時だけ）
      if (!S.panel.motif) S.panel.motif = {group: $('iMotif').value.trim(), mode: 'arrange'};
      S.panel.motif.mode = 'arrange';
      if (S.panel.motif.extra === v) delete S.panel.motif.extra; else S.panel.motif.extra = v; refresh(); }
  });
  $('iMotif').oninput = () => { const g = $('iMotif').value.trim(); if (S.panel.motif) S.panel.motif.group = g; else if (g) S.panel.motif = {group: g, mode: 'same'}; refreshWarn(); };
  $('iComment').oninput = () => { const c = $('iComment').value.trim(); if (c) S.panel.comment = c; else delete S.panel.comment; refreshWarn(); };
  $('iVarDel').onclick = dropVariant;
  $('iAdd').onclick = addFromPanel;
  $('iUpd').onclick = () => { const r = S.W.ranges.find(r => r.id === S.edit); if (!r) return;
    const MF = motifForms(), f = formOf(MF, r.id); if (f) { updateForm(r, f, MF); return; }   // 同じ振りの回＝形の全部の回にそろえる
    const set = clean(S.panel), sel = S.sel.length === 1 ? S.sel[0] : null, [b0, b1] = sel || [r.b0, r.b1];
    const bad = clashes(b0, b1, layerOf(set), q => q.id === r.id);   // 区間を選び直した・同じ振りを付けた／外した（段が変わる）時も重ならないか
    if (bad.length) { $('iWarn').textContent = clashMsg(layerOf(set), bad); return; }
    commit(() => { r.set = set; delete r.dropped; if (sel) [r.b0, r.b1] = sel; }); done(tf('insp.updated', '指示を直した（{r}）', {r: rangeText([r.b0, r.b1])})); };   // 直した＝除いた指示の札は外す
  $('iDel').onclick = () => { const r = S.W.ranges.find(q => q.id === S.edit); if (!r) return;
    if (formOf(motifForms(), r.id)) { askDelete(r, $('iDel')); return; }   // 同じ振りの回＝回だけ／形の全部／グループの全部を選ぶ
    const id = S.edit; S.edit = null; S.panel = {}; commit(W => { W.ranges = W.ranges.filter(r => r.id !== id); }); };
  $('iCancel').onclick = () => { S.edit = null; S.panel = {}; refresh(); draw(); };
  $('iPlay').onclick = () => { if (!S.sel.length) return;
    if (S.sel.length > 1 && curForm()) playSeq(S.sel); else playRange(timeOf(S.sel[0][0]), timeOf(S.sel[0][1])); };   // 形を選んでいる時は全部の回を続けて
  $('iShow').onclick = () => { if (S.sel.length) showRange(timeOf(S.sel[0][0]), timeOf(S.sel[S.sel.length - 1][1])); };
  $('iClear').onclick = () => { S.sel = []; S.cand = []; refresh(); draw(); };
  $('iRegen').onclick = () => { if (S.sel.length === 1) emit('generateOnly', S.sel[0].slice()); };
  // 別の案の「★の帯を変えて作る」は 2026-11-26 に・「ごく珍しい型まで広げて」は 2026-11-28 に除いた
  $('iCands').onclick = () => { const rare = false, MF = motifForms(), f = curForm(MF);
    if (f && !selMoved(MF)) { const r0 = S.W.ranges.find(q => q.id === formRuns(MF, f.key)[0]);   // 形の別の案: 区間＝形の1回目・form＝{group, form}
      emit('candidates', [r0.b0, r0.b1, rare, {group: f.group, form: f.form}]); return; }
    if (S.sel.length === 1) emit('candidates', [...S.sel[0].slice(0, 2), rare]); };   // 受け持ちは versions.js（3つ目＝珍しい型まで広げる・4つ目＝形）
  on('generating', v => { S.generating = v; refresh(); });
  $('iFind').onclick = findSimilar;
  on('work', refresh); on('select', refresh);
  let shortD = null;
  on('work', () => { if (S.D && S.D !== shortD) { shortD = S.D; S.short = []; loadShort(); } });   // 曲を開いた
  on('generated', loadShort);   // 作り直した（報告が変わる）
  on('editDirective', openDirective);
  on('deleteDirective', deleteDirective);
  on('frame', seqFrame); on('player', () => { if (!busyPlaying()) SEQ = null; });
  on('work', () => { if (location.hash.startsWith('#ftest') && S.D && !FT.started) { FT.started = true; setTimeout(ftest, 1200); } });
  hooks.build(box, {playSeq});   // 盛り上がりの繰り返しの候補（hooks.js・指示のカードの下）
}

// ---- 同じ振りの形 ----
const formOf = (MF, id) => { const f = id != null ? MF.byId.get(id) : null; return f && !f.link ? f : null; };   // 回（形に付いた指示ではない）の形
export const curForm = (MF = motifForms()) => formOf(MF, S.edit);   // 形で直しているか（直している指示が同じ振りの回）
const eqB = (a, b) => Math.abs(a - b) < 1e-6;
const runName = (MF, id) => { const f = MF.byId.get(id); return f.form + f.n; };
const runsOf = (MF, key) => formRuns(MF, key).map(id => S.W.ranges.find(q => q.id === id)).filter(Boolean);
function selMoved(MF) {   // 形を直している時に区間が1つだけ選び直された（「直す」で押した回をそこへ動かす）。帯で選ぶと直すのをやめるので、今は帯からは起きない
  const r = S.W.ranges.find(q => q.id === S.edit);
  return S.sel.length === 1 && !!r && !(eqB(S.sel[0][0], r.b0) && eqB(S.sel[0][1], r.b1));
}
const selIsForm = (MF, f) => { const rs = runsOf(MF, f.key);   // 選んでいるのが形の全部の回そのもの（開いた時のまま）
  return S.sel.length === rs.length && rs.every((r, i) => eqB(S.sel[i][0], r.b0) && eqB(S.sel[i][1], r.b1)); };
function valText(k, v) { return v === undefined ? t('ui.none', 'なし') : AB[k] ? AB[k](v) : k === 'variant' ? tf('insp.ab.variant', '案 {v}', {v}) : k === 'comment' ? tf('insp.ab.comment', '※{c}', {c: v}) : k + ' ' + JSON.stringify(v); }
export function mixedText(MF, key) {   // 回ごとに違う項目 → ['量+1 は B1・B2 だけ', …]
  return formDiff(MF, key).map(({k, vals}) => {
    const lab = ids => ids.map(id => runName(MF, id)).join(t('ui.sep', '・')), def = vals.filter(x => x.v !== undefined);
    if (vals.length === 2 && def.length === 1) return tf('insp.mixOnly', '{v} は {runs} だけ', {v: valText(k, def[0].v), runs: lab(def[0].ids)});
    return vals.map(x => tf('insp.mixEq', '{v}＝{runs}', {v: valText(k, x.v), runs: lab(x.ids)})).join(t('insp.mixSep', '、'));
  });
}
function openDirective(r) {   // 帯・一覧・右クリックで指示を押した: 同じ振りの回なら形の全部の回を選ぶ・ほかは今まで通りその区間
  if (locked()) { emit('locked'); return; }   // 派生を見ている間は指示を開かない（store.locked）
  const MF = motifForms(), f = formOf(MF, r.id);
  S.edit = r.id; S.panel = f ? formPanel(MF, f, r) : clean(r.set); S.cand = [];
  S.sel = f ? runsOf(MF, f.key).map(q => [q.b0, q.b1]) : [[r.b0, r.b1]];
  refresh(); draw();
}
// 形の欄の初めの値＝作る側（intent.form_set）と同じ合わせ方: どれかの回に付いている物は形の全部に効く・同じ種類なら後の回。
// 押した回の設定だけを出すと、何も付いていない回を押して直した時に、ほかの回に付いていて効いていた物（速さ等）が消えた
function formPanel(MF, f, r) {
  const p = {};
  runsOf(MF, f.key).sort((a, b) => a.b0 - b.b0).forEach(q => Object.assign(p, withoutMotif(clean(q.set))));
  const own = clean(r.set);
  return own.motif ? Object.assign(p, {motif: own.motif}) : p;
}
// 形の全部の回の同じ振りの指示を欄のとおりにそろえる（motif 以外の項目は形の回に・motif の名前・そのまま／アレンジ・アレンジの量はグループ全部に）。1回の commit
function updateForm(r, f, MF) {
  if (S.panel.motif && !(S.panel.motif.group || '').trim()) { $('iWarn').textContent = t('insp.w.group', '同じ振りのグループ名を入れる'); return; }
  const p = clean(S.panel), base = withoutMotif(p), m = p.motif || null, ids = new Set(formRuns(MF, f.key));
  const gids = new Set([...formRuns(MF, f.group + '|A'), ...formRuns(MF, f.group + '|B')]), mv = selMoved(MF) ? S.sel[0].slice() : null;
  const badMv = mv ? clashes(mv[0], mv[1], 'motif', q => q.id === r.id) : [];   // 回を動かす先がほかの同じ振りの回と重ならないか
  if (badMv.length) { $('iWarn').textContent = clashMsg('motif', badMv); return; }
  if (!m) {   // 同じ振りをやめると、ほかの指示が残る回はふつうの指示になる＝回の中に付けた指示・ほかのふつうの指示と重ならないか
    const left = S.W.ranges.filter(q => gids.has(q.id) && Object.keys(withoutMotif(q.set)).length);
    const bad = left.flatMap(q => clashes(q.b0, q.b1, 'plain'));
    if (bad.length) { $('iWarn').textContent = tf('insp.offClash', '同じ振りをやめると、回に残る指示がふつうの指示になって重なる（重なる指示: {list}）。先に回の中の指示を消すか動かす', {list: clashText([...new Set(bad)])}); return; }
  }
  commit(W => {
    W.ranges.forEach(q => { if (ids.has(q.id)) q.set = Object.assign(JSON.parse(JSON.stringify(base)), q.set.motif ? {motif: q.set.motif} : {}); });
    W.ranges.forEach(q => { if (!gids.has(q.id)) return;
      if (!m) { delete q.set.motif; return; }   // 同じ振りを外した＝グループ全部が同じ振りでなくなる（ほかの指示は残す）
      q.set.motif = Object.assign({}, q.set.motif, {group: m.group, mode: m.mode});
      if (m.extra != null) q.set.motif.extra = m.extra; else delete q.set.motif.extra; });
    if (!m) W.ranges = W.ranges.filter(q => Object.keys(q.set).length);
    if (mv) [r.b0, r.b1] = mv;
  });
  done(!m ? tf('insp.groupOff', 'グループ「{g}」の同じ振りをやめた（{n} 回・ほかの指示は残した）', {g: f.group, n: gids.size})
    : mv ? tf('insp.formSetMv', '形 {g} {f} の {n} 回の指示をそろえた（{run} を {r} へ動かした）', {g: f.group, f: f.form, n: ids.size, run: f.form + f.n, r: rangeText(mv)})
    : tf('insp.formSet', '形 {g} {f} の {n} 回の指示をそろえた', {g: f.group, f: f.form, n: ids.size}));
}
function askDelete(r, at) {   // 同じ振りの回を消す: 回だけ／形の全部／グループの全部（at＝出来事かボタン）
  const items = formDeleteItems(r); if (!items) return;
  const b = at && at.getBoundingClientRect ? at.getBoundingClientRect() : null;
  menu(b ? {clientX: b.left, clientY: b.bottom + 4} : at && at.clientX != null ? at : {clientX: innerWidth / 2, clientY: innerHeight / 2}, items);
}
function deleteDirective(r, mode, at) {   // mode: 無し＝回なら選びを出す・'one'・'form'・'group'
  if (locked()) { emit('locked'); return; }
  const MF = motifForms(), f = formOf(MF, r.id);
  if (f && !mode) { askDelete(r, at || $('iDel')); return; }
  const ids = new Set(!f || mode === 'one' ? [r.id] : mode === 'form' ? MF.members.get(f.key)
                      : [...(MF.members.get(f.group + '|A') || []), ...(MF.members.get(f.group + '|B') || [])]);
  const ef = curForm(MF);   // 直している指示が消える・直している形の回の番号が変わる時は、欄と選んだ区間を空にする
  if (ids.has(S.edit) || (f && ef && ef.group === f.group)) { S.edit = null; S.panel = {}; S.sel = []; }
  commit(W => { W.ranges = W.ranges.filter(q => !ids.has(q.id)); });
  if (f) emit('status', mode === 'one' ? (f.arr && !f.last ? tf('insp.delOneSwap', '{g} の {run} を消した（後ろの回の A・B が入れ替わった）', {g: f.group, run: f.form + f.n})
                                                         : tf('insp.delOne', '{g} の {run} を消した', {g: f.group, run: f.form + f.n}))
    : mode === 'form' ? tf('insp.delForm', '形 {g} {f} の指示 {n} 個を消した（Ctrl+Z で戻る）', {g: f.group, f: f.form, n: ids.size})
    : tf('insp.delGroup', 'グループ「{g}」 の指示 {n} 個を消した（Ctrl+Z で戻る）', {g: f.group, n: ids.size}));
}
// 形の全部の回を続けて鳴らす（回ごとに少し前から）。止める・ほかを再生すると終わる
let SEQ = null;
const SEQ_LEAD = 1.0, SEQ_TAIL = 0.4;
export function playSeq(list) {
  if (!list.length) return;
  const s = {list: list.map(r => r.slice()), i: 0};
  seek(timeOf(s.list[0][0]) - SEQ_LEAD); P.stopAt = null; SEQ = s;
  if (!busyPlaying()) play();
}
function seqFrame() {
  if (!SEQ || !busyPlaying()) return;
  const [b0, b1] = SEQ.list[SEQ.i];
  if (S.t < timeOf(b0) - SEQ_LEAD - 0.3 || S.t > timeOf(b1) + SEQ_TAIL + 0.6) { SEQ = null; return; }   // ほかの所を再生した・動かした
  if (S.t < timeOf(b1) + SEQ_TAIL) return;
  if (++SEQ.i >= SEQ.list.length) { SEQ = null; pause(); return; }
  seek(timeOf(SEQ.list[SEQ.i][0]) - SEQ_LEAD);
}
// 重なりの決まり（store.js の clashes・2026-11-23 利用者）: ふつうの指示どうし・同じ振りの回どうしは重ねない
const clashMsg = (layer, rs) => { const list = clashText([...new Set(rs)]);
  return layer === 'motif' ? tf('insp.clashMotif', '同じ振りの回どうしは重ねられない（重なる指示: {list}）。その指示を押して直すか、帯で指示の端をドラッグして縮める', {list})
    : tf('insp.clashPlain', 'ふつうの指示どうしは重ねられない（重なる指示: {list}）。その指示を押して直すか、帯で指示の端をドラッグして縮める', {list}); };
function addFromPanel() {
  if (!S.sel.length) return;
  const set = clean(S.panel);
  if (!Object.keys(set).length) { $('iWarn').textContent = t('insp.empty1', '指示が何も入っていない'); return; }
  const layer = layerOf(set), bad = S.sel.flatMap(([b0, b1]) => clashes(b0, b1, layer));
  if (bad.length) { $('iWarn').textContent = clashMsg(layer, bad); return; }
  if (S.sel.some(([a0, a1], i) => S.sel.some(([b0, b1], j) => j !== i && a0 < b1 - 1e-6 && b0 < a1 - 1e-6))) { $('iWarn').textContent = t('insp.selOverlap', '選んだ区間どうしが重なっている（選び直す）'); return; }
  commit(W => S.sel.forEach(([b0, b1]) => W.ranges.push({id: newId(), b0, b1, set: clean(set)})));
  done(tf('insp.added', '{n} か所に指示を付けた', {n: S.sel.length}));
}
// 「案 k」だけ外す（既定の作り方に戻す）。直している指示なら、すぐ作業ファイルからも外す（「案」だけの指示で欄にほかに何も無ければ指示ごと消す）
function dropVariant() {
  const k = S.panel.variant; delete S.panel.variant;
  const r = S.edit != null && S.W.ranges.find(q => q.id === S.edit), MF = motifForms(), f = curForm(MF);
  if (r && f) {   // 形を直している: 形の全部の回から外す
    const ids = new Set(formRuns(MF, f.key));
    if (S.W.ranges.some(q => ids.has(q.id) && q.set.variant != null)) {
      commit(W => W.ranges.forEach(q => { if (ids.has(q.id)) delete q.set.variant; }));
      emit('status', tf('insp.varOffForm', '形 {g} {f} の全部の回から案 {k} を外した（作り直すと、この形は既定の作り方に戻る）', {g: f.group, f: f.form, k}));
    }
    refresh(); draw(); return;
  }
  if (r && r.set.variant != null) {
    const gone = Object.keys(r.set).length === 1 && !Object.keys(S.panel).length;
    commit(W => { delete r.set.variant; if (gone) W.ranges = W.ranges.filter(q => q !== r); });
    if (gone) { S.edit = null; S.sel = []; }
    emit('status', tf('insp.varOff', '案 {k} を外した（作り直すと、この区間は既定の作り方に戻る）', {k}));
  }
  refresh(); draw();
}
// 付けた・直した後は欄と選んだ区間を空にする（そのままだと次の区間の前に毎回手で空にする必要があった・利用者）
function done(msg) { S.panel = {}; S.edit = null; S.sel = []; S.cand = []; refresh(); draw(); emit('status', msg); }
function refreshWarn() { $('iWarn').textContent = warnings(S.panel).join(t('insp.listSep', '／')); }
function refreshDrop() {   // 直している指示に、前の版から読み替えで除いた指示（区間の dropped）があれば、何が効かないか・どうすればよいか
  const r = S.edit != null ? S.W.ranges.find(q => q.id === S.edit) : null;
  $('iDrop').textContent = r && (r.dropped || []).length ? tf('insp.dropJoin', '{what}。{tip}', {what: droppedText(r), tip: DROP_TIP(r)}) : '';
  refreshShort(r);
}
// 量 + を付けたのに増やせなかった区間（S.short・2026-11-30）: 直している指示がそれなら「元にする音」の行の下に案内を出し、足すと増える音のボタンを目立たせる
function refreshShort(r) {
  const x = shortOf(r), row = document.querySelector('#insp [data-row="source"]');
  let el = $('iShort');
  if (!el && row) { el = document.createElement('div'); el.id = 'iShort'; el.className = 'shortHint'; row.after(el); }
  if (el) { el.textContent = x ? shortHint(x) : ''; el.style.display = x ? '' : 'none'; }
  const nudge = x ? shortNudge(x) : [];   // 足すと増える物のボタン（元にする音・キックで決める・両手）を橙の枠で
  document.querySelectorAll('#insp button[data-k]').forEach(b => { const k = b.dataset.k, v = JSON.parse(b.dataset.v);
    const on = k === 'source' ? sourceOn(v) : S.panel[k] === v;
    b.classList.toggle('nudge', !!x && nudge.some(([nk, nv]) => nk === k && nv === v) && !on); });
}
// 量を増やせなかった区間を読む（曲を開いた・作り直した時。基準の今の結果の報告）
let SHORT_SEQ = 0;
async function loadShort() {
  if (!S.file) { S.short = []; return; }
  const my = ++SHORT_SEQ, file = S.file;
  try { const r = await api('GET', '/api/amount_short?file=' + encodeURIComponent(file)); if (my !== SHORT_SEQ || S.file !== file) return; S.short = r.items || []; }
  catch (e) { if (my !== SHORT_SEQ) return; S.short = []; }
  renderList(); refresh(); draw();
  if (location.hash.startsWith('#srtest')) setTimeout(srtest, 800);
}
export function refresh() {
  if (!S.D) return;
  refreshDrop();
  document.querySelectorAll('#insp button[data-k]').forEach(b => b.classList.toggle('on',
    b.dataset.k === 'source' ? sourceOn(JSON.parse(b.dataset.v)) : btnOn(b.dataset.k, S.panel[b.dataset.k], JSON.parse(b.dataset.v))));
  document.querySelectorAll('#insp button[data-mm]').forEach(b => b.classList.toggle('on', !!S.panel.motif && S.panel.motif.mode === b.dataset.mm));
  document.querySelectorAll('#insp button[data-mx]').forEach(b => b.classList.toggle('on', !!S.panel.motif && S.panel.motif.extra === +b.dataset.mx));
  $('iExtraRow').style.opacity = S.panel.motif && S.panel.motif.mode === 'arrange' ? 1 : 0.5;
  $('iVarRow').style.display = S.panel.variant != null ? '' : 'none';
  $('iVarText').textContent = S.panel.variant != null ? tf('insp.varText', '案 {v}（別の案で選んだ）', {v: S.panel.variant}) : '';
  if ($('iToughNote')) { const v = S.panel.tough, base = (placeOf(S.W.place) || {}).tough || 0;   // 曲の段 → この区間の段（作る側と同じ端で止める）
    $('iToughNote').textContent = v == null ? '' : tf('insp.toughNote', '（曲 {from} → {to}）', {from: toughText(base), to: toughText(Math.max(TOUGH_MIN, Math.min(TOUGH_MAX, base + v)))}); }
  if (document.activeElement !== $('iMotif')) $('iMotif').value = S.panel.motif ? S.panel.motif.group : '';
  if (document.activeElement !== $('iComment')) $('iComment').value = S.panel.comment || '';
  $('iMotifList').innerHTML = [...new Set(S.W.ranges.filter(r => r.set.motif).map(r => r.set.motif.group))].map(g => `<option value="${esc(g)}">`).join('');
  const MF = motifForms(), ef = curForm(MF), efSel = ef && selIsForm(MF, ef), efN = ef ? formRuns(MF, ef.key).length : 0;
  $('iSel').innerHTML = (efSel ? `<span class="chip form" style="background:${formColor(ef)}">${th('insp.selForm', '形 {g} {f}・{n} 回', {g: ef.group, f: ef.form, n: efN})}</span><br>` : '')
    + (S.sel.length ? S.sel.slice(0, 3).map(r => '<b>' + esc(rangeText(r)) + '</b>').join('<br>') + (S.sel.length > 3 ? '<br>' + th('insp.selMore', 'ほか {n} か所', {n: S.sel.length - 3}) : '')
      : th('insp.selNone', '（まだ選んでいない）'));
  $('iMode').textContent = ef ? tf('insp.modeForm', '（形を直している（{g} {f}・{n} 回））', {g: ef.group, f: ef.form, n: efN}) : S.edit ? t('insp.modeEdit', '（付けた指示を直している）') : '';
  renderForm(MF, ef);
  const song = S.songs.find(q => q.song === S.song);   // 選んだ区間だけ作り直すのは、結果のファイルがあって区間が1つの時
  $('iRegen').disabled = S.generating || S.sel.length !== 1 || !(song && song.app_exists);
  $('iCands').disabled = S.generating || !(song && song.app_exists) || !(S.sel.length === 1 || efSel);   // 形を選んでいる時は形の別の案（区間＝1回目）
  $('iCands').title = $('iCands').disabled ? (!(song && song.app_exists) ? t('insp.needFile', '先に上の「作り直す」で結果のファイルを作る') : t('insp.oneOrForm', '区間を1つだけ選ぶ（か同じ振りの回を押して形を選ぶ）'))
    : efSel ? tf('insp.candsFormT', '形 {g} {f}（{n} 回）の別の案を作って見比べる（1回目の区間で作り、形の全部の回に写る）', {g: ef.group, f: ef.form, n: efN}) : t('insp.candsT', '選んだ区間で別の案を作って見比べる');
  $('iRegen').title = !(song && song.app_exists) ? t('insp.needFile', '先に上の「作り直す」で結果のファイルを作る') : S.sel.length !== 1 ? t('insp.one', '区間を1つだけ選ぶ') : t('insp.regenT', '選んだ区間だけ作り直す（外は今の譜面のまま・区間をまたぐクリップは境目で分ける）');
  $('iAdd').disabled = !S.sel.length || !!efSel;   // 形を開いたまま付けると回が増える＝「この形の指示を直す」で（区間を選び直せば付けられる）
  $('iAdd').title = efSel ? t('insp.addFormT', '形を直している間は「この形の指示を直す」で（帯で区間を選ぶと、形を直すのをやめて新しい区間の空の指示になる）') : '';
  $('iUpd').disabled = !S.edit; $('iDel').disabled = !S.edit; $('iCancel').disabled = !S.edit && !Object.keys(S.panel).length;
  // 強調の色は今押すボタンに: 付けた指示・形を直している間は「直す」（形なら全部の回に反映）、ほかは「付ける」（2026-11-02 利用者:
  // 形の 3 回を選んで直した時、強調の「付ける」が押せない色のままで、反映するボタンが目立たず押し間違えた）
  $('iUpd').classList.toggle('main', !!S.edit); $('iAdd').classList.toggle('main', !S.edit);
  $('iUpd').textContent = ef ? tf('insp.updForm', 'この形の指示を直す（{n} 回をそろえる）', {n: efN}) : t('insp.upd', 'この指示を直す');
  $('iDel').textContent = ef ? t('insp.delMore', '消す…') : t('ui.delete', '消す');
  const ar = S.W.auto_rest;
  $('iRest').innerHTML = `<button data-ar="on" class="${ar.on ? 'on' : ''}">${th('insp.on', '入')}</button><button data-ar="off" class="${ar.on ? '' : 'on'}">${th('insp.off', '切')}</button>
    <button data-ar="auto" class="${ar.b == null ? 'on' : ''}">${th('insp.restAuto', '曲の7割あたり')}</button><button data-ar="here" class="${ar.b != null ? 'on' : ''}">${ar.b != null ? th('insp.restHereAt', '今の再生位置（{at}）', {at: fmt(timeOf(ar.b))}) : th('insp.restHere', '今の再生位置')}</button><span class="sub">${th('insp.restNote', '（1小節休む）')}</span>`;
  $('iRest').querySelectorAll('button').forEach(b => b.onclick = () => { const v = b.dataset.ar;
    commit(W => { if (v === 'on' || v === 'off') W.auto_rest.on = v === 'on'; else if (v === 'auto') W.auto_rest.b = null; else W.auto_rest.b = BEATS()[barIdx(beatOf(S.t))]; }); });
  refreshWarn(); renderCand(); renderList();
}
// 形を直している時の欄の上の箱: 形の名前・回・回ごとに違う項目（直すと全部の回が欄のとおりになる）。回ごとに違う項目の行に印
function renderForm(MF, ef) {
  const box = $('iForm'), diff = ef ? formDiff(MF, ef.key) : [], mixedKeys = new Set(diff.map(d => d.k));
  document.querySelectorAll('#insp .row[data-row]').forEach(el => el.classList.toggle('mixed', mixedKeys.has(el.dataset.row)));
  if (!ef) { box.style.display = 'none'; box.innerHTML = ''; return; }
  const ids = formRuns(MF, ef.key), other = formRuns(MF, ef.group + '|' + (ef.form === 'A' ? 'B' : 'A')), mt = mixedText(MF, ef.key);
  const links = (MF.members.get(ef.key) || []).length - ids.length;
  box.style.display = 'block'; box.style.borderColor = formColor(ef);
  const n = ids.length, sub1 = other.length ? th('insp.formSubOther', 'ここで変えて「この形の指示を直す」で、形の全部の回に同じ指示を書く（もう1つの形 {f}・{n} 回は別）。', {f: ef.form === 'A' ? 'B' : 'A', n: other.length})
    : th('insp.formSub', 'ここで変えて「この形の指示を直す」で、形の全部の回に同じ指示を書く。');
  box.innerHTML = `<div><span class="chip form" style="background:${formColor(ef)}">${esc(ef.group)} ${ef.form}</span>${ef.form === 'A' ? th('insp.formA', '手本の形・{n} 回', {n}) : th('insp.formB', 'アレンジの形・{n} 回', {n})}
     <span class="runs">${ids.map(id => `<button data-run="${id}" class="${id === S.edit ? 'on' : ''}" title="${th('insp.runT', 'ここへ飛んで鳴らす')}">${runName(MF, id)}</button>`).join('')}</span>
     ${ids.length > 1 ? `<button data-runall="1" title="${th('insp.runAllT', '形の全部の回を続けて鳴らす（回ごとに少し前から）')}">${th('insp.runAll', '▶ 全部の回')}</button>` : ''}</div>
    <div class="sub">${sub1}
     ${links ? th('insp.formLinks', '形に付いた指示 {n} 個（→ の札）も形の全部に効く。', {n: links}) : ''}${th('insp.formResel', '帯で別の区間を選ぶと、形を直すのをやめて新しい区間の空の指示になる')}</div>`
    + (mt.length ? `<div class="mixedNote">${th('insp.mixedNote', '≠ 回ごとに違う: {list}（欄は、どれかの回に付いている物を合わせた設定＝今の作り直しで形の全部に効いている物。直すと全部の回が欄のとおりになる）', {list: mt.join(t('insp.listSep', '／'))})}</div>` : '')
    + (ef.form === 'B' ? `<div class="sub">${th('insp.formBNote', 'アレンジの形には「量」「元にする音」は効かない（アレンジの量で決める）')}</div>` : '');
  box.querySelectorAll('button[data-run]').forEach(b => b.onclick = () => { const r = S.W.ranges.find(q => q.id === +b.dataset.run); if (!r) return;
    showRange(timeOf(r.b0) - 4, timeOf(r.b1) + 4); playRange(timeOf(r.b0) - 1, timeOf(r.b1)); });
  const all = box.querySelector('button[data-runall]'); if (all) all.onclick = () => playSeq(runsOf(MF, ef.key).map(q => [q.b0, q.b1]));
}
function renderList() {
  const rs = S.W.ranges.slice().sort((a, b) => a.b0 - b.b0 || a.id - b.id), MF = motifForms(), ef = curForm(MF);
  const mixed = new Map([...MF.members.keys()].map(k => [k, mixedText(MF, k)]).filter(([, tx]) => tx.length));   // 回ごとに設定が違う形 → 違う所
  const ftip = f => f.form === 'A' ? (f.link ? th('insp.chipALink', '手本の形（この形に付いた指示＝形の全部に効く）') : th('insp.chipA', '手本の形'))
    : f.link ? th('insp.chipBLink', 'アレンジの形（この形に付いた指示＝形の全部に効く）') : th('insp.chipB', 'アレンジの形');
  const fchip = f => f ? `<span class="chip form" style="background:${formColor(f)}" title="${ftip(f)}">${f.link ? '→ ' : ''}${esc(formLabel(f))}</span>` : '';
  const mchip = f => f && !f.link && mixed.has(f.key) ? `<span class="chip mixed" title="${th('insp.mixedT', '回ごとに違う: {list}（押して直すと形の全部の回がそろう）', {list: mixed.get(f.key).join(t('insp.listSep', '／'))})}">${th('insp.mixedChip', '≠ 回ごとに違う')}</span>` : '';
  const bad = overlapIds(), ochip = r => bad.has(r.id) ? `<span class="chip mixed" title="${th('insp.overlapT', '同じ段のほかの指示と重なっている（決まりより前に付けた物）。両方効く＝打点の選び直しは後ろの指示が勝つ。帯で端をドラッグして縮めるか、片方を消す')}">${th('insp.overlap', '重なり')}</span>` : '';
  const dchip = r => (r.dropped || []).length ? `<span class="chip mixed" title="${esc(DROP_TIP(r))}">${esc(droppedText(r))}</span>` : '';
  const schip = r => { const x = shortOf(r); return x ? `<span class="chip mixed short" title="${esc(shortHint(x))}">${esc(shortText(x))}</span>` : ''; };
  $('iCount').textContent = rs.length ? tf('insp.count', '{n} 個', {n: rs.length}) : '';
  $('iList').innerHTML = rs.length ? rs.map(r => { const f = MF.byId.get(r.id), inForm = ef && f && f.key === ef.key && r.id !== S.edit;
    return `<div class="item${r.id === S.edit ? ' cur' : ''}${inForm ? ' inForm' : ''}" data-id="${r.id}"${f ? ` style="border-left:4px solid ${formColor(f)}"` : ''}>
     <div class="when">${th('insp.when', '{t0}〜{t1}{sub}（拍 {b0}〜{b1}）{/sub}', {t0: fmt(timeOf(r.b0)), t1: fmt(timeOf(r.b1)), b0: +r.b0.toFixed(2), b1: +r.b1.toFixed(2)})}</div>
     <div class="chips">${fchip(f)}${summary(r.set, !!(f && !f.link)).map(s => `<span class="chip">${esc(s)}</span>`).join('')}${mchip(f)}${ochip(r)}${dchip(r)}${schip(r)}</div>
     <div class="ops"><button data-pl="${r.id}" title="${th('insp.playThis', 'ここだけ再生')}">▶</button><button data-ed="${r.id}">${th('insp.edit', '直す')}</button><button data-rm="${r.id}">${th('ui.delete', '消す')}</button></div></div>`; }).join('')
    : `<div class="hint">${th('insp.none', 'まだ指示は無い。帯で区間を選んで、上の欄から付ける。')}</div>`;
  const find = id => S.W.ranges.find(r => r.id === +id);
  $('iList').querySelectorAll('.item').forEach(el => { el.onmouseenter = () => { S.hoverId = +el.dataset.id; draw(); };
    el.onmouseleave = () => { S.hoverId = null; draw(); }; });
  $('iList').querySelectorAll('button[data-ed]').forEach(b => b.onclick = () => { const r = find(b.dataset.ed); emit('editDirective', r); seek(timeOf(r.b0)); });
  $('iList').querySelectorAll('button[data-pl]').forEach(b => b.onclick = () => { const r = find(b.dataset.pl); playRange(timeOf(r.b0), timeOf(r.b1)); });
  $('iList').querySelectorAll('button[data-rm]').forEach(b => b.onclick = () => emit('deleteDirective', find(b.dataset.rm), undefined, b));   // 同じ振りの回は選びを出す
}

// ---- 似た所を探す（拍ごと・歌の音名と伴奏の和音・転調した所は半音ずらして比べる） ----
const keyShiftAt = b => S.D.mus.shift[barIdx(b)] || 0;
function dotRolled(a, b, k) { let s = 0; for (let i = 0; i < 12; i++) s += a[(i - k + 12) % 12] * b[i]; return s; }
function findSimilar() {
  if (S.sel.length !== 1) { $('iWarn').textContent = t('insp.oneFirst', '1か所だけ選んでから押す'); return; }
  const [b0, b1] = S.sel[0], s0 = Math.round(b0), L = Math.max(1, Math.round(b1 - b0));
  const M_ = S.D.mus.bf.mel, A_ = S.D.mus.bf.acc, N = M_.length, nz = v => v.some(x => x !== 0);
  const voc = S.D.blocks.some(k => k[7] && k[5] < b1 && k[6] > b0) && M_.slice(s0, s0 + L).some(nz), wm = voc ? 0.7 : 0;
  const ks0 = keyShiftAt(s0), sc = [];
  for (let j = 0; j + L <= N; j++) {
    if (j < s0 + L && j + L > s0) continue;
    const kexp = ((keyShiftAt(j) - ks0) % 12 + 12) % 12;
    let best = -1, bk = 0;
    for (const k of [0, 1, 2, 10, 11]) {
      let m = 0, mc = 0, a = 0;
      for (let i = 0; i < L; i++) { if (nz(M_[s0 + i]) && nz(M_[j + i])) { m += dotRolled(M_[s0 + i], M_[j + i], k); mc++; } a += dotRolled(A_[s0 + i], A_[j + i], k); }
      let v = wm * (mc ? m / mc : 0) + (1 - wm) * a / L; if (k !== kexp) v -= 0.1;
      if (v > best) { best = v; bk = k; }
    }
    sc.push([best, j, bk]);
  }
  sc.sort((a, b) => b[0] - a[0]);
  const got = [];
  for (const [s, j, k] of sc) { if (s < 0.7 || got.length >= 20) break; if (got.some(o => j < o.j + L && j + L > o.j)) continue; got.push({j, s, k}); }
  S.cand = got.sort((a, b) => a.j - b.j).map(o => ({b0: o.j, b1: o.j + L, s: o.s, k: o.k > 6 ? o.k - 12 : o.k, on: true}));
  $('iWarn').textContent = S.cand.length ? '' : voc ? t('insp.noSimVA', '似た所は見つからなかった（歌と伴奏で比べた）') : t('insp.noSimA', '似た所は見つからなかった（伴奏で比べた）');
  refresh(); draw();
}
function renderCand() {   // 似た所の一覧（hooks.js が帯に出す繰り返しの候補＝hook の印は入れない）
  const box = $('iCand');
  if (!S.cand.length || S.cand.some(c => c.hook)) { box.innerHTML = ''; return; }
  const kname = k => { const n = Math.abs(k); return !k ? '' : k > 0 ? (n > 1 ? tf('insp.semiUpN', '・半音上{n}', {n}) : t('insp.semiUp', '・半音上'))
    : n > 1 ? tf('insp.semiDownN', '・半音下{n}', {n}) : t('insp.semiDown', '・半音下'); };
  box.innerHTML = `<div class="sub">${th('insp.candHead', '似た所（チェックした所を選ぶ）')}</div>` + S.cand.map((c, i) =>
    `<div class="ci"><label><input type="checkbox" data-c="${i}" ${c.on ? 'checked' : ''}> ${th('insp.candItem', '{at}〜（{s}{k}）', {at: fmt(timeOf(c.b0)), s: c.s.toFixed(2), k: kname(c.k)})}</label><button data-p="${i}" title="${th('insp.playThis', 'ここだけ再生')}">▶</button></div>`).join('')
    + `<div class="bar"><button id="iCandAdd">${th('insp.candAdd', 'チェックした所も選ぶ')}</button><button id="iCandClr">${th('insp.candClr', '候補を消す')}</button></div>`;
  box.querySelectorAll('input[data-c]').forEach(x => x.onchange = () => { S.cand[+x.dataset.c].on = x.checked; draw(); });
  box.querySelectorAll('button[data-p]').forEach(b => b.onclick = () => { const c = S.cand[+b.dataset.p]; playRange(timeOf(c.b0), timeOf(c.b1)); });
  $('iCandAdd').onclick = () => { const cs = S.cand.filter(c => c.on); cs.forEach(c => selectRange(c.b0, c.b1, true)); S.cand = []; refresh(); draw(); };
  $('iCandClr').onclick = () => { S.cand = []; refresh(); draw(); };
}

// ---- 確かめ用: #srtest&song=曲名（量を増やせなかった区間の札と案内・2026-11-30）: その曲を開き（main.js の &song=）、量を増やせなかった最初の指示を
//   直す欄に開いて、一覧の札・欄の案内・目立たせたボタンを <pre id="srtestOut"> と document.title に（--dump-dom・--screenshot で写す）。保存はしない
let SR = false;
async function srtest() {
  if (SR) return;
  const sm = decodeURIComponent(location.hash).match(/&song=([^&]+)/);
  if (sm && S.song !== sm[1]) { if (S.songs.some(q => q.song === sm[1])) { $('song').value = sm[1]; $('song').dispatchEvent(new Event('change')); } return; }
  SR = true; S.readonly = true;
  const su = $('suClose'); if (su && $('suDlg') && $('suDlg').style.display !== 'none') su.click();   // 準備の窓が出ていれば閉じて写す
  const r = S.W.ranges.find(q => shortOf(q));
  if (r) { emit('editDirective', r); showRange(timeOf(r.b0) - 6, timeOf(r.b1) + 6); refresh(); }
  await new Promise(res => setTimeout(res, 300));
  const out = {short: S.short, chips: [...document.querySelectorAll('#iList .chip.short')].map(c => c.textContent),
               hint: ($('iShort') || {}).textContent || '', nudge: [...document.querySelectorAll('#insp button.nudge')].map(b => b.textContent)};
  let pre = $('srtestOut'); if (!pre) { pre = document.createElement('pre'); pre.id = 'srtestOut'; pre.style.display = 'none'; document.body.appendChild(pre); }
  pre.textContent = JSON.stringify(out);
  document.title = 'srtest ' + JSON.stringify({n: out.short.length, chips: out.chips.length, hint: !!out.hint, nudge: out.nudge});
  const el = document.querySelector('#iList .chip.short'); if (el) el.scrollIntoView({block: 'center'});
  const h = $('iShort'); if (h) h.scrollIntoView({block: 'center'});
}

// ---- 確かめ用（見えない Edge で開いて画像に写す・結果は document.title に） ----
// #ftest（&song=曲名）: 帯の意思入れで最初の同じ振りのグループの A1 を押す（canvas に押した出来事を送る）→ 形の全部の回が選ばれるか・欄の印 →
//   B1 を押す → B の欄で「両手 +1」を足して「この形の指示を直す」→ B の全部の回が同じか → Ctrl+Z 1回で戻るか → ふつうの区間を押す → 形の別の案の本文。
//   作業ファイルには保存しない。#ftest=a・=b・=upd はそこで止めて写す（=resel は A1 の後に帯で別の区間を選ぶ）。#ftest=save は B を直して作業ファイルに保存する（写しの場所でだけ使う）
const FT = {started: false};
function clickIntent(r) {   // 意思入れの帯の r の真ん中を押す（timeline.js の mousedown・mouseup と同じ道）
  const cv = $('lanes'), rc = cv.getBoundingClientRect(), u = UI.s, gut = Math.round(132 * u), W = cv.clientWidth;
  const t = (timeOf(r.b0) + timeOf(r.b1)) / 2, x = gut + (t - TV.t0) / TV.span * (W - gut - 8);
  const lb = laneBox('意思入れ'), [ry, rh] = intentRows(lb.y, lb.h)[layerOf(r.set)], y = ry + rh / 2;   // 指示の段（上＝ふつう・下＝同じ振り）の真ん中
  const o = {clientX: rc.left + x, clientY: rc.top + y, button: 0, bubbles: true};
  cv.dispatchEvent(new MouseEvent('mousedown', o)); window.dispatchEvent(new MouseEvent('mouseup', o));
}
async function ftest() {
  const h = decodeURIComponent(location.hash), sm = h.match(/&song=([^&]+)/);
  if (sm && S.song !== sm[1] && S.songs.some(q => q.song === sm[1])) { FT.started = false; $('song').value = sm[1]; $('song').dispatchEvent(new Event('change')); return; }
  const step = (h.match(/^#ftest(?:=([a-z]+))?/) || [])[1] || 'all';
  if (step !== 'save') S.readonly = true;
  const MF = motifForms(), g = [...MF.byId.values()].find(f => !f.link)?.group;
  if (!g) { document.title = 'ftest 同じ振りなし'; return; }
  const find = id => S.W.ranges.find(q => q.id === id), A = formRuns(MF, g + '|A').map(find), B = formRuns(MF, g + '|B').map(find), out = {group: g, A: A.length, B: B.length};
  const look = () => ({sel: S.sel.length, edit: S.edit, mode: $('iMode').textContent, mixed: (($('iForm').querySelector('.mixedNote') || {}).textContent || ''),
                       upd: $('iUpd').textContent, add: $('iAdd').disabled, cands: $('iCands').disabled});
  const wide = () => showRange(timeOf(A[0].b0) - 3, timeOf(Math.max(A[A.length - 1].b1, B.length ? B[B.length - 1].b1 : 0)) + 3);
  const fin = () => { document.title = 'ftest ' + JSON.stringify(out); };
  wide(); await new Promise(r => setTimeout(r, 100));
  clickIntent(A[0]); out.a = look();
  if (step === 'a') { fin(); return; }
  if (step === 'menu') { $('iDel').click(); out.menu = [...$('ctx').querySelectorAll('button')].map(b => b.textContent); fin(); return; }   // 消す…の選び
  if (step === 'resel') { const B = BEATS(); selectRange(B[2], B[4]); refresh(); out.resel = look(); out.panel = S.panel; fin(); return; }   // A1 を押した後に帯で別の区間を選ぶ＝直すのをやめて空の指示
  if (B.length) { clickIntent(B[0]); out.b = look(); }
  if (step === 'b') { fin(); return; }
  if (!B.length) { fin(); return; }
  const before = stable(workBody());
  if (step !== 'save') document.querySelector('#insp button[data-k="hands"][data-v="1"]').click();
  $('iUpd').click();
  const MF2 = motifForms(), sets = formRuns(MF2, g + '|B').map(id => stable(withoutMotif(find(id).set)));
  const asets = formRuns(MF2, g + '|A').map(id => stable(find(id).set));
  out.upd = {same: sets.every(s => s === sets[0]), set: JSON.parse(sets[0]), n: sets.length, Aunchanged: asets.join() === A.map(r => stable(r.set)).join(),
             motifs: [...new Set(formRuns(MF2, g + '|A').concat(formRuns(MF2, g + '|B')).map(id => stable(find(id).set.motif)))].length};
  if (step === 'save') { await saveWork(); fin(); return; }
  if (step === 'upd') { clickIntent(find(formRuns(MF2, g + '|B')[0])); fin(); return; }
  undo(); out.undo = stable(workBody()) === before;
  const plain = S.W.ranges.find(q => !motifForms().byId.has(q.id));
  if (plain) { emit('editDirective', plain); out.plain = look(); }
  // 形の別の案: /api/cands/start に送る本文を見る（fetch を差し替えて、本当には作らない）
  clickIntent(find(formRuns(motifForms(), g + '|A')[0]));
  const of = window.fetch; let body = null;
  window.fetch = (url, o) => { if (String(url).includes('/api/cands/start')) { body = JSON.parse(o.body); return Promise.resolve(new Response('{"error":"ftest"}', {status: 400})); } return of(url, o); };
  $('iCands').disabled = false; $('iCands').click();
  await new Promise(r => setTimeout(r, 800)); window.fetch = of;
  out.cands = body;
  // 消す（形の全部）→ Ctrl+Z
  const n0 = S.W.ranges.length; emit('deleteDirective', A[0], 'form'); out.delForm = n0 - S.W.ranges.length; undo(); out.delUndo = S.W.ranges.length === n0;
  clickIntent(find(formRuns(motifForms(), g + '|A')[0])); wide();
  fin();
}
