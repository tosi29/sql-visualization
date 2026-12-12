"""2 つの SQL の差分（sqlviz.diff）と差分図（renderers.dataflow_diff）のテスト。"""

from pathlib import Path

import duckdb
import pytest

from catalog.diffs import find_diffs, load_case, split_case
from sqlviz import parse_sql
from sqlviz.diff import (
    CondSame,
    GateChanged,
    GroupDiff,
    QuerySame,
    Regrouped,
    SelectDiff,
    SetOpDiff,
    diff_queries,
)
from sqlviz.renderers.dataflow_diff import render_diff

ROOT = Path(__file__).resolve().parent.parent
DIFFS = ROOT / "diffs"
BASE = "SELECT id, name, category, price FROM products"


def diff(before: str, after: str):
    return diff_queries(parse_sql(before), parse_sql(after))


def where(before: str, after: str):
    d = diff(f"{BASE} WHERE {before}", f"{BASE} WHERE {after}")
    assert isinstance(d.body, SelectDiff)
    return d


def test_same_query_has_no_changes() -> None:
    d = diff(f"{BASE} WHERE price >= 1000", f"{BASE} WHERE 1000 <= price")
    assert d.changes == ()
    assert d.body == QuerySame("same", parse_sql(f"{BASE} WHERE price >= 1000"))


def test_added_gate() -> None:
    d = where("category = '雑貨'", "category = '雑貨' AND price >= 1000")
    assert d.changes == ("関門「price が 1000 以上」を追加",)
    assert isinstance(d.body, SelectDiff)
    group = d.body.where
    assert isinstance(group, GroupDiff) and group.kind == "and"
    assert [type(c) for c in group.children] == [CondSame, CondSame]
    assert [c.status for c in group.children if isinstance(c, CondSame)] == [
        "same",
        "added",
    ]


def test_removed_branch() -> None:
    d = where("category = '雑貨' OR category = '食品'", "category = '雑貨'")
    assert d.changes == ("関門「category が「食品」」を削除",)


def test_changed_value_is_paired_by_column() -> None:
    d = where(
        "category = '雑貨' AND price >= 1000", "category = '雑貨' AND price >= 2000"
    )
    assert d.changes == ("関門「price が 1000 以上」を「price が 2000 以上」に変更",)
    assert isinstance(d.body, SelectDiff)
    group = d.body.where
    assert isinstance(group, GroupDiff)
    assert isinstance(group.children[1], GateChanged)


def test_negation_is_a_change_of_the_same_gate() -> None:
    d = where("price >= 1000", "NOT (price >= 1000)")
    assert d.changes == (
        "関門「price が 1000 以上」を「price が 1000 以上 ではない」に変更",
    )


def test_different_column_is_removed_and_added() -> None:
    d = where("price >= 1000", "category = '雑貨'")
    assert d.changes == (
        "関門「price が 1000 以上」を削除",
        "関門「category が「雑貨」」を追加",
    )


def test_or_to_and() -> None:
    d = where(
        "category = '雑貨' OR price >= 1000", "category = '雑貨' AND price >= 1000"
    )
    assert d.changes == (
        "条件のつなぎ方を「どれかを通れば残る（OR）」から「すべて通る必要がある（AND）」に変更",
    )
    assert isinstance(d.body, SelectDiff)
    group = d.body.where
    assert isinstance(group, GroupDiff)
    assert (group.kind, group.before_kind) == ("and", "or")


def test_moving_parentheses_is_one_change() -> None:
    d = where(
        "category = '文具' OR category = '雑貨' AND price >= 1000",
        "(category = '文具' OR category = '雑貨') AND price >= 1000",
    )
    assert isinstance(d.body, SelectDiff)
    assert isinstance(d.body.where, Regrouped)
    assert len(d.changes) == 1


def test_set_kind_change() -> None:
    a, b = f"{BASE} WHERE category = '文具'", f"{BASE} WHERE price >= 1000"
    d = diff(f"{a} UNION {b}", f"{a} EXCEPT {b}")
    assert isinstance(d.body, SetOpDiff)
    assert (d.body.kind, d.body.before_kind) == ("except", "union")
    assert d.body.left == QuerySame("same", parse_sql(a))


def test_added_set_operation_keeps_the_old_query_as_a() -> None:
    a, b = f"{BASE} WHERE category = '文具'", f"{BASE} WHERE price >= 2000"
    d = diff(a, f"{a} UNION {b}")
    assert isinstance(d.body, SetOpDiff) and d.body.status == "added"
    assert d.body.left == QuerySame("same", parse_sql(a))
    assert d.body.right == QuerySame("added", parse_sql(b))
    removed = diff(f"{a} UNION {b}", a)
    assert isinstance(removed.body, SetOpDiff) and removed.body.status == "removed"


def test_columns_change() -> None:
    d = diff(
        f"{BASE} WHERE price >= 1000", "SELECT id FROM products WHERE price >= 1000"
    )
    assert d.columns_before == ("id", "name", "category", "price")
    assert d.changes == ("結果の列を「id, name, category, price」から「id」に変更",)


def test_split_case() -> None:
    header, before, after = split_case(
        "-- 見出し\n-- 説明\nSELECT 1;\n-- 書き直し後\nSELECT 2;\n"
    )
    assert header == ["見出し", "説明"]
    assert (before, after) == ("SELECT 1;", "SELECT 2;")


CASES = [p.name for p in find_diffs(DIFFS)]


def test_there_are_cases() -> None:
    assert len(CASES) >= 5


@pytest.mark.parametrize("name", CASES)
def test_case_draws_and_has_changes(name: str) -> None:
    case = load_case(DIFFS / name)
    assert case.error is None
    assert case.changes
    assert case.diff_svg is not None and case.diff_svg.startswith("<svg")


@pytest.mark.parametrize("name", CASES)
def test_case_sql_runs_on_duckdb(name: str) -> None:
    _, before, after = split_case((DIFFS / name).read_text(encoding="utf-8"))
    con = duckdb.connect()
    con.execute((ROOT / "patterns" / "schema.sql").read_text(encoding="utf-8"))
    con.execute(before).fetchall()
    con.execute(after).fetchall()


@pytest.mark.parametrize("name", CASES)
def test_diff_svg_is_deterministic(name: str) -> None:
    _, before, after = split_case((DIFFS / name).read_text(encoding="utf-8"))
    first = render_diff(diff(before, after))
    second = render_diff(diff(before, after))
    assert first == second


def test_marks_appear_in_svg() -> None:
    svg = render_diff(where("category = '雑貨'", "category = '雑貨' AND price >= 1000"))
    assert "追加" in svg and "削除" not in svg
    svg = render_diff(where("category = '雑貨' AND price >= 1000", "category = '雑貨'"))
    assert "削除" in svg and 'opacity="0.45"' in svg
