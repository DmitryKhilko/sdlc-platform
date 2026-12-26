"""Испытания CLI в изолированном дереве без подключения к Ollama."""

import hashlib
import json
import shutil
import subprocess
from itertools import count
from types import SimpleNamespace
from uuid import UUID

import pytest
import yaml

from benchmarks.pbiqg import run_benchmark as b
from sdlc_platform.llm import LLMError, LLMResponse

MODELS = ["qwen3.5:4b", "qwen3.5:9b", "gemma4:12b"]
CASES = [f"cb-{n:02}" for n in range(1, 11)]
ONE = ["--model", MODELS[0]]
SINGLE = ONE + ["--case", "cb-01"]


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """Оставляет реальными Gate, фабрику и допуск, заменяет только внешние операции и часы."""
    for path in (b.CONFIG, *b.COMMON, b.SELECTION, b.BASE / "expected-results.md", *map(b.brief, CASES)):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(b.ROOT / path, tmp_path / path)
    monkeypatch.setattr(b, "ROOT", tmp_path)
    monkeypatch.setattr(b, "monotonic", count(step=2).__next__)
    state = SimpleNamespace(root=tmp_path, config=tmp_path / b.CONFIG, results=tmp_path / b.BASE / "results",
                            calls=[], checks=0, change_at=None, ps=0, busy=None, missing=None, wrong=None, failures={})

    def api(self, path, body=None, deadline=None):
        """Воспроизводит фактический протокол проверки установленного профиля."""
        p = self.profile
        record = next(v for v in p.verified_profiles if v.matches(p))
        if path == "ps":
            state.ps += 1
            if state.ps == state.missing:
                raise LLMError("LLM_UNAVAILABLE", "SECRET")
            return dict(models=[dict(name="busy")] if state.ps == state.busy else [])
        if path == "tags":
            state.checks += 1
            if state.checks == state.change_at:
                state.wrong = state.change
                if state.change == "api":
                    raise LLMError("LLM_UNAVAILABLE", "SECRET")
            sha = "0" * 64 if state.wrong == "digest" else record.digest
            return dict(models=[dict(name=p.model, digest=sha)])
        if path == "version":
            return dict(version="1" if state.wrong == "version" else "0.40.23")
        assert path == "show"
        return dict(capabilities=["completion"], details=dict(runner="other" if state.wrong == "runner" else "llamacpp"),
                    model_info={"general.architecture": "test", "test.context_length": 32768})

    def generate(self, request):
        """Возвращает валидный ответ или отказ в заданной позиции."""
        state.calls.append((self.profile.model, request))
        if failure := state.failures.get(len(state.calls)):
            raise failure
        findings = []
        if request.user_content in special:
            findings.append(dict(criterion=special[request.user_content], message="SECRET", impact="Риск",
                                 evidence=[dict(source_path=b.gate.BRIEF, location="Бриф", kind="TEXT",
                                                content=request.user_content.splitlines()[1])]))
        return LLMResponse("ollama", self.profile.model, json.dumps(dict(findings=findings)), 1, 1, 1)

    special = {(tmp_path / b.brief(case)).read_text(): criterion
               for case, criterion in [("cb-07", "AMBIGUITY"), ("cb-10", "PRODUCT_UNCLEAR")]}
    monkeypatch.setattr(b.OllamaClient, "_api", api)
    monkeypatch.setattr(b.OllamaClient, "generate", generate)
    return state


def journal(lab):
    """Читает единственный журнал серии с диска."""
    path, = lab.results.glob("*/run.json")
    return json.loads(path.read_bytes())


def test_cli(lab, capsys):
    """B01. Справка и неверные параметры не открывают серию."""
    for args, code in [(["--help"], 0), (["--unknown"], 2)]:
        with pytest.raises(SystemExit) as caught:
            b.main(args)
        assert caught.value.code == code
    assert "--model" in capsys.readouterr().out
    for args in [["--case", "cb-01"], ["--model", "x"], ONE + ["--case", "cb-99"]]:
        assert b.main(args)
    assert not lab.results.exists() and not lab.ps


@pytest.mark.parametrize("bad", ["[", "client: ollama\nclient: ollama", {"extra": 0}, {"client": False},
                                {"models": []}, {"cases": []}, {"cases": CASES * 2}, {"models": MODELS * 2},
                                {"cases": [False]}, {"models": "test"}, {"cases": ["../cb-01"]},
                                {"models": ["../x"]}, {"models": ["a:b", "a-b"]}, {"models": ["unknown"]},
                                {"cases": ["cb-99"]}])
