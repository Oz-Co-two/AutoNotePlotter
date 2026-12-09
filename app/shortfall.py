# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""量を増やせなかった区間（2026-11-30 利用者「自動では足さない。案内を出して、歌以外の音を足すよう人に促す」・docs/意思入れ.md 10 節）。
server.py の connect() が routes(ctx) を呼んでつなぐ。画面は static/js/inspector.js（付けた指示の一覧の札・指示の欄の案内）と timeline.js（帯の字）。

- GET /api/amount_short?file=<結果のファイル>: 基準の作り直しの報告の「- 量を増やせなかった区間（…）: [ … ]」の行（automap/intent.SHORT_LINE・
  作る側が書く＝intent.parse_short で読む）を返す → {file, state, items}。state＝ok（行があった）・none（行が無い＝量 + の指示が無いか、
  行を書く前の版）・no_report（報告が無い）。items の 1 つ＝{b0, b1（拍）, amount（量 +1・+2）, kinds（元にした音の種類 vocal・kick・snare・bass・other）,
  before（指示の前の打点の数）, after（指示の後）, have（その音の拾える打点の数）, why（exhausted＝拾い切った・weak＝音が小さくて拾えない）}。
- 報告は基準の難易度の今の結果のファイルの物（派生・別の案・履歴の版は読まない＝付けた指示の欄は基準の指示）。区間だけ・「ここから」の作り直しも
  曲の全部の区間の分を書く（intent.apply は曲の全部の指示を効かせる）。作業ファイルには書かない＝未反映の知らせ・前の譜面に寄せるのに関わらない。
"""
from automap import lazy

IN = lazy.Module('automap.intent')   # 頭で numpy を読む＝使う時に読む（アプリの起動を速く・automap/lazy.py）


def short_items(ctx, q):
    src = ctx.base_of(ctx.out_file(q['file']))
    path = src.with_name(src.name[:-len('.nlmf')] + '.report.md')
    try:
        md = path.read_text(encoding='utf-8')
    except OSError:
        return {'file': path.name, 'state': 'no_report', 'items': []}
    items = IN.parse_short(md)
    return {'file': path.name, 'state': 'none' if items is None else 'ok', 'items': items or []}


def routes(ctx):
    """({GET のパス: fn(問い合わせ)}, {POST のパス: fn(本文)})"""
    return {'/api/amount_short': lambda q: short_items(ctx, q)}, {}
