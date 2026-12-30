// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 新しい曲の取り込み（app/importer.py）の画面。main.js が init(app) を呼ぶ。
// 上の列の「＋ 曲を取り込む」→ 音源を選ぶ（この PC のファイルの窓か、場所を文字で）→ 曲名・名前・BPM 等とカバー画像を確かめる →
// 取り込む（音を分ける・曲の解析・元のプロジェクト・基本設定を待つ・最初の譜面を段ごとに）→ 終わったら曲の一覧を読み直して開く。
// 「取り込む」を押すと作業は始まり、窓はすぐ基本設定（量と難しさ＝library.js の tunePanel と同じ欄・2026-11-28）になる（docs/アプリ仕様.md 17 節）。
// 決めると POST /api/import/settings {amount, tough} → 待つ段で止まっていればすぐ最初の譜面へ。最初の譜面の段が始まるまでは「設定を変える」で決め直せる。
// 初めの値は毎回 量の目安 自動・振りにくさ 0（覚えない・決め直す時は今の設定）。app/importer.py が作業ファイルの amount・place.tough に入れて、
// 作り直しと同じ引数で最初の譜面を作る。前の型のライブラリ（年・難易度・型の頻度）の欄は除いた（型の範囲は振りにくさの段で決まる）。
// 取り込みの途中で窓を閉じても続く（ボタンに進み具合・設定を待っている時は目立つ形）。画面を開き直した時は動いている取り込みを
// /api/jobs から拾い、決めていなければ基本設定、決めていれば進み具合を出し直す。
import {$, api, ask, askJob, S} from './store.js';
import {tunePanel, libraryInfo, BTN, amountShort, toughName} from './library.js';
import {sepSpeed} from './setup.js';
import {picker} from './tempo.js';
import {t, tf, th} from './i18n.js';

// 段の名前はサーバー（app/importer.py の step_name）と同じキーの同じ字（今の言語）＝/api/job の steps・bg・記録の「== 段の名前」と見分ける
const STEP = {copy: t('srv.import.step.copy', '音源を手元に写す'), sep: t('srv.import.step.sep', '音を分ける'), ana: t('srv.import.step.ana', '曲の解析'),
              proj: t('srv.import.step.proj', '元のプロジェクトを作る'), wait: t('srv.import.step.wait', '基本設定を待つ'),
              first: t('srv.import.step.first', '最初の譜面を作る')};
const WAIT = STEP.wait;   // 段の名前（app/importer.py の WAIT_LABEL＝step_name('wait') と同じ）
const STEPS = [STEP.sep, STEP.ana, STEP.proj, WAIT, STEP.first];
let A = null;            // main.js から渡された口（loadSongs・openSong・status・showReport・reportHTML・esc）
let P = null;            // 読んだ音源（/api/import/probe の答え）
let X = null;            // 今の名前の同じ名前の物（conflicts）
let CP = null;           // カバー画像の選び方（coverPicker・選んだ画像は CP.get()＝null はなし）
let job = null;         // 動いている（見ている）取り込み {id, song}（fake＝#iwtest の作り物）
let J = null;            // 最後に聞いた取り込みの様子（/api/job の答え。settings＝届いた基本設定・settings_locked＝もう変えられない）
let LIB = null, LIB_FOR = null;   // 基本設定の窓の欄（library.js の tunePanel）と、欄を読んだ取り込みの id
let FAKE = null;         // #iwtest の作り物の取り込みの様子
let timer = 0, nameTimer = 0;
let TURN = 0;            // 見張り（poll）の番号＝後から始めた方だけが続ける（二重に走らせない）
let LOST = false;        // 様子が分からなくなって見張りをやめた（次に窓を開く時に、動いている取り込みを探し直す）
let SPEED = 'std';       // 音の分け方（'std'＝標準・'fast'＝速い）。選べるのは CPU 版の部品の人だけ（X.split＝サーバーの split_info・ほかの人は null）
const escA = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const mmss = s => s == null ? '?' : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
// 基本設定の段の様子: 段がある・まだ決め直せる（最初の譜面の段より前）・まだ決めていない・待つ段で止まっている
const hasWait = j => !!j && (j.steps || []).includes(WAIT);
const canSet = j => hasWait(j) && j.state === 'running' && !j.settings_locked && j.step <= j.steps.indexOf(WAIT);
const needSet = j => canSet(j) && !j.settings;
const atWait = j => !!j && j.state === 'running' && (j.steps || [])[j.step] === WAIT;
const setShort = s => s ? (s.short || '') : '';
// テンポが揺れている曲（app/importer.py の tempo_drift_note・2026-12-07）: j.tempo_drift＝揺れの幅（％）。取り込みは止めずに、基本設定・進み具合の窓と
// 終わりの報告に目立つ形で出す（字は記録の行と同じキー・同じ字）
const driftText = pct => '⚠ ' + th('srv.import.tempoDrift', 'テンポが揺れている曲です（区間ごとのテンポの幅 {pct}%・ライブ録音やテンポの変わる曲の疑い）。1 つの BPM で作るので、途中からノーツが音と合わなくなることがあります。',
  {pct: Number(pct).toFixed(1)});
function driftView(id, j) { const el = $(id), p = j && j.tempo_drift; el.hidden = !p; el.innerHTML = p ? driftText(p) : ''; }
// 揺れに合わせた拍が作れた曲（app/importer.py の look_tempo・2026-12-28）: j.tempo＝見つかった物・j.tempo_ask＝選ぶのを待っている。窓の一番上に
// 聞き比べて選ぶ欄（tempo.js の picker）を出す。選ぶまで元のプロジェクトを作らずに待つ（音を分ける・解析・基本設定は進む）
const TP = {id: null, pick: null, sent: false};
function tempoView(j) {
  const el = $('impTempo'), on = !!(j && j.state === 'running' && j.tempo_ask);
  if (!on) { if (TP.pick) TP.pick.stop(); TP.pick = null; TP.id = null; TP.sent = false; el.hidden = true; el.innerHTML = ''; return; }
  if (TP.id === job.id) return;   // もう出している（聞いている途中で描き直さない）
  TP.id = job.id; TP.sent = false; el.hidden = false;
  el.innerHTML = `<b class="impTempoHead">⚠ ${th('imp.tp.head', '途中でテンポが変わる曲です。どちらで作りますか？')}</b><div id="impTpPick"></div>
    <div class="impFoot"><span class="sub" id="impTpMsg">${th('imp.tp.later', '後からでも、上の「BPM」のボタンで替えられます')}</span><button id="impTpOk" class="main"></button></div>`;
  const name = k => { $('impTpOk').textContent = k === 'warp' ? t('imp.tp.warp', '揺れに合わせて作る') : t('imp.tp.flat', '一定のテンポで作る'); };
  try { TP.pick = picker($('impTpPick'), j.tempo, {sel: 'warp', onChange: name}); name('warp'); }
  catch (e) { TP.id = null; throw e; }   // 出せなかった時は次の回にもう一度
  $('impTpOk').onclick = async () => {
    if (TP.sent) return;
    TP.sent = true; $('impTpOk').disabled = true; const to = TP.pick.get(); TP.pick.stop();
    try { if (!job.fake) await api('POST', '/api/import/tempo', {id: job.id, to}); else { FAKE.tempo_ask = false; document.title = 'iwtest tempo=' + to; } }
    catch (e) { TP.id = null; await poll(); if ($('impTpMsg')) msg('impTpMsg', e.message, true); return; }   // 選び直せるように欄を出し直してから知らせる
    poll();
  };
  if ($('impDlg').style.display === 'flex') el.scrollIntoView({block: 'nearest'});
}

