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
    Join,
    JoinKind,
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


_JOIN_KINDS: dict[str, JoinKind] = {"INNER": "inner", "LEFT": "left"}

# 結合した SELECT で列名に付けてよい表の名前。None なら結合していないので「表.列」を断る。
Scope = tuple[str, ...] | None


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
    if source is None:
        raise UnsupportedSQLError("FROM に表を書いてください。")
    join: Join | None = None
    scope: Scope = None
    if source.get("type") == "JOIN":
        table, join = _join(source)
        scope = (table, join.table)
    elif source.get("type") == "BASE_TABLE":
        table = _table_name(source)
    else:
        raise UnsupportedSQLError(
            "FROM には表を 1 つか、2 つの表の JOIN を書いてください（サブクエリはまだ図にできません）。"
        )
    where = node.get("where_clause")
    return Select(
        table=table,
        columns=tuple(_column_item(item, scope) for item in node["select_list"]),
        where=None if where is None else _cond(where, scope),
        join=join,
    )


def _table_name(source: Node) -> str:
    if source.get("type") != "BASE_TABLE":
        raise UnsupportedSQLError(
            "JOIN できるのは 2 つの表までです（3 つ以上の表やサブクエリはまだ図にできません）。"
        )
    if source.get("alias") or source.get("schema_name") or source.get("catalog_name"):
        raise UnsupportedSQLError("表の別名やスキーマ名はまだ図にできません。")
    return cast(str, source["table_name"])


def _join(source: Node) -> tuple[str, Join]:
    """2 つの表の JOIN を読む。左の表の名前と、結合の中身を返す。"""
    join_type = source.get("join_type")
    if source.get("ref_type") != "REGULAR" or join_type not in _JOIN_KINDS:
        if join_type == "RIGHT":
            raise UnsupportedSQLError(
                "RIGHT JOIN はまだ図にできません。左右の表を入れ替えて LEFT JOIN で書いてください。"
            )
        raise UnsupportedSQLError(
            "JOIN は INNER JOIN と LEFT JOIN だけを図にできます"
            "（FULL / CROSS / NATURAL などはまだ図にできません）。"
        )
    if source.get("alias"):
        raise UnsupportedSQLError("JOIN 全体の別名はまだ図にできません。")
    if source.get("using_columns"):
        raise UnsupportedSQLError(
            "USING はまだ図にできません。ON で「表.列 = 表.列」の形に書いてください。"
        )
    left, right = _table_name(source["left"]), _table_name(source["right"])
    if left == right:
        raise UnsupportedSQLError("同じ表どうしの JOIN はまだ図にできません。")
    cond = source.get("condition")
    if (
        cond is None
        or cond["class"] != "COMPARISON"
        or cond["type"] != "COMPARE_EQUAL"
        or cond["left"]["class"] != "COLUMN_REF"
        or cond["right"]["class"] != "COLUMN_REF"
    ):
        raise UnsupportedSQLError(
            "JOIN の ON には「表.列 = 表.列」の等しさ 1 つだけを書いてください"
            "（AND で条件を足す形はまだ図にできません）。"
        )
    scope = (left, right)
    a, b = _column_name(cond["left"], scope), _column_name(cond["right"], scope)
    if a.split(".", 1)[0] == b.split(".", 1)[0]:
        raise UnsupportedSQLError(
            "JOIN の ON では、左右それぞれの表の列どうしを比べてください。"
        )
    # ON products.id = orders.product_id と ON orders.product_id = products.id は同じ意味。
    # 左の表の列が先に来るようにそろえる。
    if a.split(".", 1)[0] != left:
        a, b = b, a
    return left, Join(kind=_JOIN_KINDS[join_type], table=right, left_key=a, right_key=b)


def _column_item(item: Node, scope: Scope) -> str:
    if item.get("alias"):
        raise UnsupportedSQLError("列の別名（AS）はまだ図にできません。")
    if (
        item["class"] == "STAR"
        and not item.get("relation_name")
        and not item.get("exclude_list")
        and not item.get("replace_list")
    ):
        return "*"
    if item["class"] == "COLUMN_REF":
        return _column_name(item, scope)
    raise UnsupportedSQLError(
        "取り出す列には列名か * だけを書いてください（計算式や関数はまだ図にできません）。"
    )


def _column_name(item: Node, scope: Scope) -> str:
    names = item["column_names"]
    if scope is None:
        if len(names) != 1:
            raise UnsupportedSQLError("「表.列」の形の列名はまだ図にできません。")
        return cast(str, names[0])
    # 結合した SELECT では、どちらの表の列かを図に書くので「表.列」の形を求める。
    if len(names) != 2 or names[0] not in scope:
        raise UnsupportedSQLError(
            "JOIN した SQL では、列名を「表.列」の形（例: products.price）で書いてください。"
        )
    return f"{names[0]}.{names[1]}"


def _cond(node: Node, scope: Scope) -> Cond:
    cls = node["class"]
    if cls == "CONJUNCTION":
        kind = "and" if node["type"] == "CONJUNCTION_AND" else "or"
        return BoolGroup(kind=kind, children=_flatten(kind, node["children"], scope))
    if cls == "OPERATOR" and node["type"] == "OPERATOR_NOT":
        (child,) = node["children"]
        return Not(_cond(child, scope))
    if cls == "COMPARISON" and node["type"] in _COMPARE_OPS:
        return _compare(node, scope)
    raise UnsupportedSQLError(
        "条件には「列 と 値 の比較」を AND / OR / NOT でつないだものだけを書いてください。"
    )


def _flatten(kind: str, children: list[Node], scope: Scope) -> tuple[Cond, ...]:
    """(a OR b) OR c のような同じ種類の入れ子を、1 つのまとまりにならす。"""
    out: list[Cond] = []
    for child in children:
        cond = _cond(child, scope)
        if isinstance(cond, BoolGroup) and cond.kind == kind:
            out.extend(cond.children)
        else:
            out.append(cond)
    return tuple(out)


def _compare(node: Node, scope: Scope) -> Compare:
    op = _COMPARE_OPS[node["type"]]
    left, right = node["left"], node["right"]
    if left["class"] == "COLUMN_REF" and right["class"] == "CONSTANT":
        return Compare(column=_column_name(left, scope), op=op, value=_value(right))
    if left["class"] == "CONSTANT" and right["class"] == "COLUMN_REF":
        return Compare(
            column=_column_name(right, scope), op=_FLIPPED[op], value=_value(left)
        )
    raise UnsupportedSQLError(
        "比較は「列 と 値」の形だけを図にできます（列どうしや計算式はまだ図にできません）。"
    )


def _value(node: Node) -> Value:
    literal = node["literal"]
    if literal.get("kind") == "NULL" or "text" not in literal:
        raise UnsupportedSQLError("NULL との比較はまだ図にできません。")
    return Value(text=str(literal["text"]), is_string=literal.get("kind") == "STRING")
