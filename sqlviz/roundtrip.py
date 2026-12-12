"""図から SQL を組み直し、元の SQL と同じ結果になるかを確かめる（往復検証）。

図が SQL の意味を正しく伝えているなら、図に描かれたものだけから SQL を書き直せて、
その SQL は元と同じ結果を返すはずである。ここではデータフロー図の部品の木
（dataflow.diagram_block の戻り値）を読み、人が図から読み取れる情報だけを使って SQL を組む。

* 円筒の表の名前、関門に書かれた文、赤い破線かどうか、合流点の円の塗り方（OR / UNION /
  INTERSECT / EXCEPT）、A・B の並び、結果の箱の列だけを読む。
* 中間形式（model.Query）は見ない。見てしまうと、図に描き漏らした情報があっても気づけない。
* 読み方の分からない部品や文があれば RoundTripError で断る。描き方を増やしたときに、
  ここを直さない限りテストが落ちるので、図と SQL の対応が崩れたまま広がらない。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

import duckdb

from sqlviz.model import CompareOp
from sqlviz.parse import parse_sql
from sqlviz.renderers.canvas import Block
from sqlviz.renderers.dataflow import (
    FrameBlock,
    GateBlock,
    ParallelBlock,
    ResultBlock,
    SeriesBlock,
    TableBlock,
    diagram_block,
)


class RoundTripError(ValueError):
    """図から SQL を組み直せなかった。"""


# describe._SUFFIX の逆引き。関門の文の末尾から比較の向きを読む。長い語尾から先に試す。
_SUFFIX_TO_OP: tuple[tuple[str, CompareOp], ...] = (
    ("より大きい", ">"),
    ("以外", "<>"),
    ("未満", "<"),
    ("以下", "<="),
    ("以上", ">="),
    ("", "="),
)

_STRING_GATE = re.compile(r"^(?P<col>\S+) が「(?P<val>.*)」(?P<suffix>\S*)$")
_NUMBER_GATE = re.compile(
    r"^(?P<col>\S+) が (?P<val>-?[0-9][0-9.]*)(?: (?P<suffix>\S+))?$"
)
_NEGATED = " ではない"
_ALL_ROWS = "すべての行"
_COLUMNS_PREFIX = "列: "


_PLAIN_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


@cache
def _keywords() -> frozenset[str]:
    con = duckdb.connect()
    try:
        # 列名に使えない予約語だけを集める（name などの非予約語は囲まずに書ける）。
        rows = con.execute(
            "SELECT keyword_name FROM duckdb_keywords()"
            " WHERE keyword_category <> 'unreserved'"
        ).fetchall()
    finally:
        con.close()
    return frozenset(str(row[0]).lower() for row in rows)


def quote_ident(name: str) -> str:
    """名前をそのまま書けるならそのまま、書けないときだけ二重引用符で囲む。"""
    if _PLAIN_IDENT.match(name) and name not in _keywords():
        return name
    return '"' + name.replace('"', '""') + '"'


def quote_string(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def gate_sql(label: str) -> str:
    """関門に書かれた 1 行（例: price が 2000 以上）を比較の SQL にする。"""
    m = _STRING_GATE.match(label)
    if m:
        value = quote_string(m["val"])
    else:
        m = _NUMBER_GATE.match(label)
        if not m:
            raise RoundTripError(f"関門の文を読めません: {label}")
        value = m["val"]
    suffix = m["suffix"] or ""
    for word, op in _SUFFIX_TO_OP:
        if suffix == word:
            return f"{quote_ident(m['col'])} {op} {value}"
    raise RoundTripError(f"関門の文の語尾を読めません: {label}")


def _nested(block: Block) -> str:
    """AND / OR の中に入れる式。まとまりは括弧で囲み、結びつく順を図のとおりにする。"""
    text = _cond_sql(block)
    return f"({text})" if isinstance(block, SeriesBlock | ParallelBlock) else text


def _cond_sql(block: Block) -> str:
    """条件を表す部品を WHERE の式にする。"""
    if isinstance(block, GateBlock):
        if not block.funnel:
            raise RoundTripError("漏斗の無い関門は条件として読めません。")
        if block.negated:
            label = block.label.removesuffix(_NEGATED)
            if label == block.label:
                raise RoundTripError(
                    f"赤い関門に「ではない」がありません: {block.label}"
                )
            return f"NOT ({gate_sql(label)})"
        return gate_sql(block.label)
    if isinstance(block, FrameBlock):
        return f"NOT ({_cond_sql(block.child)})"
    if isinstance(block, SeriesBlock):
        # 縦に並んだ関門はすべて通る: AND
        return " AND ".join(_nested(b) for b in block.children)
    if isinstance(block, ParallelBlock) and block.merge.style.kind == "or":
        # 横に分かれて合流する道はどれか 1 本: OR
        return " OR ".join(_nested(b.block) for b in block.branches)
    raise RoundTripError(f"条件として読めない部品です: {type(block).__name__}")


_SET_SQL = {"union": "UNION", "intersect": "INTERSECT", "except": "EXCEPT"}


def _query_sql(block: Block, table: str, columns: str) -> str:
    """表から結果までの間にある部品を、問い合わせ 1 つの SQL にする。"""
    if isinstance(block, ParallelBlock) and block.merge.style.kind in _SET_SQL:
        if len(block.branches) != 2:
            raise RoundTripError("集合演算の合流点には A と B の 2 本が必要です。")
        left, right = (_query_sql(b.block, table, columns) for b in block.branches)
        return f"({left})\n{_SET_SQL[block.merge.style.kind]}\n({right})"
    head = f"SELECT {columns} FROM {quote_ident(table)}"
    if isinstance(block, GateBlock) and not block.funnel:
        if block.label != _ALL_ROWS:
            raise RoundTripError(f"漏斗の無い関門を読めません: {block.label}")
        return head
    return f"{head}\nWHERE {_cond_sql(block)}"


def _columns_sql(result: ResultBlock) -> str:
    text = result.sub.removeprefix(_COLUMNS_PREFIX)
    if text == result.sub:
        raise RoundTripError(f"結果の箱の列を読めません: {result.sub}")
    if text == "すべての列":
        return "*"
    return ", ".join(quote_ident(name) for name in text.split(", "))


def diagram_to_sql(block: Block) -> str:
    """データフロー図の部品の木から SQL を組み直す。"""
    if not isinstance(block, SeriesBlock) or len(block.children) < 2:
        raise RoundTripError("図は「表 → … → 結果」の縦の並びである必要があります。")
    first, *middle, last = block.children
    if not isinstance(first, TableBlock) or not isinstance(last, ResultBlock):
        raise RoundTripError("図の先頭は表、最後は結果である必要があります。")
    columns = _columns_sql(last)
    if not middle:
        return f"SELECT {columns} FROM {quote_ident(first.name)}"
    if len(middle) != 1:
        raise RoundTripError(
            "表と結果の間の部品は 1 つにまとまっている必要があります。"
        )
    return _query_sql(middle[0], first.name, columns)


Row = tuple[Any, ...]


@dataclass(frozen=True)
class RoundTrip:
    """往復検証の結果。"""

    original_sql: str
    rebuilt_sql: str
    columns: tuple[str, ...]  # 元の SQL の結果の列名
    rebuilt_columns: tuple[str, ...]
    rows: tuple[Row, ...]  # 元の SQL の結果。並べ替えて持つ
    rebuilt_rows: tuple[Row, ...]

    @property
    def matches(self) -> bool:
        """列名と、行の多重集合（順序は問わない）が一致するか。"""
        return self.columns == self.rebuilt_columns and self.rows == self.rebuilt_rows


def _run(
    con: duckdb.DuckDBPyConnection, sql: str
) -> tuple[tuple[str, ...], tuple[Row, ...]]:
    cur = con.execute(sql)
    names = tuple(d[0] for d in cur.description or ())
    # 集合演算の結果には順序が無いので、並べ替えてから比べる。None も並べられるよう repr で比べる。
    rows = tuple(sorted(cur.fetchall(), key=repr))
    return names, rows


def round_trip(
    sql: str, con: duckdb.DuckDBPyConnection, *, block: Block | None = None
) -> RoundTrip:
    """SQL を図にし、図から組み直した SQL と結果を比べる。

    block を渡すと、SQL から描いた図の代わりにそれを読む（図を壊したときに検出できるかの確認用）。
    """
    if block is None:
        block = diagram_block(parse_sql(sql))
    rebuilt = diagram_to_sql(block)
    columns, rows = _run(con, sql)
    rebuilt_columns, rebuilt_rows = _run(con, rebuilt)
    return RoundTrip(sql, rebuilt, columns, rebuilt_columns, rows, rebuilt_rows)


def connect(setup: Sequence[str] = ()) -> duckdb.DuckDBPyConnection:
    """メモリ上の DuckDB を開き、準備の SQL（表の作成など）を順に流す。"""
    con = duckdb.connect()
    for statement in setup:
        con.execute(statement)
    return con
