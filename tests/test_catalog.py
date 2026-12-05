"""カタログ（docs/）の組み立てのテスト。"""

from pathlib import Path

from catalog.build import DOCS, PATTERNS, build, find_patterns, split_header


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
