"""docs/data-model.md's table reference is generated from the models and must match them."""

from pathlib import Path

from scripts.data_model_doc import reference

DOC = Path(__file__).resolve().parents[3] / "docs" / "data-model.md"


def test_data_model_doc_matches_the_models():
    text = DOC.read_text(encoding="utf-8")
    start, end = "<!-- generated: scripts/data_model_doc.py -->\n", "<!-- /generated -->"
    current = text[text.index(start) + len(start):text.index(end)]
    assert current == reference(), (
        "docs/data-model.md is out of date: run `uv run python -m scripts.data_model_doc` and "
        "paste the output between the generated markers")
