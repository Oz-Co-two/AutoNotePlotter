// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 難易度の展開（app/expand.py・docs/アプリ仕様.md 17 節）の画面。main.js が init(app) を呼ぶ。
// 上の列の「難易度を展開」→ ① 今の難易度の一覧 ② 今の譜面（基準）をどこに置く ③ 上と下をいくつ ④ 派生ごとの量と型の範囲 → 展開する。
// 派生は「展開する」を押した時だけ作り直す（基準を作り直しても派生はそのまま）。始める前に作業ファイルの diff（基準）・expand（今の設定＝
// 次に開いた時の初めの値）を commit → 保存してから頼む（PUT /api/work は作業ファイルを丸ごと置き換える＝サーバーでは書かない）。
// 縦に並ぶ一覧（① 今の難易度・④ 派生ごとの行・進み具合・結果）は全部、上＝一番難しい（Expert+）・下＝一番易しい（Easy）。基準の行も
// その並びの中の場所に（2026-11-02 利用者「基準の置き場所で Expert+ が真ん中に出て変な感じ」）。横の並び（② ③）も難しい方から。
// 量の既定の刻み（1段ごとに ±何%）は窓の「既定の刻み」で変えられ、「既定にする」で設定（config.path()）の expand_step_pct に書く。
// 派生は並べて作る（サーバーが job.par に派生ごとの進み具合）。
// 確かめ用: #xtest&song=曲名（窓を出すだけ・&base=…&up=…&down=… で選んだ所・&step=15 で刻み・&ask で入れ替えの確かめ・&run で
// 進み具合の見本・&res で結果の見本・&make=Normal,Easy で作り直す難易度・&tough=-1（default＝既定）で行の振りにくさ（型の集まりも段から）・
// &dry でサーバーの確かめ（作らない）→ #xtestOut・&view=Normal でその派生を見ている時に開く・&prep で派生の既定を待っている「準備中」・
// &loading で一覧を読んでいる間の窓・&done で展開し終えた後の下の列（「閉じる」を強調）・&pcts=121,122,…（&pctrow=難易度）で量を矢印で
// 押したように変えて欄の位置を毎回 → #xtestPos・&go で本当に展開して終わった後の下の列と★ → #xtestGo＝写しの場所のサーバーでだけ・
// &mkall=N で「作り直す」の「全部」のチェックを N 回押した作り直す派生と印 → #xtestMk・&tgopen で振りにくさの段の表を開いた所 → #xtestTg）。
// 2026-11-09 の直し: 窓を開いてから派生の行が使えるまで（POST /api/expand/plan・2026-11-28 から数えない＝すぐ）は「準備中」・
// 量を変えても欄が動かない（renderRows の上の説明）・★は作り終えた派生からサーバーが先に測る（進み具合の表の★・結果の表はすぐ）・
// 展開し終えたら「閉じる」を強調（renderFoot）。
import {$, api, S, on, emit, commit, saveWork, fmt, timeOf} from './store.js';
import {showRange} from './timeline.js';
import {seek} from './player.js';
import {toughSteps, toughText, toughTip, toughTable, typesText, TOUGH_NOTE, libraryInfo} from './library.js';
import {PARTS, PARTS_NOTE, partsHTML, partsTip} from './rating.js';
import {t, tf, th, raw, lang} from './i18n.js';

let A = null;          // main.js から渡された口
let INFO = null;       // GET /api/expand（難易度の一覧・基準・前に展開した設定）
let X = null;          // 窓で選んでいる物 {base, up, down, step（量の既定の刻み %）, rows: {難易度: {pct, make, tough}}}
// 選んだ難易度だけ作り直す（2026-11-03 利用者「展開で作り直す時に特定の難易度だけ作り直しできるように」）: 行の make（既定は作り直す。派生を
// 見ている時に窓を開いたら、見ている難易度だけ）。作り直さない行は今の譜面のまま（サーバーへ送らない・作業ファイルの expand には前に
// 作った時の設定を残す）。下の難易度を作り直さずに、それより上（基準との間）を作り直すと入れ子がずれ得る＝行に知らせる。
// 振りにくさ（行の tough・undefined＝既定＝曲の段 INFO.tough から、基準より易しい難易度は 1 段ごとに −1・下限 −2・難しい難易度は曲の段のまま＝
// automap/library_setting.tough_default と同じ決まり）→ サーバーが派生の compose に --tough と、その段のくじの型の集まり（library_setting.tough_filters・
// Hard 以下は易しい譜面の型も）。前の行の「型の頻度」（freq・rarity・2026-11-03 A 案）と型の範囲（library）は 2026-11-28 に除いた（振りにくさの段に組み込んだ）
let PLAN = {};         // 曲・曲の振りにくさ・基準・刻みごとの派生の既定 {planKey(): {難易度: {ratio, note, tough, types}}}（鍵は planKey の説明）
let RUN = null;        // 動いている展開 {id, t0, base, src, moved}
let RES = null;        // 終わった展開の作業（結果を出す）
let DONE_SIG = null;   // 展開し終えた時の窓の設定（sigOf）。同じ設定のままなら「閉じる」を強調する（renderFoot）
let HOLD = false;      // 確かめ用（#xtest&prep）: 派生の既定を聞かない＝「準備中」のまま
const STARS = new Map();    // 難易度 → ★の答え（/api/rating の done の形・今の一覧）｜null＝測っている｜false＝測れない
// ★の内訳（Pass・Tech・Acc・2026-11-26 利用者「展開した所でもテックや ACC を見たい」）: 今の一覧と結果の表は★の隣に 3 つの列（小数 2 桁）・
// 進み具合の表は★の升の中に小さく（rating.js の partsHTML）。列の見出しに重ねると何の難しさか（rating.js の PARTS）
const STAR_TIP = () => t('xp.starT', '作った譜面の★（nlm-rating＝BeatLeader の★の近似）') + '\n' + partsTip();
const partThs = () => PARTS.map(([, n, what]) => `<th class="xpPartH" title="${esc(tf('rt.partLine', '{name}＝{what}', {name: n, what}) + '\n' + PARTS_NOTE)}">${n}</th>`).join('');
const partTds = (d, a) => PARTS.map(([k]) => `<td class="xpPart" data-d="${d}" data-k="${k}">${a && a[k] != null ? (+a[k]).toFixed(2) : ''}</td>`).join('');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
const T = d => (INFO && INFO.text[d]) || d;
const ORDER = () => (INFO && INFO.order) || ['Easy', 'Normal', 'Hard', 'Expert', 'ExpertPlus'];
const rowOf = d => INFO && INFO.diffs.find(r => r.diff === d);
const nps = v => v == null ? '—' : (+v).toFixed(2);
const HARD = () => ORDER().slice().reverse();   // 画面の並び（上・左＝一番難しい）
const byHard = (a, b) => ORDER().indexOf(b) - ORDER().indexOf(a);
const STEP0 = () => (INFO && INFO.step_pct) || 10;   // 設定の刻み（%）
const stepRatio = (base, d, step) => {   // 既定の量の割合（1段ごとに ±step%・足し算・受け付ける範囲の端まで）＝diffs.ratio と同じ
  const rr = (INFO && INFO.ratio_range) || [0.2, 2.5];
  return Math.round(Math.min(rr[1], Math.max(rr[0], 1 + step / 100 * (ORDER().indexOf(d) - ORDER().indexOf(base)))) * 10000) / 10000;
};

function build() {
  const d = document.createElement('div');
  d.id = 'xpDlg'; d.className = 'modal xp';
  d.innerHTML = `<div class="dlg">
  <div class="dlgHead"><b>${th('xp.title', '難易度を展開')}</b><span class="sub" id="xpSong"></span><button id="xpClose">${th('ui.close', '閉じる')}</button></div>
  <div class="dlgBody">
    <div class="xpLoadMsg"><span class="genSpin"></span><span>${th('xp.loading', '{b}準備中{/b}…難易度の一覧を読んでいる')}</span></div>
    <div class="xpSec"><h4>${th('xp.sec1', '① 今の難易度')}</h4><table class="xpTbl" id="xpList"></table></div>
    <div class="xpSec"><h4>${th('xp.sec2', '② 今の譜面（基準）をどこに置く')}</h4><div class="seg" id="xpBase"></div><div class="xpNote" id="xpBaseNote"></div></div>
    <div class="xpSec"><h4>${th('xp.sec3', '③ 上と下をいくつ作る')}</h4>
      <div class="xpUD"><span class="xpKey">${th('xp.up', '上（難しく）')}</span><div class="seg" id="xpUp"></div>
        <span class="xpKey">${th('xp.down', '下（易しく）')}</span><div class="seg" id="xpDown"></div></div></div>
    <div class="xpSec"><h4>${th('xp.sec4', '④ 派生ごとの量と振りにくさ（作り直す難易度を選ぶ）')}</h4>
      <div class="xpMakeBar"><span class="xpKey">${th('xp.make', '作り直す')}</span>
        <label class="ck" title="${th('xp.makeAllT', '行の「作り直す」を全部付ける・全部外す（全部付いている時に押すと全部外す・一部の時は全部付ける）')}"><input type="checkbox" id="xpMakeAll"> ${th('ui.all', '全部')}</label>
        <button id="xpMakeView">${th('xp.makeView', '見ている難易度だけ')}</button>
        <span class="sub" id="xpMakeNote"></span></div>
      <div class="xpStep">${th('xp.step', '既定の刻み')} <input type="number" id="xpStep" min="1" max="50" step="1"> %
        <span class="sub">${th('xp.stepNote', '（量の既定＝1段下ごとに −刻み・1段上ごとに ＋刻み。行で直した量はそのまま）')}</span>
        <button id="xpStepSave" title="${th('xp.stepSaveT', '今の刻みを既定にする（設定に書く・次に開いた時もこの刻み）')}">${th('xp.stepSave', '既定にする')}</button>
        <span class="sub" id="xpStepNote"></span></div>
      <div id="xpRows"></div>
      <details class="xpDet xpToughDet"><summary>${th('xp.toughSum', '振りにくさの段で何が変わるか（段 0 との違い・見出しの下＝その段で作る難易度）')}</summary>
        <div id="xpToughTbl" class="tgWrap"></div></details></div>
    <div id="xpAsk" class="xpAsk"></div>
    <div id="xpRun" class="xpRun"></div>
    <div id="xpRes" class="xpRes"></div>
    <div class="hint">${th('xp.hint', '派生は「展開する」を押した時だけ作り直す（基準を作り直しても派生はそのまま・「作り直す」を外した難易度は今のまま）。 振りにくさを選ばない行は既定（基準より易しい難易度ほど 1 段ずつ素直）・型の集まりも行の振りにくさの段で決まる（Hard 以下は易しい譜面の型も）。派生は基準の打点から作る（下は弱い打点から間引き、 上は拾った候補から足す・置き方は基準に寄せる）。意思入れは基準にだけ付ける。もう譜面がある難易度は、作ったままのクリップだけ入れ替え、 NLM で直したクリップ・名前に「固定」・利用者のクリップは残す（その範囲には作らない）。展開の前の結果のファイルは out/old/ に控える（履歴にも残る）。')}</div>
    <div class="xpFoot"><span class="sub" id="xpSum"></span><span class="xpSpacer"></span>
      <button id="xpCancel">${th('ui.close', '閉じる')}</button><button id="xpGo" class="main">${th('xp.go', '展開する')}</button></div>
  </div></div>`;
  document.body.appendChild(d);
  d.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Escape' && !askOpen()) close(); });
  d.addEventListener('mousedown', e => { if (e.target === d) d.dataset.down = '1'; });
  d.addEventListener('click', e => { if (e.target === d && d.dataset.down === '1') close(); d.dataset.down = ''; });
  $('xpClose').onclick = close; $('xpCancel').onclick = close;
  $('xpGo').onclick = go;
  $('xpStep').onchange = e => { const v = parseFloat(e.target.value);
    if (isFinite(v) && v >= INFO.step_limits[0] && v <= INFO.step_limits[1]) X.step = Math.round(v * 10) / 10; else e.target.value = X.step;
    render(); };
  $('xpStepSave').onclick = saveStep;
  $('xpRes').addEventListener('click', onResClick);   // 結果の表の警告の数字・場所の一覧（onResClick）
  // 「全部」のチェック（2026-11-23 利用者「展開した後に特定の難易度だけ作り直したい・一括で外せるように」）: 全部付いている時に押す＝全部外す・
  // ほか（一部・無し）＝全部付ける。印は renderRows が今の行に合わせる（一部の時は indeterminate）
  $('xpMakeAll').onchange = () => { const on = makeOf().length < targetsOf().length; targetsOf().forEach(d => { rowState(d).make = on; }); render(); };
  $('xpMakeView').onclick = () => { targetsOf().forEach(d => { rowState(d).make = d === S.view; }); render(); };
}
async function saveStep() {   // 今の刻みを既定に（設定のほかの項目はサーバーがそのまま残す）
  try {
    const r = await api('POST', '/api/expand/step', {step_pct: X.step});
    INFO.step_pct = r.step_pct;
    A.status(tf('xp.stepSaved', '派生の量の既定の刻みを {n}% にした（設定に保存）', {n: r.step_pct}));
  } catch (e) { A.status(tf('xp.stepSaveErr', '既定にできなかった: {err}', {err: e.message}), true); }
  render();
}

