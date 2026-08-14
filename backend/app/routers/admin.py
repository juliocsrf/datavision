"""Painel da PLATAFORMA (superadmin): gestão de empresas, setups e faturamento.

Só o papel `superadmin` acessa. É aqui — e apenas aqui — que preços são
definidos (governança de cobrança: o cliente nunca edita o próprio preço)."""
from __future__ import annotations

import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth as auth_mod
from ..db import SessionLocal
from ..models import (Audit, Caso, PolicyVersion, Tenant, UsageCounter, User)
from ..policy import POLITICA_DEFAULT

router = APIRouter(prefix="/api/admin", tags=["admin"])


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_superadmin(db: Session = Depends(get_db),
                   authorization: str | None = Header(default=None)) -> User:
    from .portal import usuario_por_token
    user = usuario_por_token(db, authorization)
    if user is None or user.role != "superadmin":
        raise HTTPException(status_code=403, detail="acesso restrito à administração da plataforma")
    return user


def _preco(tenant: Tenant, modelo: str) -> float:
    try:
        return float((tenant.precos_modelo or {}).get(modelo, tenant.preco_analise_brl or 0.0))
    except (TypeError, ValueError):
        return tenant.preco_analise_brl or 0.0


def _uso_do_mes(db: Session, mes: str) -> dict[int, list[UsageCounter]]:
    por_tenant: dict[int, list[UsageCounter]] = {}
    for uc in db.scalars(select(UsageCounter).where(UsageCounter.ano_mes == mes)).all():
        por_tenant.setdefault(uc.tenant_id, []).append(uc)
    return por_tenant


@router.get("/visao")
def visao(admin: User = Depends(get_superadmin), db: Session = Depends(get_db),
          mes: str | None = None):
    """Visão de gestão: empresas cadastradas, consumo, faturamento do mês e PREVISTO.
    Previsão pró-rata: (valor até agora / dias corridos) × dias do mês."""
    agora = datetime.utcnow()
    mes = mes or agora.strftime("%Y-%m")
    uso = _uso_do_mes(db, mes)
    tenants = db.scalars(select(Tenant).order_by(Tenant.created_at)).all()
    usuarios_por_tenant = dict(db.execute(
        select(User.tenant_id, func.count(User.id)).group_by(User.tenant_id)).all())

    # fator de projeção (só faz sentido no mês corrente)
    import calendar
    if mes == agora.strftime("%Y-%m"):
        dias_mes = calendar.monthrange(agora.year, agora.month)[1]
        fator = dias_mes / max(agora.day, 1)
    else:
        fator = 1.0

    empresas, tot_analises, tot_valor = [], 0, 0.0
    for t in tenants:
        linhas = uso.get(t.id, [])
        analises = sum(l.analises for l in linhas)
        valor = round(sum(l.analises * _preco(t, l.modelo) for l in linhas), 2)
        ultima = max((l.ultima_em for l in linhas if l.ultima_em), default=None)
        tot_analises += analises
        tot_valor += valor
        empresas.append({
            "id": t.id, "key": t.key, "nome": t.name,
            "ativa": t.active, "criada_em": t.created_at.isoformat(),
            "usuarios": int(usuarios_por_tenant.get(t.id, 0)),
            "veiculos_ativos": len({l.imei for l in linhas}),
            "analises_mes": analises,
            "valor_mes_brl": valor,
            "previsto_mes_brl": round(valor * fator, 2),
            "preco_padrao_brl": t.preco_analise_brl or 0.0,
            "precos_modelo": t.precos_modelo or {},
            "tem_yuv": bool(t.yuv_api_base or t.yuv_api_token),
            "ultima_analise": ultima.isoformat() if ultima else None,
        })

    return {
        "mes": mes,
        "empresas_total": len(tenants),
        "empresas_ativas": sum(1 for t in tenants if t.active),
        "analises_mes": tot_analises,
        "valor_mes_brl": round(tot_valor, 2),
        "previsto_mes_brl": round(tot_valor * fator, 2),
        "empresas": sorted(empresas, key=lambda e: -e["valor_mes_brl"]),
    }