function build() {
  const d = document.createElement('div');
  d.id = 'impDlg'; d.className = 'modal imp';
  d.innerHTML = `<div class="dlg">
  <div class="dlgHead"><b>${th('imp.title', '曲を取り込む')}</b><span class="sub" id="impHeadSub"></span><button id="impClose">${th('ui.close', '閉じる')}</button></div>
  <div class="dlgBody">
    <section id="impTempo" class="impTempo" hidden></section>
    <section id="impPick">
      <div class="impRow"><input id="impPath" spellcheck="false" placeholder="${th('imp.pathPh', '音源のファイルの場所（flac・wav・mp3・ogg・opus・aiff・m4a・aac・wma）')}">
        <button id="impBrowse" title="${th('imp.browseT', 'この PC のファイルの窓で選ぶ')}">${th('imp.browse', '選ぶ…')}</button><button id="impRead" title="${th('imp.readT', '書いた場所の音源を読む')}">${th('imp.read', '読む')}</button></div>
      <div class="sub">${th('imp.pickHelp', '「選ぶ…」でファイルの窓が開く（後ろに隠れたらタスクバーを見る）。場所を貼り付けて「読む」でもよい（エクスプローラーの「パスのコピー」）。 m4a・aac・wma を読むには ffmpeg が要る（無ければ flac・wav・mp3 などに変えてから）。')}</div>
      <div id="impPickMsg" class="impMsg"></div>
    </section>
    <section id="impConfirm" hidden>
      <div id="impInfo" class="impInfo"></div>
      <div class="impGrid">
        <label for="impName">${th('imp.name', '名前')}</label><div><input id="impName" spellcheck="false"><div class="sub" id="impNameNote">${th('imp.nameNote', 'ファイル名と分けた音のフォルダ名（out/名前.nlmf・cache/名前/）')}</div></div>
        <label for="impTitle">${th('imp.songTitle', '曲名')}</label><input id="impTitle">
        <label for="impArtist">${th('imp.artist', 'アーティスト')}</label><input id="impArtist">
        <label for="impBpm">BPM</label><div class="impNums"><input id="impBpm" inputmode="decimal" placeholder="${th('ui.auto', '自動')}">
          <label for="impLead">${th('imp.lead', '無音追加')}</label><input id="impLead" inputmode="numeric" placeholder="${th('ui.auto', '自動')}"> ms
          <span class="sub">${th('imp.numNote', '空なら曲の解析の推定（後から NLM で直せる）')}</span></div>
        <label id="impSpeedL" hidden>${th('imp.speed', '音の分け方')}</label><div id="impSpeed" hidden>
          <div class="tpCards" role="group" aria-labelledby="impSpeedL"><button type="button" class="tpCard" data-k="std"><b>${th('imp.speed.std', '標準')}</b><span>${th('imp.speed.stdSub', '4 分の曲で約 5 分')}</span></button>
            <button type="button" class="tpCard" data-k="fast"><b>${th('imp.speed.fast', '速い')}</b><span>${th('imp.speed.fastSub', '4 分の曲で約 1 分')}</span></button></div>
          <div class="sub">${th('imp.speed.note', '「速い」は約 4 倍速く分けます。音の分け方が少し粗くなり、譜面の強弱が少し変わることがあります。時間は目安で、古い PC ではもっとかかります。')} <span id="impSpeedDl"></span></div></div>
        <label>${th('imp.cover', 'カバー画像')}</label><div><div id="impCovers" class="impCovers"></div></div>
      </div>
      <div id="impExists"></div>
      <div class="sub">${th('imp.startNote', '「取り込む」を押すとすぐ作業を始め、窓は基本設定（最初の譜面の量と難しさ）になる。音を分ける・曲の解析の間に決める。')}</div>
      <div class="impFoot"><span class="sub" id="impEta"></span><button id="impBack">${th('imp.back', '音源を選び直す')}</button><button id="impStart" class="main">${th('imp.start', '取り込む')}</button></div>
    </section>
    <section id="impSet" hidden>
      <div id="impMini" class="impMini"></div>
      <div id="impSetDrift" class="impWarn bad" hidden></div>
      <div class="impSetHead"><b>${th('imp.setHead', '基本設定: {btn}', {btn: BTN})}</b><span class="sub">${th('imp.setHeadSub', '最初の譜面の振りにくさと量の目安（後で上の「{btn}」の窓で変えられる・譜面の★はほぼノーツの量で決まる）', {btn: BTN})}</span></div>
      <div id="impLib"></div>
      <div class="impFoot"><span class="sub" id="impSetMsg"></span>
        <button id="impSetDefault" title="${th('lib.defaultT', '新しく取り込む曲の既定（量の目安 自動・振りにくさ 0）')}">${th('lib.default', '新しい曲の既定に戻す')}</button>
        <button id="impSetCancel">${th('imp.cancelImport', '取り込みをやめる')}</button><button id="impSetOk" class="main">${th('imp.setOk', 'この設定で作る')}</button></div>
    </section>
    <section id="impRun" hidden>
      <div id="impRunHead" class="impRunHead"></div>
      <div id="impRunDrift" class="impWarn bad" hidden></div>
      <ol id="impSteps" class="impSteps"></ol>
      <div id="impLast" class="impLast"></div>
      <div id="impRunSet" class="impRunSet" hidden><span id="impRunSetText"></span><button id="impChange" hidden>${th('imp.change', '設定を変える')}</button></div>
      <pre id="impLog" class="impLog" hidden></pre>
      <div class="impFoot"><span class="sub" id="impRunNote">${th('imp.runNote', '窓を閉じても取り込みは続く（上のボタンに進み具合）')}</span>
        <button id="impLogBtn">${th('imp.logShow', '記録を見る')}</button><button id="impCancel">${th('ui.cancel', 'やめる')}</button><button id="impRetry" hidden>${th('imp.retry', '設定に戻る')}</button>
        <button id="impOpen" class="main" hidden>${th('imp.open', '開く')}</button></div>
    </section>
  </div></div>`;
  document.body.appendChild(d);
  CP = coverPicker($('impCovers'), {prefix: 'impCov', say: (m, bad) => A.status(m, bad)});
  d.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Escape') close(); if (e.key === 'Enter' && e.target.id === 'impPath') read(); });
  d.addEventListener('mousedown', e => { if (e.target === d) d.dataset.down = '1'; });
  d.addEventListener('click', e => { if (e.target === d && d.dataset.down === '1') close(); d.dataset.down = ''; });
  $('impClose').onclick = close;
  $('impBrowse').onclick = browse;
  $('impRead').onclick = () => read();
  $('impBack').onclick = () => show('pick');
  $('impStart').onclick = start;
  $('impName').oninput = () => { clearTimeout(nameTimer); nameTimer = setTimeout(checkName, 300); };
  $('impBpm').oninput = $('impLead').oninput = eta;
  $('impSpeed').querySelectorAll('.tpCard').forEach(b => { b.onclick = () => { SPEED = b.dataset.k; eta(); }; });
  $('impLogBtn').onclick = () => { const l = $('impLog'); l.hidden = !l.hidden; $('impLogBtn').textContent = l.hidden ? t('imp.logShow', '記録を見る') : t('imp.logHide', '記録を隠す'); if (!l.hidden) l.scrollTop = l.scrollHeight; };
  $('impCancel').onclick = cancel;
  $('impRetry').onclick = retry;
  $('impOpen').onclick = () => { if (job) finish(job.song); };
  $('impSetOk').onclick = decideSettings;
  $('impSetDefault').onclick = () => { if (LIB) LIB.set({amount: null, tough: 0}); };
  $('impSetCancel').onclick = cancel;
  $('impChange').onclick = () => openSettings(true);
}