// ---- ① 今の難易度 ----
function contentText(r, short = false) {   // 難易度の中身 → 説明（HTML）
  if (!r || !r.exists) return th('xp.c.none', 'まだ無い');
  if (!r.notes) return r.lights ? th('xp.c.lights', 'ノーツ無し（ライトだけ）') : th('xp.c.empty', '空');
  const c = r.clips || {}, parts = [];
  if (r.base) parts.push(`<b class="xpTag base">${th('xp.tag.base', '基準')}</b>`);
  else if (r.kind === 'auto') parts.push(r.derived || r.report ? `<b class="xpTag der">${th('xp.tag.der', '派生')}</b>` : `<b class="xpTag der">${th('xp.tag.made', '作った譜面')}</b>`);
  if (r.make_old && !r.base) parts.push(`<span class="xpTag edit" title="${th('xp.tag.oldT', 'この派生は前の作り方（{was}）のまま＝基準と作り方が違う。展開する（作り直す）と基準と同じ作り方になる', {was: r.make_old})}">${th('xp.tag.old', '前の作り方')}</span>`);
  if (r.kind === 'user') parts.push(`<b class="xpTag user">${th('xp.tag.userMap', '利用者の譜面')}</b>`);
  if (c.edited) parts.push(`<span class="xpTag edit">${th('xp.tag.edited', 'NLM で直したクリップ {n}', {n: c.edited})}</span>`);
  if (c.fixed) parts.push(`<span class="xpTag edit">${th('xp.tag.fixed', '固定 {n}', {n: c.fixed})}</span>`);
  if (c.user && r.kind !== 'user') parts.push(`<span class="xpTag user">${th('xp.tag.user', '利用者のクリップ {n}', {n: c.user})}</span>`);
  if (c.legacy) parts.push(`<span class="xpTag edit">${th('xp.tag.legacy', '前の形式 {n}', {n: c.legacy})}</span>`);
  return parts.join(short ? ' ' : '');
}
function listHTML() {
  const rows = HARD().map(rowOf).filter(r => r && r.exists);
  if (!rows.length) return `<tr><td>${th('ui.noOutFile', '結果のファイルがまだ無い（先に作り直して基準の譜面を作る）')}</td></tr>`;
  return `<tr><th>${th('xp.h.diff', '難易度')}</th><th>${th('xp.h.notes', 'ノーツ')}</th><th>${th('xp.h.nps', '1秒のノーツ')}</th><th title="${esc(STAR_TIP())}">★</th>${partThs()}<th>${th('xp.h.content', '中身')}</th><th>${th('xp.h.export', '書き出す')}</th><th>NJS</th></tr>` +
    rows.map(r => {
      const st = STARS.get(r.diff);
      const star = !r.notes ? '—' : st == null ? '<span class="sub">…</span>' : st === false ? '<span class="sub">?</span>' : (+st.stars).toFixed(2);
      return `<tr class="${r.base ? 'xpBaseRow' : ''}"><td><b>${esc(T(r.diff))}</b></td><td>${r.notes || 0}</td><td>${nps(r.nps)}</td><td>${star}</td>${partTds(r.diff, r.notes && st)}
        <td>${contentText(r, true)}</td><td>${r.export ? '○' : '<span class="sub">—</span>'}</td><td>${r.njs ?? ''}${njsTag(r)}</td></tr>`;
    }).join('');
}
// NJS の札（3D で決めた基準の NJS・NLM で決めた値・app/njsbase.py）
const njsTag = r => r.njs_decided != null && !r.njs_user
  ? ` <span class="xpTag base" title="${th('xp.njs3dT', '3D で決めた基準の NJS（これから作る派生は 決めた値＋式の差）')}">${th('xp.njs3d', '3D で決めた')}</span>`
  : r.njs_user ? ` <span class="xpTag edit" title="${th('xp.njsNlmT', 'NLM で直した NJS（作り直し・展開で触らない）')}${r.base ? th('xp.njsNlmBaseT', '・基準の NJS に使う（これから作る派生はこの値＋式の差）') : ''}` +
    `${r.njs_decided != null ? th('xp.njsNlmAfterT', '・3D で決めた {v} より後に直した＝NLM の値が勝つ', {v: r.njs_decided}) : ''}">NLM</span>` : '';
let RGEN = 0;   // 一覧の★を聞き直した回（STARS.clear の後に、前に聞いた古い答えを入れない）
async function rateAll() {   // 一覧の★（測った答えがあればすぐ・無ければ少し待つ。見ている難易度の答えか view_diff で確かめる）。難易度ごとに同時に聞く
  const gen = RGEN;          // （前は 1 つずつで、測っていない難易度が 5 つあると最後の★まで 6〜8 秒）
  const rows = (INFO.diffs || []).filter(r => r.exists && r.notes && !STARS.has(r.diff));
  rows.forEach(r => STARS.set(r.diff, null));
  await Promise.all(rows.map(async r => {
    let v = false;
    for (let i = 0; i < 6; i++) {
      try {
        const a = await api('GET', `/api/rating?wait=5&file=${encodeURIComponent(S.file)}&diff=${r.diff}`);
        if (a.state === 'running') continue;
        v = a.state === 'done' && a.stars != null && (a.view_diff == null ? r.base : a.view_diff === r.diff) ? a : false;
      } catch (e) { v = false; }
      break;
    }
    if (gen !== RGEN) return;
    STARS.set(r.diff, v);
    if ($('xpList')) $('xpList').innerHTML = listHTML();
  }));
}
const restars = () => { RGEN++; STARS.clear(); };

// ---- ② ③ 基準の置き場所・上と下の数 ----
const idx = d => ORDER().indexOf(d);
const targetsOf = (x = X) => {   // 置き場所と上・下の数 → 派生の難易度（難しい順＝画面の並び。作る順はサーバーが決める）
  const o = ORDER(), i = idx(x.base), out = [];
  for (let k = 1; k <= x.up && i + k < o.length; k++) out.push(o[i + k]);
  for (let k = 1; k <= x.down && i - k >= 0; k++) out.push(o[i - k]);
  return out.sort(byHard);
};
// 置き直した後の各難易度の中身（入れ替える時は今の基準の場所へ置き場所の中身が来る）
function after(d) {
  const from = INFO.base;
  if (X.base === from) return rowOf(d);
  if (d === X.base) return Object.assign({}, rowOf(from), {base: true});
  if (d === from) { const r = rowOf(X.base); return r && r.exists && (r.notes || r.lights) ? Object.assign({}, r, {base: false, moved: true}) : null; }
  return rowOf(d);
}
function seg(id, items, cur, pick) {   // 並んだボタン（1つ選ぶ）。items＝[{v, t, sub, title, dis}]
  const el = $(id);
  el.innerHTML = items.map((it, i) => `<button data-i="${i}" class="${same(it.v, cur) ? 'on' : ''}" ${it.dis ? 'disabled' : ''} title="${esc(it.title || '')}">${esc(it.t)}${it.sub != null ? `<small>${esc(it.sub)}</small>` : ''}</button>`).join('');
  el.querySelectorAll('button').forEach(b => b.onclick = () => { pick(items[+b.dataset.i].v); render(); });
}
function renderBase() {
  const from = INFO.base;
  seg('xpBase', HARD().map(d => { const r = rowOf(d);
    return {v: d, t: T(d), sub: d === from ? t('xp.nowBase', '今の基準') : r && r.notes ? tf('xp.hasMap', '譜面あり {n}', {n: r.notes}) : '',
            title: d === from ? t('xp.nowBaseT', '今の基準（意思入れで作り直している難易度）') : r && r.notes ? tf('xp.hasMapT', '{diff} にはもう譜面がある（置くと入れ替えるか聞く）', {diff: T(d)})
              : tf('xp.emptyT', '{diff} は空', {diff: T(d)})}; }),
      X.base, v => { X.base = v; clampUD(); });
  const occ = rowOf(X.base);
  $('xpBaseNote').innerHTML = X.base === from ? th('xp.baseKeep', '基準は {b}{diff}{/b} のまま（NJS は NLM で直した値ならそのまま・ほかは 3D で決めた値か★・BPM・難易度の式で書き直す）。', {diff: T(from)})
    : th('xp.baseMove', '基準（今の {from} の譜面）を {b}{to}{/b} へ置き直す（クリップ・ライト・NJS・書き出す印ごと。アプリが書いた NJS は置いた先の難易度の式で書き直す）。', {from: T(from), to: T(X.base)}) +
      (occ && occ.exists && (occ.notes || occ.lights) ? `<br><span class="warnTxt">${th('xp.baseOcc', '{diff} にはもう譜面がある（{n} ノーツ・{what}） ＝展開する時に、入れ替える（今の {diff} の譜面は {from} へ）か聞く。',
        {diff: T(X.base), n: occ.notes, what: raw(contentText(occ, true).replace(/<[^>]+>/g, '')), from: T(from)})}</span>` : '') +
      `<br><span class="sub">${th('xp.baseGoOn', '意思入れ・作り直し・別の案・履歴は、置き直した難易度で続ける。')}</span>`;
  // 基準の NJS（後ろの「（これから作る派生の NJS は…）」は 3 つの言い方に共通）
  const tail = raw(th('xp.njsBaseTail', '（これから作る派生の NJS は この値＋（派生の式 − 基準の式）・作ってある派生はそのまま・3D の「譜面に使う」で変える）'));
  if (INFO.njs_base_used != null) $('xpBaseNote').innerHTML += `<br><span class="xpNjsBase${INFO.njs_base_from === 'nlm' ? ' nlm' : ''}">` +
    (INFO.njs_base_from !== 'nlm' ? th('xp.njsBase3d', '基準の NJS は 3D で決めた {b}{v}{/b}{tail}', {v: INFO.njs_base_used, tail})
      : INFO.njs_base != null ? th('xp.njsBaseNlmAfter', '基準の NJS は NLM で直した {b}{v}{/b}（NLM の値を使う・3D で決めた {d} より後）{tail}', {v: INFO.njs_base_used, d: INFO.njs_base, tail})
      : th('xp.njsBaseNlm', '基準の NJS は NLM で直した {b}{v}{/b}（NLM の値を使う）{tail}', {v: INFO.njs_base_used, tail})) + '</span>';
}
function clampUD() {
  const i = idx(X.base), n = ORDER().length;
  X.up = Math.min(X.up, n - 1 - i); X.down = Math.min(X.down, i);
}
function renderUD() {
  const i = idx(X.base), n = ORDER().length, o = ORDER();
  const nums = (max, dir) => Array.from({length: max + 1}, (_, k) => ({v: k, t: String(k),
    sub: k ? (dir > 0 ? o.slice(i + 1, i + 1 + k) : o.slice(i - k, i)).reverse().map(T).join(t('ui.sep', '・')) : t('ui.none', 'なし')}));   // 難しい方から
  seg('xpUp', nums(n - 1 - i, 1), X.up, v => { X.up = v; });
  seg('xpDown', nums(i, -1), X.down, v => { X.down = v; });
}

