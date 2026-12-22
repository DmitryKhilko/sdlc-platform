from sdlc_platform.product_brief_gate import (
    check_primary_document,
    check_primary_document_readable,
)


def test_primary_document_exists(tmp_path):
    brief = tmp_path / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_text("# Бизнес-бриф продукта", encoding="utf-8")

    result = check_primary_document(tmp_path)

    assert result["status"] == "PASS"


def test_primary_document_missing(tmp_path):
    result = check_primary_document(tmp_path)

    assert result["status"] == "FAIL"


def test_primary_document_readable(tmp_path):
    brief = tmp_path / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_text("# Бизнес-бриф продукта", encoding="utf-8")

    result = check_primary_document_readable(tmp_path)

    assert result["status"] == "PASS"


def test_primary_document_invalid_encoding(tmp_path):
    brief = tmp_path / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_bytes(b"\xff\xfe\xfa")

    result = check_primary_document_readable(tmp_path)

    assert result["status"] == "FAIL"

