// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 共通の短い言葉（キーの頭 ui.・2 つ以上のファイルに出る字・docs/開発メモ/多言語.md の「共通の ui. のキー」）。
// ここはキーと日本語の既定の文の決まった一覧（道具 tools/i18n/langcheck.py が拾う＝lang/ja.json・en.json に入る）。使う所では
//   import {t, tf} from './i18n.js';   t('ui.close', '閉じる')   ← 同じキー・同じ日本語で直に書く（違う日本語は道具が落とす）
// か、ここの関数（W.close()）を使う。サーバー（Python）も同じキーを T('ui.cancelled', 'やめた') で引ける。
// 新しい共通の言葉は、まとめ役がここに足す（組ごとの役は自分のキーの頭で作る＝ぶつからない）。
import {t, tf} from './i18n.js';

export const W = {
  close: () => t('ui.close', '閉じる'),
  cancel: () => t('ui.cancel', 'やめる'),
  sep: () => t('ui.sep', '・'),
  later: () => t('ui.later', 'あとで'),
  yes: () => t('ui.yes', 'はい'),
  no: () => t('ui.no', 'いいえ'),
  save: () => t('ui.save', '保存する'),
  remove: () => t('ui.remove', '外す'),
  del: () => t('ui.delete', '消す'),
  all: () => t('ui.all', '全部'),
  none: () => t('ui.none', 'なし'),
  view: () => t('ui.view', '見る'),
  done: () => t('ui.done', 'できた'),
  failed: () => t('ui.failed', '失敗'),
  failedErr: err => tf('ui.failedErr', '失敗した: {err}', {err}),
  cancelled: () => t('ui.cancelled', 'やめた'),
  cancelFailed: err => tf('ui.cancelFailed', 'やめられなかった: {err}', {err}),
  stopping: () => t('ui.stopping', 'やめています…'),
  loading: () => t('ui.loading', '読み込んでいます…'),
  seconds: n => tf('ui.seconds', '{n} 秒', {n}),
  songBusy: () => t('ui.songBusy', 'この曲は今作り直している'),
  noSong: () => t('ui.noSong', '曲が無い'),
  openSong: () => t('ui.openSong', '曲を開く'),
  base: () => t('ui.base', '（基準）'),
  derived: () => t('ui.derived', '（派生）'),
  notes: () => t('ui.notes', 'ノーツ'),
  vocals: () => t('ui.vocals', '歌'),
  drums: () => t('ui.drums', 'ドラム'),
  bass: () => t('ui.bass', 'ベース'),
  other: () => t('ui.other', 'その他'),
  otherInst: () => t('ui.otherInst', 'その他の楽器'),
  // 報告（日本語のまま）をまとめて見せる所の頭の注意（日本語でない画面の時だけ・main.js の reportLangNote・expand.js の repLangNote）
  reportJa: () => t('ui.reportJa', 'この報告は日本語で書かれています（次の作り直しが読み戻すため訳していません）'),
  // 2026-12-06 に組ごとのキーから寄せた物（同じ日本語・同じ意味・同じ英語＝docs/開発メモ/多言語.md の共通の言葉の表）。サーバーの ui.noVer も
  auto: () => t('ui.auto', '自動'),
  amount: () => t('ui.amount', '量の目安'),
  tough: () => t('ui.tough', '振りにくさ'),
  miss: n => tf('ui.miss', 'ミス {n}', {n}),
  bad: n => tf('ui.bad', 'バッド {n}', {n}),
  noBlViewer: () => t('ui.noBlViewer', 'BL のリプレイアプリ（app/static/blreplay/）がありません。tools/blreplay_fetch.py で写してください'),
  openFail: err => tf('ui.openFail', '開けなかった: {err}', {err}),
  noOutFile: () => t('ui.noOutFile', '結果のファイルがまだ無い（先に作り直して基準の譜面を作る）'),
};
