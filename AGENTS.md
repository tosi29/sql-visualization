# AGENTS.md

## 目指す方向

AIが書いたSQLの意味を、一般の人が視覚的に理解できるように、決定論的な方法で図に落とし込む。
「SQLの表現力」と「人間の理解しやすさ」のトレードオフを探る。

## 方針

* SQLから決定論的にプログラムで可視化する
* 複雑すぎるものは理解できないので、一定の表現力を持ったクエリを、サブクエリや集合演算で組み合わせて可視化する

## エージェントへの指示

* この AGENTS.md はエージェントに自動で読み込まれる。CLAUDE.md は不要なので、追加も提案もしない

## 構成

* `patterns/`: 図の題材にする SQL（1 パターン 1 ファイル）
* `sqlviz/`: SQL を解析して図（SVG）を描くライブラリ
  * `parse.py` / `model.py` / `describe.py`: どの描き方にも共通の、SQL を読む部分
  * `renderers/`: 描き方。1 つ 1 ファイルで、`renderers/__init__.py` の `RENDERERS` に登録する
  * `diff.py` / `renderers/dataflow_diff.py`: 2 つの SQL（書き直す前と後）の差分を取り、データフロー図に重ねて描く。
    問い合わせを 2 つ受けるので `RENDERERS` には登録しない
* `diffs/`: 差分図の題材にする書き直しの組（1 組 1 ファイル。「-- 書き直し後」の行で前と後を分ける）
* `catalog/`: `patterns/` と `diffs/` から図のカタログを組み立てるビルドスクリプト
* `explorations/`: 描き方の候補を手で組んだ見本（1 案 1 フォルダ）。決定論で描く決まりの外に置く。
  フォルダの `page.html` は `catalog.build` が `docs/explorations/` に写す。詳しくは `explorations/README.md`
* `docs/`: カタログの生成物（GitHub Pages で公開）。手で編集しない。
  パターンごとのページに、登録した描き方の図を横に並べて見比べられるようにしている

`patterns/` や `diffs/`、描画、`explorations/` のページを変えたら `uv run python -m catalog.build` で `docs/` を作り直す。
古いままだとテストが落ちる。

## 完了前の検証

開発依存を導入し、次を実行する。CI も同じ内容を回す。

```console
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pyright
uv run --locked pytest -q
```

依存の追加・更新は `uv add` / `uv lock` で行い、`uv.lock` も一緒にコミットする。
GitHub Actions のアクションは `.github/workflows/actions.lock`（`gh actions-lock` が生成）でコミットを固定する。
ワークフローの `uses:` を追加・変更したら `gh actions-lock` を実行し、lockfile も一緒にコミットする。CI の verify-lockfile が食い違いを検査する。
実行できない検証があれば、理由と未確認の範囲を作業報告へ明記する。
