# Estado del proyecto

**Actualizado:** 9 de diciembre de 2026 · **Rama:** `main` · **Leyenda:** ✅ hecho · 🟡 en curso u opcional · ⬜ pendiente

Vista rápida de qué está entregado, con qué evidencia y qué falta. Se actualiza con cada entrega.

## 1. Entregas

```mermaid
flowchart LR
    A["App distribuida<br/>FastAPI + React"]:::ok --> B["Despliegue<br/>VPS + Dokploy"]:::ok
    B --> C["Presupuesto<br/>4 nubes"]:::ok
    C --> D["Pruebas funcionales<br/>y de estrés"]:::ok
    D --> E["CI de los tests"]:::ok
    E --> F["Análisis de<br/>dependencias"]:::ok
    F --> G["Siguiente entrega"]:::todo
    classDef ok fill:#d1fadf,stroke:#039855,color:#054f31
    classDef todo fill:#f2f4f7,stroke:#98a2b3,color:#344054,stroke-dasharray:4 3
```

| # | Entrega | Estado | Evidencia | PR |
|---|---|:---:|---|---|
| 1 | Aplicación distribuida (backend y frontend separados, registro seguro, 3 roles, JWT con refresco) | ✅ | [README](../README.md#requisitos-de-la-práctica) | — |
| 2 | Despliegue en producción (VPS OVH, Dokploy, HTTPS) y copias de seguridad | ✅ | [README](../README.md#despliegue-en-producción), [runbook](backup-runbook.md) | — |
| 3 | Presupuesto comparativo AWS / Azure / GCP / Render (USD y EUR) | ✅ | [presupuesto.md](presupuesto.md) | — |
| 4 | Pruebas funcionales (Selenium) y de estrés (Selenium + Locust), local y producción | ✅ | [docs/pruebas](pruebas/README.md) | #15, #16 |
| 5 | Ejecución automática de los tests (backend, frontend y E2E) | ✅ | [docs/ci](ci/README.md) | #17 |
| 6 | Análisis de dependencias (Python, npm, imágenes Docker, SBOM) | ✅ | [docs/dependencias](dependencias/README.md) | #19 |

## 2. Indicadores

| Área | Indicador | Valor | Objetivo |
|---|---|---|:---:|
| Backend | Tests (pytest) | 258 tests, **94 %** de cobertura de ramas | ≥ 90 % ✅ |
| Frontend | Lint + tipos | ESLint 0 errores, `tsc` sin errores | ✅ |
| Funcionales | Selenium en CI | 39 casos: 37 superados, 2 omitidos (HTTPS y `/metrics`, solo aplican en producción) | ✅ |
| Dependencias | `pip-audit` + `npm audit` | **0** vulnerabilidades (antes: 14 en el frontend, 1 crítica) | 0 ✅ |
| Imágenes | Grype (alta/crítica con parche) | **0** (antes: OpenSSL, glibc y `brotli-libs` crítica en el catálogo KEV) | 0 ✅ |
| Secretos | gitleaks (todo el historial) | 0 | 0 ✅ |
| CI | Jobs en cada push y PR | 8, en paralelo, ~3,5 min | Todo en verde ✅ |

## 3. Pipeline de CI

```mermaid
flowchart LR
    P["Push / PR"] --> CI{{"ci.yml"}}
    CI --> T["test<br/>pytest ≥ 90 %"]
    CI --> Q["quality<br/>ruff + mypy"]
    CI --> M["migrations<br/>PostgreSQL"]
    CI --> I["images<br/>smoke + Grype"]
    CI --> D["dependencies<br/>pip/npm audit + SBOM"]
    CI --> S["security<br/>gitleaks"]
    CI --> F["frontend<br/>ESLint + tsc"]
    CI --> E["e2e<br/>Selenium"]
    BOT["Dependabot<br/>semanal"] -.->|PR| P
```

## 4. Qué falta

| Prioridad | Tarea | Por qué | Estado |
|:---:|---|---|:---:|
| Alta | Revisar y fusionar los PR de Dependabot abiertos (#11–#14, #18) | Actualizaciones de pip pendientes; ahora pasan por el análisis nuevo | ⬜ |
| Alta | Comprobar que Dokploy redespliega las imágenes parcheadas | Producción tenía la vulnerabilidad crítica de nginx hasta este cambio | ⬜ |
| Media | Captura del run de `main` en verde en Actions | Evidencia visual para las entregas 5 y 6 | ⬜ |
| Baja | Proteger `main` exigiendo los checks del CI | Que nada llegue a `main` con el CI en rojo | 🟡 opcional |
| Baja | Tests unitarios del frontend (Vitest) | Hoy el frontend solo tiene análisis estático y E2E | 🟡 opcional |
| Baja | Análisis estático de seguridad del código (Bandit / CodeQL) | El análisis de dependencias no cubre el código propio | 🟡 opcional |
