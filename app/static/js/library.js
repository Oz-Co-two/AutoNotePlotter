// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 曲ごとの「量と難しさ」（app/library.py・2026-11-28 利用者・前の「ライブラリ」の窓）の画面。main.js が init(app) を呼ぶ。
// 上の列の「量と難しさ」→ 窓で振りにくさ（作業ファイルの place.tough・−2〜+3）と量の目安（作業ファイルの amount・自動／★の帯の中央値／
// 1秒のノーツを直接）を選ぶ。「決める」で作業ファイルに入れる（commit＝Ctrl+Z で戻せる・すぐ保存）。次の作り直しから効く。
// 型の範囲（くじが型を取るランク譜面の難易度・型の珍しさ）は振りにくさの段から決まる（automap/library_setting.TOUGH_TYPES・段の表の下の 2 行）。
// 前の年・難易度・型の頻度・外れの割合の欄と「テーマに使える型」の数・型が足りない時の了承の窓（ensureOk）は 2026-11-28 に除いた
// （利用者「難易度・型の頻度は振りにくさに組み込む・年の絞り込みは無くす・外れの割合は画面から外す」・docs/除いた物.md）。
// 欄（振りにくさ＋量の目安）は tunePanel で作る＝取り込みの基本設定の窓（importer.js）にも同じ物を置く。
import {$, api, S, on, commit, saveWork, undo, placeOf, SIGN} from './store.js';
import {t, tf, th, raw} from './i18n.js';

let A = null;          // main.js から渡された口
let INFO = null;       // GET /api/library（データベースが使えるか・振りにくさの段と表・量の目安の★の帯）
let PANEL = null;      // 窓の欄（tunePanel）
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

// 振りにくさ（2026-11-26・作業ファイルの place.tough・automap/library_setting.TOUGH_STEPS）: 段の一覧・名前はサーバーの 1 か所の定数（/api/library）
// 段の名前・説明の字は、読み込む前（INFO が無い時）の代わりだけここで持つ（ふだんはサーバーの今の言語の字＝/api/library）
const TOUGH0 = {steps: [-2, -1, 0, 1, 2, 3], tip: {}};
const TOUGH0_TEXT = () => ({'-2': t('lib.tough.m2', 'かなり素直'), '-1': t('lib.tough.m1', '素直'), '0': t('lib.tough.0', 'ふつう'),
                            '1': t('lib.tough.p1', '少し動く'), '2': t('lib.tough.p2', '動く'), '3': t('lib.tough.p3', 'よく動く')});
