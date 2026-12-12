"""SQL から図を描く部分（sqlviz）のテスト。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from sqlviz import RENDERERS, Renderer, UnsupportedSQLError, parse_sql, summarize
from sqlviz.model import (
    BoolGroup,
    Compare,
    Join,
    Not,
    Select,
    SetOp,
    Value,
    where_drops_unmatched,
)
from sqlviz.renderers.dataflow import render as render_svg

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = ROOT / "patterns"
PATTERN_FILES = sorted(p.name for p in PATTERNS.glob("[0-9][0-9]_*.sql"))


def read(name: str) -> str:
    return (PATTERNS / name).read_text(encoding="utf-8")


def test_parse_single() -> None:
    assert parse_sql(read("01_single.sql")) == Select(
        table="products",
        columns=("id", "name", "category", "price"),
        where=Compare("category", "=", Value("文具", is_string=True)),
    )


def test_parse_or_and_set_operation() -> None:
    query = parse_sql(read("10_except_with_or.sql"))
    assert isinstance(query, SetOp)
    assert query.kind == "except"
    assert isinstance(query.left, Select)
    assert query.left.where == BoolGroup(
        "or",
        (
            Compare("category", "=", Value("文具", is_string=True)),
            Compare("category", "=", Value("雑貨", is_string=True)),
        ),
    )
    assert isinstance(query.right, Select)
    assert query.right.where == Compare("price", ">=", Value("2000", is_string=False))


def test_parse_flattens_nested_or_and_flips_constant_on_left() -> None:
    query = parse_sql("SELECT * FROM t WHERE (a = 1 OR b = 2) OR 5 <= c")
    assert isinstance(query, Select)
    assert query.where == BoolGroup(
        "or",
        (
            Compare("a", "=", Value("1", is_string=False)),
            Compare("b", "=", Value("2", is_string=False)),
            Compare("c", ">=", Value("5", is_string=False)),
        ),
    )


def test_parse_not() -> None:
    query = parse_sql("SELECT * FROM t WHERE NOT (a = 'x')")
    assert isinstance(query, Select)
    assert query.where == Not(Compare("a", "=", Value("x", is_string=True)))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM a RIGHT JOIN b ON a.id = b.id",
        "SELECT * FROM a FULL JOIN b ON a.id = b.id",
        "SELECT * FROM a CROSS JOIN b",
        "SELECT * FROM a JOIN b USING (id)",
        "SELECT * FROM a x JOIN b ON x.id = b.id",
        "SELECT * FROM a JOIN b ON a.id = b.id AND b.n > 1",
        "SELECT * FROM a JOIN b ON a.id = a.k",
        "SELECT * FROM a JOIN b ON a.id = b.id JOIN c ON b.id = c.id",
        "SELECT x FROM a JOIN b ON a.id = b.id",
        "SELECT a.x FROM a JOIN b ON a.id = b.id WHERE n = 1",
        "SELECT a.* FROM a JOIN b ON a.id = b.id",
        "SELECT a.x FROM a",
        "SELECT x FROM t UNION ALL SELECT x FROM t",
        "SELECT x FROM t UNION SELECT x FROM t UNION SELECT x FROM t",
        "SELECT category, count(*) FROM t GROUP BY category",
        "SELECT * FROM t WHERE a IN (SELECT a FROM u)",
        "SELECT * FROM t ORDER BY a",
        "WITH s AS (SELECT * FROM t) SELECT * FROM s",
        "SELECT * FROM t WHERE upper(a) = 'X'",
        "SELECT * FROM t WHERE a IS NULL",
    ],
)
def test_unsupported_sql_is_refused(sql: str) -> None:
    # 一部だけ描くと違う意味の図になるので、図にできない形は必ず断る。
    with pytest.raises(UnsupportedSQLError):
        parse_sql(sql)


def test_parse_join() -> None:
    assert parse_sql(read("13_inner_join_with_where.sql")) == Select(
        table="products",
        columns=("products.name", "orders.order_id", "orders.quantity"),
        where=Compare("products.category", "=", Value("食品", is_string=True)),
        join=Join("inner", "orders", "products.id", "orders.product_id"),
    )


def test_join_keys_are_ordered_left_then_right() -> None:
    # ON の左右を入れ替えても同じ意味なので、同じ中間形式・同じ図になる。
    a = parse_sql("SELECT * FROM p LEFT JOIN o ON p.id = o.pid")
    b = parse_sql("SELECT * FROM p LEFT JOIN o ON o.pid = p.id")
    assert a == b
    assert render_svg(a) == render_svg(b)


@pytest.mark.parametrize(
    ("where", "drops"),
    [
        ("o.n >= 2", True),
        ("NOT (o.n >= 2)", True),
        ("p.c = 'x' AND o.n >= 2", True),
        ("o.n >= 2 OR o.m = 1", True),
        ("p.c = 'x'", False),
        ("p.c = 'x' OR o.n >= 2", False),
        ("NOT (p.c = 'x' AND o.n >= 2)", False),
    ],
)
def test_where_drops_unmatched(where: str, drops: bool) -> None:
    # 右の表の列が空欄（NULL）だと比較は「不明」になる。条件全体が真になりえなければ、
    # LEFT JOIN で残した行は WHERE で必ず落ちる。
    query = parse_sql(f"SELECT * FROM p LEFT JOIN o ON p.id = o.pid WHERE {where}")
    assert isinstance(query, Select)
    assert where_drops_unmatched(query) is drops
    assert ("INNER JOIN と同じ" in render_svg(query)) is drops


def test_inner_join_never_warns() -> None:
    query = parse_sql("SELECT * FROM p JOIN o ON p.id = o.pid WHERE o.n >= 2")
    assert isinstance(query, Select)
    assert not where_drops_unmatched(query)


def test_inner_and_left_join_are_drawn_differently() -> None:
    inner = render_svg(parse_sql(read("11_inner_join.sql")))
    left = render_svg(parse_sql(read("12_left_join.sql")))
    # INNER は両側の相手が無い行が落ち、LEFT は左の行が迂回して残る。
    assert inner.count("ここで落ちる") == 2
    assert left.count("ここで落ちる") == 1
    assert "相手が無い products の行も残す" in left
    assert "相手が無い products の行も残す" not in inner


def test_join_inside_set_operation_is_refused_when_drawing() -> None:
    query = parse_sql(
        "SELECT a.x FROM a JOIN b ON a.id = b.id UNION SELECT a.x FROM a JOIN b ON a.id = b.id"
    )
    with pytest.raises(UnsupportedSQLError):
        render_svg(query)


def test_set_operation_over_two_tables_is_refused_when_drawing() -> None:
    query = parse_sql("SELECT x FROM a EXCEPT SELECT x FROM b")
    with pytest.raises(UnsupportedSQLError):
        render_svg(query)


@pytest.mark.parametrize(
    ("name", "summary"),
    [
        ("01_single.sql", "products から、category が「文具」の行を取り出す。"),
        (
            "02_or.sql",
            "products から、category が「食品」か、price が 2000 以上か、name が「タオル」の行を取り出す。",
        ),
        (
            "07_except.sql",
            "products から、【category が「文具」】の行のうち、【price が 1000 以上】の行に入らない行を取り出す。",
        ),
        (
            "11_inner_join.sql",
            "products と orders を「products.id = orders.product_id」で結びつけ、両方に相手がある組を取り出す。",
        ),
        (
            "14_left_join_where_right.sql",
            "products に orders を「products.id = orders.product_id」で結びつけ"
            "（相手が無い products の行も残し）、orders.quantity が 2 以上の組を取り出す。"
            "ただしこの条件では、相手が無い products の行は 1 行も残らない。",
        ),
    ],
)
def test_summary(name: str, summary: str) -> None:
    assert summarize(parse_sql(read(name))) == summary


@pytest.mark.parametrize("name", PATTERN_FILES)
def test_every_pattern_is_drawn(name: str) -> None:
    svg = render_svg(parse_sql(read(name)))
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert svg.endswith("</svg>")


def test_except_draws_the_removed_side_differently() -> None:
    # EXCEPT は向きを取り違えやすいので、除く側（B）は赤い破線で描き分ける。
    svg = render_svg(parse_sql(read("07_except.sql")))
    assert "除く" in svg
    assert 'stroke="#dc2626" stroke-width="2" stroke-dasharray="6 4"' in svg
    union = render_svg(parse_sql(read("05_union.sql")))
    assert "stroke-dasharray" not in union


def test_swapping_except_sides_changes_the_diagram() -> None:
    a = "SELECT * FROM t WHERE x = 1"
    b = "SELECT * FROM t WHERE y = 2"
    assert render_svg(parse_sql(f"{a} EXCEPT {b}")) != render_svg(
        parse_sql(f"{b} EXCEPT {a}")
    )


@pytest.mark.parametrize("name", PATTERN_FILES)
def test_same_sql_gives_same_svg(name: str) -> None:
    sql = read(name)
    assert render_svg(parse_sql(sql)) == render_svg(parse_sql(sql))


def test_same_svg_across_processes() -> None:
    # 別のプロセス・別のハッシュ乱数でも同じ図になることを確かめる。
    script = (
        "import sys; from pathlib import Path; from sqlviz import RENDERERS, parse_sql;"
        "print('\\n'.join(r.draw(parse_sql(Path(p).read_text(encoding='utf-8')))"
        " for p in sys.argv[1:] for r in RENDERERS))"
    )
    paths = [str(PATTERNS / name) for name in PATTERN_FILES]
    outputs = []
    for seed in ("1", "2"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        result = subprocess.run(
            [sys.executable, "-c", script, *paths],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        outputs.append(result.stdout)
    assert outputs[0] == outputs[1]
    assert outputs[0].count("<svg") == len(PATTERN_FILES) * len(RENDERERS)


def test_renderer_keys_are_unique_and_simple() -> None:
    keys = [r.key for r in RENDERERS]
    assert len(keys) == len(set(keys))
    assert all(k.isascii() and k.isidentifier() and k.islower() for k in keys)


@pytest.mark.parametrize("renderer", RENDERERS, ids=lambda r: r.key)
@pytest.mark.parametrize("name", PATTERN_FILES)
def test_every_renderer_is_deterministic(renderer: Renderer, name: str) -> None:
    sql = read(name)
    try:
        first = renderer.draw(parse_sql(sql))
    except UnsupportedSQLError:
        # 描けない形を断るのは構わない。ただし毎回同じように断ること。
        with pytest.raises(UnsupportedSQLError):
            renderer.draw(parse_sql(sql))
        return
    assert first == renderer.draw(parse_sql(sql))


def test_and_binds_before_or_in_the_diagram() -> None:
    # 括弧なしの AND と OR の混在は、AND が先に結びつく。図では値段の関門が
    # 雑貨の道の中だけに入り、括弧で OR を先にくくった版とは形が変わる。
    mixed = parse_sql(read("04_and_or_without_parens.sql"))
    or_first = parse_sql(
        "SELECT id, name, category, price FROM products"
        " WHERE (category = '文具' OR category = '雑貨') AND price >= 1000"
    )
    assert isinstance(mixed, Select)
    assert isinstance(mixed.where, BoolGroup)
    assert mixed.where.kind == "or"
    assert mixed.where.children[1] == BoolGroup(
        "and",
        (
            Compare("category", "=", Value("雑貨", is_string=True)),
            Compare("price", ">=", Value("1000", is_string=False)),
        ),
    )
    assert render_svg(mixed) != render_svg(or_first)
    assert summarize(mixed) == (
        "products から、category が「文具」か、"
        "〔category が「雑貨」で、price が 1000 以上〕の行を取り出す。"
    )