function show(which) {
  $('impDlg').style.display = 'flex';
  ['pick', 'confirm', 'set', 'run'].forEach(k => { $('imp' + k[0].toUpperCase() + k.slice(1)).hidden = k !== which; });
  $('impDlg').classList.toggle('wide', which === 'set');
  $('impHeadSub').textContent = which === 'run' ? '' : which === 'set' ? t('imp.sub.set', '最初の譜面の基本設定を決めて「この設定で作る」（その間も音を分ける・解析は進む）')
    : which === 'confirm' ? t('imp.sub.confirm', '中身を確かめて「取り込む」') : t('imp.sub.pick', '音源を選ぶ');
  if (which === 'pick') setTimeout(() => $('impPath').focus(), 0);
}
function close() { $('impDlg').style.display = 'none'; }
function retry() {   // 失敗した・やめた後: 設定に戻る（済んだ段の結果ができているかもしれないので、同じ名前の物を調べ直す）
  job = null; J = null;
  show(P ? 'confirm' : 'pick');
  if (P) checkName();
}
function open() {
  if (job && job.ended) { retry(); return; }
  if (job) { try { if (needSet(J)) openSettings(); else { show('run'); runView(J); } } finally { poll(); } return; }
  show(P ? 'confirm' : 'pick');
  if (LOST) adopt().catch(() => {});
}
// サーバーで動いている取り込みがあれば見張る（画面を開き直した時・様子が分からなくなった後に窓を開いた時）
async function adopt() {
  const j = (await ask('/api/jobs', {ok: Array.isArray})).find(q => q.kind === 'import');
  LOST = false;
  if (!j || job) return;
  job = {id: j.id, song: j.song}; J = j; badge(j);
  if (needSet(j)) openSettings(true); else show('run');
  poll();
}
function msg(id, text, bad) { const m = $(id); m.textContent = text || ''; m.classList.toggle('bad', !!bad); }

// ---- 音源を選ぶ ----
async function browse() {
  msg('impPickMsg', t('imp.picking', 'ファイルの窓を開いている…（選ぶか閉じるまで待つ）'));
  $('impBrowse').disabled = true;
  try {
    const r = await api('POST', '/api/import/pick', {kind: 'audio'});
    if (!r.path) { msg('impPickMsg', ''); return; }
    $('impPath').value = r.path;
    await read();
  } catch (e) { msg('impPickMsg', e.message, true); }
  finally { $('impBrowse').disabled = false; }
}
async function read(path) {
  const p = (path ?? $('impPath').value).trim();
  if (!p) { msg('impPickMsg', t('imp.noPath', '音源の場所を書くか「選ぶ…」'), true); return; }
  msg('impPickMsg', t('imp.reading', '音源を読んでいる…'));
  try {
    P = await api('POST', '/api/import/probe', {path: p});
    $('impPath').value = P.path;
    msg('impPickMsg', '');
    fill();
    show('confirm');
  } catch (e) { P = null; msg('impPickMsg', e.message, true); }
}

