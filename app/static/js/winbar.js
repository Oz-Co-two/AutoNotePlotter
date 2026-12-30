// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 窓のアプリで Windows のタイトルバーを消した時に、上の列（#top）へ役目を持たせる（2026-12-30・窓の側は app/window_frame.py・NLM の js/ui/window-bar.js が手本）:
// 右端の ─ □ ×・空いている所をつかんで動かす・ダブルクリックで最大化／元に戻す・上の端で高さを変える。ブラウザ（chrome.webview が無い）では何もしない。
//
// - ふつうの <script> で body の頭（─ □ × の HTML のすぐ後）から読む＝どのモジュールより先・起動の途中や main.js を読めない時も閉じられる。
//   起動の表示（desktop.py の SPLASH_HTML）にもこのファイルをそのまま入れる＝ほかの部品（訳・store.js 等）に頼らない。
// - 窓との伝言は WebView2 の postMessage（pywebview の api はページを全部読み込んだ後にしか出来ない）。送る形は pywebview の受け口も読める
//   [印, JSON の字, '']。来るのは {anpWindow: {custom, max}}＝custom の時だけ ─ □ × を出し、出せたら 'here' と返す。窓の側は返事が続けて
//   無ければ Windows のタイトルバーに戻す（固まった・読めなかった画面で閉じられなくならないように）。
// - つかむのは CSS の app-region ではなく、押したまま動いた時に窓へ頼む形（app-region の所は押した事が画面へ届かず、上に重なった窓の下でも効く）。
//   window の capture で最初に受ける＝窓（モーダル）の暗い覆いの上でも動かせる。覆いの下のボタンは押せないまま。
(function () {
  'use strict';
  var wv = window.chrome && window.chrome.webview;
  var btns = document.getElementById('winBtns'), top = document.getElementById('winTop');
  if (!wv || !wv.postMessage || !btns || !top) return;
  var MARK = 'anpWindow', SLOP = 3;   // SLOP＝これだけ動いたら「つかんだ」（px）。押しただけ・ダブルクリックでは動かさない
  var on = false, grab = null, timer = 0;

  function send(name) { try { wv.postMessage([MARK, JSON.stringify(name), '']); } catch (_) {} }

  function placed() {   // ─ □ × が本当に右上に出ているか（CSS を読めなかった時などは返事をしない＝Windows のタイトルバーに戻る）
    var r = btns.getBoundingClientRect(), s = getComputedStyle(btns);
    return s.position === 'fixed' && s.visibility === 'visible' && r.top <= 0 && r.width >= 90 && r.height >= 20 && Math.abs(r.right - innerWidth) < 2;
  }
  function apply(st) {
    var custom = !!st.custom;
    document.body.classList.toggle('winMax', !!st.max);
    document.body.classList.toggle('winBar', custom);
    if (custom !== on) { on = custom; grab = null; }
    if (custom ? placed() : getComputedStyle(btns).getPropertyValue('--winW')) send('here');   // 消していない時は「出せる」の知らせ
  }
  wv.addEventListener('message', function (e) { if (e.data && e.data[MARK]) apply(e.data[MARK]); });
  addEventListener('resize', function () { clearTimeout(timer); timer = setTimeout(function () { send('hello'); }, 80); });   // 最大化した・戻した

  // 標準の確かめ（confirm 等）の間は返事ができない＝固まったと取り違えないように先に知らせる
  ['confirm', 'alert', 'prompt'].forEach(function (k) {
    var f = window[k];
    if (typeof f === 'function') window[k] = function () { send('dialog'); try { return f.apply(window, arguments); } finally { send('here'); } };
  });

  // ---- ─ □ × と上の端 ----
  btns.addEventListener('mousedown', function (e) { e.preventDefault(); });   // 入力中の欄からフォーカスを取らない
  btns.addEventListener('click', function (e) {
    var b = e.target.closest('button[data-win]');
    if (b) send(b.dataset.win === 'restore' ? 'max' : b.dataset.win);
  });
  top.addEventListener('pointerdown', function (e) { if (e.button === 0) send(e.clientX < 10 ? 'topleft' : 'top'); });

  // ---- つかむ所 ----
  // 'bar'＝上の列の空いている所（アプリの名前・薄い字も）・'cover'＝画面の幅いっぱいの覆い（窓の暗い所・起動の失敗の赤い帯）の、
  // ─ □ × と同じ高さの所・null＝つかめない
  function spot(e) {
    var el = e.target;
    if (!on || !(el instanceof Element) || el.closest('#winBtns,#winTop')) return null;
    if (el.closest('#top')) return el.closest('button,select,input,textarea,label,a') ? null : 'bar';
    if (e.clientY >= btns.getBoundingClientRect().bottom || getComputedStyle(el).position !== 'fixed') return null;
    var r = el.getBoundingClientRect();
    return r.left <= 1 && r.top <= 1 && r.right >= innerWidth - 1 ? 'cover' : null;
  }
  addEventListener('pointerdown', function (e) {
    grab = null;
    var s = e.button === 0 && spot(e);
    if (!s) return;
    grab = {x: e.clientX, y: e.clientY};
    if (s === 'cover') e.stopImmediatePropagation();   // 「外側を押すと閉じる」窓を、動かしただけで閉じない
  }, true);
  addEventListener('pointermove', function (e) {
    if (!grab) return;
    if (!(e.buttons & 1)) { grab = null; return; }
    if (Math.hypot(e.clientX - grab.x, e.clientY - grab.y) < SLOP) return;
    grab = null; send('drag');   // この後のマウスは Windows が受け取る（離した事は画面に届かない）
  }, true);
  ['pointerup', 'pointercancel'].forEach(function (k) { addEventListener(k, function () { grab = null; }, true); });
  ['mousedown', 'click'].forEach(function (k) {
    addEventListener(k, function (e) { if (e.button === 0 && spot(e) === 'cover') e.stopImmediatePropagation(); }, true);
  });
  addEventListener('dblclick', function (e) { if (e.button === 0 && spot(e)) { e.stopImmediatePropagation(); send('max'); } }, true);

  send('hello');   // 様子を聞く（答えは {custom, max}）
})();
