// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 多言語の起動（docs/アプリ仕様.md 27 節・仕組みとキーの決まりは docs/開発メモ/多言語.md・サーバーは automap/i18n.py・app/langpack.py）。
// ふつうの <script>（type="module" を付けない）で index.html の頭から key.js の後に読む＝どのモジュールより先に、最初の画面が描かれる前に
// 訳を読む（日本語が一瞬出てから英語に変わる、をしない）。合言葉は key.js が XHR に付ける。読めない時（合言葉が無い・サーバーが答えない）は
// 日本語のまま動く。通信そのものが失敗した時だけ、すぐ読み直す（3 回まで・2026-12-06 の念のための守り・再現はしていない）。
// - window.anpI18n: lang・dict・t(key, def)・tf(key, def, vars)・th(key, def, vars)・raw(html)・apply(root)・scan(root)。
//   ES modules からは js/i18n.js（同じ物を export する）を使う。
// - t: 字（textContent・title・placeholder に入れる）。tf: 穴 {name} を値に（字）。th: innerHTML に入れる時の安全な形＝訳文と値を必ず
//   エスケープし、飾りは決まった印だけ（{b}…{/b}・{i}…{/i}・{small}…{/small}・{code}…{/code}・{sub}…{/sub}＝薄い字・{bad}…{/bad}＝警告の色・
//   {ok}…{/ok}＝済みの色・{br}）。値に HTML を入れる時だけ raw(コードが作った HTML)。印の対が合わない訳は捨てて既定の文に。
// - HTML の data-i18n（字）・data-i18n-t（title）・data-i18n-ph（placeholder）は apply が当てる（既定の文は HTML に書いた日本語）。
// - 訳文に '<' があれば捨てる（サーバーでも捨てている・念のため二重に）。
// - 日本語以外の訳がある時は、当て終わるまで画面を隠す（html.i18n-wait・index.html の body の終わりで anpI18n.ready()）。
(function () {
  var I = window.anpI18n = {lang: 'ja', dict: {}, ok: false};
  try { if (window.anpBoot) { anpBoot.stage = '訳を読む'; anpBoot.at = Date.now(); } } catch (_) {}   // 起動の段（started にはしない＝main.js の見張りはそのまま）
  // 通信そのものが失敗した時（send が例外・status 0・200 なのに JSON が読めない）だけ、すぐ読み直す（合わせて 3 回まで・同期なので待たない）。
  // 403 など答えが返った時は読み直さない（日本語のまま動く）。念のための守り: 英語の設定で最初の画面が日本語で出たことが 1 度あったが再現しなかった
  // （docs/開発メモ/多言語.md の「英語の画像を撮った後の直し」・Windows の一時の通信の失敗 ERR_NO_BUFFER_SPACE が当たると同じ症状になる）
  for (var tries = 0; tries < 3; tries++) {
    var x = new XMLHttpRequest(), r = null;
    try {
      x.open('GET', '/api/lang/dict', false);   // 同期（手元のサーバーなので一瞬・key.js の合言葉の確かめと同じ）
      x.send();
    } catch (_) { continue; }
    if (x.status === 0) continue;
    if (x.status !== 200) break;
    try { r = JSON.parse(x.responseText) || {}; } catch (_) { continue; }
    try {
      I.lang = /^[A-Za-z0-9_-]{1,32}$/.test(r.lang || '') ? r.lang : 'ja';
      var d = r.dict || {};
      for (var k in d) if (Object.prototype.hasOwnProperty.call(d, k) && typeof d[k] === 'string' && d[k] && d[k].indexOf('<') < 0) I.dict[k] = d[k];
      I.ok = true;
    } catch (_) {}
    break;
  }
  I.tries = Math.min(tries + 1, 3);   // 確かめ用（読んだ回数）
  try { document.documentElement.lang = I.lang; } catch (_) {}

  var has = function (k) { return Object.prototype.hasOwnProperty.call(I.dict, k); };
  I.t = function (key, def) { return has(key) ? I.dict[key] : def; };
  var HOLE = /\{(\/?[A-Za-z0-9_]+)\}/g;
  I.tf = function (key, def, vars) {
    var s = I.t(key, def);
    if (!vars) return s;
    return s.replace(HOLE, function (m, n) { return Object.prototype.hasOwnProperty.call(vars, n) ? String(vars[n]) : m; });
  };
  var ESC = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
  var esc = I.esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return ESC[c]; }); };
  var PAIR = {b: ['<b>', '</b>'], i: ['<i>', '</i>'], small: ['<small>', '</small>'], code: ['<code>', '</code>'],
    sub: ['<span class="sub">', '</span>'], bad: ['<span class="bad">', '</span>'], ok: ['<span class="ok">', '</span>']};
  var ONE = {br: '<br>'};
  I.MARKS = Object.keys(PAIR).concat(Object.keys(ONE));
  function balanced(s) {   // 印の対が合っているか（{b}…{/b} の入れ子の順も）
    var st = [], m, re = /\{(\/?)([a-z]+)\}/g;
    while ((m = re.exec(s))) {
      if (!PAIR[m[2]]) continue;
      if (!m[1]) st.push(m[2]); else if (st.pop() !== m[2]) return false;
    }
    return !st.length;
  }
  I.balanced = balanced;
  function Raw(h) { this.html = String(h); }
  I.raw = function (h) { return new Raw(h); };
  I.th = function (key, def, vars) {
    var s = I.t(key, def);
    if (s !== def && !balanced(s)) s = def;   // 訳の印の対が合わない＝既定の文
    return esc(s).replace(HOLE, function (m, n) {
      if (n.charAt(0) === '/' && PAIR[n.slice(1)]) return PAIR[n.slice(1)][1];
      if (PAIR[n]) return PAIR[n][0];
      if (ONE[n]) return ONE[n];
      if (vars && Object.prototype.hasOwnProperty.call(vars, n)) { var v = vars[n]; return v instanceof Raw ? v.html : esc(v); }
      return m;
    });
  };
  // 静的な HTML の data-i18n 系を当てる（既定の文＝今の字・title・placeholder）
  I.apply = function (root) {
    root = root || document;
    if (!root.querySelectorAll) return;
    var i, el, L;
    L = root.querySelectorAll('[data-i18n]');
    for (i = 0; i < L.length; i++) { el = L[i]; if (has(el.getAttribute('data-i18n'))) el.textContent = I.dict[el.getAttribute('data-i18n')]; }
    L = root.querySelectorAll('[data-i18n-t]');
    for (i = 0; i < L.length; i++) { el = L[i]; if (has(el.getAttribute('data-i18n-t'))) el.title = I.dict[el.getAttribute('data-i18n-t')]; }
    L = root.querySelectorAll('[data-i18n-ph]');
    for (i = 0; i < L.length; i++) { el = L[i]; if (has(el.getAttribute('data-i18n-ph'))) el.placeholder = I.dict[el.getAttribute('data-i18n-ph')]; }
  };
  // 当て終わるまで画面を隠す（日本語以外の訳がある時だけ）。body の終わりの ready() か、念のため DOMContentLoaded で出す
  var wait = false;
  for (var k2 in I.dict) { wait = true; break; }
  if (wait) {
    try {
      var st = document.createElement('style');
      st.textContent = 'html.i18n-wait body{visibility:hidden}';
      document.head.appendChild(st);
      document.documentElement.classList.add('i18n-wait');
    } catch (_) { wait = false; }
  }
  var done = false;
  I.ready = function () {
    if (done) return;
    done = true;
    try { I.apply(document); } catch (_) {}
    try { document.documentElement.classList.remove('i18n-wait'); } catch (_) {}
  };
  document.addEventListener('DOMContentLoaded', I.ready);

  // 確かめの口: 見えている字と title・placeholder のうち日本語を含む物（英語の時に残った日本語を拾う・後の回で残りのファイルを包む時に使う）。
  // 利用者のデータ（曲名・場所など）は data-i18n-skip を付けた要素の中を除く。→ [{kind: 'text'|'title'|'ph', text, at}]
  // 日本語＝かな・漢字か、日本語の句読点・かっこ（「－」「＋」「・」「！」だけのような印の字は拾わない）
  var JA_LETTER = /[ぁ-ヺー-ヿ㐀-鿿豈-﫿]/, JA_PUNCT = /[、。「-』（）：；？]/;
  var JA = {test: function (s) { return JA_LETTER.test(s) || (JA_PUNCT.test(s) && s.trim().length > 1); }};
  function where(el) {
    var out = [];
    for (var e = el, n = 0; e && e.nodeType === 1 && n < 4; e = e.parentElement, n++) {
      out.unshift(e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\s+/).join('.') : ''));
      if (e.id) break;
    }
    return out.join(' > ');
  }
  function shown(el) {
    if (!el || !el.getClientRects || !el.getClientRects().length) return false;
    var cs = getComputedStyle(el);
    return cs.visibility !== 'hidden' && cs.display !== 'none';
  }
  I.scan = function (root) {
    root = root || document.body;
    var out = [], seen = {};
    function add(kind, text, el) { var key = kind + '|' + text; if (seen[key]) return; seen[key] = 1; out.push({kind: kind, text: text.slice(0, 200), at: where(el)}); }
    var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null), n;
    while ((n = w.nextNode())) {
      var p = n.parentElement, s = n.nodeValue.replace(/\s+/g, ' ').trim();
      if (!s || !JA.test(s) || !p || p.closest('[data-i18n-skip],script,style,option') || !shown(p)) continue;
      add('text', s, p);
    }
    var S = root.querySelectorAll('select');   // 選びの欄は選んでいる物の字が見えている
    for (var j = 0; j < S.length; j++) {
      var o = S[j].options[S[j].selectedIndex];
      if (o && JA.test(o.text) && !S[j].closest('[data-i18n-skip]') && shown(S[j])) add('text', o.text.replace(/\s+/g, ' ').trim(), S[j]);
    }
    var L = root.querySelectorAll('[title],[placeholder]');
    for (var i = 0; i < L.length; i++) {
      var el = L[i];
      if (el.closest('[data-i18n-skip]') || !shown(el)) continue;
      if (el.title && JA.test(el.title)) add('title', el.title, el);
      if (el.placeholder && JA.test(el.placeholder)) add('ph', el.placeholder, el);
    }
    return out;
  };
})();
