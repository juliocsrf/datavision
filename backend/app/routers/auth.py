"""Login e cadastro de empresa (multi-tenant). O cadastro cria a empresa (tenant),
o primeiro usuário (admin) e a política default; devolve um token de sessão."""
from __future__ import annotations

import re
import secrets

import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth
from ..db import SessionLocal
from ..models import AccessLog, PolicyVersion, Tenant, User
from ..policy import POLITICA_DEFAULT

router = APIRouter(prefix="/api/auth", tags=["auth"])
acesso_log = logging.getLogger("datavision.access")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Throttle simples por IP (anti brute-force / amplificação de CPU do PBKDF2).
# Janela deslizante em memória — suficiente por processo; ajuste no proxy p/ mais.
import os as _os

_TENTATIVAS: dict[str, list[float]] = {}
_THROTTLE_MAX = int(_os.getenv("DV_AUTH_THROTTLE_MAX", "12"))   # tentativas por janela
_THROTTLE_JANELA_SEG = float(_os.getenv("DV_AUTH_THROTTLE_JANELA_SEG", "60"))


def _throttle(request: Request) -> None:
    import time as _t
    ip = request.client.host if request.client else "?"
    agora = _t.monotonic()
    hist = [t for t in _TENTATIVAS.get(ip, []) if agora - t < _THROTTLE_JANELA_SEG]
    if len(hist) >= _THROTTLE_MAX:
        raise HTTPException(status_code=429, detail="muitas tentativas — aguarde um minuto")
    hist.append(agora)
    _TENTATIVAS[ip] = hist
    if len(_TENTATIVAS) > 10_000:                      # teto de memória
        _TENTATIVAS.clear()


def _registrar_acesso(db: Session, request: Request, action: str,
                      email: str | None, tenant_id: int | None, detail: str = "") -> None:
    ip = request.client.host if request.client else None
    ua = (request.headers.get("user-agent") or "")[:256]
    db.add(AccessLog(tenant_id=tenant_id, email=email, action=action, ip=ip,
                     user_agent=ua, detail=detail or None))
    db.commit()
    acesso_log.info("acesso action=%s email=%s tenant=%s ip=%s", action, email, tenant_id, ip)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class Cadastro(BaseModel):
    empresa: str
    email: str
    senha: str
    nome: str = ""


class Login(BaseModel):
    email: str
    senha: str


def _valida_email(email: str) -> str:
    email = email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="e-mail inválido")
    return email


def _slug(nome: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", nome.lower()).strip("-")[:40] or "empresa"
    return f"{base}-{secrets.token_hex(3)}"


def _token_resposta(db: Session, user: User) -> dict:
    tenant = db.get(Tenant, user.tenant_id)
    return {
        "token": auth.gerar_token(user.id),
        "usuario": {"id": user.id, "email": user.email, "nome": user.name, "role": user.role},
        "empresa": {"key": tenant.key, "nome": tenant.name, "webhook_key": tenant.webhook_key},
    }


@router.post("/signup")
def cadastrar(body: Cadastro, request: Request, db: Session = Depends(get_db)):
    _throttle(request)
    email = _valida_email(body.email)
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=409, detail="e-mail já cadastrado")
    try:
        senha_hash = auth.hash_senha(body.senha)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not body.empresa.strip():
        raise HTTPException(status_code=422, detail="informe o nome da empresa")

    tenant = Tenant(
        key=_slug(body.empresa), name=body.empresa.strip(),
        webhook_key=secrets.token_urlsafe(24), portal_key=secrets.token_urlsafe(24),
    )
    db.add(tenant)
    db.flush()
    db.add(PolicyVersion(tenant_id=tenant.id, version=1, config=POLITICA_DEFAULT,
                         author="cadastro", active=True))
    user = User(tenant_id=tenant.id, email=email, password_hash=senha_hash,
                name=body.nome.strip(), role="admin")
    db.add(user)
    db.commit()
    _registrar_acesso(db, request, "cadastro", email, tenant.id, detail=body.empresa.strip())
    return _token_resposta(db, user)


@router.post("/login")
def login(body: Login, request: Request, db: Session = Depends(get_db)):
    _throttle(request)
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not user.active or not auth.conferir_senha(body.senha, user.password_hash):
        _registrar_acesso(db, request, "login_falha", email, user.tenant_id if user else None)
        raise HTTPException(status_code=401, detail="e-mail ou senha inválidos")
    tenant = db.get(Tenant, user.tenant_id)
    if tenant is None or not tenant.active:
        _registrar_acesso(db, request, "login_falha", email, user.tenant_id, detail="empresa suspensa")
        raise HTTPException(status_code=403, detail="empresa suspensa — fale com a DataVision")
    _registrar_acesso(db, request, "login_ok", email, user.tenant_id)
    return _token_resposta(db, user)


@router.get("/me")
def me(db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    from .portal import usuario_por_token   # reusa a resolução do portal
    user = usuario_por_token(db, authorization)
    if user is None:
        raise HTTPException(status_code=401, detail="não autenticado")
    resp = _token_resposta(db, user)
    resp.pop("token", None)                 # /me não re-emite token (token roubado não se renova aqui)
    return resp
