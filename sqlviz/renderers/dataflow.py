"""中間形式からデータフロー図（SVG）を組み立てる。

図のきまり（上から下へデータが流れる）:

* 円筒: データを読む表。表が 1 つなら一番上に一度だけ置く。
* 漏斗の付いた箱（関門）: 条件 1 つ。当てはまる行だけが下へ進む。
  否定（〜ではない）は赤い破線の関門にする。
* 関門を縦に並べる: AND。すべての関門を通った行だけが残る。
* 道が横に分かれて合流する: OR。どれか 1 本を通れば残る。合流点は「合わせる」の円で描く。
* 2 つの流れ A・B を円の重なりで合流させる: 集合演算。塗った部分が結果に残る。
  UNION は両方の円、INTERSECT は重なり、EXCEPT は A から重なりを除いた部分。
  EXCEPT で除く側（B）の線は赤い破線にする。
* 緑の角丸の箱: 結果。

件数つき（Counter を渡したとき）:

* 線の太さは、その道を通る行の数。表の全行で最も太く、0 件で最も細い。
* 線の横の「N 件」は、その道を通る行の数。関門の前後で数が減ったところが、しぼられたところ。
* 結果の箱には、結果の行数を書く。

"""

from __future__ import annotations

import math
from dataclasses import dataclass

from sqlviz.counts import Counter
from sqlviz.describe import compare_text
from sqlviz.model import (
    BoolGroup,
    Compare,
    Cond,
    Not,
    Query,
    Select,
    SetOp,
    output_columns,
    tables,
)
from sqlviz.parse import UnsupportedSQLError
from sqlviz.renderers.base import Renderer
from sqlviz.renderers.canvas import (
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

COLOR_A = "#2563eb"
COLOR_B = "#d97706"
NEGATIVE = "#dc2626"
RESULT_FILL = "#bbf7d0"
RESULT_STROKE = "#16a34a"
TABLE_FILL = "#e2e8f0"

ARROW_GAP = 28  # 縦に並べた部品どうしの間隔（矢印の長さ）
BRANCH_GAP = 28  # 横に並べた流れどうしの間隔
MAX_WIDTH = 12.0  # 件数つきの線の、表の全行が通るときの太さ


@dataclass(frozen=True)
class Flow:
    """件数を数えるための文脈。表と、ここまでに通ってきた条件（すべて AND）。"""

    counter: Counter
    table: str
    given: tuple[Cond, ...] = ()

    def count(self, *more: Cond) -> int:
        return self.counter.rows(self.table, self.given + more)

    def then(self, cond: Cond) -> Flow:
        return Flow(self.counter, self.table, (*self.given, cond))


def count_label(count: int) -> str:
    return f"{count:,} 件"


def flow_width(c: Canvas, count: int | None) -> float:
    """件数を線の太さにする。件数なしの図では、いつもの太さ（2）のまま。"""
    if count is None or c.total is None:
        return 2
    ratio = count / c.total if c.total else 0.0
    return 2 + (MAX_WIDTH - 2) * min(1.0, ratio)


def flow_wire(
    c: Canvas,
    points: list[tuple[float, float]],
    count: int | None,
    *,
    label_at: tuple[float, float] | None = None,
    label_gap: float = 6,
    color: str = LINE,
    dashed: bool = False,
    arrow: bool = True,
) -> None:
    """件数に応じた太さの線。label_at があれば、その点の右に「N 件」と書く。"""
    width = flow_width(c, count)
    c.wire(points, color=color, dashed=dashed, arrow=arrow, width=width)
    if label_at is not None and count is not None and c.total is not None:
        lx, ly = label_at
        c.text(
            lx + width / 2 + label_gap,
            ly,
            count_label(count),
            size=SMALL,
            fill=MUTED,
            anchor="start",
            weight="bold",
        )


class TableBlock(Block):
    def __init__(self, name: str) -> None:
        self.name = name
        self.w = max(140.0, text_width(name) + 56)
        self.h = 58.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        rx, ry = self.w / 2, 9.0
        c.add(
            f'<path d="M{fmt(x)},{fmt(y + ry)} A{fmt(rx)},{fmt(ry)} 0 0 0 {fmt(x + self.w)},{fmt(y + ry)} '
            f'V{fmt(y + self.h - ry)} A{fmt(rx)},{fmt(ry)} 0 0 1 {fmt(x)},{fmt(y + self.h - ry)} Z" '
            f'fill="{TABLE_FILL}" stroke="{LINE}" stroke-width="2"/>'
        )
        c.add(
            f'<ellipse cx="{fmt(x + rx)}" cy="{fmt(y + ry)}" rx="{fmt(rx)}" ry="{fmt(ry)}" '
            f'fill="#f8fafc" stroke="{LINE}" stroke-width="2"/>'
        )
        c.text(x + rx, y + 40, self.name, weight="bold")


class GateBlock(Block):
    """条件 1 つの関門。左端の漏斗で「しぼる」ことを表す。"""

    def __init__(
        self, label: str, *, negated: bool = False, funnel: bool = True
    ) -> None:
        self.label = label
        self.negated = negated
        self.funnel = funnel
        icon = 26 if funnel else 0
        self.w = text_width(label) + icon + 32
        self.h = 40.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        stroke = NEGATIVE if self.negated else INK
        dash = ' stroke-dasharray="6 4"' if self.negated else ""
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="6" '
            f'fill="#ffffff" stroke="{stroke}" stroke-width="2"{dash}/>'
        )
        tx = x + 16
        if self.funnel:
            fx, fy = x + 14, y + 11
            c.add(
                f'<polygon points="{fmt(fx)},{fmt(fy)} {fmt(fx + 16)},{fmt(fy)} {fmt(fx + 10)},{fmt(fy + 9)} '
                f'{fmt(fx + 10)},{fmt(fy + 17)} {fmt(fx + 6)},{fmt(fy + 19)} {fmt(fx + 6)},{fmt(fy + 9)}" '
                f'fill="{stroke}"/>'
            )
            tx += 26
        c.text(tx, y + 25, self.label, anchor="start", fill=stroke)


