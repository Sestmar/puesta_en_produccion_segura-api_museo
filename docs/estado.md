# Estado del proyecto

> Generado automáticamente por [`scripts/estado.py`](../scripts/estado.py) en cada push a `main`, a partir del modelo [`docs/estado.toml`](estado.toml) y de los resultados del CI. No se edita a mano: para añadir una entrega, se añade al modelo.

**Actualizado:** 17 de diciembre de 2026 · **Rama:** `main`

**8 de 8 entregas completas** · nada pendiente

## 1. Entregas

```mermaid
flowchart LR
    E1["App distribuida<br/>FastAPI + React"]:::ok
    E2["Despliegue<br/>VPS + Dokploy"]:::ok
    E3["Presupuesto<br/>4 nubes"]:::ok
    E4["Pruebas funcionales<br/>y de estrés"]:::ok
    E5["CI de los tests"]:::ok
    E6["Análisis de<br/>dependencias"]:::ok
    E7["Informe de<br/>estado automático"]:::ok
    E8["Versión móvil<br/>Capacitor"]:::ok
    E1 --> E2
    E2 --> E3
    E3 --> E4
    E4 --> E5
    E5 --> E6
    E6 --> E7
    E7 --> E8
    E8 --> NEXT["Siguiente entrega"]:::todo
    classDef ok fill:#d1fadf,stroke:#039855,color:#054f31
    classDef warn fill:#fef0c7,stroke:#dc6803,color:#7a2e0e
    classDef todo fill:#f2f4f7,stroke:#98a2b3,color:#344054,stroke-dasharray:4 3
```

| # | Entrega | Estado | Evidencia | PR |
|---|---|---|---|---|
| 1 | Aplicación distribuida: backend y frontend separados, registro seguro, 3 roles y JWT con refresco | ✅ Completa | [README.md › Requisitos de la práctica](../README.md#requisitos-de-la-práctica), [app/main.py](../app/main.py), [frontend/src/main.tsx](../frontend/src/main.tsx) | — |
| 2 | Despliegue en producción (VPS OVH, Dokploy, HTTPS) y copias de seguridad | ✅ Completa | [README.md › Despliegue en producción](../README.md#despliegue-en-producción), [docs/backup-runbook.md](backup-runbook.md), [Dockerfile](../Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile) | — |
| 3 | Presupuesto comparativo AWS / Azure / GCP / Render (USD y EUR) | ✅ Completa | [docs/presupuesto.md](presupuesto.md) | — |
| 4 | Pruebas funcionales (Selenium) y de estrés (Selenium + Locust), en local y en producción | ✅ Completa | [docs/pruebas/README.md](pruebas/README.md), [docs/pruebas/05-resultados.md](pruebas/05-resultados.md), [tests_e2e/functional](../tests_e2e/functional), [tests_e2e/stress](../tests_e2e/stress) | #15, #16 |
| 5 | Ejecución automática de los tests de backend, frontend y funcionales | ✅ Completa | [docs/ci/README.md](ci/README.md), [.github/workflows/ci.yml](../.github/workflows/ci.yml) | #17 |
| 6 | Análisis de dependencias (Python, npm), de las imágenes Docker con Grype y Trivy, SBOM CycloneDX y Dependabot | ✅ Completa | [docs/dependencias/README.md](dependencias/README.md), [docs/imagenes/README.md](imagenes/README.md), [docs/imagenes/sbom/api-image.cdx.json](imagenes/sbom/api-image.cdx.json), [docs/imagenes/sbom/frontend-image.cdx.json](imagenes/sbom/frontend-image.cdx.json), [.github/dependabot.yml](../.github/dependabot.yml) | #19, #29, #51 |
| 7 | Este informe: generado por el CI a partir de docs/estado.toml en cada push a main | ✅ Completa | [docs/estado.toml](estado.toml), [scripts/estado.py](../scripts/estado.py) | #30 |
| 8 | App Android híbrida (Capacitor) sobre el mismo frontend; APK firmado en el CI, Crashlytics y demo en un móvil real | ✅ Completa | [README.md › 2. Decisiones de seguridad](movil/README.md#2-decisiones-de-seguridad), [README.md › 4. Pruebas manuales](movil/README.md#4-pruebas-manuales), [README.md › 5. Vídeo y capturas](movil/README.md#5-vídeo-y-capturas), [docs/movil/demo-museo-movil.mp4](movil/demo-museo-movil.mp4), [frontend/capacitor.config.ts](../frontend/capacitor.config.ts), [frontend/android/app/build.gradle](../frontend/android/app/build.gradle), [app/routers/oauth.py](../app/routers/oauth.py) | #40, #41, #42, #43, #44, #45, #47, #48 |

## 2. Indicadores del último push

| Área | Indicador | Valor | ¿Cumple? |
|---|---|---|:---:|
| Backend | Tests y cobertura (≥ 90 %) | 315 tests, 0 fallidos, **94,5 %** de cobertura | ✅ |
| Backend | Lint y tipos (ruff + mypy) | sin errores | ✅ |
| Frontend | Lint y tipos (ESLint + tsc) | sin errores | ✅ |
| Funcionales | Selenium sobre el stack completo | 39 casos: 37 superados, 0 fallidos, 2 omitidos | ✅ |
| Dependencias | Vulnerabilidades conocidas (pip-audit + npm audit) | Python: **0** · npm producción: **0** · npm total: **1** (0 altas o críticas) | ✅ |
| Imágenes | Grype: altas o críticas con parche | **0** en la API y el frontend | ✅ |
| Secretos | gitleaks (todo el historial) | **0** secretos | ✅ |
| CI | Jobs en verde | 9 de 9 | ✅ |

## 3. Pipeline de CI

```mermaid
flowchart LR
    P["Push / PR"] --> CI{{"ci.yml"}}
    CI --> test["test<br/>pytest + cobertura"]:::ok
    CI --> quality["quality<br/>ruff + mypy"]:::ok
    CI --> migrations["migrations<br/>Alembic en PostgreSQL"]:::ok
    CI --> images["images<br/>smoke + Grype"]:::ok
    CI --> dependencies["dependencies<br/>pip/npm audit + SBOM"]:::ok
    CI --> security["security<br/>gitleaks"]:::ok
    CI --> frontend["frontend<br/>ESLint + tsc"]:::ok
    CI --> e2e["e2e<br/>Selenium"]:::ok
    CI --> android["android<br/>APK Capacitor"]:::ok
    BOT["Dependabot<br/>semanal"] -.->|PR| P
    CI --> R["report<br/>este informe"]
    classDef ok fill:#d1fadf,stroke:#039855,color:#054f31
    classDef fail fill:#fee4e2,stroke:#d92d20,color:#7a271a
    classDef unknown fill:#f2f4f7,stroke:#98a2b3,color:#344054
```

## 4. Mejoras opcionales

No las pide ningún enunciado. Su estado se marca a mano en el modelo.

| Tarea | Detalle | Estado |
|---|---|:---:|
| Proteger `main` exigiendo los checks del CI | Que nada llegue a `main` con el CI en rojo | Opcional |
| Tests unitarios del frontend (Vitest) | Hoy el frontend tiene análisis estático y E2E | Opcional |
| Análisis estático de seguridad del código (Bandit / CodeQL) | El análisis de dependencias no cubre el código propio | Opcional |
