"""Последовательный запуск PBIQG и сохранение полного отчёта 3.0."""

import json
from datetime import UTC, datetime
from pathlib import Path

from . import report
from .semantic_runner import CHECK_ID, CLIENT_ERRORS, run_semantic_check
from .structural_checks import PRIMARY_DOCUMENT_PATH
from .structural_runner import run_structural_checks

BRIEF = PRIMARY_DOCUMENT_PATH.as_posix()
STRUCTURAL_IDS = tuple(f"PBIQG-STR-{i:03}" for i in range(1, 8))


def _text(value: object) -> bool:
    """Исключает пустые сообщения и имена."""
    return isinstance(value, str) and bool(value.strip())


# ---------------------------------------------------------------------------
# PBIQG-STR-001–007 — Контроль результата структурного этапа
# ---------------------------------------------------------------------------


def _structural(result: dict) -> bool:
    """Сверяет форму, порядок и общий статус без повторного расчёта зависимостей."""
    if result.keys() != {"status", "checks"}:
        return False
    checks = result["checks"]
    if not isinstance(checks, list) or len(checks) != len(STRUCTURAL_IDS):
        return False
    statuses = set()
    for index, item in enumerate(checks):
        if not isinstance(item, dict) or item.get("check_id") != STRUCTURAL_IDS[index]:
            return False
        if not _text(item.get("message")):
            return False
        status = item.get("status")
        if status == "SKIPPED":
            if item.get("blocked_by") not in STRUCTURAL_IDS[:index]:
                return False
        elif status not in ("PASS", "FAIL") or item.get("path") != BRIEF:
            return False
        if len(item) != 4:
            return False
        statuses.add(status)
    return (result["status"] == "PASS" and statuses == {"PASS"}) or (
        result["status"] == "FAIL" and "FAIL" in statuses
    )


# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------


def _semantic(result: dict) -> bool:
    """Различает оценку брифа и технический отказ, доверяя проверке свидетельств."""
    if result.keys() != {"check_id", "status", "message", "client", "model", "findings", "error"}:
        return False
    if result["check_id"] != CHECK_ID or not _text(result["message"]):
        return False
    names = result["client"], result["model"]
    status, findings, error = result["status"], result["findings"], result["error"]
    if error is not None:
        return (
            status == "FAIL" and findings is None
            and all(name is None or _text(name) for name in names)
            and isinstance(error, dict) and error.keys() == {"code", "message"}
            and error["code"] in (*CLIENT_ERRORS, "INPUT_ERROR", "LLM_ERROR")
            and _text(error["message"])
        )
    return (
        all(map(_text, names)) and isinstance(findings, list)
        and all(isinstance(item, dict) for item in findings)
        and (status in ("PASS WITH WARNINGS", "FAIL") if findings else status == "PASS")
    )


def _run_stage(stage, runner, validate, *roots) -> dict:
    """Отделяет сбой вызова от нарушения контракта и скрывает исходную диагностику."""
    try:
        result = runner(*roots)
    except Exception:
        raise RuntimeError(f"Неожиданная ошибка {stage} этапа.") from None
    try:
        if isinstance(result, dict) and validate(result):
            # Преобразование JSON не должно менять типы и значения результата.
            encoded = json.dumps(result, ensure_ascii=False, allow_nan=False).encode()
            if json.loads(encoded) == result:
                return result
    except (TypeError, ValueError, RecursionError, OverflowError):
        pass
    raise RuntimeError(f"Нарушен контракт {stage} этапа.")


def run_product_brief_gate(project_root: Path, platform_root: Path) -> dict:
    """Выполняет полный Gate и возвращает отчёт после успешного сохранения."""
    structural = _run_stage("структурного", run_structural_checks, _structural, project_root)
    if structural["status"] == "FAIL":
        status = "FAIL"
        semantic = {
            "check_id": CHECK_ID,
            "status": "SKIPPED",
            "message": "Содержательная проверка пропущена из-за ошибки структурного этапа.",
            "client": None, "model": None, "findings": None, "error": None,
        }
    else:
        semantic = _run_stage(
            "содержательного", run_semantic_check, _semantic, project_root, platform_root
        )
        status = semantic["status"]

    result = {
        "schema_version": "3.0",
        "feature_id": "F-SDLC-PBIQG",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "brief_path": BRIEF,
        "status": status,
        "structural": structural,
        "semantic": semantic,
    }
    try:
        report._save_report(project_root, result)
    except (OSError, ValueError, TypeError):
        raise OSError(f"Не удалось сохранить отчёт {report.REPORT_PATH}.") from None
    return result
