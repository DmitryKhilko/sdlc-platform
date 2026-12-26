"""Последовательные локальные испытания полного PBIQG без оценки качества."""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic
from uuid import uuid7

import yaml

from sdlc_platform.features.pbiqg import gate_runner as gate
from sdlc_platform.features.pbiqg.report import REPORT_PATH
from sdlc_platform.features.pbiqg.semantic_response_validator import (
    parse_response_schema, validate_semantic_response,
)
from sdlc_platform.features.pbiqg.semantic_runner import CLEANUP_WARNING, _assessment
from sdlc_platform.llm import LLMError, create_client
from sdlc_platform.llm.config import _Loader, load_profile
from sdlc_platform.llm.ollama_client import OllamaClient, _object

ROOT = Path(__file__).absolute().parents[2]
BASE = Path("benchmarks/pbiqg")
CONFIG = BASE / "benchmark.yaml"
LLM = Path("configs/llm.yaml")
SELECTION = Path("configs/pbiqg.yaml")
SCHEMA = Path("prompts/pbiqg/semantic-response.schema.json")
COMMON = (LLM, Path("prompts/pbiqg/semantic-check.md"), SCHEMA)
FEATURE = "F-SDLC-PBIQG"


class Stop(Exception):
    """Безопасное для печати объяснение остановки."""


