// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 曲のテンポ（拍の目盛り）を一定にするか、揺れに合わせるか（2026-12-28 利用者・app/tempogrid.py・docs/アプリ仕様.md 29 節）。
// - picker(el, 見つかった物, opt): 「一定」と「揺れに合わせる」を、曲に重ねたクリック音で聞き比べて選ぶ欄。取り込みの窓（importer.js）と下の窓が使う。
// - 上の目盛りの見出しの列のボタン（#bpmBtn・「BPM 129」）: 押すと、調べる・聞き比べる・替える窓。揺れが見つかったのにまだ選んでいない曲は橙。
// 替える時は、サーバーが拍を付け直した後（/api/tempo/switch の作業）に、曲を開き直して基準の難易度の全部を作り直す（いつもの作り直し＝やめる・
// 報告・履歴も同じ）。自動では替えない。
import {$, S, api, askJob, css, fmt, on, emit, beatOf, bpmAt, diffText, saveWork, lsGet, lsSet} from './store.js';
import * as player from './player.js';
import {t, tf, th} from './i18n.js';   // 画面の字（docs/開発メモ/多言語.md・キーの頭 tp.）

let A = null;                                        // main.js から渡された口
const DG = {el: null, pick: null, busy: false, timer: 0, gen: false};
let CUR = null;                                      // 出ている聞き比べの欄（Space で鳴らす・止める＝main.js の space()）
/** Space が押された: 聞き比べの欄が見えていれば鳴らす・止める → 受け取ったか（窓が開いている間は裏の再生に渡さない） */
export function space() { if (CUR && CUR.visible()) { CUR.toggle(); return true; } return !!DG.el; }
const ST = {file: null, v: null, seq: 0};            // 今の曲の様子（/api/tempo）
const num = v => (Math.round(v * 10) / 10).toString();
const keyed = u => (window.anpUrl ? window.anpUrl(u) : u);

/** 目盛りの一言: 一定＝「BPM 129」・変わる曲＝「BPM 121.7〜134.3」 */
const flatText = f => tf('tp.bpm', 'BPM {bpm}', {bpm: num(f.bpm)});
const warpText = w => tf('tp.bpmRange', 'BPM {lo}〜{hi}', {lo: num(w.lo), hi: num(w.hi)});

// ずれの点（8 秒ごとの区切りの中央）→ その区切りの終わり（最後の区切りは曲の終わりまで＝automap/tempo_find.offsets）
const endOf = c => 2 * c - Math.floor(c / 8) * 8;

const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const VOL = {music: ['automap-tpmus', 0.7], click: ['automap-tpclk', 0.8]};   // 聞き比べの音量（画面の覚えの名前と初めの値・0〜1）
const volOf = k => { const v = lsGet(VOL[k][0], VOL[k][1]); return typeof v === 'number' && v >= 0 && v <= 1 ? v : VOL[k][1]; };

/** 聞き比べの音: 曲を丸ごと読んで（AudioBuffer）クリックと同じ時計（AudioContext）で鳴らす＝曲とクリックの間がずれない・音量を別々に変えられる
 *  （<audio> の再生位置は 10ms ほどの段で進むので、30ms の違いを耳で決めるのに向かない）。c＝{music: 音の場所, beats: {flat, warp}＝拍の時刻}・
 *  end()＝曲の終わりまで鳴らした。→ {load(): 読み終わりを待つ, dur(), pos(), playing(), play(位置, 選び), pause(), use(選び), vol(名前, 値), free()} */