export const toughSteps = () => (INFO && INFO.tough_steps) || TOUGH0.steps;
export const toughName = v => ((INFO && INFO.tough_text) || TOUGH0_TEXT())[String(v)] || '';
export const toughTip = v => ((INFO && INFO.tough_tip) || TOUGH0.tip)[String(v)] || '';
export const toughText = v => `${v ? SIGN(v) : '0'} ${toughName(v)}`;   // 「+1 少し動く」「0 ふつう」
export const TOUGH_NOTE = t('lib.toughNote', '★はほとんど変わらない（変わるのは振りの曲がりと移動の大きさ）');
// 振りにくさ（作業ファイルの place）→ 字
export function placeShort(p) {
  p = placeOf(p);
  return tf('lib.placeShort', '振りにくさ {v}', {v: toughText((p && p.tough) || 0)});
}
// 振りにくさの段 → 型の集まりの短い説明（library_setting.types_text と同じ: 「Hard・Expert の譜面・もっと定番寄り」）。target＝展開の派生の
// 難易度（Hard 以下はその難易度までの易しい譜面の型も足す＝library_setting.tough_filters）
const DT = {Easy: 'Easy', Normal: 'Normal', Hard: 'Hard', Expert: 'Expert', ExpertPlus: 'Expert+'};
const DORDER = ['Easy', 'Normal', 'Hard', 'Expert', 'ExpertPlus'];
export function typesText(v, target = null) {
  const ty = INFO && INFO.tough_types && INFO.tough_types.steps[String(v)];
  if (!ty) return '';
  const low = (INFO.tough_types.low_diffs || []), ds = new Set(ty.diffs);
  if (low.includes(target)) low.filter(d => DORDER.indexOf(d) >= DORDER.indexOf(target)).forEach(d => ds.add(d));
  const rr = {'-2': () => t('lib.types.m2', 'もっと定番寄り'), '-1': () => t('lib.types.m1', '定番寄り'), '1': () => t('lib.types.p1', '珍しい型も'),
              '2': () => t('lib.types.p2', 'もっと珍しい型も')}[String(ty.lift)];
  const maps = tf('lib.types.maps', '{diffs} の譜面', {diffs: DORDER.filter(d => ds.has(d)).map(d => DT[d]).join(t('lib.types.dsep', '・'))});
  return [maps, rr ? rr() : ''].filter(Boolean).join(t('ui.sep', '・'));
}
// 振りにくさの段の表（2026-11-26 利用者「何が抜ける・何が入るかが段のボタンと対応付けて分かる表示」）: 列＝段（−2〜+3・段のボタンと同じ並び）・
// 行＝置き方の種類・升＝段 0 との違い（字と色の種類 less・base・more・off・on）。表の中身はサーバーの 1 か所（/api/library の tough_guide）。
// 下に 2 行（2026-11-28・/api/library の tough_types＝型を取る譜面・型の珍しさ＝前の「難易度」「型の頻度」の欄を振りにくさに組み込んだ物）。
// cur＝選んでいる段（列を目立たせる・null＝どれも）・buttons＝見出しを段のボタンに（押すと data-t の段）・heads＝{段: 見出しの下の小さな字}
// （展開の窓＝その段を使う難易度）・note＝表の下の字
// 2026-11-27 利用者「個別に押せそうな見た目をしている」→ 説明の表の見た目に（行ごと・升ごとの調整は作らない・docs/方針.md 6.43）:
// 押せるのは見出しの段のボタンだけ。升は字だけ（地・角丸・太字・升ごとの枠をやめた）で、印と色は library.css が付ける（減らす ▼ 青み・
// 増やす／入る ▲ 橙・段 0 と同じ「ふつう」は「—」に見せて字は読み上げ用に残す＝升の字は表の中身のまま）。選んでいる段（展開の窓は
// その段で作る難易度がある段＝use）の列は、見出しから表の下まで続く薄い帯（列の全部の升に on・use）。ボタンの行と表の間に小見出しの行（tgCap）
export function toughTable({cur = null, buttons = false, heads = null, note = ''} = {}) {
  const g = INFO && INFO.tough_guide, ty = INFO && INFO.tough_types, st = toughSteps();
  const cls = v => (v === cur ? ' on' : '') + (heads && heads[v] ? ' use' : '');
  const head = st.map(v => `<th class="tgStep${cls(v)}">${buttons ? `<button data-t="${v}" class="${v === cur ? 'on' : ''}" title="${esc(toughTip(v))}">${esc(toughText(v))}</button>`
      : `<span title="${esc(toughTip(v))}">${esc(toughText(v))}</span>`}${v === 0 ? `<small>${th('lib.tg.base', '基準')}</small>` : ''}${heads && heads[v] ? `<small class="tgUse">${esc(heads[v])}</small>` : ''}</th>`).join('');
  const cap = (name, sub) => `<tr class="tgCap"><th class="tgName">${name}<small>${sub}</small></th>${st.map(v => `<td class="${cls(v).trim()}"></td>`).join('')}</tr>`;   // name・sub は th の字
  const row = r => `<tr><th class="tgName" title="${esc(r.tip)}">${esc(r.name)}</th>` + st.map(v => {
    const c = r.cells[String(v)] || ['base', t('lib.g.same', 'ふつう'), ''];
    return `<td class="tg-${c[0]}${cls(v)}" title="${esc(c[2] || r.tip)}">${c[0] === 'base' ? `<span class="tgSame">${esc(c[1])}</span>` : esc(c[1])}</td>`; }).join('') + '</tr>';
  const rows = g ? g.rows.map(row).join('') : '';
  const trows = ty && ty.rows && ty.rows.length ? cap(th('lib.tg.types', '型の集まり'), th('lib.tg.typesSub', 'くじが型を取る譜面・段 0＝Expert と Expert+・年は全部'))
    + ty.rows.map(row).join('') : '';
  return `<table class="tgTbl"><thead><tr><th class="tgCorner"></th>${head}</tr></thead><tbody>${cap(th('lib.tg.changes', 'この段で変わること'), th('lib.tg.changesSub', '段 0 との違い・見るだけ'))}${rows}${trows}</tbody></table>`
    + (note ? `<div class="sub tgNote">${note}</div>` : '');
}
// 量の目安 → 短い説明（null＝自動・library_use.amount_short と同じ）
export function amountShort(a) {
  if (!a) return t('ui.auto', '自動');
  if (a.mode === 'nps') return tf('lib.amt.nps', '1秒 {n}', {n: (+a.nps).toFixed(1)});
  const s = a.stars || [];
  return s[0] <= 0 ? `★〜${s[1]}` : `★${s[0]}〜${s[1]}`;
}

