from pathlib import Path

CHECK_ID = "PBIQG-STR-001"


def check_primary_document(project_root: Path) -> dict:
    """Check that the primary business brief exists."""

    brief_path = project_root / "docs" / "common" / "business-brief.md"

    if not brief_path.is_file():
        return {
            "check_id": CHECK_ID,
            "status": "FAIL",
            "message": "Primary business brief does not exist.",
            "path": "docs/common/business-brief.md",
        }

    return {
        "check_id": CHECK_ID,
        "status": "PASS",
        "message": "Primary business brief exists.",
        "path": "docs/common/business-brief.md",
    }


CHECK_ID = "PBIQG-STR-002"

def check_primary_document_readable(project_root: Path) -> dict:
    """Check that the primary business brief can be read as UTF-8."""

    brief_path = project_root / "docs" / "common" / "business-brief.md"

    try:
        brief_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return {
            "check_id": CHECK_ID,
            "status": "FAIL",
            "message": "Primary business brief is not valid UTF-8.",
            "path": "docs/common/business-brief.md",
        }
    except OSError as error:
        return {
            "check_id": CHECK_ID,
            "status": "FAIL",
            "message": f"Primary business brief cannot be read: {error}",
            "path": "docs/common/business-brief.md",
        }

    return {
        "check_id": CHECK_ID,
        "status": "PASS",
        "message": "Primary business brief is readable as UTF-8.",
        "path": "docs/common/business-brief.md",
    }