// ---- ④ 派生ごとの行 ----
// 派生の既定の覚えの鍵＝曲（結果のファイル）・曲の振りにくさ（窓を開いた時の INFO.tough＝サーバーが既定を決めた物と同じ）・基準・刻み
// （2026-11-27・前は基準と刻みだけで、同じ画面のまま別の曲を同じ基準・刻みで展開すると前の曲の既定が派生になった）
const planKey = () => `${S.file}|${(INFO && INFO.tough) || 0}|${X.base}|${X.step}`;
const planOf = d => (PLAN[planKey()] || {})[d];
function rowState(d) {
  if (!X.rows[d]) X.rows[d] = {pct: null, make: true, tough: undefined};
  if (X.rows[d].make === undefined) X.rows[d].make = true;
  return X.rows[d];
}
// 振りにくさの既定（automap/library_setting.tough_default と同じ決まり・曲の段は INFO.tough＝作業ファイルの place.tough）
function toughDefault(d) {
  const st = toughSteps(), lo = st[0], hi = st[st.length - 1], b = (INFO && INFO.tough) || 0, i = idx(X.base), j = idx(d);
  return Math.max(lo, Math.min(hi, j < i ? b - (i - j) : b));
}
const toughOf = d => { const r = rowState(d); return r.tough !== undefined ? r.tough : toughDefault(d); };
// 振りにくさの段の表（2026-11-26・library.js の toughTable＝量と難しさの窓と同じ表）: 見出しの下にその段で作る難易度（基準は曲の段・作り直す派生は行の段）
function renderTough() {
  const el = $('xpToughTbl'); if (!el) return;
  const use = {};
  const add = (v, d) => { (use[v] = use[v] || []).push(T(d)); };
  [...makeOf(), X.base].sort(byHard).forEach(d => add(d === X.base ? ((INFO && INFO.tough) || 0) : toughOf(d), d));
  const heads = Object.fromEntries(Object.entries(use).map(([v, ds]) => [v, ds.join(t('ui.sep', '・'))]));
  el.innerHTML = toughTable({heads, note: th('xp.toughNote', '「—」は段 0 と同じ・薄い緑の帯は難易度が使う段（見出しの下・派生の段は上の行の「振りにくさ」で選ぶ）。区間の指示「横の振り」「両手の向き」を付けた所はそちらが勝つ。{more}', {more: TOUGH_NOTE})});
}
const makeOf = (x = X) => targetsOf(x).filter(d => rowState(d).make !== false);   // 作り直す派生（画面の並び）
const prevOf = d => ((INFO && INFO.expand && INFO.expand.targets) || []).find(t => t.diff === d);   // 前に展開した時のその派生の設定
const ratioOf = d => { const r = rowState(d), pl = planOf(d); return r.pct != null ? r.pct / 100 : pl ? pl.ratio : null; };
function keepText(d) {   // その難易度にもう譜面がある時の扱い
  const r = after(d);
  if (!r || !r.exists || !r.notes) return `<span class="sub">${th('xp.keepEmpty', '空＝新しく作る（書き出す印も付ける）')}</span>`;
  const c = r.clips || {}, src = r.moved ? th('xp.keepSwap', '（今の {diff} の譜面が入れ替わって来る）', {diff: T(X.base)}) : '';
  if (r.kind === 'user') return `<span class="warnTxt">${th('xp.keepUser', '利用者の譜面（クリップ {n}）は残す＝その範囲には作らない', {n: c.user})}</span>${src}<br><span class="sub">${th('xp.keepUserHint', '作り直したいなら NLM でクリップを消すか、別の難易度へ')}</span>`;
  const keep = [c.edited ? tf('xp.tag.edited', 'NLM で直したクリップ {n}', {n: c.edited}) : '', c.fixed ? tf('xp.keepFixed', '「固定」{n}', {n: c.fixed}) : '',
                c.user ? tf('xp.tag.user', '利用者のクリップ {n}', {n: c.user}) : '',
                c.legacy ? tf('xp.keepLegacy', '前の形式のクリップ {n}（直したか分からない）', {n: c.legacy}) : ''].filter(Boolean);
  return th('xp.keepApp', '作ったままのクリップ {n} は入れ替える{src}', {n: c.app || 0, src: raw(src)}) +
    (keep.length ? `<br><span class="warnTxt">${th('xp.keepRest', '{list} は残す（その範囲には作らない）', {list: keep.join(t('ui.sep', '・'))})}</span>` : '');
}
// 振りにくさの選び（2026-12-08 利用者「上が動きが大きくなる・下が簡単になる並びに」）: 「既定」の下は +3 よく動く → −2 かなり素直
// （縦の並びは上＝難しい＝この窓の一覧と同じ。量と難しさの窓・段の表の横の並びは −2 → +3 のまま）
function overSelects(d) {   // 振りにくさ（既定＝曲の段から難易度の段の数で）・その段の型の集まり
  const r = rowState(d), ct = r.tough === undefined ? 'inherit' : r.tough, td = toughDefault(d);
  const opt = (v, txt, cur, tip = '') => `<option value='${JSON.stringify(v)}' ${JSON.stringify(v) === JSON.stringify(cur) ? 'selected' : ''}${tip ? ` title="${esc(tip)}"` : ''}>${esc(txt)}</option>`;
  const tOpts = [opt('inherit', tf('xp.toughDef', '既定: {tough}', {tough: toughText(td)}), ct, t('xp.toughDefT', '曲の振りにくさ（量と難しさの窓）から、基準より易しい難易度は 1 段ごとに 1 段素直に（難しい難易度は曲のまま）')),
    ...toughSteps().slice().reverse().map(v => opt(v, toughText(v), ct, toughTip(v)))].join('');
  return `<div class="xpOver"><label title="${th('xp.toughT', '振りの曲がりと移動の大きさ（−2 かなり素直〜+3 よく動く・+2 から両手同時の斜めのずれも少し・+3 は横の振りも）と、くじが型を取る譜面・型の珍しさ（段ごとの違いは下の「振りにくさの段で何が変わるか」）。{more}', {more: TOUGH_NOTE})}">${th('xp.tough', '振りにくさ')} <select class="xpTough">${tOpts}</select></label></div>
    <div class="sub xpTypes">${th('xp.types', '型: {types}', {types: typesText(toughOf(d), d)})}</div>`;
}
function skipText(d) {   // 作り直さない行の説明（今の譜面のまま・前に作った時の設定・入れ子がずれる知らせ）
  const r = after(d), p = prevOf(d);
  const now = !r || !r.exists || !r.notes ? th('xp.skipNone', '{b}作らない{/b}（{diff} はまだ無い）', {diff: T(d)}) : th('xp.skipKeep', '{b}今のまま{/b}（ノーツ {n}）', {n: r.notes});
  const was = p ? `<div class="sub">${th('xp.was', '前に作った時: 量 {pct}・振りにくさ {tough}', {pct: p.ratio != null ? Math.round(p.ratio * 1000) / 10 + '%' : '?',
    tough: p.tough != null ? toughText(p.tough) : t('xp.default', '既定')})}</div>` : '';
  return now + was + nestWarn(d);
}
function nestWarn(d) {   // 作り直さない下の派生と基準の間に、作り直す派生がある＝入れ子（下の打点が1つ上にもある）がずれ得る
  if (rowState(d).make !== false || idx(d) > idx(X.base)) return '';
  const mid = makeOf().filter(e => idx(e) < idx(X.base) && idx(e) > idx(d));
  return mid.length ? `<div class="warnTxt">${th('xp.nestWarn', '{mid} を作り直すので、{diff} の打点が {mid} に無いことがある（{diff} も作り直すとそろう）', {mid: mid.map(T).join(t('ui.sep', '・')), diff: T(d)})}</div>` : '';
}
// 量の欄（2026-11-09 利用者「％を変えると位置がずれて同じ場所でクリックを続けられない」）: 前は 1 回目に変えると「既定」のボタンが出て
// 「（既定 120%・直した値）」が 2 行に折り返し、自動の列の幅が組み直され（量の列 247→262px）、真ん中寄せの欄が 33px 上へ動き、表を作り直して
// 欄の選びも外れていた。→ 列の幅は固定（colgroup・table-layout: fixed）・欄は上寄せ・下の 2 行は 1 行ずつ折り返さない（等幅の数字）・
// 「既定」のボタンは場所を取ったまま見えなくする・量を変えた時は表を作り直さずにその行の字だけ書き換える（updPct）
const pctNum = v => Math.round(v * 1000) / 10;
const pctBad = d => { const v = ratioOf(d); return v != null && (v < INFO.ratio_range[0] || v > INFO.ratio_range[1]); };
function pctLines(d) {   // 量の欄の下の 2 行（1秒のノーツの見込み・既定）
  const pl = planOf(d), ratio = ratioOf(d), r = rowState(d), b = after(X.base), bn = b && b.nps;
  const rr = INFO.ratio_range;
  return [bn && ratio ? th('xp.npsTo', '1秒 {from} → 約 {b}{to}{/b}', {from: nps(bn), to: nps(bn * ratio)}) : th('xp.npsToNone', '1秒 {from} → {sub}—{/sub}', {from: nps(bn)}),
    pctBad(d) ? th('xp.pctRange', '{bad}{lo}〜{hi}% の間で{/bad}', {lo: Math.round(rr[0] * 100), hi: Math.round(rr[1] * 100)})
      : pl ? th('xp.pctDef', '既定 {n}%', {n: pctNum(pl.ratio)}) + (r.pct != null ? `<span class="xpMod">${th('xp.pctMod', '・直した値')}</span>` : '') : th('xp.pctCounting', '既定を数えている…')];
}
function updPct(tr, d) {   // 量を変えた行の字だけ書き換える（表を作り直さない＝欄の場所・選び・押し続けている矢印はそのまま）
  const r = rowState(d), pl = planOf(d), [a, b] = pctLines(d), rs = tr.querySelector('.xpReset');
  tr.querySelector('.xpPctNps').innerHTML = a; tr.querySelector('.xpPctDef').innerHTML = b;
  tr.querySelector('.xpPct').classList.toggle('xpBadIn', pctBad(d));
  rs.style.visibility = r.pct != null && pl ? 'visible' : 'hidden';
  if (pl) rs.title = tf('xp.resetT', '既定（{n}%）に戻す', {n: pctNum(pl.ratio)});
  renderFoot();
}
const plansReady = () => targetsOf().every(d => planOf(d));
function renderRows() {
  const ts = targetsOf(), el = $('xpRows'), b = after(X.base);
  if (!ts.length) { el.classList.remove('xpWait', 'xpWaitShow'); el.innerHTML = '<div class="sub">' + (X.base !== INFO.base ? th('xp.noTargetsMove', '作る難易度が無い（③ で上か下を 1 つ以上）。置き直すだけなら「展開する」で置き直す')
    : th('xp.noTargets', '作る難易度が無い（③ で上か下を 1 つ以上）')) + '</div>'; return; }
  // 作り直すと欄が入れ替わる＝量の欄を選んでいたら、作り直した後も同じ行の欄を選ぶ（矢印のキーで続けて変えられる）
  const fa = document.activeElement, ftr = fa && fa.classList && fa.classList.contains('xpPct') ? fa.closest('#xpRows tr[data-d]') : null;
  const fd = ftr ? ftr.dataset.d : null;
  const bn = b && b.nps;
  const baseRow = `<tr class="xpBaseRow"><td><b>${esc(T(X.base))}</b><div class="sub">${th('xp.tag.base', '基準')}</div></td>
      <td><div class="xpPctLine">100%</div><div class="sub xpPctNps">${th('xp.nps', '1秒 {n}', {n: nps(bn)})}</div><div class="sub xpPctDef">${th('xp.asIs', '今の譜面のまま')}</div></td>
      <td><span class="sub">${th('xp.songSet', '曲の設定（振りにくさ {tough}・型 {types}）', {tough: toughText((INFO && INFO.tough) || 0), types: INFO.types || ''})}</span></td>
      <td class="xpKeep"><span class="sub">${X.base !== INFO.base ? th('xp.baseHere', '今の {diff} の譜面をここへ置き直す', {diff: T(INFO.base)}) : th('xp.baseEffect', '指示・作り直しはこの難易度に効く')}</span></td></tr>`;
  const all = [...ts, X.base].sort(byHard);   // 上＝一番難しい。基準の行もその並びの中に
  const ready = plansReady();
  el.innerHTML = `<table class="xpTbl xpRowsTbl"><colgroup><col class="xpC1"><col class="xpC2"><col><col class="xpC4"></colgroup>
    <tr><th>${th('xp.h.diff', '難易度')}</th><th>${th('xp.h.amount', '量')}<span class="sub">${th('xp.h.amountSub', '（基準の1秒のノーツに対する割合）')}</span></th><th>${th('xp.h.tough', '振りにくさ・型の集まり')}</th><th>${th('xp.h.keep', 'もう譜面がある時')}</th></tr>` +
    all.map(d => d === X.base ? baseRow : (() => {
      const pl = planOf(d), ratio = ratioOf(d), r = rowState(d), up = idx(d) > idx(X.base), mk = r.make !== false;
      const pct = ratio != null ? pctNum(ratio) : '';
      const n = Math.abs(idx(d) - idx(X.base));
      const head = `<td><b>${esc(T(d))}</b><div class="sub">${up ? th('xp.upN', '上 {n} 段', {n}) : th('xp.downN', '下 {n} 段', {n})}${d === S.view ? th('xp.viewing', '・見ている') : ''}</div>
          <label class="xpMake" title="${th('xp.makeT', '外すと、この難易度は今の譜面のまま（作り直さない）')}"><input type="checkbox" class="xpMk" ${mk ? 'checked' : ''}> ${th('xp.make', '作り直す')}</label></td>`;
      if (!mk) return `<tr data-d="${d}" class="xpSkip">${head}<td colspan="3">${skipText(d)}</td></tr>`;
      const [la, lb] = pctLines(d);
      return `<tr data-d="${d}">${head}
        <td><div class="xpPctLine"><input type="number" class="xpPct${pctBad(d) ? ' xpBadIn' : ''}" min="${Math.round(INFO.ratio_range[0] * 100)}" max="${Math.round(INFO.ratio_range[1] * 100)}" step="1" value="${pct}"> %
            <button class="xpReset" title="${pl ? th('xp.resetT', '既定（{n}%）に戻す', {n: pctNum(pl.ratio)}) : ''}" style="visibility:${r.pct != null && pl ? 'visible' : 'hidden'}">${th('xp.defBtn', '既定')}</button></div>
          <div class="sub xpPctNps">${la}</div><div class="sub xpPctDef">${lb}</div></td>
        <td>${overSelects(d)}
          <div class="sub xpPlanNote">${esc(planNote(pl))}</div></td>
        <td class="xpKeep">${keepText(d)}${nestWarn(d)}</td></tr>`;
    })()).join('') + '</table>' +
    // 派生の既定（POST /api/expand/plan）を待つ間は、行を薄く見せて上に「準備中」（行の場所はそのまま取っておく・ふつうはすぐ返る）
    (ready ? '' : `<div class="xpWaitMsg"><span class="genSpin"></span><div>${th('xp.planWait', '{b}準備中{/b}…派生ごとの既定（量の割合・振りにくさ）を読んでいる')}</div></div>`);
  el.classList.toggle('xpWait', !ready);
  if (ready) el.classList.remove('xpWaitShow');
  else setTimeout(() => { if (el.classList.contains('xpWait')) el.classList.add('xpWaitShow'); }, 200);   // すぐ返る時はちらつかせない
  el.querySelectorAll('tr[data-d]').forEach(tr => {
    const d = tr.dataset.d, r = rowState(d), q = s => tr.querySelector(s);
    q('.xpMk').onchange = e => { r.make = e.target.checked; render(); };
    if (r.make === false) return;
    const pin = q('.xpPct'), rs = q('.xpReset');
    // 矢印・打ち込みのたびに（input）: 数なら量にして字だけ書き換える（打ちかけの欄はそのまま）。決めた時（change）: 数でなければ既定に戻す
    pin.oninput = e => { const v = parseFloat(e.target.value); if (isFinite(v)) { r.pct = v; updPct(tr, d); } };
    pin.onchange = e => { const v = parseFloat(e.target.value); r.pct = isFinite(v) ? v : null;
      if (r.pct == null) { const x = ratioOf(d); e.target.value = x != null ? pctNum(x) : ''; }
      updPct(tr, d); };
    rs.onclick = () => { r.pct = null; const x = ratioOf(d); pin.value = x != null ? pctNum(x) : ''; updPct(tr, d); };
    const pick = v => { v = JSON.parse(v); return v === 'inherit' ? undefined : v; };
    q('.xpTough').onchange = e => { r.tough = pick(e.target.value); render(); };   // render が段の表（renderTough）も描き直す
  });
  if (fd) { const n = el.querySelector(`tr[data-d="${fd}"] .xpPct`); if (n) n.focus({preventScroll: true}); }
  const mk = makeOf(), skip = ts.filter(d => !mk.includes(d));
  const sep = t('ui.sep', '・');
  $('xpMakeNote').textContent = !skip.length ? t('xp.makeAllNote', '全部の派生を作り直す') : !mk.length ? t('xp.makeNone', '作り直す派生が無い（行の「作り直す」に印を付ける）')
    : tf('xp.makeSome', '作り直す: {make}・今のまま: {keep}', {make: mk.map(T).join(sep), keep: skip.map(T).join(sep)});
  const ma = $('xpMakeAll'); ma.checked = !skip.length; ma.indeterminate = !!skip.length && !!mk.length;
  $('xpMakeView').disabled = !S.view || !ts.includes(S.view);
  $('xpMakeView').title = S.view && ts.includes(S.view) ? tf('xp.makeViewT', '見ている {diff} だけを作り直す', {diff: T(S.view)}) : t('xp.makeViewNo', '派生を見ている時に使う（上の列の「見る」で派生を選ぶ）');
}
const PLANNING = new Set();   // 数えている（基準|刻み|難易度）
async function loadPlans() {   // 置き場所の基準・刻みでの派生の既定（量の割合・型の範囲）を聞く（型の範囲はサーバーが覚える＝刻みを変えても速い）
  const base = X.base, step = X.step, key = planKey();
  const ts = targetsOf().filter(d => !(PLAN[key] || {})[d] && !PLANNING.has(key + '|' + d));
  if (!ts.length || HOLD) return;
  ts.forEach(d => PLANNING.add(key + '|' + d));
  try {
    const r = await api('POST', '/api/expand/plan', {file: S.file, base, targets: ts, step_pct: step});
    PLAN[key] = Object.assign(PLAN[key] || {}, r.plans);
  } catch (e) {   // 数えられない＝量は刻みの既定・型は曲の設定（もう一度数えに行かない）
    A.status(tf('xp.planFail', '派生の既定を数えられなかった: {err}', {err: e.message}), true);
    PLAN[key] = PLAN[key] || {};
    // note は作業ファイルの expand にも入る（控え＝日本語のまま・前と同じ）。画面は err から今の言語で（planNote）
    ts.forEach(d => { PLAN[key][d] = {ratio: stepRatio(base, d, step), note: '既定を読めなかった: ' + e.message, err: e.message}; });
  } finally { ts.forEach(d => PLANNING.delete(key + '|' + d)); }
  if (key === planKey()) render();
}