function mixer(c, dur0, end) {
  const M = {ctx: null, buf: null, src: null, bus: null, t0: 0, at: 0, i: 0, sel: 'warp', timer: 0, dead: false, gain: {}, ac: new AbortController()};
  const dur = () => (M.buf ? M.buf.duration : dur0), pos = () => (M.src ? Math.max(0, Math.min(dur(), M.ctx.currentTime - M.t0)) : M.at);
  async function load() {
    const r = await fetch(keyed(c.music), {signal: M.ac.signal}); if (!r.ok) throw new Error(r.statusText || String(r.status));
    const raw = await r.arrayBuffer(); if (M.dead) return;
    const ctx = M.ctx = new AudioContext(dur0 > 900 ? {sampleRate: 22050} : {});   // 15 分より長い曲は、読んだ音の大きさを抑える
    const lim = ctx.createDynamicsCompressor(); lim.threshold.value = -2; lim.knee.value = 0; lim.ratio.value = 20; lim.attack.value = 0.001; lim.release.value = 0.05;
    lim.connect(ctx.destination);   // 両方を上げても割れないように
    for (const k in VOL) { M.gain[k] = ctx.createGain(); M.gain[k].gain.value = volOf(k); M.gain[k].connect(lim); }
    const buf = await ctx.decodeAudioData(raw); if (!M.dead) M.buf = buf;
  }
  function tone(at, bar) {   // 拍の時刻ちょうどから鳴る（小節の頭は高い音）
    const o = M.ctx.createOscillator(), g = M.ctx.createGain(); o.frequency.value = bar ? 2000 : 1000;
    g.gain.setValueAtTime(bar ? 1 : 0.8, at); g.gain.exponentialRampToValueAtTime(0.004, at + 0.05); o.connect(g).connect(M.bus); o.start(at); o.stop(at + 0.06);
  }
  function rebus() { if (M.bus) M.bus.disconnect(); M.bus = M.ctx.createGain(); M.bus.connect(M.gain.click); }   // 予約したクリックを取り消す
  function seekBeat(s) { const b = c.beats[M.sel]; M.i = b.findIndex(x => x >= s - 0.002); if (M.i < 0) M.i = b.length; }
  function sched() {   // 1.5 秒先までのクリックを予約する
    if (!M.src) return;
    const b = c.beats[M.sel], to = M.ctx.currentTime + 1.5;
    for (; M.i < b.length && M.t0 + b[M.i] < to; M.i++) if (b[M.i] >= 0) tone(Math.max(M.t0 + b[M.i], M.ctx.currentTime), M.i % 4 === 0);
  }
  function pause() { if (!M.src) return; M.at = pos(); M.src.onended = null; M.src.stop(); M.src.disconnect(); M.src = null; clearInterval(M.timer); rebus(); }
  function play(at, sel) {
    if (!M.buf) return;
    pause(); M.sel = sel; M.ctx.resume(); rebus();
    const s = M.src = M.ctx.createBufferSource(); s.buffer = M.buf; s.connect(M.gain.music);
    const t = M.ctx.currentTime + 0.06; M.t0 = t - at; s.start(t, at);
    s.onended = () => { pause(); M.at = 0; end(); };
    seekBeat(at); sched(); M.timer = setInterval(sched, 200);
  }
  return {load, dur, pos, play, pause, playing: () => !!M.src, seek: s => { M.at = s; if (M.src) play(s, M.sel); },
    use: k => { M.sel = k; if (M.src) { rebus(); seekBeat(pos()); sched(); } },   // 曲は続けたまま、クリックだけ替える
    vol: (k, x) => { if (M.gain[k]) M.gain[k].gain.setTargetAtTime(x, M.ctx.currentTime, 0.01); },
    free: () => { pause(); M.dead = true; M.ac.abort(); M.buf = null; if (M.ctx) M.ctx.close().catch(() => {}); }};
}

/** 聞き比べて選ぶ欄。v＝/api/tempo の found（verdict が 'parts' の物）・opt.sel＝初めの選び（'flat'・'warp'）・opt.onChange(選び)。
 *  → {get(): 選び, stop(): 音を止めて片付ける} */
