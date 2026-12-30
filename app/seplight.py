# License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
"""音の分け方の「速い」（2026-12-29 利用者・CPU 版の部品の人だけが取り込みの時に選べる・最初は「標準」）。

「速い」＝モデル 1 つの htdemucs・ずらし無し（shifts 0）・重なりは既定の 0.25。標準（htdemucs_ft・shifts 1）と比べた速さと譜面の違いは
docs/開発メモ/音と曲の解析.md。モデルは「速い」を選んで初めて使う時に、作者の公式の置き場（Hugging Face・版を固定）から
ダウンロードし、大きさと sha256 を確かめてから置く（取る仕組みは tools/sep_install.py の _fetch_verified＝切れても続きから・合わない物は捨てる）。

置き場は音を分ける部品（NLM と共通のパック）の中（sep_install.light_dir＝<パック>/hf/hub/models--…/snapshots/<版>/・2026-12-30 利用者）: どちらの
アプリでダウンロードしても両方で使え、部品を消せば hf/ ごと消える。名前・版・一覧（LIGHT_REPO・LIGHT_REV・LIGHT_FILES）は tools/sep_install.py の
「両アプリ共通の約束」にある。揃っているかの一覧 WEIGHTS には入れない（入れると今のパックが「足りない」になる）。確かめる・ダウンロードする・
分ける間は、呼ぶ側（importer._separate）がパックの鍵を持つ。取りかけは <パック>/downloads/＝部品本体の入れかけもあり得るのでフォルダごと消さない。
重みはこちらで配らない（ライセンスがはっきりしない・THIRD_PARTY_NOTICES.md 3.4）＝リポジトリ・配布物に入れない。"""
from pathlib import Path

from automap.i18n import T

# 分ける時の引数。hf:// を付けると Demucs は Hugging Face の置き場だけを見る（付けないと、読めない時に前の置き場へ取りに行く＝ネットに出る）
ARGS = ['--model', 'hf://htdemucs', '--shifts', '0']
KEY = 'sep_speed'          # 設定の項目（'fast'＝速い・無い＝標準）
SPEEDS = ('std', 'fast')
SPARE = 100 * 1000 * 1000  # 空き容量の余裕


def speed_of(cfg):
    """設定に覚えた選び → 'fast' か 'std'"""
    return 'fast' if cfg.get(KEY) == 'fast' else 'std'


def total(m):
    """モデルの大きさの合計（m＝tools/sep_install.py・下も同じ）"""
    return sum(f['size'] for f in m.LIGHT_FILES)


def _same_size(p, f):
    try:
        return p.stat().st_size == f['size']
    except OSError:
        return False


def have(m, pack):
    """パック pack の中にダウンロードしてあるか（大きさだけ＝画面の知らせ用。使う前は ensure が指紋も確かめる）"""
    return all(_same_size(m.light_dir(pack) / f['file'], f) for f in m.LIGHT_FILES)


def _why(m, e):
    """ダウンロードできなかった訳（道具の SepInstallError）→ 画面の文。道具の文は部品のインストールの言い方なので、キーで言い直す"""
    msg = e.args[0] if e.args else ''
    key, v = getattr(msg, 'key', ''), getattr(msg, 'vars', {})
    if key == 'sep.err.diskFull':
        return _no_space(m)
    if key == 'sep.err.hash':
        return T('srv.import.fast.bad', 'ダウンロードした「速い」のモデルが壊れていたので、消しました。「設定に戻る」から、もう一度「取り込む」を押してください'
                                        '（続けて同じになる時は、アプリを新しい版に更新してください）')
    if key == 'sep.net.404':
        return T('srv.import.fast.gone', '「速い」のモデルがダウンロード元（{host}）に見つかりません。アプリを新しい版に更新してください。「標準」なら、このまま取り込めます', **v)
    host = v.get('host') or 'huggingface.co'
    if key == 'sep.net.cert':
        why = T('srv.import.fast.why.cert', '{host} の証明書を確かめられません。ウイルス対策ソフトや会社のネットワークが通信を中継していると起きます', host=host)
    elif key == 'sep.net.407':
        why = T('srv.import.fast.why.proxy', 'プロキシの認証が必要です')
    elif key == 'sep.net.http':
        why = T('srv.import.fast.why.http', '{host} がエラーを返しました（{status}）', host=host, status=v.get('status'))
    else:
        why = T('srv.import.fast.why.down', '{host} につながりません', host=host)
    return T('srv.import.fast.net', '「速い」のモデルをダウンロードできませんでした（{why}）。インターネットにつながっているかを確かめてから、「設定に戻る」で'
                                    'もう一度「取り込む」を押してください。「標準」なら、ダウンロードせずに取り込めます', why=why)


