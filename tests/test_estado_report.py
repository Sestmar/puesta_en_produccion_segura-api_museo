"""Tests del generador del informe de estado (scripts/estado.py)."""

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "estado", Path(__file__).resolve().parent.parent / "scripts" / "estado.py"
)
assert _SPEC and _SPEC.loader
estado = importlib.util.module_from_spec(_SPEC)
sys.modules["estado"] = estado  # dataclasses lo busca en sys.modules
_SPEC.loader.exec_module(estado)

MODEL = """
titulo = "Estado de prueba"

[[entrega]]
nombre = "Uno"
detalle = "Entrega documentada"
evidencia = ["docs/uno.md#Resultados"]
jobs = ["test"]

[[entrega]]
nombre = "Dos"
detalle = "Entrega sin documento"
evidencia = ["docs/dos.md"]
jobs = []

[[mejora]]
tarea = "Algo opcional"
detalle = "Detalle"
estado = "opcional"
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "uno.md").write_text("# Uno\n\n## Resultados\n\nTodo bien.\n", encoding="utf-8")
    (tmp_path / "docs" / "estado.toml").write_text(MODEL, encoding="utf-8")
    return tmp_path


def _needs(tmp_path: Path, **results: str) -> Path:
    path = tmp_path / "needs.json"
    path.write_text(json.dumps({job: {"result": r} for job, r in results.items()}), encoding="utf-8")
    return path


def test_check_evidence(repo: Path) -> None:
    assert estado.check_evidence(repo, "docs/uno.md") is None
    assert estado.check_evidence(repo, "docs/uno.md#Resultados") is None
    assert "falta la sección" in estado.check_evidence(repo, "docs/uno.md#Conclusiones")
    assert estado.check_evidence(repo, "docs/no.md") == "falta `docs/no.md`"
    (repo / "vacio.md").write_text("", encoding="utf-8")
    assert "está vacío" in estado.check_evidence(repo, "vacio.md")
    (repo / "carpeta").mkdir()
    assert "está vacío" in estado.check_evidence(repo, "carpeta")
    (repo / "carpeta" / "a.txt").write_text("x", encoding="utf-8")
    assert estado.check_evidence(repo, "carpeta") is None


def test_evaluate_reports_missing_evidence_and_failed_jobs(repo: Path) -> None:
    import tomllib

    model = tomllib.loads(MODEL)
    uno, dos = estado.evaluate(model, repo, {"test": {"result": "failure"}})
    assert uno.problemas == ["job `test`: failure"]
    assert dos.problemas == ["falta `docs/dos.md`"]

    uno, _ = estado.evaluate(model, repo, None)  # sin CI: solo evidencias
    assert uno.completa


def test_parse_reports(tmp_path: Path) -> None:
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuites><testsuite tests="10" failures="1" errors="0" skipped="2"/></testsuites>',
        encoding="utf-8",
    )
    assert estado.parse_junit(junit) == {"tests": 10, "failures": 1, "errors": 0, "skipped": 2}

    cov = tmp_path / "coverage.xml"
    cov.write_text(
        '<coverage lines-valid="80" lines-covered="76" branches-valid="20" branches-covered="18"/>',
        encoding="utf-8",
    )
    assert estado.parse_coverage(cov) == pytest.approx(94.0)
    assert estado.parse_junit(tmp_path / "no.xml") is None


def test_main_writes_report_and_skips_date_only_changes(repo: Path) -> None:
    out = repo / "docs" / "estado.md"
    args = ["--root", str(repo), "--model", str(repo / "docs" / "estado.toml"),
            "--out", str(out), "--needs", str(_needs(repo, test="success")), "--write"]

    assert estado.main([*args, "--today", "2026-12-09"]) == 0
    text = out.read_text(encoding="utf-8")
    assert "**1 de 2 entregas completas** · **1 por revisar**" in text
    assert "⚠️ Revisar: falta `docs/dos.md`" in text
    assert "9 de diciembre de 2026" in text
    assert "[uno.md › Resultados](uno.md#resultados)" in text

    estado.main([*args, "--today", "2026-12-10"])  # mismo contenido, otro día
    assert out.read_text(encoding="utf-8") == text


def test_render_without_ci_data(repo: Path) -> None:
    import tomllib

    model = tomllib.loads(MODEL)
    entregas = estado.evaluate(model, repo, None)
    metrics = estado.collect_metrics(None, None, 90.0)
    text = estado.render(model, entregas, metrics, None, dt.date(2026, 1, 5))
    assert estado.NO_CI in text
    assert "5 de enero de 2026" in text
    assert all(m.ok is None for m in metrics)