class ResultBlock(Block):
    def __init__(self, columns: tuple[str, ...], count: int | None = None) -> None:
        cols = "すべての列" if columns == ("*",) else ", ".join(columns)
        self.sub = f"列: {cols}"
        self.title = "結果" if count is None else f"結果 {count_label(count)}"
        self.w = max(
            120.0, text_width(self.sub, SMALL) + 36, text_width(self.title) + 36
        )
        self.h = 54.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="16" '
            f'fill="{RESULT_FILL}" stroke="{RESULT_STROKE}" stroke-width="2"/>'
        )
        c.text(x + self.w / 2, y + 23, self.title, weight="bold")
        c.text(x + self.w / 2, y + 42, self.sub, size=SMALL, fill=MUTED)


class FrameBlock(Block):
    """部品のまとまりを枠で囲み、見出しを付ける（まとまり全体の否定に使う）。"""

    def __init__(self, child: Block, title: str, in_count: int | None = None) -> None:
        self.child = child
        self.title = title
        self.in_count = in_count
        self.w = max(child.w, text_width(title, SMALL)) + 32
        self.h = child.h + 40

    def draw(self, c: Canvas, x: float, y: float) -> None:
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="10" '
            f'fill="none" stroke="{NEGATIVE}" stroke-width="2" stroke-dasharray="6 4"/>'
        )
        c.text(x + 12, y + 18, self.title, size=SMALL, fill=NEGATIVE, anchor="start")
        cx = x + self.w / 2
        flow_wire(c, [(cx, y), (cx, y + 28)], self.in_count, arrow=False)
        self.child.draw(c, cx - self.child.w / 2, y + 28)
        flow_wire(
            c,
            [(cx, y + 28 + self.child.h), (cx, y + self.h)],
            self.child.count,
            arrow=False,
        )


class SeriesBlock(Block):
    """部品を縦に並べ、矢印でつなぐ。"""

    def __init__(self, children: list[Block]) -> None:
        self.children = children
        self.w = max(child.w for child in children)
        self.h = sum(child.h for child in children) + ARROW_GAP * (len(children) - 1)

    def draw(self, c: Canvas, x: float, y: float) -> None:
        cx = x + self.w / 2
        cy = y
        for i, child in enumerate(self.children):
            if i:
                flow_wire(
                    c,
                    [(cx, cy), (cx, cy + ARROW_GAP)],
                    self.children[i - 1].count,
                    label_at=(cx, cy + ARROW_GAP / 2 + 4),
                )
                cy += ARROW_GAP
            child.draw(c, cx - child.w / 2, cy)
            cy += child.h


