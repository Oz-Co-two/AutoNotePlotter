// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// アプリの状態: 曲のデータ（サーバーから）・作業ファイル（意思入れ・量のライン・自動の休み）・選んでいる所・元に戻す/やり直す。
// 作業ファイルを変える操作は必ず commit() を通す（元に戻せる・少し待ってからサーバーへ保存する）。
import {TempoMap} from './tempomap.js';
import {t, tf} from './i18n.js';   // 画面の字（docs/開発メモ/多言語.md・キーの頭 st.）

export const $ = id => document.getElementById(id);
export const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
export const fmt = x => { const neg = x < 0; x = Math.abs(x); const m = Math.floor(x / 60), s = x - m * 60;
  return (neg ? '−' : '') + m + ':' + (s < 10 ? '0' : '') + s.toFixed(1); };
export const SIGN = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v);
// 画面の覚え（3D の窓の設定・切る音・表示の大きさ・欄の幅…）: アプリの設定（/api/prefs＝設定ファイルの ui_prefs）に覚え、ブラウザ（localStorage）
// にも写す。読む時はアプリの設定を先に。ブラウザの覚えはアドレスの番号ごとで、窓のアプリは 8765 が使われていると次の番号で開くので、前は
// 起動のたびに視点などが消えたように見えた（2026-11-08 利用者「起動するたびに 3D の窓の設定と視点を覚えていない」）。
// 最初の 1 回（アプリの設定が空）は、このブラウザの覚えをアプリの設定へ写す
const PREFS = await (async () => {
  try {
    const r = await fetch('/api/prefs', {headers: {'X-Automap': '1'}});
    return r.ok ? await r.json() : {};
  } catch (e) { return {}; }
})();
let prefQ = {}, prefT = null;
function prefFlush(keep) {
  clearTimeout(prefT); prefT = null;
  const b = prefQ; prefQ = {};
  if (!Object.keys(b).length) return;
  fetch('/api/prefs', {method: 'POST', keepalive: !!keep, headers: {'Content-Type': 'application/json', 'X-Automap': '1'}, body: JSON.stringify(b)}).catch(() => {});
}
function prefPut(k, v) { PREFS[k] = v; prefQ[k] = v; clearTimeout(prefT); prefT = setTimeout(prefFlush, 400); }
const ls = (k, d) => {
  if (Object.prototype.hasOwnProperty.call(PREFS, k)) return PREFS[k];
  try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; }
};
export const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} prefPut(k, v); };
export const lsGet = ls;
if (!Object.keys(PREFS).length) {   // 最初の 1 回: このブラウザの覚えをアプリの設定へ
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith('automap-')) { try { prefPut(k, JSON.parse(localStorage.getItem(k))); } catch (e) {} }
    }
  } catch (e) {}
}
addEventListener('pagehide', () => prefFlush(true));
// 表示の大きさ（文字・帯の高さ・欄の幅）。ブラウザの拡大の代わり（ブラウザで拡大すると 3D の窓だけ見え方が変わった）
// 覚えた値が数でない・範囲の外（壊れた設定・確かめの道具が書いた物）は既定の 1.25 に戻す（NaN だと帯の canvas の大きさが決まらず何も描けない）
const UI_DEF = 1.25, uiOk = v => typeof v === 'number' && isFinite(v) && v >= 0.5 && v <= 3;
export const UI = {s: uiOk(ls('automap-ui', UI_DEF)) ? ls('automap-ui', UI_DEF) : UI_DEF};
export function setUI(s) { if (!uiOk(s)) s = UI_DEF; UI.s = s; document.documentElement.style.setProperty('--u', s); lsSet('automap-ui', s); emit('ui'); }

