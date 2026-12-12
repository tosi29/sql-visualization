"""diffs/ の書き直しの組（前と後の SQL）から、差分図のページを組み立てる。

diffs/ の各ファイルは、先頭の「-- 」で始まる行が見出しと説明、その後に書き直す前の SQL、
「-- 書き直し後」の行を挟んで書き直した後の SQL が続く。

ページには、差分図（後の図に変わったところを重ねたもの）と変わったところの一覧を大きく載せ、
その下に前と後のデータフロー図と SQL を並べる。
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

from sqlviz import UnsupportedSQLError, parse_sql
from sqlviz.diff import diff_queries
from sqlviz.renderers import dataflow, dataflow_diff

MARKER = "-- 書き直し後"


@dataclass(frozen=True)
class DiffCase:
    slug: str
    title: str
    notes: tuple[str, ...]
    before_sql: str
    after_sql: str
    changes: tuple[str, ...]
    diff_svg: str | None
    before_svg: str | None
    after_svg: str | None
    error: str | None


def find_diffs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(p for p in root.glob("[0-9][0-9]_*.sql") if p.is_file())


def split_case(text: str) -> tuple[list[str], str, str]:
    """（見出しと説明の行, 前の SQL, 後の SQL）に分ける。"""
    lines = text.splitlines()
    header: list[str] = []
    while lines and lines[0].startswith("--") and lines[0].strip() != MARKER:
        header.append(lines.pop(0).removeprefix("--").strip())
    body = "\n".join(lines)
    before, sep, after = body.partition(MARKER + "\n")
    if not sep:
        raise ValueError(f"「{MARKER}」の行がありません。")
    return header, before.strip(), after.strip()


def load_case(path: Path) -> DiffCase:
    header, before_sql, after_sql = split_case(path.read_text(encoding="utf-8"))
    slug = path.stem
    title = header[0] if header else slug
    notes = tuple(line for line in header[1:] if line)
    try:
        before, after = parse_sql(before_sql), parse_sql(after_sql)
        diff = diff_queries(before, after)
        return DiffCase(
            slug,
            title,
            notes,
            before_sql,
            after_sql,
            diff.changes,
            dataflow_diff.render_diff(diff, title=title),
            dataflow.render(before, title="書き直す前"),
            dataflow.render(after, title="書き直した後"),
            None,
        )
    except UnsupportedSQLError as exc:
        return DiffCase(
            slug, title, notes, before_sql, after_sql, (), None, None, None, str(exc)
        )


def _figure(svg: str | None, error: str | None) -> str:
    if svg is not None:
        return f'<div class="diagram">{svg}</div>'
    return f'<p class="unsupported">図にできません: {escape(error or "")}</p>'


def changes_html(case: DiffCase) -> str:
    if not case.changes:
        return '<p class="changes-none">図の上では違いはありません。</p>'
    items = "".join(f"<li>{escape(c)}</li>" for c in case.changes)
    return f'<ol class="changes">{items}</ol>'


def legend_html() -> str:
    items = "\n".join(
        f"""<li><span class="icon">{svg}</span><span>{escape(text)}</span></li>"""
        for svg, text in dataflow_diff.legend()
    )
    return f"""<section class="legend" id="diff">
<h3>差分図</h3>
<p>書き直した後のデータフロー図に、変わったところだけを色の枠で重ねる。</p>
<ul>
{items}
</ul>
</section>"""


def index_section(cases: list[DiffCase]) -> str:
    if not cases:
        return ""
    cards = "\n".join(
        f"""<li class="card"><a href="diffs/{c.slug}.html">
<span class="slug">{escape(c.slug)}</span>
<span class="title">{escape(c.title)}</span>
<span class="summary">{escape(" / ".join(c.changes) or c.error or "違いなし")}</span>
{_figure(c.diff_svg, c.error)}
</a></li>"""
        for c in cases
    )
    return f"""
<section>
<h2>書き直しの差分</h2>
<p>エージェントが SQL を書き直したときに、どこが変わったかだけを図に重ねて示します。差分も SQL から決まった手順で求めています。</p>
{legend_html()}
<ol class="cards">
{cards}
</ol>
</section>"""


def case_body(cases: list[DiffCase], i: int) -> str:
    c = cases[i]
    notes = "".join(f"<li>{escape(n)}</li>" for n in c.notes)
    nav = []
    if i > 0:
        prev = cases[i - 1]
        nav.append(
            f'<a class="prev" href="{prev.slug}.html">← {escape(prev.title)}</a>'
        )
    if i + 1 < len(cases):
        nxt = cases[i + 1]
        nav.append(f'<a class="next" href="{nxt.slug}.html">{escape(nxt.title)} →</a>')
    return f"""<p class="crumb"><a href="../index.html">一覧</a> / 書き直しの差分 / {escape(c.slug)}</p>
<h1>{escape(c.title)}</h1>
{f'<ul class="notes">{notes}</ul>' if notes else ""}
<section class="diff-main">
<h2>変わったところ</h2>
{changes_html(c)}
<figure><figcaption><a href="../index.html#diff">差分図</a></figcaption>{_figure(c.diff_svg, c.error)}</figure>
</section>
<div class="figures">
<figure><figcaption>書き直す前</figcaption>{_figure(c.before_svg, c.error)}<pre><code>{escape(c.before_sql)}</code></pre></figure>
<figure><figcaption>書き直した後</figcaption>{_figure(c.after_svg, c.error)}<pre><code>{escape(c.after_sql)}</code></pre></figure>
</div>
<nav class="pager">{"".join(nav)}</nav>"""
