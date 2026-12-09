// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 作った譜面の★（app/rating.py・nlm-rating の近似）を上の列の #starInfo に出す。main.js が init(app) を呼ぶ。
// 曲を開いた時（作業ファイルを読んだ＝'work' で開いている結果のファイルが変わった時）・作り直した後（'generated'）・
// 譜面を読み直した後（'chart'＝履歴から戻した・別の案を選んだ）に測り直す。サーバーは中身が同じなら前の答えを返す。
// 測るのは見ている難易度（S.view＝派生を見ている時は &diff=・基準の時は渡さない＝サーバーが基準の難易度）。派生の時は難易度の名前を並べる。
// 前は作業ファイルのライブラリの★の帯を「（ライブラリ ★〜8.5）」と並べていた（2026-11-26 に除いた＝曲の設定は★で絞らない）。
// ★の内訳（Pass・Tech・Acc）は★の隣に小さく並べる（2026-11-26 利用者「テックとか ACC とかの細かい指標が見えない」・前は重ねた時の説明だけ）。
// 字と説明の部品（partsHTML・partsTip・PARTS）は難易度の展開の窓の表も使う（expand.js）。狭い時は内訳だけ次の行へ折り返す（rating.css）。
import {S, $, api, on, diffText} from './store.js';
import {t, tf, th} from './i18n.js';

let seq = 0, shownFile = null, last = null, timer = null, tested = false;

const f2 = v => (v == null ? '—' : (+v).toFixed(2));
const f1 = v => (v == null ? '—' : (+v).toFixed(1));
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
// 版の上 2 つが本家の PP の版（4.1.0＝PPv4.1）。本家との差はスコアから譜面ごとに決まる Acc の倍率の分で、上下どちらにもずれる
const note = v => {
  const m = /^(\d+\.\d+)\./.exec(v || '');
  return m ? tf('rt.noteVer', '作った譜面の★（BeatLeader の★の近似・PPv{pp}（nlm-rating {ver}）。本家とは数 % ずれることがある）', {pp: m[1], ver: v})
    : t('rt.note', '作った譜面の★（BeatLeader の★の近似。本家とは数 % ずれることがある）');
};

// ★の 3 つの中身（BeatLeader の PPv4・beatleader-analyzer と RatingAPI の計算を使う人の言葉で）: [答えの項目, 出す名前, 何の難しさか]
// 字は読み込んだ時に今の言語で（言語を切り替えると画面を読み込み直す＝js/i18n.js）。項目の名前（Pass・Tech・Acc）は訳さない
export const PARTS = [
  ['pass', 'Pass', t('rt.part.pass', '通しきる難しさ（一番きつい数秒の間の振りの速さと量）')],
  ['tech', 'Tech', t('rt.part.tech', '振りの技の難しさ（手首の角度の無理・体のひねり＝振りの向きの曲がりや大きな移動）')],
  ['acc', 'Acc', t('rt.part.acc', '精度の取りにくさ（上位の人がどこまで精度を出せるかの予測から）')],
];
export const PARTS_NOTE = t('rt.partsNote', '★はこの 3 つを合わせた値（96% の精度で遊んだ時の値）。nlm-rating の近似で、本家の BeatLeader とは数 % ずれることがある');
// 重ねた時の説明（何の難しさか・1 行ずつ）
export const partsTip = () => PARTS.map(([, n, what]) => tf('rt.partLine', '{name}＝{what}', {name: n, what})).join('\n') + '\n' + PARTS_NOTE;
// 答え（/api/rating の done の形）に内訳があるか
export const hasParts = r => !!r && PARTS.some(([k]) => r[k] != null);
// 内訳の字（小数 1 桁・「Pass 5.1 Tech 3.2 Acc 7.0」）。無ければ空
export function partsHTML(r) {
  if (!hasParts(r)) return '';
  return `<span class="rtParts">${PARTS.map(([k, n]) => `<span class="rtP"><i>${n}</i> ${f1(r[k])}</span>`).join('')}</span>`;
}
// 内訳の 1 行（重ねた時の説明用・小数 2 桁）
export const partsLine = r => PARTS.map(([k, n]) => `${n} ${f2(r[k])}`).join(t('ui.sep', '・'));

function show(html, title, cls = '') {
  const el = $('starInfo'); if (!el) return;
  el.innerHTML = html; el.title = title; el.className = 'sub rating ' + cls;
}