export const S = {
  songs: [], song: null, file: null,   // 曲の一覧・開いている曲・アプリの結果のファイル（out/ の中の名前）
  D: null,                              // 曲のデータ（server.py の song_data）
  W: {ranges: [], line: [], auto_rest: {on: false, b: null}},
  sel: [], edit: null, panel: {}, cand: [], lineSel: null,
  t: 0,                                 // 今の時刻（元の音源の秒）
  view: null,                           // 見ている難易度（帯「作った譜面」・3D・★）。null＝基準（S.D.base）。派生を見ている間は編集できない（locked）
};
// 難易度の画面の名前（automap/diffs.py の TEXT と同じ）
export const DIFF_TEXT = {Easy: 'Easy', Normal: 'Normal', Hard: 'Hard', Expert: 'Expert', ExpertPlus: 'Expert+'};
export const diffText = d => DIFF_TEXT[d] || d || '';
let nextId = 1;

// 拍 ⇔ 元の音源の秒（テンポの変わる曲は S.D.tp＝[[拍, BPM]…]・js/tempomap.js）。画面で拍と秒を直す所はどこもこれを通す
const TM = {D: null, m: null};
export function tempo() { if (TM.D !== S.D) { TM.D = S.D; TM.m = new TempoMap(S.D.bpm, S.D.tp); } return TM.m; }
export const beatOf = sec => tempo().beat(sec + S.D.lead);
export const timeOf = b => tempo().sec(b) - S.D.lead;
export const bpmAt = b => tempo().bpmAt(b);
export const BEATS = () => S.D.mus.beats;
export function barIdx(b) { const B = BEATS(); let lo = 0, hi = B.length - 1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (B[m] <= b + 1e-6) lo = m; else hi = m - 1; } return lo; }
export function barEndBeat(i) { const B = BEATS(); return i + 1 < B.length ? B[i + 1] : B[B.length - 1] + 4; }
export function nearestBar(b) { const i = barIdx(b), a = BEATS()[i], e = barEndBeat(i); return b - a < e - b ? a : e; }
export function rangeText([b0, b1]) {
  const n = barIdx(b1 - 0.01) - barIdx(b0) + 1;
  return tf('st.range', '{t0}〜{t1}（拍 {b0}〜{b1}・{n}小節）', {t0: fmt(timeOf(b0)), t1: fmt(timeOf(b1)), b0: +b0.toFixed(2), b1: +b1.toFixed(2), n});
}