// 派生の既定の説明（画面の字）: サーバーが今の言語で作った note_ui（無い時は note＝作業ファイルに入る日本語の説明）・読めなかった時は今の言語で
const planNote = pl => !pl ? '' : pl.err != null ? tf('xp.planErr', '既定を読めなかった: {err}', {err: pl.err}) : (pl.note_ui || pl.note || '');
function render() {
  if (!INFO) return;
  // 曲名は利用者のデータ（字のまま入れる＝曲名を span で分けると日本語の画面の字の並びが少しずれる）
  $('xpSong').textContent = tf('xp.songLine', '{song}・基準 {diff}・振りにくさ {tough}', {song: S.song, diff: T(INFO.base), tough: toughText((INFO && INFO.tough) || 0)});
  $('xpList').innerHTML = listHTML();
  renderBase(); renderUD(); renderRows(); renderTough(); loadPlans();
  if (document.activeElement !== $('xpStep')) $('xpStep').value = X.step;
  $('xpStep').min = INFO.step_limits[0]; $('xpStep').max = INFO.step_limits[1];
  $('xpStepSave').disabled = X.step === STEP0();
  $('xpStepNote').textContent = X.step === STEP0() ? (STEP0() === INFO.step_default ? tf('xp.stepNow', '（今の既定 {n}%）', {n: STEP0()})
      : tf('xp.stepNowFirst', '（今の既定 {n}%・最初の既定は {first}%）', {n: STEP0(), first: INFO.step_default}))
    : tf('xp.stepOnce', '（今の既定は {n}%・この展開だけ {step}% にする時は「既定にする」を押さなくてよい）', {n: STEP0(), step: X.step});
  renderFoot();
}
// 展開が終わった後のボタン（2026-11-09 利用者「展開が終わったら『展開する』の色を落として『閉じる』に色を」）: 展開し終えた時の設定
// （DONE_SIG）のままなら「閉じる」を強調（次に押すのは閉じる）・設定を変えた・もう一度始めた・窓を開き直したら「展開する」を強調に戻す。
// やめた・失敗した時は「展開する」のまま
const sigOf = () => JSON.stringify([X.base, X.up, X.down, X.step, X.rows]);
function renderFoot() {   // 下の列（何を作るか・「展開する」を押せるか・どちらのボタンを強調するか）
  if (!INFO || !X) return;
  const ts = makeOf(), skip = targetsOf().filter(d => !ts.includes(d)), moving = X.base !== INFO.base;
  const fresh = !!DONE_SIG && !RUN && DONE_SIG === sigOf();
  const sep = t('ui.sep', '・');
  $('xpSum').textContent = (fresh ? t('xp.sumDone', 'この設定で展開した') + sep : '') + (!ts.length && !moving ? '' : [moving ? tf('xp.sumMove', '基準を {from} → {to}', {from: T(INFO.base), to: T(X.base)}) : '',
    ts.length ? tf('xp.sumMake', '作る: {list}', {list: ts.map(T).join(sep)}) : '', skip.length ? tf('xp.sumKeep', '今のまま: {list}', {list: skip.map(T).join(sep)}) : ''].filter(Boolean).join(sep));
  const bad = ts.some(d => { const v = ratioOf(d); return v == null || v < INFO.ratio_range[0] || v > INFO.ratio_range[1]; });
  $('xpGo').disabled = !!RUN || !INFO.exists || (!ts.length && !moving) || bad || INFO.busy;
  $('xpGo').title = !INFO.exists ? t('xp.goNoFile', '結果のファイルがまだ無い（先に作り直す）') : INFO.busy ? t('ui.songBusy', 'この曲は今作り直している')
    : bad ? (plansReady() ? t('xp.goNoRatio', '量の割合がまだ決まっていない') : t('xp.goPrep', '準備中（派生の既定を読んでいる）'))
    : !ts.length && !moving ? t('xp.goNoMake', '作り直す派生が無い（④ の行の「作り直す」に印を付ける）') : fresh ? t('xp.goDone', 'この設定ではもう展開した（もう一度作り直す時だけ押す）') : '';
  $('xpGo').classList.toggle('main', !fresh);
  $('xpCancel').classList.toggle('main', fresh);
}

