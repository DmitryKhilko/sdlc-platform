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