// ---- 同じ振りの形（intent.apply の決まりと同じ）→ {byId: Map(id → {group, form 'A'|'B', n 回目, key, link 形に付いた指示か, arr アレンジか, last グループの最後の回か}),
//      members: Map(key → [id])} ----。W＝作業ファイル（既定は今の物・「これにする」で控える写しにも使う）
export function motifForms(W = S.W) {
  const groups = new Map(), byId = new Map(), members = new Map();
  W.ranges.forEach(r => { const m = r.set.motif; if (m && m.group && !r.set.rest) { if (!groups.has(m.group)) groups.set(m.group, []); groups.get(m.group).push(r); } });
  [...groups.entries()].forEach(([g, rs], gi) => {
    rs.sort((a, b) => a.b0 - b.b0 || a.id - b.id);
    const arrange = (rs[0].set.motif.mode === 'arrange');
    rs.forEach((r, i) => {
      const form = arrange && i % 2 === 1 ? 'B' : 'A', n = arrange ? Math.floor(i / 2) + 1 : i + 1, key = g + '|' + form;
      byId.set(r.id, {group: g, form, n, key, gi, link: false, arr: arrange, last: i === rs.length - 1});
      if (!members.has(key)) members.set(key, []); members.get(key).push(r.id);
      W.ranges.forEach(q => {   // 形の区間の中に収まる、同じ振りでない指示＝その形に付く
        if (q.set.motif || q.set.rest || byId.has(q.id) || q.b0 < r.b0 - 1e-6 || q.b1 > r.b1 + 1e-6) return;
        byId.set(q.id, {group: g, form, n, key, gi, link: true, arr: arrange}); members.get(key).push(q.id);
      });
    });
  });
  return {byId, members};
}
// 形の回（同じ振りの指示の区間・形に付いた指示は入れない）の id を回の順に
export const formRuns = (MF, key) => (MF.members.get(key) || []).filter(id => !MF.byId.get(id).link);
// 形の設定＝各回の同じ振りの指示の motif 以外の項目（docs/アプリ仕様.md 15 節）
export const withoutMotif = set => { const o = Object.assign({}, set); delete o.motif; return o; };
// 形の回ごとに違う項目 → [{k, vals: [{v（無ければ undefined）, ids}]}]（全部の回で同じなら空）
export function formDiff(MF, key, W = S.W) {
  const rs = formRuns(MF, key).map(id => W.ranges.find(q => q.id === id)).filter(Boolean), out = [];
  [...new Set(rs.flatMap(r => Object.keys(withoutMotif(r.set))))].forEach(k => {
    const m = new Map();
    rs.forEach(r => { const v = r.set[k], s = v === undefined ? '' : stable(v); if (!m.has(s)) m.set(s, {v, ids: []}); m.get(s).ids.push(r.id); });
    if (m.size > 1) out.push({k, vals: [...m.values()]});
  });
  return out;
}
// 同じ振りの回を消す時の選び（帯の右クリック・一覧の「消す」・指示の欄の「消す」・Delete）→ [[名前, する事]]。回でなければ null
export function formDeleteItems(r, MF = motifForms()) {
  const f = MF.byId.get(r.id); if (!f || f.link) return null;
  const runs = formRuns(MF, f.key), other = formRuns(MF, f.group + '|' + (f.form === 'A' ? 'B' : 'A'));
  const links = (MF.members.get(f.key) || []).length - runs.length;
  const glinks = links + (MF.members.get(f.group + '|' + (f.form === 'A' ? 'B' : 'A')) || []).length - other.length;
  const run = f.form + f.n, nAll = runs.length + other.length;
  return [[f.arr && !f.last ? tf('st.delOneSwap', 'この回（{run}）だけ消す（後ろの回の A・B が入れ替わる）', {run}) : tf('st.delOne', 'この回（{run}）だけ消す', {run}),
           () => emit('deleteDirective', r, 'one')],
          [links ? tf('st.delFormLinks', '形 {form} の全部を消す（{n} 回・形に付いた指示 {k} 個も）', {form: f.form, n: runs.length, k: links})
                 : tf('st.delForm', '形 {form} の全部を消す（{n} 回）', {form: f.form, n: runs.length}), () => emit('deleteDirective', r, 'form')],
          [glinks ? tf('st.delGroupLinks', 'グループ「{group}」の全部を消す（同じ振りをやめる・{n} 回・付いた指示 {k} 個も）', {group: f.group, n: nAll, k: glinks})
                  : tf('st.delGroup', 'グループ「{group}」の全部を消す（同じ振りをやめる・{n} 回）', {group: f.group, n: nAll}), () => emit('deleteDirective', r, 'group')]];
}
// 形の色: グループごとの色合い。A＝濃い・B＝明るい（帯では B に斜めの縞）
export function formColor(f, light = 0) {
  const h = (f.gi * 137.508 + 280) % 360;
  return f.form === 'A' ? `hsl(${h},62%,${40 + light}%)` : `hsl(${h},70%,${60 + light}%)`;
}
export const formLabel = f => `${f.form}${f.n} ${f.group}`;

// ---- 知らせ合い ----
const subs = {};
export function on(ev, fn) { (subs[ev] = subs[ev] || []).push(fn); }
export function emit(ev, ...a) { (subs[ev] || []).forEach(fn => fn(...a)); }

