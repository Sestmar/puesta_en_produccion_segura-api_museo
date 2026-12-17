# syntax=docker/dockerfile:1

FROM python:3.13-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN python -m venv /opt/venv

COPY requirements.txt .

RUN /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt


FROM python:3.13-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# La imagen base puede ir por detrás de los parches de seguridad de Debian
# (p. ej. OpenSSL o glibc). Grype lo detecta en el CI; aquí se aplican.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /opt/venv /opt/venv

# pip solo hace falta para construir el entorno virtual. En ejecución sobra y
# arrastra copias propias de urllib3, msgpack y pkg_resources que Trivy marca
# como vulnerables: se elimina tanto el del sistema como el del venv.
RUN /opt/venv/bin/python -m pip uninstall -y -q pip \
    && /usr/local/bin/python -m pip uninstall -y -q pip

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
COPY scripts/start-api.sh ./start-api.sh

RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /app/audit_anchor \
    && chown appuser:appuser /app/audit_anchor
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

CMD ["sh", "/app/start-api.sh"]
