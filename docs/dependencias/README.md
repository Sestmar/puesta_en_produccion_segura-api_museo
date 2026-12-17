# Análisis de dependencias

Este documento describe cómo se analizan las dependencias de la aplicación del museo (backend
Python, frontend React e imágenes Docker), qué se encontró al implantar el análisis completo y
cómo se gestionan las vulnerabilidades a partir de ahora.

> **Resumen.** Tres capas automáticas en GitHub Actions: auditoría de los paquetes declarados
> (`pip-audit` y `npm audit`), escaneo de las imágenes Docker finales (Grype y Trivy) y actualizaciones
> semanales (Dependabot). Todo se ejecuta en cada push a `main` y en cada PR.
> Además, cada ejecución genera un SBOM en formato CycloneDX. Al implantarlo aparecieron **14
> vulnerabilidades en el frontend (1 crítica y 3 altas)** que el CI anterior no veía. Están
> corregidas. El análisis de las imágenes con Trivy y sus SBOM CycloneDX tienen su propio
> informe: [docs/imagenes](../imagenes/README.md).

---

## 1. Por qué hace falta

Casi todo el código que se ejecuta en producción no lo hemos escrito nosotros: lo traen las
dependencias. Una vulnerabilidad en una librería es una vulnerabilidad en la aplicación
(OWASP Top 10 2021, **A06: Vulnerable and Outdated Components**). Además, las vulnerabilidades se
publican **después** de instalar la librería, así que no basta con revisarlas una vez: hay que
volver a comprobarlas de forma continua.

## 2. Situación de partida

Antes de esta mejora solo se analizaba una parte de las dependencias:

| Superficie | Antes | Problema |
|---|---|---|
| Python runtime (`requirements.txt`) | `pip-audit` en CI | — |
| Python dev y e2e (`requirements-dev.txt`, `requirements-e2e.txt`) | Sin analizar | Se ejecutan en el CI con acceso al código |
| Frontend npm (`frontend/package-lock.json`) | **Sin analizar** | Es lo que llega al navegador del usuario |
| Imágenes Docker (paquetes del SO de `python:3.13-slim` y `nginx-unprivileged`) | **Sin analizar** | Es lo que corre en el VPS |
| Dependabot | `pip` y `github-actions` | Sin `npm` ni `docker` |
| Dependencias nuevas en un PR | Sin control | Se detectaban después de fusionar, no antes |

## 3. Herramientas y dónde se ejecutan

```mermaid
flowchart LR
    PR["Pull request"] --> CI{{"ci.yml"}}
    PUSH["Push a main"] --> CI
    CI --> DEP["dependencies<br/>pip-audit + npm audit + SBOM"]
    CI --> IMG["images<br/>Grype + Trivy sobre las imágenes"]
    BOT["Dependabot<br/>cada lunes"] -->|"abre PR"| PR
```

| Capa | Herramienta | Job | Qué analiza | Cuándo falla |
|---|---|---|---|---|
| Paquetes Python | `pip-audit` (base de datos PyPA / OSV) | `dependencies` | `requirements.txt`, `requirements-dev.txt`, `requirements-e2e.txt` | Cualquier vulnerabilidad conocida |
| Paquetes npm (producción) | `npm audit --omit=dev` (GitHub Advisory Database) | `dependencies` | Lo que se empaqueta en el bundle del navegador | Cualquier severidad |
| Paquetes npm (desarrollo) | `npm audit` | `dependencies` | ESLint, Vite, TypeScript… | Severidad alta o crítica |
| Imágenes Docker | Grype (Anchore) y Trivy (Aqua) | `images` | Paquetes del SO y librerías dentro de la imagen final, secretos y configuración del `Dockerfile` | Alta o crítica **con parche disponible** |
| Inventario de imágenes | `trivy image --format cyclonedx` | `images` | SBOM CycloneDX de cada imagen | — (artefacto `trivy`) |
| Actualizaciones | Dependabot | — | `pip`, `npm`, `docker` y `github-actions` | — (abre PRs semanales) |
| Inventario | `pip-audit -f cyclonedx-json` y `npm sbom` | `dependencies` | SBOM CycloneDX del backend y del frontend | — (artefacto `sbom`) |