// ---- 作業ファイル・元に戻す ----
const undoStack = [], redoStack = [];
const snap = () => JSON.stringify(S.W);
export const stable = v => v && typeof v === 'object' && !Array.isArray(v) ? '{' + Object.keys(v).sort().map(k => JSON.stringify(k) + ':' + stable(v[k])).join(',') + '}' : JSON.stringify(v);
export const rangeKey = r => stable([r.b0, r.b1]) + stable(r.set || {});   // 全く同じ区間・指示（2回付けた）を見分ける（指示の並び順によらない）
// ---- 元にする音（2026-11-23 から重ねられる＝'vocal+drums+bass' 等・作る側は automap/intent.py の _kinds） ----
export const SOURCES = [['vocal', t('ui.vocals', '歌')], ['drums', t('ui.drums', 'ドラム')], ['bass', t('ui.bass', 'ベース')], ['inst', t('st.src.inst', '楽器')]];   // [値, 画面の名前]
export const sourceList = v => { const xs = String(v || '').split('+'); return SOURCES.map(([k]) => k).filter(k => xs.includes(k)); };
export const sourceJoin = xs => SOURCES.map(([k]) => k).filter(k => xs.includes(k)).join('+');
export const sourceText = v => tf('st.srcText', '元:{list}', {list: sourceList(v).map(k => SOURCES.find(s => s[0] === k)[1]).join(t('st.srcJoin', '＋')) || v});
// 型の幅（set.rare・2026-11-24）: ごく珍しいまでは前からの 1（true・「ごく珍しい」も同じ）・ほかの段は段の名前（automap/intent.rare_of と同じ決まり）
export const RARE_STEPS = ['定番', 'よくある', 'やや珍しい', '珍しい'];
export const rareNorm = v => (v === true || v === 1 || v === 'ごく珍しい') ? 1 : RARE_STEPS.includes(v) ? v : (typeof v === 'number' && v > 0 ? 1 : null);
// 画面の字（段の名前 RARE_STEPS は作業ファイルの値＝訳さない・画面に出す時だけ訳す）。段ごとに 1 つの文のキー（段の名前を「〜型まで」の
// かけらにつながない＝ほかの言語で語順を変えられる）
const RARE_UPTO = () => ({'よくある': t('st.rare.upToCommon', 'よくある型まで'), 'やや珍しい': t('st.rare.upToUncommon', 'やや珍しい型まで'),
                          '珍しい': t('st.rare.upToRare', '珍しい型まで')});
export const rareText = v => { const n = rareNorm(v); return n === 1 ? t('st.rare.upToVeryRare', 'ごく珍しい型まで') : n === '定番' ? t('st.rare.stdOnly', '定番の型だけ')
  : n ? (RARE_UPTO()[n] || n) : t('st.rare.bad', '型の幅（値が使えない）'); };