// ---- 確かめる ----
function fill() {
  $('impInfo').innerHTML = `<b data-i18n-skip>${escA(P.file)}</b><span>${th('imp.length', '長さ {len}', {len: mmss(P.seconds)})}</span><span>${escA(P.format.toUpperCase())}${P.sr ? t('ui.sep', '・') + (P.sr / 1000) + 'kHz' : ''}${P.channels ? t('ui.sep', '・') + P.channels + 'ch' : ''}</span>`
    + (P.tagged ? `<span class="sub">${th('imp.tagged', '曲名・アーティストは音源のタグから')}</span>` : `<span class="sub">${th('imp.untagged', 'タグが無いので曲名はファイル名から')}</span>`)
    + (P.ffmpeg ? `<span class="sub">${th('imp.ffmpeg', 'この形式は ffmpeg で読む')}</span>` : '');
  $('impName').value = P.name; $('impTitle').value = P.title; $('impArtist').value = P.artist || '';
  $('impBpm').value = ''; $('impLead').value = '';
  CP.set(P.covers || [], (P.covers || [])[0] || null);
  X = P.exists; SPEED = X.split ? X.split.speed : 'std';   // 前の取り込みで選んだ方から
  exists();
}
// ---- カバー画像の選び方（取り込みの窓と、Beat Saber に書き出す窓＝bsexport.js で使い回す・2026-11-09 利用者「書き出す窓から変えられるように」） ----
// 候補の画像の札（選んでいる物に枠）・「なし」・「別の画像…」（この PC のファイルの窓＝/api/import/pick）・「貼り付け」（クリップボード・Ctrl+V は
// onPasteImage）。札の画像は /api/import/cover?path=（サーバーが見せてよいと覚えた画像だけ＝候補・窓で選んだ物・貼り付けた物）。
// opts: prefix＝「別の画像」「貼り付け」の札の id の頭（`${prefix}More`・`${prefix}Paste`）・none＝「なし」の札を出すか（真偽か関数・既定は出す）・
//   api＝サーバーへの口（確かめの作り物に替えられる）・url(c)・name(c)＝札の画像と名前・pick(c)＝選んだ時（async 可・false＝選び替えない・
//   {covers, sel}＝その並びと選んだ物で出し直す＝サーバーが写した先の場所に替わる時・ほか＝c を選ぶ）・say(文, bad)＝知らせ・
//   locked()＝真なら押せない。→ {set(候補, 選んだ物), get, list, paste(blob), render}
const coverName = c => { const n = String(c).split(/[\\/]/).pop(); return n.startsWith('貼り付け-') ? t('imp.cov.pasted', '貼り付けた画像') : n; };   // 「貼り付け-」はサーバーが付けるファイル名の頭（訳さない）
export function coverPicker(host, o = {}) {
  const prefix = o.prefix || 'cov', call = o.api || api, say = o.say || (() => {});
  const url = o.url || (c => `/api/import/cover?path=${encodeURIComponent(c)}`), name = o.name || coverName;
  const st = {covers: [], sel: null, busy: false};
  function render() {
    const none = typeof o.none === 'function' ? o.none() : o.none !== false;
    host.innerHTML = st.covers.map(c => `<button class="impCov${c === st.sel ? ' on' : ''}" data-c="${escA(c)}" title="${escA(c)}">
        <img src="${escA(window.anpUrl(url(c)))}" alt=""><span>${escA(name(c))}</span></button>`).join('')
      + (none ? `<button class="impCov none${st.sel ? '' : ' on'}" data-c=""><span>${th('imp.cov.none', 'なし')}</span></button>` : '')
      + `<button class="impCov more" id="${prefix}More" title="${th('imp.cov.moreT', 'ほかの画像を選ぶ（jpg・png）')}"><span>${th('imp.cov.more', '別の画像…')}</span></button>
    <button class="impCov more" id="${prefix}Paste" title="${th('imp.cov.pasteT', 'クリップボードの画像を使う（画面キャプチャ等・Ctrl+V でもよい）。真ん中から正方形に切り出し、1024px 以下の jpg にする')}"><span>${th('imp.cov.paste', '貼り付け')}</span><span>${th('imp.cov.pasteKey', '（Ctrl+V）')}</span></button>`;
    host.querySelectorAll('.impCov[data-c]').forEach(b => { b.onclick = () => choose(b.dataset.c || null); });
    host.querySelector(`#${prefix}More`).onclick = more;
    host.querySelector(`#${prefix}Paste`).onclick = fromClipboard;
    const off = st.busy || !!(o.locked && o.locked());
    host.querySelectorAll('button').forEach(b => { b.disabled = off; });
  }
  async function choose(c, add) {   // add: 'front'＝候補の先頭へ（貼り付け）・'new'＝無ければ先頭に足す（別の画像）
    if (st.busy || (o.locked && o.locked())) return false;
    if (c === st.sel) return true;
    st.busy = true; render();
    try {
      const r = o.pick ? await o.pick(c) : true;
      if (r === false) return false;
      if (r && typeof r === 'object') { st.covers = [...r.covers]; st.sel = r.sel ?? null; return true; }
      if (c && add === 'front') st.covers = [c, ...st.covers.filter(x => x !== c)];
      else if (c && add === 'new' && !st.covers.includes(c)) st.covers.unshift(c);
      st.sel = c;
      return true;
    } catch (e) { say(e.message, true); return false; }
    finally { st.busy = false; render(); }
  }
  async function more() {
    try { const r = await call('POST', '/api/import/pick', {kind: 'image'}); if (r.path) await choose(r.path, 'new'); }
    catch (e) { say(e.message, true); }
  }
  async function paste(blob) {
    try {
      const r = await squareJpeg(blob);
      const {path} = await call('POST', '/api/import/paste', {data: r.data});
      if (!(await choose(path, 'front'))) return null;
      say(r.w !== r.h ? tf('imp.cov.pastedCrop', 'クリップボードの画像をカバーにした（{w}×{h} → 真ん中から正方形に切り出し・{size}px の jpg）', r)
                      : tf('imp.cov.pastedOk', 'クリップボードの画像をカバーにした（{w}×{h}・{size}px の jpg）', r));
      return path;
    } catch (e) { say(tf('imp.cov.pasteFail', '貼り付けた画像を使えなかった: {err}', {err: e.message}), true); return null; }
  }
  async function fromClipboard() {
    try {
      const items = await navigator.clipboard.read();
      for (const it of items) {
        const ty = it.types.find(x => x.startsWith('image/'));
        if (ty) return paste(await it.getType(ty));
      }
      say(t('imp.cov.noClip', 'クリップボードに画像が無い（画面キャプチャ等でコピーしてから）'), true);
    } catch (e) { say(tf('imp.cov.clipFail', 'クリップボードを読めなかった。窓の中で Ctrl+V を押して貼り付ける（{err}）', {err: e.message}), true); }
  }
  return {set(covers, sel) { st.covers = [...covers]; st.sel = sel ?? null; render(); }, get: () => st.sel, list: () => [...st.covers], paste, render};
}
// ---- カバー画像の貼り付け（2026-11-03 利用者「クリップボードに上がっている画像をそのまま取り込む・画面キャプチャから」） ----
// 取り込みの窓の確かめの段で Ctrl+V（画像が入っている時だけ受ける＝文字の貼り付けはそのまま）か「貼り付け」のボタン。
// Beat Saber のカバーは正方形で出るので真ん中から正方形に切り出し、1 辺 1024px 以下の jpg にして送る（/api/import/paste・
// サーバーは一時的な場所に書き、候補に足す）。確かめは #pastetest（作り物の画像を貼る）
const COVER_MAX = 1024;
export async function squareJpeg(blob) {
  const bmp = await createImageBitmap(blob);
  const s = Math.min(bmp.width, bmp.height), size = Math.min(COVER_MAX, s);
  const cv = document.createElement('canvas'); cv.width = cv.height = size;
  const g = cv.getContext('2d'); g.fillStyle = '#000'; g.fillRect(0, 0, size, size);
  g.drawImage(bmp, (bmp.width - s) / 2, (bmp.height - s) / 2, s, s, 0, 0, size, size);
  return {data: cv.toDataURL('image/jpeg', 0.92), w: bmp.width, h: bmp.height, size};
}
// Ctrl+V の画像を受ける（active() が真の時だけ・画像が無い＝文字の貼り付け（名前・曲名の欄）はそのまま）
export function onPasteImage(active, fn) {
  document.addEventListener('paste', e => {
    if (!active()) return;
    const it = [...(e.clipboardData ? e.clipboardData.items : [])].find(x => x.kind === 'file' && x.type.startsWith('image/'));
    if (!it) return;
    e.preventDefault();
    fn(it.getAsFile());
  });
}
const usePasted = blob => P ? CP.paste(blob) : null;
const confirming = () => $('impDlg') && $('impDlg').style.display === 'flex' && $('impConfirm') && !$('impConfirm').hidden;
onPasteImage(confirming, usePasted);
// 確かめ用の作り物の横長の画像（1600×900・真ん中に白い正方形）。bsexport.js の確かめも使う
export async function testImage() {
  const cv = document.createElement('canvas'); cv.width = 1600; cv.height = 900;
  const g = cv.getContext('2d'); g.fillStyle = '#c33'; g.fillRect(0, 0, 1600, 900); g.fillStyle = '#fff'; g.fillRect(350, 0, 900, 900);
  return new Promise(r => cv.toBlob(r, 'image/png'));
}
// 確かめ用（#pastetest）: 作り物の横長の画像を貼ったことにする → 候補の先頭が貼り付けた画像で選ばれているか
export async function pasteTest() {
  P = P || {covers: [], name: 'x'};
  const path = await usePasted(await testImage());
  return {path, selected: CP.get() === path, first: CP.list()[0] === path};
}