export function picker(el, v, opt = {}) {
  const P = {sel: opt.sel || 'warp', dead: false, raf: 0, ready: false, hover: null}, worst = v.worst;
  const mx = mixer(v.clicks || {}, v.off.length ? endOf(v.off[v.off.length - 1][0]) : 1, () => tick());
  const vol = (k, name) => `<label class="tpVol"><span>${name}</span><input type="range" min="0" max="100" value="${Math.round(volOf(k) * 100)}" data-v="${k}"></label>`;
  el.classList.add('tpPick');
  el.innerHTML = `<div class="tpWhy">${worst ? th('tp.why', '1 つの BPM のままだと、拍と曲が一番ずれる所（{at} ごろ）で {ms} ミリ秒ずれます。', {at: mmss(worst[0]), ms: Math.abs(worst[1])}) : ''}
      ${th('tp.listen', '曲に重ねたクリック音を聞いて、曲と合っている方を選んでください（高い音が小節の頭）。')}
      ${v.rough ? `<div class="tpRough">${th('tp.rough', '速さの変わり方が大きい曲です。前奏や静かな所は合わないことがあるので、何か所か聞いてみてください。')}</div>` : ''}</div>
    <canvas class="tpWave" title="${th('tp.waveT', '1 つの BPM の拍が、曲の拍からどれだけずれるか（押すとその所から聞く）')}"></canvas>
    <div class="tpCards"><button type="button" class="tpCard" data-k="flat"><b>${th('tp.flat', '一定のテンポ')}</b><span>${flatText(v.flat)}</span></button>
      <button type="button" class="tpCard" data-k="warp"><b>${th('tp.warp', '揺れに合わせる')}</b><span>${warpText(v.warp)}</span></button></div>
    <div class="tpPlay"><button type="button" class="tpGo"></button><button type="button" class="tpWorst">${th('tp.toWorst', '一番ずれる所から聞く')}</button>
      <input type="range" class="tpSeek" min="0" max="1000" value="0"><span class="tpAt"></span></div>
    <div class="tpVols">${vol('music', th('tp.volMusic', '曲の音量'))}${vol('click', th('tp.volClick', 'クリックの音量'))}<span class="tpNote sub"></span></div>`;
  const q = s => el.querySelector(s), cv = q('.tpWave'), go = q('.tpGo'), seek = q('.tpSeek');
  const dur = mx.dur, now = mx.pos, playing = mx.playing;
  function draw() {   // ずれのグラフと、下に時刻の目盛り（一番ずれる所は橙の字）
    const d = window.devicePixelRatio || 1, W = cv.clientWidth, HH = cv.clientHeight; if (!W || !HH) return;
    if (cv.width !== Math.round(W * d) || cv.height !== Math.round(HH * d)) { cv.width = Math.round(W * d); cv.height = Math.round(HH * d); }
    const g = cv.getContext('2d'); g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, W, HH);
    const fs = Math.max(11, parseFloat(getComputedStyle(cv).fontSize) * 0.8), H = HH - fs - 7;   // H＝グラフの下の端
    const top = Math.max(60, ...v.off.map(o => Math.abs(o[1]))) * 1.15, X = s => s / dur() * W, Y = ms => H / 2 - ms / top * H / 2;
    g.fillStyle = css('--accent-soft'); g.fillRect(0, Y(30), W, Y(-30) - Y(30));   // ±30ms＝合っているとみてよい幅
    g.font = `${fs}px sans-serif`; g.textBaseline = 'top';
    const label = (s, x) => { const w = g.measureText(s).width, a = Math.max(2, Math.min(W - w - 2, x - w / 2)); g.fillText(s, a, H + 4); return [a - 6, a + w + 6]; };
    let used = [-9, -9];
    if (worst) {
      const x = X(worst[0]); g.strokeStyle = g.fillStyle = css('--accent2'); g.lineWidth = 1; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); g.setLineDash([]);
      used = label(mmss(worst[0]), x);
    }
    const step = [5, 10, 15, 30, 60, 120, 300, 600, 1200].find(s => X(s) >= g.measureText('00:00').width + 22) || 3600;
    for (let s = 0; s <= dur(); s += step) {
      const x = X(s), w = g.measureText(mmss(s)).width; g.strokeStyle = css('--gridBar'); g.lineWidth = 1; g.beginPath(); g.moveTo(x, H - 4); g.lineTo(x, H + 2); g.stroke();
      const a = Math.max(2, Math.min(W - w - 2, x - w / 2)); if (a + w < used[0] || a > used[1]) { g.fillStyle = css('--textdim'); g.fillText(mmss(s), a, H + 4); }
    }
    g.strokeStyle = css('--gridBar'); g.lineWidth = 1; g.beginPath(); g.moveTo(0, H / 2); g.lineTo(W, H / 2); g.moveTo(0, H); g.lineTo(W, H); g.stroke();
    g.strokeStyle = css('--accent2'); g.lineWidth = 2; g.beginPath(); let last = null;
    v.off.forEach(([s, ms]) => { if (last != null && Math.abs(ms - last) < top) g.lineTo(X(s), Y(ms)); else g.moveTo(X(s), Y(ms)); last = ms; }); g.stroke();
    g.fillStyle = css('--textdim'); g.fillText(tf('tp.ms', '{ms} ミリ秒', {ms: Math.round(top)}), 4, 2);
    g.fillStyle = css('--head'); g.fillRect(X(now()) - 1, 0, 2, H);
    if (P.hover != null) {   // マウスの所の時刻
      const s = mmss(P.hover), x = X(P.hover), w = g.measureText(s).width, a = x + w + 14 > W ? x - w - 12 : x + 4;
      g.fillStyle = css('--textdim'); g.fillRect(x, 0, 1, H); g.fillStyle = css('--panel'); g.fillRect(a, 2, w + 8, fs + 5); g.fillStyle = css('--text'); g.fillText(s, a + 4, 5);
    }
  }
  function tick() {
    if (P.dead) return;
    seek.value = Math.round(now() / dur() * 1000); q('.tpAt').textContent = `${fmt(now())} / ${fmt(dur())}`;
    go.textContent = playing() ? t('tp.stop', '■ 止める') : t('tp.play', '▶ 聞く');
    draw(); cancelAnimationFrame(P.raf);
    if (playing()) P.raf = requestAnimationFrame(tick);
  }
  const jump = s => { mx.seek(Math.max(0, Math.min(dur() - 0.1, s))); tick(); };
  const play = () => { if (player.P && player.P.playing) player.toggle(); mx.play(now(), P.sel); tick(); };
  const stop = () => { mx.pause(); tick(); };
  function pick(k, tell = true) {   // 鳴らしている間に替えると、曲はそのまま続き、クリックだけが替わる
    if (k !== P.sel) { P.sel = k; mx.use(k); }
    el.querySelectorAll('.tpCard').forEach(b => { b.classList.toggle('on', b.dataset.k === k); b.setAttribute('aria-pressed', b.dataset.k === k); });
    tick(); if (tell && opt.onChange) opt.onChange(k);
  }
  const able = () => { go.disabled = seek.disabled = q('.tpWorst').disabled = !P.ready; };
  el.querySelectorAll('.tpCard').forEach(b => { b.onclick = () => pick(b.dataset.k); });
  el.querySelectorAll('.tpVol input').forEach(r => { r.oninput = () => { mx.vol(r.dataset.v, r.value / 100); lsSet(VOL[r.dataset.v][0], r.value / 100); }; });
  go.onclick = () => (playing() ? stop() : play());
  seek.oninput = () => jump(seek.value / 1000 * dur());
  const at = e => Math.max(0, Math.min(dur(), e.offsetX / cv.clientWidth * dur()));
  cv.onclick = e => { if (P.ready) jump(at(e)); };
  cv.onmousemove = e => { P.hover = at(e); if (!playing()) draw(); };
  cv.onmouseleave = () => { P.hover = null; if (!playing()) draw(); };
  q('.tpWorst').onclick = () => { jump((worst ? worst[0] : 0) - 5); if (!playing()) play(); };
  q('.tpWorst').hidden = !worst;
  able(); pick(P.sel, false); requestAnimationFrame(tick);
  if (v.clicks) {
    q('.tpNote').textContent = t('tp.loading', '音を読み込んでいます…');
    mx.load().then(() => { if (P.dead) return; P.ready = true; q('.tpNote').textContent = ''; able(); tick(); })
      .catch(e => { if (!P.dead) { q('.tpNote').textContent = tf('tp.loadFail', '音を読み込めませんでした: {err}', {err: e.message}); q('.tpNote').classList.add('tpBad'); } });
  }
  const ro = new ResizeObserver(() => { if (!P.dead && !playing()) draw(); }); ro.observe(cv);
  const me = {get: () => P.sel, toggle: () => { if (!go.disabled) go.onclick(); }, visible: () => cv.offsetParent !== null, state: () => ({ready: P.ready, playing: playing(), pos: now()}),
    stop: () => { mx.free(); P.dead = true; ro.disconnect(); cancelAnimationFrame(P.raf); if (CUR === me) CUR = null; }};
  return CUR = me;
}

