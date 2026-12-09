# 追加の条項（Additional Terms）

Auto Note Plotter（ANP）は GNU General Public License v3（GPLv3・全文は [LICENSE](LICENSE)）で配っています。
この文書は、GPLv3 の 7 条（Additional Terms）に基づいて、GPLv3 に足す条項です。

改変して配ること（フォーク）は歓迎します。この条項は、改変した版が公式の Auto Note Plotter と取り違えられないようにするための物です。

日本語の文が正で、後ろの英語（English）はその訳です。食い違う時は日本語の文に従います。

## 1. 付く範囲と、いつから付くか

1. この条項が付くのは、Auto Note Plotter のうち Oz-Co-two が著作権を持つ部分です。
2. ほかの所から写したコード・部品（[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) に書いた物）は、それぞれのライセンスのままで、この条項は付きません。
3. MIT License の道具（`tools/separate.py`・`tools/sep_install.py`）にも付きません。
4. この条項は、この文書が入った版（v2.0.0）から付きます。それより前の版（v1.1.0 まで）には付きません。

## 2. 改変した版の印（GPLv3 7 条 c）

改変した版を配る時は、Oz-Co-two が配っている Auto Note Plotter とは違う物だと、受け取った人に合理的に分かるようにしてください。
そのために、次のどちらかをしてください。

- アプリの名前を別の名前にする。
- アプリの名前に、改変版と分かる言葉を足す。

名前を変える・言葉を足すのは、少なくとも次の所です: 窓の題・版の表示・配布物（zip・exe）の名前・配布のページ（リポジトリやリリースの説明）。

あわせて、配布のページに、元にした物として公式のリポジトリ https://github.com/Oz-Co-two/AutoNotePlotter を書いてください。

例:

- 別の名前にする: 窓の題を「Example Mapper」にし、配布のページに「Auto Note Plotter（https://github.com/Oz-Co-two/AutoNotePlotter ）を元にした改変版です」と書く。
- 言葉を足す: 窓の題を「Auto Note Plotter（非公式の改変版・Example 版）」にする。
- 配布物の名前: `AutoNotePlotter-v2.0.0-win-x64.zip` を `ExampleMapper-v2.0.0-win-x64.zip` や `AutoNotePlotter-unofficial-example-v2.0.0-win-x64.zip` にする。

## 3. 名前とアイコン（GPLv3 7 条 e）

GPLv3 による許諾には、「Auto Note Plotter」「ANP」の名前と、アプリのアイコンを商標として使う権利は含まれません。

「Auto Note Plotter を元にした」「Auto Note Plotter の改変版」のように、事実を述べるために名前を使うのは構いません。
2. の「改変版と分かる言葉を足した名前」も、この使い方に入ります。

## 4. GPLv3 に元からある決まり（確かめとして）

次はこの文書が足した物ではなく、GPLv3 に元からある決まりです。

- 改変した版には、改変した事と、関係する日付を目立つように書きます（5 条 a）。
- 改変した版にも、GPLv3 で配っている事と、7 条で足した条項（この文書）がある事を目立つように示します（5 条 b）。

## 5. お願い（条件ではありません）

- 訳を足したいだけなら、アプリを改変しなくても、言語パック（JSON のファイル 1 つ）を作って配れます。
  作り方は [docs/language-packs.md](docs/language-packs.md)（英語は [docs/language-packs.en.md](docs/language-packs.en.md)）にあります。
- 直した所や訳は、公式のリポジトリへ Issue や Pull Request で送ってもらえるとうれしいです。
- 改変した版を配布物（exe・zip）として配る時は、アプリの中の更新の確かめ先（`app/update.py` の `REPO`）を、自分のリポジトリに直すことを
  おすすめします。そのままだと、改変した版のアプリは公式の配布元の `update.json` を読み、公式に新しい版があると更新を知らせます。
  利用者が「更新する」を押すと公式の版に入れ替わり、改変した所は無くなります。また、版の番号が公式と同じだと、公式が出す
  「使ってはいけない版」の知らせも、改変した版にそのまま出ます。

---

# English (translation)

Auto Note Plotter (ANP) is distributed under the GNU General Public License v3 (GPLv3; the full text is in [LICENSE](LICENSE)).
This document sets out additional terms added to the GPLv3 under its section 7 ("Additional Terms").

Modifying and redistributing the app (forks) is welcome. These terms exist so that modified versions are not mistaken for the
official Auto Note Plotter.

The Japanese text above is authoritative, and this English text is a translation of it. If they differ, the Japanese text prevails.

## 1. Scope and effective version

1. These terms apply to the parts of Auto Note Plotter for which Oz-Co-two holds the copyright.
2. Code and components copied from elsewhere (listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)) remain under their own
   licenses; these terms do not apply to them.
3. These terms do not apply to the MIT-licensed tools (`tools/separate.py`, `tools/sep_install.py`).
4. These terms apply from the version that includes this document (v2.0.0). They do not apply to earlier versions (up to v1.1.0).

## 2. Marking modified versions (GPLv3 section 7(c))

If you convey a modified version, make it reasonably clear to recipients that it is different from the Auto Note Plotter
distributed by Oz-Co-two. To do so, do one of the following:

- give the app a different name, or
- add words to the app's name that show it is a modified version.

Change the name or add the words at least in: the window title, the version display, the names of the distributed files (zip, exe),
and the distribution page (the repository or release description).

Also state on the distribution page that your version is based on the official repository, https://github.com/Oz-Co-two/AutoNotePlotter.

Examples:

- A different name: title the window "Example Mapper" and write on the distribution page "A modified version based on
  Auto Note Plotter (https://github.com/Oz-Co-two/AutoNotePlotter )".
- Added words: title the window "Auto Note Plotter (unofficial modified version, Example edition)".
- Distributed files: rename `AutoNotePlotter-v2.0.0-win-x64.zip` to `ExampleMapper-v2.0.0-win-x64.zip` or
  `AutoNotePlotter-unofficial-example-v2.0.0-win-x64.zip`.

## 3. Names and icon (GPLv3 section 7(e))

The license granted by the GPLv3 does not include rights under trademark law to use the names "Auto Note Plotter" and "ANP" or the
app's icon.

You may use the name to state facts, such as "based on Auto Note Plotter" or "a modified version of Auto Note Plotter".
A name with words added under section 2 to show that it is a modified version counts as such a use.

## 4. Requirements already in the GPLv3 (for reference)

The following are not added by this document; they are already part of the GPLv3.

- A modified version must carry prominent notices stating that you modified it, and giving a relevant date (section 5(a)).
- A modified version must also carry prominent notices stating that it is released under the GPLv3 and that additional terms were
  added under section 7 (this document) (section 5(b)).

## 5. Requests (not conditions)

- If you only want to add a translation, you do not need to modify the app: you can make and share a language pack (a single JSON file).
  See [docs/language-packs.en.md](docs/language-packs.en.md) (Japanese: [docs/language-packs.md](docs/language-packs.md)).
- We would be glad to receive your fixes and translations in the official repository, as an Issue or a Pull Request.
- If you distribute a modified version as a ready-to-run package (exe, zip), we recommend changing the app's update source
  (`REPO` in `app/update.py`) to your own repository. Otherwise your modified app reads the official `update.json` and announces
  any newer official version; if the user clicks "Update", the app is replaced with the official version and your changes are gone.
  Also, if your version numbers are the same as the official ones, the official "versions not to use" notices will appear in your
  modified version as well.