// 型の出どころの言い方（2026-11-16: ScoreSaber だけのランク譜面も入ったデータベースは「BeatLeader＋ScoreSaber」・/api/library の ss）
export function srcText(info) {
  return info && info.ss ? t('lib.src.ss', 'BeatLeader のランク譜面＋BeatLeader に無い ScoreSaber のランク譜面') : t('lib.src.bl', 'BeatLeader のランク譜面');
}

// GET /api/library を読み直す（取り込みの基本設定の窓も使う）→ INFO
export async function libraryInfo() {
  INFO = await api('GET', '/api/library');
  button();
  return INFO;
}

// 上の列のボタン「量と難しさ」: 字は量と振りにくさ（0 以外）だけ（上の列を 1 段に収める・2026-11-09 利用者）・説明はマウスを乗せた時（title）
export const BTN = t('lib.btn', '量と難しさ');
function button() {
  const b = $('libBtn'); if (!b) return;
  const am = S.W && S.W.amount, tg = (placeOf(S.W && S.W.place) || {}).tough || 0;
  b.textContent = BTN + (am ? tf('lib.btnAmt', '・量 {v}', {v: amountShort(am)}) : '') + (tg ? tf('lib.btnTough', '・振り {v}', {v: SIGN(tg)}) : '');
  const noBox = INFO && INFO.box && !INFO.box.ok;   // 手本の箱の表が使えない（2026-11-28）も作り直しが止まる
  const bad = INFO && (!INFO.available || noBox);
  b.classList.toggle('libBad', !!bad);
  b.classList.toggle('libDb', !bad);
  const v = {btn: BTN, amount: amountShort(am), place: placeShort(S.W && S.W.place)};
  b.title = (INFO ? tf('lib.btnTTypes', '{btn}: 量の目安 {amount}・{place}・型は {types}', Object.assign(v, {types: typesText(tg)}))
                  : tf('lib.btnT', '{btn}: 量の目安 {amount}・{place}', v)) + '\n' +
    (INFO && !INFO.available ? tf('lib.btnNoDb', '型のデータベースが使えない（{err}）＝作り直しは止まる（「準備と設定」で型のライブラリを確かめる）', {err: INFO.error})
     : noBox ? tf('lib.btnNoBox', '手本の箱の表が使えない（{why}）＝作り直しは止まる（「準備と設定」で確かめる）', {why: INFO.box.why || ''})
     : tf('lib.btnAbout', 'この曲の量の目安と振りにくさ（型は {src}の型のデータベースから・振りにくさの段で決まる・押すと変えられる）', {src: srcText(INFO)}));
}

