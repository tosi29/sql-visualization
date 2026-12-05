"""patterns/ の SQL を DuckDB で実行し、結果と同値関係を確かめる。"""

from pathlib import Path

import duckdb
import pytest

PATTERNS = Path(__file__).resolve().parent.parent / "patterns"

# 各パターンが返すべき商品 ID。集合演算の結果に順序は無いので、集合で比べる。
EXPECTED_IDS: dict[str, set[int]] = {
    "01_single.sql": {1, 2, 3},
    "02_or.sql": {3, 6, 7, 8, 9, 11},
    "03_union.sql": {1, 2, 3, 6},
    "04_intersect.sql": {3},
    "05_except.sql": {1, 2},
    "06_union_with_or.sql": {1, 2, 4, 5, 6, 7, 8, 9, 10},
    "07_intersect_with_or.sql": {4, 8, 9},
    "08_except_with_or.sql": {1, 2, 4, 5},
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
        ("03_union.sql", "category = '文具' OR price >= 2000"),
        ("04_intersect.sql", "category = '文具' AND price >= 1000"),
        ("05_except.sql", "category = '文具' AND NOT (price >= 1000)"),
    ],
)
def test_set_operation_matches_where(
    con: duckdb.DuckDBPyConnection, name: str, where: str
) -> None:
    by_set = ids(con, (PATTERNS / name).read_text(encoding="utf-8"))
    by_where = ids(con, f"SELECT id FROM products WHERE {where}")
    assert set(by_set) == set(by_where)