def now():
    """Возвращает время события в UTC."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def checked(path):
    """Отклоняет ссылки на любом уровне, включая оборванные."""
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise Stop("Символические ссылки запрещены.")
    return path


def read(path):
    """Читает только обычный файл."""
    if not checked(path).is_file():
        raise Stop(f"Нет обычного файла {path.name}.")
    return path.read_bytes()


def save(path, data):
    """Заменяет файл лишь после успешного закрытия временной копии."""
    checked(path).parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as tmp:
        tmp.write(data)
        tmp.close()
        os.replace(tmp.name, checked(path))


def digest(data):
    """Вычисляет SHA-256 без нормализации текста."""
    return hashlib.sha256(data).hexdigest()


def brief(case):
    """Строит путь по проверенному идентификатору."""
    return BASE / "cases" / case / gate.BRIEF


def selection(model):
    """Формирует только переключатели клиента и модели."""
    return yaml.safe_dump({"llm": {"active_client": "ollama", "active_model": model}}).encode()


def plan(raw, args):
    """Проверяет весь список до применения фильтров CLI."""
    try:
        cfg = yaml.load(raw.decode(), Loader=_Loader)
    except Exception:
        raise Stop("Ошибка YAML или повтор ключа в benchmark.yaml.") from None
    if not isinstance(cfg, dict) or cfg.keys() != {"client", "models", "cases"} or cfg["client"] != "ollama":
        raise Stop("Проверьте ключи benchmark.yaml и клиент ollama.")
    for key, pattern in (("models", r"[A-Za-z0-9][A-Za-z0-9._-]*(?::[A-Za-z0-9][A-Za-z0-9._-]*)?"),
                         ("cases", r"cb-[0-9]{2}")):
        values = cfg[key]
        if (not isinstance(values, list) or not values
                or any(not isinstance(v, str) or not re.fullmatch(pattern, v) for v in values)
                or len({v.replace(':', '-').casefold() for v in values}) != len(values)):
            raise Stop(f"Недопустимый список или совпадение имён в {key}.")
    if args.case is not None and args.model is None:
        raise Stop("--case требует --model для однозначного выбора пары.")
    for key, value in (("models", args.model), ("cases", args.case)):
        if value is not None and value not in cfg[key]:
            raise Stop(f"Выбор отсутствует в {key}.")
    return [args.model] if args.model else cfg["models"], [args.case] if args.case else cfg["cases"]


def environment():
    """Собирает измеримые параметры среды без сетевых идентификаторов."""
    commit = dirty = None
    try:
        def git(*args):
            """Читает состояние текущего дерева."""
            return subprocess.check_output(["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
        commit = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain", "--untracked-files=all"))
    except (OSError, subprocess.SubprocessError):
        pass
    memory = {}
    try:
        memory = {k: int(v) * 1024 for k, v in re.findall(
            r"^(MemTotal|MemAvailable):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M)}
    except OSError:
        pass
    return dict(commit=commit, dirty=dirty, python=platform.python_version(), os=platform.system(),
                os_release=platform.release(), architecture=platform.machine(), logical_cpus=os.cpu_count(),
                total_bytes=memory.get("MemTotal"), available_bytes=memory.get("MemAvailable"))


def prepare(files, models, run):
    """Загружает профили из снимка до первого обращения к службе."""
    clients = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        save(root / LLM, files[LLM])
        for model in models:
            data = selection(model)
            save(root / SELECTION, data)
            paths = root / LLM, root / SELECTION
            profile = load_profile(*paths)
            clients[model] = create_client(*paths)
            if not isinstance(clients[model], OllamaClient):
                raise Stop("Ожидался локальный клиент Ollama.")
            settings = asdict(profile)
            settings.pop("verified_profiles")
            settings.pop("base_url")
            settings.pop("model")
            run["inputs"]["effective"][model] = {str(SELECTION): digest(data)}
            run["models"][model] = dict(client="ollama", model=model, folder=model.replace(":", "-"),
                                        settings=settings, observed_settings=None, admitted=None,
                                        ollama_version=None, digest=None, runner=None, evidence=None)
    return clients


def admit(client, info, hashes=None):
    """Связывает фактические данные сервера с зарегистрированным свидетельством."""
    info["admitted"] = False
    version, sha, manifest = client._preflight()
    info.update(ollama_version=version, digest=sha, manifest_runner=manifest)
    runner = client._verify(version, sha, manifest)
    record = next(v for v in client.profile.verified_profiles if v.matches(client.profile)
                  and (v.ollama_version, v.digest, v.manifest_runner) == (version, sha, manifest))
    if hashes is not None:
        hashes["verified_profile"] = digest(json.dumps(asdict(record), sort_keys=True, allow_nan=False).encode())
    info.update(runner=runner, evidence=record.evidence, admitted=True)


def valid(data, result, pair, files):
    """Применяет проверки штатного Gate и сверяет оболочку 3.0 и выбор профиля."""
    obj = json.loads(data.decode(), object_pairs_hook=_object)
    datetime.fromisoformat(obj["created_at"])
    if (obj != result or obj.keys() != {"schema_version", "feature_id", "created_at", "brief_path",
                                        "status", "structural", "semantic"}
            or obj["schema_version"] != "3.0" or obj["feature_id"] != FEATURE
            or obj["brief_path"] != gate.BRIEF or not obj["created_at"].endswith("Z")
            or not gate._structural(obj["structural"])):
        return False
    sem = obj["semantic"]
    if obj["structural"]["status"] == "FAIL":
        return (obj["status"] == "FAIL" and gate._text(sem.get("message"))
                and sem == dict(check_id=gate.CHECK_ID, status="SKIPPED", message=sem["message"],
                                client=None, model=None, findings=None, error=None))
    model = pair["model"]
    if sem["findings"]:
        validate_semantic_response(
            json.dumps({"findings": sem["findings"]}, allow_nan=False),
            files[brief(pair["case"])].decode(), parse_response_schema(files[SCHEMA].decode()),
        )
        if _assessment(sem["findings"], "ollama", model)["status"] != sem["status"]:
            return False
    return (gate._semantic(sem) and sem["status"] == obj["status"]
            and sem["client"] in (None, "ollama") and sem["model"] in (None, model))


def pair_record(model, case):
    """Оставляет неизвестными показатели ещё не начатой пары."""
    return dict(model=model, case=case, status="NOT_STARTED", started_at=None, finished_at=None,
                elapsed_seconds=None, structural_status=None, semantic_status=None, gate_status=None,
                semantic_error=None, report_path=None, unloaded=None, message=None)


def confirm_identity(client, expected, pair, phase):
    """Сверяет новый допуск с исходным, не меняя журнал модели."""
    observed = {}
    try:
        admit(client, observed)
    except Exception as exc:
        if "digest" in observed:
            pair["observed_identity"] = observed
        if isinstance(exc, LLMError) and exc.code == "MODEL_BUSY":
            pair["unloaded"] = False
            raise Stop(f"{phase} в памяти обнаружена модель.") from None
        raise Stop(f"{phase} не удалось подтвердить идентичность модели. " + reason(exc)) from None
    if any(expected[key] != value for key, value in observed.items()):
        pair["observed_identity"] = observed
        raise Stop(f"{phase} изменилась идентичность модели или свидетельство допуска.")


def execute(pair, client, files, target, expected):
    """Вызывает Gate один раз и архивирует исходные байты до удаления корней."""
    confirm_identity(client, expected, pair, "До Gate")
    with TemporaryDirectory() as tmp:
        product, system = Path(tmp) / "product", Path(tmp) / "platform"
        copies = {system / path: files[path] for path in COMMON}
        copies[system / SELECTION] = selection(pair["model"])
        copies[product / gate.BRIEF] = files[brief(pair["case"])]
        for path, data in copies.items():
            save(path, data)
        start = monotonic()
        try:
            result = gate.run_product_brief_gate(product, system)
        except Exception:
            raise Stop("Ошибка выполнения Gate.") from None
        finally:
            pair["elapsed_seconds"] = monotonic() - start
        try:
            raw = read(product / REPORT_PATH)
            if not valid(raw, result, pair, files):
                raise ValueError
        except Exception:
            raise Stop("Нет согласованного отчёта Gate 3.0.") from None
        sem = result["semantic"]
        error = sem["error"]
        pair.update(structural_status=result["structural"]["status"], semantic_status=sem["status"],
                    gate_status=result["status"], semantic_error=error)
        relative = Path(pair["model"].replace(":", "-")) / pair["case"] / REPORT_PATH.name
        save(target / relative, raw)
        pair["report_path"] = relative.as_posix()
        if any(read(path) != data for path, data in copies.items()):
            raise Stop("Изменены временные входы.")
        pair["unloaded"] = not client._models("ps")
        if error and CLEANUP_WARNING.strip() in error["message"]:
            pair["unloaded"] = False
            raise Stop(error["code"] + ". Выгрузка или отмена не подтверждена. Проверьте службу.")
        if not pair["unloaded"]:
            raise Stop("После Gate в памяти остаётся модель.")
        confirm_identity(client, expected, pair, "После Gate")
        if error:
            pair.update(status="ERROR", message=error["code"])
            if error["code"] not in ("CONTEXT_LIMIT", "INVALID_RESPONSE"):
                raise Stop("Технический отказ " + error["code"])
        else:
            pair["status"] = "COMPLETED"


def summary(run):
    """Строит сводку из журнала, включая ещё не начатые пары."""
    env = run["platform"]
    title = "Испытания " + run["run_id"]
    lines = ["---", "id: " + run["summary_id"], "title: " + title, "type: benchmark-summary",
             "status: null", "summary: Технические результаты полного Gate.", "---", "",
             "# " + title, "", run["started_at"] + " · " + run["status"], "",
             run["reason"] or "", "",
             "Серия непригодна для сравнения моделей." if run["status"] == "STOPPED" else "",
             "Чистая ревизия подтверждена." if run["clean_revision"] else
             "Полная воспроизводимость официального запуска не подтверждена.", f"Git {env['commit']}, изменения {env['dirty']}.",
             f"Python {env['python']}, {env['os']} {env['architecture']}, CPU {env['logical_cpus']}.",
             "Оценка качества не проводилась. Профили и хеши в [журнале](run.json).", "",
             "| Модель | CB | Состояние | Ошибка | STR | SEM | Gate | Выгрузка | Секунды | JSON |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for p in run["pairs"]:
        link = f"[JSON]({p['report_path']})" if p["report_path"] else None
        values = [p[k] for k in ("model", "case", "status", "message", "structural_status",
                                  "semantic_status", "gate_status", "unloaded", "elapsed_seconds")]
        lines.append("| " + " | ".join("—" if x is None else str(x) for x in [*values, link]) + " |")
    lines.extend(["", "Время полного Gate в секундах по COMPLETED, включая SKIPPED. Знаменатель — N.",
                  "", "| Модель | План | Выполнено (N) | SEM без ошибок | SKIPPED | Ошибки | Среднее | Сумма |",
                  "|---|---|---|---|---|---|---|---|"])
    for model in run["inputs"]["models"]:
        pairs = [p for p in run["pairs"] if p["model"] == model]
        done = [p for p in pairs if p["status"] == "COMPLETED"]
        n = len(done)
        total = sum(p["elapsed_seconds"] for p in done)
        skipped = sum(p["semantic_status"] == "SKIPPED" for p in done)
        errors = sum(p["status"] == "ERROR" for p in pairs)
        lines.append(f"| {model} | {len(pairs)} | {n} | {n-skipped} | {skipped} | {errors} | "
                     f"{total/n if n else '—'} | {total} |")
    return "\n".join(lines) + "\n"


def checkpoint(target, run):
    """Сохраняет атомарные снимки, журнал служит источником сводки."""
    raw = json.dumps(run, ensure_ascii=False, indent=2, allow_nan=False).encode()
    save(target / "run.json", raw)
    save(target / "summary.md", summary(run).encode())


def reason(exc):
    """Не раскрывает произвольные тексты исключений."""
    if isinstance(exc, KeyboardInterrupt):
        return "Прервано оператором."
    if isinstance(exc, Stop):
        return str(exc)
    if isinstance(exc, LLMError):
        return "Ошибка профиля или службы Ollama: " + exc.code
    return "Ошибка чтения, записи или исполнения: " + type(exc).__name__


def verify_sources(files, run):
    """Отмечает изменение исходных байтов во время серии."""
    run["inputs"]["unchanged"] = all(
        digest(read(ROOT / path)) == run["inputs"]["sha256"][str(path)] for path in files
    )
    if not run["inputs"]["unchanged"]:
        raise Stop("Исходные файлы изменились.")


def campaign(args):
    """Фиксирует план и допуск всех моделей до первой генерации."""
    raw = read(ROOT / CONFIG)
    models, cases = plan(raw, args)
    files = {CONFIG: raw}
    for path in (*COMMON, SELECTION, BASE / "expected-results.md", *map(brief, cases)):
        files[path] = read(ROOT / path)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + str(uuid7())
    target = checked(ROOT / BASE / "results" / run_id)
    target.mkdir(parents=True)
    run = dict(run_id=run_id, summary_id=str(uuid7()), feature_id=FEATURE, started_at=now(),
               finished_at=None, status="RUNNING", reason=None, platform=environment(), models={},
               inputs=dict(models=models, cases=cases, effective={}, unchanged=None,
                           sha256={str(k): digest(v) for k, v in files.items()}),
               pairs=[pair_record(m, c) for m in models for c in cases])
    run["clean_revision"] = run["platform"]["dirty"] is False
    print(f"Запуск {run_id}", flush=True)
    code = 0
    try:
        clients = prepare(files, models, run)
        for model, client in clients.items():
            admit(client, run["models"][model], run["inputs"]["effective"][model])
        verify_sources(files, run)
        checkpoint(target, run)
        for i, pair in enumerate(run["pairs"], 1):
            label = f"{i}/{len(run['pairs'])} {pair['model']} {pair['case']}"
            pair.update(status="RUNNING", started_at=now())
            checkpoint(target, run)
            print(label, pair["started_at"], "начало", flush=True)
            try:
                execute(pair, clients[pair["model"]], files, target, run["models"][pair["model"]])
            except (Exception, KeyboardInterrupt) as exc:
                pair.update(status="ERROR", message=reason(exc))
                # При аварии Gate пустой ps сам по себе не подтверждает отмену.
                if pair["elapsed_seconds"] is not None and pair["report_path"] is None:
                    try:
                        if clients[pair["model"]]._models("ps"):
                            pair["unloaded"] = False
                    except Exception:
                        pass
                raise
            finally:
                pair["finished_at"] = now()
                print(label, pair["finished_at"], pair["elapsed_seconds"], "с STR/SEM/Gate",
                      pair["structural_status"], pair["semantic_status"], pair["gate_status"],
                      "выгрузка", pair["unloaded"], pair["message"] or "", flush=True)
            if pair["status"] == "ERROR":
                code = 1
                run["reason"] = "Есть технические отказы."
            checkpoint(target, run)
        run["status"] = "COMPLETED"
    except (Exception, KeyboardInterrupt) as exc:
        run.update(status="STOPPED", reason=reason(exc))
        code = 130 if isinstance(exc, KeyboardInterrupt) else 1
        for pair in run["pairs"]:
            if pair["status"] == "RUNNING":
                pair.update(status="ERROR", finished_at=now(), message=reason(exc))
    try:
        verify_sources(files, run)
    except (Exception, KeyboardInterrupt) as exc:
        run["inputs"]["unchanged"] = False
        run.update(status="STOPPED", reason=reason(exc))
        code = 130 if isinstance(exc, KeyboardInterrupt) else code or 1
    final = environment()
    run["clean_revision"] &= (final["dirty"] is False and final["commit"] == run["platform"]["commit"]
                              and run["inputs"]["unchanged"] is True)
    run["finished_at"] = now()
    try:
        checkpoint(target, run)
    except (Exception, KeyboardInterrupt) as exc:
        run.update(status="STOPPED", reason=reason(exc))
        save(target / "run.json", json.dumps(run, ensure_ascii=False, indent=2, allow_nan=False).encode())
        raise
    print(run["status"], run["reason"] or "", flush=True)
    return code


class Parser(argparse.ArgumentParser):
    """Скрывает произвольные аргументы из диагностики CLI."""

    def error(self, message):
        """Направляет оператора к согласованным режимам."""
        self.exit(2, "Ошибка аргументов. Проверьте --model и --case через --help.\n")


def main(argv=None):
    """Разбирает параметры до обращения к файлам или Ollama."""
    parser = Parser(description="Испытания полного Gate PBIQG", allow_abbrev=False)
    parser.add_argument("--model", help="Модель из benchmark.yaml")
    parser.add_argument("--case", help="Один пример, только с --model")
    args = parser.parse_args(argv)
    try:
        return campaign(args)
    except (Exception, KeyboardInterrupt) as exc:
        print(reason(exc), file=sys.stderr, flush=True)
        return 130 if isinstance(exc, KeyboardInterrupt) else 1


if __name__ == "__main__":
    sys.exit(main())