# 円の重なりの形。半径と、中心どうしの距離の半分。
VENN_R = 19.0
VENN_HALF = 12.0


@dataclass(frozen=True)
class MergeStyle:
    kind: str  # "or" | "union" | "intersect" | "except"
    title: str
    note: str


MERGES = {
    "or": MergeStyle("or", "どれかを通れば残る", ""),
    "union": MergeStyle("union", "A と B を合わせる", "重なりは 1 行にまとめる"),
    "intersect": MergeStyle("intersect", "A と B の両方に入るものだけ", ""),
    "except": MergeStyle(
        "except", "A から B に入るものを除く", "A と B を入れ替えると意味が変わる"
    ),
}


class MergeBlock(Block):
    """流れの合流点。2 つの円の重なりで、どの部分が残るかを塗って示す。"""

    def __init__(
        self,
        style: MergeStyle,
        colors: tuple[str, str] = (RESULT_STROKE, RESULT_STROKE),
    ) -> None:
        self.style = style
        self.colors = colors
        label = max(text_width(style.title), text_width(style.note, SMALL))
        # 円を中央に置き、説明を右に書く。中央をそろえるため左右対称の幅にする。
        self.w = 2 * (VENN_R + VENN_HALF + (12 + label if label else 0))
        self.h = 2 * VENN_R + 6

    @property
    def lettered(self) -> bool:
        return self.style.kind != "or"

    def ports(self, n: int) -> list[float]:
        """各流れが入ってくる位置（中央からのずれ）。A は左の円、B は右の円へ入る。"""
        if self.lettered and n == 2:
            return [-VENN_HALF, VENN_HALF]
        return [0.0] * n

    def draw(self, c: Canvas, x: float, y: float) -> None:
        cx, cy = x + self.w / 2, y + 3 + VENN_R
        r, d = VENN_R, VENN_HALF
        lx, rx = cx - d, cx + d
        hh = math.sqrt(r * r - d * d)
        top, bottom = (cx, cy - hh), (cx, cy + hh)
        kind = self.style.kind
        fill = f'fill="{RESULT_FILL}"'
        if kind in ("or", "union"):
            for ccx in (lx, rx):
                c.add(f'<circle cx="{fmt(ccx)}" cy="{fmt(cy)}" r="{fmt(r)}" {fill}/>')
        elif kind == "intersect":
            c.add(
                f'<path d="M{fmt(top[0])},{fmt(top[1])} A{fmt(r)},{fmt(r)} 0 0 1 {fmt(bottom[0])},{fmt(bottom[1])} '
                f'A{fmt(r)},{fmt(r)} 0 0 1 {fmt(top[0])},{fmt(top[1])} Z" {fill}/>'
            )
        else:
            c.add(
                f'<path d="M{fmt(top[0])},{fmt(top[1])} A{fmt(r)},{fmt(r)} 0 1 0 {fmt(bottom[0])},{fmt(bottom[1])} '
                f'A{fmt(r)},{fmt(r)} 0 0 1 {fmt(top[0])},{fmt(top[1])} Z" {fill}/>'
            )
        left_color, right_color = self.colors
        for ccx, color in ((lx, left_color), (rx, right_color)):
            c.add(
                f'<circle cx="{fmt(ccx)}" cy="{fmt(cy)}" r="{fmt(r)}" fill="none" '
                f'stroke="{color}" stroke-width="2"/>'
            )
        if self.lettered:
            c.text(cx - d - 8, cy + 4, "A", size=12, fill=left_color, weight="bold")
            c.text(cx + d + 8, cy + 4, "B", size=12, fill=right_color, weight="bold")
        tx = cx + r + d + 12
        if self.style.note:
            c.text(tx, cy - 2, self.style.title, anchor="start")
            c.text(tx, cy + 14, self.style.note, size=SMALL, fill=MUTED, anchor="start")
        else:
            c.text(tx, cy + 5, self.style.title, anchor="start")


@dataclass(frozen=True)
class Branch:
    block: Block
    color: str = LINE
    dashed: bool = False
    badge: str | None = None
    note: str | None = None  # 合流点の手前に書く短い言葉（「除く」など）


