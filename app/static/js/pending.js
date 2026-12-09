// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 未反映の意思入れの知らせ（docs/アプリ仕様.md 16 節・利用者 2026-10-26: 付けた指示が譜面に入ったと思い込んで確かめないのを防ぐ）。
// 3D の窓の右上に小さな窓「まだ譜面に入っていない意思入れがあります」（何が・どこ・作り直す・あとで）。3D の窓の中だけ＝ほかの操作は
// そのまま続けられる。「あとで」＝小さな札にたたむ（未反映の間は消えない・押すと開く。全部入ったら、次はまた開いて出す）。上の「作り直す」にも印。
// 比べるのはサーバー（/api/versions/pending＝今の結果のファイルを作った時の作業ファイルと、次の作り直しと同じ決まりで比べる＝前の譜面に
// 寄せる時の「変わった所」と同じ）。聞くのは作業ファイルを保存した時（'saved'）・結果のファイルを読み直した時（'chart'）・曲を開いた時。
// 作り直しの間は隠す（作り直しの間に付けた指示は、終わった後にまた知らせる）。確かめは #ptest（--dump-dom の #pend）。
// 2026-11-30: 基準と作り方の違う派生（derived＝「難易度を展開」で直る・作り直すの印には入れない）・部分だけ今の作り方にした後と「ここから」の
// ある曲の言い方（make.part・make.marker＝曲の一部が前の作り方のまま残る）。
import {S, $, fmt, timeOf, api, on, emit} from './store.js';
import * as player from './player.js';
import {showRange} from './timeline.js';
import {t, tf, th, raw, esc} from './i18n.js';   // 画面の字（docs/開発メモ/多言語.md・キーの頭 pend.）。サーバーの答えの字（d.items・d.why・作り方の名前）は versions.py の物

const PD = {d: null, folded: false, busy: false, file: null, seq: 0, timer: 0, test: false, whole: null, wholeMarker: null};
let A = null;   // main.js から渡された口（generate を使う）

