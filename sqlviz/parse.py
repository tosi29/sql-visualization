"""DuckDB の構文木（json_serialize_sql）を中間形式に変換する。

受け付ける範囲は意図して狭くしてある。範囲の外の SQL を黙って一部だけ描くと、
元の SQL と違う意味の図が出てしまうので、必ず UnsupportedSQLError で断る。
"""

from __future__ import annotations

import json
from typing import Any, cast

import duckdb

from sqlviz.model import (
    BoolGroup,
    Compare,
    CompareOp,
    Cond,
    Not,
    Query,
    Select,
    SetKind,
    SetOp,
    Value,
)

Node = dict[str, Any]


class UnsupportedSQLError(ValueError):
    """図にできない SQL。メッセージは一般の人に見せられる日本語の理由。"""


_COMPARE_OPS: dict[str, CompareOp] = {
    "COMPARE_EQUAL": "=",
    "COMPARE_NOTEQUAL": "<>",
    "COMPARE_LESSTHAN": "<",
    "COMPARE_LESSTHANOREQUALTO": "<=",
    "COMPARE_GREATERTHAN": ">",
    "COMPARE_GREATERTHANOREQUALTO": ">=",
}

# 定数が左、列が右に書かれたとき（2000 <= price）に、列を左へそろえるための向きの反転。
_FLIPPED: dict[CompareOp, CompareOp] = {
    "=": "=",
    "<>": "<>",
    "<": ">",
    "<=": ">=",
    ">": "<",
    ">=": "<=",
}

_SET_KINDS: dict[str, SetKind] = {
    "UNION": "union",
    "INTERSECT": "intersect",
    "EXCEPT": "except",
}


def parse_sql(sql: str) -> Query:
    """SQL 文 1 つを中間形式に変換する。"""
    con = duckdb.connect()
    try:
        row = con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()
    finally:
        con.close()
    if row is None:
        raise UnsupportedSQLError("SQL を読み取れませんでした。")
    tree = json.loads(row[0])
    if tree.get("error"):
        raise UnsupportedSQLError(
            f"SQL を読み取れませんでした: {tree.get('error_message', '')}"
        )
    statements = tree["statements"]
    if len(statements) != 1:
        raise UnsupportedSQLError("SQL 文は 1 つだけにしてください。")
    return _query(statements[0]["node"])


def _query(node: Node) -> Query:
    if node.get("cte_map", {}).get("map"):
        raise UnsupportedSQLError("WITH 句はまだ図にできません。")
    if node.get("modifiers"):
        raise UnsupportedSQLError(
            "並べ替え・件数の制限・重複の除去（ORDER BY / LIMIT / DISTINCT）はまだ図にできません。"
        )
    kind = node["type"]
    if kind == "SELECT_NODE":
        return _select(node)
    if kind == "SET_OPERATION_NODE":
        return _set_op(node)
    raise UnsupportedSQLError(f"この形の問い合わせ（{kind}）はまだ図にできません。")


def _set_op(node: Node) -> SetOp:
    setop = node["setop_type"]
    if setop not in _SET_KINDS:
        raise UnsupportedSQLError(f"集合演算 {setop} はまだ図にできません。")
    if node.get("setop_all"):
        raise UnsupportedSQLError(
            f"{setop} ALL（重複した行を残す組み合わせ）はまだ図にできません。"
        )
    children = node["children"]
    if len(children) != 2:
        # DuckDB は A UNION B UNION C を 3 つの子にまとめる。図は 2 つずつ組む形なので断る。
        raise UnsupportedSQLError(
            "3 つ以上をまとめて組み合わせる形はまだ図にできません。括弧で 2 つずつに分けてください。"
        )
    return SetOp(
        kind=_SET_KINDS[setop], left=_query(children[0]), right=_query(children[1])
    )


def _select(node: Node) -> Select:
    for key, label in (
        ("group_expressions", "集計（GROUP BY）"),
        ("group_sets", "集計（GROUP BY）"),
    ):
        if node.get(key):
            raise UnsupportedSQLError(f"{label}はまだ図にできません。")
    for key, label in (
        ("having", "集計後の条件（HAVING）"),
        ("qualify", "QUALIFY"),
        ("sample", "サンプリング（USING SAMPLE）"),
    ):
        if node.get(key) is not None:
            raise UnsupportedSQLError(f"{label}はまだ図にできません。")
    source = node.get("from_table")
    if source is None or source.get("type") != "BASE_TABLE":
        raise UnsupportedSQLError(
            "FROM には表を 1 つだけ書いてください（JOIN やサブクエリはまだ図にできません）。"
        )
    if source.get("alias") or source.get("schema_name") or source.get("catalog_name"):
        raise UnsupportedSQLError("表の別名やスキーマ名はまだ図にできません。")
    where = node.get("where_clause")
    return Select(
        table=source["table_name"],
        columns=tuple(_column_item(item) for item in node["select_list"]),
        where=None if where is None else _cond(where),
    )


def _column_item(item: Node) -> str:
    if item.get("alias"):
        raise UnsupportedSQLError("列の別名（AS）はまだ図にできません。")
    if (
        item["class"] == "STAR"
        and not item.get("exclude_list")
        and not item.get("replace_list")
    ):
        return "*"
    if item["class"] == "COLUMN_REF":
        return _column_name(item)
    raise UnsupportedSQLError(
        "取り出す列には列名か * だけを書いてください（計算式や関数はまだ図にできません）。"
    )


def _column_name(item: Node) -> str:
    names = item["column_names"]
    if len(names) != 1:
        raise UnsupportedSQLError("「表.列」の形の列名はまだ図にできません。")
    return cast(str, names[0])


def _cond(node: Node) -> Cond:
    cls = node["class"]
    if cls == "CONJUNCTION":
        kind = "and" if node["type"] == "CONJUNCTION_AND" else "or"
        return BoolGroup(kind=kind, children=_flatten(kind, node["children"]))
    if cls == "OPERATOR" and node["type"] == "OPERATOR_NOT":
        (child,) = node["children"]
        return Not(_cond(child))
    if cls == "COMPARISON" and node["type"] in _COMPARE_OPS:
        return _compare(node)
    raise UnsupportedSQLError(
        "条件には「列 と 値 の比較」を AND / OR / NOT でつないだものだけを書いてください。"
    )


def _flatten(kind: str, children: list[Node]) -> tuple[Cond, ...]:
    """(a OR b) OR c のような同じ種類の入れ子を、1 つのまとまりにならす。"""
    out: list[Cond] = []
    for child in children:
        cond = _cond(child)
        if isinstance(cond, BoolGroup) and cond.kind == kind:
            out.extend(cond.children)
        else:
            out.append(cond)
    return tuple(out)


def _compare(node: Node) -> Compare:
    op = _COMPARE_OPS[node["type"]]
    left, right = node["left"], node["right"]
    if left["class"] == "COLUMN_REF" and right["class"] == "CONSTANT":
        return Compare(column=_column_name(left), op=op, value=_value(right))
    if left["class"] == "CONSTANT" and right["class"] == "COLUMN_REF":
        return Compare(column=_column_name(right), op=_FLIPPED[op], value=_value(left))
    raise UnsupportedSQLError(
        "比較は「列 と 値」の形だけを図にできます（列どうしや計算式はまだ図にできません）。"
    )


def _value(node: Node) -> Value:
    literal = node["literal"]
    if literal.get("kind") == "NULL" or "text" not in literal:
        raise UnsupportedSQLError("NULL との比較はまだ図にできません。")
    return Value(text=str(literal["text"]), is_string=literal.get("kind") == "STRING")
