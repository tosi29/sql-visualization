"""カタログ（docs/）の組み立てのテスト。"""

from pathlib import Path

import pytest

import catalog.build as build_module
from catalog.build import DOCS, PATTERNS, build, find_patterns, split_header
from sqlviz import RENDERERS, Renderer


def snapshot(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_split_header() -> None:
    header, body = split_header("-- 見出し\n-- 説明\nSELECT 1;\n")
    assert header == ["見出し", "説明"]
    assert body == "SELECT 1;"


def test_build_is_deterministic(tmp_path: Path) -> None:
    build(PATTERNS, tmp_path / "a")
    build(PATTERNS, tmp_path / "b")
    assert snapshot(tmp_path / "a") == snapshot(tmp_path / "b")


def test_every_pattern_has_a_page(tmp_path: Path) -> None:
    build(PATTERNS, tmp_path)
    pages = {p.stem for p in (tmp_path / "patterns").glob("*.html")}
    assert pages == {p.stem for p in find_patterns(PATTERNS)}
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    for name in pages:
        assert f'href="patterns/{name}.html"' in index


def test_unsupported_pattern_shows_reason(tmp_path: Path) -> None:
    src = tmp_path / "patterns"
    src.mkdir()
    (src / "01_join.sql").write_text(
        "-- JOIN の例\nSELECT * FROM a JOIN b ON a.id = b.id;\n", encoding="utf-8"
    )
    build(src, tmp_path / "out")
    page = (tmp_path / "out" / "patterns" / "01_join.html").read_text(encoding="utf-8")
    assert "図にできません" in page


def test_committed_docs_are_up_to_date(tmp_path: Path) -> None:
    # docs/ は生成物。patterns/ や描画を変えたら uv run python -m catalog.build で作り直す。
    build(PATTERNS, tmp_path)
    assert snapshot(DOCS) == snapshot(tmp_path), (
        "docs/ が古いままです。uv run python -m catalog.build を実行してください。"
    )


def test_renderers_are_shown_side_by_side(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 描き方を足すと、同じパターンのページに図が並ぶことを確かめる。
    extra = Renderer(
        key="dummy",
        name="見本の描き方",
        description="テスト用。",
        render=lambda query, title: "<svg>dummy</svg>",
        legend=lambda: [],
    )
    monkeypatch.setattr(build_module, "RENDERERS", (*RENDERERS, extra))
    build(PATTERNS, tmp_path)
    page = (tmp_path / "patterns" / "01_single.html").read_text(encoding="utf-8")
    assert page.count("<figure>") == len(RENDERERS) + 1
    assert "データフロー図" in page
    assert "見本の描き方" in page
    assert "<svg>dummy</svg>" in page
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'id="dummy"' in index


def test_pattern_page_shows_round_trip(tmp_path: Path) -> None:
    # 図から組み直した SQL と、元の SQL と結果が一致したかがページに載る。
    build(PATTERNS, tmp_path)
    for path in (tmp_path / "patterns").glob("*.html"):
        page = path.read_text(encoding="utf-8")
        assert "図から組み直した SQL" in page
        assert "✓ 元の SQL と同じ結果になりました" in page, path.name
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert index.count("往復検証 ✓ 一致") == len(find_patterns(PATTERNS))


def test_round_trip_is_skipped_without_schema(tmp_path: Path) -> None:
    src = tmp_path / "patterns"
    src.mkdir()
    (src / "01_x.sql").write_text(
        "-- 見出し\nSELECT id FROM t WHERE id = 1;\n", encoding="utf-8"
    )
    build(src, tmp_path / "out")
    page = (tmp_path / "out" / "patterns" / "01_x.html").read_text(encoding="utf-8")
    assert "図から組み直した SQL" not in page