export function init(app) {
  A = app;
  // 3D の中の右上の列（preview.js の #pvSide＝★と結果のファイル名の下・左の見え方の設定とは横に並ぶ＝重ならない・2026-11-09）
  const box = document.createElement('div'); box.id = 'pend'; ($('pvSide') || $('pvWrap')).appendChild(box);
  box.addEventListener('click', onClick);
  on('saved', () => ask(150));
  on('chart', proj => { if (!proj) ask(0); });   // proj あり＝別の案・履歴の版を見ているだけ（結果のファイルは同じ）
  on('work', () => { if (S.file !== PD.file) { PD.file = S.file; PD.d = null; PD.folded = false; render(); ask(0); } });
  on('generating', v => { PD.busy = v; render(); if (!v) ask(0); });
  on('freshNext', render);   // 指示の読み込み・全部外すの後は「全部作り直す」がおすすめ（難易度を展開した後は 'chart' で聞き直す）
}
function ask(ms) { clearTimeout(PD.timer); PD.timer = setTimeout(fetchNow, ms); }
async function fetchNow() {
  if (!S.file || PD.test) return;
  const n = ++PD.seq, file = S.file;
  let d = null;
  try { d = await api('GET', '/api/versions/pending?file=' + encodeURIComponent(file)); } catch (e) { d = null; }
  if (n !== PD.seq || file !== S.file) return;
  if (!d || !shown(d)) PD.folded = false;
  PD.d = d; render();
  // 量のラインの帯の網掛け（作り直した時の量のラインと違う小節＝未反映）: 前の版が分かる時だけ
  S.pendLine = d && d.state !== 'nofile' && d.state !== 'unknown' ? (d.line_was || null) : null; emit('pending');
}
const open = d => d.state === 'some' || d.state === 'nofile';
// 基準と作り方の違う派生（versions.derived_old）。基準の作り方の知らせ（make）が出ている間は基準の知らせだけ（基準を作り直すと派生とまた
// 違う＝先に基準）。上の「作り直す」の印には入れない（作り直しでは直らない＝「難易度を展開」で直る）
const derOf = d => d && d.derived && (d.derived.diffs || []).length && !d.make ? d.derived : null;
const shown = d => open(d) || !!derOf(d);
// 次の作り直しで「変えた所だけ」を選んでも前の譜面に寄せない（曲の全部が変わる）訳（作り直す時に聞く窓・main.js の askGenerate）。
// サーバーの決まり（versions.compose_extra・compose の作り方の印＝automap/make_mark.py）と同じ: 前の版が分からない（履歴が無い等）・
// 作り方（ドラムの両手・手本の箱＝設定の drum_map・melody_box）が前の版と違う・曲の全体の設定（量と難しさ等）を変えた。
// 寄せる時・聞けなかった時は ''。聞く窓を開いた時に聞き直す（保存のたびに覚えた PD.d は少し古いことがある）。#asktest=lib は作り物の訳
export async function wholeWhy() {
  const d = await askPending();
  return d ? whyOf(d) : PD.whole != null ? PD.whole : '';
}
async function askPending() {   // 聞く窓のために今の答えを聞き直す（作り物の訳 PD.whole の時は聞かない）
  if (PD.whole != null || !S.file) return null;
  try { return await api('GET', '/api/versions/pending?file=' + encodeURIComponent(S.file)); } catch (e) { return null; }
}
function whyOf(d) {
  if (d.state === 'unknown') return d.why || t('pend.noPrev', '前の版が分からない');
  if (d.make) return makeText(d.make);
  if ((d.settings || []).length) return tf('pend.settingsChanged', '曲の全体の設定（{list}）を変えた', {list: d.settings.join(t('ui.sep', '・'))});
  return '';
}
// 聞く窓の上の注意の 1 行（無ければ ''）。「ここから」のある曲で作り方が変わった時は、それより後だけが変わり、前は前の作り方のまま残る
export async function wholeLine() {
  const d = await askPending(), why = d ? whyOf(d) : PD.whole != null ? PD.whole : '';
  if (!why) return '';
  const mk = d ? (d.make && d.make.marker != null ? d.make.marker : null) : PD.wholeMarker;
  return mk != null
    ? tf('pend.wholeKoko', '今回は「変えた所だけ」を選んでも{koko}より後は全部が変わる（前の譜面に寄せない）: {why}。「ここから」より前は前の作り方のまま残る。{fix}', {koko: koko(mk), why, fix: FIX_ALL(mk)})
    : tf('pend.whole', '今回は「変えた所だけ」を選んでも曲の全部が変わる（前の譜面に寄せない）: {why}', {why});
}
// 作り物の訳（main.js の #asktest）: 本物と同じ形の答え（{settings: [名前…]} か {make}）から本物と同じ whyOf で作る（同じキー・同じ字）
export function wholeTest(d, marker = null) { PD.whole = whyOf(d); PD.wholeMarker = marker; }
// 作り物の答えの字（#ptest・#asktest）: 本物はサーバーが訳して返す（versions.make_why・make_short・_pending の項目）＝同じキー・同じ既定の文で引く
export const MAKE_TEST = () => ({why: t('srv.ver.mk.new', '作り方が新しくなった'), was: t('srv.ver.mk.old', '前の作り'),
  now: [t('srv.ver.mk.drum', 'ドラムの両手'), t('srv.ver.mk.box', '手本の箱')].join(t('ui.sep', '・'))});
const ITEMS_TEST = () => [tf('srv.ver.pend.ranges', '区間の指示（{list}）', {list: [tf('srv.ver.pend.added', '足した {n}', {n: 1}),
  tf('srv.ver.pend.changed', '変えた {n}', {n: 2}), tf('srv.ver.pend.removed', '消した {n}', {n: 1})].join(t('ui.sep', '・'))}),
  tf('srv.ver.pend.motif', '同じ振り「{names}」（全部の回が変わる）', {names: 'バーン'}), t('srv.ver.pend.line', '量のライン')];