// ---- 上のボタン ----
function label() {
  const b = $('bpmBtn'); if (!b) return;
  const s = S.songs.find(q => q.song === S.song), why = !S.D ? t('tail.noSong', '曲を開いてください') : !(s && s.app_exists)
    ? t('srv.tempo.noFile', '結果のファイルがまだ無い曲のテンポは変えられません（先に作り直してください）') : DG.gen ? t('tail.busy', '作り直し・展開をしている間は変えられません') : '';
  const warn = !!(ST.v && ST.file === S.file && ST.v.notice);
  b.disabled = !!why; b.classList.toggle('warn', warn); b.classList.toggle('warp', !!(S.D && S.D.tp));
  if (S.D) b.textContent = (warn ? '⚠ ' : '') + tf('tp.bpm', 'BPM {bpm}', {bpm: num(S.D.tp ? bpmAt(beatOf(S.t)) : S.D.bpm)});
  b.title = why || (warn ? t('tp.btnWarnT', 'テンポが揺れている曲です。押すと、揺れに合わせた拍に替えられます')
    : S.D.tp ? t('tp.btnWarpT', 'テンポの揺れに合わせてあります（数字は今の位置の BPM）。押すと、一定のテンポに戻せます') : t('tp.btnT', '曲のテンポ。途中で音とずれていく曲は、押してテンポの揺れを調べられます'));
}
async function refresh() {   // 開いている曲の様子（揺れが見つかったのに選んでいないか）を聞く
  const my = ++ST.seq, file = S.file; label(); if (!file) return;
  try { const v = await api('GET', '/api/tempo?file=' + encodeURIComponent(file)); if (my === ST.seq && S.file === file) { ST.file = file; ST.v = v; label(); } } catch (e) {}
}

