"""patterns/ の SQL を DuckDB で実行し、結果と同値関係を確かめる。"""

from pathlib import Path

import duckdb
import pytest

PATTERNS = Path(__file__).resolve().parent.parent / "patterns"

# 各パターンが返すべき商品 ID。集合演算の結果に順序は無いので、集合で比べる。
EXPECTED_IDS: dict[str, set[int]] = {
    "01_single.sql": {1, 2, 3},
    "02_or.sql": {3, 6, 7, 8, 9, 11},
    "03_and.sql": {5, 6},
    "04_and_or_without_parens.sql": {1, 2, 3, 5, 6},
    "05_union.sql": {1, 2, 3, 6},
    "06_intersect.sql": {3},
    "07_except.sql": {1, 2},
    "08_union_with_or.sql": {1, 2, 4, 5, 6, 7, 8, 9, 10},
    "09_intersect_with_or.sql": {4, 8, 9},
    "10_except_with_or.sql": {1, 2, 4, 5},
}


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute((PATTERNS / "schema.sql").read_text(encoding="utf-8"))
    return con


def ids(con: duckdb.DuckDBPyConnection, sql: str) -> list[int]:
    return [row[0] for row in con.execute(sql).fetchall()]


def test_every_pattern_has_expectation() -> None:
    files = {p.name for p in PATTERNS.glob("[0-9][0-9]_*.sql")}
    assert files == set(EXPECTED_IDS)


@pytest.mark.parametrize("name", sorted(EXPECTED_IDS))
def test_pattern_result(con: duckdb.DuckDBPyConnection, name: str) -> None:
    result = ids(con, (PATTERNS / name).read_text(encoding="utf-8"))
    # 集合演算は重複を消すので、行の重複も無いはず。
    assert len(result) == len(set(result))
    assert set(result) == EXPECTED_IDS[name]


# 集合演算と、1 つの WHERE の中の論理演算が同じ結果になることを確かめる。
# 図のルールを決めるときの手がかりになる。
@pytest.mark.parametrize(
    ("name", "where"),
    [
        ("05_union.sql", "category = '文具' OR price >= 2000"),
        ("06_intersect.sql", "category = '文具' AND price >= 1000"),
        ("07_except.sql", "category = '文具' AND NOT (price >= 1000)"),
    ],
)
def test_set_operation_matches_where(
    con: duckdb.DuckDBPyConnection, name: str, where: str
) -> None:
    by_set = ids(con, (PATTERNS / name).read_text(encoding="utf-8"))
    by_where = ids(con, f"SELECT id FROM products WHERE {where}")
    assert set(by_set) == set(by_where)


# AND は OR より先に結びつく。括弧なしの 04 は「文具、または（雑貨で 1000 円以上）」で、
# OR 側を括弧で囲んだ書き方とは結果が違う。図はこの違いを描き分ける必要がある。
def test_and_binds_before_or(con: duckdb.DuckDBPyConnection) -> None:
    unparenthesized = set(
        ids(
            con, (PATTERNS / "04_and_or_without_parens.sql").read_text(encoding="utf-8")
        )
    )
    and_first = set(
        ids(
            con,
            "SELECT id FROM products"
            " WHERE category = '文具' OR (category = '雑貨' AND price >= 1000)",
        )
    )
    or_first = set(
        ids(
            con,
            "SELECT id FROM products"
            " WHERE (category = '文具' OR category = '雑貨') AND price >= 1000",
        )
    )
    assert unparenthesized == and_first
    assert unparenthesized != or_first
    assert or_first == {3, 5, 6}
