// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 準備と設定（app/setup.py・docs/アプリ仕様.md 21 節）。main.js が init(app) と check() を呼ぶ。
// 利用者と決めたこと（2026-11-03）: 音を分ける部品は初回の設定画面でインストールする・起動のたびに揃っているかを確かめ、足りなければ
// 続きからインストールし直す案内を出す（部品が無いと動かない）・インストールの前に必要な容量とインストール先を必ず予告する・何に使うかを
// 必ず説明する（ノーツの置き方は BeatLeader のランク譜面の型で自動で決める＝音を分ける部品は曲を理解するための物）・★を測る部品
// （nlm-rating）も必須。大きさは「ダウンロード」と「展開後」を分けて書く（2026-11-03 利用者「意味が分からない」）。
// 版の 2 段（2026-11-03 利用者）: 音を分ける部品の版が、このアプリの版で動作を確かめた組と違っても、最低の版以上で使ってはいけない版
// （NG）でなければ止めない＝2. の欄に「おすすめの状態ではありません」（変わる部品・差分のダウンロード量・更新する／あとで）と上の列の
// 「準備と設定」に小さな印。最低の版より古い・NG・入っていない・壊れている時は今と同じく止める（必須の更新・訳つき）。確かめた組そのものに
// NG がある時は部品の入れ直しでは直らない＝「アプリの更新が必要です」から更新の窓へ（update.js）。NG はアプリの更新の確かめが設定に控える。
// 言葉の決まり: ダウンロード・インストール・展開後・インストール先・空き容量・更新（「取ってくる」「入れる」は使わない）。
// 言語（6. の欄・2026-12-05・docs/アプリ仕様.md 27 節・app/langpack.py）: 今の言語・一覧（自動／日本語／English／インストールしたパック＝訳した数／全部）・
// 言語パックをインストール・パックのフォルダを開く・ひな形を書き出す。選ぶと設定に書いて画面を読み込み直す（読み込み直した後もこの欄を開く）。
// 画面の字は i18n.js の t・tf・th で包む（キーの頭は su.・上の列のボタンは top.・共通の ui.・docs/開発メモ/多言語.md）。
// NLM と共通の部品（2026-12-13・app/setup.py の sep_state・tools/sep_install.py の「両アプリ共通の約束」）: 案内ファイルの先の NLM の部品を
// 使っている時は「NLM で入れた部品を使っています」と置き場（インストール先は選べない＝その部品を更新・入れ替える）。消す・入れ替える（種類を
// 変える・更新）前に、画面の中の確かめの欄（suAsk・ブラウザの confirm は使わない）で「NLM でも使えなくなります」「NLM の部品も入れ替わります」
// （自分の部品を案内が指している時は「NLM を使っていれば」の形）。ほかのアプリが使っている間はその旨（どのアプリが何をしているか）。
// 置き場・アプリの名前は PC・ファイル由来＝textContent で出す（th の文に入れない）。
// 確かめ: #…&nosetup＝準備が足りなくても窓を自動で開かない（ほかの窓・画面を撮る時）。
// #sutest（=first・=resume・=running・=ok・=dev・=move・=rec・=must・=appng・=planng・=nobox・=nlm・=busy・=lang＝本物の様子で開く）＝作り物の様子で窓を出す
//   （サーバーに書かない）→ #sutestOut（--dump-dom）。後ろに &lang＝言語の欄までずらす・&langask＝インストールした後に聞く欄を作り物で出す・
//   &rmask＝消す前の確かめの欄・&updask＝入れ替える前の確かめの欄を出す
import {$, api} from './store.js';
import * as update from './update.js';
import {t, tf, th, raw, esc as escT, lang as LANG_NOW} from './i18n.js';

let A = null;          // main.js の口（status・loadSongs）
let ST = null;         // /api/setup/status の答え
let PLAN = null;       // /api/setup/plan の答え（今のインストール先・種類）
let PLAN_ERR = '';
let VARIANT = null;    // 選んだ種類（cu128・cu126・cpu）
let SEP_EDITED = false;   // インストール先を自分で変えた（作業フォルダを変えても既定に戻さない）
let JOB = null, timer = 0;
let FAKE = null;       // #sutest の作り物
let REINSTALL = false; // インストール済みの時に「インストールし直す…」を押した（インストールの欄を開く）
let TOLD_REC = false;  // おすすめの更新を下の列で知らせた（起動して 1 回だけ）
let LANG = null;       // /api/lang の答え（今の言語・一覧）
let RM = null;         // 音を分ける部品を消している作業の id（/api/setup/remove）
let SEP_SHARED = false;   // インストール先の欄に NLM と共通の部品の置き場を入れた（共通でなくなったら既定に戻す）
const esc = escT;
const SEP = () => t('ui.sep', '・');   // 並べる時の区切り（英語は「, 」）
const gb = n => n == null ? '?' : n >= 100e9 ? `${Math.round(n / 1e9)}GB` : n >= 1e9 ? `${(n / 1e9).toFixed(1)}GB` : `${Math.max(1, Math.round(n / 1e6))}MB`;
const GPU = v => v && v !== 'cpu';
const VTEXT = v => GPU(v) ? t('su.gpu', 'GPU 版') : t('su.cpu', 'CPU 版');
const VSUB = v => GPU(v) ? t('su.gpuSub', 'NVIDIA のグラフィックボードで計算します。4 分の曲を約 1 分で分けます')
  : t('su.cpuSub', 'グラフィックボードを使いません。4 分の曲を約 5 分で分けます（GPU 版より遅い）');
// ダウンロードする物の名前と用途（sep_install.plan の key ごと。知らない key は道具の文のまま）
const ITEM = () => ({
  torch: ['PyTorch', t('su.item.torch', '音を分ける計算に使う部品（GPU 版はグラフィックボードで速く計算する）')],
  libs: [t('su.item.libsName', 'Demucs と、それが使う小さな部品'), t('su.item.libs', '曲を歌・ドラム・ベース・その他の4つの音に分けるプログラム（Meta が公開している物）')],
  weights: [t('su.item.weightsName', 'Demucs の学習済みモデル（htdemucs_ft）'), t('su.item.weights', '4つの音を聞き分けるためのデータ（Demucs の作者が公開している物）')],
  pip: ['pip', t('su.item.pip', '部品をインストールする道具（インストールの時だけ使い、終わったら消す）')],
  python: ['Python', t('su.item.python', '上の部品を動かすためのもの（アプリに入っている Python をコピーするので、ダウンロードしない）')],
});
const itemText = it => ITEM()[it.key] || [it.name, it.what];
// NLM と共通の部品のアプリの記号（サーバーが nlm・anp・other に直した物）・ほかのアプリがしている事 → 画面の言葉
// 置き場（PC・ファイル由来＝NLM と共通の案内ファイルの先のこともある）は th の文に入れず、印の span に後から textContent で入れる
const DIR_SLOT = () => raw('<span class="suDirSlot"></span>');
const fillDirs = (root, dir) => root.querySelectorAll('.suDirSlot').forEach(e => { e.textContent = dir || ''; });
const appName = a => ({nlm: t('su.app.nlm', 'NLM（Non-Linear Mapper）'), anp: t('su.app.anp', '別の場所の Auto Note Plotter')})[a] || t('su.app.other', 'ほかのアプリ');
const whatName = w => ({install: t('su.what.install', 'インストール'), remove: t('su.what.remove', '消す作業'), separate: t('su.what.separate', '曲を分ける作業')})[w]
  || t('su.what.other', '使用中');

async function call(method, url, body) {
  if (FAKE) return FAKE.api(method, url, body);
  return api(method, url, body);
}