### 3.1 Decisiones sobre los umbrales

- **Producción, tolerancia cero; desarrollo, a partir de alta.** Una vulnerabilidad en el bundle
  la puede explotar cualquier visitante. Una moderada en ESLint solo afecta a la máquina que
  ejecuta el lint, así que bloquear el CI por ella generaría ruido sin reducir riesgo real.
- **Imágenes: solo lo que tiene parche (`only-fixed`).** Las imágenes base de Debian y Alpine
  siempre arrastran CVE sin corrección publicada. Si el CI fallara por ellos, estaría siempre en
  rojo y se acabaría ignorando. Lo que sí se exige es que, cuando exista el parche, se aplique
  (Dependabot actualiza la imagen base).
- **Se analiza todo en cada ejecución, no solo lo que cambia.** Así un PR con una dependencia
  vulnerable se bloquea antes de fusionar, y también se detectan los avisos publicados después
  sobre dependencias que ya estaban.
- **Sin Dependency Review de GitHub.** Necesita activar el dependency graph del repositorio y
  repetiría lo que ya hace `dependencies`. Se descartó para no cambiar la configuración del
  repo.

### 3.2 Integridad de la cadena de suministro

- Las acciones de terceros nuevas (`anchore/scan-action`) se fijan
  por **SHA de commit**, no por etiqueta. Una etiqueta se puede mover a otro código. Es lo que
  pasó en marzo de 2026 con las etiquetas de `aquasecurity/trivy-action`, y por eso Trivy no se
  usa como acción: se ejecuta su imagen oficial fijada por **digest** (ver
  [docs/imagenes §4](../imagenes/README.md#4-integración-en-el-ci)).
- En el CI, `npm ci --ignore-scripts` instala exactamente lo que fija `package-lock.json` sin
  ejecutar scripts de instalación, que es la vía habitual de los paquetes maliciosos.
- El SBOM deja constancia de qué versiones exactas había en cada ejecución. Si mañana se publica
  un CVE, basta con buscar en el artefacto si estábamos afectados.

## 4. Resultados al implantarlo (9 de diciembre de 2026)

| Superficie | Resultado inicial |
|---|---|
| `requirements.txt` | 0 vulnerabilidades |
| `requirements-dev.txt` | 0 vulnerabilidades |
| `requirements-e2e.txt` | 0 vulnerabilidades |
| Frontend npm (todo) | **14: 1 crítica, 3 altas, 10 moderadas** |
| Frontend npm (solo producción) | **4: 3 altas, 1 moderada** |

Detalle del frontend:

| Severidad | Paquete | Tipo | Corrección |
|---|---|---|---|
| Crítica | `cross-spawn` 7.0.6 | Desarrollo (vía ESLint) | `npm audit fix` |
| Alta | `react-router` / `react-router-dom` 7.18.4 | **Producción** | `npm audit fix` |
| Alta | `zod` 3.25.76 ([GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5): agotamiento de memoria al validar colecciones grandes) | **Producción** | Migración a zod 4.6.7 |
| Moderada | `fast-uri` | Producción (transitiva) | `npm audit fix` |
| Moderada | `eslint`, `typescript-eslint` y sus paquetes, `@eslint/config-array`, `minimatch` | Desarrollo | `npm audit fix` |

### 4.1 Corrección

1. `npm audit fix`: corrige las 13 que admitían una versión compatible dentro del rango semver.
2. `zod` no tiene parche en la rama 3.x, así que se migró a **zod 4.6.7** (cambio de versión
   mayor). Se verificó que:
   - `npm run typecheck`, `npm run lint` y `npm run build` pasan sin cambios en el código.
   - Los mensajes de error en castellano y las rutas de los `.refine` (por ejemplo, "Las
     contraseñas no coinciden" en `confirm`) se mantienen, con una prueba directa contra la
     versión instalada.
   - `@hookform/resolvers` 5.x ya es compatible con zod 4.
   - Diferencia de comportamiento: zod 4 ejecuta el `.refine` del objeto aunque algún campo
     falle. No afecta a la interfaz, porque react-hook-form muestra el primer error de cada
     campo.
   - Las pruebas funcionales con Selenium (job `e2e`) cubren el registro, el login y los
     formularios del panel.

Resultado: **`npm audit` → 0 vulnerabilidades.**

### 4.2 Imágenes Docker

El primer escaneo con Grype en el CI encontró paquetes del sistema sin parchear en las dos
imágenes base. Esas versiones eran las que estaban desplegadas:

| Imagen | Paquetes afectados | Peor severidad |
|---|---|---|
| API (`python:3.13-slim`, Debian 13) | OpenSSL 3.5.9 (9 CVE), glibc 2.41 (2 CVE) | Alta |
| Frontend (`nginx-unprivileged:1.29-alpine`) | `brotli-libs`, OpenSSL 3.5.6, curl, libxslt, expat | **Crítica, en el catálogo KEV de CISA** (explotada activamente) |

Corrección: ambas imágenes aplican las actualizaciones de seguridad de la distribución en la
etapa final (`apt-get upgrade` en la API, `apk upgrade` en nginx). En nginx se cambia a `root`
solo para ese paso y se vuelve al UID 101. Comprobado en local: las cabeceras de seguridad, el
usuario sin privilegios y la respuesta de la SPA no cambian, y Grype ya no informa de nada
alto con parche.

## 5. Cómo se gestiona una vulnerabilidad nueva

```mermaid
flowchart TD
    A["Aviso nuevo<br/>(CI en rojo o PR de Dependabot)"] --> B{"¿Hay versión<br/>corregida?"}
    B -->|Sí, compatible| C["Fusionar el PR de Dependabot<br/>o npm audit fix / subir el pin"]
    B -->|Sí, versión mayor| D["Rama propia: actualizar,<br/>adaptar el código, CI completo"]
    B -->|No| E{"¿Nos afecta<br/>realmente?"}
    E -->|No| F["Ignorar el ID concreto con<br/>justificación documentada"]
    E -->|Sí| G["Mitigar (configuración, WAF,<br/>quitar la dependencia)"]
    C --> H["CI en verde → main → despliegue"]
    D --> H
    F --> H
    G --> H
```

- Excepciones: se ignora **el ID concreto**, nunca el paquete entero (`pip-audit --ignore-vuln
  GHSA-…`). La justificación se deja en el propio workflow.
- Los PRs de Dependabot pasan por el pipeline completo (tests, E2E y análisis) antes de
  fusionarse.

## 6. Ejecutarlo en local

```bash
# Python
pip install pip-audit
pip-audit -r requirements.txt -r requirements-dev.txt -r requirements-e2e.txt

# Frontend
cd frontend
npm audit --omit=dev        # producción
npm audit                   # todo

# Imágenes (con Docker en marcha)
docker build -t museo-api:local .
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock anchore/grype museo-api:local --only-fixed
# Trivy y SBOM de las imágenes: ver docs/imagenes/README.md §5

# SBOM
pip-audit -r requirements.txt -f cyclonedx-json -o python.cdx.json
cd frontend && npm sbom --sbom-format cyclonedx --omit dev > frontend.cdx.json
```

## 7. Limitaciones

- `pip-audit` y `npm audit` solo detectan vulnerabilidades **ya publicadas**. No sirven contra
  los zero-day ni contra paquetes maliciosos que todavía no estén catalogados.
- `only-fixed` en las imágenes deja pasar CVE sin parche. Es una decisión consciente (ver 3.1)
  y queda visible en la tabla que Grype imprime en el log.
- No se analiza código propio (SAST). Eso lo cubren `ruff`, `mypy` y ESLint solo en parte.
