# AGENTS.md

## 目指す方向

AIが書いたSQLの意味を、一般の人が、決まったルールで描かれた図から読み取れるようにする。
表現力と分かりやすさの間で、ちょうどいいところを探り続ける。

## 方針

* SQLから決定論的にプログラムで可視化する
* 複雑すぎるものは理解できないので、一定の表現力を持ったクエリを、サブクエリや集合演算で組み合わせて可視化する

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
実行できない検証があれば、理由と未確認の範囲を作業報告へ明記する。
