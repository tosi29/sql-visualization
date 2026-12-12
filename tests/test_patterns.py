"""patterns/ の SQL を DuckDB で実行し、結果と同値関係を確かめる。"""

from pathlib import Path

import duckdb
import pytest

PATTERNS = Path(__file__).resolve().parent.parent / "patterns"

# 1 つの表を読むパターンが返すべき商品 ID。集合演算の結果に順序は無いので、集合で比べる。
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

# JOIN のパターンが返すべき（商品名, 注文番号）。JOIN では同じ商品が何行にもなりうるので、
# 重複も数えて比べる（並べ替えた list で持つ）。注文の無い商品の注文番号は None。
EXPECTED_JOIN_ROWS: dict[str, list[tuple[str, int | None]]] = {
    # 注文の無い商品と、商品表に無い注文 107 が消える。ノートとコーヒー豆は 2 行になる。
    "11_inner_join.sql": [
        ("コーヒー豆", 104),
        ("コーヒー豆", 105),
        ("ノート", 101),
        ("ノート", 102),
        ("マグカップ", 103),
        ("紅茶", 106),
    ],
    # 11 に、注文の無い 7 商品が空欄付きで加わる。注文 107 は消えたまま。
    "12_left_join.sql": [
        ("クッキー", None),
        ("コーヒー豆", 104),
        ("コーヒー豆", 105),
        ("タオル", None),
        ("トートバッグ", None),
        ("ノート", 101),
        ("ノート", 102),
        ("ハンドクリーム", None),
        ("ボールペン", None),
        ("マグカップ", 103),
        ("万年筆", None),
        ("傘", None),
        ("紅茶", 106),
    ],
    "13_inner_join_with_where.sql": [
        ("コーヒー豆", 104),
        ("コーヒー豆", 105),
        ("紅茶", 106),
    ],
    "14_left_join_where_right.sql": [
        ("コーヒー豆", 105),
        ("ノート", 101),
        ("マグカップ", 103),
        ("紅茶", 106),
    ],
    # 注文の無い雑貨（トートバッグ・傘）は残る。
    "15_left_join_where_left.sql": [
        ("トートバッグ", None),
        ("マグカップ", 103),
        ("傘", None),
    ],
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
    assert files == set(EXPECTED_IDS) | set(EXPECTED_JOIN_ROWS)


@pytest.mark.parametrize("name", sorted(EXPECTED_IDS))
def test_pattern_result(con: duckdb.DuckDBPyConnection, name: str) -> None:
    result = ids(con, (PATTERNS / name).read_text(encoding="utf-8"))
    # 集合演算は重複を消すので、行の重複も無いはず。
    assert len(result) == len(set(result))
    assert set(result) == EXPECTED_IDS[name]


def join_rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[tuple[str, int | None]]:
    rows = [(row[0], row[1]) for row in con.execute(sql).fetchall()]
    return sorted(rows, key=lambda r: (r[0], -1 if r[1] is None else r[1]))


@pytest.mark.parametrize("name", sorted(EXPECTED_JOIN_ROWS))
def test_join_pattern_result(con: duckdb.DuckDBPyConnection, name: str) -> None:
    sql = (PATTERNS / name).read_text(encoding="utf-8")
    assert join_rows(con, sql) == EXPECTED_JOIN_ROWS[name]


# LEFT JOIN でも、WHERE で右の表の列をしぼると、空欄（NULL）の行は条件が真にならず落ちる。
# 14 は INNER JOIN に書き換えても同じ結果になる。図はこの食い違いを注意書きで示す。
def test_left_join_filtered_on_right_equals_inner_join(
    con: duckdb.DuckDBPyConnection,
) -> None:
    left = (PATTERNS / "14_left_join_where_right.sql").read_text(encoding="utf-8")
    inner = left.replace("LEFT JOIN", "INNER JOIN")
    assert inner != left
    assert join_rows(con, left) == join_rows(con, inner)


# 左の表の列でしぼる 15 では、INNER JOIN に書き換えると注文の無い商品が消えて結果が変わる。
def test_left_join_filtered_on_left_differs_from_inner_join(
    con: duckdb.DuckDBPyConnection,
) -> None:
    left = (PATTERNS / "15_left_join_where_left.sql").read_text(encoding="utf-8")
    inner = left.replace("LEFT JOIN", "INNER JOIN")
    assert join_rows(con, left) != join_rows(con, inner)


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