class NovaEmpresa(BaseModel):
    nome: str
    email_admin: str
    senha: str | None = None                 # None → senha temporária gerada
    preco_analise_brl: float = 0.0
    precos_modelo: dict = {}


class SetupEmpresa(BaseModel):
    nome: str | None = None
    ativa: bool | None = None
    preco_analise_brl: float | None = None
    precos_modelo: dict | None = None
    yuv_api_base: str | None = None
    yuv_api_token: str | None = None         # "" limpa; None mantém


def _slug(nome: str) -> str:
    import re
    base = re.sub(r"[^a-z0-9]+", "-", nome.lower()).strip("-")[:40] or "empresa"
    return f"{base}-{secrets.token_hex(3)}"


def _precos_limpos(precos: dict | None) -> dict:
    limpos: dict = {}
    for k, v in (precos or {}).items():
        try:
            limpos[str(k)] = max(0.0, float(v))
        except (TypeError, ValueError):
            continue
    return limpos


@router.post("/empresas")
def criar_empresa(body: NovaEmpresa, admin: User = Depends(get_superadmin),
                  db: Session = Depends(get_db)):
    """Cadastro direto pela plataforma: empresa + admin (senha temporária) + preços."""
    email = body.email_admin.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=422, detail="e-mail do admin inválido")
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=409, detail="e-mail já cadastrado")
    if not body.nome.strip():
        raise HTTPException(status_code=422, detail="informe o nome da empresa")
    senha = body.senha or secrets.token_urlsafe(9)
    try:
        senha_hash = auth_mod.hash_senha(senha)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    tenant = Tenant(key=_slug(body.nome), name=body.nome.strip(),
                    webhook_key=secrets.token_urlsafe(24), portal_key=secrets.token_urlsafe(24),
                    preco_analise_brl=max(0.0, float(body.preco_analise_brl or 0.0)),
                    precos_modelo=_precos_limpos(body.precos_modelo))
    db.add(tenant)
    db.flush()
    db.add(PolicyVersion(tenant_id=tenant.id, version=1, config=POLITICA_DEFAULT,
                         author=f"plataforma:{admin.email}", active=True))
    db.add(User(tenant_id=tenant.id, email=email, password_hash=senha_hash,
                name="", role="admin"))
    db.add(Audit(tenant_id=tenant.id, actor=admin.email, action="plataforma.criar_empresa",
                 detail={"nome": tenant.name}))
    db.commit()
    return {
        "ok": True, "id": tenant.id, "key": tenant.key, "nome": tenant.name,
        "webhook_url": f"/yuv/{tenant.webhook_key}",
        "admin_email": email,
        "senha_temporaria": None if body.senha else senha,   # mostrada UMA vez
    }


@router.put("/empresas/{tenant_id}")
def setup_empresa(tenant_id: int, body: SetupEmpresa,
                  admin: User = Depends(get_superadmin), db: Session = Depends(get_db)):
    """Setup pela plataforma: nome, preços (só aqui!), conexão YUV e suspensão."""
    t = db.get(Tenant, tenant_id)
    if t is None:
        raise HTTPException(status_code=404)
    if body.nome is not None and body.nome.strip():
        t.name = body.nome.strip()
    if body.ativa is not None:
        t.active = bool(body.ativa)
    if body.preco_analise_brl is not None:
        t.preco_analise_brl = max(0.0, float(body.preco_analise_brl))
    if body.precos_modelo is not None:
        t.precos_modelo = _precos_limpos(body.precos_modelo)
    if body.yuv_api_base is not None:
        t.yuv_api_base = body.yuv_api_base.strip() or None
    if body.yuv_api_token is not None:
        t.yuv_api_token = body.yuv_api_token.strip() or None
    db.add(Audit(tenant_id=t.id, actor=admin.email, action="plataforma.setup_empresa",
                 detail={"campos": [k for k, v in body.model_dump().items() if v is not None]}))
    db.commit()
    return {"ok": True, "id": t.id, "ativa": t.active,
            "preco_analise_brl": t.preco_analise_brl, "precos_modelo": t.precos_modelo or {}}