function render() {
  const r = last;
  if (!r) return;
  if (r.state === 'unavailable') { show('★ —', tf('rt.na', '★を測れない: {err}', {err: r.error}), 'na'); return; }
  if (!r.ok) { show('★ ?', tf('rt.failed', '★を測れなかった: {err}', {err: r.error || ''}), 'bad'); return; }
  if (r.skipped || r.stars == null) {   // 「20 個より少ない」は nlm-rating の tooFewNotes の時だけ（前は理由が別でも付いた）
    show('★ —', r.skipped === 'tooFewNotes' ? tf('rt.fewNotes', '★を測れない（ノーツが 20 個より少ない・ノーツ {n}）', {n: r.notes})
      : tf('rt.skipped', '★を測れない（{why}・ノーツ {n}）', {why: r.skipped || t('rt.noAnswer', '答えが無い'), n: r.notes}), 'na'); return; }
  const der = r.view_diff && S.D && r.view_diff !== S.D.base ? r.view_diff : null;   // 派生の★
  const sep = t('ui.sep', '・');
  const title = `${note(r.version)}\n★ ${f2(r.stars)}${sep}${partsLine(r)}` +
    (r.predicted_acc != null ? tf('rt.tipAcc', '・予測精度 {n}%', {n: (r.predicted_acc * 100).toFixed(1)}) : '') +
    `\n${partsTip()}` +
    '\n' + tf('rt.tipNotes', 'ノーツ {n}', {n: r.notes}) + (r.nps ? tf('rt.tipNps', '・1秒 {n} ノーツ', {n: r.nps.toFixed(1)}) : '') +
    tf('rt.tipNjs', '・NJS {n}', {n: r.njs}) +
    (r.bombs ? tf('rt.tipBombs', '・ボム {n}', {n: r.bombs}) : '') + (r.walls ? tf('rt.tipWalls', '・壁 {n}', {n: r.walls}) : '') +
    `\n${r.diff}${sep}${r.file}`;
  show(`<span class="rtMain"><b>★ ${f2(r.stars)}</b>` + (der ? `<span class="lib">${th('rt.der', '（{diff}）', {diff: diffText(der)})}</span>` : '') + '</span>' + partsHTML(r), title);
}

async function refresh() {
  const file = S.file;
  if (!file) return;
  const my = ++seq, diff = S.view || '', req = file + '|' + diff;
  shownFile = file;
  const el = $('starInfo');
  if (el) { el.classList.add('busy'); if (!last || last.file_req !== req) show(t('rt.busy', '★ 測っている…'), t('rt.busyT', '作った譜面の★を nlm-rating で測っている'), 'busy'); }
  for (let i = 0; i < 40; i++) {
    let r;
    try { r = await api('GET', '/api/rating?wait=8&file=' + encodeURIComponent(file) + (diff ? '&diff=' + encodeURIComponent(diff) : '')); }
    catch (e) { if (my === seq) { last = null; show('★ ?', tf('rt.failed', '★を測れなかった: {err}', {err: e.message}), 'bad'); } return; }
    if (my !== seq) return;
    if (r.state === 'running') continue;
    last = {...r, file_req: req};
    render();
    return;
  }
  if (my === seq) show('★ ?', t('rt.slow', '★を測るのに時間がかかりすぎた'), 'bad');
}

function later() { clearTimeout(timer); timer = setTimeout(refresh, 80); }   // 'chart' と 'generated' が続けて来ても 1 回だけ

// 確かめ用（見えない Edge で写す・合言葉のある時だけ＝key.js）: #rttest=done|busy|bad|na|skip|der（&w=幅 px で 3D の右上の欄を狭める）
// → 作り物の答えを上の列の★に出す（サーバーには聞かない）・#rttestOut に字・説明・幅
function selfTest(h) {
  const k = (h.match(/^#rttest=?([a-z]*)/) || [])[1] || 'done', w = (h.match(/&w=(\d+)/) || [])[1];
  const base = S.D ? S.D.base : 'ExpertPlus', der = base === 'Expert' ? 'Hard' : 'Expert';
  const r = {state: 'done', ok: true, version: '4.1.0', stars: 6.4231, pass: 5.123, tech: 3.214, acc: 7.012, predicted_acc: 0.9781,
    notes: 812, nps: 4.31, njs: 16, diff: base, file: S.file || 'x.nlmf', view_diff: k === 'der' ? der : base};
  last = k === 'busy' ? null : k === 'bad' ? {ok: false, error: '作り物の失敗'} : k === 'na' ? {state: 'unavailable', error: 'nlm-rating が無い'}
    : k === 'skip' ? {...r, skipped: 'tooFewNotes', stars: null, notes: 12} : r;
  if (k === 'busy') show(t('rt.busy', '★ 測っている…'), t('rt.busyT', '作った譜面の★を nlm-rating で測っている'), 'busy'); else render();
  const side = $('pvSide'); if (w && side) side.style.width = w + 'px';
  setTimeout(() => {
    const el = $('starInfo'), b = el.getBoundingClientRect(), pb = el.parentElement.getBoundingClientRect();
    const pre = document.createElement('pre'); pre.id = 'rttestOut'; pre.style.display = 'none';
    pre.textContent = JSON.stringify({text: el.textContent, title: el.title, w: Math.round(b.width), h: Math.round(b.height),
      over: Math.round(b.right - pb.right), lines: Math.round(b.height / parseFloat(getComputedStyle(el).lineHeight || '16'))});
    document.body.appendChild(pre);
  }, 300);
}

export function init(app) {
  const test = location.hash.startsWith('#rttest');
  on('work', () => {
    if (test) { if (S.D && !tested) { tested = true; setTimeout(() => selfTest(location.hash), 1500); } return; }
    if (S.file && S.file !== shownFile) { last = null; later(); } else render();
  });
  if (test) return;   // 確かめの間はサーバーに聞かない（作り物の答えを上書きしない）
  on('chart', later);
  on('generated', later);
  on('library', later);   // ライブラリの設定を変えた（別の担当が出す時）→ 帯を読み直す（★は前の答えのまま）
  on('generating', v => { const el = $('starInfo'); if (el) el.classList.toggle('stale', !!v); });
}
