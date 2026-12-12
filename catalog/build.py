"""patterns/ の SQL を図にして、docs/ にカタログの HTML を書き出す。

    uv run python -m catalog.build

docs/ は GitHub Pages でそのまま公開する前提の生成物。手で編集せず、このスクリプトで作り直す。
同じ patterns/ からは、いつ実行しても同じファイルができる（時刻や乱数を入れない）。

パターンの SQL ファイルは、先頭の「-- 」で始まる行を見出しと説明として読む。
1 行目が見出し、残りが説明。それより後ろが SQL の本文として図の下に載る。

explorations/<名前>/page.html（描き方の候補を手で組んだ見本）は、docs/explorations/<名前>/ に
そのまま写し、トップページの「アイデアの見本」から辿れるようにする。

patterns/schema.sql があれば、それを流した DuckDB で往復検証（sqlviz.roundtrip）を回し、
図から組み直した SQL と、元の SQL と結果が一致したかをパターンのページに載せる。

描き方は sqlviz.renderers.RENDERERS の順に、パターンごとのページへ横に並べる。
同じ SQL を描き方どうしで見比べるためのカタログなので、描き方ごとにページを分けない。
"""

from __future__ import annotations

import argparse
import re
import shutil
from dataclasses import dataclass
from html import escape, unescape
from pathlib import Path

from sqlviz import (
    RENDERERS,
    Query,
    Renderer,
    UnsupportedSQLError,
    parse_sql,
    summarize,
)
from sqlviz.roundtrip import RoundTrip, RoundTripError, connect, round_trip

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = ROOT / "patterns"
DOCS = ROOT / "docs"
EXPLORATIONS = ROOT / "explorations"
STYLE = Path(__file__).resolve().parent / "style.css"

SITE_TITLE = "SQL の図カタログ"


@dataclass(frozen=True)
class Figure:
    renderer: Renderer
    svg: str | None
    error: str | None  # 図にできなかったときの理由


@dataclass(frozen=True)
class Pattern:
    slug: str  # 出力ファイル名に使う。patterns/ からの相対パスを - でつないだもの
    title: str
    notes: tuple[str, ...]
    sql: str  # 見出しのコメントを除いた本文
    summary: str | None
    figures: tuple[Figure, ...]  # RENDERERS と同じ順
    check: Check | None = None  # 往復検証。schema.sql が無いか、図にできないときは None


@dataclass(frozen=True)
class Check:
    """往復検証の結果。組み直せなかったときは result が None で、error に理由が入る。"""

    result: RoundTrip | None
    error: str | None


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
    except UnsupportedSQLError as exc:
        figures = tuple(Figure(r, None, str(exc)) for r in RENDERERS)
        return Pattern(slug, title, notes, body, None, figures)
    summary = summarize(query)
    return Pattern(
        slug,
        title,
        notes,
        body,
        summary,
        tuple(draw(r, query, summary) for r in RENDERERS),
        check(text, root / "schema.sql"),
    )


def check(sql: str, schema: Path) -> Check | None:
    if not schema.is_file():
        return None
    con = connect([schema.read_text(encoding="utf-8")])
    try:
        return Check(round_trip(sql, con), None)
    except (RoundTripError, UnsupportedSQLError) as exc:
        return Check(None, str(exc))
    finally:
        con.close()


def draw(renderer: Renderer, query: Query, summary: str) -> Figure:
    try:
        return Figure(renderer, renderer.draw(query, title=summary), None)
    except UnsupportedSQLError as exc:
        return Figure(renderer, None, str(exc))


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


def diagram(figure: Figure) -> str:
    if figure.svg is not None:
        return f'<div class="diagram">{figure.svg}</div>'
    return f'<p class="unsupported">図にできません: {escape(figure.error or "")}</p>'


def check_badge(check: Check | None) -> str:
    if check is None:
        return ""
    if check.result is not None and check.result.matches:
        return '<span class="check ok">往復検証 ✓ 一致</span>'
    return '<span class="check ng">往復検証 ✗ 不一致</span>'


def check_html(check: Check | None) -> str:
    """図から組み直した SQL と、元の SQL と結果が一致したかを見せる。"""
    if check is None:
        return ""
    if check.result is None:
        status = f'<p class="status ng">✗ 図から SQL を組み直せませんでした: {escape(check.error or "")}</p>'
        rebuilt = ""
    else:
        r = check.result
        if r.matches:
            status = f'<p class="status ok">✓ 元の SQL と同じ結果になりました（{len(r.rows)} 行）</p>'
        else:
            status = (
                f'<p class="status ng">✗ 元の SQL と結果が違います'
                f"（元 {len(r.rows)} 行 / 組み直し {len(r.rebuilt_rows)} 行）</p>"
            )
        rebuilt = f"<pre><code>{escape(r.rebuilt_sql)}</code></pre>"
    return f"""<section class="roundtrip">
<h2>図から組み直した SQL</h2>
<p>図に描かれたもの（表・関門の文・合流点の形・A と B の並び・結果の列）だけを読んで SQL を書き直し、サンプルデータで元の SQL と結果を比べています。一致すれば、図は SQL の意味を取りこぼしていません。</p>
{status}
{rebuilt}
</section>"""