def test_config(lab, bad):
    """B02, B13. Ошибки данных и коллизии исключают запуск."""
    lab.config.write_text(bad if isinstance(bad, str) else yaml.safe_dump(yaml.safe_load(lab.config.read_text()) | bad))
    assert b.main([]) and not lab.calls and not lab.ps


@pytest.mark.parametrize("wrong", ["digest", "runner", "version"])
def test_admission(lab, wrong):
    """B03. Одного зарегистрированного свидетельства недостаточно."""
    lab.wrong = wrong
    assert b.main([]) and not lab.calls
    run = journal(lab)
    assert run["models"][MODELS[0]]["admitted"] is False
    assert run["status"] == "STOPPED" and all(p["status"] == "NOT_STARTED" for p in run["pairs"])


# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("args,models,cases", [([], MODELS, CASES), (ONE, MODELS[:1], CASES),
                                              (SINGLE, MODELS[:1], CASES[:1])])
def test_gate(lab, capsys, args, models, cases):
    """B01, B03–06, B11, B14. Полный путь от CLI до архива и сводки."""
    assert b.main(args) == 0
    assert lab.checks == len(models) * (1 + 2 * len(cases))
    run = journal(lab)
    root = lab.results / run["run_id"]
    summary = (root / "summary.md").read_text()
    output = capsys.readouterr().out
    assert run["status"] == "COMPLETED" and UUID(run["summary_id"]).version == 7
    assert run["summary_id"] in summary and "Оценка качества не проводилась" in summary
    assert run["platform"]["commit"] is None and run["inputs"]["unchanged"]
    assert "SECRET" not in output and "title:" not in output and "STR/SEM/Gate" in output
    assert [(p["model"], p["case"]) for p in run["pairs"]] == [(m, c) for m in models for c in cases]
    assert [(m, req.user_content) for m, req in lab.calls] == [
        (m, (lab.root / b.brief(c)).read_text()) for m in models for c in cases if c != "cb-06"]
    for path, sha in run["inputs"]["sha256"].items():
        assert sha == hashlib.sha256((lab.root / path).read_bytes()).hexdigest()
    for p in run["pairs"]:
        m, c = p["model"], p["case"]
        info = run["models"][m]
        assert info["runner"] == "llamacpp" and info["ollama_version"] == "0.40.23"
        assert info["evidence"].startswith("OLLAMA-") and info["admitted"] and len(info["digest"]) == 64
        assert info["settings"]["context_window"] == (16384 if m == MODELS[0] else 8192)
        assert p["elapsed_seconds"] == 2 and p["unloaded"] and p["started_at"] in output
        assert m in output and c in output and p["report_path"] in summary
        obj = json.loads((root / p["report_path"]).read_bytes())
        assert obj["schema_version"] == "3.0" and p["status"] == "COMPLETED"
        expected = {"cb-06": "FAIL", "cb-07": "PASS WITH WARNINGS", "cb-10": "FAIL"}.get(c, "PASS")
        assert p["gate_status"] == obj["status"] == expected
        if c == "cb-06":
            assert obj["structural"]["status"] == "FAIL" and obj["semantic"]["status"] == "SKIPPED"
            assert [item["blocked_by"] for item in obj["structural"]["checks"][5:]] == [
                "PBIQG-STR-005", "PBIQG-STR-006"]
            assert all(obj["semantic"][k] is None for k in ("model", "client", "findings", "error"))
        else:
            assert obj["semantic"]["model"] == m and obj["semantic"]["error"] is None


def test_isolation(lab, monkeypatch):
    """B04, B10. Сверяет реальные временные копии и архивы двух независимых серий."""
    original = b.gate.run_product_brief_gate
    roots, reports = [], []

    def inspect(product, system):
        """Сохраняет байты Gate до удаления временных каталогов."""
        roots.append(product)
        for path in b.COMMON:
            assert (system / path).read_bytes() == (lab.root / path).read_bytes()
        assert yaml.safe_load((system / b.SELECTION).read_bytes()) == {
            "llm": {"active_client": "ollama", "active_model": MODELS[1]}}
        assert (product / b.gate.BRIEF).read_bytes() == (lab.root / b.brief("cb-01")).read_bytes()
        result = original(product, system)
        reports.append((product / b.REPORT_PATH).read_bytes())
        return result

    monkeypatch.setattr(b.gate, "run_product_brief_gate", inspect)
    args = ["--model", MODELS[1], "--case", "cb-01"]
    assert b.main(args) == 0
    assert lab.checks == 3
    first = next(lab.results.iterdir())
    before = {p: p.read_bytes() for p in first.rglob("*") if p.is_file()}
    assert b.main(args) == 0 and len(list(lab.results.iterdir())) == 2
    assert lab.checks == 6
    assert all(p.read_bytes() == data for p, data in before.items())
    assert sorted(reports) == sorted(p.read_bytes() for p in lab.results.rglob(b.REPORT_PATH.name))
    assert len(set(roots)) == 2 and all(not p.exists() for p in roots)


