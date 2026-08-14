"""DataVision — recebe (Data Push YUV) → analisa (EPI via VLM) → mostra no portal."""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import (FileResponse, JSONResponse, PlainTextResponse,
                               RedirectResponse)
from fastapi.staticfiles import StaticFiles

from . import automations, config, monitoring, pipeline
from .db import SessionLocal, init_db
from .routers import admin, auth, portal, webhooks
from .seed import seed

DOCS_DIR = Path(__file__).parent / "static" / "docs"
DOCS_INDEX = DOCS_DIR / "index.html"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("datavision")
acesso_log = logging.getLogger("datavision.access")


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    init_db()
    db = SessionLocal()
    try:
        seed(db)
    finally:
        db.close()
    if not config.AUTH_SECRET:
        if not config.DEV_MODE:                       # produção sem segredo = boot inválido
            raise RuntimeError("DV_AUTH_SECRET é obrigatório em produção (ver docs/DEPLOY.md)")
        log.warning("DV_AUTH_SECRET não definido — login indisponível.")
    pipeline.fila = asyncio.Queue()                        # fila ligada ao loop atual (robusto a reinício)
    reenfileirados = pipeline.reenfileirar_pendentes()     # durabilidade: eventos não processados no restart
    if reenfileirados:
        log.info("re-enfileirados %d evento(s) não processados do restart anterior", reenfileirados)
    worker = asyncio.create_task(pipeline.worker_loop())
    entregas = asyncio.create_task(automations.worker_loop())     # entregas fora do caminho da análise
    log.info("DataVision no ar · analisador: %s · portal: /portal/",
             "VLM (Anthropic)" if config.ANTHROPIC_API_KEY else "simulado (defina ANTHROPIC_API_KEY p/ VLM real)")
    yield
    worker.cancel()
    entregas.cancel()


app = FastAPI(title="DataVision", version="0.1.0", lifespan=lifespan)


# Log de acesso (uso): 1 linha estruturada por requisição no stdout, para o devops
# agregar (Loki/CloudWatch). Ignora ruído de saúde/estáticos.
_SEM_LOG = ("/health", "/metrics", "/favicon.ico")


@app.middleware("http")
async def log_de_acesso(request: Request, call_next):
    t0 = time.perf_counter()
    resp = await call_next(request)
    p = request.url.path
    if not (p.startswith("/portal/") or p in _SEM_LOG):
        ms = (time.perf_counter() - t0) * 1000
        cli = request.client.host if request.client else "-"
        acesso_log.info('%s %s %s %dms ip=%s', request.method, p, resp.status_code, int(ms), cli)
    return resp


@app.middleware("http")
async def docs_por_host(request: Request, call_next):
    """docs.localhost → serve o guia de conexão da YUV (qualquer caminho serve o
    guia; sem traversal). Os navegadores resolvem *.localhost para 127.0.0.1."""
    host = (request.headers.get("host") or "").split(":")[0].lower()
    if host == "docs.localhost" and DOCS_INDEX.exists():
        return FileResponse(DOCS_INDEX, media_type="text/html")
    return await call_next(request)


app.include_router(webhooks.router)
app.include_router(auth.router)
app.include_router(portal.router)
app.include_router(admin.router)

STATIC_DIR = Path(__file__).parent / "static" / "portal"
app.mount("/portal", StaticFiles(directory=STATIC_DIR, html=True), name="portal")


@app.get("/")
def raiz():
    return RedirectResponse("/portal/")


@app.get("/guia-integracao", include_in_schema=False)
def guia_integracao():
    """Mesmo guia do docs.localhost, acessível sem o truque de host."""
    if not DOCS_INDEX.exists():
        return RedirectResponse("/portal/")
    return FileResponse(DOCS_INDEX, media_type="text/html")


@app.get("/health")
def health():
    """Liveness/readiness: banco + heartbeats dos workers. 503 se degradado."""
    db = SessionLocal()
    try:
        corpo, ok = monitoring.health(db)
    finally:
        db.close()
    return JSONResponse(corpo, status_code=200 if ok else 503)


@app.get("/metrics")
def metrics(request: Request, token: str | None = None):
    """Métricas Prometheus. Com DV_METRICS_TOKEN, aceita header X-Metrics-Token
    (preferido — não vaza em logs de URL) ou ?token=."""
    if config.METRICS_TOKEN:
        fornecido = request.headers.get("x-metrics-token") or token
        if fornecido != config.METRICS_TOKEN:
            return PlainTextResponse("forbidden", status_code=403)
    db = SessionLocal()
    try:
        return PlainTextResponse(monitoring.metrics_prometheus(db))
    finally:
        db.close()