// 作り方が前の版と違う（versions.make_change）の言い方: 「作り方が新しくなった（前の作り → ドラムの両手・手本の箱）」
const makeText = m => tf('pend.make', '{why}（{was} → {now}）', {why: m.why, was: m.was, now: m.now});
const span = s => tf('pend.span', '{t0}〜{t1}', {t0: fmt(timeOf(s[0])), t1: fmt(timeOf(s[1]))});
const koko = b => tf('pend.koko', '「ここから」（{t}・拍 {beat}）', {t: fmt(timeOf(b)), beat: +(+b).toFixed(2)});
// 曲の全部を今の作り方にするには（部分の作り直しの後・「ここから」のある曲）
const FIX_ALL = mk => mk != null ? t('pend.fixAllKoko', '全部を今の作り方にするには「ここから」を外して全部作り直す（残したい所は NLM でクリップの名前に「固定」）')
  : t('pend.fixAll', '全部を今の作り方にするには上の「作り直す」で全部作り直す（残したい所は NLM でクリップの名前に「固定」）');
// 部分だけ今の作り方にした後の、前の作り方のままの所（versions._part_of）
const partText = p => p.kind === 'from' ? tf('pend.partFrom', '{koko}より前', {koko: koko(p.b)}) : tf('pend.partOut', '選んだ区間 {span} の外', {span: span(p.b)});
const derText = der => tf('pend.der', '{list} は前の作り方のまま（基準と作り方が違う）＝「難易度を展開」で作り直すとそろう', {list: der.diffs.map(x => x.text).join(t('ui.sep', '・'))});
const PREFIX = () => t('pend.genPrefix', '（まだ譜面に入っていない意思入れがある）');   // 上の「作り直す」の title の頭