@pytest.mark.parametrize("code,warning,stop", [("INVALID_RESPONSE", False, False), ("CONTEXT_LIMIT", False, False),
                                              ("INVALID_RESPONSE", True, True), ("TIMEOUT", False, True),
                                              ("LLM_UNAVAILABLE", False, True), ("LLM_ERROR", False, True)])
def test_failure(lab, code, warning, stop):
    """B07–08. Отличает безопасный переход от обязательной остановки."""
    lab.failures[1] = LLMError(code, "SECRET", cleanup_error=LLMError("UNLOAD_ERROR", "x") if warning else None)
    assert b.main(ONE) == 1
    run = journal(lab)
    first, *rest = run["pairs"]
    assert first["status"] == "ERROR" and first["semantic_error"]["code"] == code
    assert (lab.results / run["run_id"] / first["report_path"]).is_file()
    assert run["status"] == ("STOPPED" if stop else "COMPLETED")
    assert all(p["status"] == ("NOT_STARTED" if stop else "COMPLETED") for p in rest)
    assert len(lab.calls) == (1 if stop else 9)


@pytest.mark.parametrize("attr,index", [("busy", 2), ("missing", 2), ("busy", 3), ("missing", 3)])
def test_ps(lab, attr, index):
    """B08. Проверяет ps непосредственно до и после Gate."""
    setattr(lab, attr, index)
    assert b.main(ONE) == 1
    first, *rest = journal(lab)["pairs"]
    assert first["status"] == "ERROR" and len(lab.calls) == index - 2
    assert all(p["status"] == "NOT_STARTED" for p in rest)


@pytest.mark.parametrize("mode", ["exception", "missing", "broken", "different", "contract", "link"])
def test_bad_report(lab, monkeypatch, mode):
    """B09, B13. Ошибка Gate или повреждение файла исключает архивирование."""
    original = b.gate.run_product_brief_gate

    def damage(product, system):
        """Моделирует отказ на границе сохранения отчёта."""
        if mode == "exception":
            raise RuntimeError("SECRET")
        result = original(product, system)
        path = product / b.REPORT_PATH
        path.unlink()
        if mode == "link":
            path.symlink_to(lab.config)
        if mode == "broken":
            path.write_bytes(b"{")
        if mode in ("different", "contract"):
            path.write_text(json.dumps(result | {"schema_version": "2.0"}))
            if mode == "contract":
                result["schema_version"] = "2.0"
        return result

    monkeypatch.setattr(b.gate, "run_product_brief_gate", damage)
    assert b.main(ONE) == 1 and journal(lab)["status"] == "STOPPED"
    assert not list(lab.results.rglob(b.REPORT_PATH.name))


def test_interrupt(lab):
    """B12. Прерывание второй генерации сохраняет первый результат."""
    lab.failures[2] = KeyboardInterrupt()
    assert b.main([]) == 130 and len(lab.calls) == 2
    run = journal(lab)
    assert [p["status"] for p in run["pairs"]] == ["COMPLETED", "ERROR"] + ["NOT_STARTED"] * 28
    assert (lab.results / run["run_id"] / run["pairs"][0]["report_path"]).exists()


def test_write_error(lab, monkeypatch):
    """B09. Отказ атомарной замены оставляет читаемым последний снимок."""
    replace = b.os.replace

    def fail(src, dst, **kwargs):
        """Блокирует замену журнала после второй генерации."""
        if b.Path(dst).name == "run.json" and len(lab.calls) == 2:
            raise OSError
        replace(src, dst, **kwargs)

    monkeypatch.setattr(b.os, "replace", fail)
    assert b.main(ONE) == 1
    assert [p["status"] for p in journal(lab)["pairs"][:2]] == ["COMPLETED", "RUNNING"]


@pytest.mark.parametrize("output", [True, False])
def test_link(lab, output):
    """B13. Не допускает даже ссылки внутри дерева."""
    if output:
        lab.results.symlink_to(lab.root / "configs")
    else:
        path = lab.root / b.brief("cb-01")
        path.unlink()
        path.symlink_to(lab.root / b.brief("cb-02"))
    assert b.main(SINGLE) and not lab.calls and not lab.ps
    assert len(list((lab.root / "configs").iterdir())) == 2


