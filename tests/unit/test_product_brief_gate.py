from sdlc_platform.product_brief_gate import check_primary_document


def test_primary_document_exists(tmp_path):
    brief = tmp_path / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_text("# Бизнес-бриф продукта", encoding="utf-8")

    result = check_primary_document(tmp_path)

    assert result["status"] == "PASS"


def test_primary_document_missing(tmp_path):
    result = check_primary_document(tmp_path)

    assert result["status"] == "FAIL"
