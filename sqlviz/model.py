"""図にできる SQL の中間形式。

SQL の構文木はそのまま描くには細かすぎるので、図の部品に対応する形へ落とす。

* 条件（Cond）: 比較 1 つ（Compare）、その否定（Not）、AND / OR のまとまり（BoolGroup）
* 問い合わせ（Query）: 1 つの表から条件でしぼる SELECT、または 2 つの問い合わせを
  集合演算で組み合わせたもの（SetOp）
* 結合（Join）: SELECT が読む表に、もう 1 つの表を等しい値の列どうしで結びつけたもの。
  結合した SELECT では、どの表の列かが図で分かるよう、列名を「表.列」の形で持つ
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CompareOp = Literal["=", "<>", "<", "<=", ">", ">="]
BoolKind = Literal["and", "or"]
SetKind = Literal["union", "intersect", "except"]
JoinKind = Literal["inner", "left"]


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
class Join:
    """FROM の表（左）に、もう 1 つの表（右）を「左の列 = 右の列」で結びつける。

    inner は両方に相手がある組だけ、left は相手が無い左の行も（右の列を空欄にして）残す。
    結合の列は、左の表の列が left_key、右の表の列が right_key になるようにそろえて持つ。
    """

    kind: JoinKind
    table: str  # 右の表
    left_key: str  # 「表.列」
    right_key: str  # 「表.列」


@dataclass(frozen=True)
class Select:
    """1 つの表から、条件に当てはまる行を取り出す。where が None なら全行。

    join があれば、table（左）と join.table（右）を結びつけた行の組から取り出す。
    """

    table: str
    columns: tuple[str, ...]
    where: Cond | None
    join: Join | None = None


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
        if query.join is not None:
            return (query.table, query.join.table)
        return (query.table,)
    seen: list[str] = []
    for name in tables(query.left) + tables(query.right):
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def has_join(query: Query) -> bool:
    if isinstance(query, Select):
        return query.join is not None
    return has_join(query.left) or has_join(query.right)


def output_columns(query: Query) -> tuple[str, ...]:
    """結果の列。集合演算では SQL の決まりどおり左端の SELECT の列名になる。"""
    if isinstance(query, Select):
        return query.columns
    return output_columns(query.left)


# 三値論理の値。比較の相手が空欄（NULL）だと、比較の答えは「不明」になる。
_TRUE, _FALSE, _UNKNOWN = "T", "F", "U"


def _not3(v: str) -> str:
    return {_TRUE: _FALSE, _FALSE: _TRUE, _UNKNOWN: _UNKNOWN}[v]


def _and3(a: str, b: str) -> str:
    if _FALSE in (a, b):
        return _FALSE
    return _TRUE if a == b == _TRUE else _UNKNOWN


def _or3(a: str, b: str) -> str:
    if _TRUE in (a, b):
        return _TRUE
    return _FALSE if a == b == _FALSE else _UNKNOWN


def _possible(cond: Cond, blank: str) -> frozenset[str]:
    """右の表の列が空欄の行で、条件が取りうる値の集まり。

    blank（右の表）の列との比較は必ず「不明」。それ以外の列との比較は、
    データしだいで真にも偽にもなりうるものとして扱う。
    """
    if isinstance(cond, Compare):
        if cond.column.split(".", 1)[0] == blank:
            return frozenset({_UNKNOWN})
        return frozenset({_TRUE, _FALSE})
    if isinstance(cond, Not):
        return frozenset(_not3(v) for v in _possible(cond.child, blank))
    combine = _and3 if cond.kind == "and" else _or3
    acc = _possible(cond.children[0], blank)
    for child in cond.children[1:]:
        rhs = _possible(child, blank)
        acc = frozenset(combine(a, b) for a in acc for b in rhs)
    return acc


def where_drops_unmatched(query: Select) -> bool:
    """LEFT JOIN で残した「相手が無い行」を、WHERE がどんなデータでも必ず落とすか。

    WHERE は真になった行だけを残す。右の表の列は空欄なので、その列との比較は「不明」になり、
    条件全体が真になりえなければ、相手が無い行は 1 行も残らない（結果は INNER JOIN と同じ）。
    """
    if query.join is None or query.join.kind != "left" or query.where is None:
        return False
    return _TRUE not in _possible(query.where, query.join.table)
