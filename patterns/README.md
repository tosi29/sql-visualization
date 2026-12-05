# SQL パターン

可視化の題材にする SQL を、小さな型の組み合わせとして置いている。

1 つの表を WHERE でしぼる形（01〜04）:

* 型A: 1 つの WHERE 条件でしぼる SELECT
* 型B: 複数の WHERE 条件を OR でつないでしぼる SELECT
* 型C: 複数の WHERE 条件を AND でつないでしぼる SELECT
* AND と OR を括弧なしで混ぜた WHERE。AND が先に結びつくので、括弧を書き忘れると意味が変わる。
  図がその違いを描き分けられるかを見るための題材

集合演算で組み合わせる形（05〜10）:

* 型A・型B を UNION（和集合）、INTERSECT（積集合）、EXCEPT（差集合）で組み合わせる

JOIN は将来の課題。データは `schema.sql` の商品表 1 つだけ。

## 形式

1 パターン 1 ファイルの素の `.sql` にしている。可視化プログラムが読むのは AI が書いた SQL そのものなので、題材も同じ形で持つ。
集合演算の結果には順序が無いので、ORDER BY は付けていない。

## 確認

`tests/test_patterns.py` が DuckDB で全パターンを実行し、期待する結果と、
集合演算と WHERE の論理演算の同値関係（UNION と OR、INTERSECT と AND、EXCEPT と AND NOT）を確かめる。
AND と OR を括弧なしで混ぜたパターンは、括弧で囲む位置によって結果が変わることも確かめる。

```
uv run pytest -q
```
