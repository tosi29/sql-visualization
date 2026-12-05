# explorations

描き方の候補を、思い付いたときに試しに形にしておく場所。1 案 1 フォルダ。

カタログの本体（`patterns/` の全パターンを `sqlviz/` の描き方で網羅的に生成したもの）とは分けて、
探索的・断片的な思い付きをここに置く。

* ここのページは、特定のクエリ向けに座標や注記を手で置いた見本でよい。
  `sqlviz/` の描き方（任意の SQL から決定論的に描くもの）の決まりは当てはめない
* フォルダに `page.html` を置くと、`uv run python -m catalog.build` が
  `docs/explorations/<フォルダ名>/index.html` に写し、カタログのトップから辿れるようにする
* `page.html` を作るプログラムやデータも同じフォルダに置く。図を直すときに作り直せるようにするため

見込みのある案は、`sqlviz/renderers/` の描き方として作り直す。

## ten_ideas

データフロー図以外の 10 案（ベン図、2 次元マップ、見本の行、ファネル、電気回路、件数表、日本語訳、
検索画面風、ニアミス比較、境界と NULL）を、patterns/04 と patterns/07 の 2 クエリで描き比べたページ。

件数は DuckDB で作った 200 万行の架空の商品表で実際に数えた値。値段の約 0.3% を NULL にしている
（`patterns/schema.sql` は NOT NULL だが、NULL の扱いを見るため）。

```console
uv run python -m explorations.ten_ideas.gen_data    # data.json を作り直す（同じ表が毎回できる）
uv run python -m explorations.ten_ideas.build_page  # data.json と template.html から page.html を作る
uv run python -m catalog.build                      # docs/ に写す
```