// ---- 意思入れの重なりの決まり（2026-11-23 利用者）: ふつうの指示どうし・同じ振りの回どうしは重ねない。同じ振りの回とふつうの指示は重ねてよい
// （重なった所は同じ振りが勝つ・回の中に収まるふつうの指示は形の全部に効く＝形に付いた指示）。前は重ねて付けられ、両方効くのに帯には 1 つしか
// 見えなかった。帯の意思入れは上の段＝ふつうの指示・下の段＝同じ振り（timeline.js）。作る・動かす所は clashes で確かめる
export const layerOf = set => set && set.motif ? 'motif' : 'plain';
const EPS = 1e-6;
export function clashes(b0, b1, layer, skip = () => false, W = S.W) {   // [b0, b1] と重なる同じ段の指示（skip(r) が真の物は除く）
  return W.ranges.filter(r => !skip(r) && layerOf(r.set) === layer && r.b0 < b1 - EPS && r.b1 > b0 + EPS);
}
export const clashText = rs => rs.slice(0, 3).map(r => rangeText([r.b0, r.b1])).join(t('ui.sep', '・')) + (rs.length > 3 ? tf('st.clashMore', ' ほか {n} 個', {n: rs.length - 3}) : '');
export function overlapIds(W = S.W) {   // 決まりに合わない重なり（決まりより前の作業ファイル・履歴から戻した版）→ Set(id)。帯と一覧に印を出す
  const out = new Set(), rs = W.ranges;
  rs.forEach((a, i) => rs.slice(i + 1).forEach(b => {
    if (layerOf(a.set) === layerOf(b.set) && a.b0 < b.b1 - EPS && b.b0 < a.b1 - EPS) { out.add(a.id); out.add(b.id); } }));
  return out;
}
export function newOverlaps(W2, W = S.W) {   // 作業ファイルの写し W2（W を深く写して変えた物）で、新しく決まりに合わなくなった指示 → [区間]
  const before = overlapIds(W), after = overlapIds(W2);
  return W2.ranges.filter(r => after.has(r.id) && !before.has(r.id));
}
const subsetOf = (a, b) => Object.keys(a).every(k => stable(a[k]) === stable(b[k]));
function mergeSame(rs) {   // 同じ区間・同じ段で、片方の指示がもう片方に全部含まれる物は、含む方だけ残す（桃源郷の 334〜336 の「元:ドラム」と「元:ドラム・キック2」）
  return rs.filter((r, i) => !rs.some((q, j) => j !== i && Math.abs(q.b0 - r.b0) < EPS && Math.abs(q.b1 - r.b1) < EPS
    && layerOf(q.set) === layerOf(r.set) && subsetOf(r.set || {}, q.set || {}) && (!subsetOf(q.set || {}, r.set || {}) || j < i)));
}
export function setWork(w) {
  const seen = new Set(), rs = mergeSame((w.ranges || []).filter(r => { const k = rangeKey(r); if (seen.has(k)) return false; seen.add(k); return true; }));
  S.W = {ranges: rs.map(r => Object.assign({id: nextId++, b0: r.b0, b1: r.b1, set: r.set || {}}, droppedOf(r))),
         line: (w.line || []).map(k => ({b: k.b, k: k.k, smooth: !!k.smooth})),
         auto_rest: w.auto_rest || {on: false, b: null}, from: w.from,   // 前の library（曲ごとのライブラリの設定）は 2026-11-28 に除いた（サーバーが読む時に外す）
         amount: w.amount && w.amount.mode && w.amount.mode !== 'auto' ? w.amount : null,           // amount＝量の目安（library.js の量と難しさの窓・null＝自動＝今のまま）
         diff: w.diff || null, expand: w.expand || null};   // diff＝基準の難易度（null＝ExpertPlus）・expand＝最後に展開した設定（expand.js・docs/アプリ仕様.md 17 節）
  S.W.njs = w.njs && typeof w.njs.base === 'number' ? {base: w.njs.base} : null;   // njs＝3D で決めた基準の NJS（preview.js・app/njsbase.py・null＝式のまま）
  S.W.place = placeOf(w.place);   // place＝振りにくさ（library.js の欄・app/library.py の place_extra・null＝段 0）
  undoStack.length = 0; redoStack.length = 0; S.edit = null; S.lineSel = null;
  emit('work'); emit('history');
}
// 派生の難易度を見ている間は編集できない（2026-11-03 利用者「展開した先の難易度を選んでいるときは編集ができないように・基準の難易度に
// 戻ってこないと編集できないようにロック」）: 作業ファイルを変える操作（commit・元に戻す・やり直す）を止めて emit('locked')（main.js が
// 知らせる）。画面の側でも、編集の口（class="lockable"・右の欄と一覧の覆い）を main.js が止める。展開の窓が書く基準（diff）と展開の設定
// （expand）は派生を見ていても書く（opts.force）
export const locked = () => !!S.view;
export function commit(fn, opts = {}) {   // fn(W) で変える。opts.before: ドラッグの始めに取った控え（ドラッグの1回を1つの操作に）
  if (locked() && !opts.force) { if (opts.before != null) restore(opts.before); emit('locked'); emit('work'); return false; }
  const before = opts.before ?? snap();
  fn(S.W);
  if (snap() === before) { emit('work'); return; }
  undoStack.push(before); if (undoStack.length > 300) undoStack.shift();
  redoStack.length = 0;
  changed();
}
export function takeSnap() { return snap(); }
function restore(s) { const w = JSON.parse(s); S.W = w; S.lineSel = null; if (!S.W.ranges.some(r => r.id === S.edit)) S.edit = null; }
export function undo() { if (locked()) { emit('locked'); return; } if (!undoStack.length) return; redoStack.push(snap()); restore(undoStack.pop()); changed(); }
export function redo() { if (locked()) { emit('locked'); return; } if (!redoStack.length) return; undoStack.push(snap()); restore(redoStack.pop()); changed(); }
export const canUndo = () => undoStack.length > 0 && !locked(), canRedo = () => redoStack.length > 0 && !locked();
export function newId() { return nextId++; }

