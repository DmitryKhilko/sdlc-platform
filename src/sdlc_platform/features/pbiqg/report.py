"""Формирование и атомарное сохранение структурного отчёта PBIQG в Linux."""

import json
import os
import stat
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .structural_checks import PRIMARY_DOCUMENT_PATH
from .structural_runner import run_structural_checks


REPORT_PATH = Path("artifacts/product-brief-input-gate/report-product-brief.json")


def _save_report(project_root: Path, report: dict) -> None:
    """Выполняет операции относительно открытых каталогов, исключая переходы по ссылкам."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        directory = os.open(project_root, flags)
        stack.callback(os.close, directory)
        for part in REPORT_PATH.parent.parts:
            try:
                os.mkdir(part, dir_fd=directory)
            except FileExistsError:
                pass
            directory = os.open(part, flags, dir_fd=directory)
            stack.callback(os.close, directory)

        try:
            target = os.stat(REPORT_PATH.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISREG(target.st_mode):
                raise OSError("Путь отчёта занят ссылкой или объектом, который не является обычным файлом")

        temporary = f".{REPORT_PATH.name}.{uuid4().hex}.tmp"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.write("\n")
            # Замена допустима только после успешной записи и закрытия потока.
            os.replace(temporary, REPORT_PATH.name, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            os.unlink(temporary, dir_fd=directory)
            raise


def run_structural_report(project_root: Path) -> dict:
    """Однократно запускает проверки и возвращает отчёт только после успешного сохранения."""
    structural = run_structural_checks(project_root)
    failed = structural["status"] == "FAIL"
    report = {
        "schema_version": "1.0",
        "feature_id": "F-SDLC-PBIQG",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "brief_path": PRIMARY_DOCUMENT_PATH.as_posix(),
        "status": "FAIL" if failed else None,
        "structural": structural,
        "semantic": {
            "status": "SKIPPED" if failed else None,
            "message": (
                "Содержательная проверка пропущена из-за ошибки структурного этапа"
                if failed else "Содержательная проверка ещё не выполнена"
            ),
        },
    }
    try:
        _save_report(project_root, report)
    except (OSError, ValueError, TypeError) as error:
        raise OSError(f"Не удалось сохранить отчёт {REPORT_PATH}: {error}") from error
    return report
