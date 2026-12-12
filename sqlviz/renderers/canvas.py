"""図を SVG で描くための共通部品。どの描き方からも使う。

座標は文字数からの見積もりで決める。フォントを測らないので、どの環境でも同じ SVG になる。
"""

from __future__ import annotations

from html import escape

FONT = 14
SMALL = 12
FONT_FAMILY = "'Hiragino Sans','Noto Sans JP','Yu Gothic',Meiryo,sans-serif"

INK = "#1f2937"
MUTED = "#6b7280"
LINE = "#64748b"

MARGIN = 24


def fmt(v: float) -> str:
    """座標を短く、いつも同じ形の文字列にする。"""
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def text_width(text: str, size: float = FONT) -> float:
    """文字幅の見積もり。半角は 0.6 文字分、それ以外は 1 文字分とする。"""
    return sum(0.6 if ord(ch) < 128 else 1.0 for ch in text) * size


class Canvas:
    def __init__(self, total: int | None = None) -> None:
        self.parts: list[str] = []
        # 件数つきで描くときの基準の行数（線の太さを決める）。None なら件数なし。
        self.total = total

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
        width: float = 2,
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
        # 太い線は角を丸めて、折れ曲がりの外側が尖って飛び出さないようにする。
        join = ' stroke-linejoin="round"' if width != 2 else ""
        self.add(
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{fmt(width)}"{dash}{join}/>'
        )
        if arrow:
            lx, ly = points[-1]
            half = max(5.0, width / 2 + 3)
            self.add(
                f'<polygon points="{fmt(lx - half)},{fmt(ly - 9)} {fmt(lx + half)},{fmt(ly - 9)} '
                f'{fmt(lx)},{fmt(ly)}" fill="{color}"/>'
            )


class Block:
    """図の部品。幅 w・高さ h の箱に収まり、上辺の中央から入って下辺の中央から出る。"""

    w: float
    h: float
    # 件数つきで描くとき、この部品を出て下へ進む行の数。件数なしなら None。
    count: int | None = None

    def draw(self, c: Canvas, x: float, y: float) -> None:
        raise NotImplementedError


def render_block(
    block: Block,
    *,
    margin: float = MARGIN,
    title: str = "",
    total: int | None = None,
) -> str:
    """部品 1 つを SVG 文字列にする。白い下地を敷くので、暗い画面でも読める。"""
    width = block.w + 2 * margin
    height = block.h + 2 * margin
    canvas = Canvas(total)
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