def _no_space(m):
    return T('srv.import.fast.space', '「速い」のモデルをダウンロードする空き容量が足りません（約 {mb}MB）。音を分ける部品のあるドライブの空きを増やすか、「標準」を選んでください',
             mb=round(total(m) / 1e6))


def _drop_parts(m, dl):
    """自分の取りかけだけを消す（downloads/ のほかの物は部品本体の入れかけ＝数 GB になり得る）"""
    for f in m.LIGHT_FILES:
        try:
            (dl / (f['file'] + '.part')).unlink(missing_ok=True)
        except OSError:
            pass


def ensure(m, pack, cancelled, progress):
    """「速い」のモデルをパック pack の中にそろえる（パックの鍵を持って呼ぶ）。毎回 sha256 を確かめ、無い・壊れている物だけダウンロードする
    → ダウンロードしたか。progress(済んだ量, 全体)。だめな時は使う人の言葉の RuntimeError（標準に替えて続けない）。やめた時は自分の取りかけを消す・
    ネットが切れた時は残す（次は続きから・そろうまで使わない）。ほかの版の snapshots/ には触らない"""
    snap, dl = m.light_dir(pack), Path(pack) / 'downloads'
    try:
        todo = [f for f in m.LIGHT_FILES if not (_same_size(snap / f['file'], f) and m._sha256(snap / f['file']) == f['sha256'])]
        if todo:
            for f in todo:
                (snap / f['file']).unlink(missing_ok=True)
            if m._free_bytes(pack) < sum(f['size'] for f in todo) + SPARE:
                raise RuntimeError(_no_space(m))
            _reach(m, todo[-1]['url'], cancelled)
            dl.mkdir(parents=True, exist_ok=True)
            base, size = 0, sum(f['size'] for f in todo)
            for f in todo:
                m._fetch_verified(f, snap / f['file'], dl, lambda stage, done=0, total=0, msg='', **k: progress(done, size), cancelled, base, size,
                                  stage='weights')
                base += f['size']
        ref = snap.parent.parent / 'refs' / 'main'
        if not ref.is_file() or ref.read_text(encoding='ascii', errors='replace') != m.LIGHT_REV:
            ref.parent.mkdir(parents=True, exist_ok=True)
            ref.write_text(m.LIGHT_REV, encoding='ascii')
        _drop_parts(m, dl)
        return bool(todo)
    except m.Cancelled:
        _drop_parts(m, dl)
        raise RuntimeError(T('ui.cancelled', 'やめた'))
    except m.SepInstallError as e:
        raise RuntimeError(_why(m, e)) from e
    except OSError as e:
        if m.disk_full(e):
            raise RuntimeError(_no_space(m)) from e
        raise RuntimeError(T('srv.import.fast.write', '「速い」のモデルを {dir} に置けませんでした（{err}）。音を分ける部品の場所に書き込めるかを確かめるか、「標準」を選んでください',
                             dir=pack, err=e)) from e
    finally:
        try:
            dl.rmdir()   # 空の時だけ消える
        except OSError:
            pass


def _reach(m, url, cancelled):
    """ダウンロードの前に、置き場につながるかを短く確かめる（道具の取り直しは 1 分近く待つ＝ネットが無い時にすぐ知らせる）"""
    for last in (False, True):
        m._check_cancel(cancelled)
        try:
            m._head(url, 15)
            return
        except OSError as e:   # URLError・HTTPError・時間切れ
            if last or getattr(e, 'code', None) in (403, 404, 407, 410):
                raise m.SepInstallError(m._net_error(e, url)) from e
        m._wait(1, cancelled)