// ---- 窓 ----
async function load() {
  const q = encodeURIComponent(S.file);
  INFO = await api('GET', '/api/expand?file=' + q);
  try { await libraryInfo(); } catch (e) {}   // 振りにくさの段と表・段ごとの型の集まり（library.js が覚える）
}
function initX() {   // 初めの値: 前に展開した設定（作業ファイルの expand）・無ければ基準のまま・下を 2 つ
  const e = INFO.expand, base = INFO.base, rows = {};
  ((e && e.targets) || []).forEach(t => {   // 前の行の型の範囲・型の頻度・★の帯・置き方の難しさはサーバーが読む時に外す・読み替える（library_setting.migrate_work）
    rows[t.diff] = {pct: t.ratio != null && !t.auto_ratio ? Math.round(t.ratio * 1000) / 10 : null, make: true,
                    tough: typeof t.tough === 'number' ? t.tough : undefined}; });
  X = {base, up: 0, down: 0, rows, step: STEP0()};
  if (e && e.base === base) { X.up = e.up || 0; X.down = e.down || 0; }
  else if (!e) X.down = Math.min(2, idx(base));
  clampUD();
  // 派生を見ている時に開いた＝見ている難易度だけ作り直す（ほかは今のまま・「全部」で戻せる）
  if (S.view && targetsOf().includes(S.view)) targetsOf().forEach(d => { rowState(d).make = d === S.view; });
}
async function open() {
  if (!S.file) return;
  if (!$('xpDlg')) build();
  const dlg = $('xpDlg'), shown = dlg.style.display === 'flex';
  // 一覧（GET /api/expand・初めは GET /api/library も）はふつう 0.1 秒ほど。遅い時（作り直しで混んでいる等）だけ、先に窓を出して「準備中」
  const slow = shown ? null : setTimeout(() => { dlg.classList.add('xpLoad'); dlg.style.display = 'flex'; }, 250);
  try { await load(); } catch (e) { clearTimeout(slow); dlg.classList.remove('xpLoad'); if (!shown) close(); A.status(tf('xp.loadFail', '難易度の一覧を読めなかった: {err}', {err: e.message}), true); return; }
  finally { clearTimeout(slow); }
  restars();
  initX();
  DONE_SIG = null;   // 開き直した＝次に押すのは「展開する」
  $('xpAsk').innerHTML = ''; $('xpAsk').style.display = 'none';
  if (!RUN) { $('xpRun').innerHTML = ''; }
  $('xpRes').innerHTML = RES && RES.file === S.file ? resultHTML(RES) : '';   // 前の結果はその曲の時だけ（別の曲の結果を出さない）
  render();
  dlg.classList.remove('xpLoad');
  dlg.style.display = 'flex';
  rateAll();
  if (!RUN) {   // 画面を開き直した時: 動いている展開があれば続きを見る
    try { const j = (await api('GET', '/api/expand/jobs?file=' + encodeURIComponent(S.file))).find(q => q.state === 'running');
      if (j) follow(j.id, {base: j.base, src: j.src}); } catch (e) {}
  }
}
function close() { if ($('xpDlg')) $('xpDlg').style.display = 'none'; }

// 窓の中の確かめ（入れ替える／やめる）→ Promise<bool>
const askOpen = () => $('xpAsk') && $('xpAsk').style.display !== 'none';
function ask(html, yes, no) {
  return new Promise(res => {
    const el = $('xpAsk');
    el.innerHTML = `<div class="xpAskMsg">${html}</div><div class="xpAskBtns"><button id="xpAskNo">${esc(no)}</button><button id="xpAskYes" class="main">${esc(yes)}</button></div>`;
    el.style.display = 'block';
    const done = v => { el.style.display = 'none'; el.innerHTML = ''; res(v); };
    $('xpAskYes').onclick = () => done(true); $('xpAskNo').onclick = () => done(false);
    el.scrollIntoView({block: 'nearest'});
  });
}

// ---- 展開する ----
function request(swap) {   // 作り直す派生だけ（作り直さない派生は送らない＝今の譜面のまま・入れ子の相手なら作る側がその譜面を読む）
  return {file: S.file, from: INFO.base, base: X.base, swap: !!swap,
          targets: makeOf().map(d => ({diff: d, ratio: Math.round(ratioOf(d) * 10000) / 10000,
                                       tough: rowState(d).tough ?? null}))};   // 振りにくさ（null＝既定＝サーバーも同じ決まり・型の集まりも段から）
}
function settingOf() {   // 作業ファイルの expand（次に開いた時の初めの値）: 作り直す派生は今の設定・作り直さない派生は前に作った時の設定のまま
  return {at: new Date().toISOString().slice(0, 19), from: INFO.base, base: X.base, up: X.up, down: X.down, step_pct: X.step,
          targets: targetsOf().map(d => {
            const r = rowState(d), pl = planOf(d);
            if (r.make === false) return prevOf(d) || null;
            return Object.assign({diff: d, ratio: ratioOf(d), auto_ratio: r.pct == null, note: pl ? pl.note : undefined},
                                 r.tough !== undefined ? {tough: r.tough} : {});
          }).filter(Boolean)};
}
async function go() {
  if (RUN || $('xpGo').disabled) return;
  let body = request(false);
  let dry;
  try { dry = await api('POST', '/api/expand/start', Object.assign({dry: true}, body)); }
  catch (e) { A.status(tf('xp.cannot', '展開できない: {err}', {err: e.message}), true); $('xpRun').innerHTML = `<div class="bad">${th('xp.cannot', '展開できない: {err}', {err: e.message})}</div>`; return; }
  if (dry.need_swap) {
    const occ = rowOf(X.base);
    const ok = await ask(th('xp.askSwap', '{b}{diff}{/b} にはもう譜面があります（{n} ノーツ・{what}）。{br} 入れ替えると、今の {diff} の譜面は {b}{from}{/b} へ移ります（消えません）。',
        {diff: T(X.base), n: occ ? occ.notes : '?', what: raw(occ ? contentText(occ, true) : ''), from: T(INFO.base)}) +
      (makeOf().includes(INFO.base) ? `<br><span class="warnTxt">${th('xp.askSwapDer', '{diff} も派生として作るので、移った譜面の作ったままのクリップは入れ替わります（NLM で直した所・利用者のクリップは残る）。', {diff: T(INFO.base)})}</span>` : ''),
      t('xp.askSwapGo', '入れ替えて展開する'), t('ui.cancel', 'やめる'));
    if (!ok) { A.status(t('xp.askSwapNo', '難易度の展開をやめた')); return; }
    body = request(true);
    try { dry = await api('POST', '/api/expand/start', Object.assign({dry: true}, body)); }
    catch (e) { A.status(tf('xp.cannot', '展開できない: {err}', {err: e.message}), true); return; }
  }
  // 作業ファイルに基準（diff）と今の設定（expand）を入れて保存してから始める
  const prevDiff = S.W.diff, moving = X.base !== INFO.base;
  const setting = settingOf();
  commit(W => { if (moving) W.diff = X.base; W.expand = setting; }, {force: true});   // 派生を見ていても書く（展開の窓は派生を直す所）
  await saveWork();
  let id;
  try { ({id} = await api('POST', '/api/expand/start', body)); }
  catch (e) {
    if (moving) { commit(W => { W.diff = prevDiff; }, {force: true}); await saveWork(); }
    A.status(tf('xp.startFail', '展開を始められなかった: {err}', {err: e.message}), true); $('xpRun').innerHTML = `<div class="bad">${th('xp.startFail', '展開を始められなかった: {err}', {err: e.message})}</div>`; return;
  }
  follow(id, {base: X.base, src: INFO.base, prevDiff});
}
const ST = () => ({waiting: t('xp.st.waiting', '待っている'), running: t('xp.st.running', '作っている'), done: t('ui.done', 'できた'), error: t('ui.failed', '失敗'),
  cancelled: t('ui.cancelled', 'やめた'), skipped: t('xp.st.skipped', '作らない')});