function build() {
  const d = document.createElement('div');
  d.id = 'suDlg'; d.className = 'modal su';
  d.innerHTML = `<div class="dlg">
  <div class="dlgHead"><b>${th('su.title', 'Auto Note Plotter の準備')}</b><span class="sub" id="suHeadSub"></span><button id="suClose">${th('ui.close', '閉じる')}</button></div>
  <div class="dlgBody">
    <div id="suAlert" class="suAlert" hidden></div>
    <section class="suAbout">
      <h3>${th('su.about.h', 'このアプリのしくみ')}</h3>
      <p>${th('su.about.p1', 'Auto Note Plotter は、Beat Saber の譜面を自動で作るアプリです。')}</p>
      <p>${th('su.about.p2', '{b}ノーツの置き方{/b}（どこに置くか・左右どちらの手で切るか・どの向きに切るか）は、{b}BeatLeader と ScoreSaber のランク譜面から集めた「型」{/b} （人が作った譜面によく出てくる、数回の振りのまとまり）を組み合わせて、決まりと計算で自動的に決めます。ノーツを置くのに AI（学習済みのモデル）は使いません。')}</p>
      <p>${th('su.about.p3', 'ノーツを置く前に{b}曲を理解します{/b}。曲を「歌・ドラム・ベース・その他」の4つの音に分けて、歌が入る所・ドラムが鳴る所・盛り上がる所を調べ、 ノーツを置くタイミングの手がかりにします。')}</p>
      <p>${th('su.about.p4', '学習済みのモデルを使うのは、次の2つの部品だけです。{b}どちらも譜面は作りません{/b}。')}</p>
      <ul><li>${th('su.about.sep', '{b}音を分ける部品{/b}（Demucs・PyTorch）: 曲を4つの音に分ける、曲を理解するための部品')}</li>
        <li>${th('su.about.rat', '{b}★を測る部品{/b}（nlm-rating）: できた譜面の難しさ（★）を BeatLeader と同じ計算で見積もる部品（BeatLeader の計算に入っている学習済みのモデルをそのまま使います）')}</li></ul>
    </section>
    <section class="suSec" id="suWork">
      <h3><span class="suMark" id="suWorkMark"></span>${th('su.work.h', '1. 作業フォルダ')}</h3>
      <p class="sub">${th('su.work.about', '作った譜面（NLM のプロジェクトファイル .nlmf）と、曲を分けた音（歌・ドラムなど）を保存するフォルダです。1 曲につき約 100MB 使います。')}</p>
      <div class="suRow" id="suWorkSetRow"><input id="suWorkPath" spellcheck="false" placeholder="${th('su.work.ph', '例 D:\\AutoNotePlotter')}"><button id="suWorkPick">${th('su.pickFolder', 'フォルダを選ぶ…')}</button>
        <button id="suWorkSet" class="main">${th('su.work.set', 'このフォルダにする')}</button></div>
      <div id="suWorkMsg" class="suMsg"></div>
      <div class="suRow" id="suWorkNow" hidden><span class="sub">${th('su.move.lead', '作業フォルダを別の場所（別のドライブなど）へ移したい時は')}</span><button id="suMoveOpen">${th('su.move.open', '作業フォルダを引っ越す…')}</button></div>
      <div id="suMove" class="suMove" hidden>
        <p class="sub">${th('su.move.about', '作業フォルダの中身（作った譜面・分けた音・音を分ける部品）を全部、新しいフォルダへ移します。同じドライブの中ならすぐ終わります。 別のドライブなら、全部コピーして確かめてから元を消します（途中で止めても元はそのまま残ります）。作った譜面の中に書かれた場所も新しい場所に直します。')}</p>
        <div class="suRow"><label for="suMovePath">${th('su.move.to', '引っ越し先')}</label><input id="suMovePath" spellcheck="false" placeholder="${th('su.move.ph', '例 E:\\AutoNotePlotter（空のフォルダか、まだ無い名前）')}">
          <button id="suMovePick">${th('su.pickFolder', 'フォルダを選ぶ…')}</button></div>
        <div id="suMovePlan" class="suNotice"></div>
        <div id="suMoveRun" class="suRun" hidden><div id="suMoveLabel" class="suRunLabel"></div><div class="suBar"><div id="suMoveBar"></div></div>
          <div class="sub" id="suMoveMsg"></div></div>
        <div class="suRow suActs"><span class="sub" id="suMoveNote"></span><button id="suMoveCancel">${th('ui.cancel', 'やめる')}</button><button id="suMoveGo" class="main" disabled>${th('su.move.go', '引っ越す')}</button></div>
      </div>
    </section>
    <section class="suSec" id="suSep">
      <h3><span class="suMark" id="suSepMark"></span>${th('su.sep.h', '2. 音を分ける部品（曲を理解するための部品）')}</h3>
      <p class="sub">${th('su.sep.about', '曲を歌・ドラム・ベース・その他の4つの音に分けて、ノーツを置くタイミングの手がかり（歌の始まり・ドラムの音・盛り上がり）を取り出します。 ノーツの置き方は決めません。この部品が無いと、新しい曲を取り込めません。')}</p>
      <div id="suSepState"></div>
      <div id="suSepShare" class="suNotice" hidden></div>
      <div id="suAsk" class="suNotice suAsk" hidden></div>
      <div id="suUpd" class="suUpd" hidden></div>
      <div id="suSepSetup">
        <div id="suGpu" class="suGpu"></div>
        <div id="suVariants" class="suVariants"></div>
        <div class="suRow" id="suSepPathRow"><label for="suSepPath">${th('su.sep.dir', 'インストール先')}</label><input id="suSepPath" spellcheck="false"><button id="suSepPick">${th('su.pickFolder', 'フォルダを選ぶ…')}</button></div>
        <table id="suItems" class="suItems"></table>
        <div id="suNotice" class="suNotice"></div>
        <div class="suRow suActs"><span class="sub" id="suSepNote"></span><button id="suInstall" class="main">${th('su.install', 'インストールする')}</button></div>
      </div>
      <div id="suRun" class="suRun" hidden>
        <div id="suRunLabel" class="suRunLabel"></div>
        <div class="suBar"><div id="suBarIn"></div></div>
        <div class="suRow"><span class="sub" id="suRunMsg"></span><button id="suStop" title="${th('su.stopT', '一時停止しても、次に「続きからインストールする」でダウンロード済みの所から再開できます')}">${th('su.stop', '一時停止（あとで続きから）')}</button></div>
      </div>
    </section>
    <section class="suSec" id="suRat">
      <h3><span class="suMark" id="suRatMark"></span>${th('su.rat.h', '3. ★を測る部品（nlm-rating）')}</h3>
      <p class="sub">${th('su.rat.about', 'できた譜面の難しさ（★）を、BeatLeader と同じ計算で見積もります。ノーツの速さ（NJS）を決める時と、難易度（Expert・Hard など）を 作り分ける時の目安に使います。アプリに同梱しているので、インストールは要りません。')}</p>
      <div id="suRatState"></div>
      <div class="suRow" id="suRatRow" hidden><label for="suRating">nlm-rating</label><input id="suRating" spellcheck="false" placeholder="${th('su.rat.ph', 'nlm-rating.exe の場所')}">
        <button data-pick="suRating">${th('su.pickFile', 'ファイルを選ぶ…')}</button><button data-save="nlm_rating_exe" data-from="suRating">${th('su.set', '決める')}</button></div>
    </section>
    <section class="suSec" id="suLib">
      <h3><span class="suMark" id="suLibMark"></span>${th('su.lib.h', '4. 型のライブラリ')}</h3>
      <div id="suLibState"></div>
      <div id="suBoxState"></div>
    </section>
    <section class="suSec" id="suOpt">
      <h3><span class="suMark" id="suNlmMark"></span>${th('su.nlm.h', '5. NLM（なくてもアプリは動きます）')}</h3>
      <p class="sub">${th('su.nlm.about', '作った譜面を NLM（Non-Linear Mapper）で開いて、手直し・ライティングをします。Beat Saber への書き出しは、NLM が無くてもこのアプリからできます（上の「Beat Saber に書き出す」）。')}</p>
      <div class="suRow"><label for="suNlm">NLM</label><input id="suNlm" spellcheck="false" placeholder="${th('su.nlm.ph', 'NonLinearMapper.exe の場所')}">
        <button data-pick="suNlm">${th('su.pickFile', 'ファイルを選ぶ…')}</button><button data-save="nlm_exe" data-from="suNlm">${th('su.set', '決める')}</button></div>
      <div id="suOptMsg" class="suMsg"></div>
    </section>
    <section class="suSec" id="suLang">
      <h3><span class="suMark" id="suLangMark">・</span>${th('su.lang.h', '6. 言語（Language）')}</h3>
      <p class="sub">${th('su.lang.about', '画面の言語を選びます。選ぶと画面を読み込み直します。「自動」は Windows の表示言語に合わせます（日本語なら日本語・それ以外は English）。ほかの言語は、訳す人が作った言語パック（例 ko.json）をインストールすると選べます。')}</p>
      <div class="suRow"><label for="suLangSel">${th('su.lang.label', '画面の言語')}</label><select id="suLangSel" data-i18n-skip></select><span class="sub" id="suLangNow"></span></div>
      <table id="suLangList" class="suItems suLangTab"></table>
      <div id="suLangAsk" class="suNotice suLangAsk" hidden></div>
      <div class="suRow suActs"><span class="sub" id="suLangMsg"></span>
        <button id="suLangInstall" title="${th('su.lang.installT', 'この PC にある言語パック（.json）を選んでインストールします（同じ言語のパックは置き換えます）')}">${th('su.lang.install', '言語パックをインストール…')}</button>
        <button id="suLangOpen" title="${th('su.lang.openT', 'インストールした言語パックとひな形を置くフォルダを開きます')}">${th('su.lang.open', 'パックのフォルダを開く')}</button>
        <button id="suLangTpl" title="${th('su.lang.tplT', '訳す人に渡すファイル（訳す文ごとに日本語と英語の見本・今の言語の訳）をパックのフォルダに書き出します')}">${th('su.lang.tpl', 'ひな形を書き出す')}</button></div>
    </section>
    <div class="suFoot"><span id="suFootMsg" class="sub"></span><button id="suStart" class="main">${th('su.start', '始める')}</button></div>
  </div></div>`;
  document.body.appendChild(d);
  $('suClose').onclick = close;
  $('suWorkPick').onclick = () => pick('folder', 'suWorkPath');
  $('suSepPick').onclick = () => pick('folder', 'suSepPath', () => { SEP_EDITED = true; loadPlan(); });
  $('suWorkSet').onclick = setWork;
  $('suMoveOpen').onclick = () => { $('suMove').hidden = false; $('suWorkNow').hidden = true; $('suMovePath').focus(); movePlan(); };
  $('suMoveCancel').onclick = () => { if (MOVE) return; $('suMove').hidden = true; render(); };
  $('suMovePick').onclick = () => pick('folder', 'suMovePath', movePlan);
  $('suMovePath').oninput = () => { clearTimeout(moveTimer); moveTimer = setTimeout(movePlan, 400); };
  $('suMoveGo').onclick = moveGo;
  $('suSepPath').onchange = () => { SEP_EDITED = true; loadPlan(); };
  $('suInstall').onclick = () => guardShared(() => install(VARIANT, $('suSepPath').value), 'suSepNote');
  $('suStop').onclick = stop;
  $('suStart').onclick = finish;
  d.querySelectorAll('[data-pick]').forEach(b => { b.onclick = () => pick('exe', b.dataset.pick); });
  d.querySelectorAll('[data-save]').forEach(b => { b.onclick = () => saveOpt(b.dataset.save, $(b.dataset.from).value); });
  $('suLangSel').onchange = () => chooseLang($('suLangSel').value);
  $('suLangInstall').onclick = installLang;
  $('suLangOpen').onclick = openLangDir;
  $('suLangTpl').onclick = writeTemplate;
}

async function pick(kind, inputId, then) {
  try {
    const r = await call('POST', '/api/setup/pick', {kind, initial: $(inputId).value});
    if (r.path) { $(inputId).value = r.path; if (then) then(); }
  } catch (e) { msg(inputId === 'suWorkPath' ? 'suWorkMsg' : 'suOptMsg', tf('su.pickFail', '選ぶ窓を出せませんでした（場所を文字で書いてください）: {err}', {err: e.message}), true); }
}

function msg(id, text, bad) { const el = $(id); el.textContent = text || ''; el.classList.toggle('bad', !!bad); }

