"""描き方の一覧。

新しい描き方を足すときは、このフォルダに 1 ファイル置いて Renderer を作り、
RENDERERS に 1 行足す。カタログは、パターンごとのページにここの順で図を並べる。
先頭の描き方は、一覧ページの見本の図にも使う。
"""

from sqlviz.renderers import dataflow
from sqlviz.renderers.base import Renderer

RENDERERS: tuple[Renderer, ...] = (dataflow.RENDERER,)

__all__ = ["RENDERERS", "Renderer"]
