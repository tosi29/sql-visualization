"""2 つの問い合わせの差分を、データフロー図の上に重ねて描く（差分図）。

書き直した後の図を土台にして、変わった部品だけを色の枠で囲む。

* 紫の枠「追加」: 書き直しで足された関門・道・流れ。
* 灰色の破線の枠「削除」: 書き直しで除かれたもの。部品は薄く残し、どこから消えたかを見せる。
* 桃色の枠「変更」: 同じ場所のまま中身が変わったもの。関門は前の条件を取り消し線で添え、
  まとまりや合流点は「前: …」で前の決まりを添える。

1 つの問い合わせを受ける描き方ではないので RENDERERS には登録せず、
カタログの「書き直しの差分」（diffs/）から使う。
"""

from __future__ import annotations

from html import escape
from typing import Literal

from sqlviz.diff import (
    BOOL_NAMES,
    SET_NAMES,
    CondDiff,
    CondSame,
    GateChanged,
    GroupDiff,
    NotDiff,
    QueryDiff,
    QuerySame,
    Regrouped,
    SelectDiff,
    SetOpDiff,
    SqlDiff,
    columns_text,
    gate_text,
)
from sqlviz.model import Compare, Cond, Not, Select, Value, output_columns, tables
from sqlviz.parse import UnsupportedSQLError
from sqlviz.renderers.canvas import (
    FONT,
    INK,
    LINE,
    MUTED,
    SMALL,
    Block,
    Canvas,
    fmt,
    render_block,
    text_width,
)
from sqlviz.renderers.dataflow import (
    COLOR_A,
    COLOR_B,
    MERGES,
    NEGATIVE,
    Branch,
    FrameBlock,
    GateBlock,
    MergeBlock,
    MergeStyle,
    ParallelBlock,
    ResultBlock,
    SeriesBlock,
    TableBlock,
    cond_block,
    query_block,
)

Mark = Literal["added", "removed", "changed"]

ADDED = "#7c3aed"
REMOVED = "#94a3b8"
CHANGED = "#db2777"

MARK_STYLE: dict[Mark, tuple[str, str, str]] = {
    # 線の色, 下地, 札の言葉
    "added": (ADDED, "#f5f3ff", "追加"),
    "removed": (REMOVED, "#f8fafc", "削除"),
    "changed": (CHANGED, "#fdf2f8", "変更"),
}

PILL_H = 16.0


def _pill(c: Canvas, x: float, y: float, mark: Mark) -> float:
    """枠の左上に置く札。札の幅を返す。"""
    color, _, word = MARK_STYLE[mark]
    w = text_width(word, SMALL) + 12
    c.add(
        f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(PILL_H)}" rx="8" fill="{color}"/>'
    )
    c.text(x + w / 2, y + 12, word, size=SMALL, fill="#ffffff", weight="bold")
    return w


class MarkBlock(Block):
    """部品を色の枠で囲み、左上に「追加」「削除」「変更」の札を付ける。

    note があれば札の右に書く（前の決まりなど）。枠の上下の中央を線が通るので、
    言葉の下には枠と同じ色の下地を敷いて線を隠す。
    """

    PAD = 8.0
    HEAD = 26.0

    def __init__(
        self, child: Block, mark: Mark, note: str = "", *, tail: bool = True
    ) -> None:
        self.child = child
        self.tail = tail  # 下の中央から線を出すか（図の最後の部品では出さない）
        self.mark: Mark = mark
        self.note = note
        head = text_width(MARK_STYLE[mark][2], SMALL) + 12
        if note:
            head += 6 + text_width(note, SMALL)
        self.w = max(child.w, head) + 2 * self.PAD
        self.h = self.HEAD + child.h + self.PAD

    def draw(self, c: Canvas, x: float, y: float) -> None:
        color, fill, _ = MARK_STYLE[self.mark]
        dash = ' stroke-dasharray="6 4"' if self.mark == "removed" else ""
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="10" '
            f'fill="{fill}" stroke="{color}" stroke-width="2"{dash}/>'
        )
        cx = x + self.w / 2
        top = y + self.HEAD
        line = REMOVED if self.mark == "removed" else LINE
        c.wire([(cx, y), (cx, top)], arrow=False, color=line)
        if self.tail:
            c.wire(
                [(cx, top + self.child.h), (cx, y + self.h)], arrow=False, color=line
            )
        px, py = x + self.PAD, y + 5
        pw = _pill(c, px, py, self.mark)
        if self.note:
            nx = px + pw + 6
            c.add(
                f'<rect x="{fmt(nx - 2)}" y="{fmt(py)}" width="{fmt(text_width(self.note, SMALL) + 4)}" '
                f'height="{fmt(PILL_H)}" fill="{fill}"/>'
            )
            c.text(nx, py + 12, self.note, size=SMALL, fill=color, anchor="start")
        faded = self.mark == "removed"
        if faded:
            c.add('<g opacity="0.45">')
        self.child.draw(c, cx - self.child.w / 2, top)
        if faded:
            c.add("</g>")