// ---- 作業フォルダの引っ越し（app/relocate.py・2026-11-03 利用者「作業フォルダを後から動かす事ができるような仕組みとメニュー」） ----
let MOVE = null, moveTimer = 0;
async function movePlan() {
  const dir = $('suMovePath').value.trim();
  if (!dir) { $('suMovePlan').innerHTML = `<span class="sub">${th('su.move.choose', '引っ越し先のフォルダを選んでください')}</span>`; $('suMoveGo').disabled = true; return; }
  try {
    const p = await call('GET', `/api/setup/move-plan?dir=${encodeURIComponent(dir)}`);
    const ok = !(p.problems || []).length;
    $('suMovePlan').className = 'suNotice' + (ok ? '' : ' bad');
    $('suMovePlan').innerHTML = `<div>${th('su.move.amount', '移す量: {b}約 {size}{/b}（{files} 個のファイル）', {size: gb(p.bytes), files: (p.files || 0).toLocaleString()})}</div>
      <div>${th('su.move.from', '今の場所: {dir}', {dir: p.old || ''})}</div><div>${th('su.move.toDir', '引っ越し先: {b}{dir}{/b}', {dir: p.new || ''})}${p.free != null ? th('su.move.free', '（空き容量 {size}）', {size: gb(p.free)}) : ''}</div>
      <div class="sub">${p.same_drive ? th('su.move.same', '同じドライブの中なので、名前を変えるだけですぐ終わります。') : th('su.move.other', '別のドライブなので、全部コピーしてから元を消します（量によっては数分かかります）。')}</div>` +
      (p.problems || []).map(x => `<div class="bad">${esc(x)}</div>`).join('') + (p.warnings || []).map(x => `<div class="sub">${th('su.note', '注意: {text}', {text: x})}</div>`).join('');
    $('suMoveGo').disabled = !ok || !!MOVE;
  } catch (e) { $('suMovePlan').innerHTML = `<span class="bad">${esc(e.message)}</span>`; $('suMoveGo').disabled = true; }
}

async function moveGo() {
  try {
    const r = await call('POST', '/api/setup/move', {new_dir: $('suMovePath').value.trim()});
    MOVE = r.id; $('suMoveGo').disabled = true; $('suMoveRun').hidden = false; $('suMoveCancel').disabled = true;
    const tick = async () => {
      let j;
      try { j = await call('GET', `/api/job?id=${MOVE}`); } catch (e) { setTimeout(tick, 1000); return; }
      const p = j.progress || {};
      $('suMoveLabel').textContent = p.label || (j.steps || [])[j.step] || t('su.move.running', '引っ越しています…');
      const pct = p.total ? Math.min(100, 100 * (p.done || 0) / p.total) : null;
      $('suMoveBar').style.width = pct == null ? '100%' : pct.toFixed(1) + '%';
      $('suMoveBar').classList.toggle('busy', pct == null);
      $('suMoveMsg').textContent = p.total > 1e6 ? `${gb(p.done)} / ${gb(p.total)}` : '';
      if (j.state === 'running') { setTimeout(tick, 500); return; }
      MOVE = null; $('suMoveCancel').disabled = false;
      $('suMoveLabel').innerHTML = j.state === 'done' ? `<b class="ok">${th('su.move.done', '引っ越しました')}</b>` : `<b class="bad">${th('su.move.fail', '引っ越せませんでした')}</b>`;
      $('suMoveMsg').textContent = String(j.log || '').trim().split('\n').slice(-3).join(' / ');
      ST = await call('GET', '/api/setup/status'); render();
      if (j.state === 'done' && A) { A.loadSongs().catch(() => {}); A.status(tf('su.move.status', '作業フォルダを引っ越しました: {dir}', {dir: ST.work.dir || ''})); }
    };
    tick();
  } catch (e) { $('suMoveNote').textContent = e.message; }
}

async function setWork() {
  try {
    ST = await call('POST', '/api/setup/settings', {work_dir: $('suWorkPath').value});
    if (!SEP_EDITED) $('suSepPath').value = ST.default_sep;
    render(); loadPlan();
    if (A) A.loadSongs().catch(() => {});
  } catch (e) { msg('suWorkMsg', e.message, true); }
}

async function saveOpt(key, value) {
  try { ST = await call('POST', '/api/setup/settings', {[key]: value}); render(); msg('suOptMsg', value ? t('su.saved', '決めました') : t('su.cleared', '外しました')); if (A && A.fileInfo) A.fileInfo(); }
  catch (e) { msg('suOptMsg', e.message, true); }
}

async function loadPlan() {
  const dir = $('suSepPath').value.trim();
  PLAN = null; PLAN_ERR = '';
  if (!dir) { PLAN_ERR = t('su.sep.noDir', 'インストール先を決めてください'); return renderSep(); }
  try {
    const q = `/api/setup/plan?dir=${encodeURIComponent(dir)}` + (VARIANT ? `&variant=${VARIANT}` : '');
    PLAN = await call('GET', q);
    VARIANT = PLAN.variant;
  } catch (e) { PLAN_ERR = tf('su.planFail', 'ダウンロードの量を調べられませんでした: {err}', {err: e.message}); }
  renderSep();
}

// ---- 描く ----
function mark(id, ok) { const el = $(id); el.textContent = ok ? '✓' : '！'; el.className = 'suMark ' + (ok ? 'ok' : 'bad'); }
const date = s => String(s || '').slice(0, 10);

function render() {
  if (!ST) return;
  const w = ST.work;
  mark('suWorkMark', w.ok);
  const settled = w.ok && !w.dev && !!w.dir;   // 決まった後は引っ越しで動かす（ただ切り替えると前の曲が一覧から消える）
  $('suWorkSetRow').hidden = settled;
  $('suWorkNow').hidden = !settled || !$('suMove').hidden;
  if (document.activeElement !== $('suWorkPath')) $('suWorkPath').value = w.dir && !w.dev ? w.dir : (w.dev ? '' : ST.default_work);
  $('suWorkPath').placeholder = w.dev ? t('su.work.dev', '開発用の PC（リポジトリの out・cache フォルダを使用中）') : t('su.work.ph', '例 D:\\AutoNotePlotter');
  msg('suWorkMsg', w.ok ? tf('su.work.ok', '✓ {dir}（空き容量 {size}）', {dir: w.dev ? t('su.work.dev', '開発用の PC（リポジトリの out・cache フォルダを使用中）') : esc(w.dir), size: gb(w.free)})
    : `${w.why || ''}${w.dir ? '' : t('su.work.hint', '（フォルダを選んで「このフォルダにする」）')}`, !w.ok);
  if (ST.sep.shared && ST.sep.dir) { $('suSepPath').value = ST.sep.dir; SEP_SHARED = true; }   // NLM と共通の部品＝その部品を更新・入れ替える（2 つ目は入れない）
  else if (SEP_SHARED) { $('suSepPath').value = (ST.sep.pending && ST.sep.pending.dir) || ST.default_sep; SEP_SHARED = false; SEP_EDITED = false; }
  if (!SEP_EDITED && !$('suSepPath').value) $('suSepPath').value = (ST.sep.pending && ST.sep.pending.dir) || ST.default_sep;
  const r = ST.rating;
  mark('suRatMark', r.ok);
  const ver = r.version ? ' ' + r.version : '';
  $('suRatState').innerHTML = r.ok
    ? `<p>${r.bundled ? th('su.rat.bundled', '✓ アプリに同梱（nlm-rating{ver}）', {ver}) : th('su.rat.path', '✓ 使えます（nlm-rating{ver}・{path}）', {ver, path: r.path})}</p>`
    : `<p class="bad">${th('su.rat.missing', '見つかりません。アプリをインストールし直してください（parts\\nlm-rating フォルダに入っています）。')}</p>`;
  $('suRatRow').hidden = r.ok && r.bundled;
  if (document.activeElement !== $('suRating')) $('suRating').value = r.path || '';
  const lib = ST.library;
  const box = ST.box || {ok: true, off: true};
  mark('suLibMark', lib.ok && box.ok);
  const songs = n => tf('su.lib.maps', '{n} 曲', {n: (+n).toLocaleString()});
  $('suLibState').innerHTML = lib.ok
    ? `<p>${lib.dist ? th('su.lib.dist', '✓ アプリに同梱（{src} のランク譜面 {maps}から集めた型・作成日 {date}）。ノーツの置き方は、この型から選びます。',
        {src: lib.ss ? t('su.lib.blss', 'BeatLeader と ScoreSaber') : 'BeatLeader', maps: lib.maps ? songs(lib.maps) : '', date: date(lib.made_at || lib.built_at)})
        : th('su.lib.dev', '✓ 開発用の型のデータベースを使用中（{path}）。ノーツの置き方は、この型から選びます。', {path: lib.path})}</p>`
    : `<p class="bad">${th('su.lib.bad', '使えません（見つからない・版が合わない）。アプリをインストールし直してください（data フォルダに入っています）。')}<br><span class="sub">${esc(lib.why || '')}</span></p>`;
  // 手本の箱の表（2026-11-28・app/setup.py の box_state）: 小節ごとの型を、曲のメロディ・ドラムの運びが近い手本の所の置き方から選ぶ表
  $('suBoxState').innerHTML = box.off ? ''
    : box.ok ? `<p>${box.bundled ? th('su.box.dist', '✓ 手本の箱の表: アプリに同梱（ランク譜面{songs}の置き方を、メロディ・ドラムの運びで引けるようにした表・作成日 {date}）。小節ごとの型は、曲の運びが近い手本の所の置き方から選びます。',
        {songs: box.songs ? ' ' + songs(box.songs) : '', date: date(box.made_at || box.built_at)})
        : th('su.box.dev', '✓ 手本の箱の表: 開発用の表を使用中（{path}）。小節ごとの型は、曲の運びが近い手本の所の置き方から選びます。', {path: box.path || ''})}</p>`
    : `<p class="bad">${th('su.box.bad', '手本の箱の表が使えません（見つからない・版が合わない）。このままでは譜面を作れないので、アプリをインストールし直してください（data フォルダに入っています）。')}<br><span class="sub">${esc(box.why || '')}</span></p>`;
  mark('suNlmMark', ST.nlm.ok);
  if (!ST.nlm.ok) { $('suNlmMark').textContent = '・'; $('suNlmMark').className = 'suMark'; }   // なくても動く＝警告にしない
  if (document.activeElement !== $('suNlm')) $('suNlm').value = ST.nlm.path || '';
  renderSep();
  const miss = [!w.ok && t('su.miss.work', '作業フォルダ'), !ST.sep.ok && t('su.miss.sep', '音を分ける部品'), !r.ok && t('su.miss.rat', '★を測る部品'),
    !lib.ok && t('su.miss.lib', '型のライブラリ'), !box.ok && t('su.miss.box', '手本の箱の表')].filter(Boolean).join(SEP());
  $('suStart').disabled = !ST.ready;
  $('suFootMsg').textContent = ST.ready ? t('su.ready', '準備ができました') : tf('su.missing', 'まだ足りない物: {list}（揃うと始められます）', {list: miss});
  $('suHeadSub').textContent = ST.ready ? (ST.setup_done ? t('su.head.ok', '準備はできています') : t('su.head.first', '最初に 1 回だけ必要です')) : t('su.head.miss', '足りない物があります');
  const al = $('suAlert');
  const um = updMode(ST.sep);
  const resume = !ST.sep.ok && ST.sep.pending && !um;
  al.hidden = ST.ready || !(ST.setup_done || resume || ST.sep.kind);
  al.innerHTML = um === 'app' ? th('su.alert.app', 'アプリの更新が必要です（このアプリの版がインストールする音を分ける部品に、使ってはいけない版が見つかりました）。更新するまで新しい曲を取り込めないので、下の「アプリの更新を確かめる」から更新してください。')
    : um === 'required' ? th('su.alert.req', '音を分ける部品の更新が必要です（{why}）。更新するまで新しい曲を取り込めないので、下の「更新する」から更新してください。', {why: reqWhy(ST.sep)})
    : resume ? th('su.alert.resume', '前回、音を分ける部品のインストールが途中で止まりました{where}。下の「続きからインストールする」で、ダウンロード済みの所から再開します。', {where: resumeText(ST.sep.resume)})
    : th('su.alert.miss', '足りない物があります（{list}）。揃うまで新しい曲を取り込めないので、下の手順で直してください。', {list: miss});
  topButton();
}

