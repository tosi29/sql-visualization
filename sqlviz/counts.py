"""図の各関門を通った行の数を、DuckDB で実際に数える。

図は SQL の意味を描くが、件数があれば「どこで絞られたか」まで読める。
数え方は図の形に合わせる。関門の手前までに通った条件をすべて AND でつなぎ、
その関門の条件を足して数える。中間形式から数えるための SQL を組み立て直すので、
組み立てた SQL の結果が元の SQL と一致することはテストで確かめる。

同じデータと同じ SQL からは、いつも同じ件数になる（乱数・時刻・順序に頼らない）。
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from sqlviz.model import BoolGroup, Compare, Cond, Not, Query, Select, Value


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(value: Value) -> str:
    if value.is_string:
        return "'" + value.text.replace("'", "''") + "'"
    return value.text


def cond_sql(cond: Cond) -> str:
    """条件を SQL の式にする。どの部分もかっこで囲み、結びつきの順を元のとおりに保つ。"""
    if isinstance(cond, Compare):
        return f"({_ident(cond.column)} {cond.op} {_literal(cond.value)})"
    if isinstance(cond, Not):
        return f"(NOT {cond_sql(cond.child)})"
    joiner = " AND " if cond.kind == "and" else " OR "
    return "(" + joiner.join(cond_sql(child) for child in cond.children) + ")"


def query_sql(query: Query) -> str:
    """問い合わせを SQL にする。集合演算の両側はかっこで囲む。"""
    if isinstance(query, Select):
        columns = ", ".join(c if c == "*" else _ident(c) for c in query.columns)
        sql = f"SELECT {columns} FROM {_ident(query.table)}"
        if query.where is not None:
            sql += f" WHERE {cond_sql(query.where)}"
        return sql
    return f"({query_sql(query.left)}) {query.kind.upper()} ({query_sql(query.right)})"


class Counter:
    """表の行を数える。図はこれを通してだけ件数を知る。"""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con

    @classmethod
    def from_sql(cls, script: str) -> Counter:
        """CREATE TABLE / INSERT の SQL からメモリ上のデータベースを作る。"""
        con = duckdb.connect()
        con.execute(script)
        return cls(con)

    @classmethod
    def from_file(cls, path: Path) -> Counter:
        return cls.from_sql(path.read_text(encoding="utf-8"))

    def _count(self, sql: str) -> int:
        row = self.con.execute(f"SELECT count(*) FROM ({sql})").fetchone()
        assert row is not None
        return int(row[0])

    def rows(self, table: str, conds: tuple[Cond, ...] = ()) -> int:
        """表のうち、conds のすべてに当てはまる行の数。conds が空なら全行。"""
        return self._count(
            query_sql(Select(table, ("*",), BoolGroup("and", conds) if conds else None))
        )

    def result(self, query: Query) -> int:
        """問い合わせの結果の行数。"""
        return self._count(query_sql(query))
