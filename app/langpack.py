# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""言語（言語パック）の受け口（docs/アプリ仕様.md 27 節・仕組みは automap/i18n.py・docs/開発メモ/多言語.md）。
名前を lang.py にしないのは、リポジトリの頭の lang/ フォルダ（同梱の訳）と import の名前がぶつかるため。

受け口（server.connect が routes(ctx) をつなぐ・/api/ なので合言葉が要る）:
  GET  /api/lang/dict            → {lang, dict}（今の言語と重ねた辞書・画面の起動の頭で i18n-boot.js が読む）
  GET  /api/lang                 → automap.i18n.status（今の言語・設定・OS の言語・一覧・置き場）
  POST /api/lang/set {lang}      → 設定の lang を書く（'auto'＝自動）。画面は読み込み直す
  POST /api/lang/pick {}         → この PC の窓で言語パックのファイルを選ぶ（準備と設定の「フォルダを選ぶ…」と同じ選び方・始めの場所は受け取らない）→ {path}
  POST /api/lang/install {path}  → 選んだパックを利用者の置き場へ入れる（場所と中身を確かめてから・同じ記号は置き換える）
  POST /api/lang/open {}         → パックのフォルダをエクスプローラーで開く（無ければ作る）
  POST /api/lang/template {code?} → ひな形を利用者の置き場に書く（訳す人に渡すファイル）→ {path, keys}
"""
import os

from automap import i18n

OPENER = getattr(os, 'startfile', None)   # フォルダを開く（テストは差し替える）


def routes(ctx):
    def cfg():
        return ctx.CONFIG

    def dict_(q):
        i18n.recheck()   # 画面を読み込み直した時は必ず今のファイルで（パックを直しながら訳す人がすぐ見られる）
        code, d = i18n.state(cfg())
        return {'lang': code, 'dict': d}

    def pick(b):
        import importer   # noqa: E402  （app/ の中・ファイルの窓＝準備と設定の「選ぶ…」と同じ）
        return {'path': importer.PICKER('lang', None)}   # 始めの場所は画面から受け取らない（受け取った場所に触らない）

    def open_(b):
        d = i18n.user_dir(cfg())
        d.mkdir(parents=True, exist_ok=True)
        if OPENER is None:
            raise ValueError(i18n.T('srv.lang.noOpen', 'この PC ではフォルダを開けません: {dir}', dir=str(d)))
        OPENER(str(d))
        return {'dir': str(d)}

    def template(b):
        code = b.get('code')
        return i18n.template(str(code) if code else None, cfg())

    get = {'/api/lang/dict': dict_, '/api/lang': lambda q: i18n.status(cfg())}
    post = {'/api/lang/set': lambda b: i18n.choose(b.get('lang'), cfg()), '/api/lang/pick': pick,
            '/api/lang/install': lambda b: dict(i18n.install(b.get('path'), cfg()), status=i18n.status(cfg())),
            '/api/lang/open': open_, '/api/lang/template': template}
    return get, post