// 前のライブラリの設定のままの派生の小さな札（derived_old・2026-11-27）は 2026-11-28 に除いた（曲のライブラリの設定が無くなった＝比べる物が無い・
// docs/除いた物.md）。2026-11-30 の derived は作り方（報告の作り方の行）で比べる別の物
function render() {
  const box = $('pend'), d = PD.d, on_ = !!d && open(d), der = derOf(d);
  $('gen').classList.toggle('pending', on_);
  if ($('gen').title.startsWith(PREFIX())) $('gen').title = $('gen').title.slice(PREFIX().length);
  if (on_) $('gen').title = PREFIX() + $('gen').title;
  if (!d || PD.busy || !S.D || (!on_ && !der && d.state !== 'unknown')) { box.style.display = 'none'; return; }
  box.style.display = 'flex';   // 縦に並べる（字の所 .pendBody だけを中で送り、ボタンはいつも見える＝app.css の #pend・.pendBox）
  if (d.state === 'unknown' && !der) {   // 前の作り直しが分からない（履歴が無い等）＝比べられない。小さく出すだけ
    box.innerHTML = `<span class="pendTag dim" title="${th('pend.unknownT', '{why}（作り直すと分かるようになる）', {why: d.why || ''})}">${th('pend.unknown', '反映の具合が分からない')}</span>`;
    return;
  }
  if (PD.folded) {
    box.innerHTML = `<button class="pendTag" data-act="open" title="${th('pend.openT', '押すと開く')}">${on_ ? th('pend.foldIntent', '⚠ まだ入っていない意思入れ') : th('pend.foldDer', '⚠ 派生が前の作り方')}</button>`;
    return;
  }
  const fresh = !!S.freshNext;
  let h = '<div class="pendBox"><div class="pendBody">';   // 字の所（長い時は中で送る）＋ボタンの列（いつも見える）
  if (d.state === 'nofile') {
    h += `<div class="pendHead">${th('pend.nofile', '⚠ この曲はまだ作り直していない')}</div><div class="pendWhat">${th('pend.nofileWhat', '結果のファイルが無い（作り直すと作る）')}</div>`;
  } else if (on_) {
    const sp = d.spans || [], more = sp.length - 4, mk = d.make || null;
    const onlyMake = mk && !(d.items || []).length && !(d.settings || []).length;   // 作り方だけ（指示は変えていない）
    const marker = mk && mk.marker != null ? mk.marker : null, part = mk && mk.part ? mk.part : null;
    const item = x => `<div class="pendWhat">${th('pend.item', '・{x}', {x})}</div>`;   // x＝サーバーの答えの字か、ここで作った字（どちらも th がエスケープ）
    h += `<div class="pendHead">${onlyMake ? th('pend.headMake', '⚠ まだ譜面に入っていない変更があります') : th('pend.head', '⚠ まだ譜面に入っていない意思入れがあります')}</div>`
      + [...(d.items || []), ...(d.settings || []).map(x => tf('pend.settingOf', '{name}の設定', {name: x})), ...(mk ? [makeText(mk)] : []),
         ...(part ? [tf('pend.partOld', '曲の一部が前の作り方のまま（{part}）', {part: partText(part)})] : [])]
          .map(item).join('')
      + (der ? item(derText(der)) : '')
      + (sp.length ? `<div class="pendWhere">${th('pend.where', '場所 {links}', {links: raw(sp.slice(0, 4).map((s, i) => `<a data-i="${i}" title="${th('pend.whereT', '帯をこの場所に')}">${esc(span(s))}</a>`).join(' '))})}`
                     + (more > 0 ? th('pend.whereMore', ' ほか {n}', {n: more}) : '') + '</div>' : '')
      + ((d.settings || []).length || mk ? `<div class="pendNote">${(d.settings || []).length ? th('pend.noteSettings', '曲の全体の設定を変えた＝作り直すと曲の全部が変わる（前の譜面に寄せない）')
          : marker != null ? (part ? th('pend.noteKokoPart', '作り直しても変わるのは「ここから」より後だけ。{fix}', {fix: FIX_ALL(marker)})
                                   : th('pend.noteKoko', '作り直しても変わるのは{koko}より後だけ（前は前の作り方のまま残る）。{fix}', {koko: koko(marker), fix: FIX_ALL(marker)}))
          : part ? th('pend.notePart', '曲の一部だけ今の作り方で作り直した。{fix}', {fix: FIX_ALL(null)})
          : th('pend.noteMake', '{why}＝作り直すと曲の全部が変わる（前の譜面に寄せない）', {why: mk.why})}</div>` : '');
  } else {   // 派生の作り方だけ（作り直すの印は無い）
    h += `<div class="pendHead">${th('pend.derHead', '⚠ 派生の難易度の作り方が基準と違います')}</div>`
      + `<div class="pendWhat">${th('pend.item', '・{x}', {x: derText(der)})}</div>`
      + `<div class="pendNote">${th('pend.derNote', '基準: {base}・{list}。このまま書き出すと作り方の混ざった譜面になる',
          {base: der.base, list: der.diffs.map(x => tf('pend.derWas', '{diff}: {was}', {diff: x.text, was: x.was})).join(t('ui.sep', '・'))})}</div>`;
  }
  if (fresh && on_) h += `<div class="pendNote">${th('pend.noteFresh', '指示を読み込んだ・全部外した後＝作り直す時は「全部作り直す」がおすすめ')}</div>`;
  h += '</div><div class="pendBtns">'
     + (on_ ? `<button class="main" data-act="gen" title="${th('pend.genT', '上の「作り直す」と同じ（「変えた所だけ」か「全部」かを聞く）')}">${th('pend.gen', '作り直す')}</button>` : '')
     + (der ? `<button class="${on_ ? '' : 'main'}" data-act="expand" title="${th('pend.expandT', '上の「難易度を展開」と同じ（派生を今の作り方で作り直す）')}">${th('pend.expand', '難易度を展開…')}</button>` : '')
     + `<button data-act="fold" title="${th('pend.foldT', '小さな札にたたむ（まだ入っていない間は消えない）')}">${th('ui.later', 'あとで')}</button></div></div>`;
  box.innerHTML = h;
}
function onClick(e) {
  const a = e.target.closest('[data-act], a[data-i]'); if (!a) return;
  if (a.dataset.i != null) { const s = PD.d.spans[+a.dataset.i]; showRange(timeOf(s[0]) - 2, timeOf(s[1]) + 2); player.seek(timeOf(s[0])); return; }
  const act = a.dataset.act;
  if (act === 'gen') { PD.folded = false; A.generate(); return; }
  if (act === 'expand') { PD.folded = false; if ($('expandBtn')) $('expandBtn').click(); return; }
  PD.folded = act === 'fold'; render();
}
// 確かめ用（#ptest）: サーバーの答えを使わずに、決まった中身で出す（#ptest=fold でたたんだ札・=nofile・=lib＝曲の全体の設定も・
// =make＝作り方が新しくなった＝作り直した後のように指示は無し・=der＝基準と作り方の違う派生だけ・=part＝「ここから」で部分だけ今の作り方に
// した後・=koko＝「ここから」のある曲で作り方が新しくなった・=both＝指示の未反映と基準と作り方の違う派生が重なった）。
// 位置の数字（知らせ・ボタンの列・字の所の下の端と 3D の窓の下の端・字の所が中で送れるか）→ #ptestOut
export function selfTest(kind) {
  clearTimeout(PD.timer); PD.test = true;
  const B = S.D.mus.beats;
  const mk = {...MAKE_TEST(), part: null, marker: null};
  const der = {base: mk.now, base_diff: 'ExpertPlus', diffs: [{diff: 'Expert', text: 'Expert', was: mk.was}, {diff: 'Hard', text: 'Hard', was: mk.was}]};
  const items = ITEMS_TEST(), tough = [t('ui.tough', '振りにくさ')];   // 本物は versions.setting_name
  PD.d = kind === 'nofile' ? {state: 'nofile'}
    : kind === 'make' ? {state: 'some', spans: [], items: [], settings: [], make: mk}
    : kind === 'der' ? {state: 'none', spans: [], items: [], settings: [], make: null, derived: der}
    : kind === 'both' ? {state: 'some', spans: [[B[8], B[12]], [B[14], B[16]], [B[20], B[22]], [B[24], B[26]], [B[28], B[30]]], settings: tough, make: null, derived: der, items}
    : kind === 'part' ? {state: 'some', spans: [], items: [], settings: [], make: Object.assign({}, mk, {part: {kind: 'from', b: B[24]}, marker: B[24]})}
    : kind === 'koko' ? {state: 'some', spans: [], items: [], settings: [], make: Object.assign({}, mk, {marker: B[24]})}
    : {state: 'some', spans: [[B[8], B[12]], [B[20], B[22]]], settings: kind === 'lib' ? tough : [], items};
  PD.folded = kind === 'fold'; PD.busy = false; render();
  const measure = () => {   // 描いた後の位置（ボタンの列の下の端が 3D の窓の中か）。窓の大きさが決まるまで何度か測り直す（最後の値が残る）
    const r = el => { const q = el && el.getBoundingClientRect(); return q ? Math.round(q.bottom) : null; };
    const body = document.querySelector('#pend .pendBody'), wrap = $('pvWrap'), btns = document.querySelector('#pend .pendBtns');
    const o = {kind, ui: getComputedStyle(document.documentElement).getPropertyValue('--u').trim(), win: innerHeight, wrapBottom: r(wrap),
               boxBottom: r(document.querySelector('#pend .pendBox')), btnsBottom: r(btns), bodyScroll: body ? body.scrollHeight > body.clientHeight + 1 : null,
               bodyH: body ? [body.clientHeight, body.scrollHeight] : null};
    o.ok = o.btnsBottom != null && o.wrapBottom != null && o.btnsBottom <= o.wrapBottom && o.btnsBottom <= o.win;
    let pre = $('ptestOut'); if (!pre) { pre = document.createElement('pre'); pre.id = 'ptestOut'; pre.style.display = 'none'; document.body.appendChild(pre); }
    pre.textContent = JSON.stringify(o);
  };
  [500, 2500, 6000, 12000, 20000].forEach(t => setTimeout(measure, t));   // 早いと前の大きさの 3D の窓で測った
}