function parHTML(j) {   // 派生ごとの進み具合（並べて作る・上＝一番難しい・基準の行もその並びの中に）
  const rows = j.par || [], base = j.base;
  if (!rows.length) return '';
  const now = Date.now() / 1000;
  // ★: 作り終えた派生から測り始める（app/expand._prerate・2026-11-09 利用者「計算の終わった難易度は先に★を」）＝結果のファイルへ
  // 入れる前の譜面の★（入れた後も同じ中身＝結果の表には測り直さずに出る）。stars: 無い＝測らない・null＝測っている・false＝測れない
  // 内訳（r.parts＝Pass・Tech・Acc）は★の升の中に小さく
  const star = r => r.state !== 'done' || r.stars === undefined ? '' : r.stars === null ? `<span class="sub">${th('xp.measuring', '測っている…')}</span>`
    : r.stars === false ? '<span class="sub">?</span>' : `<b>${(+r.stars).toFixed(2)}</b>${r.parts ? `<div class="xpParParts">${partsHTML(r.parts)}</div>` : ''}`;
  const sep = t('ui.sep', '・');
  return `<table class="xpTbl xpPar"><tr><th>${th('xp.h.diff', '難易度')}</th><th>${th('xp.h.progress', '進み具合')}</th><th>${th('xp.h.amount', '量')}</th><th>${th('xp.h.time', '時間')}</th><th title="${esc(t('xp.parStarT', '作り終えた派生から測る') + '\n' + STAR_TIP())}">★</th><th>${th('xp.h.doing', '今していること')}</th></tr>` +
    [...rows.map(r => r.diff), base].sort(byHard).map(d => {
      if (d === base) return `<tr class="xpBaseRow"><td><b>${esc(T(d))}</b></td><td><span class="xpSt base">${th('xp.tag.base', '基準')}</span></td><td>100%</td><td></td><td></td>
        <td class="sub">${j.moved ? th('xp.movedFrom', '{diff} から置き直した', {diff: T(j.src)}) : th('xp.asIsNoMake', '今の譜面のまま（作り直さない）')}</td></tr>`;
      const r = rows.find(x => x.diff === d);
      const sec = r.state === 'running' && r.started ? Math.max(0, Math.round(now - r.started)) : r.took != null ? Math.round(r.took) : null;
      const what = r.state === 'waiting' ? (r.after && r.after.length ? tf('xp.waitFor', '{list} ができるのを待っている（入れ子の相手）', {list: r.after.join(sep)}) : t('xp.starting', '始めるところ'))
        : r.error || r.last || '';
      const note = r.with && r.with.length ? `<div class="sub">${th('xp.withNote', '入れ子の相手 {list} は待たずに見込む', {list: r.with.join(sep)})}</div>` : '';
      return `<tr><td><b>${esc(T(d))}</b></td><td><span class="xpSt ${r.state}">${r.state === 'running' ? '<span class="genSpin"></span>' : ''}${ST()[r.state] || r.state}</span></td>
        <td>${Math.round(r.ratio * 1000) / 10}%</td><td>${sec != null ? th('ui.seconds', '{n} 秒', {n: sec}) : ''}</td><td class="xpParStar">${star(r)}</td>
        <td class="xpLast ${r.state === 'error' || r.state === 'skipped' ? 'bad' : ''}">${esc(String(what).slice(0, 140))}${note}</td></tr>`;
    }).join('') + '</table>';
}
function runHTML(j, sec) {
  const steps = j.steps || [], last = (j.log || '').trim().split('\n').filter(l => !l.startsWith('== ')).pop() || '';
  return `<div class="xpRunHead"><span class="genSpin"></span><b>${th('xp.running', '難易度を展開しています')}</b><span class="sub">${th('ui.seconds', '{n} 秒', {n: sec})}</span>
      <span class="xpSpacer"></span><button id="xpStop" title="${th('xp.stopT', '作っている派生を全部止める（作り終えた派生は入れる・展開の前の控えは out/old/）')}">${th('xp.stop', 'やめる（作り終えた派生は残す）')}</button></div>
    <ol class="xpSteps">${steps.map((s, i) => `<li class="${i < j.step ? 'done' : i === j.step ? 'now' : ''}">${i < j.step ? '✓' : i === j.step ? '▶' : '・'} ${esc(s)}</li>`).join('')}</ol>
    ${(j.par || []).length ? parHTML(j) : `<div class="genLog">${esc(last.slice(0, 160))}</div>`}`;
}
async function follow(id, meta) {
  RUN = Object.assign({id, t0: Date.now(), file: S.file}, meta); RES = null; DONE_SIG = null;
  if ($('xpRes')) $('xpRes').innerHTML = '';
  emit('generating', true); if ($('gen')) $('gen').disabled = true;
  if ($('expandBtn')) $('expandBtn').classList.add('xpBusy');
  render();
  let j;
  try {
    for (;;) {
      j = await api('GET', '/api/job?id=' + id);
      const sec = Math.round((Date.now() - RUN.t0) / 1000);
      if ($('xpRun')) { $('xpRun').innerHTML = j.state === 'running' ? runHTML(j, sec) : ''; const b = $('xpStop'); if (b) b.onclick = () => stop(id); }
      if ($('expandBtn')) $('expandBtn').textContent = j.state === 'running' ? tf('xp.btnBusy', '難易度を展開している… {n} 秒', {n: sec}) : t('xp.title', '難易度を展開');
      if (j.state !== 'running') break;
      await new Promise(r => setTimeout(r, 1000));
    }
  } catch (e) { j = {state: 'error', log: String(e.message), steps: [], step: 0}; }
  finally { if ($('expandBtn')) { $('expandBtn').textContent = t('xp.title', '難易度を展開'); $('expandBtn').classList.remove('xpBusy'); } }
  // 基準の置き直し: 置き直したなら作業ファイルの diff を置き直した難易度に（展開の間に元に戻されていても）・置き直す前に止まったら戻す
  const moving = RUN.base && RUN.src && RUN.base !== RUN.src;
  if (moving && j.moved && S.W.diff !== RUN.base) { S.W.diff = RUN.base; await saveWork(); }
  if (moving && !j.moved && S.W.diff === RUN.base) { commit(W => { W.diff = RUN.prevDiff ?? RUN.src; }, {force: true}); await saveWork(); }
  RES = Object.assign({file: RUN.file}, j); RUN = null;   // file＝展開した曲（サーバーの作業の file と同じ・作業を読めなかった時も）
  if ($('gen')) $('gen').disabled = false;
  emit('generating', false);
  try {
    if (moving && j.moved) await A.openSong(S.song);   // 基準が変わった＝帯・意思入れ・3D を開き直す
    else if ((j.made || []).length || j.restored) await A.reloadChart();   // restored＝読めなくなった結果のファイルを展開の前の控えに戻した
  } catch (e) { A.status(tf('xp.reloadFail', '読み直せなかった: {err}', {err: e.message}), true); }
  emit('diffs'); emit('generated', {job: j, expand: true});
  const sep = t('ui.sep', '・');
  A.status(j.state === 'done' ? tf('xp.doneStatus', '難易度を展開した（{made}・{n} 秒）', {made: (j.made || []).map(T).join(sep) || t('xp.moveOnly', '置き直しだけ'), n: j.took})
           : (j.made || []).length ? tf('xp.stopStatusSome', '難易度の展開が止まった（作れた: {made}）', {made: j.made.map(T).join(sep)})
           : t('xp.stopStatus', '難易度の展開が止まった（派生は作っていない）'), j.state !== 'done');
  if ($('xpDlg') && $('xpDlg').style.display !== 'none') {
    try { await load(); } catch (e) {}
    restars(); render(); rateAll();
    $('xpRes').innerHTML = resultHTML(j); rateResults(j);
  } else if (j.state !== 'done' || (j.made || []).length) { await open(); $('xpRes').innerHTML = resultHTML(j); rateResults(j); }
  // 展開できた＝この窓で次に押すのは「閉じる」（強調を入れ替え・Enter も閉じる）。設定を変えると「展開する」に戻る（renderFoot）
  if (j.state === 'done' && $('xpDlg') && $('xpDlg').style.display !== 'none' && X) {
    DONE_SIG = sigOf(); renderFoot();
    $('xpCancel').focus({preventScroll: true});
  }
}
async function stop(id) {
  if (!confirm(t('xp.stopAsk', '展開をやめますか？（今の段で止める。作り終えた派生はそのまま残る）'))) return;
  try { await api('POST', '/api/expand/cancel', {id}); } catch (e) { A.status(tf('ui.cancelFailed', 'やめられなかった: {err}', {err: e.message}), true); }
}

