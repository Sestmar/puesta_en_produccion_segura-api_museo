# Automatización de la ejecución de tests (CI)

Documentación de la entrega **«Automatizar ejecución de tests aplicación web»**: cómo se ejecutan
de forma automática, en cada cambio del código, los tests de backend, de frontend y los tests
funcionales extremo a extremo (E2E) de la aplicación del museo.

## Índice

1. [Qué pide la entrega y cómo se cubre](#1-qué-pide-la-entrega-y-cómo-se-cubre)
2. [Herramienta elegida: GitHub Actions](#2-herramienta-elegida-github-actions)
3. [Visión general del pipeline](#3-visión-general-del-pipeline)
4. [Tests de backend](#4-tests-de-backend)
5. [Tests de frontend](#5-tests-de-frontend)
6. [Tests funcionales (E2E) con Selenium](#6-tests-funcionales-e2e-con-selenium)
7. [Otros controles del pipeline](#7-otros-controles-del-pipeline)
8. [Resultados de la primera ejecución](#8-resultados-de-la-primera-ejecución)
9. [Cómo consultar los resultados](#9-cómo-consultar-los-resultados)
10. [Decisiones de diseño y problemas resueltos](#10-decisiones-de-diseño-y-problemas-resueltos)
11. [Limitaciones y mejoras posibles](#11-limitaciones-y-mejoras-posibles)

---

## 1. Qué pide la entrega y cómo se cubre

Enunciado:

> Usando GitHub Actions (o cualquier otra herramienta de automatización de CI/CD, por ejemplo
> Jenkins), automatizar la ejecución de los tests de backend, frontend (opcionales) y tests
> funcionales (o end2end).

| Requisito | Job del pipeline | Qué ejecuta | Estado |
|---|---|---|---|
| Tests de backend | `test` | 256 tests de pytest con umbral de cobertura de ramas del 90 % | ✅ |
| Tests de frontend (opcional) | `frontend` | ESLint (`npm run lint`) y comprobación de tipos de TypeScript (`npm run typecheck`) | ✅ |
| Tests funcionales / E2E | `e2e` | 39 casos con Selenium y Chrome sin interfaz contra la aplicación completa levantada con Docker | ✅ |

Todo está en un único fichero: [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml).

**Cuándo se ejecuta:**

- En **cada pull request**, contra cualquier rama.
- En **cada push a `main`**.

No hace falta lanzar nada a mano: abrir un PR o fusionarlo basta para que se ejecute todo.

---

## 2. Herramienta elegida: GitHub Actions

El enunciado permite usar GitHub Actions u otra herramienta como Jenkins. Se ha usado
**GitHub Actions** por estos motivos:

| Criterio | GitHub Actions | Jenkins |
|---|---|---|
| Infraestructura | Ninguna: los runners los pone GitHub | Hay que instalar, mantener y proteger un servidor Jenkins |
| Integración con el repositorio | Nativa: el resultado aparece en cada PR y commit | Necesita webhooks, credenciales y plugins |
| Superficie de ataque | No añade servicios expuestos | Añade un servicio web más (históricamente con bastantes CVE) |
| Coste | Gratis en repositorios públicos | Gratis, pero consume recursos del VPS |
| Estado previo del proyecto | Ya existía un CI con 5 jobs | Habría que rehacerlo desde cero |

Para un proyecto alojado en GitHub, montar Jenkins solo para ejecutar lo que Actions ya hace
añadiría un servidor que mantener y proteger sin aportar nada a esta entrega. Desde el punto de
vista de la puesta en producción segura, **cada servicio que no se despliega es un servicio que
no hay que proteger**.

---

## 3. Visión general del pipeline

Los jobs se ejecutan **en paralelo**, cada uno en una máquina virtual Ubuntu nueva y limpia
(`ubuntu-latest`). Si cualquiera falla, el pipeline sale en rojo.

```mermaid
flowchart LR
    T["Push a main<br/>o pull request"] --> CI{{"GitHub Actions<br/>ci.yml"}}
    CI --> test["test<br/>pytest + cobertura"]
    CI --> quality["quality<br/>ruff + mypy"]
    CI --> mig["migrations<br/>Alembic en PostgreSQL"]
    CI --> img["images<br/>build + smoke test + Grype"]
    CI --> dep["dependencies<br/>pip-audit + npm audit + SBOM"]
    CI --> sec["security<br/>gitleaks"]
    CI --> fe["frontend<br/>ESLint + tsc"]
    CI --> e2e["e2e<br/>Selenium sobre el stack completo"]
    CI -.->|al terminar| rep["report<br/>informe de estado"]
```

| Job | Tipo de prueba | Duración aproximada |
|---|---|---|
| `test` | Unitarias e integración del backend | ~50 s |
| `quality` | Análisis estático (lint y tipos) del backend | ~25 s |
| `migrations` | Migraciones de base de datos en ambos sentidos | ~40 s |
| `images` | Construcción, prueba de humo y escaneo de las imágenes Docker | ~2 min |
| `dependencies` | Dependencias vulnerables (Python y npm) y SBOM | ~1 min |
| `security` | Secretos filtrados | ~15 s |
| `frontend` | Análisis estático del frontend | ~1 min 20 s |
| `e2e` | Funcionales extremo a extremo | ~3 min 30 s |
| `report` | Genera [docs/estado.md](../estado.md) con el resultado de los demás (tras ellos) | ~20 s |

Al ir en paralelo, el pipeline completo tarda lo que tarda el job más lento: unos **3 minutos y
medio**.

---

## 4. Tests de backend

**Job:** `test`

```yaml
test:
  runs-on: ubuntu-latest
  steps:
    - uses: actions/checkout@v7
    - uses: actions/setup-python@v7
      with:
        python-version: "3.13"
        cache: pip
    - name: Install dependencies
      run: pip install -r requirements-dev.txt
    - name: Run tests (with coverage gate)
      run: pytest
```

- Ejecuta los **256 tests** de [`tests/`](../../tests/) con pytest y el `TestClient` de FastAPI,
  contra SQLite en memoria.
- Cubren autenticación, registro, OAuth con Google, roles, sesiones, revocación de tokens,
  bloqueo de cuenta, auditoría con cadena de hash, límite de tasa, cabeceras de seguridad, CRUD,
  etc.
- La configuración de pytest en `pyproject.toml` añade la medición de cobertura y **falla si la
  cobertura de ramas baja del 90 %** (`fail_under = 90`). Así, añadir código sin tests rompe el
  pipeline.

Además, el job `quality` aplica `ruff check .` (lint) y `mypy app` (tipos estáticos) al backend.

---

## 5. Tests de frontend

**Job:** `frontend` (nuevo en esta entrega)

```yaml
frontend:
  runs-on: ubuntu-latest
  defaults:
    run:
      working-directory: frontend
  steps:
    - uses: actions/checkout@v7
    - uses: actions/setup-node@v7
      with:
        node-version: "22"
        cache: npm
        cache-dependency-path: frontend/package-lock.json
    - name: Install dependencies
      run: npm ci
    - name: Lint
      run: npm run lint
    - name: Typecheck
      run: npm run typecheck
```

| Paso | Herramienta | Qué detecta |
|---|---|---|
| `npm ci` | npm | Instala exactamente las versiones de `package-lock.json`; falla si no coinciden con `package.json` |
| `npm run lint` | ESLint | Errores de JavaScript/React: hooks mal usados, variables no definidas, código inalcanzable… |
| `npm run typecheck` | TypeScript (`tsc --noEmit`) | Errores de tipos en todo el código del frontend |

- Se usa **Node 26**, la misma versión que la imagen Docker del frontend (`node:26-alpine`), para
  que el CI compruebe lo mismo que luego se despliega.
- La caché de npm se guarda según `package-lock.json`, así que las ejecuciones siguientes
  instalan más rápido.
- ESLint da hoy **4 avisos y ningún error**. Los avisos (`react-refresh/only-export-components`)
  solo afectan a la recarga en caliente durante el desarrollo, así que no hacen fallar el job.

El frontend no tiene tests unitarios propios (no hay Vitest ni Jest). Su comportamiento se
comprueba de verdad en el job `e2e`, que lo usa con un navegador real. Por eso este apartado,
que el enunciado marca como opcional, se cubre con análisis estático.

---

## 6. Tests funcionales (E2E) con Selenium

**Job:** `e2e` (nuevo en esta entrega)

Es la parte principal de la entrega. Antes, la suite de Selenium de [`tests_e2e/`](../../tests_e2e/)
solo se lanzaba a mano (ver [`docs/pruebas/`](../pruebas/README.md)). Ahora se ejecuta sola en
cada PR y en cada push a `main`.

### 6.1 Qué hace, paso a paso

```mermaid
sequenceDiagram
    autonumber
    participant R as Runner (Ubuntu)
    participant D as Docker Compose
    participant A as API (FastAPI)
    participant C as Chrome headless
    R->>R: Instalar Selenium y pytest
    R->>R: Generar SECRET_KEY y contraseña de Postgres aleatorias
    R->>D: up --build --wait (db, redis, api, frontend)
    D-->>R: Contenedores sanos
    R->>A: setup_local: crear admin, cliente y catálogo fijo
    R->>C: pytest tests_e2e/functional
    C->>A: 39 casos a través del frontend (nginx)
    R->>R: Subir resultados como artefacto
    R->>D: down -v (borrar todo)
```

| # | Paso | Detalle |
|---|---|---|
| 1 | Preparar Python 3.13 | Con caché de pip según `requirements-e2e.txt` |
| 2 | Instalar dependencias E2E | `pytest`, `selenium`, `locust`, `requests` (versiones fijadas) |
| 3 | Generar secretos desechables | `SECRET_KEY` (64 caracteres hexadecimales) y `POSTGRES_PASSWORD` con `openssl rand`, en un `.env` que solo existe en esa máquina y durante ese job |
| 4 | Levantar el stack | `docker compose -p museo-e2e -f docker-compose.yml -f docker-compose.perf.yml up --build -d --wait --wait-timeout 300` |
| 5 | Crear cuentas y catálogo | `python -m tests_e2e.setup_local --load-users 0 --catalog` |
| 6 | Ejecutar los tests | `pytest -c tests_e2e/pytest.ini tests_e2e/functional --junitxml=tests_e2e/results/funcionales-ci.xml` |
| 7 | Logs del stack | Solo si algo ha fallado: `docker compose logs`, para poder diagnosticarlo |
| 8 | Subir resultados | Siempre: el XML de JUnit y las capturas de pantalla de los fallos, como artefacto `e2e-results` |
| 9 | Desmontar | Siempre: `docker compose down -v` borra contenedores y volúmenes |

El job tiene un límite de **30 minutos** (`timeout-minutes: 30`). Si algo se queda colgado, no
consume minutos de CI indefinidamente.

### 6.2 El entorno: lo más parecido a producción

Los tests no se lanzan contra un servidor de desarrollo, sino contra el mismo montaje que se
usó para las pruebas de estrés locales: `docker-compose.yml` más el override
[`docker-compose.perf.yml`](../../docker-compose.perf.yml).

| Componente | Configuración en el CI | Igual que producción |
|---|---|---|
| Base de datos | PostgreSQL 17 en contenedor, con las migraciones de Alembic aplicadas al arrancar | ✅ |
| Límite de tasa | Redis como almacenamiento de slowapi | ✅ |
| API | Imagen Docker de producción, `ENVIRONMENT=production`, sin `--reload` ni código montado | ✅ |
| Frontend | Compilado (`target: prod`) y servido por nginx con sus cabeceras de seguridad (CSP, X-Frame-Options…) | ✅ |
| HTTPS y proxy | No hay Traefik ni certificado delante | ❌ (ver 6.5) |

Probar así tiene una ventaja clara: los tests comprueban también que **las imágenes Docker
arrancan bien, las migraciones se aplican sobre PostgreSQL real y los controles de seguridad
de producción** (docs ocultas, límites de login, cabeceras) están activos.

La opción `--wait` de Docker Compose espera a que los healthchecks de `db`, `redis` y `api` den
«sano» antes de seguir. Así no se lanzan tests contra una API que aún está arrancando.

### 6.3 Datos de prueba: cuentas y catálogo fijo

Los tests necesitan un administrador, un cliente y obras en el catálogo. Se crean con
[`tests_e2e/setup_local.py`](../../tests_e2e/setup_local.py), que ya existía para las pruebas
locales y se ha ampliado con la opción **`--catalog`**:

1. Crea `e2e-admin` con `POST /auth/register`. Solo funciona con la base de datos vacía, que es
   el caso en el CI.
2. Crea `e2e-cliente` con `POST /auth/signup`, el registro público.
3. Inicia sesión una sola vez como administrador.
4. Con `--catalog` y ese mismo token, crea por la API 5 artistas, 3 salas y 5 obras (*Nighthawks*,
   *American Gothic*, *Water Lilies*, *Paris Street; Rainy Day* y *Sky above Clouds IV*).
5. Guarda las contraseñas, generadas al azar, en `tests_e2e/.env.local`, que pytest lee
   después.

**¿Por qué un catálogo fijo y no `python -m app.seed`?** El seed habitual descarga las obras de
la API pública del Art Institute of Chicago (`api.artic.edu`). Si esa API está caída, limita las
peticiones o cambia sus datos, el pipeline fallaría sin que haya ningún error en nuestro código.
Un test que falla por causas ajenas resta confianza en todo el pipeline. El catálogo fijo hace
que la ejecución sea **reproducible y sin dependencias externas**.

Los títulos elegidos existen en el banco de imágenes del frontend
(`frontend/src/data/works.ts`), así que las obras se ven con su imagen real.

### 6.4 Qué cubren los 39 casos

| Fichero | Bloque | Casos |
|---|---|---|
| `test_01_public_catalog.py` | F1 · Catálogo público: portada, listado y detalle de obras, artistas, salas, 404, consola sin errores | 6 |
| `test_02_authentication.py` | F2 · Autenticación: login y logout, error de login que no revela si el usuario existe, validación de contraseña en el cliente, registro público y contraseñas que no coinciden | 5 |
| `test_03_access_control.py` | F3 · Control de acceso: un anónimo es redirigido al login (4 rutas), el cliente accede a sus páginas pero no al panel de admin (3 rutas), la API rechaza al cliente en endpoints de admin (3) y al anónimo en los protegidos, y el admin llega a su panel | 13 |
| `test_04_favorites.py` | F4 · Favoritos del cliente | 2 |
| `test_05_admin_catalog.py` | F5 · Gestión del catálogo por el administrador: alta, edición y borrado de una sala, y validación de formularios | 2 |
| `test_06_security_controls.py` | F6 · Controles de seguridad visibles desde fuera: cabeceras del frontend y de la API, CSP, HSTS, redirección a HTTPS, docs ocultas, CORS, errores sin detalles internos, `/metrics` y flags de la cookie de refresco | 11 |
| **Total** | | **39** |

El detalle de cada caso y por qué se prueba está en
[`docs/pruebas/02-pruebas-funcionales.md`](../pruebas/02-pruebas-funcionales.md).

### 6.5 Los 2 tests que se saltan

| Test | Motivo |
|---|---|
| `test_http_redirects_to_https` | En el CI no hay HTTPS: la redirección la hace Traefik en producción |
| `test_metrics_not_public_in_production` | Solo se ejecuta contra producción (`E2E_TARGET=prod`). En local y en el CI no se define `METRICS_ALLOWED_NETWORKS`, así que `/metrics` es público a propósito. En producción esa variable limita el acceso a redes concretas (`app/routers/metrics.py`) |

No son fallos ocultos: cada test comprueba en qué entorno se ejecuta y, si no aplica, se marca
como *skipped* con su motivo. Son los mismos que se saltan al ejecutar la suite en local, y en
producción sí se ejecutan (ver [`docs/pruebas/05-resultados.md`](../pruebas/05-resultados.md)).

### 6.6 Seguridad del propio job

- **Sin secretos en el repositorio ni en GitHub Secrets.** La clave de firma y la contraseña de
  la base de datos se generan al azar en cada ejecución y desaparecen con la máquina. `gitleaks`
  (job `security`) sigue sin encontrar nada.
- **Sin acceso a producción.** El job no se conecta al VPS ni usa credenciales reales: todo
  ocurre dentro del runner.
- **Sin dependencias de servicios externos** durante los tests (ver 6.3).
- **Limpieza garantizada.** `down -v` se ejecuta con `if: always()`, también si los tests
  fallan.

---

## 7. Otros controles del pipeline

Estos jobs ya existían antes de esta entrega y siguen ejecutándose junto a los nuevos:

| Job | Qué comprueba |
|---|---|
| `quality` | `ruff check .` (lint) y `mypy app` (tipos) del backend |
| `migrations` | Contra PostgreSQL real: `alembic upgrade head` → `downgrade base` → `upgrade head`. Comprueba que cada migración se aplica y se revierte |
| `images` | Construye las imágenes de la API y del frontend. Comprueba que la API arranca en modo producción, responde en `/health/ready`, devuelve 404 en `/docs` y no se ejecuta como root (UID 1000). Comprueba también que nginx envía CSP, `X-Frame-Options: DENY` y `X-Content-Type-Options: nosniff` y no se ejecuta como root (UID 101) |
| `security` | `gitleaks` (secretos en todo el historial de git) |
| `dependencies` y Grype en `images` | Análisis de dependencias, documentado en [docs/dependencias/README.md](../dependencias/README.md) |

A esto se suma **Dependabot** ([`.github/dependabot.yml`](../../.github/dependabot.yml)), que
abre PRs de actualización de dependencias. Cada uno de esos PRs pasa por este mismo pipeline
antes de poder fusionarse.

---

## 8. Resultados de la primera ejecución

Ejecución del **3 de diciembre de 2026** sobre el PR #17 (commit `eb8bacc`), run
[`47109214477`](https://github.com/Sestmar/puesta_en_produccion_segura-api_museo/actions/runs/47109214477).

| Job | Resultado | Duración |
|---|---|---|
| test | ✅ | 49 s |
| quality | ✅ | 25 s |
| migrations | ✅ | 37 s |
| images | ✅ | 1 min 41 s |
| security | ✅ | 24 s |
| frontend | ✅ | 1 min 22 s |
| e2e | ✅ | 3 min 34 s |

Detalle del job `e2e`:

| Paso | Duración |
|---|---|
| Instalar dependencias E2E | 8 s |
| Construir y levantar el stack (`up --build --wait`) | 1 min 26 s |
| Crear cuentas y catálogo | 1 s |
| Ejecutar los 39 tests funcionales | 1 min 43 s |
| Subir resultados y desmontar | 2 s |

Resultado de pytest:

```
================== 37 passed, 2 skipped in 102.29s (0:01:42) ===================
```

| Fichero | Pasan | Se saltan |
|---|---|---|
| test_01_public_catalog.py | 6 | 0 |
| test_02_authentication.py | 5 | 0 |
| test_03_access_control.py | 13 | 0 |
| test_04_favorites.py | 2 | 0 |
| test_05_admin_catalog.py | 2 | 0 |
| test_06_security_controls.py | 9 | 2 |
| **Total** | **37** | **2** |

El resultado coincide con la ejecución manual en local (37 pasan, 2 se saltan), lo que confirma
que el entorno del CI reproduce fielmente el entorno de pruebas local.

---

## 9. Cómo consultar los resultados

- **En cada pull request**: al final del PR aparece la lista de checks con su estado. Pulsando
  *Details* se abre el log completo de cada job.
- **En la pestaña Actions** del repositorio: el historial de todas las ejecuciones.
- **Artefacto `e2e-results`**: en la página de cada ejecución, en la sección *Artifacts*. Incluye
  `funcionales-ci.xml` (formato JUnit, legible por cualquier herramienta de informes) y, si
  algún test falla, la captura de pantalla del navegador en el momento del fallo
  (`screenshots/`).
- **Si el job `e2e` falla**: el paso *Stack logs* muestra los logs de la API, nginx, PostgreSQL y
  Redis de esa ejecución.

### Ejecutar lo mismo en local

Para reproducir el job `e2e` en una máquina con Docker:

```powershell
# .env con SECRET_KEY y POSTGRES_PASSWORD (ver .env.example)
docker compose -p museo-e2e -f docker-compose.yml -f docker-compose.perf.yml up --build -d --wait
python -m tests_e2e.setup_local --load-users 0 --catalog
pytest -c tests_e2e/pytest.ini tests_e2e/functional
docker compose -p museo-e2e -f docker-compose.yml -f docker-compose.perf.yml down -v
```

---

## 10. Decisiones de diseño y problemas resueltos

| Decisión | Motivo |
|---|---|
| Reutilizar la suite existente de `tests_e2e/` sin cambiar los tests | La misma suite funciona en local, en producción y ahora en el CI; solo cambia la configuración por variables de entorno |
| Levantar el stack con el override `docker-compose.perf.yml` | Probar contra la configuración de producción (imagen final, nginx, Redis, `ENVIRONMENT=production`) y no contra el servidor de desarrollo |
| Catálogo fijo creado por la API (`--catalog`) | Evitar depender de `api.artic.edu` (ver 6.3) |
| Crear el catálogo con el mismo token del administrador | El backend permite **5 logins por minuto y por IP**. Un login extra en la preparación dejaría menos margen a los tests, que también inician sesión |
| `--load-users 0` | Los usuarios de carga solo sirven para Locust; las pruebas funcionales no los necesitan |
| Secretos generados en cada ejecución | No guardar secretos en el repositorio ni en la configuración de GitHub. Además, `SECRET_KEY` tiene que ser robusta, porque la API rechaza claves débiles en producción |
| `--wait` en lugar de `sleep` | Esperar exactamente lo necesario según los healthchecks, sin tiempos fijos que puedan quedarse cortos |
| Subir resultados y desmontar con `if: always()` | Tener evidencias y dejar la máquina limpia también cuando hay fallos |
| Validar en un PR en borrador antes de tocar `main` | Un push a `main` despliega automáticamente en producción (Dokploy). Los cambios del pipeline se validaron primero en la rama `ci/e2e-pipeline` |

---

## 11. Limitaciones y mejoras posibles

- **Las pruebas de estrés (Selenium S1 y Locust L1-L4) no están en el CI.** Es intencionado: los
  runners de GitHub son máquinas compartidas de 2 núcleos, con resultados que varían mucho de
  una ejecución a otra, y lanzar carga contra producción en cada push sería un ataque de
  denegación de servicio contra nuestro propio servidor. Se siguen ejecutando a mano (ver
  [`docs/pruebas/04-ejecucion.md`](../pruebas/04-ejecucion.md)).
- **Sin HTTPS en el CI**: la redirección a HTTPS no se prueba (ver 6.5). Se podría añadir
  Traefik con un certificado autofirmado, a cambio de un montaje bastante más complejo.
- **La rama `main` no está protegida.** Se recomienda activar la protección en GitHub
  (*Settings → Branches*) y marcar todos los jobs como checks obligatorios. Así, ningún cambio
  llegaría a producción sin pasar el pipeline.
- **Sin tests unitarios de frontend.** Se podría añadir Vitest con Testing Library para probar
  componentes de forma aislada.
- **Un solo navegador.** Se podría ampliar con una matriz de Chrome y Firefox (`strategy.matrix`).
