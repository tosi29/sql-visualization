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

座標は文字数からの見積もりで決める。フォントを測らないので、どの環境でも同じ SVG になる。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from html import escape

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

FONT = 14
SMALL = 12
FONT_FAMILY = "'Hiragino Sans','Noto Sans JP','Yu Gothic',Meiryo,sans-serif"

INK = "#1f2937"
MUTED = "#6b7280"
LINE = "#64748b"
COLOR_A = "#2563eb"
COLOR_B = "#d97706"
NEGATIVE = "#dc2626"
RESULT_FILL = "#bbf7d0"
RESULT_STROKE = "#16a34a"
TABLE_FILL = "#e2e8f0"

MARGIN = 24
ARROW_GAP = 28  # 縦に並べた部品どうしの間隔（矢印の長さ）
BRANCH_GAP = 28  # 横に並べた流れどうしの間隔


def fmt(v: float) -> str:
    """座標を短く、いつも同じ形の文字列にする。"""
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def text_width(text: str, size: float = FONT) -> float:
    """文字幅の見積もり。半角は 0.6 文字分、それ以外は 1 文字分とする。"""
    return sum(0.6 if ord(ch) < 128 else 1.0 for ch in text) * size


class Canvas:
    def __init__(self) -> None:
        self.parts: list[str] = []

    def add(self, element: str) -> None:
        self.parts.append(element)

    def text(
        self,
        x: float,
        y: float,
        body: str,
        *,
        size: float = FONT,
        fill: str = INK,
        anchor: str = "middle",
        weight: str | None = None,
    ) -> None:
        bold = f' font-weight="{weight}"' if weight else ""
        self.add(
            f'<text x="{fmt(x)}" y="{fmt(y)}" font-size="{fmt(size)}" fill="{fill}" '
            f'text-anchor="{anchor}"{bold}>{escape(body)}</text>'
        )

    def wire(
        self,
        points: list[tuple[float, float]],
        *,
        color: str = LINE,
        dashed: bool = False,
        arrow: bool = True,
    ) -> None:
        """点を順に結ぶ線。arrow なら最後の点に下向きの矢じりを付ける。"""
        if arrow:
            # 矢じりの分だけ線を短くして、先端が線に埋もれないようにする。
            *head, (lx, ly) = points
            body = [*head, (lx, ly - 7)]
        else:
            body = points
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        pts = " ".join(f"{fmt(px)},{fmt(py)}" for px, py in body)
        self.add(
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"{dash}/>'
        )
        if arrow:
            lx, ly = points[-1]
            self.add(
                f'<polygon points="{fmt(lx - 5)},{fmt(ly - 9)} {fmt(lx + 5)},{fmt(ly - 9)} '
                f'{fmt(lx)},{fmt(ly)}" fill="{color}"/>'
            )


class Block:
    """図の部品。幅 w・高さ h の箱に収まり、上辺の中央から入って下辺の中央から出る。"""

    w: float
    h: float

    def draw(self, c: Canvas, x: float, y: float) -> None:
        raise NotImplementedError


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
    def __init__(self, columns: tuple[str, ...]) -> None:
        cols = "すべての列" if columns == ("*",) else ", ".join(columns)
        self.sub = f"列: {cols}"
        self.w = max(120.0, text_width(self.sub, SMALL) + 36)
        self.h = 54.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="16" '
            f'fill="{RESULT_FILL}" stroke="{RESULT_STROKE}" stroke-width="2"/>'
        )
        c.text(x + self.w / 2, y + 23, "結果", weight="bold")
        c.text(x + self.w / 2, y + 42, self.sub, size=SMALL, fill=MUTED)