// ---- 欄（窓の中身・取り込みの基本設定の窓＝importer.js でも使う） ----
// tunePanel(host, {prefix, now}) → {load(info, {amount, tough}), get() → {amount, tough}, set({amount, tough}), valid(), focusBad()}。
// prefix＝欄の要素の id の頭（量と難しさの窓は 'lib'＝前からの id・取り込みの窓は 'imp'＝同じページで重ならない）。
// now＝() => Promise<{n, nps, stars}>（今の譜面の量・★＝量の目安の比べに出す・無ければ比べない＝取り込みの最初の譜面）
export function tunePanel(host, {prefix = 'lib', now = null} = {}) {
  const p = prefix, q = k => host.querySelector('#' + p + k);
  let I = null, TG = 0, AM = {mode: 'auto'}, NOW = {};
  host.classList.add('libPick');
  host.innerHTML = `<div id="${p}Db" class="libNote"></div>
    <div class="libTune">
      <div class="libAmtHead"><b>${th('ui.tough', '振りにくさ')}</b><span class="sub">${th('lib.tough.headSub', '振りの曲がりと移動の大きさ・型を取る譜面と型の珍しさ（段のボタンで選ぶ・下の表は段 0 との違い）')}</span></div>
      <div id="${p}Tough" class="tgWrap"></div>
      <span class="sub" id="${p}ToughNote"></span>
    </div>
    <div class="libAmt">
      <div class="libAmtHead"><b>${th('ui.amount', '量の目安')}</b><span class="sub">${th('lib.amt.headSub', '1秒のノーツの数（振りにくさを変えても量は変わらない）')}</span></div>
      <div class="libAmtNow" id="${p}AmtNow"></div>
      <label class="libMode"><input type="radio" name="${p}AmtMode" value="auto"><span>${th('lib.amt.modeAuto', '{b}自動{/b}（曲から拾った打点の量のまま）')}</span></label>
      <label class="libMode"><input type="radio" name="${p}AmtMode" value="band"><span>${th('lib.amt.modeBand', '{b}★の帯に合わせる{/b}（その帯の人の譜面の中央値）')}</span></label>
      <div class="seg libAmtBands" id="${p}AmtBands"></div>
      <label class="libMode"><input type="radio" name="${p}AmtMode" value="nps"><span><b>${th('lib.amt.modeNps', '1秒のノーツを直接')}</b></span>
        <input type="number" class="libAmtNps" id="${p}AmtNps" min="1" max="16" step="0.1"><span class="sub">${th('ui.notes', 'ノーツ')}</span></label>
      <div class="libAmtCmp" id="${p}AmtCmp"></div>
    </div>`;
  const NPS_MIN = () => (I && I.nps_range ? I.nps_range[0] : 1), NPS_MAX = () => (I && I.nps_range ? I.nps_range[1] : 16);
  const bandsOf = () => (I && I.amount_bands) || [];
  const fromAmount = a => !a ? {mode: 'auto'} : a.mode === 'nps' ? {mode: 'nps', nps: +a.nps} : {mode: 'band', stars: [...a.stars]};
  function toAmount() {   // 欄の状態 → 作業ファイルの amount（null＝自動＝今のまま）。形は library_use.amount_of と同じ
    if (AM.mode === 'band' && AM.stars) return {mode: 'band', stars: [...AM.stars]};
    if (AM.mode === 'nps' && isFinite(AM.nps) && AM.nps >= NPS_MIN() && AM.nps <= NPS_MAX()) return {mode: 'nps', nps: Math.round(AM.nps * 100) / 100};
    return null;
  }
  function nearBand() {   // 今の量に一番近い帯（帯を初めて選ぶ時）
    const bs = bandsOf(); if (!bs.length) return [4, 6];
    const v = NOW.nps || 4; return [...bs.reduce((a, b) => Math.abs(b.nps - v) < Math.abs(a.nps - v) ? b : a).stars];
  }
  function amountTarget(a) {   // amount → [1秒のノーツ, 説明] か null
    if (!a) return null;
    if (a.mode === 'nps') return [a.nps, t('lib.amt.direct', '直接')];
    const b = bandsOf().find(b => same(b.stars, a.stars));
    return b ? [b.nps, b.diffs ? tf('lib.amt.bandMed', '★{band} の人の譜面 {n} 難易度の中央値', {band: b.name, n: b.diffs})
                              : tf('lib.amt.bandRef', '★{band} の人の譜面の中央値（参考の値）', {band: b.name})] : null;
  }
  function renderTough() {
    const ok = I.available;
    const bx = I.box;   // 手本の箱の表（app/setup.py の box_state・2026-11-28・設定で切った off は出さない）
    q('Db').innerHTML = (ok ? th('lib.db.ok', '型のデータベース: 使える（作った日 {date}・{src}）', {date: (I.built_at || '').slice(0, 10), src: srcText(I)})
      : th('lib.db.ng', '{bad}型のデータベースが使えない{/bad}（{err}）。この PC では作り直せない（型はランク譜面の 型のデータベースから作る・「準備と設定」で型のライブラリを確かめる）',
           {err: I.error}))
      + (!bx || bx.off ? '' : bx.ok ? '<br>' + th('lib.box.ok', '手本の箱の表: 使える（{songs}作った日 {date}{dev}）', {
          songs: bx.songs ? tf('lib.box.songs', 'ランク譜面 {n} 曲の置き方・', {n: (+bx.songs).toLocaleString()}) : '',
          date: String(bx.built_at || '').slice(0, 10), dev: bx.bundled ? '' : t('lib.box.dev', '・開発用の表')})
        : '<br>' + th('lib.box.ng', '{bad}手本の箱の表が使えない{/bad}（{why}）。この PC では作り直せない（「準備と設定」で確かめる）', {why: bx.why || ''}));
    const tq = q('Tough');
    tq.innerHTML = toughTable({cur: TG, buttons: true});
    tq.querySelectorAll('button[data-t]').forEach(b => b.onclick = () => { TG = +b.dataset.t; renderTough(); });
    q('ToughNote').innerHTML = th('lib.toughNoteLong', 'この曲の型: {b}{types}{/b}。表＝段ごとに段 0 から何が変わるか（表は説明だけ・「—」は段 0 と同じ・行の名前や升にマウスを乗せると説明）。{note}。展開の派生は易しい難易度ほど 1 段ずつ素直に（行で変えられる）',
      {types: typesText(TG), note: TOUGH_NOTE});
  }
  function renderAmount(setInput = true) {
    host.querySelectorAll(`input[name=${p}AmtMode]`).forEach(r => { r.checked = r.value === AM.mode; });
    const n = NOW.nps;
    q('AmtNow').innerHTML = !now ? th('lib.now.first', '最初の譜面はまだ無い（量の目安は作った後でも変えられる）')
      : n ? th('lib.now.cur', '今の譜面: {b}1秒 {nps}{/b} ノーツ（{n} ノーツ{stars}）',
               {nps: n.toFixed(2), n: NOW.n, stars: NOW.stars != null ? tf('lib.now.stars', '・★ {s}', {s: (+NOW.stars).toFixed(2)}) : ''})
      : th('lib.now.none', '今の譜面: まだ無い');
    const bs = bandsOf();
    q('AmtBands').innerHTML = bs.length ? bs.map((b, i) => `<button data-i="${i}" class="${AM.mode === 'band' && same(b.stars, AM.stars) ? 'on' : ''}"
        title="${b.diffs ? th('lib.band.tip', '★{band} の人の譜面（{n} 難易度・ランク譜面・2020 年以降・Expert／Expert+）の1秒のノーツの中央値', {band: b.name, n: b.diffs})
                         : th('lib.band.tipRef', '★{band} の人の譜面（参考の値・型のデータベースが使えない）の1秒のノーツの中央値', {band: b.name})}">★${esc(b.name)}<small>${b.nps.toFixed(1)}${n ? th('lib.band.times', '・{x} 倍', {x: (b.nps / n).toFixed(2)}) : ''}</small></button>`).join('')
      : `<span class="sub">${th('lib.band.none', '帯の中央値を読めなかった')}</span>`;
    q('AmtBands').querySelectorAll('button').forEach(b => b.onclick = () => { AM.mode = 'band'; AM.stars = [...bs[+b.dataset.i].stars]; renderAmount(); });
    q('AmtBands').classList.toggle('off', AM.mode !== 'band');
    if (setInput) q('AmtNps').value = AM.nps != null && isFinite(AM.nps) ? (+AM.nps).toFixed(1) : '';
    const tgt = amountTarget(toAmount());
    const bad = AM.mode === 'nps' && !toAmount();
    q('AmtCmp').innerHTML = bad ? `<span class="bad">${th('lib.cmp.bad', '1秒のノーツは {lo}〜{hi} で入れる', {lo: NPS_MIN(), hi: NPS_MAX()})}</span>`
      : !tgt ? th('lib.cmp.auto', '自動: 作り直しは曲から拾った打点の量のまま。')
      : th('lib.cmp.target', '目安 {b}1秒 {nps}{/b} ノーツ（{desc}）{ratio}。自動の打点を小節ごとに同じ倍率で足す・減らして合わせ、量のラインと区間の量 ±はこの量に対する割合で効く。', {
          nps: (+tgt[0]).toFixed(2), desc: tgt[1], ratio: n ? raw(th('lib.cmp.ratio', '＝今の譜面の {b}{x}{/b} 倍', {x: (tgt[0] / n).toFixed(2)})) : ''})
        + (n && tgt[0] / n > 1.6 ? `<br><span class="warnTxt">${th('lib.cmp.big', '大きく増やす: 拾える打点が足りない所は目安に届かない（報告に「目安 x に対して y」）。')}</span>` : '');
  }
  host.querySelectorAll(`input[name=${p}AmtMode]`).forEach(r => r.onchange = () => {
    AM.mode = r.value;
    if (AM.mode === 'band' && !AM.stars) AM.stars = nearBand();
    if (AM.mode === 'nps' && !AM.nps) AM.nps = +(NOW.nps || 4).toFixed(1);
    renderAmount();
  });
  q('AmtNps').oninput = () => { const v = parseFloat(q('AmtNps').value); if (isFinite(v)) { AM.nps = v; AM.mode = 'nps'; } renderAmount(false); };
  return {
    load(info, {amount = null, tough = 0} = {}) {
      I = info; TG = toughSteps().includes(tough) ? tough : 0; AM = fromAmount(amount); NOW = {};
      renderTough(); renderAmount();
      if (now) Promise.resolve(now()).then(v => { NOW = v || {}; renderAmount(false); }, () => {});
    },
    get: () => ({amount: toAmount(), tough: TG}),
    set({amount = null, tough = 0} = {}) { TG = tough; AM = fromAmount(amount); renderTough(); renderAmount(); },
    valid: () => !(AM.mode === 'nps' && !toAmount()),
    focusBad: () => q('AmtNps').focus(),
  };
}

