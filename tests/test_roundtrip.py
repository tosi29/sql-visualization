"""図から組み直した SQL が、元の SQL と同じ結果を返すことを確かめる（往復検証）。

patterns/ のすべてについて回すので、描き方を増やしても図が SQL の意味を保っているかが分かる。
"""

from pathlib import Path

import duckdb
import pytest

from sqlviz import parse_sql
from sqlviz.renderers.dataflow import (
    MERGES,
    GateBlock,
    MergeBlock,
    ParallelBlock,
    SeriesBlock,
    diagram_block,
)
from sqlviz.roundtrip import (
    RoundTripError,
    connect,
    diagram_to_sql,
    gate_sql,
    round_trip,
)

PATTERNS = Path(__file__).resolve().parent.parent / "patterns"
PATTERN_FILES = sorted(p.name for p in PATTERNS.glob("[0-9][0-9]_*.sql"))


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    return connect([(PATTERNS / "schema.sql").read_text(encoding="utf-8")])


@pytest.mark.parametrize("name", PATTERN_FILES)
def test_pattern_round_trip(con: duckdb.DuckDBPyConnection, name: str) -> None:
    sql = (PATTERNS / name).read_text(encoding="utf-8")
    result = round_trip(sql, con)
    assert result.matches, result.rebuilt_sql
    # 結果が空だと一致しても何も確かめていないのと同じなので、題材は 1 行以上返すこと。
    assert result.rows
    # 組み直した SQL は、元と同じ中間形式に戻り、同じ図になる（図 → SQL → 図 が一周する）。
    assert parse_sql(result.rebuilt_sql) == parse_sql(sql)


# patterns/ に無い書き方も、図の部品をひととおり通るように確かめる。
EXTRA = [
    # まとまり全体の否定（枠で囲む）
    "SELECT * FROM products WHERE NOT (category = '文具' OR price < 500)",
    # すべての比較の向き、定数が左にある比較、1 つの関門の否定
    "SELECT id FROM products WHERE price <> 900 AND NOT price > 3000 AND 1000 >= price",
    "SELECT id FROM products WHERE price < 1000 OR price <= 300 OR price = 2500",
    # 条件なし
    "SELECT id FROM products",
    # 集合演算の入れ子と、引用符を含む文字列
    "(SELECT id FROM products WHERE price > 1000 UNION SELECT id FROM products"
    " WHERE category = '食品') EXCEPT SELECT id FROM products WHERE name = 'O''Brien'",
    # 負の数と小数
    "SELECT id FROM products WHERE price > -1.5",
    # OR を括弧で先に結ぶ（04 と結果が違う書き方）
    "SELECT id FROM products WHERE (category = '文具' OR category = '雑貨') AND price >= 1000",
    # 集合演算の片側が条件なし
    "SELECT id FROM products EXCEPT SELECT id FROM products WHERE category = '食品'",
]


@pytest.mark.parametrize("sql", EXTRA)
def test_extra_round_trip(con: duckdb.DuckDBPyConnection, sql: str) -> None:
    result = round_trip(sql, con)
    assert result.matches, result.rebuilt_sql
    assert parse_sql(result.rebuilt_sql) == parse_sql(sql)


@pytest.mark.xfail(
    strict=True,
    reason="図は結果の列を 1 か所にしか描かないので、集合演算の B 側だけ列が違うと描き漏らす",
)
def test_set_operation_with_different_columns(con: duckdb.DuckDBPyConnection) -> None:
    # 往復検証で見つかった、図に描かれない情報。直したらこの xfail が外れて知らせてくれる。
    sql = (
        "SELECT id, name FROM products WHERE category = '文具'"
        " EXCEPT SELECT id, category FROM products WHERE price > 1000"
    )
    assert round_trip(sql, con).matches


# 図を壊したときに、往復検証が食い違いを見つけられることを確かめる。
# 何を渡しても一致と答える検証では意味が無いので、検出力そのものを試す。
def _swap_branches(block: ParallelBlock) -> ParallelBlock:
    a, b = block.branches
    return ParallelBlock([b, a], block.merge)


def test_detects_swapped_except(con: duckdb.DuckDBPyConnection) -> None:
    sql = (PATTERNS / "07_except.sql").read_text(encoding="utf-8")
    diagram = diagram_block(parse_sql(sql))
    assert isinstance(diagram, SeriesBlock)
    table, body, result = diagram.children
    assert isinstance(body, ParallelBlock)
    broken = SeriesBlock([table, _swap_branches(body), result])
    assert not round_trip(sql, con, block=broken).matches


def test_detects_wrong_merge(con: duckdb.DuckDBPyConnection) -> None:
    sql = (PATTERNS / "06_intersect.sql").read_text(encoding="utf-8")
    diagram = diagram_block(parse_sql(sql))
    assert isinstance(diagram, SeriesBlock)
    table, body, result = diagram.children
    assert isinstance(body, ParallelBlock)
    broken = SeriesBlock(
        [
            table,
            ParallelBlock(
                body.branches, MergeBlock(MERGES["union"], body.merge.colors)
            ),
            result,
        ]
    )
    assert not round_trip(sql, con, block=broken).matches


def test_detects_missing_negation(con: duckdb.DuckDBPyConnection) -> None:
    sql = "SELECT id FROM products WHERE NOT category = '文具'"
    diagram = diagram_block(parse_sql(sql))
    assert isinstance(diagram, SeriesBlock)
    table, gate, result = diagram.children
    assert isinstance(gate, GateBlock) and gate.negated
    broken = SeriesBlock(
        [table, GateBlock(gate.label.removesuffix(" ではない")), result]
    )
    assert not round_trip(sql, con, block=broken).matches


def test_detects_and_or_precedence(con: duckdb.DuckDBPyConnection) -> None:
    # 04 の図を「OR を先に結ぶ」図に差し替えると、結果が変わることを見つける。
    sql = (PATTERNS / "04_and_or_without_parens.sql").read_text(encoding="utf-8")
    or_first = (
        "SELECT id, name, category, price FROM products"
        " WHERE (category = '文具' OR category = '雑貨') AND price >= 1000"
    )
    broken = diagram_block(parse_sql(or_first))
    assert not round_trip(sql, con, block=broken).matches


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("category が「文具」", "category = '文具'"),
        ("category が「文具」以外", "category <> '文具'"),
        ("price が 2000 以上", "price >= 2000"),
        ("price が 2000 以下", "price <= 2000"),
        ("price が 2000 未満", "price < 2000"),
        ("price が 2000 より大きい", "price > 2000"),
        ("price が 2000", "price = 2000"),
        ("order が 1", '"order" = 1'),
    ],
)
def test_gate_sql(label: str, expected: str) -> None:
    assert gate_sql(label) == expected


@pytest.mark.parametrize("label", ["price は 2000 以上", "price が 2000 くらい", ""])
def test_unreadable_gate_is_rejected(label: str) -> None:
    with pytest.raises(RoundTripError):
        gate_sql(label)


def test_unknown_block_is_rejected() -> None:
    # 読み方を決めていない部品が出てきたら、黙って読み飛ばさずに断る。
    with pytest.raises(RoundTripError):
        diagram_to_sql(GateBlock("price が 1 以上"))
