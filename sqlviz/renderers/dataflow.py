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
* 2 つの円筒から伸びた線が二重枠の箱（結合の関門）に入る: JOIN。
  結合の列の値が等しい行どうしが横につながって下へ進む。相手が複数あれば、その数だけ行が増える。
  相手が見つからなかった行は関門の横から出る。赤い破線の先の ✕ は「ここで落ちる」。
  LEFT JOIN では、左の表の相手が無い行は青い線で関門を迂回し、右の列を空欄にして合流する。
* 黄色の箱: 注意書き。LEFT JOIN で残したはずの行を WHERE が必ず落としてしまう、のような
  書き方と結果の食い違いを、SQL の形から決定論的に見つけて示す。
* 緑の角丸の箱: 結果。

"""

from __future__ import annotations

import math
from dataclasses import dataclass

from sqlviz.describe import compare_text
from sqlviz.model import (
    BoolGroup,
    Compare,
    Cond,
    JoinKind,
    Not,
    Query,
    Select,
    SetOp,
    has_join,
    output_columns,
    tables,
    where_drops_unmatched,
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
WARN_FILL = "#fef3c7"
WARN_STROKE = "#d97706"
WARN_INK = "#92400e"

ARROW_GAP = 28  # 縦に並べた部品どうしの間隔（矢印の長さ）
BRANCH_GAP = 28  # 横に並べた流れどうしの間隔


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


class JoinGateBlock(Block):
    """結合の関門。二重枠で、ふつうの関門（しぼる）と見分ける。"""

    PAD = 14.0

    def __init__(self, left_key: str, right_key: str) -> None:
        self.title = f"結合: {left_key} = {right_key}"
        self.lines = (
            "値が等しい行どうしを横につなぐ",
            "相手が複数あれば、その数だけ行が増える",
        )
        widest = max(
            text_width(self.title), *(text_width(line, SMALL) for line in self.lines)
        )
        self.w = widest + 2 * self.PAD + 8
        self.h = 70.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="8" '
            f'fill="#f8fafc" stroke="{INK}" stroke-width="2"/>'
        )
        c.add(
            f'<rect x="{fmt(x + 4)}" y="{fmt(y + 4)}" width="{fmt(self.w - 8)}" '
            f'height="{fmt(self.h - 8)}" rx="5" fill="none" stroke="{INK}" stroke-width="1"/>'
        )
        cx = x + self.w / 2
        c.text(cx, y + 26, self.title, weight="bold")
        c.text(cx, y + 44, self.lines[0], size=SMALL, fill=MUTED)
        c.text(cx, y + 59, self.lines[1], size=SMALL, fill=MUTED)


def _drop_mark(c: Canvas, x: float, y: float) -> None:
    """「ここで落ちる」の ✕ 印。(x, y) が中心。"""
    r = 6.0
    for dx in (-r, r):
        c.add(
            f'<line x1="{fmt(x - r)}" y1="{fmt(y - dx)}" x2="{fmt(x + r)}" y2="{fmt(y + dx)}" '
            f'stroke="{NEGATIVE}" stroke-width="2.5" stroke-linecap="round"/>'
        )


def _side_arrow(
    c: Canvas, points: list[tuple[float, float]], color: str, sign: float
) -> None:
    """最後の区間が横向きの線。sign は矢じりの向き（+1 で右、-1 で左）。"""
    *head, (lx, ly) = points
    pts = " ".join(f"{fmt(px)},{fmt(py)}" for px, py in [*head, (lx - sign * 7, ly)])
    c.add(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"/>')
    c.add(
        f'<polygon points="{fmt(lx - sign * 9)},{fmt(ly - 5)} {fmt(lx - sign * 9)},{fmt(ly + 5)} '
        f'{fmt(lx)},{fmt(ly)}" fill="{color}"/>'
    )


class JoinBlock(Block):
    """2 つの表を結合の関門で合流させる。相手が無い行の行き先を、関門の横に描き分ける。"""

    TABLE_GAP = 56.0
    BUS = 18.0  # 表の下から、横へ曲がるまで
    INTO = 40.0  # 表の下から、関門の上まで
    OUT = 34.0  # 関門の横から、脇の線まで
    DROP = 30.0  # 関門の下から、✕ の矢印の先まで
    TEXT_GAP = 8.0

    def __init__(
        self, left: str, right: str, kind: JoinKind, left_key: str, right_key: str
    ) -> None:
        self.kind = kind
        self.left_table = TableBlock(left)
        self.right_table = TableBlock(right)
        self.gate = JoinGateBlock(left_key, right_key)
        if kind == "left":
            self.left_lines = (
                f"相手が無い {left} の行も残す",
                f"{right} の列は空欄（NULL）",
            )
        else:
            self.left_lines = (f"相手が無い {left} の行", "ここで落ちる")
        self.right_lines = (f"相手が無い {right} の行", "ここで落ちる")
        tables_h = max(self.left_table.h, self.right_table.h)
        self.gate_top = tables_h + self.INTO
        self.gate_bottom = self.gate_top + self.gate.h
        self.h = self.gate_bottom + self.DROP + 58
        side = self.gate.w / 2 + self.OUT + self.TEXT_GAP
        left_ext = max(
            self.TABLE_GAP / 2 + self.left_table.w,
            side + max(text_width(t, SMALL) for t in self.left_lines),
        )
        right_ext = max(
            self.TABLE_GAP / 2 + self.right_table.w,
            side + max(text_width(t, SMALL) for t in self.right_lines),
        )
        self.w = 2 * max(left_ext, right_ext)

    def draw(self, c: Canvas, x: float, y: float) -> None:
        cx = x + self.w / 2
        lt, rt, gate = self.left_table, self.right_table, self.gate
        lx = cx - self.TABLE_GAP / 2 - lt.w
        rx = cx + self.TABLE_GAP / 2
        lt.draw(c, lx, y)
        rt.draw(c, rx, y)

        gy = y + self.gate_top
        gb = y + self.gate_bottom
        gx = cx - gate.w / 2
        # 左右の表から関門へ。色で、どちらの表から来た行かを見分ける。
        # 表の真下に関門があればまっすぐ下ろし、はみ出す表だけ関門の端へ曲げる。
        reach = gate.w / 2 - 20
        for tcx, th, color in (
            (lx + lt.w / 2, lt.h, COLOR_A),
            (rx + rt.w / 2, rt.h, COLOR_B),
        ):
            port = min(max(tcx, cx - reach), cx + reach)
            top = y + th
            if port == tcx:
                c.wire([(tcx, top), (tcx, gy)], color=color)
            else:
                bus = top + self.BUS
                c.wire([(tcx, top), (tcx, bus), (port, bus), (port, gy)], color=color)
        gate.draw(c, gx, gy)

        # 相手が見つかった組は、関門の下から結果へ進む。
        c.wire([(cx, gb), (cx, y + self.h)], arrow=False)
        c.text(
            cx + 8,
            gb + 18,
            "相手が見つかった組",
            size=SMALL,
            fill=MUTED,
            anchor="start",
        )

        mid = gy + gate.h / 2
        end = gb + self.DROP
        # 右の表の相手が無い行は、INNER でも LEFT でも落ちる。
        ox = gx + gate.w + self.OUT
        right_points = [(gx + gate.w, mid), (ox, mid), (ox, end)]
        self._drop(c, right_points, self.right_lines, "start")
        ox = gx - self.OUT
        if self.kind == "inner":
            self._drop(c, [(gx, mid), (ox, mid), (ox, end)], self.left_lines, "end")
            return
        # LEFT JOIN: 左の表の相手が無い行は、関門を迂回して合流する。
        join_y = end + 18
        _side_arrow(
            c, [(gx, mid), (ox, mid), (ox, join_y), (cx - 4, join_y)], COLOR_A, 1
        )
        c.add(f'<circle cx="{fmt(cx)}" cy="{fmt(join_y)}" r="4" fill="{COLOR_A}"/>')
        tx = ox - self.TEXT_GAP
        for i, line in enumerate(self.left_lines):
            c.text(tx, gb + 14 + 16 * i, line, size=SMALL, fill=COLOR_A, anchor="end")

    @staticmethod
    def _drop(
        c: Canvas,
        points: list[tuple[float, float]],
        lines: tuple[str, ...],
        anchor: str,
    ) -> None:
        """相手が無い行を、赤い破線で脇へ出して ✕ で止める。"""
        c.wire(points, color=NEGATIVE, dashed=True)
        ox, end = points[-1]
        _drop_mark(c, ox, end + 10)
        # 文字は図の外側へ伸ばし、真ん中の流れと重ならないようにする。
        tx = ox + 10 if anchor == "end" else ox - 10
        for i, line in enumerate(lines):
            c.text(
                tx, end + 36 + 15 * i, line, size=SMALL, fill=NEGATIVE, anchor=anchor
            )


class SideLegendBlock(Block):
    """凡例用: 関門の横から出る線だけを描いた見本。"""

    def __init__(self, passes: bool) -> None:
        self.passes = passes
        self.w = 64.0
        self.h = 40.0

    def draw(self, c: Canvas, x: float, y: float) -> None:
        if self.passes:
            _side_arrow(
                c,
                [
                    (x, y + 6),
                    (x + 14, y + 6),
                    (x + 14, y + 26),
                    (x + self.w - 4, y + 26),
                ],
                COLOR_A,
                1,
            )
            c.add(
                f'<circle cx="{fmt(x + self.w)}" cy="{fmt(y + 26)}" r="4" fill="{COLOR_A}"/>'
            )
        else:
            c.wire(
                [(x, y + 6), (x + 30, y + 6), (x + 30, y + 22)],
                color=NEGATIVE,
                dashed=True,
            )
            _drop_mark(c, x + 30, y + 32)


class WarningBlock(Block):
    """注意書き。SQL の形から決まる、書き方と結果の食い違いを示す。"""

    def __init__(self, lines: tuple[str, ...]) -> None:
        self.lines = lines
        self.w = max(text_width(line, SMALL) for line in lines) + 52
        self.h = 16.0 + 17 * len(lines)

    def draw(self, c: Canvas, x: float, y: float) -> None:
        c.add(
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(self.w)}" height="{fmt(self.h)}" rx="6" '
            f'fill="{WARN_FILL}" stroke="{WARN_STROKE}" stroke-width="2"/>'
        )
        c.text(x + 18, y + 25, "!", size=18, fill=WARN_STROKE, weight="bold")
        for i, line in enumerate(self.lines):
            c.text(
                x + 36, y + 24 + 17 * i, line, size=SMALL, fill=WARN_INK, anchor="start"
            )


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


def join_diagram_block(query: Query) -> Block:
    if not isinstance(query, Select) or query.join is None:
        raise UnsupportedSQLError(
            "集合演算と JOIN を組み合わせた SQL はまだ図にできません。"
        )
    join = query.join
    parts: list[Block] = [
        JoinBlock(query.table, join.table, join.kind, join.left_key, join.right_key)
    ]
    if query.where is not None:
        parts.append(cond_block(query.where))
        if where_drops_unmatched(query):
            parts.append(
                WarningBlock(
                    (
                        f"この条件は {join.table} の列が空欄だと真にならない。",
                        f"迂回して残したはずの {query.table} の行も、ここで全部落ちる",
                        "（結果は INNER JOIN と同じ）。",
                    )
                )
            )
    parts.append(ResultBlock(output_columns(query)))
    return SeriesBlock(parts)


def diagram_block(query: Query) -> Block:
    if has_join(query):
        return join_diagram_block(query)
    names = tables(query)
    if len(names) != 1:
        raise UnsupportedSQLError("複数の表を読む SQL はまだ図にできません。")
    parts: list[Block] = [TableBlock(names[0])]
    if not (isinstance(query, Select) and query.where is None):
        parts.append(query_block(query))
    parts.append(ResultBlock(output_columns(query)))
    return SeriesBlock(parts)


def render(query: Query, title: str = "") -> str:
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
        (
            JoinGateBlock("A.列", "B.列"),
            "結合の関門（JOIN）。上の 2 つの表から、列の値が等しい行どうしをつないで下へ進める。",
        ),
        (
            SideLegendBlock(passes=False),
            "相手が無く、ここで落ちる行（INNER JOIN の両側と、LEFT JOIN の右の表）。",
        ),
        (
            SideLegendBlock(passes=True),
            "LEFT JOIN で相手が無い左の表の行。右の列を空欄（NULL）にして合流する。",
        ),
        (
            WarningBlock(("注意書き",)),
            "書き方と結果が食い違うところ（LEFT JOIN で残した行を WHERE が必ず落とす、など）。",
        ),
        (ResultBlock(("列",)), "結果。"),
    ]
    return [(render_block(block, margin=4), text) for block, text in pairs]


RENDERER = Renderer(
    key="dataflow",
    name="データフロー図",
    description="表から結果まで、データが上から下へ流れる道筋として描く。",
    render=render,
    legend=legend,
)