let saveTimer = null;
function changed() { emit('work'); emit('history'); clearTimeout(saveTimer); saveTimer = setTimeout(saveWork, 600); if (!S.readonly) emit('status', t('st.saveWait', '保存を待っている…')); }
// 作業ファイルに書く形（区間は始まりの順・同じ始まりは付けた順のまま＝重なる「案」は後の物が勝つ）
// 区間の dropped（2026-11-30・automap/library_setting._migrate_range）＝前の版の指示のうち読み替えで外した物の名前（「除いた指示（今は効かない）」の札）。
// 区間の上の項目（set の外）＝作る側には渡らない（server.intent_table）・「変えた所だけ」の比べにも入らない。保存で持ち回る（無いと次の保存で消え、
// set からはもう外れているので二度と分からない）。指示を直す（「この指示を直す」）と外す（inspector.js）
export const droppedOf = r => Array.isArray(r.dropped) && r.dropped.length ? {dropped: r.dropped.filter(x => typeof x === 'string')} : {};
// 量 + を付けたのに増やせなかった区間（2026-11-30・作り直しの報告の行・GET /api/amount_short・app/shortfall.py）: S.short＝[{b0, b1, amount, kinds,
// before, after, have, why}]（基準の今の結果の報告の物）。作業ファイルには書かない＝未反映の知らせ・前の譜面に寄せるのに関わらない
const SHORT_WHO = () => ({vocal: t('st.who.vocal', '歌の音符'), kick: t('st.who.drums', 'ドラムの音'), snare: t('st.who.drums', 'ドラムの音'),
  bass: t('st.who.bass', 'ベースの音'), other: t('st.who.other', 'その他の楽器の音')});
export const shortWho = x => { const W = SHORT_WHO(); return [...new Set((x.kinds || []).map(k => W[k] || k))].join(t('ui.sep', '・')); };
export const shortOf = r => r && r.set && r.set.amount >= 1 ? ((S.short || []).find(x => Math.abs(x.b0 - r.b0) < 1e-6 && Math.abs(x.b1 - r.b1) < 1e-6
  && x.amount === Math.min(2, r.set.amount)) || null) : null;
export const shortText = x => x.why === 'doubles'
  ? tf('st.short.doubles', '量 {amt}: 打点は増えた（{hb} → {ha}）・両手が減ってノーツは {x0} → {x1}', {amt: SIGN(x.amount), hb: x.hits_before, ha: x.hits_after, x0: x.before, x1: x.after})
  : x.why === 'other' ? tf('st.short.other', '量 {amt} は増やせなかった（ほかの決まりで打点も増えなかった）', {amt: SIGN(x.amount)})
  : tf('st.short.lack', '量 {amt} は増やせなかった（{who}が足りない）', {amt: SIGN(x.amount), who: shortWho(x)});
