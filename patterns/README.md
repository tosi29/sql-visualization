# SQL パターン

可視化の題材にする SQL を、小さな型の組み合わせとして置いている。

* 型A: 1 つの WHERE 条件でしぼる SELECT
* 型B: 複数の WHERE 条件を OR でつないでしぼる SELECT
* これらを UNION（和集合）、INTERSECT（積集合）、EXCEPT（差集合）で組み合わせる

JOIN は将来の課題。データは `schema.sql` の商品表 1 つだけ。

## 形式

1 パターン 1 ファイルの素の `.sql` にしている。可視化プログラムが読むのは AI が書いた SQL そのものなので、題材も同じ形で持つ。
集合演算の結果には順序が無いので、ORDER BY は付けていない。

## 確認

`tests/test_patterns.py` が DuckDB で全パターンを実行し、期待する結果と、
集合演算と WHERE の論理演算の同値関係（UNION と OR、INTERSECT と AND、EXCEPT と AND NOT）を確かめる。

```
uv run pytest -q
```
