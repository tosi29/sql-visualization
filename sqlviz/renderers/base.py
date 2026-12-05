"""描き方（レンダラー）の共通の形。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlviz.model import Query


@dataclass(frozen=True)
class Renderer:
    """1 つの描き方。

    render は問い合わせを SVG 文字列にする。同じ入力からは必ず同じ文字列を返すこと。
    描けない形なら sqlviz.UnsupportedSQLError を投げる（一部だけ描いてはいけない）。
    legend は図の読み方の見本を（SVG, 説明）の組で返す。
    """

    key: str  # 識別子。英小文字（ファイル名・HTML の id に使う）
    name: str  # カタログに出す名前
    description: str  # 描き方の考え方を一文で
    render: Callable[[Query, str], str]
    legend: Callable[[], list[tuple[str, str]]]

    def draw(self, query: Query, *, title: str = "") -> str:
        return self.render(query, title)