// 案内で目立たせるボタン [指示の名前, 値]: 打点は増えたが両手が減った時は「キックで決める 1」「両手 +2」（強い所を両手に＝ノーツが増える。
// 「両手 +1」は小節の頭と真ん中だけでほとんど増えない＝BURN の拍 290〜306 で 37 → 38・キック 1 で 41・両手 +2 で 56・2026-11-30）・ほかは足すと増える音
export const shortNudge = x => x.why === 'doubles' ? [['kick', 1], ['hands', 2]] : shortAdd(x).map(v => ['source', v]);
// 欄の案内: 足すと増える音（元にした音の外）＝歌・ドラム・ベース・その他の楽器のうち元にしていない物（ボタンの値の名前）
const SRC_OF = {vocal: 'vocal', kick: 'drums', snare: 'drums', bass: 'bass', other: 'inst'};
export const shortAdd = x => ['vocal', 'drums', 'bass', 'inst'].filter(v => !(x.kinds || []).some(k => SRC_OF[k] === v));
const SRC_NAME = () => ({vocal: t('ui.vocals', '歌'), drums: t('ui.drums', 'ドラム'), bass: t('ui.bass', 'ベース'), inst: t('ui.otherInst', 'その他の楽器')});
const addList = x => { const N = SRC_NAME(); return shortAdd(x).map(v => N[v]).join(t('ui.sep', '・')); };
export const shortHint = x => {
  const v = {hb: x.hits_before, ha: x.hits_after, db: x.dbl_before, da: x.dbl_after, x0: x.before, x1: x.after, amt: SIGN(x.amount)};
  if (x.why === 'doubles') return tf('st.hint.doubles', '打点（打つタイミング）は {hb} → {ha} に増えたが、打点が詰まって両手同時が {db} → {da} に減ったので、ノーツの数は {x0} → {x1}。ノーツも増やすなら「キックで決める」か「両手 +2」を一緒に付ける（強い所を両手にする）', v);
  Object.assign(v, {who: shortWho(x), add: addList(x)});
  if (x.why === 'other') return x.amount >= 2
    ? tf('st.hint.other2', 'この区間は打点を選び直して増やしたが、ほかの決まり（両手・くり返しのそろえ等）で、できた譜面のノーツは増えなかった（{x0} → {x1}）。量のラインで上げるか、「元にする音」に {add} を足すと増える', v)
    : tf('st.hint.other', 'この区間は打点を選び直して増やしたが、ほかの決まり（両手・くり返しのそろえ等）で、できた譜面のノーツは増えなかった（{x0} → {x1}）。量を +2 にする・量のラインで上げるか、「元にする音」に {add} を足すと増える', v);
  return x.why === 'weak'
    ? tf('st.hint.weak', 'この区間は{who}を拾おうとしても音が小さくて拾えず、量 {amt} でもノーツが増えなかった（{x0} → {x1}）。「元にする音」に {add} を足すと増える（「空きを埋める」・量のラインでも増やせる）', v)
    : tf('st.hint.full', 'この区間は{who}をほとんど拾い切っていて、量 {amt} でもノーツが増えなかった（{x0} → {x1}）。「元にする音」に {add} を足すと増える（「空きを埋める」・量のラインでも増やせる）', v);
};
// 除いた指示の名前（作業ファイルの区間の dropped＝automap/library_setting.DROPPED_TEXT の日本語のまま控えに入る）→ 今の言語の字（知らない名前はそのまま）
export const droppedName = n => ({'型の幅': t('lib.dropped.rare', '型の幅'), '型の変わり方': t('lib.dropped.variety', '型の変わり方'),
  '腕の高さ（上げる側）': t('lib.dropped.height', '腕の高さ（上げる側）'), '★の帯（★の範囲）': t('lib.dropped.band', '★の帯（★の範囲）')})[n] || n;
export const droppedText = r => tf('st.dropped', '除いた指示（今は効かない）: {list}', {list: (r.dropped || []).map(droppedName).join(t('ui.sep', '・'))});   // 一覧の札・帯の字
export const DROP_TIP = r => tf('st.dropTip', '前の版で付けた指示のうち「{list}」は今の版で除いた（作り直しても効かない）。{mid}別の指示にするなら「直す」で欄を選んで「この指示を直す」（直すとこの札は消える）',
  {list: (r.dropped || []).map(droppedName).join(t('st.dropJoin', '」「')),
   mid: Object.keys(r.set || {}).length ? t('st.dropTip.other', 'ほかの指示はそのまま効く。') : t('st.dropTip.none', 'この区間にはほかの指示が無い＝要らなければ「消す」。')});
export const workBody = (W = S.W) => ({ranges: W.ranges.map(r => Object.assign({b0: r.b0, b1: r.b1, set: r.set}, droppedOf(r))).sort((a, b) => a.b0 - b.b0),
                                      line: W.line.slice().sort((a, b) => a.b - b.b), auto_rest: W.auto_rest,
                                      ...(W.amount ? {amount: W.amount} : {}),
                                      ...(W.diff ? {diff: W.diff} : {}), ...(W.expand ? {expand: W.expand} : {}),
                                      ...(W.njs ? {njs: W.njs} : {}), ...(W.place ? {place: W.place} : {})});