async function checkName() {
  const n = $('impName').value.trim();
  if (!n) { $('impNameNote').textContent = t('imp.nameEmpty', '名前が空'); $('impStart').disabled = true; return; }
  try { X = await api('POST', '/api/import/check', {name: n}); exists(); } catch (e) { $('impNameNote').textContent = e.message; }
}
function exists() {
  const n = $('impName').value.trim();
  $('impNameNote').innerHTML = X.name !== n ? th('imp.nameUse', 'ファイル名には {b}{name}{/b} を使う（使えない文字・「.」は _ に）', {name: X.name})
    : th('imp.nameNote', 'ファイル名と分けた音のフォルダ名（out/名前.nlmf・cache/名前/）');
  const box = [];
  if (X.blocked) {
    const listed = S.songs.some(s => s.song === X.name);
    box.push(`<div class="impWarn bad">${th('imp.blocked', '「{name}」はもう取り込んである（{files}）。上書きしないので、名前を変えるか一覧から開く。', {name: X.name, files: X.results.join(t('ui.sep', '・'))})}
      ${listed ? `<button id="impOpenOld">${th('imp.openOld', '「{name}」を開く', {name: X.name})}</button>` : ''}</div>`);
  }
  if (X.project) {
    const pj = X.project, other = pj.song && P && pj.song.replace(/\.[^.]*$/, '') !== P.file.replace(/\.[^.]*$/, '');
    const pv = {file: pj.file, bpm: pj.bpm ?? '?', lead: pj.lead ?? '?', markers: pj.markers, song: pj.song};
    box.push(`<div class="impWarn">${pj.song ? th('imp.projSong', '元のプロジェクト {b}{file}{/b} がもうある（BPM {bpm}・無音追加 {lead} ms・マーカー {markers}・音源 {song}）→ 使い回す。', pv)
                                               : th('imp.proj', '元のプロジェクト {b}{file}{/b} がもうある（BPM {bpm}・無音追加 {lead} ms・マーカー {markers}）→ 使い回す。', pv)}
      ${other ? `<br><b>${th('imp.otherSong', '音源の名前が違う＝別の曲かも（名前を変える）')}</b>` : ''}
      <label class="impChk"><input type="checkbox" id="impRemake"> ${th('imp.remake', '作り直す（曲の解析からやり直す・前の物は out/old/ に控え）')}</label></div>`);
  }
  if (X.stems) {
    const st = X.stems, diff = P && st.seconds && Math.abs(st.seconds - P.seconds) > 0.5;
    box.push(`<div class="impWarn">${th('imp.stems', '分けた音がもうある（元の音源 {src}・{len}）→ 使い回す。', {src: st.source, len: mmss(st.seconds)})}${st.model === 'htdemucs' ? `<br>${th('imp.stemsFast', '「速い」で分けた音です。「標準」で分け直すには、名前を変えて取り込みます。')}` : ''}${diff ? `<br><b>${th('imp.otherLen', '長さが違う＝別の曲かも（名前を変える）')}</b>` : ''}</div>`);
  }
  $('impExists').innerHTML = box.join('');
  if ($('impOpenOld')) $('impOpenOld').onclick = () => { close(); A.openSong(X.name); };
  if ($('impRemake')) $('impRemake').onchange = eta;
  eta();
}
function eta() {
  const remake = !!($('impRemake') && $('impRemake').checked), mk = !X.project || remake;
  $('impBpm').disabled = $('impLead').disabled = !mk;
  if (!mk) { $('impBpm').value = ''; $('impLead').value = ''; }
  // 音を分ける段は部品の速さで（準備の窓の GPU 版・CPU 版の説明と同じ＝4 分の曲で約 1 分・約 5 分）。曲の解析は音を分けるのと同時に進む
  // （app/importer.py の _side_start。分けた音がもうある時は曲の解析だけの段）。最初の譜面は 30 秒ほど（段の説明 HINT と同じ）
  const pick = !!X.split && !X.stems, fast = pick && SPEED === 'fast';   // 音の分け方を選ぶ欄: CPU 版の部品の人だけ・分けた音がもうある時は使い回すので出さない
  $('impSpeed').hidden = $('impSpeedL').hidden = !pick;
  $('impSpeed').querySelectorAll('.tpCard').forEach(b => { b.classList.toggle('on', b.dataset.k === SPEED); b.setAttribute('aria-pressed', b.dataset.k === SPEED); });
  $('impSpeedDl').textContent = fast && !X.split.ready ? tf('imp.speed.dl', '「取り込む」を押すと、「速い」のモデル（約 {mb}MB）を初めに 1 回だけダウンロードします。', {mb: Math.round(X.split.bytes / 1e6)}) : '';
  const parts = [], sp = sepSpeed(), note = [], sep = t('ui.sep', '・');
  if (!sp) note.push(t('imp.eta.both', 'GPU 版 1 分・CPU 版 5 分'));   // 部品の種類が分からない（開発の PC 等）
  if (mk) note.push(t('imp.eta.anaToo', '曲の解析も同時に'));
  if (!X.stems) parts.push(tf('imp.eta.sep', '音を分ける {time}{note}', {time: sp === 'gpu' || fast ? t('imp.eta.1min', '1 分') : sp === 'cpu' ? t('imp.eta.5min', '5 分') : t('imp.eta.1to5', '1〜5 分'),
                                                                         note: note.length ? tf('imp.eta.note', '（{list}）', {list: note.join(sep)}) : ''}));
  else if (mk) parts.push(t('imp.eta.ana', '曲の解析 30 秒〜1 分'));
  parts.push(t('imp.eta.first', '最初の譜面 30 秒'));
  // もう取り込んである名前の時は、押せない訳をボタンの横にも出す（低い窓では、上の赤い箱が送らないと見えない）
  $('impEta').textContent = X.blocked ? tf('imp.blocked', '「{name}」はもう取り込んである（{files}）。上書きしないので、名前を変えるか一覧から開く。', {name: X.name, files: X.results.join(t('ui.sep', '・'))})
    : tf('imp.eta', 'かかる時間の目安（4 分の曲）: {list}ほど', {list: parts.join(sep)});
  $('impEta').classList.toggle('bad', !!X.blocked);
  $('impStart').disabled = !!X.blocked || !$('impName').value.trim();
}

