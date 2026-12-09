// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 多言語（ES modules の口）: 中身は js/i18n-boot.js（index.html の頭で先に読む＝window.anpI18n）。キーの決まり・包み方は docs/開発メモ/多言語.md。
//   import {t, tf, th} from './i18n.js';
//   el.textContent = t('su.close', '閉じる');                       // 字（textContent・title・placeholder・value）
//   el.textContent = tf('su.free', '空き容量 {n}', {n: gb(x)});      // 穴 {name}（字）
//   el.innerHTML = th('su.about.p1', '{b}ノーツの置き方{/b}は…');     // innerHTML に入れる所は必ず th（訳文と値をエスケープ・飾りは決まった印だけ）
// キーと既定の文は文字のまま書く（tools/i18n/langcheck.py が拾って lang/ja.json を作る・同じキーで違う既定の文は落とす）。
// 確かめ: URL の # に i18nscan（例 #sutest=ok&lang&i18nscan）→ 起動の後に、見えている字・title・placeholder のうち日本語を含む物を
//   <pre id="i18nscanOut">（JSON の行・--dump-dom で読む）と document.title に（英語の時に残った日本語を拾う）。
const FALLBACK = {   // i18n-boot.js を読めなかった時（日本語のまま動く）
  lang: 'ja', dict: {}, t: (k, d) => d,
  tf: (k, d, v) => d.replace(/\{([A-Za-z0-9_]+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m)),
  esc: s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])),
  raw: h => ({html: String(h)}), apply: () => {}, scan: () => [],
};
if (!window.anpI18n) {
  FALLBACK.th = (k, d, v) => FALLBACK.esc(d).replace(/\{(\/?[A-Za-z0-9_]+)\}/g, (m, n) => {
    const P = {b: 'b', i: 'i', small: 'small', code: 'code'};
    if (n === 'br') return '<br>';
    if (P[n]) return `<${P[n]}>`; if (n[0] === '/' && P[n.slice(1)]) return `</${P[n.slice(1)]}>`;
    if (n === 'sub' || n === 'bad' || n === 'ok') return `<span class="${n}">`; if (n === '/sub' || n === '/bad' || n === '/ok') return '</span>';
    return v && n in v ? (v[n] && v[n].html != null ? v[n].html : FALLBACK.esc(v[n])) : m;
  });
}
const I = window.anpI18n || FALLBACK;

export const lang = () => I.lang;
export const t = (key, def) => I.t(key, def);
export const tf = (key, def, vars) => I.tf(key, def, vars);
export const th = (key, def, vars) => I.th(key, def, vars);
export const raw = html => I.raw(html);
export const esc = s => I.esc(s);
export const apply = root => I.apply(root);
export const scan = root => I.scan(root);

// ---- 確かめの口（#…i18nscan） ----
if (/[#&]i18nscan/.test(location.hash)) {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  (async () => {
    for (let i = 0; i < 150; i++) {   // 起動が済む（anpBoot.done）・準備の窓の確かめ（#sutest）なら #sutestOut が出るまで（30 秒まで）
      const boot = !window.anpBoot || window.anpBoot.stage === 'done';
      const su = !location.hash.startsWith('#sutest') || document.getElementById('sutestOut');
      if (boot && su) break;
      await wait(200);
    }
    await wait(600);
    const sel = (location.hash.match(/i18nscan=([^&]+)/) || [])[1];
    const root = sel ? document.querySelector(decodeURIComponent(sel)) || document.body : document.body;
    const got = I.scan(root);
    const pre = document.createElement('pre');
    pre.id = 'i18nscanOut'; pre.style.display = 'none'; pre.setAttribute('data-i18n-skip', '');
    pre.textContent = [`lang=${I.lang} found=${got.length}`, ...got.map(x => JSON.stringify(x))].join('\n');
    document.body.appendChild(pre);
    document.title = `i18nscan ${I.lang} ${got.length}`;
  })();
}