// ---- 結果 ----
// 結果の表の警告（崩れ・NLM の警告）の中身（2026-11-24 利用者「赤い数字が何の警告か分からない・マウスオーバーか詳細のボタンで見えるように」）:
// 見出しと数字に重ねると説明と場所の初めの数件・数字を押すと表の下に場所の一覧（押すとその派生を見て、その所へ移る）。場所はサーバーが
// 結果のファイルから報告の表と同じ決まりで数えた物（app/expand.py の issues_of・automap/stats.py の swing_warn_places・reset_places）
let ISS = {};   // 難易度 → 結果の issues（resultHTML が今の結果から入れる）
const ARROW = ['↑', '↓', '←', '→', '↖', '↗', '↙', '↘', '●'];
const HAND = c => c === 0 ? t('xp.handL', '左手（赤）') : t('xp.handR', '右手（青）');
const arrows = q => ({hand: HAND(q.c), d0: ARROW[q.d0] || '?', d1: ARROW[q.d1] || '?'});
// 字は読み込んだ時に今の言語で（言語を切り替えると画面を読み込み直す）。what＝一覧の見出しの説明・tip＝見出しと数字に重ねた時（what に押し方を足した文）
const ISSUE = {
  warn: {name: t('xp.iss.warn', 'NLM の警告'),
    what: t('xp.iss.warnWhat', 'NLM の振りの警告と同じ決まり: 同じ手のノーツが、前のノーツとほぼ同じ向き（向きの差が 45° 以内・0.2 拍以上空いて）で続いた所。振り戻しが無いので腕を戻す動き（リセット）が要る＝NLM でノーツを置くと出る警告と同じ。'),
    tip: t('xp.iss.warnTip', 'NLM の振りの警告と同じ決まり: 同じ手のノーツが、前のノーツとほぼ同じ向き（向きの差が 45° 以内・0.2 拍以上空いて）で続いた所。振り戻しが無いので腕を戻す動き（リセット）が要る＝NLM でノーツを置くと出る警告と同じ。数字を押すと場所の一覧'),
    line: q => tf('xp.iss.line', '{hand} {d0} の後にまた {d1}', arrows(q))},
  reset: {name: t('xp.iss.reset', '崩れ'),
    what: t('xp.iss.resetWhat', '振りの交互の崩れ: 同じ手の振りが、上向きの後にまた上向き・下向きの後にまた下向きになった割合（振り戻しの無い所・点のノーツは数えない）。'),
    tip: t('xp.iss.resetTip', '振りの交互の崩れ: 同じ手の振りが、上向きの後にまた上向き・下向きの後にまた下向きになった割合（振り戻しの無い所・点のノーツは数えない）。0% でない時は数字を押すと場所の一覧'),
    line: q => [0, 4, 5].includes(q.d1) ? tf('xp.iss.lineUp', '{hand} {d0} の後にまた {d1}（上向きが続く）', arrows(q)) : tf('xp.iss.lineDown', '{hand} {d0} の後にまた {d1}（下向きが続く）', arrows(q))},
};
const whenOf = q => tf('xp.when', '{time}（拍 {beat}）', {time: fmt(timeOf(q.b)), beat: +q.b.toFixed(3)});
function issueCell(r, k, text, bad) {
  const iss = r.issues && r.issues[k];
  if (!iss || !iss.n) return `<span title="${esc(ISSUE[k].tip)}">${esc(text)}</span>`;
  const tip = `${ISSUE[k].tip}\n\n${iss.at.slice(0, 8).map(q => tf('xp.iss.item', '・{when} {what}', {when: whenOf(q), what: ISSUE[k].line(q)})).join('\n')}${iss.n > 8 ? '\n' + tf('xp.iss.more', '…ほか {n} か所', {n: iss.n - 8}) : ''}`;
  return `<button class="xpIss${bad ? ' bad' : ''}" data-d="${r.diff}" data-k="${k}" title="${esc(tip)}">${esc(text)}${k === 'reset' ? `<span class="sub">${th('xp.iss.count', '（{n} か所）', {n: iss.n})}</span>` : ''} <span class="xpIssMore">${th('xp.iss.places', '場所 ▾')}</span></button>`;
}
function issueList(d, k) {   // 表の下に出す場所の一覧
  const iss = ISS[d] && ISS[d][k];
  if (!iss) return '';
  return `<div class="xpIssBox"><div class="xpIssHead"><b>${th('xp.iss.head', '{diff} の{name}（{n} か所）', {diff: T(d), name: ISSUE[k].name, n: iss.n})}</b>
      <span class="sub">${esc(ISSUE[k].what)}</span><button class="xpIssClose" title="${th('xp.iss.closeT', '一覧を閉じる')}">${th('ui.close', '閉じる')}</button></div>
    <div class="xpIssList">${iss.at.map(q => `<div class="xpIssItem"><span class="xpIssAt">${esc(whenOf(q))}</span><span>${esc(ISSUE[k].line(q))}</span>
      <span class="sub">${th('xp.iss.prev', '前のノーツ {time}', {time: fmt(timeOf(q.b0))})}</span><button class="xpIssGo" data-d="${d}" data-b0="${q.b0}" data-b="${q.b}" title="${th('xp.iss.goT', '窓を閉じて {diff} を見て、この所へ移る（3D と帯）', {diff: T(d)})}">${th('ui.view', '見る')}</button></div>`).join('')}
    ${iss.n > iss.at.length ? `<div class="sub">${th('xp.iss.moreFirst', '…ほか {n} か所（初めの {m} か所だけ出している）', {n: iss.n - iss.at.length, m: iss.at.length})}</div>` : ''}</div>
    <div class="sub">${th('xp.iss.fix', '直すなら NLM でその所のノーツの向きを直す（直したクリップは次の展開でも残る）か、量・振りにくさを変えて作り直す。')}</div></div>`;
}
function onResClick(e) {
  const b = e.target.closest('button'); if (!b) return;
  if (b.classList.contains('xpIss')) {   // 数字: 同じ物をもう一度押すと閉じる
    const row = document.querySelector(`#xpRes tr.xpIssRow[data-d="${b.dataset.d}"]`); if (!row) return;
    const open = !row.hidden && row.dataset.k === b.dataset.k;
    document.querySelectorAll('#xpRes button.xpIss').forEach(x => x.classList.toggle('on', false));
    if (open) { row.hidden = true; row.dataset.k = ''; return; }
    row.dataset.k = b.dataset.k; row.firstElementChild.innerHTML = issueList(b.dataset.d, b.dataset.k); row.hidden = false; b.classList.add('on');
    return;
  }
  if (b.classList.contains('xpIssClose')) { const row = b.closest('tr.xpIssRow'); row.hidden = true; row.dataset.k = '';
    document.querySelectorAll('#xpRes button.xpIss').forEach(x => x.classList.remove('on')); return; }
  if (b.classList.contains('xpIssGo')) goTo(b.dataset.d, +b.dataset.b0, +b.dataset.b);
}
async function goTo(d, b0, b1) {   // 窓を閉じて、その難易度を見て、警告の所（前のノーツから）へ
  close();
  if ((S.view || S.D.base) !== d) await A.setView(d);
  const t0 = timeOf(b0), t1 = timeOf(b1);
  showRange(t0 - 1.5, t1 + 1.5);
  seek(Math.max(0, t0 - 0.4));
  A.status(tf('xp.iss.goStatus', '{diff} の {time}（拍 {beat}）: 前のノーツ {prev} と同じ向きの振りが続く所（展開の窓からもう一度開ける）', {diff: T(d), time: fmt(t1), beat: +b1.toFixed(3), prev: fmt(t0)}));
}
// 「報告の全部」の頭の 1 行の注意（日本語でない画面の時だけ・報告は日本語のまま＝main.js の reportLangNote と同じキー）
const repLangNote = () => lang() === 'ja' ? '' : `<div class="sub repLang">${th('ui.reportJa', 'この報告は日本語で書かれています（次の作り直しが読み戻すため訳していません）')}</div>`;
function resultHTML(j) {
  const rs = j.results || [], ok = j.state === 'done';
  // 止まった訳: 記録の最後の行（compose が失敗した時は、その前の compose の最後の言葉も）
  const ls = (j.log || '').trim().split('\n').filter(l => l.trim() && !l.startsWith('== '));
  const why = ok ? '' : /^(失敗した|Failed\b)/.test(ls[ls.length - 1] || '') && ls.length > 1 && !(j.par || []).length ? `${ls[ls.length - 2]}（${ls[ls.length - 1]}）` : (ls.pop() || '');
  const head = ok ? (j.moved ? th('xp.resDoneMove', '{b}展開した{/b}（{n} 秒・基準を {from} → {to}）', {n: j.took ?? '?', from: T(j.src), to: T(j.base)})
      : th('xp.resDone', '{b}展開した{/b}（{n} 秒）', {n: j.took ?? '?'}))
    : `<b class="bad">${th('xp.resStop', '展開が止まった')}</b>${th('xp.resStopWhy', '（{step}）: {why}', {step: j.steps && j.steps[j.step] || '', why})}`;
  // 上＝一番難しい・基準の行もその並びの中に・作れなかった派生も（訳）
  const bad = (j.par || []).filter(r => !rs.some(x => x.diff === r.diff));
  const base = j.base, br = rowOf(base);
  const ds = [...rs.map(r => r.diff), ...bad.map(r => r.diff), ...(base ? [base] : [])].sort(byHard);
  ISS = {}; rs.forEach(r => { if (r.issues) ISS[r.diff] = r.issues; });
  const tbl = rs.length || bad.length ? `<table class="xpTbl"><tr><th>${th('xp.h.diff', '難易度')}</th><th>${th('xp.h.notes', 'ノーツ')}</th><th>${th('xp.h.nps', '1秒のノーツ')}</th><th>${th('xp.h.ratio', '基準に対する割合')}</th><th title="${esc(STAR_TIP())}">★</th>${partThs()}
    <th title="${esc(ISSUE.reset.tip)}">${esc(ISSUE.reset.name)} <span class="xpQ">?</span></th><th title="${esc(ISSUE.warn.tip)}">${esc(ISSUE.warn.name)} <span class="xpQ">?</span></th></tr>` +
    ds.map(d => {
      if (d === base) return `<tr class="xpBaseRow"><td><b>${esc(T(d))}</b> <b class="xpTag base">${th('xp.tag.base', '基準')}</b></td><td>${br && br.notes != null ? br.notes : '?'}</td>
        <td>${nps(br && br.nps)}</td><td>100%</td><td class="xpStar" data-d="${d}"><span class="sub">…</span></td>${partTds(d)}<td colspan="2" class="sub">${th('xp.notRemade', '作り直していない')}</td></tr>`;
      const r = rs.find(x => x.diff === d);
      if (!r) { const q = bad.find(x => x.diff === d), state = ST()[q.state] || q.state;
        return `<tr><td><b>${esc(T(d))}</b></td><td colspan="${6 + PARTS.length}" class="bad">${q.error ? th('xp.notInErr', '{state}：{err}（入れていない）', {state, err: q.error}) : th('xp.notIn', '{state}（入れていない）', {state})}</td></tr>`; }
      const n = r.nums || {}, warn = +(n.warn || 0), brk = n.broken || '';
      return `<tr data-d="${r.diff}"><td><b>${esc(r.text)}</b></td><td>${r.notes ?? '?'}</td><td>${nps(r.nps)}</td>
        <td>${r.got != null ? Math.round(r.got * 100) + '%' : '—'}<span class="sub">${th('xp.want', '（狙い {n}%）', {n: Math.round(r.want * 1000) / 10})}</span></td>
        <td class="xpStar" data-d="${r.diff}"><span class="sub">…</span></td>${partTds(r.diff)}
        <td class="${brk && brk !== '0%' ? 'bad' : ''}">${issueCell(r, 'reset', brk || '—', !!brk && brk !== '0%')}</td>
        <td class="${warn ? 'bad' : ''}">${issueCell(r, 'warn', n.warn ?? '—', warn > 0)}</td></tr>
        <tr class="xpIssRow" data-d="${r.diff}" hidden><td colspan="${7 + PARTS.length}"></td></tr>`; }).join('') + '</table>' : '';
  const det = rs.slice().sort((a, b) => byHard(a.diff, b.diff)).map(r => {
    const lines = [...(r.derive || []), ...(r.head || []).filter(l => /^(打点|量|間引|足し|型の出どころ|出力|派生)/.test(l))];
    return `<details class="xpDet"><summary>${r.no_report ? th('xp.repHeadNo', '{diff} の報告の大事な行（報告が無い）', {diff: r.text}) : th('xp.repHead', '{diff} の報告の大事な行', {diff: r.text})}</summary>
      ${lines.length ? lines.map(l => `<div class="li">${esc(l)}</div>`).join('') : `<div class="sub">${th('xp.repNone', '（大事な行が無い）')}</div>`}
      ${r.report ? `<details><summary class="sub">${th('xp.repAll', '報告の全部')}</summary>${repLangNote()}<pre>${esc(r.report)}</pre></details>` : ''}</details>`;
  }).join('');
  const back = j.backup ? `<div class="sub">${th('xp.backup', '展開の前の控え: out/old/{file}（履歴の窓からも戻せる）', {file: j.backup.split(/[\\/]/).pop()})}</div>` : '';
  const log = ok ? '' : `<details class="xpDet" open><summary>${th('xp.log', '記録')}</summary><pre>${esc((j.log || '').slice(-4000))}</pre></details>`;
  return `<div class="xpResHead">${head}</div>${tbl}${det}${back}${log}`;
}
async function rateResults(j) {   // 結果の表の★と内訳（作った派生ごと・基準も）。難易度ごとに同時に聞く（作業の間に先に測ってあればすぐ返る）
  await Promise.all([...(j.results || []), ...(j.base ? [{diff: j.base}] : [])].map(async r => {
    const cell = () => document.querySelector(`#xpRes .xpStar[data-d="${r.diff}"]`);
    for (let i = 0; i < 6; i++) {
      let a;
      try { a = await api('GET', `/api/rating?wait=5&file=${encodeURIComponent(S.file)}&diff=${r.diff}`); } catch (e) { a = {state: 'done', error: e.message}; }
      if (a.state === 'running') continue;
      const c = cell(); if (!c) return;
      const ok = a.state === 'done' && a.stars != null && a.view_diff === r.diff;
      c.innerHTML = ok ? (+a.stars).toFixed(2)
        : `<span class="sub" title="${esc(a.error || '')}">${a.state === 'unavailable' ? th('xp.noRate', '測れない') : '?'}</span>`;
      PARTS.forEach(([k]) => { const q = document.querySelector(`#xpRes .xpPart[data-d="${r.diff}"][data-k="${k}"]`);
        if (q) q.textContent = ok && a[k] != null ? (+a[k]).toFixed(2) : ''; });
      break;
    }
  }));
}

