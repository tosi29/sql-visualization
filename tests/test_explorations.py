"""explorations/（描き方の候補を手で組んだ見本）のテスト。"""

from pathlib import Path

from catalog.build import build
from explorations.ten_ideas import build_page


def test_ten_ideas_page_is_up_to_date() -> None:
    # page.html は build_page.py の生成物。template.html や data.json を変えたら作り直す。
    assert build_page.OUT.read_text(encoding="utf-8") == build_page.render(), (
        "page.html が古いままです。uv run python -m explorations.ten_ideas.build_page を実行してください。"
    )


def test_exploration_pages_are_copied_and_linked(tmp_path: Path) -> None:
    src = tmp_path / "explorations"
    (src / "idea").mkdir(parents=True)
    (src / "idea" / "page.html").write_text(
        "<title>見本 &amp; 試作</title><p>本文</p>", encoding="utf-8"
    )
    patterns = tmp_path / "patterns"
    patterns.mkdir()
    out = tmp_path / "out"
    build(patterns, out, src)
    copied = out / "explorations" / "idea" / "index.html"
    assert (
        copied.read_text(encoding="utf-8")
        == "<title>見本 &amp; 試作</title><p>本文</p>"
    )
    index = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="explorations/idea/index.html"' in index
    assert "見本 &amp; 試作" in index


def test_index_has_no_explorations_section_without_pages(tmp_path: Path) -> None:
    patterns = tmp_path / "patterns"
    patterns.mkdir()
    build(patterns, tmp_path / "out", tmp_path / "none")
    index = (tmp_path / "out" / "index.html").read_text(encoding="utf-8")
    assert "アイデアの見本" not in index