// ---- 音を分ける部品の更新（sep_install.check の stage・changes・update_bytes・partial・app_update・ng_set） ----
// 'app'＝確かめた組そのものに NG（アプリの更新）・'required'＝入っているパックの部品を直す必要がある・'recommended'＝おすすめ・null＝出さない
// （パックが無い・途中で止まった・Python やパックの作りが変わった＝今までの「インストール」の欄）
function updMode(s) {
  if (!s || s.kind !== 'pack') return null;
  if (s.app_update) return 'app';
  if (!s.partial || !(s.changes || []).length || !s.stage || s.stage === 'none') return null;
  return s.stage === 'required' ? 'required' : 'recommended';
}
const WHY = () => ({diff: t('su.why.diff', '違う版'), ng: t('su.why.ng', '使ってはいけない版'), missing: t('su.why.missing', '入っていない'),
  broken: t('su.why.broken', '壊れている'), kind: t('su.why.kind', 'GPU 版・CPU 版が違う'), model: t('su.why.model', '版が変わった')});
const whyText = c => c.why === 'older' ? tf('su.why.older', '古すぎる（{min} 以上が要る）', {min: c.min}) : WHY()[c.why] || c.why;
const vshow = v => v || t('su.none', 'なし');
const sz = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))}KB` : gb(n);   // 小さな部品は KB で
const DASH = () => t('su.dash', '－');
function reqWhy(s) {
  const cs = s.changes || [], has = w => cs.some(c => c.required && c.why === w);
  return [has('ng') && t('su.req.ng', '使ってはいけない版が入っている'), has('older') && t('su.req.older', '古すぎる版が入っている'),
    (has('missing') || has('broken') || has('kind') || has('model')) && t('su.req.broken', '足りない・壊れた部品がある')].filter(Boolean).join(SEP()) || t('su.req.other', '部品を直す必要がある');
}

function renderUpd(s, mode) {
  const box = $('suUpd');
  box.hidden = !mode || !!JOB || REINSTALL;
  if (box.hidden) { box.innerHTML = ''; return; }
  box.className = 'suUpd ' + mode;
  const cs = s.changes || [];
  const at = ST.ng && ST.ng.at ? th('su.upd.at', '（配布元の情報・{date} に確かめた）', {date: date(ST.ng.at)}) : th('su.upd.src', '（配布元の情報）');
  const ngLine = s.ng_why && (mode === 'app' || cs.some(c => c.why === 'ng')) ? `<div class="suUpdWhy">${th('su.upd.why', '使ってはいけない理由: {why}', {why: s.ng_why})}<span class="sub">${at}</span></div>` : '';
  let head, lead;
  if (mode === 'app') {
    head = th('su.upd.appH', '⚠ アプリの更新が必要です');
    lead = th('su.upd.app', 'このアプリの版がインストールする音を分ける部品に、使ってはいけない版が見つかりました。部品をインストールし直しても同じ版が入るので直りません。 アプリを新しい版に更新してください。更新するまで新しい曲を取り込めません。');
  } else if (mode === 'required') {
    head = th('su.upd.reqH', '⚠ 音を分ける部品の更新が必要です');
    lead = th('su.upd.req', '{why}ので、下の部品をダウンロードして入れ替えます。更新するまで新しい曲を取り込めません。', {why: reqWhy(s)});
  } else {
    head = th('su.upd.recH', 'おすすめの状態ではありません');
    lead = th('su.upd.rec', '音を分ける部品に、このアプリの版で動作を確かめた版と違う物があります。今のままでも使えますが、確かめた組に揃えるのをおすすめします（あとでもかまいません）。');
  }
  const ngs = (s.ng_set || []).map(x => `${x.name} ${x.version}`).join(SEP());
  const table = mode === 'app' ? `<div>${th('su.upd.ngSet', '使ってはいけない版: {b}{list}{/b}', {list: ngs})}</div>`
    : `<table class="suItems suUpdTab"><tr><th>${th('su.upd.colPart', '部品')}</th><th>${th('su.upd.colNow', '今の版')}</th><th></th><th>${th('su.upd.colWant', '確かめた版')}</th><th>${th('su.upd.colWhy', '訳')}</th><th class="num">${th('su.colDl', 'ダウンロード')}</th></tr>` +
      cs.map(c => `<tr class="${c.required ? 'req' : ''}"><td>${esc(c.label || c.name)}</td><td>${esc(vshow(c.have))}</td><td>→</td><td>${esc(c.want)}</td>
        <td>${esc(whyText(c))}</td><td class="num">${c.size ? sz(c.size) : esc(DASH())}</td></tr>`).join('') + '</table>';
  const amount = mode === 'app' ? '' : `<div class="sub">${th('su.upd.amount', 'ダウンロードする量: {b}約 {size}{/b}（変わる部品だけをダウンロードして入れ替えます・インストール先 {dir}）。 更新の途中は新しい曲を取り込めません。途中で止めても、次は続きからダウンロードします。',
    {size: gb(s.update_bytes), dir: DIR_SLOT()})}</div>`;
  const go = mode === 'app' ? `<button id="suUpdApp" class="main">${th('su.upd.appGo', 'アプリの更新を確かめる')}</button>`
    : `<button id="suUpdGo" class="main">${s.resume ? th('su.upd.goResume', '続きから更新する（約 {size} をダウンロード）', {size: gb(s.update_bytes)})
      : th('su.upd.go', '更新する（約 {size} をダウンロード）', {size: gb(s.update_bytes)})}</button>`;
  box.innerHTML = `<div class="suUpdHead">${head}</div><p>${lead}</p>${ngLine}${table}${amount}
    <div class="suRow suActs"><span class="sub" id="suUpdNote"></span>${mode === 'recommended' ? `<button id="suUpdLater">${th('su.upd.later', 'あとで')}</button>` : ''}${go}</div>`;
  fillDirs(box, s.dir);
  const g = $('suUpdGo'); if (g) g.onclick = () => guardShared(() => install(s.variant, s.dir, 'suUpdNote'), 'suUpdNote');
  const l = $('suUpdLater'); if (l) l.onclick = close;
  const a = $('suUpdApp'); if (a) a.onclick = () => { close(); update.openCheck(); };
}

// NLM と共通の部品の知らせ（置き場・アプリの名前は textContent）
function renderShare(s) {
  const box = $('suSepShare');
  const lines = [];
  if (s.shared) lines.push(['', tf('su.share.in', '{app}で入れた部品を使っています（このアプリには別にインストールしていません）。置き場: {dir}', {app: appName(s.shared.app), dir: s.dir || ''})]);
  else if (s.pointer_here && s.kind === 'pack') lines.push(['sub', t('su.share.here', 'この部品は NLM（Non-Linear Mapper）と共通です。NLM を使っていれば、NLM もこの部品を使います（更新・種類の入れ替え・消すは NLM にも効きます）。')]);
  const o = s.busy && s.busy.other;
  if (o) lines.push(['bad', tf('su.share.busy', '今は{app}が音を分ける部品を使っています（{what}）。終わるまで、インストール・更新・消すはできません。', {app: appName(o.app), what: whatName(o.what)})]);
  box.hidden = !lines.length || !!JOB;
  box.className = 'suNotice' + (o ? ' bad' : '');
  box.replaceChildren(...lines.map(([cls, text]) => { const d = document.createElement('div'); if (cls) d.className = cls; d.textContent = text; return d; }));
}

// 消す・入れ替える前の確かめ（画面の中の欄）。kind＝'remove'・'update'。共通の部品でなく入れ替える時は聞かずに進める
function askShared(kind, go) {
  const s = ST.sep, box = $('suAsk');
  const lines = [];
  if (kind === 'remove') {
    lines.push(s.kind !== 'pack' ? t('su.rm.askHalf', 'インストールの途中でダウンロードした物を消しますか？（もう一度インストールする時は、頭からダウンロードし直します）')
      : s.size ? tf('su.rm.ask', '音を分ける部品を消しますか？（約 {size}。消すと新しい曲を取り込めなくなります。もう一度使う時はダウンロードし直します。分けた音は消しません）', {size: gb(s.size)})
      : t('su.rm.askNoSize', '音を分ける部品を消しますか？（消すと新しい曲を取り込めなくなります。もう一度使う時はダウンロードし直します。分けた音は消しません）'));
  }
  const nlm = s.shared && s.shared.app === 'nlm';   // NLM は名前を短く言い直す（ほかのアプリは「そのアプリ」）
  if (s.shared) lines.push(kind === 'remove'
    ? (nlm ? t('su.rm.sharedNlm', 'この部品は NLM（Non-Linear Mapper）で入れた物です。消すと NLM でも使えなくなります（NLM を閉じてから消してください）。')
      : tf('su.rm.shared', 'この部品は{app}で入れた物です。消すと、そのアプリでも使えなくなります（そのアプリを閉じてから消してください）。', {app: appName(s.shared.app)}))
    : (nlm ? t('su.upd.sharedNlm', 'この部品は NLM（Non-Linear Mapper）と共通です。更新・種類の入れ替えをすると、NLM の部品も入れ替わります（NLM を閉じてから行ってください）。')
      : tf('su.upd.shared', 'この部品は{app}と共通です。更新・種類の入れ替えをすると、そのアプリの部品も入れ替わります（そのアプリを閉じてから行ってください）。', {app: appName(s.shared.app)})));
  else if (s.pointer_here) lines.push(kind === 'remove' ? t('su.rm.maybe', 'NLM（Non-Linear Mapper）を使っていれば、NLM もこの部品を使っています。消すと NLM でも使えなくなります。')
    : t('su.upd.maybe', 'NLM（Non-Linear Mapper）を使っていれば、NLM もこの部品を使っています。更新・種類の入れ替えをすると、NLM の部品も入れ替わります。'));
  if (kind !== 'remove' && lines.length === 0) return go();
  box.hidden = false;
  box.className = 'suNotice suAsk' + (s.shared || s.pointer_here ? ' bad' : '');
  const row = document.createElement('div'); row.className = 'suRow suActs';
  const q = document.createElement('b'); q.className = 'suAskQ'; q.textContent = kind === 'remove' ? t('su.rm.q', '消しますか？') : t('su.upd.q', '続けますか？');
  const no = document.createElement('button'); no.textContent = t('ui.cancel', 'やめる'); no.onclick = () => { box.hidden = true; };
  const yes = document.createElement('button'); yes.className = 'main'; yes.id = 'suAskYes';
  yes.textContent = kind === 'remove' ? t('su.rm.yes', '消す') : t('su.upd.yes', '続ける');
  yes.onclick = () => { box.hidden = true; go(); };
  row.append(q, no, yes);
  box.replaceChildren(...lines.map(text => { const d = document.createElement('div'); d.textContent = text; return d; }), row);
}
const guardShared = go => (ST && ST.sep && ST.sep.kind === 'pack' && (ST.sep.shared || ST.sep.pointer_here)) ? askShared('update', go) : go();

async function removeGo() {
  try {
    const r = await call('POST', '/api/setup/remove', {});
    watchRemove(r.id);
  } catch (e) { $('suSepNote').textContent = e.message; }
}

function watchRemove(id) {
  RM = id; renderSep();
  $('suRunLabel').textContent = t('su.rm.running', '音を分ける部品を消しています…（数十秒かかることがあります）');
  $('suBarIn').style.width = '100%'; $('suBarIn').classList.add('busy'); $('suRunMsg').textContent = '';
  const tick = async () => {
    let j;
    try { j = await call('GET', `/api/job?id=${id}`); } catch (e) { setTimeout(tick, 1500); return; }
    if (j.state === 'running') { setTimeout(tick, 700); return; }
    RM = null;
    ST = await call('GET', '/api/setup/status');
    render();
    $('suSepNote').textContent = j.state === 'done' ? t('su.rm.done', '音を分ける部品を消しました')
      : tf('su.rm.fail', '消せませんでした: {err}', {err: String(j.log || '').trim().split('\n').slice(-1)[0]});
    if (!(ST.sep.ok && ST.sep.kind === 'dev')) loadPlan();
  };
  tick();
}

function resumeText(r) {   // sep_install.check の resume（stage・label・downloaded_bytes・download_bytes）→ 字（th が囲む）
  if (!r) return '';
  const got = r.downloaded_bytes, all = r.download_bytes;
  const dl = all ? tf('su.resume.dl', '・ダウンロード済み {got} / {all}', {got: gb(got || 0), all: gb(all)}) : '';
  return tf('su.resume.where', '（次の段: {stage}{dl}）', {stage: r.label || r.stage || '', dl});
}

function gpuLine(g) {
  if (!g) return '';
  if (!g.nvidia) return th('su.gpu.none', 'NVIDIA のグラフィックボードが見つからないので、CPU 版をインストールします。');
  const name = g.name || 'NVIDIA';
  return GPU(g.variant) ? th('su.gpu.ok', 'この PC のグラフィックボード: {b}{name}{/b} → GPU 版が使えます（おすすめ）', {name})
    : th('su.gpu.old', 'この PC のグラフィックボード: {b}{name}{/b} → グラフィックボードのドライバーが古いので、CPU 版をすすめます（ドライバーを新しくすると GPU 版が使えます）', {name});
}

function renderSep() {
  if (!ST) return;
  const s = ST.sep, running = !!JOB || !!RM, um = updMode(s);
  mark('suSepMark', s.ok);
  if (s.ok && um === 'recommended') { $('suSepMark').textContent = '●'; $('suSepMark').className = 'suMark rec'; }   // 使えるがおすすめの更新あり
  const warn = (s.warnings || []).map(w => `<p class="bad">${th('su.note', '注意: {text}', {text: w})}</p>`).join('');
  const where = [VTEXT(s.variant), ...(s.shared ? [] : [s.dir || '']), ...(s.installed_at ? [date(s.installed_at)] : [])].join(SEP());   // 共通の部品の置き場は下の知らせ（textContent）
  const inst = th('su.sep.installed', 'インストール済み（{where}）', {where});
  $('suSepState').innerHTML = (s.ok
    ? `<p>✓ ${s.kind === 'dev' ? th('su.sep.dev', '開発用の環境（.venv-sep）を使用中') : inst}${
        s.kind === 'pack' && !REINSTALL && !running ? ` <button id="suReinstall">${th('su.sep.reinstallOpen', 'インストールし直す…')}</button>` : ''}${
        s.kind === 'pack' && !running ? ` <button id="suRemove">${th('su.rm.open', '部品を消す…')}</button>` : ''}</p>`
    : um ? `<p>${inst}</p>`   // 何を直すかは下の更新の欄
    : (s.missing || []).length && (s.kind || s.pending) ? `<p class="bad">${th('su.sep.missing', '足りない物: {list}', {list: s.missing.join(SEP())})}${
        !s.ok && s.kind !== 'pack' && s.pending && !running ? ` <button id="suRemove">${th('su.rm.openHalf', 'ダウンロード済みの物を消す…')}</button>` : ''}</p>` : '') + warn;
  renderShare(s);
  const rb = $('suRemove'); if (rb) rb.onclick = () => askShared('remove', removeGo);
  renderUpd(s, um);
  $('suSepSetup').hidden = (s.ok && (s.kind === 'dev' || !REINSTALL)) || running || (!!um && !REINSTALL);   // インストール済みなら畳む（押した時だけ開く）
  const ri = $('suReinstall'); if (ri) ri.onclick = () => { REINSTALL = true; renderSep(); };
  $('suRun').hidden = !running;
  $('suStop').hidden = !!RM;   // 消している間は止めない（消し終わってから返る）
  $('suSepPathRow').hidden = !!s.shared;   // NLM と共通の部品＝インストール先は選べない（その部品を更新・入れ替える）
  const P = PLAN, g = P && P.gpu;
  $('suGpu').innerHTML = gpuLine(g);
  $('suGpu').title = g && g.why ? g.why : '';
  const opts = !g ? [] : g.nvidia ? [GPU(g.variant) ? g.variant : 'cu128', 'cpu'] : ['cpu'];
  $('suVariants').innerHTML = opts.map(v => `<label class="suVar${v === VARIANT ? ' on' : ''}"><input type="radio" name="suVar" value="${v}"${v === VARIANT ? ' checked' : ''}>
    <b>${esc(VTEXT(v))}${g && v === g.variant ? th('su.recommended', '（おすすめ）') : ''}</b><span class="sub">${esc(VSUB(v))}</span></label>`).join('');
  $('suVariants').querySelectorAll('input').forEach(r => { r.onchange = () => { VARIANT = r.value; loadPlan(); }; });
  $('suItems').innerHTML = P ? `<tr><th>${th('su.items.what', 'ダウンロードする物')}</th><th>${th('su.items.use', '何に使うか')}</th><th>${th('su.items.src', 'ダウンロード元')}</th><th class="num">${th('su.colDl', 'ダウンロード')}</th><th class="num">${th('su.items.size', '展開後')}</th></tr>` +
    P.items.filter(it => it.key !== 'python').map(it => { const [name, what] = itemText(it);   // Python はダウンロードしない＝一覧に出さない（2026-11-03 利用者）
      return `<tr><td>${esc(name)}</td><td>${esc(what)}</td><td class="suSrc">${it.download ? esc(it.source || '') : th('su.items.copy', 'アプリの中からコピー')}</td>
      <td class="num">${it.download ? gb(it.download) : esc(DASH())}</td><td class="num">${gb(it.install)}</td></tr>`; }).join('') : '';
  const ngSet = P && P.ng_set && P.ng_set.length ? P.ng_set : null;   // インストールする組の中の使ってはいけない版＝アプリの更新が要る
  const enough = P ? P.enough !== false && !(P.problems || []).length && !ngSet : true;
  const peak = P ? (P.peak_bytes || (P.download_bytes || 0) + (P.install_bytes || 0)) : 0;
  $('suNotice').className = 'suNotice' + (P && !enough ? ' bad' : '');
  $('suNotice').innerHTML = P ? `${ngSet ? `<div class="bad">${th('su.plan.ng', '{b}アプリの更新が必要です{/b}: このアプリの版がインストールする部品に、使ってはいけない版があります （{list}）。アプリを新しい版に更新してからインストールしてください。',
      {list: ngSet.map(x => `${x.name} ${x.version}`).join(SEP()) + (ST.ng && ST.ng.why ? SEP() + ST.ng.why : '')})}
      <button id="suPlanApp">${th('su.upd.appGo', 'アプリの更新を確かめる')}</button></div>` : ''}<b>${th('su.plan.check', 'インストールの前に確かめてください')}</b>
    <div>${th('su.plan.dl', 'ダウンロードする量: {b}約 {size}{/b}', {size: gb(P.download_bytes)})}${P.estimated ? th('su.plan.est', '（見積もり）') : ''}</div>
    <div>${th('su.plan.size', 'インストール後に使う容量: {b}約 {size}{/b}{sub}（インストール中は、ダウンロードした物も一時的に置くので最大 約 {peak}）{/sub}', {size: gb(P.install_bytes), peak: gb(peak)})}</div>
    <div>${th('su.plan.dir', 'インストール先: {b}{dir}{/b}', {dir: DIR_SLOT()})}</div>
    <div>${th('su.plan.free', 'そのドライブの空き容量: {b}{size}{/b}', {size: gb(P.free_bytes)})}${P.enough !== false ? '' : th('su.plan.short', '（足りません。別のドライブを選ぶか、空きを作ってください）')}</div>
    ${[...(P.problems || []).map(x => `<div class="bad">${esc(x)}</div>`), ...(P.warnings || []).map(x => `<div class="bad">${th('su.note', '注意: {text}', {text: x})}</div>`)].join('')}
    <div class="sub">${th('su.plan.src', 'ダウンロード元は PyTorch・PyPI（Python の部品の公式の配布サイト）・Hugging Face（学習済みモデルの公式の配布サイト）です。 インストールした後は、インターネットにつながっていなくても動きます。途中で止めても、次は続きからダウンロードします。')}</div>`
    : `<span class="${PLAN_ERR ? 'bad' : 'sub'}">${esc(PLAN_ERR || t('su.plan.loading', 'ダウンロードの量を調べています…'))}</span>`;
  if (P) fillDirs($('suNotice'), P.dir);
  const pa = $('suPlanApp'); if (pa) pa.onclick = () => { close(); update.openCheck(); };
  const resume = !s.ok && s.pending;
  $('suInstall').textContent = resume ? t('su.installResume', '続きからインストールする') : s.ok ? t('su.reinstall', 'インストールし直す')
    : tf('su.installDl', 'インストールする（約 {size} をダウンロード）', {size: P ? gb(P.download_bytes) : '?'});
  $('suInstall').disabled = !P || !enough || !ST.work.ok;
  if (!ST.work.ok) $('suSepNote').textContent = t('su.sep.workFirst', '先に作業フォルダを決めてください');
}

// ---- インストール（入っているパックの更新も同じ＝違う部品だけダウンロードして入れ替える） ----
async function install(variant, dir, noteId = 'suSepNote') {
  try {
    const r = await call('POST', '/api/setup/install', {dir, variant});
    watch(r.id);
  } catch (e) { $(noteId).textContent = e.message; }
}

function watch(id) {
  JOB = {id}; renderSep();
  clearTimeout(timer);
  const tick = async () => {
    let j;
    try { j = await call('GET', `/api/job?id=${id}`); } catch (e) { timer = setTimeout(tick, 1500); return; }
    const p = j.progress || {};
    $('suRunLabel').textContent = (p.steps && p.step ? `${p.step} / ${p.steps.length || p.steps}: ` : '') + (p.label || p.stage || t('su.run.prep', '準備しています…'));
    const pct = p.total ? Math.min(100, 100 * (p.done || 0) / p.total) : null;
    $('suBarIn').style.width = pct == null ? '100%' : pct.toFixed(1) + '%';
    $('suBarIn').classList.toggle('busy', pct == null);
    $('suRunMsg').textContent = [p.msg, p.total > 1e6 ? `${gb(p.done)} / ${gb(p.total)}` : '', pct != null ? `${Math.floor(pct)}%` : ''].filter(Boolean).join(SEP());
    topButton(p);
    if (j.state === 'running') { timer = setTimeout(tick, 700); return; }
    JOB = null;
    ST = await call('GET', '/api/setup/status');
    render();
    const done = j.state === 'done' ? t('su.run.done', 'インストールが終わりました')
      : j.cancelled ? t('su.run.paused', '一時停止しました（「続きから」で再開できます）')
      : tf('su.run.fail', '失敗しました: {err}', {err: String(j.log || '').trim().split('\n').slice(-1)[0]});
    $('suSepNote').textContent = done;
    const un = $('suUpdNote'); if (un) un.textContent = done;
    if (A && j.state === 'done') A.status(tf('su.run.status', '音を分ける部品: {msg}', {msg: done}));
  };
  tick();
}

async function stop() {
  if (!JOB) return;
  try { await call('POST', '/api/job/cancel', {id: JOB.id}); } catch (e) { $('suRunMsg').textContent = e.message; }
}

async function finish() {
  try { ST = await call('POST', '/api/setup/done', {}); close(); if (A) A.status(t('su.started', '準備ができました。「＋ 曲を取り込む」から始めてください')); }
  catch (e) { $('suFootMsg').textContent = e.message; }
}

// ---- 言語（6. の欄・app/langpack.py・作り物の #sutest でも本物の様子を読む＝読むだけ） ----
const OPEN_KEY = 'anp-open-setup';   // 言語を切り替えて読み込み直した後も、この欄を開く（sessionStorage）
async function loadLang() {
  try { LANG = await api('GET', '/api/lang'); } catch (e) { LANG = null; msg('suLangMsg', e.message, true); }
  renderLang();
}

const langName = it => it.name || it.code;
// パックが読めない訳（automap/i18n.parse の error の記号）→ 使う人の言葉
const errText = e => ({'too-big': t('su.lang.errBig', 'ファイルが大きすぎる'), 'not-json': t('su.lang.errJson', '中身が JSON の形でない'),
  'not-object': t('su.lang.errShape', '言語パックの形でない'), unreadable: t('su.lang.errRead', 'ファイルを読めない')})[e] || e;   // 言語の名前はその言語の字のまま（パックの lang.name・日本語は「日本語」）

function renderLang() {
  const sel = $('suLangSel'); if (!sel) return;
  const L = LANG;
  if (!L) { sel.replaceChildren(); $('suLangList').innerHTML = ''; return; }
  const by = Object.fromEntries(L.list.map(it => [it.code, it]));
  const osName = by[L.os] ? langName(by[L.os]) : L.os;
  const opts = [['auto', tf('su.lang.auto', '自動（Windows の表示言語: {name}）', {name: osName})],
    ...L.list.map(it => [it.code, it.code === 'ja' ? langName(it) : it.translated < it.total
      ? tf('su.lang.optPart', '{name}（{n}／{total} を訳した）', {name: langName(it), n: it.translated, total: it.total}) : langName(it)])];
  sel.replaceChildren(...opts.map(([v, text]) => new Option(text, v)));
  sel.value = L.setting === 'auto' || !by[L.setting] ? 'auto' : L.setting;
  const cur = by[L.lang];
  $('suLangNow').textContent = L.env ? tf('su.lang.env', '今は {name}（環境変数 AUTOMAP_LANG で決めています）', {name: cur ? langName(cur) : L.lang})
    : tf('su.lang.now', '今の言語: {name}', {name: cur ? langName(cur) : L.lang});
  const where = it => it.code === 'ja' ? t('su.lang.code', '標準（アプリの元の文）') : it.bundled && it.user ? t('su.lang.both', '同梱＋インストールした物（重ねて使う）')
    : it.bundled ? t('su.lang.bundled', 'アプリに同梱') : t('su.lang.user', 'インストールした物');
  $('suLangList').innerHTML = `<tr><th>${th('su.lang.colName', '言語')}</th><th>${th('su.lang.colFile', 'ファイル')}</th><th class="num">${th('su.lang.colN', '訳した数／全部')}</th>`
    + `<th>${th('su.lang.colBy', '作者')}</th><th>${th('su.lang.colWhere', '場所')}</th></tr>`
    + L.list.map(it => `<tr${it.code === L.lang ? ' class="on"' : ''}><td data-i18n-skip>${esc(langName(it))}</td><td>${it.code === 'ja' ? '' : esc(it.code + '.json')}</td>`
      + `<td class="num">${it.translated.toLocaleString()} / ${it.total.toLocaleString()}</td><td>${esc(it.author || '')}${it.for ? ` <span class="sub">${th('su.lang.for', '（{ver} 向け）', {ver: it.for})}</span>` : ''}</td>`
      + `<td>${esc(where(it))}${it.problems ? ` <span class="bad">${th('su.lang.dropped', '使えない訳 {n} 個を読み飛ばし', {n: it.problems})}</span>` : ''}`
      + `${it.error ? ` <span class="bad">${th('su.lang.broken', '読めないパックがあります（{why}）', {why: errText(it.error)})}</span>` : ''}</td></tr>`).join('');
}

function reloadTo() {   // 言語を切り替えた＝画面を読み込み直す（この欄を開いたまま）
  try { sessionStorage.setItem(OPEN_KEY, 'lang'); } catch (_) {}
  location.reload();
}

async function chooseLang(code) {
  try {
    LANG = await api('POST', '/api/lang/set', {lang: code});
    if (A && A.saveWork) { try { await A.saveWork(); } catch (_) {} }
    reloadTo();
  } catch (e) { msg('suLangMsg', e.message, true); renderLang(); }
}

async function installLang() {
  msg('suLangMsg', '');
  try {
    const r = await api('POST', '/api/lang/pick', {});
    if (!r.path) return;
    const got = await api('POST', '/api/lang/install', {path: r.path});
    LANG = got.status || LANG; renderLang();
    showAsk(got);
  } catch (e) { msg('suLangMsg', e.message, true); }
}

function showAsk(got) {   // インストールした後に「この言語に切り替えますか」と聞く
  const box = $('suLangAsk');
  box.hidden = false;
  box.innerHTML = `<div>${th('su.lang.installed', '「{name}」（{lang}）をインストールしました（訳した数 {n}／全部 {total}）。', {name: got.name, lang: got.code, n: got.translated, total: got.total})}`
    + `${got.replaced ? ' ' + th('su.lang.replaced', '前の同じ言語のパックと置き換えました。') : ''}`
    + `${got.problems ? ' ' + th('su.lang.droppedN', '使えない訳 {n} 個は読み飛ばします（形が違う・使えない記号を含む）。', {n: got.problems}) : ''}</div>`
    + `<div class="suRow suActs"><b class="suLangQ">${th('su.lang.ask', 'この言語に切り替えますか？（画面を読み込み直します）')}</b>`
    + `<button id="suLangNo">${th('su.lang.no', '今はしない')}</button><button id="suLangYes" class="main">${th('su.lang.yes', '切り替える')}</button></div>`;
  $('suLangNo').onclick = () => { box.hidden = true; };
  $('suLangYes').onclick = () => chooseLang(got.code);
}

async function openLangDir() {
  try { const r = await api('POST', '/api/lang/open', {}); msg('suLangMsg', tf('su.lang.opened', 'フォルダを開きました: {dir}', {dir: r.dir})); }
  catch (e) { msg('suLangMsg', e.message, true); }
}

async function writeTemplate() {
  try {
    const r = await api('POST', '/api/lang/template', {code: LANG ? LANG.lang : null});
    msg('suLangMsg', tf('su.lang.tplDone', 'ひな形を書き出しました: {path}（訳す文 {n} 個）。訳したら、ファイルの名前を言語を表す名前（例 ko.json）に変えてからインストールします', {path: r.path, n: r.keys}));
  } catch (e) { msg('suLangMsg', e.message, true); }
}

// ---- 開く・閉じる・上の列のボタン ----
export async function open() {
  if (!$('suDlg')) build();
  $('suDlg').style.display = 'flex';
  loadLang();
  if (!ST) ST = await call('GET', '/api/setup/status');
  render();
  if (ST.running && !JOB) watch(ST.running);
  if (ST.removing && !RM) watchRemove(ST.removing);
  if (!(ST.sep.ok && ST.sep.kind === 'dev')) loadPlan();
}

function close() { if ($('suDlg')) $('suDlg').style.display = 'none'; }

function topButton(p) {
  const b = $('setupBtn'); if (!b || !ST) return;
  const rec = ST.ready && !JOB && updMode(ST.sep) === 'recommended';   // 使えるが、おすすめの更新がある＝小さな印
  b.classList.toggle('suWarn', !ST.ready);
  b.classList.toggle('suRec', rec);
  b.textContent = JOB ? tf('su.top.installing', 'インストール中 {pct}', {pct: p && p.total ? Math.floor(100 * (p.done || 0) / p.total) + '%' : '…'})
    : ST.ready ? t('top.setup', '準備と設定') : t('su.top.notReady', '⚠ 準備が足りない');
  if (rec) { const d = document.createElement('span'); d.className = 'suDot'; d.setAttribute('aria-hidden', 'true'); b.appendChild(d); }
  b.title = !ST.ready ? t('su.top.missT', '足りない物があります（押すと準備の窓が開きます）')
    : rec ? t('su.top.recT', '音を分ける部品に、おすすめの更新があります（今のままでも使えます・押すと準備の窓が開きます）')
    : t('top.setupT', '準備と設定（作業フォルダ・音を分ける部品・★を測る部品・型のライブラリ・NLM の場所・言語）');
}

// 起動のたびに揃っているかを確かめ、足りなければ（初回・部品が消えた・インストールが途中で止まった・使ってはいけない版・古すぎる版）
// 窓を出す。おすすめの更新だけの時は窓を出さず、上の列の印と下の列の一言（起動して 1 回だけ）。言語を切り替えて読み込み直した後は言語の欄を開く
export async function check() {
  try { ST = await call('GET', '/api/setup/status'); } catch (e) { return null; }
  topButton();
  let reopen = null;
  try { reopen = sessionStorage.getItem(OPEN_KEY); sessionStorage.removeItem(OPEN_KEY); } catch (_) {}
  // URL の # に nosetup（確かめの撮影・tools/i18n/screen.py が付ける）＝足りない物があっても窓を自動では開かない（合言葉のある URL だけ・key.js）
  const noAuto = /[#&]nosetup(?=&|$)/.test(location.hash) && !reopen;
  if ((ST.need_setup || ST.running || reopen) && !noAuto) await open();
  else if ($('suDlg') && $('suDlg').style.display === 'flex') render();
  if (reopen === 'lang' && $('suLang')) $('suLang').scrollIntoView({block: 'start'});
  if (!ST.need_setup && updMode(ST.sep) === 'recommended' && !TOLD_REC && A) {
    TOLD_REC = true;
    A.status(t('su.recStatus', '音を分ける部品: おすすめの状態ではありません（今のままでも使えます・上の「準備と設定」から更新できます）'));
  }
  return ST;
}

// 「NLM で開く」を使えるか（準備の様子をまだ読んでいない時は止めない）
export function nlmOk() { return !ST || !ST.nlm || !!ST.nlm.ok; }
// 音を分ける部品の速さ（取り込みの時間の目安・importer.js）: 'gpu'・'cpu'・null（分からない＝準備の様子をまだ読んでいない・開発の PC の .venv-sep）。
// 種類は app/setup.py の sep_state の variant（cu128・cu126＝GPU 版・cpu＝CPU 版・dev）
export function sepSpeed() {
  const v = ST && ST.sep && ST.sep.ok ? ST.sep.variant : null;
  return v === 'cpu' ? 'cpu' : v && v !== 'dev' ? 'gpu' : null;
}

export function init(app) {
  A = app;
  const b = $('setupBtn'); if (b) b.onclick = () => open();
  // アプリの更新の確かめで、使ってはいけない版（音を分ける部品）の控えが変わった＝準備を確かめ直す（必須になれば窓を出す）
  update.onChecked(j => { if (j && j.ng_changed && !FAKE) check(); });
}

// ---- 確かめ（#sutest=first|resume|running|ok|dev|move|rec|must|appng|planng|nobox|lang[&lang][&langask]）----
// 作り物の答え（下の states・plans）はサーバーの答えの写し。本物の道でサーバーが訳して返す字（T・道具の文をキーで訳し直す app/setup.py の _tr）は、
// 本物と同じキー・同じ既定の文で引く（英語の画面で作り物だけ日本語が残らない・チュートリアルの画像に写る・2026-12-06）。
// 本物の道でも訳さない字（配布元の NG の理由＝update.json の日本語・場所・版の名前）はそのまま
const STAGE_DL = () => t('sep.stage.download', '部品をダウンロードする（PyTorch・Demucs ほか）');   // 本物は道具の段の名前（sep_install の TEXT）を app/setup.py の _tr が訳す
export async function selfTest(arg) {
  const [kind, ...opt] = String(arg || 'first').split('&');
  const work = {ok: true, dir: 'D:\\AutoNotePlotter', free: 412e9};
  const lib = {ok: true, dist: true, maps: 1600, made_at: '2026-11-09T08:00:00+00:00'};
  const box = {ok: true, bundled: true, dist: true, songs: 2211, rows: 1046195, made_at: '2026-11-28T15:00:00'};
  const rating = {ok: true, path: 'C:\\Program Files\\AutoNotePlotter\\parts\\nlm-rating\\nlm-rating.exe', version: '4.1.0', bundled: true};
  const base = {ready: false, setup_done: false, need_setup: true, distributed: true, default_work: 'C:\\Users\\me\\Documents\\AutoNotePlotter',
    default_sep: 'D:\\AutoNotePlotter\\parts\\separate', work, library: lib, box, rating, nlm: {path: null, ok: false}, running: null,
    sep: {ok: false, kind: null, missing: [t('sep.miss.notYet', 'まだインストールしていない')], pending: null}};
  const states = {
    first: {...base, work: {ok: false, dir: null, why: t('srv.setup.noWork', '作業フォルダがまだ決まっていません')}, default_sep: 'C:\\Users\\me\\Documents\\AutoNotePlotter\\parts\\separate'},
    resume: {...base, setup_done: true, sep: {ok: false, kind: null, dir: 'D:\\AutoNotePlotter\\parts\\separate', missing: [tf('sep.miss.parts', '部品が足りない: {list}', {list: 'PyTorch'})],
      pending: {dir: 'D:\\AutoNotePlotter\\parts\\separate', variant: 'cu128'}, resume: {stage: 'download', label: STAGE_DL(), downloaded_bytes: 1.2e9, download_bytes: 3.14e9}}},
    running: {...base, running: 'fake'},
    ok: {...base, ready: true, setup_done: true, need_setup: false, nlm: {path: 'C:\\NLM\\NonLinearMapper.exe', ok: true},
      sep: {ok: true, kind: 'pack', variant: 'cu128', dir: 'D:\\AutoNotePlotter\\parts\\separate', installed_at: '2026-11-03', missing: []}},
    dev: {...base, ready: true, setup_done: true, need_setup: false, work: {ok: true, dir: 'D:\\repo', dev: true, free: 900e9},
      rating: {ok: true, path: 'D:\\nlm-rating\\nlm-rating.exe', version: '4.1.0', bundled: false},
      sep: {ok: true, kind: 'dev', variant: 'dev', dir: 'D:\\repo\\.venv-sep', missing: []}, library: {ok: true, dist: false, path: 'D:\\lib\\library.sqlite'},
      box: {ok: true, bundled: false, dist: false, path: 'D:\\lib\\box_c8.sqlite', songs: 2211}},
  };
  // 手本の箱の表が無い（同梱の data フォルダから消えた・2026-11-28）
  states.nobox = {...states.ok, ready: false, need_setup: true, box: {ok: false, bundled: true,
    path: 'C:\\Program Files\\AutoNotePlotter\\data\\melody-box.sqlite', why: tf('srv.lib.box.none', '手本の箱の表が無い（{path}）', {path: 'C:\\Program Files\\AutoNotePlotter\\data\\melody-box.sqlite'})}};
  // 版の 2 段: おすすめ（違う版・最低の版以上）・必須（NG・古すぎる）・確かめた組そのものが NG（アプリの更新）・初めてのインストールの組が NG
  const pack = {kind: 'pack', variant: 'cu128', dir: 'D:\\AutoNotePlotter\\parts\\separate', installed_at: '2026-11-03', partial: true, rebuild: false, ng_set: [],
    app_update: false, ng_why: null};
  const ch = (name, label, have, want, why, size, min = null, fixable = true) => ({key: name, name, label, have, want, min, why, required: why !== 'diff', fixable, size});
  // 使ってはいけない版（NG）の理由は update.json の日本語と英語からサーバーが今の言語の方を返す（app/setup.py・app/update.why_lang＝日本語でない画面は英語）
  const WHY = (ja, en) => LANG_NOW() !== 'ja' ? en : ja;
  const NGWHY = WHY('ファイルを書く途中で止まると壊れる不具合', 'A bug that corrupts files when writing is interrupted');
  const GPUWHY = WHY('GPU 版で分けた音が無音になる不具合', 'A bug that makes sounds separated with the GPU version silent');
  states.rec = {...states.ok, sep: {...states.ok.sep, ...pack, ok: true, stage: 'recommended', missing: [], update_bytes: 2.84e9,
    changes: [ch('torch', 'PyTorch', '2.11.0+cu128', '2.12.1+cu128', 'diff', 2.81e9, '2.11.0'), ch('numpy', 'numpy', '2.5.4', '2.6.1', 'diff', 12.9e6, '2.5.4'),
      ch('einops', 'einops', '0.8.2', '0.8.3', 'diff', 66e3)]}};
  states.must = {...states.ok, ready: false, need_setup: true, ng: {why: NGWHY, at: '2026-11-03T09:12:00'}, sep: {...pack, ok: false, stage: 'required', ng_why: NGWHY,
    missing: [tf('sep.miss.ngWhy', '使ってはいけない版の部品が入っている: {list}（{why}）', {list: 'filelock 4.2.7', why: NGWHY}),
      tf('sep.miss.older', 'このアプリには古すぎる版の部品がある: {list}', {list: tf('sep.chg.older', '{label} {have}（{min} 以上が要る）', {label: 'Demucs', have: '4.0.1', min: '4.1.0'})})],
    update_bytes: 2.1e6, changes: [ch('filelock', 'filelock', '4.2.7', '4.2.9', 'ng', 165e3, '4.2.7'), ch('demucs', 'Demucs', '4.0.1', '4.1.0', 'older', 101e3, '4.1.0'),
      ch('einops', 'einops', '0.8.2', '0.8.3', 'diff', 66e3)]}};
  states.appng = {...states.ok, ready: false, need_setup: true, ng: {why: GPUWHY, at: '2026-11-03T09:12:00'},
    sep: {...pack, ok: false, stage: 'required', app_update: true, ng_why: GPUWHY, ng_set: [{key: 'torch-cu128', name: 'torch', version: '2.11.0+cu128'}],
      missing: [tf('sep.miss.ng', '使ってはいけない版の部品が入っている: {list}', {list: 'PyTorch 2.11.0+cu128'}),
        t('sep.miss.appUpdate', 'このアプリの版がインストールする部品が使ってはいけない版（部品をインストールし直しても直らない）＝アプリを更新してください')],
      update_bytes: 2.77e9, changes: [ch('torch-cu128', 'PyTorch', '2.11.0+cu128', '2.11.0+cu128', 'ng', 2.77e9, '2.11.0', false)]}};
  states.planng = {...states.first, work, ng: {why: GPUWHY, at: '2026-11-03T09:12:00'}};
  // NLM と共通の部品（2026-12-13）: NLM で入れた部品を使っている・NLM が曲を分けている間
  states.nlm = {...states.ok, sep: {...states.ok.sep, dir: 'C:\\NLM\\plugins\\separator', variant: 'cpu', shared: {app: 'nlm', via: 'pointer'}, pointer_here: false,
    size: 1.04e9, busy: {other: null}}};
  states.busy = {...states.nlm, sep: {...states.nlm.sep, busy: {other: {app: 'nlm', what: 'separate'}}}};
  const gpu = {nvidia: true, name: 'NVIDIA GeForce RTX 4070 SUPER', driver: '581.57', variant: 'cu128',
    why: tf('sep.gpu.cu128', '{name} で分ける（4 分の曲で 1 分ほど）', {name: 'NVIDIA GeForce RTX 4070 SUPER'})};
  const plans = {
    cu128: {download_bytes: 3.14e9, install_bytes: 4.99e9, items: [['python', '', 0, 27e6], ['torch', 'https://download.pytorch.org/whl/cu128', 2.77e9, 4.43e9],
      ['libs', 'https://pypi.org/', 33e6, 199e6], ['pip', 'https://pypi.org/', 2e6, 0], ['weights', 'https://huggingface.co/adefossez/HTDemucs-ft', 336e6, 336e6]]},
    cpu: {download_bytes: 0.49e9, install_bytes: 1.04e9, items: [['python', '', 0, 27e6], ['torch', 'https://download.pytorch.org/whl/cpu', 116e6, 479e6],
      ['libs', 'https://pypi.org/', 33e6, 199e6], ['pip', 'https://pypi.org/', 2e6, 0], ['weights', 'https://huggingface.co/adefossez/HTDemucs-ft', 336e6, 336e6]]},
  };
  let st = states[kind === 'move' ? 'ok' : kind] || states.first;
  FAKE = kind === 'lang' ? null : {api: async (m, url, body) => {   // =lang は本物の様子（読むだけ）
    if (url.startsWith('/api/setup/status')) return st;
    if (url.startsWith('/api/setup/plan')) {
      const v = (url.match(/variant=(\w+)/) || [])[1] || gpu.variant, p = plans[v] || plans.cpu;
      const dir = decodeURIComponent((url.match(/dir=([^&]+)/) || [])[1] || '');
      return {dir, variant: v, gpu, estimated: false, free_bytes: 412e9, enough: true, download_bytes: p.download_bytes, install_bytes: p.install_bytes,
              items: p.items.map(([key, source, download, install]) => ({key, name: key, what: '', source, download, install})),
              ng_set: kind === 'planng' && v === 'cu128' ? [{key: 'torch-cu128', name: 'torch', version: '2.11.0+cu128'}] : []};
    }
    if (url.startsWith('/api/job')) return {state: 'running', progress: {stage: 'download', label: STAGE_DL(), done: 1.31e9, total: 3.14e9, msg: 'torch-2.11.0+cu128-cp314-cp314-win_amd64.whl', step: 2, steps: 6}};
    if (url === '/api/setup/settings') { st = {...st, work: {ok: true, dir: body.work_dir, free: 412e9}}; return st; }
    if (url.startsWith('/api/setup/move-plan')) return {old: 'D:\\AutoNotePlotter', new: 'E:\\AutoNotePlotter', bytes: 5.3e9, files: 2841, free: 2.4e12,
      same_drive: false, problems: [], warnings: [t('srv.move.closeNlm', 'NLM でこのアプリの曲を開いている時は、先に NLM を閉じてください（NLM が古い場所に保存してしまうため）')]};
    return {};
  }};
  ST = null;
  await open();
  if (kind === 'move') { $('suMoveOpen').click(); $('suMovePath').value = 'E:\\AutoNotePlotter'; await movePlan(); }
  await new Promise(r => setTimeout(r, 300));
  if (opt.includes('rmask') && $('suRemove')) $('suRemove').click();
  if (opt.includes('updask')) guardShared(() => {});
  if (opt.includes('langask')) showAsk({code: 'xx-test', name: 'Test (xx)', translated: 12, total: (LANG && LANG.list[0].total) || 0, replaced: false, problems: 1});
  if (opt.includes('lang') || opt.includes('langask') || kind === 'lang') { await new Promise(r => setTimeout(r, 200)); $('suLang').scrollIntoView({block: 'start'}); }
  // &langpick=記号＝言語の選びを本物の操作と同じに変える（設定に書いて読み込み直す＝写しの場所の確かめだけで使う）
  const pickTo = (location.hash.match(/[#&]langpick=([A-Za-z0-9_-]+)/) || [])[1];   // main.js は最初の = の後ろしか渡さない＝URL から読む
  if (pickTo) { $('suLangSel').value = pickTo; $('suLangSel').dispatchEvent(new Event('change')); return 'langpick'; }
  const out = document.createElement('pre'); out.id = 'sutestOut'; out.style.display = 'none'; out.setAttribute('data-i18n-skip', '');
  out.textContent = [`kind=${kind}`, `head=${$('suHeadSub').textContent}`, `alert=${$('suAlert').hidden ? '' : $('suAlert').textContent}`,
    `install=${$('suInstall').textContent} disabled=${$('suInstall').disabled}`, `foot=${$('suFootMsg').textContent}`,
    `notice=${$('suNotice').textContent.replace(/\s+/g, ' ').trim()}`, `top=${($('setupBtn') || {}).textContent} class=${($('setupBtn') || {}).className}`,
    `upd=${$('suUpd').hidden ? '' : $('suUpd').textContent.replace(/\s+/g, ' ').trim()}`, `setupHidden=${$('suSepSetup').hidden}`,
    `share=${$('suSepShare').hidden ? '' : $('suSepShare').textContent}`, `ask=${$('suAsk').hidden ? '' : $('suAsk').textContent}`, `pathHidden=${$('suSepPathRow').hidden}`,
    `lang=${LANG ? LANG.lang : '-'} langSel=${$('suLangSel').value} langList=${LANG ? LANG.list.map(x => `${x.code}:${x.translated}/${x.total}`).join(',') : '-'}`].join('\n');
  document.body.appendChild(out);
  return out.textContent;
}