// ---- 取り込む ----
async function start() {
  if ($('impStart').disabled) return;
  $('impStart').disabled = true;
  const body = {path: P.path, name: $('impName').value.trim(), title: $('impTitle').value.trim(), artist: $('impArtist').value.trim(),
                bpm: $('impBpm').value.trim(), lead: $('impLead').value.trim(), cover: CP.get(), remake: !!($('impRemake') && $('impRemake').checked)};
  if (X.split && !X.stems) body.speed = SPEED;
  try {
    const r = await api('POST', '/api/import/start', body);
    job = {id: r.id, song: r.song};
    J = {id: r.id, kind: 'import', song: r.song, state: 'running', steps: STEPS, step: 0, fast: body.speed === 'fast', started: Date.now() / 1000, log: ''};   // 最初の答えまでの仮
    badge(J); openSettings(true); poll();
  } catch (e) { A.status(e.message, true); $('impNameNote').textContent = e.message; $('impNameNote').classList.add('bad'); setTimeout(() => $('impNameNote').classList.remove('bad'), 4000); eta(); }
}

// ---- 基本設定（量と難しさ） ----
async function openSettings(reload) {   // reload＝欄を今の設定（無ければ初めの値＝量 自動・振りにくさ 0）で出し直す。無い時は前に開いた時の選びかけのまま
  show('set');
  miniView(J);
  msg('impSetMsg', '');
  $('impSetOk').textContent = J && J.settings ? t('imp.setChange', 'この設定に変える') : t('imp.setOk', 'この設定で作る');
  if (LIB && LIB_FOR === job.id && !reload) return;
  $('impSetOk').disabled = true;
  if (!LIB) LIB = tunePanel($('impLib'), {prefix: 'imp'});   // 今の譜面は無い＝量の比べは出さない
  try { LIB.info = await libraryInfo(); }
  catch (e) { msg('impSetMsg', tf('lib.readFail', '「{btn}」を読めなかった: {err}', {btn: BTN, err: e.message}), true); LIB_FOR = null; return; }
  LIB.load(LIB.info, J && J.settings ? {amount: J.settings.amount || null, tough: J.settings.tough || 0} : {amount: null, tough: 0});
  LIB_FOR = job.id;
  $('impSetOk').disabled = false;
  if (job.fake) document.title = 'iwtest init=' + JSON.stringify(LIB.get());
}
async function decideSettings() {
  if (!job || !LIB || LIB_FOR !== job.id || $('impSetOk').disabled) return;
  if (!LIB.valid()) { LIB.focusBad(); return; }
  const {amount, tough} = LIB.get(), again = !!(J && J.settings);
  $('impSetOk').disabled = true;
  try {
    let st;
    if (job.fake) {   // 作り物の答え（#iwtest）: 本物（app/importer._settings_text）と同じキー・同じ形の字
      st = {amount, tough, short: tf('srv.import.set.short', '量の目安 {amount}・振りにくさ {tough}（{name}）',
        {amount: amountShort(amount), tough: tough ? (tough > 0 ? '+' : '') + tough : '0', name: toughName(tough)})};
      FAKE.settings = st;
    }
    else st = (await api('POST', '/api/import/settings', {id: job.id, amount, tough})).settings;
    J.settings = st;
    badge(J); show('run'); runView(J);
    const v = {s: setShort(st)};
    A.status(again ? (atWait(J) ? tf('imp.set.changedNow', '基本設定: {s}に変えた。最初の譜面を作り始める', v) : tf('imp.set.changedLater', '基本設定: {s}に変えた。曲の解析が終わり次第、最初の譜面を作る', v))
             : (atWait(J) ? tf('imp.set.now', '基本設定: {s}。最初の譜面を作り始める', v) : tf('imp.set.later', '基本設定: {s}。曲の解析が終わり次第、最初の譜面を作る', v)));
    if (job.fake) document.title = `iwtest decided=${JSON.stringify({amount, tough})} run=${!$('impRun').hidden} badge=${$('importBtn').textContent}`;
    else poll();
  } catch (e) { msg('impSetMsg', e.message, true); poll(); }
  finally { $('impSetOk').disabled = false; }
}

// 段ごとの説明（その段がまだ何も書いていない時に出す）
const HINT = {[STEP.copy]: () => t('imp.hint.copy', 'NAS 等の上の音源は NLM が開いただけでは読めないので、分けた音のフォルダ（source）へ写している'),
              [STEP.sep]: () => tf('imp.hint.sep', '歌・ドラム・ベース・その他の音に分けている（{time}・曲の解析も同時に進める）',
                                    {time: J && J.fast ? t('imp.hint.fast', '「速い」で 1 分ほど') : sepSpeed() === 'gpu' ? t('imp.hint.gpu', 'GPU 版で 1 分ほど') : sepSpeed() === 'cpu' ? t('imp.hint.cpu', 'CPU 版で 5 分ほど') : t('imp.hint.both', 'GPU 版で 1 分・CPU 版で 5 分ほど')}),
              [STEP.ana]: () => t('imp.hint.ana', 'テンポの推定と構成の解析（30〜60 秒・音を分けるのと同時に進めている）'),
              [WAIT]: () => t('imp.hint.wait', '基本設定（量と難しさ）を待っている'), [STEP.first]: () => t('imp.hint.first', '曲の流れの表と打点から最初の譜面を作っている（30 秒ほど）')};
