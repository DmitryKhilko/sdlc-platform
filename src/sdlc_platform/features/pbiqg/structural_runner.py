"""Последовательный запуск структурных проверок бизнес-брифа."""

from pathlib import Path

from . import structural_checks as checks


def _validate_result(check_id: str, result: dict) -> None:
    """Проверяет паспортный формат до передачи результата зависимым проверкам."""
    materials = check_id == checks.STR_003
    fields = {"check_id", "status", "message", "unavailable" if materials else "path"}
    if not isinstance(result, dict) or set(result) != fields:
        raise ValueError("неверный состав полей результата")
    if result["check_id"] != check_id:
        raise ValueError("неверный идентификатор проверки")
    if result["status"] not in ("PASS", "FAIL"):
        raise ValueError("недопустимый статус проверки")
    if not isinstance(result["message"], str) or not result["message"].strip():
        raise ValueError("ожидалось непустое сообщение")
    if materials:
        links = result["unavailable"]
        if not isinstance(links, list) or not all(isinstance(link, str) for link in links):
            raise ValueError("поле unavailable должно содержать список ссылок")
        if links and result["status"] == "PASS":
            raise ValueError("при PASS список недоступных материалов должен быть пуст")
    elif result["path"] != checks.PRIMARY_DOCUMENT_PATH.as_posix():
        raise ValueError("неверный путь бизнес-брифа")


def run_structural_checks(project_root: Path) -> dict:
    """Выполняет доступные проверки и возвращает итог и восемь записей в порядке идентификаторов."""
    plan = (
        (checks.STR_001, None, checks.check_primary_document),
        (checks.STR_002, checks.STR_001, checks.check_primary_document_readable),
        (checks.STR_004, checks.STR_002, checks.check_primary_document_markdown_parse),
        (checks.STR_003, checks.STR_004, checks.check_supplementary_materials),
        (checks.STR_005, checks.STR_004, checks.check_primary_document_title),
        (checks.STR_006, checks.STR_004, checks.check_primary_document_sections),
        (checks.STR_007, checks.STR_006, checks.check_primary_document_section_statuses),
        (checks.STR_008, checks.STR_007, checks.check_primary_document_section_structure),
    )
    results = {}
    for check_id, dependency, check in plan:
        if dependency and results[dependency]["status"] != "PASS":
            results[check_id] = {
                "check_id": check_id,
                "status": "SKIPPED",
                "message": f"Проверка пропущена, поскольку {dependency} не пройдена.",
                "blocked_by": dependency,
            }
            continue

        try:
            result = check(project_root)
            _validate_result(check_id, result)
        except Exception as error:
            result = {
                "check_id": check_id,
                "status": "FAIL",
                "message": f"Техническая ошибка проверки {check_id}. {type(error).__name__}: {error}",
            }
            if check_id == checks.STR_003:
                result["unavailable"] = []
            else:
                result["path"] = checks.PRIMARY_DOCUMENT_PATH.as_posix()
        results[check_id] = result

    passed = all(result["status"] == "PASS" for result in results.values())
    return {
        "status": "PASS" if passed else "FAIL",
        "checks": [results[key] for key in sorted(results)],
    }
