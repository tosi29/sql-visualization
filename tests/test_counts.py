"""関門ごとの件数（sqlviz.counts と、件数つきのデータフロー図）のテスト。"""

import re
from pathlib import Path

import pytest

from catalog.build import build
from sqlviz import Counter, parse_sql
from sqlviz.counts import query_sql
from sqlviz.renderers.dataflow import render

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = ROOT / "patterns"
SCHEMA = PATTERNS / "schema.sql"
PATTERN_FILES = sorted(p.name for p in PATTERNS.glob("[0-9][0-9]_*.sql"))


@pytest.fixture(scope="module")
def counter() -> Counter:
    return Counter.from_file(SCHEMA)


def labels(svg: str) -> list[str]:
    """図に書かれた「N 件」を、描かれた順に返す。"""
    return re.findall(r">([\d,]+) 件<", svg)


@pytest.mark.parametrize("name", PATTERN_FILES)
def test_rebuilt_sql_gives_the_same_rows(counter: Counter, name: str) -> None:
    # 件数は中間形式から組み立て直した SQL で数えるので、元の SQL と同じ結果になることを確かめる。
    sql = (PATTERNS / name).read_text(encoding="utf-8")
    query = parse_sql(sql)
    original = sorted(counter.con.execute(sql).fetchall())
    rebuilt = sorted(counter.con.execute(query_sql(query)).fetchall())
    assert rebuilt == original
    assert counter.result(query) == len(original)


def test_and_gates_count_what_passed_the_earlier_gates(counter: Counter) -> None:
    # 雑貨は 3 件、そのうち 1000 円以上は 2 件（トートバッグと傘）。
    svg = render(parse_sql((PATTERNS / "03_and.sql").read_text("utf-8")), "", counter)
    assert labels(svg) == ["11", "3", "2"]
    assert ">結果 2 件<" in svg


def test_or_branches_each_receive_every_row(counter: Counter) -> None:
    # 横に分かれた道は、どれも分かれる前の 11 件を受け取り、合流で重なりがまとまる。
    svg = render(
        parse_sql(
            "SELECT * FROM products WHERE category = '雑貨' OR price >= 1000",
        ),
        "",
        counter,
    )
    # 表から 11 件 → 各枝へ 11 件 → 雑貨 3 件 / 1000 円以上 5 件 → 重なり 2 件をまとめて 6 件
    assert labels(svg) == ["11", "11", "3", "11", "5", "6"]
    assert ">結果 6 件<" in svg


def test_set_operation_counts_each_side_and_the_result(counter: Counter) -> None:
    svg = render(
        parse_sql((PATTERNS / "07_except.sql").read_text("utf-8")), "", counter
    )
    # 文具 3 件から、1000 円以上の 5 件に入るもの（万年筆）を除いて 2 件。
    assert labels(svg) == ["11", "11", "3", "11", "5", "2"]
    assert ">結果 2 件<" in svg


def test_negated_group_counts_follow_sql_semantics(counter: Counter) -> None:
    sql = (
        "SELECT * FROM products"
        " WHERE NOT (category = '文具' OR price >= 1000) AND price > 500"
    )
    query = parse_sql(sql)
    svg = render(query, "", counter)
    expected = len(counter.con.execute(sql).fetchall())
    assert f">結果 {expected} 件<" in svg
    assert labels(svg)[-1] == str(expected)


def test_line_width_follows_the_count(counter: Counter) -> None:
    svg = render(parse_sql((PATTERNS / "03_and.sql").read_text("utf-8")), "", counter)
    widths = [float(w) for w in re.findall(r'stroke-width="([\d.]+)" ?[^>]*/>', svg)]
    # 全行の 11 件が最も太く（12）、件数が減ると細くなる。
    assert max(widths) == 12
    assert any(2 < w < 12 for w in widths)


@pytest.mark.parametrize("name", PATTERN_FILES)
def test_counted_diagram_is_deterministic(counter: Counter, name: str) -> None:
    query = parse_sql((PATTERNS / name).read_text("utf-8"))
    assert render(query, "", counter) == render(query, "", Counter.from_file(SCHEMA))


@pytest.mark.parametrize("name", PATTERN_FILES)
def test_without_counter_nothing_is_counted(name: str) -> None:
    svg = render(parse_sql((PATTERNS / name).read_text("utf-8")))
    assert " 件<" not in svg
    assert 'stroke-width="2"' in svg


def test_catalog_draws_counts_from_schema(tmp_path: Path) -> None:
    build(PATTERNS, tmp_path)
    page = (tmp_path / "patterns" / "03_and.html").read_text(encoding="utf-8")
    assert ">結果 2 件<" in page


def test_catalog_falls_back_when_the_table_is_missing(tmp_path: Path) -> None:
    # サンプルデータに無い表を読む SQL は、件数なしの図にする（図そのものは出す）。
    src = tmp_path / "patterns"
    src.mkdir()
    (src / "schema.sql").write_text("CREATE TABLE a (x INTEGER);", encoding="utf-8")
    (src / "01_other.sql").write_text(
        "-- 別の表\nSELECT * FROM b WHERE x = 1;\n", encoding="utf-8"
    )
    build(src, tmp_path / "out")
    page = (tmp_path / "out" / "patterns" / "01_other.html").read_text("utf-8")
    assert "<svg" in page
    assert " 件<" not in page
