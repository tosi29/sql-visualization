"""patterns/ の SQL を図にして、docs/ にカタログの HTML を書き出す。

    uv run python -m catalog.build

docs/ は GitHub Pages でそのまま公開する前提の生成物。手で編集せず、このスクリプトで作り直す。
同じ patterns/ からは、いつ実行しても同じファイルができる（時刻や乱数を入れない）。

パターンの SQL ファイルは、先頭の「-- 」で始まる行を見出しと説明として読む。
1 行目が見出し、残りが説明。それより後ろが SQL の本文として図の横に載る。
"""

from __future__ import annotations

import argparse
import shutil
from dataclasses import dataclass
from html import escape
from pathlib import Path

from sqlviz import UnsupportedSQLError, parse_sql, render_svg, summarize
from sqlviz.svg import legend

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = ROOT / "patterns"
DOCS = ROOT / "docs"
STYLE = Path(__file__).resolve().parent / "style.css"

SITE_TITLE = "SQL の図カタログ"


@dataclass(frozen=True)
class Pattern:
    slug: str  # 出力ファイル名に使う。patterns/ からの相対パスを - でつないだもの
    title: str
    notes: tuple[str, ...]
    sql: str  # 見出しのコメントを除いた本文
    summary: str | None
    svg: str | None
    error: str | None  # 図にできなかったときの理由


def find_patterns(root: Path) -> list[Path]:
    """番号付きの SQL ファイル（01_xxx.sql など）を、パスの順に並べて返す。"""
    return sorted(
        (p for p in root.rglob("[0-9][0-9]_*.sql") if p.is_file()),
        key=lambda p: p.relative_to(root).as_posix(),
    )


def split_header(text: str) -> tuple[list[str], str]:
    lines = text.splitlines()
    header: list[str] = []
    while lines and lines[0].startswith("--"):
        header.append(lines.pop(0).removeprefix("--").strip())
    return header, "\n".join(lines).strip()


def load_pattern(path: Path, root: Path) -> Pattern:
    text = path.read_text(encoding="utf-8")
    header, body = split_header(text)
    slug = "-".join(path.relative_to(root).with_suffix("").parts)
    title = header[0] if header else slug
    notes = tuple(line for line in header[1:] if line)
    try:
        query = parse_sql(text)
        summary = summarize(query)
        svg = render_svg(query, title=summary)
        error = None
    except UnsupportedSQLError as exc:
        summary, svg, error = None, None, str(exc)
    return Pattern(slug, title, notes, body, summary, svg, error)


def page(title: str, body: str, *, depth: int) -> str:
    up = "../" * depth
    return f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<link rel="stylesheet" href="{up}assets/style.css">
</head>
<body>
<header class="site"><a href="{up}index.html">{escape(SITE_TITLE)}</a></header>
<main>
{body}
</main>
</body>
</html>
"""


def diagram(pattern: Pattern) -> str:
    if pattern.svg is not None:
        return f'<div class="diagram">{pattern.svg}</div>'
    return f'<p class="unsupported">図にできません: {escape(pattern.error or "")}</p>'


def index_html(patterns: list[Pattern]) -> str:
    items = "\n".join(
        f"""<li><span class="icon">{svg}</span><span>{escape(text)}</span></li>"""
        for svg, text in legend()
    )
    cards = "\n".join(
        f"""<li class="card"><a href="patterns/{p.slug}.html">
<span class="slug">{escape(p.slug)}</span>
<span class="title">{escape(p.title)}</span>
<span class="summary">{escape(p.summary or "図にできません")}</span>
{diagram(p)}
</a></li>"""
        for p in patterns
    )
    body = f"""<h1>{escape(SITE_TITLE)}</h1>
<p class="lead">AI が書いた SQL の意味を、決まったルールで描いた図から読み取るための試作です。図はどれも、SQL を解析してプログラムで描いています。同じ SQL からは、いつも同じ図ができます。</p>
<section class="legend">
<h2>図の読み方</h2>
<p>データは上から下へ流れます。</p>
<ul>
{items}
</ul>
</section>
<section>
<h2>パターン</h2>
<ol class="cards">
{cards}
</ol>
</section>"""
    return page(SITE_TITLE, body, depth=0)


def pattern_html(patterns: list[Pattern], i: int) -> str:
    p = patterns[i]
    notes = "".join(f"<li>{escape(n)}</li>" for n in p.notes)
    nav = []
    if i > 0:
        prev = patterns[i - 1]
        nav.append(
            f'<a class="prev" href="{prev.slug}.html">← {escape(prev.title)}</a>'
        )
    if i + 1 < len(patterns):
        nxt = patterns[i + 1]
        nav.append(f'<a class="next" href="{nxt.slug}.html">{escape(nxt.title)} →</a>')
    summary = (
        f'<p class="summary"><span class="label">何を探しているか</span>{escape(p.summary)}</p>'
        if p.summary
        else ""
    )
    body = f"""<p class="crumb"><a href="../index.html">一覧</a> / {escape(p.slug)}</p>
<h1>{escape(p.title)}</h1>
{summary}
<div class="pair">
<figure>{diagram(p)}</figure>
<section class="sql">
<h2>SQL</h2>
<pre><code>{escape(p.sql)}</code></pre>
{f'<ul class="notes">{notes}</ul>' if notes else ""}
</section>
</div>
<nav class="pager">{"".join(nav)}</nav>"""
    return page(f"{p.title} | {SITE_TITLE}", body, depth=1)


def build(patterns_dir: Path = PATTERNS, out: Path = DOCS) -> list[Path]:
    """カタログを out に書き出し、書いたファイルを返す。out の中の古い生成物は消す。"""
    patterns = [
        load_pattern(path, patterns_dir) for path in find_patterns(patterns_dir)
    ]
    for sub in ("patterns", "assets"):
        if (out / sub).exists():
            shutil.rmtree(out / sub)
    files: dict[Path, str] = {
        out / "index.html": index_html(patterns),
        out / "assets" / "style.css": STYLE.read_text(encoding="utf-8"),
        # GitHub Pages の Jekyll 処理を通さず、そのまま配信させる。
        out / ".nojekyll": "",
    }
    for i, p in enumerate(patterns):
        files[out / "patterns" / f"{p.slug}.html"] = pattern_html(patterns, i)
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return sorted(files)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="patterns/ の SQL を図にして docs/ に書き出す"
    )
    parser.add_argument("--patterns", type=Path, default=PATTERNS)
    parser.add_argument("--out", type=Path, default=DOCS)
    args = parser.parse_args()
    for path in build(args.patterns, args.out):
        print(path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path)


if __name__ == "__main__":
    main()