function measureNow() {        // 今の譜面（帯「作った譜面」と同じ）: ノーツ ÷ 最初から最後のノーツまでの秒
  const ns = (S.D && S.D.notes) || [];
  if (ns.length < 2) return {n: ns.length, nps: null};
  let t0 = Infinity, t1 = -Infinity; ns.forEach(n => { t0 = Math.min(t0, n[0]); t1 = Math.max(t1, n[0]); });
  return {n: ns.length, nps: t1 > t0 ? ns.length / (t1 - t0) : null};
}
async function nowOf() {   // 今の譜面の量と★（★は測った答えがあればすぐ返る・無ければ少し待つ）
  const v = measureNow();
  try {
    const r = await api('GET', '/api/rating?wait=3&file=' + encodeURIComponent(S.file));
    if (r && r.state === 'done' && r.stars != null) v.stars = r.stars;
  } catch (e) {}
  return v;
}

function build() {
  const d = document.createElement('div');
  d.id = 'libDlg'; d.className = 'modal lib';
  d.innerHTML = `<div class="dlg">
  <div class="dlgHead"><b>${th('lib.btn', '量と難しさ')}</b><span class="sub" id="libSong"></span><button id="libClose">${th('ui.close', '閉じる')}</button></div>
  <div class="dlgBody">
    <div id="libPanel"></div>
    <div class="hint">${th('lib.hint', '決めると次の作り直しから効く（設定は作業ファイルに入る・Ctrl+Z で戻せる）。振りにくさは曲全体の基本（区間の指示「振りにくさ」で区間ごとに上げ下げできる・区間の指示「横の振り」「両手の向き」を付けた所はそちらが勝つ）。型の集まり（型を取る譜面・型の珍しさ）も振りにくさの段で決まる（区間の差では変わらない）。★はほとんど変わらない＝★を変えるのは量の目安。量を増やす時はまず拾う打点を増やし（半拍・1/4 拍の弱めの音・歌とドラムの両方）、両手も同じ割合で増やす（減らす時は両手の数は今のまま・区間ごとには区間の指示「両手」で増やす・減らす）。量のライン（50〜200%）と区間の量 ±は、目安で合わせた量に対する割合。')}</div>
    <div class="libFoot"><button id="libDefault" title="${th('lib.defaultT', '新しく取り込む曲の既定（量の目安 自動・振りにくさ 0）')}">${th('lib.default', '新しい曲の既定に戻す')}</button>
      <span class="libSpacer"></span><button id="libCancel">${th('ui.cancel', 'やめる')}</button><button id="libOk" class="main">${th('lib.ok', '決める')}</button></div>
  </div></div>`;
  document.body.appendChild(d);
  PANEL = tunePanel($('libPanel'), {prefix: 'lib', now: nowOf});
  d.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Escape') close(); });
  d.addEventListener('mousedown', e => { if (e.target === d) d.dataset.down = '1'; });
  d.addEventListener('click', e => { if (e.target === d && d.dataset.down === '1') close(); d.dataset.down = ''; });
  $('libClose').onclick = close; $('libCancel').onclick = close;
  $('libOk').onclick = decide;
  $('libDefault').onclick = () => PANEL.set({amount: null, tough: 0});
}

