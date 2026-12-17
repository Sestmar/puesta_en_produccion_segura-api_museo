# Análisis de las imágenes Docker con Trivy

Este documento recoge el análisis de seguridad de las dos imágenes Docker de producción con
[Trivy](https://trivy.dev), su inventario de componentes en formato **CycloneDX** (SBOM) y cómo
queda integrado en el CI.

> **Resumen.** Trivy 0.77.0 analizó las dos imágenes el 17 de diciembre de 2026. La del
> frontend sale **limpia**. La de la API tenía **10 vulnerabilidades con parche disponible
> (7 altas)**, que otro escáner, Grype, no detectaba. Se corrigieron quitando `pip` de la imagen
> final y aplicando los parches de Debian: quedan **0 con parche y 0 críticas**. La revisión de
> los `Dockerfile` detectó que al frontend le faltaba `HEALTHCHECK`, ya añadido. Cada ejecución
> del CI repite el análisis, falla si aparece algo alto o crítico con parche y publica el SBOM
> CycloneDX de cada imagen.

---

## 1. Qué se analiza

| Imagen | Base | Contenido | Uso |
|---|---|---|---|
| `museo-api` | `python:3.13-slim` (Debian 13) | Entorno virtual con FastAPI, SQLAlchemy, Alembic y uvicorn | API en producción (Dokploy) |
| `museo-frontend` | `nginxinc/nginx-unprivileged:1.31-alpine` (Alpine 3.24) | `dist/` de la SPA React y la configuración de nginx | Web en producción (Dokploy) |

Trivy examina cada imagen ya construida, capa por capa, con dos analizadores:

- **Vulnerabilidades (`vuln`):** paquetes del sistema operativo (dpkg en Debian, apk en Alpine)
  y librerías de lenguaje (paquetes Python instalados), comparados con su base de datos de
  avisos.
- **Secretos (`secret`):** claves, tokens o contraseñas que se hayan colado en algún fichero de
  la imagen.

Además, `trivy config` revisa los dos `Dockerfile` contra buenas prácticas (usuario sin
privilegios, `HEALTHCHECK`, versiones fijadas, etc.).

## 2. Resultados

### 2.1 Primer análisis

| Imagen | Críticas | Altas | Medias | Bajas | Con parche disponible | Secretos |
|---|---:|---:|---:|---:|---|---:|
| API | 0 | 56 | 62 | 69 | **10** (7 altas, 2 medias, 1 baja) | 0 |
| Frontend | 0 | 0 | 0 | 0 | 0 | 0 |

Las 10 vulnerabilidades con parche de la API venían de dos sitios:

| Paquete | Dónde estaba | Avisos altos | Corregido en |
|---|---|---|---|
| `urllib3` 2.7.0 | Copia interna de `pip` (`pip/_vendor`) | CVE-2026-97687, CVE-2026-97689 | 2.8.0 |
| `msgpack` 1.1.2 | Copia interna de `pip` | CVE-2026-114613, GHSA-6v7p-g79w-8964 | 1.2.3 |
| `setuptools` 70.3.0 | `pkg_resources` copiado dentro de `pip` | CVE-2025-47273 | 78.1.1 |
| `passwd`, `login.defs` 4.17.4 | Sistema (Debian) | CVE-2026-150246 | 4.17.5-0+deb13u1 |

### 2.2 Dos hallazgos que el análisis destapó

**`pip` no debería estar en producción.** Ninguno de los paquetes Python afectados es una
dependencia de la API: son copias que `pip` lleva dentro, tanto el del sistema como el del
entorno virtual. `pip` solo hace falta para construir el entorno virtual; el contenedor arranca
con `alembic` y `uvicorn` y nunca lo usa. Además, un `pip` disponible en el contenedor permite a
un atacante instalar paquetes si consigue ejecutar código. El job `images` ya pasaba Grype y no
lo detectaba, porque Grype no inspecciona los paquetes vendorizados. Por eso se mantienen los dos
escáneres.

**La caché de Docker puede congelar los parches.** El `Dockerfile` ya ejecutaba
`apt-get upgrade`, pero el build local reutilizó una capa en caché de días atrás y se quedó con
`passwd` 4.17.4, aunque Debian ya publicaba la 4.17.5. El CI construye siempre sin caché, así que
allí entra el parche. En local, y en cualquier servidor que construya la imagen, hay que usar
`docker build --pull --no-cache` cuando se busque tener los parches al día.

### 2.3 Corrección

En la etapa final del `Dockerfile` de la API se desinstala `pip` del entorno virtual y del
sistema, justo después de copiar el entorno virtual:

```dockerfile
RUN /opt/venv/bin/python -m pip uninstall -y -q pip \
    && /usr/local/bin/python -m pip uninstall -y -q pip
```

Comprobado en local con la imagen nueva, igual que el *smoke test* del CI:

- el contenedor aplica las migraciones y queda `healthy`;
- `/health/ready` responde `ready` y `/docs` devuelve 404 en modo producción;
- se ejecuta con el UID 1000, sin privilegios;
- `pip` ya no existe en la imagen.

**Configuración de los `Dockerfile`.** `trivy config` no encontró nada en el de la API y un aviso
bajo en el del frontend: DS-0026, *sin `HEALTHCHECK`*. Sin él, Docker y Dokploy no detectan un
nginx que siga vivo pero haya dejado de servir la web. Se añadió uno que pide la portada con el
`wget` que trae la imagen Alpine. Comprobado en local: el contenedor queda `healthy`, sigue
corriendo con el UID 101, sirve las rutas de la SPA y mantiene la CSP. Ahora los dos `Dockerfile`
salen sin avisos.

### 2.4 Resultado final

| Imagen | Críticas | Altas | Medias | Bajas | Con parche disponible | Secretos |
|---|---:|---:|---:|---:|---:|---:|
| API | 0 | 49 | 60 | 68 | **0** | 0 |
| Frontend | 0 | 0 | 0 | 0 | 0 | 0 |

### 2.5 Riesgo residual: altas sin parche en Debian

Las 49 altas que quedan en la API corresponden a 13 avisos de paquetes de la imagen base de
Debian para los que **Debian todavía no ha publicado parche** (estado `affected`, y uno
`fix_deferred`). No se pueden corregir actualizando; se valora si nos afectan:

| Avisos | Paquetes | Por qué el riesgo es bajo en esta API |
|---|---|---|
| CVE-2026-76642, -78408, -78409, -78410 | `util-linux` (`mount`, `libblkid1`, `libmount1`…) | La API nunca monta sistemas de ficheros ni ejecuta estas utilidades, y corre sin privilegios |
| CVE-2026-119373, -119374, -119379, -119586 | `libsqlite3-0` | Producción usa PostgreSQL; SQLite solo se usa en tests y en local |
| CVE-2025-69720 | `ncurses` | Librería de terminal; el contenedor no tiene TTY interactivo |
| CVE-2026-16742 | `libsystemd0`, `libudev1` | No hay systemd dentro del contenedor |
| CVE-2026-91094, CVE-2026-9538 | `dpkg`, `perl-base` | Herramientas de gestión de paquetes; no se ejecutan en tiempo de ejecución |
| CVE-2026-54369 | `libacl1` | La API no gestiona ACL de ficheros |

Cuando Debian publique los parches, el siguiente build sin caché los recogerá y Trivy dejará de
listarlos. Si alguno pasara a tener parche y fuese alto o crítico, el CI fallaría hasta
aplicarlo.

## 3. SBOM en formato CycloneDX

Un **SBOM** (*Software Bill of Materials*) es el inventario de todo lo que contiene la imagen:
cada paquete con su versión exacta, licencia e identificador
[PURL](https://github.com/package-url/purl-spec). **CycloneDX** es el estándar de OWASP para
ese inventario. Sirve para responder en minutos a la pregunta «¿estamos afectados por este CVE
nuevo?» sin volver a construir nada: basta con buscar el paquete en el SBOM de esa versión.

| Fichero | Formato | Componentes |
|---|---|---|
| [`sbom/api-image.cdx.json`](sbom/api-image.cdx.json) | CycloneDX 1.7 | 128: Debian 13.8, 87 paquetes del sistema y 40 paquetes Python |
| [`sbom/frontend-image.cdx.json`](sbom/frontend-image.cdx.json) | CycloneDX 1.7 | 72: Alpine 3.24.2 y 71 paquetes del sistema |

Son una instantánea del 17 de diciembre de 2026. El CI genera unos nuevos en cada ejecución
(artefacto `trivy`).

El SBOM del frontend no lista las librerías JavaScript porque la imagen solo sirve el bundle ya
compilado. Ese inventario lo cubre el SBOM `npm sbom` del job `dependencies`
([docs/dependencias](../dependencias/README.md)). Entre los dos tipos de SBOM se cubren las
dependencias declaradas en el código y lo que realmente se despliega.

## 4. Integración en el CI

```mermaid
flowchart LR
    B["Build de las imágenes<br/>(sin caché)"] --> S["Smoke tests"]
    S --> G["Grype<br/>altas/críticas con parche"]
    S --> T["Trivy<br/>vulnerabilidades + secretos"]
    T --> R["Informe JSON completo"]
    T --> C["SBOM CycloneDX<br/>de cada imagen"]
    T --> P{"¿Alta o crítica<br/>con parche?"}
    P -->|Sí| F["CI en rojo"]
    P -->|No| OK["CI en verde"]
    R --> A["Artefacto trivy"]
    C --> A
```

El paso «Scan images and generate SBOMs (Trivy)» del job `images` hace, para cada imagen:

1. El informe JSON completo, con todas las severidades.
2. El SBOM CycloneDX.
3. La puerta: `--ignore-unfixed --severity HIGH,CRITICAL --exit-code 1`, el mismo umbral que ya
   aplicaba Grype ([docs/dependencias §3.1](../dependencias/README.md#31-decisiones-sobre-los-umbrales)).

Después revisa los dos `Dockerfile` con `trivy config` y falla ante cualquier aviso medio, alto o
crítico.

Los informes y los SBOM se publican como artefacto `trivy` (30 días), aunque la puerta falle.

**Cadena de suministro.** Trivy se ejecuta desde su imagen oficial **fijada por digest**
(`aquasec/trivy@sha256:6c905f47…`, versión 0.77.0), no con la acción `aquasecurity/trivy-action`.
En marzo de 2026 las etiquetas de esa acción se reapuntaron a código malicioso; un digest
identifica el contenido exacto y no se puede mover.

## 5. Ejecutarlo en local

Con Docker en marcha:

```bash
docker build --pull --no-cache -t museo-api:local .
docker build --target prod -t museo-frontend:local ./frontend

TRIVY=aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36

# Tabla de vulnerabilidades y secretos
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock $TRIVY \
  image --scanners vuln,secret museo-api:local

# Solo lo que el CI bloquea
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock $TRIVY \
  image --ignore-unfixed --severity HIGH,CRITICAL --exit-code 1 museo-api:local

# SBOM CycloneDX
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD:/out" $TRIVY \
  image --format cyclonedx -o /out/api-image.cdx.json museo-api:local

# Configuración de los Dockerfile
docker run --rm -v "$PWD:/src:ro" $TRIVY config /src/Dockerfile
```

En Git Bash para Windows, antepón `MSYS_NO_PATHCONV=1` y usa `//var/run/docker.sock`.

## 6. Limitaciones

- Trivy solo detecta vulnerabilidades **ya publicadas** en su base de datos; no protege contra
  zero-days.
- El umbral deja pasar altas **sin parche**. Es una decisión consciente: bloquear el CI por algo
  que nadie puede corregir solo enseña a ignorarlo. Quedan visibles en el informe JSON y en la
  tabla del log, y la sección 2.5 justifica cada una.
- La revisión de los `Dockerfile` solo bloquea avisos medios o superiores; los bajos quedan en el
  log.
- El análisis cubre las imágenes, no el servidor donde se ejecutan (VPS, Docker, Dokploy).