// 振りにくさ（2026-11-26）: {tough: 整数（−2〜+3＝automap/library_setting.TOUGH_STEPS・0 は書かない）}・0 なら null（app/library.py の place_extra が
// compose へ）。前の「置き方の決まり」の 2 つのチェック（side・skew）は同じ日に段 +2・+3 へまとめた＝読まない（サーバーも読む時に外す）
export const TOUGH_MIN = -2, TOUGH_MAX = 3;   // 段の端（library_setting.TOUGH_STEPS と同じ・画面の欄は /api/library の tough_steps を読む）
export function placeOf(p) {
  const o = {};
  const tg = p && typeof p.tough === 'number' && isFinite(p.tough) ? Math.max(TOUGH_MIN, Math.min(TOUGH_MAX, Math.round(p.tough))) : 0;
  if (tg) o.tough = tg;
  return Object.keys(o).length ? o : null;
}
export async function saveWork() {
  clearTimeout(saveTimer); saveTimer = null;
  if (!S.file || S.readonly) return;   // readonly＝確かめ用（#test）。本物の作業ファイルを書き換えない
  const body = workBody();
  // keepalive＝窓を閉じる・読み込み直す途中でも送り切る（2026-11-09: 前は閉じる時の保存の送信がページと一緒に切れ得た＝閉じる直前の変更が
  // 落ちる隙間があった）。keepalive で送れるのは 64KB まで（作業ファイルは今 6KB ほど）＝大きい時だけ普通に送る
  const keepalive = new TextEncoder().encode(JSON.stringify(body)).length < 60000;
  try { await api('PUT', '/api/work?file=' + encodeURIComponent(S.file), body, {keepalive}); emit('status', t('st.saved', '作業ファイルに保存した')); emit('saved'); }
  catch (e) { emit('status', tf('st.saveFail', '保存できなかった: {err}', {err: e.message}), true); }
}
addEventListener('pagehide', () => { if (saveTimer) saveWork(); });   // 保存を待っている間（変えてから 0.6 秒）に閉じた時も書く

// ---- サーバー ----
export async function api(method, url, body, opt = {}) {
  const r = await fetch(url, {method, keepalive: !!opt.keepalive, headers: body !== undefined ? {'Content-Type': 'application/json', 'X-Automap': '1'} : {'X-Automap': '1'},
                              body: body !== undefined ? JSON.stringify(body) : undefined,
                              signal: opt.timeout ? AbortSignal.timeout(opt.timeout) : undefined});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.error || r.statusText), {status: r.status});
  return d;
}
// 見張りの読み込み（2026-12-30）: 1 回の失敗で見張りをやめない。通信の失敗・答えが来ない（ASK.timeout）・5xx・途中で切れた答え（ok(答え) が偽）は
// 1 秒おきに取り直し、続けて ASK.tries 回かつ ASK.give ミリ秒だめなら投げる。4xx（404＝その作業は無い・合言葉が違う）は取り直さずに投げる。
// opt: ok＝答えの形・get＝サーバーへの口（作り物に替えられる）・mine＝まだ自分の番か（偽になったら null を返す）
const ASK = {timeout: 10000, give: 10000, tries: 6, wait: 1000};
export async function ask(url, {ok = () => true, get = api, mine = () => true} = {}) {
  for (let n = 1, t0 = 0; ; n++) {
    try {
      const d = await get('GET', url, undefined, {timeout: ASK.timeout});
      if (!mine()) return null;
      if (ok(d)) return d;
      throw new Error(t('ver.star.noAnswer', '答えが無い'));
    } catch (e) {
      if (!mine()) return null;
      t0 = t0 || Date.now();
      if ((e.status >= 400 && e.status < 500) || (n >= ASK.tries && Date.now() - t0 >= ASK.give)) throw e;
    }
    await new Promise(r => setTimeout(r, ASK.wait));
    if (!mine()) return null;
  }
}
/** 作業（/api/job）の今の様子。待つ・くり返すのは呼ぶ側 */
export const askJob = (id, opt = {}) => ask('/api/job?id=' + encodeURIComponent(id), {ok: j => !!(j && j.state), ...opt});
