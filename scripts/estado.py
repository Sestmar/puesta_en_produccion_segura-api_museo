"""Genera el informe de estado del proyecto (docs/estado.md).

Fuentes:
- docs/estado.toml: el modelo (entregas, evidencias exigidas, jobs del CI y mejoras).
- El resultado de cada job del CI (JSON de ``needs`` de GitHub Actions).
- Los informes que suben los jobs: JUnit y cobertura de pytest, JUnit de Selenium y
  JSON de pip-audit y npm audit.

Uso en el CI (job ``report``)::

    python scripts/estado.py --needs needs.json --artifacts artifacts --write

Uso en local, sin datos del CI (solo comprueba las evidencias e imprime el resultado)::

    python scripts/estado.py
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Jobs del CI en el orden del pipeline, con la descripción que aparece en el diagrama.
JOBS: dict[str, str] = {
    "test": "pytest + cobertura",
    "quality": "ruff + mypy",
    "migrations": "Alembic en PostgreSQL",
    "images": "smoke + Grype",
    "dependencies": "pip/npm audit + SBOM",
    "security": "gitleaks",
    "frontend": "ESLint + tsc",
    "e2e": "Selenium",
    "android": "APK Capacitor",
}

MONTHS = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)

DATE_PREFIX = "**Actualizado:**"
NO_CI = "sin datos (se calcula en el CI)"

Needs = dict[str, dict[str, object]]


@dataclass
class Entrega:
    numero: int
    nombre: str
    detalle: str
    evidencia: list[str]
    jobs: list[str]
    prs: list[int]
    problemas: list[str] = field(default_factory=list)

    @property
    def completa(self) -> bool:
        return not self.problemas


@dataclass
class Metrica:
    area: str
    indicador: str
    valor: str
    ok: bool | None  # None: sin datos


# --- Comprobaciones -------------------------------------------------------------------


def github_slug(heading: str) -> str:
    """Ancla que GitHub genera para un encabezado Markdown."""
    slug = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return slug.replace(" ", "-")


def check_evidence(root: Path, item: str) -> str | None:
    """Devuelve el problema de una evidencia o None si se cumple."""
    path_str, _, heading = item.partition("#")
    path = root / path_str
    if not path.exists():
        return f"falta `{path_str}`"
    if path.is_dir():
        if not any(p.is_file() for p in path.rglob("*")):
            return f"`{path_str}` está vacío"
        return None
    if path.stat().st_size == 0:
        return f"`{path_str}` está vacío"
    if heading:
        text = path.read_text(encoding="utf-8")
        pattern = rf"^#{{1,6}}\s+{re.escape(heading)}\s*$"
        if not re.search(pattern, text, flags=re.MULTILINE):
            return f"falta la sección «{heading}» en `{path_str}`"
    return None


def job_result(needs: Needs | None, job: str) -> str | None:
    if needs is None:
        return None
    result = needs.get(job, {}).get("result")
    return str(result) if result is not None else "inexistente"


def evaluate(model: dict, root: Path, needs: Needs | None) -> list[Entrega]:
    entregas = []
    for i, raw in enumerate(model.get("entrega", []), start=1):
        e = Entrega(
            numero=i,
            nombre=raw["nombre"],
            detalle=raw["detalle"],
            evidencia=list(raw.get("evidencia", [])),
            jobs=list(raw.get("jobs", [])),
            prs=list(raw.get("prs", [])),
        )
        for item in e.evidencia:
            problem = check_evidence(root, item)
            if problem:
                e.problemas.append(problem)
        for job in e.jobs:
            result = job_result(needs, job)
            if result is not None and result != "success":
                e.problemas.append(f"job `{job}`: {result}")
        entregas.append(e)
    return entregas


# --- Métricas a partir de los informes del CI -----------------------------------------


def parse_junit(path: Path) -> dict[str, int] | None:
    if not path.is_file():
        return None
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.get(key, 0))
    return totals


def parse_coverage(path: Path) -> float | None:
    """Cobertura total como la calcula coverage.py con ``branch = true``."""
    if not path.is_file():
        return None
    root = ET.parse(path).getroot()
    covered = int(root.get("lines-covered", 0)) + int(root.get("branches-covered", 0))
    valid = int(root.get("lines-valid", 0)) + int(root.get("branches-valid", 0))
    return 100.0 * covered / valid if valid else None


def load_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def pip_vulns(audit_dir: Path) -> int | None:
    files = sorted(audit_dir.glob("pip-*.json"))
    if not files:
        return None
    total = 0
    for f in files:
        data = load_json(f)
        if data is None:
            return None
        total += sum(len(d.get("vulns", [])) for d in data.get("dependencies", []))
    return total


def npm_vulns(path: Path) -> dict[str, int] | None:
    data = load_json(path)
    if data is None:
        return None
    counts = data.get("metadata", {}).get("vulnerabilities")
    return counts if isinstance(counts, dict) else None


def job_metric(needs: Needs | None, job: str, area: str, indicador: str, ok_text: str) -> Metrica:
    result = job_result(needs, job)
    if result is None:
        return Metrica(area, indicador, NO_CI, None)
    if result == "success":
        return Metrica(area, indicador, ok_text, True)
    return Metrica(area, indicador, f"job `{job}`: {result}", False)


def collect_metrics(artifacts: Path | None, needs: Needs | None, min_coverage: float) -> list[Metrica]:
    metrics: list[Metrica] = []
    art = artifacts or Path("__sin_artefactos__")

    junit = parse_junit(art / "test-report" / "junit.xml")
    coverage = parse_coverage(art / "test-report" / "coverage.xml")
    if junit is None or coverage is None:
        metrics.append(Metrica("Backend", f"Tests y cobertura (≥ {min_coverage:.0f} %)", NO_CI, None))
    else:
        failed = junit["failures"] + junit["errors"]
        pct = f"{coverage:.1f}".replace(".", ",")
        value = f"{junit['tests']} tests, {failed} fallidos, **{pct} %** de cobertura"
        metrics.append(Metrica("Backend", f"Tests y cobertura (≥ {min_coverage:.0f} %)", value,
                               failed == 0 and coverage >= min_coverage))

    metrics.append(job_metric(needs, "quality", "Backend", "Lint y tipos (ruff + mypy)",
                              "sin errores"))
    metrics.append(job_metric(needs, "frontend", "Frontend", "Lint y tipos (ESLint + tsc)",
                              "sin errores"))

    e2e = parse_junit(art / "e2e-results" / "funcionales-ci.xml")
    if e2e is None:
        metrics.append(Metrica("Funcionales", "Selenium sobre el stack completo", NO_CI, None))
    else:
        failed = e2e["failures"] + e2e["errors"]
        passed = e2e["tests"] - failed - e2e["skipped"]
        value = (f"{e2e['tests']} casos: {passed} superados, {failed} fallidos, "
                 f"{e2e['skipped']} omitidos")
        metrics.append(Metrica("Funcionales", "Selenium sobre el stack completo", value, failed == 0))

    pip = pip_vulns(art / "audit")
    npm_prod = npm_vulns(art / "audit" / "npm-prod.json")
    npm_all = npm_vulns(art / "audit" / "npm-all.json")
    if pip is None or npm_prod is None or npm_all is None:
        metrics.append(Metrica("Dependencias", "Vulnerabilidades conocidas (pip-audit + npm audit)",
                               NO_CI, None))
    else:
        severe = npm_all.get("high", 0) + npm_all.get("critical", 0)
        value = (f"Python: **{pip}** · npm producción: **{npm_prod.get('total', 0)}** · "
                 f"npm total: **{npm_all.get('total', 0)}** ({severe} altas o críticas)")
        ok = pip == 0 and npm_prod.get("total", 0) == 0 and severe == 0
        metrics.append(Metrica("Dependencias", "Vulnerabilidades conocidas (pip-audit + npm audit)",
                               value, ok))

    metrics.append(job_metric(needs, "images", "Imágenes", "Grype: altas o críticas con parche",
                              "**0** en la API y el frontend"))
    metrics.append(job_metric(needs, "security", "Secretos", "gitleaks (todo el historial)",
                              "**0** secretos"))

    if needs is None:
        metrics.append(Metrica("CI", "Jobs en verde", NO_CI, None))
    else:
        green = sum(1 for job in needs.values() if job.get("result") == "success")
        metrics.append(Metrica("CI", "Jobs en verde", f"{green} de {len(needs)}", green == len(needs)))
    return metrics


# --- Generación del Markdown ----------------------------------------------------------


def fecha_es(day: dt.date) -> str:
    return f"{day.day} de {MONTHS[day.month - 1]} de {day.year}"


def evidence_link(item: str) -> str:
    path_str, _, heading = item.partition("#")
    target = Path(os.path.relpath(ROOT / path_str, ROOT / "docs")).as_posix()
    label = f"{Path(path_str).name} › {heading}" if heading else Path(path_str).as_posix()
    anchor = f"#{github_slug(heading)}" if heading else ""
    return f"[{label}]({target}{anchor})"


def estado_entrega(e: Entrega, has_ci: bool) -> str:
    if e.completa:
        return "✅ Completa" if has_ci or not e.jobs else "✅ Evidencia presente (CI sin datos)"
    return "⚠️ Revisar: " + "; ".join(e.problemas)


def mark(ok: bool | None) -> str:
    return {True: "✅", False: "❌", None: "—"}[ok]


def render(model: dict, entregas: list[Entrega], metrics: list[Metrica],
           needs: Needs | None, today: dt.date) -> str:
    has_ci = needs is not None
    done = sum(e.completa for e in entregas)
    pending = len(entregas) - done
    out: list[str] = [
        f"# {model.get('titulo', 'Estado del proyecto')}",
        "",
        "> Generado automáticamente por [`scripts/estado.py`](../scripts/estado.py) en cada push a "
        "`main`, a partir del modelo [`docs/estado.toml`](estado.toml) y de los resultados del CI. "
        "No se edita a mano: para añadir una entrega, se añade al modelo.",
        "",
        f"{DATE_PREFIX} {fecha_es(today)} · **Rama:** `main`",
        "",
        f"**{done} de {len(entregas)} entregas completas**"
        + (f" · **{pending} por revisar**" if pending else " · nada pendiente"),
        "",
        "## 1. Entregas",
        "",
        "```mermaid",
        "flowchart LR",
    ]
    ids = [f"E{e.numero}" for e in entregas]
    for node, e in zip(ids, entregas, strict=True):
        label = e.nombre.replace("\n", "<br/>")
        out.append(f'    {node}["{label}"]:::{"ok" if e.completa else "warn"}')
    for a, b in zip(ids, ids[1:], strict=False):
        out.append(f"    {a} --> {b}")
    out += [
        f'    {ids[-1]} --> NEXT["Siguiente entrega"]:::todo' if ids else '    NEXT["Sin entregas"]:::todo',
        "    classDef ok fill:#d1fadf,stroke:#039855,color:#054f31",
        "    classDef warn fill:#fef0c7,stroke:#dc6803,color:#7a2e0e",
        "    classDef todo fill:#f2f4f7,stroke:#98a2b3,color:#344054,stroke-dasharray:4 3",
        "```",
        "",
        "| # | Entrega | Estado | Evidencia | PR |",
        "|---|---|---|---|---|",
    ]
    for e in entregas:
        evidencia = ", ".join(evidence_link(i) for i in e.evidencia) or "—"
        prs = ", ".join(f"#{n}" for n in e.prs) or "—"
        out.append(f"| {e.numero} | {e.detalle} | {estado_entrega(e, has_ci)} | {evidencia} | {prs} |")

    out += ["", "## 2. Indicadores del último push", "",
            "| Área | Indicador | Valor | ¿Cumple? |", "|---|---|---|:---:|"]
    for m in metrics:
        out.append(f"| {m.area} | {m.indicador} | {m.valor} | {mark(m.ok)} |")

    out += ["", "## 3. Pipeline de CI", "", "```mermaid", "flowchart LR",
            '    P["Push / PR"] --> CI{{"ci.yml"}}']
    for job, desc in JOBS.items():
        result = job_result(needs, job)
        cls = "unknown" if result is None else ("ok" if result == "success" else "fail")
        out.append(f'    CI --> {job}["{job}<br/>{desc}"]:::{cls}')
    out += [
        '    BOT["Dependabot<br/>semanal"] -.->|PR| P',
        '    CI --> R["report<br/>este informe"]',
        "    classDef ok fill:#d1fadf,stroke:#039855,color:#054f31",
        "    classDef fail fill:#fee4e2,stroke:#d92d20,color:#7a271a",
        "    classDef unknown fill:#f2f4f7,stroke:#98a2b3,color:#344054",
        "```",
        "",
        "## 4. Mejoras opcionales",
        "",
        "No las pide ningún enunciado. Su estado se marca a mano en el modelo.",
        "",
        "| Tarea | Detalle | Estado |",
        "|---|---|:---:|",
    ]
    for m in model.get("mejora", []):
        estado = "✅ Hecho" if m.get("estado") == "hecho" else "Opcional"
        out.append(f"| {m['tarea']} | {m['detalle']} | {estado} |")
    return "\n".join(out) + "\n"


def without_date(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.startswith(DATE_PREFIX))


# --- CLI -------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", type=Path, default=ROOT / "docs" / "estado.toml")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "estado.md")
    parser.add_argument("--root", type=Path, default=ROOT, help="raíz del repositorio")
    parser.add_argument("--needs", type=Path, help="JSON con toJSON(needs) del CI")
    parser.add_argument("--artifacts", type=Path, help="carpeta con los artefactos del CI")
    parser.add_argument("--min-coverage", type=float, default=90.0)
    parser.add_argument("--write", action="store_true", help="escribe el informe en --out")
    parser.add_argument("--summary", type=Path, help="añade el informe a este archivo")
    parser.add_argument("--today", type=dt.date.fromisoformat, default=dt.datetime.now(dt.UTC).date())
    args = parser.parse_args(argv)

    model = tomllib.loads(args.model.read_text(encoding="utf-8"))
    needs: Needs | None = json.loads(args.needs.read_text(encoding="utf-8")) if args.needs else None

    entregas = evaluate(model, args.root, needs)
    metrics = collect_metrics(args.artifacts, needs, args.min_coverage)
    report = render(model, entregas, metrics, needs, args.today)

    for e in entregas:
        status = "OK " if e.completa else "REVISAR"
        detail = "" if e.completa else " -> " + "; ".join(e.problemas)
        print(f"[{status}] {e.numero}. {e.nombre.replace(chr(10), ' ')}{detail}", file=sys.stderr)

    if args.summary:
        with args.summary.open("a", encoding="utf-8") as fh:
            fh.write(report)

    if args.write:
        current = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        if without_date(current) == without_date(report):
            print("Informe sin cambios.", file=sys.stderr)
        else:
            args.out.write_text(report, encoding="utf-8", newline="\n")
            print(f"Informe actualizado: {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
