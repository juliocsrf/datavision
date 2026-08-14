"""Seed: catálogo de modelos (global) + tenant demo (só em dev, DV_SEED_DEMO).

O catálogo de modelos é global (tenant_id NULL) — templates que todo tenant usa
até treinar a própria versão. O tenant demo (credenciais conhecidas) só é criado
quando DV_SEED_DEMO=true (padrão em dev); em produção fica desligado."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import auth, config
from .models import ModelVersion, PolicyVersion, Tenant, User
from .policy import POLITICA_DEFAULT

log = logging.getLogger("datavision.seed")

DEMO = {
    "key": "demo",
    "name": "Transportadora Demo",
    "webhook_key": "demo-webhook-key",
    "portal_key": "demo-portal-key",
}
DEMO_USER = {"email": "demo@datavision.local", "senha": "datavision-demo"}
SUPER_DEMO = {"email": "admin@datavision.local", "senha": "datavision-admin"}


def _seed_superadmin(db: Session) -> None:
    """Superadmin da plataforma. Em produção: DV_SUPERADMIN_EMAIL/PASSWORD (cria ou
    promove no boot). Em dev (SEED_DEMO): admin demo conhecido."""
    import secrets

    from sqlalchemy import func

    alvo = None
    if config.SUPERADMIN_EMAIL and config.SUPERADMIN_PASSWORD:
        alvo = (config.SUPERADMIN_EMAIL, config.SUPERADMIN_PASSWORD)
    elif config.SEED_DEMO:
        alvo = (SUPER_DEMO["email"], SUPER_DEMO["senha"])
    if alvo is None:
        return
    email, senha = alvo
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower()))
    if user is not None:
        if user.role != "superadmin":
            user.role = "superadmin"
            log.info("usuário %s promovido a superadmin", email)
        return
    plataforma = db.scalar(select(Tenant).where(Tenant.key == "datavision-plataforma"))
    if plataforma is None:
        plataforma = Tenant(key="datavision-plataforma", name="DataVision (plataforma)",
                            webhook_key=secrets.token_urlsafe(24),
                            portal_key=secrets.token_urlsafe(24))
        db.add(plataforma)
        db.flush()
        db.add(PolicyVersion(tenant_id=plataforma.id, version=1,
                             config=POLITICA_DEFAULT, author="seed", active=True))
    db.add(User(tenant_id=plataforma.id, email=email.lower(),
                password_hash=auth.hash_senha(senha), name="Plataforma", role="superadmin"))
    log.info("superadmin criado: %s", email)


def seed(db: Session) -> None:
    if config.SEED_DEMO and db.scalar(select(Tenant).where(Tenant.key == DEMO["key"])) is None:
        tenant = Tenant(**DEMO)
        db.add(tenant)
        db.flush()
        db.add(PolicyVersion(tenant_id=tenant.id, version=1,
                             config=POLITICA_DEFAULT, author="seed", active=True))
        db.add(User(tenant_id=tenant.id, email=DEMO_USER["email"],
                    password_hash=auth.hash_senha(DEMO_USER["senha"]), name="Demo", role="admin"))
        log.info("tenant demo criado — webhook: /yuv/%s · login: %s / %s",
                 DEMO["webhook_key"], DEMO_USER["email"], DEMO_USER["senha"])

    # Catálogo de modelos: global (tenant_id NULL). Idempotente.
    if db.scalar(select(ModelVersion).where(ModelVersion.key == "prompt-epi")) is None:
        db.add(ModelVersion(
            key="prompt-epi", version="v1", kind="vlm_prompt", stage="vlm", status="producao",
            detection_scope=["capacete", "oculos", "cinto"],
            notes="Primeiro modelo do catálogo: detecção de EPI via VLM (grade de keyframes → JSON por item). "
                  "Requer ANTHROPIC_API_KEY.",
            metrics={},
        ))
        db.add(ModelVersion(
            key="simulado-epi", version="v1", kind="simulado", stage="vlm", status="producao",
            detection_scope=["capacete", "oculos", "cinto"],
            notes="Fallback determinístico para desenvolvimento — usado automaticamente quando não há "
                  "ANTHROPIC_API_KEY. Respeita as dicas de cenário do simulador YUV.",
            metrics={},
        ))
        db.add(ModelVersion(
            key="yolo-epi", version="v1", kind="cv", stage="pre_filtro", status="producao",
            detection_scope=["capacete", "oculos", "cinto"],
            notes="YOLO próprio em nuvem (yolo-service/, apontado por DV_YOLO_URL): analisa frame a frame "
                  "e decide os óbvios; o que ficar abaixo da faixa escala ao VLM. Ativa automaticamente "
                  "quando o serviço responde /health com pesos EPI carregados (DV_YOLO_WEIGHTS).",
            metrics={"execucoes": 0},
        ))
    _seed_superadmin(db)

    if db.scalar(select(ModelVersion).where(ModelVersion.key == "facial-epi")) is None:
        from .analyzers import params_faciais_default
        db.add(ModelVersion(
            key="facial-epi", version="v1", kind="cv", stage="facial", status="producao",
            detection_scope=["sonolencia", "distracao"],
            notes="Pré-filtro facial (MediaPipe): limiares de EAR/PERCLOS/bocejo (sonolência) e de "
                  "yaw/pitch (distração). Recalibrável pelos rótulos do VLM (destilação) via "
                  "scripts/retreinar_facial.py — nova versão nasce em shadow; promoção é manual. "
                  "Pode ser vinculado a um grupo de IMEIs (projeto especial).",
            metrics={"params": params_faciais_default(), "execucoes": 0},
        ))
    db.commit()
