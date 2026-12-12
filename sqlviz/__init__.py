"""SQL を解析し、一般の人が読める図（SVG）を決定論的に描く。

流れは 3 段に分かれる。

1. parse: DuckDB の json_serialize_sql で構文木を取り、小さな中間形式（model）に落とす。
   図にできない書き方は UnsupportedSQLError で理由を添えて断る。
2. describe: 中間形式から、条件の言い回しと「何を探しているか」の一文を作る。
3. renderers: 中間形式から SVG を組み立てる。描き方ごとに 1 ファイルで、どれも
   乱数・時刻・辞書の順序に頼らないので、同じ SQL からは必ず同じ文字列が出る。
4. counts: データがあれば、各関門を通った行の数を DuckDB で数え、図に描き込む。
"""

from sqlviz.counts import Counter
from sqlviz.describe import summarize
from sqlviz.model import Query
from sqlviz.parse import UnsupportedSQLError, parse_sql
from sqlviz.renderers import RENDERERS, Renderer

__all__ = [
    "Counter",
    "RENDERERS",
    "Query",
    "Renderer",
    "UnsupportedSQLError",
    "parse_sql",
    "summarize",
]
