"""中間形式を日本語の言い回しにする。

図の中の短い文（関門の中の条件など）と、図に添える「何を探しているか」の一文を作る。
表の名前は一文の頭に一度だけ書き、集合ごとには繰り返さない。
"""

from __future__ import annotations

from sqlviz.model import (
    BoolGroup,
    Compare,
    Cond,
    Not,
    Query,
    Select,
    Value,
    tables,
    where_drops_unmatched,
)

_SUFFIX = {
    "=": "",
    "<>": " 以外",
    "<": " 未満",
    "<=": " 以下",
    ">": " より大きい",
    ">=": " 以上",
}


def value_text(value: Value) -> str:
    return f"「{value.text}」" if value.is_string else value.text


def compare_text(cond: Compare) -> str:
    """関門の中に書く一行。例: price が 2000 以上"""
    value = value_text(cond.value)
    suffix = _SUFFIX[cond.op]
    if cond.value.is_string:
        # 「」で区切られるので、前後の空白は要らない。
        return f"{cond.column} が{value}{suffix.lstrip()}"
    return f"{cond.column} が {value}{suffix}"


def cond_text(cond: Cond) -> str:
    """条件を、後ろに「の行」が続く形の言い回しにする。"""
    if isinstance(cond, Compare):
        return compare_text(cond)
    if isinstance(cond, Not):
        return f"〔{cond_text(cond.child)}〕ではない"
    parts = [_wrap(child) for child in cond.children]
    if cond.kind == "or":
        # 「A か、B か、C」: どれか 1 つでよい
        return "か、".join(parts)
    # 「A で、B」: すべて満たす
    return "で、".join(parts)


def _wrap(cond: Cond) -> str:
    text = cond_text(cond)
    return f"〔{text}〕" if isinstance(cond, BoolGroup) else text


def _rows(query: Query) -> str:
    """問い合わせが表す行の集まりを、名詞句にする。"""
    if isinstance(query, Select):
        if query.where is None:
            return "【すべて】の行"
        return f"【{cond_text(query.where)}】の行"
    left, right = _rows(query.left), _rows(query.right)
    if query.kind == "union":
        return f"{left}と{right}を合わせた行"
    if query.kind == "intersect":
        return f"{left}と{right}の両方に入る行"
    return f"{left}のうち、{right}に入らない行"


def _join_summary(query: Select) -> str:
    assert query.join is not None
    join = query.join
    left, right = query.table, join.table
    on = f"「{join.left_key} = {join.right_key}」"
    if join.kind == "inner":
        head = f"{left} と {right} を{on}で結びつけ、両方に相手がある組"
        if query.where is None:
            return f"{head}を取り出す。"
        return f"{head}のうち、{cond_text(query.where)}の組を取り出す。"
    head = f"{left} に {right} を{on}で結びつけ（相手が無い {left} の行も残し）、"
    if query.where is None:
        return f"{head}すべての組を取り出す。"
    text = f"{head}{cond_text(query.where)}の組を取り出す。"
    if where_drops_unmatched(query):
        text += f"ただしこの条件では、相手が無い {left} の行は 1 行も残らない。"
    return text


def summarize(query: Query) -> str:
    """図に添える「何を探しているか」の一文。"""
    source = "・".join(tables(query))
    if isinstance(query, Select) and query.join is not None:
        return _join_summary(query)
    if isinstance(query, Select):
        if query.where is None:
            return f"{source} から、すべての行を取り出す。"
        return f"{source} から、{cond_text(query.where)}の行を取り出す。"
    return f"{source} から、{_rows(query)}を取り出す。"
