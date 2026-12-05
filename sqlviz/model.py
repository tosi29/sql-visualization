"""図にできる SQL の中間形式。

SQL の構文木はそのまま描くには細かすぎるので、図の部品に対応する形へ落とす。

* 条件（Cond）: 比較 1 つ（Compare）、その否定（Not）、AND / OR のまとまり（BoolGroup）
* 問い合わせ（Query）: 1 つの表から条件でしぼる SELECT、または 2 つの問い合わせを
  集合演算で組み合わせたもの（SetOp）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CompareOp = Literal["=", "<>", "<", "<=", ">", ">="]
BoolKind = Literal["and", "or"]
SetKind = Literal["union", "intersect", "except"]


@dataclass(frozen=True)
class Value:
    """比較の右辺に来る定数。文字列かどうかで見せ方を変える。"""

    text: str
    is_string: bool


@dataclass(frozen=True)
class Compare:
    """「列 演算子 定数」の形の比較。定数が左にあっても列を左にそろえて持つ。"""

    column: str
    op: CompareOp
    value: Value


@dataclass(frozen=True)
class Not:
    child: Cond


@dataclass(frozen=True)
class BoolGroup:
    kind: BoolKind
    children: tuple[Cond, ...]


Cond = Compare | Not | BoolGroup


@dataclass(frozen=True)
class Select:
    """1 つの表から、条件に当てはまる行を取り出す。where が None なら全行。"""

    table: str
    columns: tuple[str, ...]
    where: Cond | None


@dataclass(frozen=True)
class SetOp:
    """2 つの問い合わせの結果を、行の集合として組み合わせる（重複は 1 行にまとまる）。"""

    kind: SetKind
    left: Query
    right: Query


Query = Select | SetOp


def tables(query: Query) -> tuple[str, ...]:
    """問い合わせが読む表の名前を、初めて出てきた順に重複なしで返す。"""
    if isinstance(query, Select):
        return (query.table,)
    seen: list[str] = []
    for name in tables(query.left) + tables(query.right):
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def output_columns(query: Query) -> tuple[str, ...]:
    """結果の列。集合演算では SQL の決まりどおり左端の SELECT の列名になる。"""
    if isinstance(query, Select):
        return query.columns
    return output_columns(query.left)