def test_ignore():
    """B14. Правило ограничено каталогом результатов PBIQG."""
    paths = ["benchmarks/pbiqg/results/a", "benchmarks/other/results/a", str(b.REPORT_PATH),
             "benchmarks/pbiqg/cases/cb-01/results/a"]
    assert subprocess.check_output(["git", "check-ignore", "--no-index", *paths], cwd=b.ROOT,
                                   text=True).splitlines() == paths[:1]


def test_changed_source(lab, monkeypatch):
    """B04, B11. Внешнее изменение после снимка исключает официальное сравнение."""
    generate = b.OllamaClient.generate

    def change(self, request):
        """Имитирует редактирование входа оператором."""
        lab.config.write_bytes(lab.config.read_bytes() + b"\n")
        return generate(self, request)

    monkeypatch.setattr(b.OllamaClient, "generate", change)
    assert b.main(SINGLE) == 1
    run = journal(lab)
    assert run["status"] == "STOPPED" and not run["clean_revision"] and not run["inputs"]["unchanged"]


def test_progress(lab, monkeypatch):
    """B11–12. Сверяет план на диске перед генерацией и постоянство идентификатора сводки."""
    generate = b.OllamaClient.generate
    snapshots = []

    def observe(self, request):
        """Считывает уже сохранённый журнал до ответа."""
        run = journal(lab)
        check_summary(lab, run)
        snapshots.append(run)
        return generate(self, request)

    monkeypatch.setattr(b.OllamaClient, "generate", observe)
    assert b.main(SINGLE) == 0
    before, = snapshots
    after = journal(lab)
    check_summary(lab, after)
    assert before["pairs"][0]["status"] == before["status"] == "RUNNING"
    assert before["summary_id"] == after["summary_id"]
    assert before["inputs"]["effective"][MODELS[0]][str(b.SELECTION)] == b.digest(b.selection(MODELS[0]))
    summary = (lab.results / after["run_id"] / "summary.md").read_text()
    assert "| 1 | 1 | 1 | 0 | 0 | 2.0 | 2 |" in summary


def check_summary(lab, run):
    """C02. Сверяет заголовок и UUIDv7 на каждом этапе записи."""
    summary = (lab.results / run["run_id"] / "summary.md").read_text()
    meta = yaml.safe_load(summary.split("---", 2)[1])
    assert meta["id"] == run["summary_id"] and UUID(meta["id"]).version == 7
    assert [line for line in summary.splitlines() if line.startswith("# ")] == ["# " + meta["title"]]


@pytest.mark.parametrize("change", ["digest", "version", "runner", "api"])
@pytest.mark.parametrize("check", [3, 4], ids=["after-first", "before-second"])
def test_identity(lab, change, check, monkeypatch):
    """C01. Даже другой разрешённый digest останавливает серию."""
    path = lab.root / b.LLM
    config = yaml.safe_load(path.read_text())
    records = config["clients"]["ollama"]["compatibility"]["verified_profiles"]
    records.append(records[0] | dict(digest="0" * 64, evidence="OTHER-EVIDENCE"))
    path.write_text(yaml.safe_dump(config))
    lab.change_at, lab.change = check, change
    reports = []
    gate = b.gate.run_product_brief_gate

    def capture(product, system):
        """Сохраняет исходные байты до передачи управления исполнителю."""
        result = gate(product, system)
        reports.append((product / b.REPORT_PATH).read_bytes())
        return result

    monkeypatch.setattr(b.gate, "run_product_brief_gate", capture)
    assert b.main(ONE) == 1
    run = journal(lab)
    assert run["status"] == "STOPPED" and "SECRET" not in json.dumps(run)
    assert len(reports) == len(lab.calls) == 1
    first = run["pairs"][0]
    assert (lab.results / run["run_id"] / first["report_path"]).read_bytes() == reports[0]
    assert first["unloaded"] is True
    report = json.loads(reports[0])
    assert (first["gate_status"], first["semantic_status"]) == (report["status"], report["semantic"]["status"])
    index = check - 3
    failed = run["pairs"][index]
    assert failed["status"] == "ERROR" and failed["message"] == run["reason"]
    assert all(p["status"] == "NOT_STARTED" for p in run["pairs"][index + 1:])
    if index:
        assert first["status"] == "COMPLETED" and failed["report_path"] is failed["elapsed_seconds"] is None
    original = run["models"][MODELS[0]]
    assert original["digest"] == records[0]["digest"] and original["ollama_version"] == "0.40.23"
    if change == "digest":
        assert failed["observed_identity"]["admitted"] is True
        assert failed["observed_identity"]["evidence"] == "OTHER-EVIDENCE"
        assert original["evidence"] == records[0]["evidence"]