// 今の段（記録の最後の「== 段の名前」より後ろ）の最後の行。音を分ける段は tools/separate.py の Progress が全体の割合と残りを 1 行で書き直す
// （「音を分ける 38%・残り約 0:35（8 回の計算のうち 3 回済み・4 回目 60%）」・前は Demucs の棒（tqdm）を読み替えていて、計算の回ごとに
// 100% と残り 0 をくり返した・2026-11-11 利用者）
function lastLine(log) {
  const segs = (log || '').split(/(?:^|\n)== ([^\n]*)\n?/);   // [前, 名前1, 中身1, 名前2, 中身2…]
  const label = segs.length > 1 ? segs[segs.length - 2] : '', body = segs[segs.length - 1];
  const ls = body.split(/[\r\n]+/).map(s => s.trim()).filter(s => s && !s.startsWith('$ '));
  const h = HINT[label];   // 関数＝今の様子で字を決める（音を分ける段は部品の速さ）
  return ls.length ? ls[ls.length - 1] : ((typeof h === 'function' ? h() : h) || '');
}
// 裏で同時に動いている段（j.bg＝段の名前 → running・done・error・stopped・app/importer.py の _side_start）: まだその段に入っていなくても印を付ける
const BG_MARK = {running: 'now', done: 'done', error: 'bad'};
function stepsHTML(j) {   // 段の並び（済んだ ✓・今 ●・待っている ●（橙）・失敗 ×・まだ ・）
  const steps = j ? j.steps : STEPS, st = j ? j.state : 'running', at = j ? j.step : 0;
  return steps.map((s, i) => {
    const bg = j && j.bg && j.bg[s], later = (bg === 'running' && st !== 'running') ? 'todo' : (BG_MARK[bg] || 'todo');
    const k = st === 'done' || i < at ? 'done' : i === at ? (st !== 'running' ? 'bad' : s === WAIT && !j.settings ? 'wait' : 'now') : later;
    return `<li class="${k}"><span class="mk">${k === 'done' ? '✓' : k === 'now' || k === 'wait' ? '●' : k === 'bad' ? '×' : '・'}</span>${escA(s)}</li>`;
  }).join('');
}
function miniView(j) {   // 基本設定の窓の上の、段の進み具合（小さく）
  const el = j ? Math.round(j.took ?? (Date.now() / 1000 - j.started)) : 0;
  const note = atWait(j) && !j.settings ? `<span class="impMiniWait">${th('imp.mini.wait', '解析まで済んだ。基本設定を待っている（決めるとすぐ最初の譜面を作る）')}</span>`
    : `<span class="sub impMiniLast">${escA(lastLine(j && j.log).slice(0, 120))}</span>`;
  $('impMini').innerHTML = `<div class="impMiniHead"><span>${th('imp.run.running', '{b}{song}{/b} を取り込んでいる', {song: job ? job.song : ''})}</span><span class="sub">${mmss(el)}</span>${note}</div>
    <ol class="impSteps mini">${stepsHTML(j)}</ol>`;
  driftView('impSetDrift', j); tempoView(j);
}
function runView(j) {
  const st = j ? j.state : 'running';
  const el = j ? Math.round(j.took ?? (Date.now() / 1000 - j.started)) : 0;
  const sv = {song: job ? job.song : ''};
  $('impRunHead').innerHTML = '<span>' + (st === 'running' ? th('imp.run.running', '{b}{song}{/b} を取り込んでいる', sv) : st === 'done' ? th('imp.run.done', '{b}{song}{/b} を取り込んでできた', sv)
    : j && j.cancel ? th('imp.run.cancelled', '{b}{song}{/b} を取り込んでいたが、やめた', sv) : th('imp.run.failed', '{b}{song}{/b} を取り込んでいたが、失敗した', sv))
    + `</span><span class="sub">${mmss(el)}</span>`;
  driftView('impRunDrift', j);
  $('impSteps').innerHTML = stepsHTML(j);
  const last = j ? lastLine(j.log) : '';
  $('impLast').textContent = st === 'done' ? '' : last.slice(0, 160);
  $('impLast').classList.toggle('bad', st === 'error');
  const sw = !j || hasWait(j);   // 基本設定の段がある取り込み
  $('impRunSet').hidden = !sw;
  $('impRunSetText').innerHTML = j && j.settings ? th('imp.runSet', '基本設定: {b}{s}{/b}', {s: setShort(j.settings)}) + (canSet(j) ? `<span class="sub">${th('imp.runSetCan', '（最初の譜面の段までは変えられる）')}</span>` : '')
    : th('imp.runSetNone', '基本設定: まだ決めていない');
  $('impChange').hidden = !canSet(j);
  $('impLog').textContent = j ? j.log : '';
  if (st === 'error' && $('impLog').hidden) $('impLogBtn').click();
  if (!$('impLog').hidden) $('impLog').scrollTop = $('impLog').scrollHeight;
  $('impCancel').hidden = st !== 'running';
  $('impRetry').hidden = st !== 'error';
  $('impOpen').hidden = st !== 'done';
  $('impRunNote').textContent = st === 'running' ? t('imp.runNote', '窓を閉じても取り込みは続く（上のボタンに進み具合）') : st === 'done' ? t('imp.listed', '曲の一覧に入れた') : '';
  tempoView(j);
}
function badge(j) {   // 上のボタン: 取り込み中は進み具合・まだ決めていなければ「基本設定がまだ」・待つ段で止まっていれば目立つ形（赤く点滅）
  const b = $('importBtn');
  const run = !!j && j.state === 'running', wait = run && needSet(j), ask = run && !!j.tempo_ask, stop = ask || (wait && atWait(j));
  b.classList.toggle('impBusy', run && !stop);
  b.classList.toggle('impWait', stop);
  const n = run ? {at: j.step + 1, n: j.steps.length} : null;
  b.textContent = !run ? t('imp.btn', '＋ 曲を取り込む') : ask ? tf('imp.btnTempo', 'テンポを選んでください {at}/{n}', n) : stop ? tf('imp.btnWait', '基本設定を待っている {at}/{n}', n)
    : wait ? tf('imp.btnRunNoSet', '取り込み中 {at}/{n}…（基本設定がまだ）', n) : tf('imp.btnRun', '取り込み中 {at}/{n}…', n);
  b.title = ask ? t('imp.btnTempoT', '押して、一定のテンポで作るか、テンポの揺れに合わせて作るかを選ぶ') : wait ? t('imp.btnWaitT', '押して最初の譜面の基本設定（量と難しさ）を決める') : run ? t('imp.btnRunT', '押して取り込みの進み具合を見る')
    : t('imp.btnT', '新しい曲を取り込む（音を分ける・曲の解析・最初の譜面）');
}
async function poll() {   // 取り込みの見張り（1 秒ごと）。どこから呼んでも走るのは 1 つだけ
  clearTimeout(timer);
  if (!job) return;
  const my = ++TURN, jb = job, mine = () => my === TURN && job === jb;
  let j;
  if (job.fake) j = FAKE;
  else {
    try { j = await askJob(jb.id, {mine}); if (!j) return; }   // 1〜数回の失敗ではやめない（store.js の ask）
    catch (e) { LOST = true; badge(null); job = null; J = null; A.status(t('imp.lost', '取り込みの様子が分からなくなった（サーバーを起動し直した？）'), true); return; }
  }
  J = j;
  try { paint(j); } catch (e) { console.error(e); }   // 描く所でつまずいても見張りは続ける
  if (job.fake) return;
  if (j.state === 'running') { timer = setTimeout(poll, 1000); return; }
  if (j.state === 'done') {
    A.status(tf('imp.done', '「{song}」を取り込んだ（{len}）', {song: job.song, len: mmss(j.took)}));
    const dlgOpen = $('impDlg').style.display === 'flex';
    await finish(job.song, j, !dlgOpen);
  } else {
    A.status(j.cancel ? tf('imp.cancelled', '「{song}」の取り込みをやめた', {song: job.song})
             : tf('imp.failed', '「{song}」の取り込みに失敗した: {err}', {song: job.song, err: lastLine(j.log).slice(0, 80)}), !j.cancel);
    job.ended = true;   // 次に「＋ 曲を取り込む」を押すと設定に戻る
    if ($('impDlg').style.display !== 'flex') { show('run'); runView(j); }
  }
}
function paint(j) {   // 聞いた様子を、上のボタンと出ている窓に
  badge(j);
  const shown = $('impDlg').style.display === 'flex';
  if (shown && !$('impSet').hidden) {
    if (canSet(j)) miniView(j);
    else {   // 最初の譜面を作り始めた・終わった・失敗した → 進み具合へ
      show('run'); runView(j);
      if (j.state === 'running') A.status(tf('imp.tooLate', 'もう最初の譜面を作り始めたので、基本設定は変えられない（できた後で上の「{btn}」の窓で変える）', {btn: BTN}));
    }
  } else if (shown && !$('impRun').hidden) runView(j);
}
async function finish(song, j, quiet) {
  const report = j && j.report, drift = j && j.tempo_drift, left = j && j.tempo_left;
  job = null; J = null; P = null;
  try { await A.loadSongs(); await A.openSong(song); }
  catch (e) { A.status(tf('imp.openFail', '取り込んだ曲を開けなかった: {err}', {err: e.message}), true); return; }
  close();
  // テンポが揺れている曲は、取り込みの窓を閉じていても報告の窓を出して頭に知らせる（見落とさない）
  if ((report && !quiet) || drift || left) A.showReport(tf('imp.reportTitle', '「{song}」を取り込んだ（最初の譜面）', {song}),
    (drift ? `<div class="impWarn bad">${driftText(drift)}</div>` : '') + (left ? `<div class="impWarn">${th('srv.import.tempoLeft', '途中でテンポが変わる曲です。確かめずに、一定のテンポで作りました。上の「BPM」のボタンから、揺れに合わせて作り直せます。')}</div>` : '') + (report ? A.reportHTML(report) : ''));
}
async function cancel() {
  if (!job || job.fake || !confirm(tf('imp.cancelAsk', '「{song}」の取り込みをやめますか？（済んだ段の結果は残り、次に同じ名前で取り込むと使い回す）', {song: job.song}))) return;
  try { await api('POST', '/api/import/cancel', {id: job.id}); } catch (e) { A.status(e.message, true); }
  poll();
}