// ---- 窓 ----
export const isOpen = () => !!DG.el;
function close() { if (DG.busy) return; clearTimeout(DG.timer); if (DG.pick) DG.pick.stop(); DG.pick = null; if (DG.el) DG.el.remove(); DG.el = null; }
function shell() {
  const d = document.createElement('div'); d.className = 'modal tempo'; d.id = 'tempoDlg'; d.style.display = 'flex';
  d.innerHTML = `<div class="dlg tempoDlg" role="dialog" aria-modal="true" aria-labelledby="tpTitle"><div class="dlgHead"><b id="tpTitle">${th('tp.title', '曲のテンポ')}</b><button id="tpClose">${th('ui.close', '閉じる')}</button></div>
    <div class="tpBody" id="tpBody"></div></div>`;
  document.body.appendChild(d); DG.el = d;
  d.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Escape') close(); });
  d.addEventListener('mousedown', e => { if (e.target === d) close(); });
  $('tpClose').onclick = close; $('tpClose').focus();
}
export async function open() {
  if (DG.el || !S.file || $('bpmBtn').disabled) return;
  try { await refresh(); if (ST.v && ST.file === S.file) { shell(); view(ST.v); } } catch (e) { A.status(e.message, true); }
}
/** 替えると何が起きるか（消える物は無い・手で直した所は残る） */
function movesHTML(m) {
  const kept = [m.edited ? th('tp.m.edited', 'NLM で直した所 {n}', {n: m.edited}) : '', m.fixed ? th('tp.m.fixed', '「固定」 {n}', {n: m.fixed}) : '', m.user ? th('tp.m.user', '自分で足したクリップ {n}', {n: m.user}) : ''].filter(Boolean);
  const li = [th('tp.m.remake', '自動で作った {diff} のノーツは、全部作り直します。', {diff: diffText(S.D.base)}),
    kept.length ? th('tp.m.kept', '残して、曲の同じ所へ動かす物: {list}。', {list: kept.join(t('ui.sep', '・'))}) : '',
    m.ranges ? th('tp.m.ranges', '付けた指示 {n} 個・量のライン・マーカーも、曲の同じ所へ動かします（近い小節の頭にそろえます）。', {n: m.ranges}) : th('tp.m.marks', '量のラインとマーカーも、曲の同じ所へ動かします（近い小節の頭にそろえます）。'),
    m.others.length ? th('tp.m.others', '{list} のノーツは、曲の同じ所へ動かすだけです。替えた後に「難易度を展開」で作り直すのをおすすめします。', {list: m.others.join(t('ui.sep', '・'))}) : '',
    m.lights ? th('tp.m.lights', 'ライト {n} 個も、曲の同じ所へ動かします。', {n: m.lights}) : '',
    th('tp.m.back', '今の譜面は「履歴」に控えるので、いつでも戻せます。')].filter(Boolean);
  return `<div class="tpMoves"><b>${th('tp.m.head', '替えると')}</b><ul>${li.map(x => `<li>${x}</li>`).join('')}</ul></div>`;
}
function view(v) {
  const b = $('tpBody'), n = v.now, f = v.found; if (DG.pick) { DG.pick.stop(); DG.pick = null; }
  const isNow = n.kind === 'flat' ? th('tp.nowFlat', '今は一定のテンポです（BPM {bpm}）。', {bpm: num(n.bpm)})
    : n.ours ? th('tp.nowWarp', '今はテンポの揺れに合わせてあります（BPM {lo}〜{hi}）。', {lo: num(n.lo), hi: num(n.hi)})
    : th('tp.nowNlm', '今は、NLM で付けたテンポの変化（{n} か所）で作っています。', {n: n.n});
  const foot = (...bs) => `<div class="tpFoot"><span class="sub" id="tpMsg"></span>${bs.join('')}</div>`;
  if (!v.ok) { b.innerHTML = `<p>${isNow}</p><p class="tpBad" id="tpBad"></p>`; $('tpBad').textContent = v.why; return; }
  if (!f || (f.verdict === 'parts' && !f.clicks)) {   // まだ調べていない（調べてあって聞き比べの音だけ無い時は、続けて作る）
    b.innerHTML = `<p>${isNow}</p><p>${th('tp.lookHelp', 'ライブ録音や、クリックに合わせずに録った曲は、途中から拍と曲がずれることがあります。曲を調べて、揺れに合わせた拍を作れるか確かめます（10 秒ほど）。')}</p>` + foot(`<button id="tpLook" class="main">${th('tp.look', 'テンポの揺れを調べる')}</button>`);
    $('tpLook').onclick = look; if (f) look();
    return;
  }
  if (f.verdict !== 'parts') { b.innerHTML = `<p>${isNow}</p><p>${th('tp.none', '調べました。テンポはほぼ一定で、今の拍のままで合っています。')}</p>`; return; }
  b.innerHTML = `<p>${isNow}</p><div id="tpPicker"></div><div id="tpWhat"></div>` + foot(`<button id="tpNo"></button>`, `<button id="tpGo" class="main"></button>`);
  const at = n.kind === 'warp' && n.ours ? 'warp' : n.kind === 'flat' ? 'flat' : null;
  const show = k => {
    const same = k === at; $('tpWhat').innerHTML = same ? '' : movesHTML(v.moves);
    $('tpGo').textContent = same ? (k === 'flat' ? t('tp.keepFlat', '一定のまま使う') : t('tp.keepWarp', 'このまま使う')) : k === 'warp' ? t('tp.goWarp', '揺れに合わせて作り直す') : t('tp.goFlat', '一定に戻して作り直す');
    $('tpNo').textContent = t('ui.cancel', 'やめる'); $('tpNo').hidden = same;
  };
  DG.pick = picker($('tpPicker'), f, {sel: at === 'warp' ? 'warp' : v.notice ? 'warp' : at || 'warp', onChange: show});
  show(DG.pick.get());
  $('tpNo').onclick = close;
  $('tpGo').onclick = () => { const k = DG.pick.get(); if (k !== at) return change(k); if (k === 'flat') api('POST', '/api/tempo/keep', {file: S.file}).then(r => { ST.v = r; label(); }).catch(() => {}); close(); };
}
/** 作業を待つ（窓の下に進み具合） → 終わった作業 */
async function wait(id) {
  for (;;) {
    await new Promise(r => { DG.timer = setTimeout(r, 500); });
    const j = await askJob(id), m = $('tpMsg');
    if (m) m.textContent = `${(j.steps || [])[j.step] || ''}… ${tf('ui.seconds', '{n} 秒', {n: Math.round(j.took ?? (Date.now() / 1000 - j.started))})}`;
    if (j.state !== 'running') { if (j.state !== 'done') throw new Error((j.log || '').trim().split('\n').pop()); return j; }
  }
}
function lock(on_) { DG.busy = on_; if (DG.el) DG.el.querySelectorAll('button,input').forEach(b => { b.disabled = on_; }); emit('generating', on_); }
async function look() {
  if (DG.busy) return;
  lock(true);
  try { await wait((await api('POST', '/api/tempo/look', {file: S.file})).id); }
  catch (e) { lock(false); if ($('tpMsg')) $('tpMsg').textContent = tf('tp.lookFail', '調べられませんでした: {err}', {err: e.message}); return; }
  lock(false); await refresh(); if (DG.el && ST.v) { ST.v = {...ST.v, notice: false}; view(ST.v); label(); }
}
async function change(to) {
  if (DG.busy) return;
  if (DG.pick) DG.pick.stop();
  await saveWork(); lock(true);   // 付けたばかりの指示も一緒に動かす。終わるまで触らせない（前の拍のまま保存すると、付け直した拍が消える）
  const song = S.song;
  try { await wait((await api('POST', '/api/tempo/switch', {file: S.file, to})).id); }
  catch (e) { lock(false); if ($('tpMsg')) $('tpMsg').textContent = tf('tp.changeFail', '替えられませんでした: {err}', {err: e.message}); return; }
  lock(false); close();
  S.file = null;   // 開き直す（画面が持っている前の拍の作業ファイルを保存させない）
  try { await A.openSong(song); emit('regenerateAll'); } catch (e) { A.status(e.message, true); }
}