async function open() {
  if (!S.file) return;
  if (!$('libDlg')) build();
  try { await libraryInfo(); } catch (e) { A.status(tf('lib.readFail', '「{btn}」を読めなかった: {err}', {btn: BTN, err: e.message}), true); return; }
  $('libSong').textContent = tf('lib.songNow', '{song}・今は量の目安 {amount}・{place}', {song: S.song, amount: amountShort(S.W.amount), place: placeShort(S.W.place)});
  PANEL.load(INFO, {amount: S.W.amount || null, tough: (placeOf(S.W.place) || {}).tough || 0});
  $('libDlg').style.display = 'flex';
}
async function toughTest(v) {   // #libtest&tough=1: 振りにくさを選んで決める（作業ファイルに保存）→ Ctrl+Z で戻す（&keep なら戻さない）。結果を題名に
  const before = JSON.stringify(S.W.place);
  PANEL.set(Object.assign(PANEL.get(), {tough: v})); await decide();
  const mid = JSON.stringify(S.W.place), btn = $('libBtn').textContent, tip = $('libBtn').title.split('\n')[0];
  if (!/&keep/.test(location.hash)) { undo(); await saveWork(); }
  document.title = `libtest tough before=${before} mid=${mid} btn=${btn} tip=${tip} after=${JSON.stringify(S.W.place)} btn2=${$('libBtn').textContent}`;
}
async function undoTest() {   // #libtest&undo: 違う量の目安に決める → Ctrl+Z で戻す（結果を題名に・--dump-dom で読む）
  const before = JSON.stringify(S.W.amount || null);
  PANEL.set({amount: {mode: 'nps', nps: 4.5}, tough: (placeOf(S.W.place) || {}).tough || 0}); await decide();
  const mid = JSON.stringify(S.W.amount), btn1 = $('libBtn').textContent;
  undo();
  document.title = `libtest before=${before} mid=${mid} btn1=${btn1} after=${JSON.stringify(S.W.amount || null)} btn2=${$('libBtn').textContent}`;
}
function close() { if ($('libDlg')) $('libDlg').style.display = 'none'; }