// ---- 確かめ用（見えない Edge で写す）: #xtest&song=曲名[&up=1&down=2&base=Expert][&ask][&run][&res] ----
function selfTest(h) {
  const g = k => { const m = h.match(new RegExp('&' + k + '=([^&]+)')); return m ? decodeURIComponent(m[1]) : null; };
  S.readonly = true;   // 本物の作業ファイルを書き換えない
  const view = g('view') ? (S.view = g('view'), A.reloadChart()) : Promise.resolve();   // &view=Normal＝その派生を見ている時に開く（ロックも）
  if (/&prep/.test(h)) HOLD = true;   // 派生の既定を聞かない＝「準備中」のまま
  view.then(open).then(async () => {
    if (/&loading/.test(h)) $('xpDlg').classList.add('xpLoad');   // 一覧を読んでいる間の窓
    if (g('base')) X.base = g('base');
    if (g('up') != null) X.up = +g('up');
    if (g('down') != null) X.down = +g('down');
    if (g('step') != null) X.step = +g('step');
    clampUD();
    if (g('make') != null) { const ms = g('make').split(','); targetsOf().forEach(d => { rowState(d).make = ms.includes(d); }); }
    targetsOf().forEach(d => { const r = rowState(d);
      if (g('tough') != null) r.tough = g('tough') === 'default' ? undefined : +g('tough'); });   // &tough=-1（default＝既定）
    render();
    await new Promise(r => setTimeout(r, 2500));
    render();
    if (/&tgopen/.test(h)) {   // &tgopen＝振りにくさの段の表を開いてそこまで送る（見出しの下＝その段で作る難易度）→ #xtestTg
      const det = document.querySelector('.xpToughDet'); det.open = true; det.scrollIntoView({block: 'start'});
      const pre = document.createElement('pre'); pre.id = 'xtestTg'; pre.style.display = 'none';
      pre.textContent = [...det.querySelectorAll('thead th')].map(h => h.textContent).join('|'); document.body.appendChild(pre);
    }
    if (/&dry/.test(h)) {   // サーバーの確かめ（作らない）: 送る中身と答え → #xtestOut
      const body = request(false); let ans;
      try { ans = await api('POST', '/api/expand/start', Object.assign({dry: true}, body)); } catch (e) { ans = {error: e.message}; }
      const pre = document.createElement('pre'); pre.id = 'xtestOut'; pre.style.display = 'none';
      pre.textContent = JSON.stringify({sent: body.targets, setting: settingOf().targets, answer: ans}); document.body.appendChild(pre);
    }
    if (g('mkall') != null) {   // &mkall=N＝「全部」のチェックを N 回押し、押す前と毎回の作り直す派生・チェックの印 → #xtestMk
      const ma = $('xpMakeAll'), look = () => `${makeOf().join(',') || '-'}[${ma.indeterminate ? '一部' : ma.checked ? '全部' : '無し'}]`, seq = [look()];
      for (let i = 0; i < +g('mkall'); i++) { ma.click(); seq.push(look()); }
      const pre = document.createElement('pre'); pre.id = 'xtestMk'; pre.style.display = 'none'; pre.textContent = seq.join(' → '); document.body.appendChild(pre);
    }
    if (/&ask/.test(h)) ask(th('xp.askSwap', '{b}{diff}{/b} にはもう譜面があります（{n} ノーツ・{what}）。{br} 入れ替えると、今の {diff} の譜面は {b}{from}{/b} へ移ります（消えません）。',
      {diff: T(X.base), n: 812, what: '', from: T(INFO.base)}), t('xp.askSwapGo', '入れ替えて展開する'), t('ui.cancel', 'やめる'));   // 本物（go の need_swap）と同じ文
    const ts = targetsOf(), now = Date.now() / 1000;
    if (/&run/.test(h)) {   // 進み具合の見本: 1つ目はできた・2つ目は作っている・3つ目は待っている（入れ子の相手を見込むなら作っている）
      const par = ts.map((d, i) => ({diff: d, text: T(d), ratio: ratioOf(d) || 1, after: i === 2 ? [T(ts[1])] : [], with: i === 1 && idx(d) < idx(X.base) ? [T(ts[0])] : [],
        state: ['done', 'running', 'waiting'][i] || 'running', started: now - 20 + i, took: i === 0 ? 31.4 : null,
        last: i === 0 ? '' : 'flow: 打点 520（両手同時 40）・ビーム 64', error: null, stars: i === 0 ? 4.21 : undefined,
        parts: i === 0 ? {pass: 3.92, tech: 2.15, acc: 6.41} : undefined}));
      if (par.length > 3) Object.assign(par[3], {state: 'done', took: 18.2, stars: null});   // 4 つ目はできて★を測っている
      // 段の名前は本物（app/expand.py の start の labels）と同じキー
      $('xpRun').innerHTML = runHTML({steps: [t('srv.xp.stBackup', '控え'), tf('srv.xp.stMakePar', '{list} を作る（並べて）', {list: ts.map(T).join(t('ui.sep', '・'))})], step: 1, base: X.base, src: INFO.base, par,
        log: '== 派生を作る\n[Expert] 打点 520（両手同時 40）'}, 23);
    }
    if (/&res/.test(h)) $('xpRes').innerHTML = resultHTML({state: 'done', took: 41.2, steps: [], step: 0, base: X.base, backup: 'x/old/曲.intent-s1.展開前.20261102-120000.nlmf',
      par: ts.map((d, i) => ({diff: d, state: i === ts.length - 1 && /&fail/.test(h) ? 'error' : 'done', error: i === ts.length - 1 && /&fail/.test(h) ? tf('srv.xp.exitCode', '失敗した（終了コード {n}）', {n: 1}) : null})),
      results: ts.filter((d, i) => !(i === ts.length - 1 && /&fail/.test(h))).map((d, i) => ({diff: d, text: T(d), notes: 400 - i * 80, nps: 3.2 - i * 0.6,
        got: ratioOf(d), want: ratioOf(d), nums: {broken: '0%', warn: '0'}, derive: ['基準の打点 763 → 595（弱い打点から間引いた）'], head: ['打点 595（両手同時 30）'],
        // &iss＝1 つ目の派生に警告の見本（崩れ 2 か所・NLM の警告 3 か所）→ &issopen で数字を押した後（場所の一覧）
        ...(/&iss/.test(h) && i === 0 ? {nums: {broken: '1%', warn: '3'}, issues: {
          warn: {n: 3, at: [{b: 64.5, b0: 63.5, c: 1, d0: 1, d1: 1}, {b: 97, b0: 96, c: 0, d0: 0, d1: 4}, {b: 130.25, b0: 129.5, c: 1, d0: 7, d1: 1}]},
          reset: {n: 2, at: [{b: 64.5, b0: 63.5, c: 1, d0: 1, d1: 1}, {b: 97, b0: 96, c: 0, d0: 0, d1: 4}]}}} : {})}))});
    if (/&res/.test(h)) rateResults({results: ts.filter((d, i) => !(i === ts.length - 1 && /&fail/.test(h))).map(d => ({diff: d})), base: X.base});   // ★と内訳は見本でも本物の答え（今のファイルのその難易度）
    if (/&issopen/.test(h)) { const b = document.querySelector('#xpRes button.xpIss[data-k="warn"]'); if (b) b.click(); }
    if (/&iss/.test(h)) $('xpRes').scrollIntoView({block: 'start'});
    if (/&issgo/.test(h)) {   // 一覧の 1 つ目の「見る」を押す → 見ている難易度・再生位置・窓 → #xtestIss
      const g = document.querySelector('#xpRes .xpIssGo'); if (g) g.click();
      await new Promise(r => setTimeout(r, 4000));
      const pre = document.createElement('pre'); pre.id = 'xtestIss'; pre.style.display = 'none';
      pre.textContent = JSON.stringify({view: S.view, t: Math.round(S.t * 100) / 100, want: g && Math.round((timeOf(+g.dataset.b0) - 0.4) * 100) / 100,
        dlg: $('xpDlg').style.display}); document.body.appendChild(pre);
    }
    // 基準と作り方の違う派生の札「前の作り方」（2026-11-30・&mkold＝見本で一番易しい派生に付ける）→ #xtestOld＝札の付いた難易度
    if (/&mkold/.test(h)) { const r0 = (INFO.diffs || []).find(r => r.exists && r.notes && !r.base); if (r0) r0.make_old = t('srv.ver.mk.old', '前の作り'); if ($('xpList')) $('xpList').innerHTML = listHTML(); }
    { const pre = document.createElement('pre'); pre.id = 'xtestOld'; pre.style.display = 'none';
      pre.textContent = JSON.stringify({old: (INFO.diffs || []).filter(r => r.make_old).map(r => [r.diff, r.make_old]),
        tags: [...document.querySelectorAll('#xpList .xpTag')].map(x => x.textContent).filter(x => x === t('xp.tag.old', '前の作り方')).length}); document.body.appendChild(pre); }
    document.title = `xtest base=${X.base} up=${X.up} down=${X.down} step=${X.step} targets=${ts.join(',')} make=${makeOf().join(',')} ratios=${ts.map(d => ratioOf(d)).join(',')} plans=${Object.keys(PLAN[planKey()] || {}).join(',')}`;
    if (/&go(&|$)/.test(h)) {   // 本当に展開する（写しの場所のサーバーでだけ）→ 終わった後の下の列・結果の表の★ → #xtestGo
      await go();
      while (RUN || !RES) await new Promise(r => setTimeout(r, 500));
      await new Promise(r => setTimeout(r, 3000));
      const pre = document.createElement('pre'); pre.id = 'xtestGo'; pre.style.display = 'none';
      pre.textContent = JSON.stringify({state: RES.state, made: RES.made, par: (RES.par || []).map(r => [r.diff, r.stars]),
        stars: [...document.querySelectorAll('#xpRes .xpStar')].map(c => [c.dataset.d, c.textContent]),
        main: $('xpGo').classList.contains('main') ? '展開する' : $('xpCancel').classList.contains('main') ? '閉じる' : '-',
        focus: document.activeElement && document.activeElement.id, sum: $('xpSum').textContent});
      document.body.appendChild(pre);
      $('xpGo').scrollIntoView({block: 'end'});
    }
    if (/&done/.test(h)) { DONE_SIG = sigOf(); renderFoot(); $('xpCancel').focus({preventScroll: true}); $('xpGo').scrollIntoView({block: 'end'}); }   // 展開し終えた後の下の列（「閉じる」を強調）
    else if (/&run/.test(h)) $('xpRun').scrollIntoView({block: 'start'});
    if (g('pcts') != null) {   // &pcts=121,122,130,…＝行（&pctrow=難易度・無ければ一番上の行）の量を矢印で押したように変え、毎回の欄と行の位置 → #xtestPos
      const row = g('pctrow') || makeOf()[0], pos = [];
      const at = () => { const tr = document.querySelector(`#xpRows tr[data-d="${row}"]`), inp = tr && tr.querySelector('.xpPct');
        const r = inp ? inp.getBoundingClientRect() : {}, t = tr ? tr.getBoundingClientRect() : {}, rs = tr && tr.querySelector('.xpReset');
        const nx = tr && tr.nextElementSibling ? tr.nextElementSibling.getBoundingClientRect().top : null, cols = [...document.querySelectorAll('#xpRows tr:nth-child(1) th, #xpRows tbody tr:first-child th')].map(h => Math.round(h.getBoundingClientRect().width));
        return {x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), rowTop: Math.round(t.top), rowH: Math.round(t.height), next: nx && Math.round(nx),
          reset: rs ? getComputedStyle(rs).visibility : 'none', focus: document.activeElement === inp, cols, value: inp && inp.value,
          sub: tr && [...tr.querySelectorAll('.xpPctNps,.xpPctDef')].map(e => e.textContent).join('｜'),
          main: $('xpGo').classList.contains('main') ? '展開する' : $('xpCancel').classList.contains('main') ? '閉じる' : '-'}; };
      $('xpRows').scrollIntoView({block: 'start'});
      pos.push(Object.assign({v: 'start'}, at()));
      for (const v of g('pcts').split(',')) {
        const inp = document.querySelector(`#xpRows tr[data-d="${row}"] .xpPct`);
        inp.focus(); inp.value = v;
        inp.dispatchEvent(new Event('input', {bubbles: true})); inp.dispatchEvent(new Event('change', {bubbles: true}));
        await new Promise(r => setTimeout(r, 60));
        pos.push(Object.assign({v}, at()));
      }
      const pre = document.createElement('pre'); pre.id = 'xtestPos'; pre.style.display = 'none';
      pre.textContent = JSON.stringify(pos); document.body.appendChild(pre);
    }
  });
}

export function init(app) {
  A = app;
  if ($('expandBtn')) $('expandBtn').onclick = open;
  on('work', () => { if ($('xpDlg') && $('xpDlg').style.display !== 'none' && !RUN && S.file && INFO && INFO.file !== S.file) close(); });   // 曲を替えたら閉じる
  if (location.hash.startsWith('#xtest')) {
    const h = decodeURIComponent(location.hash), m = h.match(/&song=([^&]+)/);
    let done = false;
    on('work', () => {
      if (!S.D || done) return;
      if (m && S.song !== m[1] && S.songs.some(q => q.song === m[1])) { A.openSong(m[1]); return; }
      done = true; setTimeout(() => selfTest(h), 300);
    });
  }
}