class ChangedGateBlock(Block):
    """値や向きが変わった関門。前の条件を取り消し線で上に、後の条件を下に書く。"""

    def __init__(self, before: Cond, after: Cond) -> None:
        self.before = gate_text(before)
        self.after = gate_text(after)
        self.negated = isinstance(after, Not)
        self.w = max(text_width(self.before, SMALL), text_width(self.after)) + 26 + 32
        self.h = 50.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        stroke = NEGATIVE if self.negated else INK
        dash = ' stroke-dasharray="6 4"' if self.negated else ""
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="6" '
            f'fill="#ffffff" stroke="{stroke}" stroke-width="2"{dash}/>'
        )
        fx, fy = x + 14, y + 16
        c.add(
            f'<polygon points="{fmt(fx)},{fmt(fy)} {fmt(fx + 16)},{fmt(fy)} {fmt(fx + 10)},{fmt(fy + 9)} '
            f'{fmt(fx + 10)},{fmt(fy + 17)} {fmt(fx + 6)},{fmt(fy + 19)} {fmt(fx + 6)},{fmt(fy + 9)}" '
            f'fill="{stroke}"/>'
        )
        tx = x + 42
        c.add(
            f'<text x="{fmt(tx)}" y="{fmt(y + 19)}" font-size="{fmt(SMALL)}" fill="{MUTED}" '
            f'text-anchor="start" text-decoration="line-through">{escape(self.before)}</text>'
        )
        c.text(tx, y + 39, self.after, size=FONT, fill=stroke, anchor="start")


class MarkedMergeBlock(MergeBlock):
    """合流点そのものが足された・除かれた・変わったときの合流点。"""

    PAD = 6.0

    def __init__(
        self, style: MergeStyle, colors: tuple[str, str], mark: Mark, note: str = ""
    ) -> None:
        super().__init__(style, colors)
        self.mark: Mark = mark
        self.note = note
        self.inner_w = self.w
        head = text_width(MARK_STYLE[mark][2], SMALL) + 12
        if note:
            head += 6 + text_width(note, SMALL)
        self.w = max(self.w, head) + 2 * self.PAD
        self.h = self.h + PILL_H + 2 * self.PAD + 4

    def draw(self, c: Canvas, x: float, y: float) -> None:
        color, fill, _ = MARK_STYLE[self.mark]
        dash = ' stroke-dasharray="6 4"' if self.mark == "removed" else ""
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="10" '
            f'fill="{fill}" stroke="{color}" stroke-width="2"{dash}/>'
        )
        cx = x + self.w / 2
        top = y + self.PAD + PILL_H + 4
        for port in self.ports(2 if self.lettered else 1):
            c.wire([(cx + port, y), (cx + port, top + 3)], arrow=False, color=LINE)
        px, py = x + self.PAD, y + self.PAD - 2
        pw = _pill(c, px, py, self.mark)
        if self.note:
            nx = px + pw + 6
            c.add(
                f'<rect x="{fmt(nx - 2)}" y="{fmt(py)}" width="{fmt(text_width(self.note, SMALL) + 4)}" '
                f'height="{fmt(PILL_H)}" fill="{fill}"/>'
            )
            c.text(nx, py + 12, self.note, size=SMALL, fill=color, anchor="start")
        faded = self.mark == "removed"
        if faded:
            c.add('<g opacity="0.45">')
        super().draw(c, cx - self.inner_w / 2, top)
        if faded:
            c.add("</g>")


def _mark_of(diff: CondDiff | QueryDiff) -> Mark | None:
    if isinstance(diff, CondSame | QuerySame) and diff.status != "same":
        return diff.status
    if isinstance(diff, SetOpDiff) and diff.status != "same":
        return diff.status
    return None


def cond_diff_block(diff: CondDiff) -> Block:
    if isinstance(diff, CondSame):
        block = cond_block(diff.cond)
        return block if diff.status == "same" else MarkBlock(block, diff.status)
    if isinstance(diff, GateChanged):
        return MarkBlock(ChangedGateBlock(diff.before, diff.after), "changed")
    if isinstance(diff, Regrouped):
        return MarkBlock(
            cond_block(diff.after),
            "changed",
            "括弧の位置が変わった（前の図と見比べる）",
        )
    if isinstance(diff, NotDiff):
        return FrameBlock(cond_diff_block(diff.child), "この中を通るものは除く")
    return group_diff_block(diff)


