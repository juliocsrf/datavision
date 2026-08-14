# DataVision — imagem de produção (backend FastAPI + portal já buildado).
# O portal (frontend) é versionado em backend/app/static/portal, então a imagem
# não precisa de Node. ffmpeg entra para a extração de keyframes.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DV_DATA_DIR=/data

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependências primeiro (cache de camada). psycopg (Postgres) já vem em requirements.
COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# Código do backend (inclui o portal em app/static/portal)
COPY backend/ ./

RUN mkdir -p /data
EXPOSE 8300

# Healthcheck bate no /health do app
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8300/health || exit 1

# 1 processo = 1 worker de análise + 1 de entrega (ver docs/DEPLOY.md sobre escala).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8300"]