def legend_html(renderer: Renderer) -> str:
    items = "\n".join(
        f"""<li><span class="icon">{svg}</span><span>{escape(text)}</span></li>"""
        for svg, text in renderer.legend()
    )
    return f"""<section class="legend" id="{renderer.key}">
<h3>{escape(renderer.name)}</h3>
<p>{escape(renderer.description)}</p>
<ul>
{items}
</ul>
</section>"""


def page_title(html: str) -> str:
    """HTML の <title> の中身を返す。無ければ空文字。"""
    m = re.search(r"<title>(.*?)</title>", html, re.S)
    return unescape(m.group(1).strip()) if m else ""


def index_html(patterns: list[Pattern], explorations: list[tuple[str, str]]) -> str:
    """explorations は (フォルダ名, ページの見出し) の並び。"""
    legends = "\n".join(legend_html(r) for r in RENDERERS)
    cards = "\n".join(
        f"""<li class="card"><a href="patterns/{p.slug}.html">
<span class="slug">{escape(p.slug)}</span>
<span class="title">{escape(p.title)}</span>
<span class="summary">{escape(p.summary or "図にできません")}</span>
{check_badge(p.check)}
{diagram(p.figures[0])}
</a></li>"""
        for p in patterns
    )
    body = f"""<h1>{escape(SITE_TITLE)}</h1>
<p class="lead">AI が書いた SQL の意味を、決まったルールで描いた図から読み取るための試作です。図はどれも、SQL を解析してプログラムで描いています。同じ SQL からは、いつも同じ図ができます。</p>
<section>
<h2>図の読み方</h2>
<p>描き方ごとの見本です。パターンのページでは、同じ SQL を描き方ごとに並べています。</p>
{legends}
</section>
<section>
<h2>パターン</h2>
<ol class="cards">
{cards}
</ol>
</section>"""
    if explorations:
        items = "\n".join(
            f'<li><a href="explorations/{escape(name)}/index.html">{escape(title or name)}</a></li>'
            for name, title in explorations
        )
        body += f"""
<section>
<h2>アイデアの見本</h2>
<p>描き方の候補を見比べるために、特定のクエリ向けに手で組んだページです。ここの図は SQL を解析して描いたものではありません。</p>
<ul>
{items}
</ul>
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
    figures = "\n".join(
        f"""<figure><figcaption><a href="../index.html#{f.renderer.key}">{escape(f.renderer.name)}</a></figcaption>{diagram(f)}</figure>"""
        for f in p.figures
    )
    summary = (
        f'<p class="summary"><span class="label">何を探しているか</span>{escape(p.summary)}</p>'
        if p.summary
        else ""
    )
    body = f"""<p class="crumb"><a href="../index.html">一覧</a> / {escape(p.slug)}</p>
<h1>{escape(p.title)}</h1>
{summary}
<div class="figures">
{figures}
</div>
{check_html(p.check)}
<section class="sql">
<h2>SQL</h2>
<pre><code>{escape(p.sql)}</code></pre>
{f'<ul class="notes">{notes}</ul>' if notes else ""}
</section>
<nav class="pager">{"".join(nav)}</nav>"""
    return page(f"{p.title} | {SITE_TITLE}", body, depth=1)


def find_explorations(root: Path) -> list[Path]:
    """explorations/ の各フォルダにある page.html を、フォルダ名の順に返す。"""
    return sorted(p for p in root.glob("*/page.html") if p.is_file())


def build(
    patterns_dir: Path = PATTERNS,
    out: Path = DOCS,
    explorations_dir: Path = EXPLORATIONS,
) -> list[Path]:
    """カタログを out に書き出し、書いたファイルを返す。out の中の古い生成物は消す。

    explorations/<名前>/page.html は、そのまま out/explorations/<名前>/index.html に写す。
    """
    patterns = [
        load_pattern(path, patterns_dir) for path in find_patterns(patterns_dir)
    ]
    for sub in ("patterns", "assets", "explorations"):
        if (out / sub).exists():
            shutil.rmtree(out / sub)
    explorations = {
        src.parent.name: src.read_text(encoding="utf-8")
        for src in find_explorations(explorations_dir)
    }
    files: dict[Path, str] = {
        out / "index.html": index_html(
            patterns, [(name, page_title(h)) for name, h in explorations.items()]
        ),
        out / "assets" / "style.css": STYLE.read_text(encoding="utf-8"),
        # GitHub Pages の Jekyll 処理を通さず、そのまま配信させる。
        out / ".nojekyll": "",
    }
    for i, p in enumerate(patterns):
        files[out / "patterns" / f"{p.slug}.html"] = pattern_html(patterns, i)
    for name, html in explorations.items():
        files[out / "explorations" / name / "index.html"] = html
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