// 確かめ用（見えない Edge）: 本物の取り込みをせず、作り物の取り込みで基本設定の窓を出す。#iwtest＝曲の解析の途中・
// #iwtest=wait＝解析が済んで待っている（上のボタンが目立つ形）・#iwtest=ok＝少し後に「この設定で作る」を押して進み具合へ・
// &tempo＝途中でテンポが変わる曲の選び（作り物・音は鳴らない）・#iwtest=bg＝音を分けている間に曲の解析も裏で動いている（段の印が 2 つ ●・題名に段ごとの印）・&drift=7.4＝テンポが揺れている曲の知らせ。
// 初めの値・決めた物は題名に（--dump-dom で読む）。サーバーには何も送らない（ブラウザに覚える初めの値だけは書く）
function fakeTest(kind) {
  const now = Date.now() / 1000, at = kind === 'wait' ? 3 : kind === 'bg' ? 0 : 1;
  const log = kind === 'bg' ? ['== ' + STEP.sep, '$ python.exe separate.py …', '分ける準備（部品とモデル htdemucs_ft を読み込む）',
                               '曲の全体を 8 回計算する（4 つのモデル・それぞれ 2 回ずらして平均）',
                               '\r音を分ける 37%・残り約 0:24（8 回の計算のうち 2 回済み・3 回目 96%）\r音を分ける 38%・残り約 0:23（8 回の計算のうち 3 回済み）']
    : ['== ' + STEP.sep, tf('srv.import.stemsReuse', '分けた音がもうある（使い回す）: {name}', {name: 'こだま'}), '== ' + STEP.ana, '$ python.exe -m automap.analyze_song …'];
  if (at === 3) log.push('== ' + STEP.proj, '元のプロジェクト: こだま.nlmf（マーカー 14）', '== ' + WAIT, '基本設定（量と難しさ）を待っている（取り込みの窓で「この設定で作る」）');
  FAKE = {id: 'iwtest', kind: 'import', song: 'こだま（確かめ）', state: 'running', steps: STEPS, step: at, started: now - (at === 3 ? 108 : at ? 41 : 18), log: log.join('\n') + '\n'};
  if (kind === 'bg') FAKE.bg = {[STEP.ana]: 'running'};
  const dm = location.hash.match(/&drift=([\d.]+)/);   // &drift=7.4＝テンポが揺れている曲の知らせ（基本設定の窓・=ok の後の進み具合）
  if (dm) FAKE.tempo_drift = +dm[1];
  if (location.hash.includes('&tempo')) Object.assign(FAKE, {tempo_ask: true, tempo: {verdict: 'parts', flat: {bpm: 129, lead_ms: 293}, warp: {bpm: 128.8, lead_ms: 23, n: 22, lo: 121.7, hi: 134.3},
    off: Array.from({length: 31}, (_, i) => [i * 8 + 4, Math.round(120 * Math.sin(i / 4) + 60 * Math.sin(i / 1.7))]), worst: [44, 179], rough: false, clicks: null}});
  job = {id: FAKE.id, song: FAKE.song, fake: true}; J = FAKE;
  badge(FAKE);
  openSettings(true).then(() => {
    if (kind === 'ok') setTimeout(() => {   // &tough=N＝振りにくさを選んでから押す・&amt=5.5＝量の目安を直接（題名の decided= で読む）
      const m = location.hash.match(/&tough=(-?\d)/), am = location.hash.match(/&amt=([\d.]+)/);
      if (m || am) LIB.set({amount: am ? {mode: 'nps', nps: +am[1]} : LIB.get().amount, tough: m ? +m[1] : LIB.get().tough});
      $('impSetOk').click(); }, 1500);
    if (kind === 'bg') document.title = 'iwtest bg ' + [...document.querySelectorAll('#impMini li')].map(li => li.className).join(',');
  });
}

export function init(app) {
  A = app;
  build();
  $('importBtn').onclick = open;
  // 画面を開き直した時: 動いている取り込みがあれば、決めていなければ基本設定、決めていれば進み具合を出し直す
  (async () => {
    try { await adopt(); } catch (e) {}
    // 確かめ用（見えない Edge）: #import=<音源の場所> で、その音源を読んで確かめる窓を出す（取り込みはしない）
    const m = location.hash.match(/^#import=(.+)$/);
    if (m && !job) { show('pick'); $('impPath').value = decodeURIComponent(m[1]); read(); }
    const w = location.hash.match(/^#iwtest(?:=(\w+))?/);
    if (w && !job) fakeTest(w[1] || '');
  })();
}