class ParallelBlock(Block):
    """流れを横に分け、下の合流点でまとめる。"""

    STEM = 14.0
    DROP = 36.0
    RISE = 16.0
    INTO = 28.0

    def __init__(
        self,
        branches: list[Branch],
        merge: MergeBlock,
        in_count: int | None = None,
    ) -> None:
        self.branches = branches
        self.merge = merge
        self.in_count = in_count
        # 件数つきでは、枝の出口に「N 件」を書く分だけ合流までを長くする。
        self.rise = self.RISE + (8 if in_count is not None else 0)
        self.inner_w = sum(b.block.w for b in branches) + BRANCH_GAP * (
            len(branches) - 1
        )
        self.w = max(self.inner_w, merge.w)
        tallest = max(b.block.h for b in branches)
        self.h = self.STEM + self.DROP + tallest + self.rise + self.INTO + merge.h

    def draw(self, c: Canvas, x: float, y: float) -> None:
        cx = x + self.w / 2
        bus = y + self.STEM
        child_top = bus + self.DROP
        tallest = max(b.block.h for b in self.branches)
        bus2 = child_top + tallest + self.rise
        merge_top = bus2 + self.INTO
        ports = self.merge.ports(len(self.branches))

        flow_wire(c, [(cx, y), (cx, bus)], self.in_count, arrow=False)
        bx = x + (self.w - self.inner_w) / 2
        for branch, port in zip(self.branches, ports, strict=True):
            block = branch.block
            ccx = bx + block.w / 2
            flow_wire(
                c,
                [(cx, bus), (ccx, bus), (ccx, child_top)],
                self.in_count,
                color=branch.color,
                label_at=(ccx, bus + self.DROP / 2 + 8),
                # 丸印（A / B）があるときは、その右に書く。
                label_gap=14 if branch.badge else 6,
            )
            if branch.badge:
                by = bus + self.DROP / 2 - 3
                c.add(
                    f'<circle cx="{fmt(ccx)}" cy="{fmt(by)}" r="10" fill="#ffffff" '
                    f'stroke="{branch.color}" stroke-width="2"/>'
                )
                c.text(
                    ccx, by + 4, branch.badge, size=12, fill=branch.color, weight="bold"
                )
            block.draw(c, bx, child_top)
            px = cx + port
            flow_wire(
                c,
                [(ccx, child_top + block.h), (ccx, bus2), (px, bus2), (px, merge_top)],
                block.count,
                color=branch.color,
                dashed=branch.dashed,
                label_at=(ccx, child_top + block.h + 13),
            )
            if branch.note:
                c.text(
                    px + 14,
                    bus2 + 17,
                    branch.note,
                    size=SMALL,
                    fill=branch.color,
                    anchor="start",
                )
            bx += block.w + BRANCH_GAP
        self.merge.draw(c, cx - self.merge.w / 2, merge_top)


def cond_block(cond: Cond, flow: Flow | None = None) -> Block:
    """条件 1 つ分の部品。flow があれば、部品を出る行の数を数えて持たせる。"""
    block: Block
    if isinstance(cond, Compare):
        block = GateBlock(compare_text(cond))
    elif isinstance(cond, Not):
        if isinstance(cond.child, Compare):
            block = GateBlock(f"{compare_text(cond.child)} ではない", negated=True)
        else:
            block = FrameBlock(
                cond_block(cond.child, flow),
                "この中を通るものは除く",
                flow.count() if flow else None,
            )
    else:
        block = group_block(cond, flow)
    if flow is not None:
        block.count = flow.count(cond)
    return block


def group_block(group: BoolGroup, flow: Flow | None = None) -> Block:
    if group.kind == "and":
        # 縦に並んだ関門は、手前の関門をすべて通った行だけを受け取る。
        blocks: list[Block] = []
        step = flow
        for child in group.children:
            blocks.append(cond_block(child, step))
            step = step.then(child) if step else None
        return SeriesBlock(blocks)
    # 横に分かれた道は、どれも分かれる前の行をそのまま受け取る。
    return ParallelBlock(
        [Branch(cond_block(child, flow)) for child in group.children],
        MergeBlock(MERGES["or"]),
        flow.count() if flow else None,
    )


