"""Cek sederhana agar dokumentasi noob tidak rusak ketika repo bertambah."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_readme_has_architecture_flowchart_and_beginner_links():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "```mermaid" in readme
    assert "flowchart TD" in readme
    for doc in ("docs/ARCHITECTURE.md", "docs/BEGINNER_GUIDE.md", "docs/CODE_WALKTHROUGH.md"):
        assert doc in readme
        assert (ROOT / doc).is_file()


def test_relative_markdown_links_resolve():
    for doc in (ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))):
        content = doc.read_text(encoding="utf-8")
        # Abaikan URLs dan fragment-only links (#anchor) yang tidak memiliki path.
        for target in re.findall(r"\]\(([^)]+)\)", content):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            path = target.split("#", 1)[0]
            assert (doc.parent / path).exists(), f"Broken link in {doc}: {target}"


def test_ui_contains_simple_flow_without_network_dependency():
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert 'class="pipeline"' in html
    assert 'class="help-panel"' in html
    assert "Isolation Forest" in html