async function decide() {
  if (!PANEL.valid()) { PANEL.focusBad(); return; }   // 範囲の外の数は決めない（窓を閉じない）
  const g = PANEL.get(), am = g.amount, pl = placeOf({tough: g.tough});
  close();
  const amSame = same(am, S.W.amount || null), plSame = same(pl, placeOf(S.W.place));
  if (amSame && plSame) { A.status(t('lib.same', '量の目安・振りにくさは変わっていない')); return; }
  commit(W => { W.amount = am; W.place = pl; });   // 1つの操作（Ctrl+Z で全部戻る）
  await saveWork();
  const v = {a: amountShort(am), g: toughText((pl && pl.tough) || 0)};
  A.status(amSame ? tf('lib.setTough', '振りにくさを「{g}」にした。次の作り直しから効く（Ctrl+Z で戻せる）', v)
           : plSame ? tf('lib.setAmount', '量の目安を「{a}」にした。次の作り直しから効く（Ctrl+Z で戻せる）', v)
           : tf('lib.setBoth', '量の目安を「{a}」・振りにくさを「{g}」にした。次の作り直しから効く（Ctrl+Z で戻せる）', v));
}

export function init(app) {
  A = app;
  libraryInfo().catch(() => {});
  if ($('libBtn')) $('libBtn').onclick = open;
  on('work', button);   // 曲を開いた・元に戻した・決めた時
  if (location.hash.startsWith('#libtest')) {   // 確かめ用（見えない Edge で窓を写す）: #libtest&song=曲名 でその曲を開いてから
    const m = decodeURIComponent(location.hash).match(/&song=([^&]+)/);
    on('work', () => {
      if (!S.D || $('libDlg')) return;
      if (m && S.song !== m[1] && S.songs.some(q => q.song === m[1])) { A.openSong(m[1]); return; }
      open().then(() => {
        if (/&undo/.test(location.hash)) setTimeout(undoTest, 1500);
        const tg = location.hash.match(/&tough=(-?\d)/);   // 振りにくさ: 選んで決める → Ctrl+Z（結果を題名に）
        if (tg) setTimeout(() => toughTest(+tg[1]), 1500);
        const am = decodeURIComponent(location.hash).match(/&amt=([^&]+)/);   // &amt=6,8（★の帯）・&amt=5.5（直接）: 量の目安を選んだ所を写す
        if (am) setTimeout(() => {
          const v = am[1].split(',').map(Number);
          PANEL.set({amount: v.length === 2 ? {mode: 'band', stars: v} : {mode: 'nps', nps: v[0]}, tough: PANEL.get().tough});
          document.title = `libtest amt=${JSON.stringify(PANEL.get().amount)}`;
        }, 800);
      });
    });
  }
}