class FrameBlock(Block):
    """部品のまとまりを枠で囲み、見出しを付ける（まとまり全体の否定に使う）。"""

    def __init__(self, child: Block, title: str) -> None:
        self.child = child
        self.title = title
        self.w = max(child.w, text_width(title, SMALL)) + 32
        self.h = child.h + 40

    def draw(self, c: Canvas, x: float, y: float) -> None:
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="10" '
            f'fill="none" stroke="{NEGATIVE}" stroke-width="2" stroke-dasharray="6 4"/>'
        )
        c.text(x + 12, y + 18, self.title, size=SMALL, fill=NEGATIVE, anchor="start")
        cx = x + self.w / 2
        c.wire([(cx, y), (cx, y + 28)], arrow=False)
        self.child.draw(c, cx - self.child.w / 2, y + 28)
        c.wire([(cx, y + 28 + self.child.h), (cx, y + self.h)], arrow=False)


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
                c.wire([(cx, cy), (cx, cy + ARROW_GAP)])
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

    def __init__(self, branches: list[Branch], merge: MergeBlock) -> None:
        self.branches = branches
        self.merge = merge
        self.inner_w = sum(b.block.w for b in branches) + BRANCH_GAP * (
            len(branches) - 1
        )
        self.w = max(self.inner_w, merge.w)
        tallest = max(b.block.h for b in branches)
        self.h = self.STEM + self.DROP + tallest + self.RISE + self.INTO + merge.h

    def draw(self, c: Canvas, x: float, y: float) -> None:
        cx = x + self.w / 2
        bus = y + self.STEM
        child_top = bus + self.DROP
        tallest = max(b.block.h for b in self.branches)
        bus2 = child_top + tallest + self.RISE
        merge_top = bus2 + self.INTO
        ports = self.merge.ports(len(self.branches))

        c.wire([(cx, y), (cx, bus)], arrow=False)
        bx = x + (self.w - self.inner_w) / 2
        for branch, port in zip(self.branches, ports, strict=True):
            block = branch.block
            ccx = bx + block.w / 2
            c.wire([(cx, bus), (ccx, bus), (ccx, child_top)], color=branch.color)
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
            c.wire(
                [(ccx, child_top + block.h), (ccx, bus2), (px, bus2), (px, merge_top)],
                color=branch.color,
                dashed=branch.dashed,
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


def cond_block(cond: Cond) -> Block:
    if isinstance(cond, Compare):
        return GateBlock(compare_text(cond))
    if isinstance(cond, Not):
        if isinstance(cond.child, Compare):
            return GateBlock(f"{compare_text(cond.child)} ではない", negated=True)
        return FrameBlock(cond_block(cond.child), "この中を通るものは除く")
    return group_block(cond)


def group_block(group: BoolGroup) -> Block:
    blocks = [cond_block(child) for child in group.children]
    if group.kind == "and":
        return SeriesBlock(blocks)
    return ParallelBlock([Branch(b) for b in blocks], MergeBlock(MERGES["or"]))


def query_block(query: Query) -> Block:
    if isinstance(query, Select):
        if query.where is None:
            return GateBlock("すべての行", funnel=False)
        return cond_block(query.where)
    return set_block(query)


def set_block(query: SetOp) -> Block:
    is_except = query.kind == "except"
    right_color = NEGATIVE if is_except else COLOR_B
    branches = [
        Branch(query_block(query.left), color=COLOR_A, badge="A"),
        Branch(
            query_block(query.right),
            color=right_color,
            dashed=is_except,
            badge="B",
            note="除く" if is_except else None,
        ),
    ]
    return ParallelBlock(
        branches, MergeBlock(MERGES[query.kind], (COLOR_A, right_color))
    )


def diagram_block(query: Query) -> Block:
    names = tables(query)
    if len(names) != 1:
        from sqlviz.parse import UnsupportedSQLError

        raise UnsupportedSQLError("複数の表を読む SQL はまだ図にできません。")
    parts: list[Block] = [TableBlock(names[0])]
    if not (isinstance(query, Select) and query.where is None):
        parts.append(query_block(query))
    parts.append(ResultBlock(output_columns(query)))
    return SeriesBlock(parts)


def render_block(block: Block, *, margin: float = MARGIN, title: str = "") -> str:
    """部品 1 つを SVG 文字列にする。白い下地を敷くので、暗い画面でも読める。"""
    width = block.w + 2 * margin
    height = block.h + 2 * margin
    canvas = Canvas()
    block.draw(canvas, margin, margin)
    label = f"<title>{escape(title)}</title>" if title else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(width)}" height="{fmt(height)}" '
        f'viewBox="0 0 {fmt(width)} {fmt(height)}" role="img" font-family="{FONT_FAMILY}">'
        f"{label}"
        f'<rect width="{fmt(width)}" height="{fmt(height)}" fill="#ffffff"/>'
        + "".join(canvas.parts)
        + "</svg>"
    )


def render_svg(query: Query, *, title: str = "") -> str:
    """問い合わせをデータフロー図の SVG 文字列にする。同じ入力からは同じ文字列が出る。"""
    return render_block(diagram_block(query), title=title)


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
    return [(render_block(block, margin=4), text) for block, text in pairs]