def query_block(query: Query, counter: Counter | None = None) -> Block:
    if isinstance(query, Select):
        flow = Flow(counter, query.table) if counter else None
        if query.where is None:
            block = GateBlock("すべての行", funnel=False)
            block.count = flow.count() if flow else None
            return block
        return cond_block(query.where, flow)
    return set_block(query, counter)


def set_block(query: SetOp, counter: Counter | None = None) -> Block:
    is_except = query.kind == "except"
    right_color = NEGATIVE if is_except else COLOR_B
    branches = [
        Branch(query_block(query.left, counter), color=COLOR_A, badge="A"),
        Branch(
            query_block(query.right, counter),
            color=right_color,
            dashed=is_except,
            badge="B",
            note="除く" if is_except else None,
        ),
    ]
    # A も B も、表の全行から始まる。
    block = ParallelBlock(
        branches,
        MergeBlock(MERGES[query.kind], (COLOR_A, right_color)),
        counter.rows(tables(query)[0]) if counter else None,
    )
    if counter is not None:
        block.count = counter.result(query)
    return block


def diagram_block(query: Query, counter: Counter | None = None) -> Block:
    names = tables(query)
    if len(names) != 1:
        raise UnsupportedSQLError("複数の表を読む SQL はまだ図にできません。")
    table = TableBlock(names[0])
    parts: list[Block] = [table]
    if counter is not None:
        table.count = counter.rows(names[0])
    if not (isinstance(query, Select) and query.where is None):
        parts.append(query_block(query, counter))
    parts.append(
        ResultBlock(output_columns(query), counter.result(query) if counter else None)
    )
    return SeriesBlock(parts)


def render(query: Query, title: str = "", counter: Counter | None = None) -> str:
    """問い合わせをデータフロー図の SVG 文字列にする。同じ入力からは同じ文字列が出る。

    counter を渡すと、各関門を通った行の数を数え、線の太さと「N 件」で描き込む。
    """
    block = diagram_block(query, counter)
    total = block.children[0].count if isinstance(block, SeriesBlock) else None
    return render_block(block, title=title, total=total)


class FlowSample(Block):
    """凡例用。太い線と細い線を並べて、線の太さが件数であることを見せる。"""

    def __init__(self) -> None:
        self.w = 110.0
        self.h = 40.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        for dx, count in ((14, 10), (70, 2)):
            flow_wire(
                c,
                [(x + dx, y), (x + dx, y + self.h)],
                count,
                label_at=(x + dx, y + self.h / 2 + 4),
            )


def legend() -> list[tuple[str, str]]:
    """図の読み方の見本。（SVG, 説明）の組を、見せる順に返す。"""
    pairs: list[tuple[Block, str]] = [
        (TableBlock("表"), "データを読む表。"),
        (
            GateBlock("条件"),
            "関門。条件に当てはまる行だけが下へ進む。縦に並んだ関門はすべて通る必要がある（AND）。",
        ),
        (GateBlock("条件 ではない", negated=True), "赤い破線の関門は「〜ではない」。"),
        (
            MergeBlock(MergeStyle("or", "", "")),
            "横に分かれた道の合流点。どれか 1 本を通れば残る（OR）。",
        ),
        (
            MergeBlock(MergeStyle("union", "", ""), (COLOR_A, COLOR_B)),
            "A と B を合わせる（UNION）。塗った部分が結果に残る。",
        ),
        (
            MergeBlock(MergeStyle("intersect", "", ""), (COLOR_A, COLOR_B)),
            "A と B の両方に入るものだけ（INTERSECT）。",
        ),
        (
            MergeBlock(MergeStyle("except", "", ""), (COLOR_A, NEGATIVE)),
            "A から B に入るものを除く（EXCEPT）。除く側の線は赤い破線。",
        ),
        (ResultBlock(("列",)), "結果。"),
    ]
    out = [(render_block(block, margin=4), text) for block, text in pairs]
    out.append(
        (
            render_block(FlowSample(), margin=4, total=10),
            "件数つきの図では、線の太さと「N 件」が、その道を通った行の数。"
            "関門の前後で数が減ったところが、しぼられたところ。",
        )
    )
    return out


RENDERER = Renderer(
    key="dataflow",
    name="データフロー図",
    description="表から結果まで、データが上から下へ流れる道筋として描く。",
    render=render,
    legend=legend,
    render_counted=render,
)
