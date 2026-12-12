"""2 つの問い合わせ（書き直す前と後）の違いを、図の部品の単位で取り出す。

エージェントが SQL を書き直したとき、一般の人が知りたいのは「何が変わったか」だけなので、
中間形式（model）どうしを比べて、関門・道の分かれ方・集合演算のどこが
足された・除かれた・変わったかを決める。どれも決まった手順で求めるので、
同じ 2 つの SQL からは必ず同じ差分になる。

対応の付け方:

* 同じ条件・同じ問い合わせは「そのまま」。
* 比較の関門は、同じ列どうしなら「変更」（値や向き、否定の有無が変わった）として対にする。
  列が違えば、前の関門を「削除」、後の関門を「追加」とする。
* AND / OR のまとまりは、子を順番どおりに最長一致で対応させ、残りを上の決まりで対にする。
  まとまりの種類が変わったら（OR → AND など）、まとまり自体を「変更」にする。
  条件 1 つは、どちらの種類のまとまりの子 1 つとしても読める（a → a AND b は関門の追加）。
* 集合演算は A どうし・B どうしを比べる。種類が変わったら合流点を「変更」にする。
  集合演算の無い問い合わせが集合演算の A に入った形（S → S UNION T）は、B と合流点の「追加」とする。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlviz.describe import compare_text, cond_text, summarize
from sqlviz.model import (
    BoolGroup,
    BoolKind,
    Compare,
    Cond,
    Not,
    Query,
    Select,
    SetKind,
    SetOp,
    output_columns,
    tables,
)

Status = Literal["same", "added", "removed"]

BOOL_NAMES: dict[BoolKind, str] = {
    "and": "すべて通る必要がある（AND）",
    "or": "どれかを通れば残る（OR）",
}

SET_NAMES: dict[SetKind, str] = {
    "union": "A と B を合わせる（UNION）",
    "intersect": "A と B の両方に入るものだけ（INTERSECT）",
    "except": "A から B に入るものを除く（EXCEPT）",
}


# ---------- 条件の差分 ----------


@dataclass(frozen=True)
class CondSame:
    """前後で同じ（added / removed のときは、その側にしか無い）条件のまとまり。"""

    status: Status
    cond: Cond


@dataclass(frozen=True)
class GateChanged:
    """同じ列についての関門が、値・向き・否定の有無のどれかで変わった。"""

    before: Cond  # Compare か Not(Compare)
    after: Cond


@dataclass(frozen=True)
class NotDiff:
    """「この中を通るものは除く」の枠は前後どちらにもあり、中身が変わった。"""

    child: CondDiff


@dataclass(frozen=True)
class GroupDiff:
    """AND / OR のまとまり。before_kind が None でなければ、まとまりの種類が変わった。"""

    kind: BoolKind
    before_kind: BoolKind | None
    children: tuple[CondDiff, ...]


@dataclass(frozen=True)
class Regrouped:
    """同じ関門のまま、まとめ方（括弧の位置や AND / OR）だけが変わった。"""

    before: Cond
    after: Cond


CondDiff = CondSame | GateChanged | NotDiff | GroupDiff | Regrouped


# ---------- 問い合わせの差分 ----------


@dataclass(frozen=True)
class QuerySame:
    status: Status
    query: Query


@dataclass(frozen=True)
class SelectDiff:
    """1 つの表をしぼる SELECT どうしで、条件が変わった。where が None なら前後とも全行。"""

    where: CondDiff | None


@dataclass(frozen=True)
class SetOpDiff:
    """集合演算。status が added / removed なら、集合演算そのものが足された・除かれた。

    before_kind が None でなければ、集合演算の種類が変わった。
    """

    status: Status
    kind: SetKind
    before_kind: SetKind | None
    left: QueryDiff
    right: QueryDiff


QueryDiff = QuerySame | SelectDiff | SetOpDiff


@dataclass(frozen=True)
class SqlDiff:
    before: Query
    after: Query
    body: QueryDiff
    table_before: str | None  # 読む表が変わったときだけ前の表の名前
    columns_before: tuple[str, ...] | None  # 結果の列が変わったときだけ前の列
    changes: tuple[str, ...]  # 変わったところを一般の人向けに一行ずつ


def diff_queries(before: Query, after: Query) -> SqlDiff:
    """書き直す前と後の問い合わせを比べる。同じ入力からは同じ結果を返す。"""
    changes: list[str] = []
    names_before, names_after = tables(before), tables(after)
    table_before = None
    if names_before != names_after:
        table_before = "・".join(names_before)
        changes.append(
            f"読む表を「{table_before}」から「{'・'.join(names_after)}」に変更"
        )
    body = _query(before, after, changes)
    columns_before = None
    if output_columns(before) != output_columns(after):
        columns_before = output_columns(before)
        changes.append(
            f"結果の列を「{columns_text(columns_before)}」から"
            f"「{columns_text(output_columns(after))}」に変更"
        )
    if not changes and before != after:
        changes.append(
            "図に表れない違いがあります（B 側の列の並びなど）。SQL を見比べてください。"
        )
    return SqlDiff(before, after, body, table_before, columns_before, tuple(changes))


def columns_text(columns: tuple[str, ...]) -> str:
    return "すべての列" if columns == ("*",) else ", ".join(columns)


def gate_text(cond: Cond) -> str:
    """関門 1 つに書く言葉。Compare と Not(Compare) だけを受け付ける。"""
    if isinstance(cond, Compare):
        return compare_text(cond)
    assert isinstance(cond, Not) and isinstance(cond.child, Compare)
    return f"{compare_text(cond.child)} ではない"


def _gate_column(cond: Cond) -> str | None:
    """関門 1 つで描かれる条件なら、その列の名前。"""
    if isinstance(cond, Compare):
        return cond.column
    if isinstance(cond, Not) and isinstance(cond.child, Compare):
        return cond.child.column
    return None


def _cond_label(cond: Cond) -> str:
    column = _gate_column(cond)
    if column is not None:
        return f"関門「{gate_text(cond)}」"
    return f"条件のまとまり「{cond_text(cond)}」"


def _pairable(a: Cond, b: Cond) -> bool:
    """差分で「変更」として対にしてよい組か。"""
    ca, cb = _gate_column(a), _gate_column(b)
    if ca is not None or cb is not None:
        return ca is not None and ca == cb
    if isinstance(a, Not) and isinstance(b, Not):
        return True
    return isinstance(a, BoolGroup) and isinstance(b, BoolGroup)


def _added(cond: Cond, changes: list[str]) -> CondDiff:
    changes.append(f"{_cond_label(cond)}を追加")
    return CondSame("added", cond)


def _removed(cond: Cond, changes: list[str]) -> CondDiff:
    changes.append(f"{_cond_label(cond)}を削除")
    return CondSame("removed", cond)


def _cond(before: Cond | None, after: Cond | None, changes: list[str]) -> CondDiff:
    if before is None:
        assert after is not None
        return _added(after, changes)
    if after is None:
        return _removed(before, changes)
    if before == after:
        return CondSame("same", after)
    if isinstance(before, BoolGroup) or isinstance(after, BoolGroup):
        return _group(before, after, changes)
    if _gate_column(before) is not None or _gate_column(after) is not None:
        if _pairable(before, after):
            changes.append(f"関門「{gate_text(before)}」を「{gate_text(after)}」に変更")
            return GateChanged(before, after)
    elif isinstance(before, Not) and isinstance(after, Not):
        return NotDiff(_cond(before.child, after.child, changes))
    # 対にできない 2 つの条件: 前を除き、後を足したものとして縦に並べる。
    return GroupDiff("and", None, (_removed(before, changes), _added(after, changes)))


def _as_group(cond: Cond, kind: BoolKind) -> BoolGroup:
    return cond if isinstance(cond, BoolGroup) else BoolGroup(kind, (cond,))


def _group(before: Cond, after: Cond, changes: list[str]) -> CondDiff:
    if isinstance(after, BoolGroup):
        kind = after.kind
        old = _as_group(before, kind)
        new = after
    else:
        assert isinstance(before, BoolGroup)
        kind = before.kind
        old, new = before, BoolGroup(kind, (after,))
    before_kind = None
    if isinstance(before, BoolGroup) and isinstance(after, BoolGroup):
        if (
            before.kind != after.kind
            and _leaves(before) == _leaves(after)
            and sorted(map(repr, before.children)) != sorted(map(repr, after.children))
        ):
            # 関門は同じで組み方だけが違う。関門ごとの追加・削除に分けると
            # 同じ関門が消えて現れるように見えるので、まとまりごと「変更」にする。
            changes.append(
                f"条件の組み方（括弧の位置）を変更。前は「{cond_text(before)}」、"
                f"後は「{cond_text(after)}」"
            )
            return Regrouped(before, after)
        if before.kind != after.kind:
            before_kind = before.kind
            changes.append(
                f"条件のつなぎ方を「{BOOL_NAMES[before.kind]}」から"
                f"「{BOOL_NAMES[after.kind]}」に変更"
            )
    return GroupDiff(kind, before_kind, _align(old.children, new.children, changes))


def _leaves(cond: Cond) -> list[str]:
    """条件に含まれる関門を、並びによらない形（言葉の並べ替え）で返す。"""
    if _gate_column(cond) is not None:
        return [gate_text(cond)]
    if isinstance(cond, Not):
        return sorted(f"not:{leaf}" for leaf in _leaves(cond.child))
    assert isinstance(cond, BoolGroup)
    return sorted(leaf for child in cond.children for leaf in _leaves(child))


def _lcs(a: tuple[Cond, ...], b: tuple[Cond, ...]) -> list[tuple[int, int]]:
    """等しい子どうしの最長の対応（順番を保つ）。同じ長さの候補があれば前寄りを選ぶ。"""
    n, m = len(a), len(b)
    table = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if a[i] == b[j]:
                table[i][j] = table[i + 1][j + 1] + 1
            else:
                table[i][j] = max(table[i + 1][j], table[i][j + 1])
    pairs: list[tuple[int, int]] = []
    i = j = 0
    while i < n and j < m:
        if a[i] == b[j]:
            pairs.append((i, j))
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


def _align(
    old: tuple[Cond, ...], new: tuple[Cond, ...], changes: list[str]
) -> tuple[CondDiff, ...]:
    out: list[CondDiff] = []
    anchors = [*_lcs(old, new), (len(old), len(new))]
    oi = ni = 0
    for ai, aj in anchors:
        out.extend(_gap(old[oi:ai], new[ni:aj], changes))
        if ai < len(old):
            out.append(CondSame("same", new[aj]))
        oi, ni = ai + 1, aj + 1
    return tuple(out)


def _gap(
    old: tuple[Cond, ...], new: tuple[Cond, ...], changes: list[str]
) -> list[CondDiff]:
    """一致しなかった子どうしを対にする。対にならない前の子は削除、後の子は追加。"""
    used = [False] * len(old)
    paired: list[int | None] = []
    for cond in new:
        match = None
        for k, candidate in enumerate(old):
            if not used[k] and _pairable(candidate, cond):
                used[k] = True
                match = k
                break
        paired.append(match)
    out = [_removed(cond, changes) for k, cond in enumerate(old) if not used[k]]
    for cond, match in zip(new, paired, strict=True):
        out.append(
            _added(cond, changes) if match is None else _cond(old[match], cond, changes)
        )
    return out


def _query(before: Query, after: Query, changes: list[str]) -> QueryDiff:
    if before == after:
        return QuerySame("same", after)
    if isinstance(before, Select) and isinstance(after, Select):
        if before.where is None and after.where is None:
            return SelectDiff(None)
        return SelectDiff(_cond(before.where, after.where, changes))
    if isinstance(before, SetOp) and isinstance(after, SetOp):
        before_kind = None
        if before.kind != after.kind:
            before_kind = before.kind
            changes.append(
                f"組み合わせ方を「{SET_NAMES[before.kind]}」から「{SET_NAMES[after.kind]}」に変更"
            )
        return SetOpDiff(
            "same",
            after.kind,
            before_kind,
            _query(before.left, after.left, changes),
            _query(before.right, after.right, changes),
        )
    if isinstance(after, SetOp):
        # S → S と T の集合演算: S は A の流れとして残り、B と合流点が足された。
        changes.append(
            f"B の流れ（{_rows(after.right)}）を足し、「{SET_NAMES[after.kind]}」で組み合わせる"
        )
        left = _query(before, after.left, changes)
        return SetOpDiff(
            "added", after.kind, None, left, QuerySame("added", after.right)
        )
    assert isinstance(before, SetOp)
    changes.append(
        f"B の流れ（{_rows(before.right)}）と「{SET_NAMES[before.kind]}」の組み合わせを削除"
    )
    left = _query(before.left, after, changes)
    return SetOpDiff(
        "removed", before.kind, None, left, QuerySame("removed", before.right)
    )


def _rows(query: Query) -> str:
    """「products から、…を取り出す。」の「…」の部分。"""
    text = summarize(query)
    head = f"{'・'.join(tables(query))} から、"
    return text.removeprefix(head).removesuffix("を取り出す。")