def group_diff_block(diff: GroupDiff) -> Block:
    blocks = [cond_diff_block(child) for child in diff.children]
    if diff.kind == "and" or len(blocks) == 1:
        block: Block = SeriesBlock(blocks)
    else:
        branches = [
            _branch(block, _mark_of(child), LINE)
            for block, child in zip(blocks, diff.children, strict=True)
        ]
        block = ParallelBlock(branches, MergeBlock(MERGES["or"]))
    if diff.before_kind is None:
        return block
    return MarkBlock(block, "changed", f"前: {BOOL_NAMES[diff.before_kind]}")


def _branch(
    block: Block,
    mark: Mark | None,
    color: str,
    *,
    dashed: bool = False,
    badge: str | None = None,
    note: str | None = None,
) -> Branch:
    if mark == "added":
        color = ADDED
    elif mark == "removed":
        color, dashed = REMOVED, True
    return Branch(block, color=color, dashed=dashed, badge=badge, note=note)


def query_diff_block(diff: QueryDiff) -> Block:
    if isinstance(diff, QuerySame):
        block = query_block(diff.query)
        return block if diff.status == "same" else MarkBlock(block, diff.status)
    if isinstance(diff, SelectDiff):
        if diff.where is None:
            return GateBlock("すべての行", funnel=False)
        return cond_diff_block(diff.where)
    is_except = diff.kind == "except"
    right_color = NEGATIVE if is_except else COLOR_B
    right_mark = _mark_of(diff.right)
    branches = [
        _branch(query_diff_block(diff.left), _mark_of(diff.left), COLOR_A, badge="A"),
        _branch(
            query_diff_block(diff.right),
            right_mark,
            right_color,
            dashed=is_except,
            badge="B",
            note="除く" if is_except else None,
        ),
    ]
    style = MERGES[diff.kind]
    colors = (COLOR_A, right_color)
    if diff.status != "same":
        merge: MergeBlock = MarkedMergeBlock(style, colors, diff.status)
    elif diff.before_kind is not None:
        merge = MarkedMergeBlock(
            style, colors, "changed", f"前: {SET_NAMES[diff.before_kind]}"
        )
    else:
        merge = MergeBlock(style, colors)
    return ParallelBlock(branches, merge)


def _single_table(names: tuple[str, ...]) -> str:
    if len(names) != 1:
        raise UnsupportedSQLError("複数の表を読む SQL はまだ図にできません。")
    return names[0]


def diff_block(diff: SqlDiff) -> Block:
    _single_table(tables(diff.before))
    table: Block = TableBlock(_single_table(tables(diff.after)))
    if diff.table_before is not None:
        table = MarkBlock(table, "changed", f"前: {diff.table_before}")
    parts: list[Block] = [table]
    body = diff.body
    no_filter = isinstance(body, SelectDiff) and body.where is None
    no_filter |= (
        isinstance(body, QuerySame)
        and body.status == "same"
        and isinstance(body.query, Select)
        and body.query.where is None
    )
    if not no_filter:
        parts.append(query_diff_block(body))
    result: Block = ResultBlock(output_columns(diff.after))
    if diff.columns_before is not None:
        result = MarkBlock(
            result,
            "changed",
            f"前: 列: {columns_text(diff.columns_before)}",
            tail=False,
        )
    parts.append(result)
    return SeriesBlock(parts)


def render_diff(diff: SqlDiff, title: str = "") -> str:
    """差分図の SVG 文字列。同じ差分からは同じ文字列が出る。"""
    return render_block(diff_block(diff), title=title)


def legend() -> list[tuple[str, str]]:
    """差分図の読み方の見本。"""
    gate = GateBlock("条件")
    pairs: list[tuple[Block, str]] = [
        (MarkBlock(gate, "added"), "書き直しで足された部品。"),
        (
            MarkBlock(GateBlock("条件"), "removed"),
            "書き直しで除かれた部品。薄く残して、どこから消えたかを示す。",
        ),
        (
            MarkBlock(
                ChangedGateBlock(_compare("price", "1000"), _compare("price", "2000")),
                "changed",
            ),
            "同じ列の関門で、値や向きが変わった。取り消し線が前の条件。",
        ),
    ]
    return [(render_block(block, margin=4), text) for block, text in pairs]


def _compare(column: str, value: str) -> Cond:
    return Compare(column, ">=", Value(value, is_string=False))