export function init(app) {
  A = app;
  $('bpmBtn').onclick = () => { $('bpmBtn').blur(); open(); };
  // 窓が出ている間、窓の外に届いたキーは裏へ渡さない（作業の間はボタンを止める＝焦点が窓の外へ出て、Delete・Ctrl+Z が裏の指示に届く＝前の拍の
  // まま保存してしまう）。Esc はどこに焦点があっても閉じる（作業の間は閉じない）
  addEventListener('keydown', e => {
    if (!DG.el || (!DG.busy && DG.el.contains(e.target))) return;
    e.preventDefault(); e.stopImmediatePropagation(); if (e.key === 'Escape') close();
  }, true);
  on('song', refresh); on('chart', refresh); on('frame', () => { if (S.D && S.D.tp) label(); });
  on('generating', v => { DG.gen = !!v; label(); });
  label();
}
/** 確かめ用（見えない Edge・写しの場所だけ）: #tempotest＝窓を開く・=look＝調べてから・=warp／=flat＝選んだ形 */
export async function selfTest(kind) {
  await open(); if (kind === 'look' && $('tpLook')) { await look(); }
  if (kind === 'warp' || kind === 'flat') { const c = document.querySelector(`.tpCard[data-k="${kind}"]`); if (c) c.click(); }
  document.title = 'tempotest ' + ($('tpBody') ? $('tpBody').textContent.replace(/\s+/g, ' ').slice(0, 300) : 'なし');
}
