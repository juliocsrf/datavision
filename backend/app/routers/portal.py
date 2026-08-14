"""API interna do portal (camada 5 da arquitetura) — autenticada por X-Portal-Key."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..db import SessionLocal
from ..models import (V_CONFIRMADO, V_INCERTO, V_REJEITADO, VIS_FEED,
                      VIS_REVISAO, VIS_SUPRIMIDO, AccessLog, Audit, Automation,
                      AutomationDelivery, Caso, CasoTimeline, IngestLog, Media,
                      ModelVersion, Notification, PolicyVersion, ResultDelivery,
                      Review, Tenant, UsageCounter, User)
from ..policy import DETECCOES_EPI, _DET_DEFAULT, _det_subset, get_active_policy
from .. import auth, automations, crypto, learning, monitoring, security

router = APIRouter(prefix="/api/portal", tags=["portal"])


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def usuario_por_token(db: Session, authorization: str | None) -> User | None:
    """Resolve o usuário a partir do header Authorization: Bearer <token>."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    uid = auth.validar_token(authorization.split(" ", 1)[1].strip())
    if uid is None:
        return None
    user = db.get(User, uid)
    return user if (user and user.active) else None


def get_tenant(db: Session = Depends(get_db),
               authorization: str | None = Header(default=None),
               x_portal_key: str | None = Header(default=None)) -> Tenant:
    """Autentica por token de sessão (login) OU por X-Portal-Key (chave por tenant,
    para integrações máquina-a-máquina). Nunca injeta credencial automaticamente."""
    user = usuario_por_token(db, authorization)
    tenant = None
    if user is not None:
        tenant = db.get(Tenant, user.tenant_id)
    elif x_portal_key:
        tenant = db.scalar(select(Tenant).where(Tenant.portal_key == x_portal_key))
    if tenant is None:
        raise HTTPException(status_code=401, detail="não autenticado")
    if not tenant.active:
        raise HTTPException(status_code=403, detail="empresa suspensa — fale com a DataVision")
    return tenant


def get_current_user(db: Session = Depends(get_db),
                     authorization: str | None = Header(default=None)) -> User:
    user = usuario_por_token(db, authorization)
    if user is None:
        raise HTTPException(status_code=401, detail="não autenticado")
    return user


def _caso_resumo(c: Caso) -> dict:
    from ..policy import ALARMES_YUV
    return {
        "id": c.id, "imei": c.imei, "placa": c.license_plate, "motorista": c.driver_name,
        "alerta_camera": {"id": c.trigger_alarm_type_id,
                          "nome": ALARMES_YUV.get(c.trigger_alarm_type_id,
                                                  f"tipo {c.trigger_alarm_type_id}")},
        "camera": c.camera_model, "deteccoes": c.detections, "status": c.status,
        "veredito": c.verdict, "visibilidade": c.visibility, "confianca": c.confidence,
        "gate_time": c.gate_time.isoformat() if c.gate_time else None,
        "criado_em": c.created_at.isoformat(),
        "analisado_em": c.analyzed_at.isoformat() if c.analyzed_at else None,
        "custo_brl": c.cost_brl, "modelo": f"{c.model_key} {c.model_version}" if c.model_key else None,
        "resultados": c.results or [],
        "revisao": c.review_decision,
        "auditoria": bool(c.is_audit_sample),
    }


@router.get("/me")
def me(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db),
       authorization: str | None = Header(default=None)):
    user = usuario_por_token(db, authorization)
    return {
        "tenant": tenant.key, "nome": tenant.name,
        "usuario": {"email": user.email, "nome": user.name, "role": user.role} if user else None,
        "deteccoes_catalogo": {k: v["rotulo"] for k, v in DETECCOES_EPI.items()},
    }


# ------------------------------ empresa / conexão YUV ----------------------- #
def _mascarar(token: str | None) -> str | None:
    if not token:
        return None
    return ("•" * 6) + token[-4:] if len(token) > 4 else "••••••"


class EmpresaIn(BaseModel):
    """Setup que o PRÓPRIO cliente pode editar. Preços NÃO entram aqui —
    são definidos apenas pela plataforma (painel admin), senão o cliente
    zeraria a própria fatura (governança de cobrança)."""
    nome: str | None = None
    yuv_api_base: str | None = None
    yuv_api_token: str | None = None            # None mantém; "" limpa


@router.get("/empresa")
def obter_empresa(tenant: Tenant = Depends(get_tenant)):
    return {
        "key": tenant.key, "nome": tenant.name,
        "webhook_url": f"/yuv/{tenant.webhook_key}",     # onde a YUV faz o Data Push
        "yuv_api_base": tenant.yuv_api_base,
        "yuv_api_token_mascarado": _mascarar(tenant.yuv_api_token),
        "tem_yuv_token": bool(tenant.yuv_api_token),
        "preco_analise_brl": tenant.preco_analise_brl,
        "precos_modelo": tenant.precos_modelo or {},
    }


@router.put("/empresa")
def atualizar_empresa(body: EmpresaIn, tenant: Tenant = Depends(get_tenant),
                      user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.nome is not None and body.nome.strip():
        tenant.name = body.nome.strip()
    if body.yuv_api_base is not None:
        tenant.yuv_api_base = body.yuv_api_base.strip() or None
    if body.yuv_api_token is not None:               # "" limpa; ausente mantém
        tenant.yuv_api_token = body.yuv_api_token.strip() or None
    db.add(Audit(tenant_id=tenant.id, actor=user.email, action="empresa.atualizar",
                 detail={"campos": [k for k, v in body.model_dump().items() if v is not None]}))
    db.commit()
    return obter_empresa(tenant)


# --------------------- faturamento (veículo × modelo) ----------------------- #
def _preco_do_modelo(tenant: Tenant, modelo: str) -> float:
    """Preço por análise do modelo; cai no preço padrão se não houver específico."""
    try:
        return float((tenant.precos_modelo or {}).get(modelo, tenant.preco_analise_brl or 0.0))
    except (TypeError, ValueError):
        return tenant.preco_analise_brl or 0.0


@router.get("/faturamento")
def faturamento(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db),
                mes: str | None = None):
    """Cobrança por VEÍCULO (IMEI) × MODELO: análises no mês e valor por preço de
    cada modelo (dms/epi/personalizado). `mes` = 'YYYY-MM' (default: corrente, UTC)."""
    mes = mes or datetime.utcnow().strftime("%Y-%m")
    linhas = db.scalars(select(UsageCounter).where(
        UsageCounter.tenant_id == tenant.id, UsageCounter.ano_mes == mes)
        .order_by(UsageCounter.imei, UsageCounter.modelo)).all()
    meses = db.scalars(select(UsageCounter.ano_mes).where(UsageCounter.tenant_id == tenant.id)
                       .distinct().order_by(UsageCounter.ano_mes.desc())).all()

    detalhes, por_imei, por_modelo = [], {}, {}
    valor_total = 0.0
    for l in linhas:
        preco = _preco_do_modelo(tenant, l.modelo)
        valor = round(l.analises * preco, 4)
        valor_total += valor
        detalhes.append({"imei": l.imei, "modelo": l.modelo, "analises": l.analises,
                         "preco_brl": preco, "valor_brl": round(valor, 2),
                         "ultima_em": l.ultima_em.isoformat() if l.ultima_em else None})
        vi = por_imei.setdefault(l.imei, {"imei": l.imei, "analises": 0, "valor_brl": 0.0,
                                          "modelos": [], "ultima_em": None})
        vi["analises"] += l.analises
        vi["valor_brl"] = round(vi["valor_brl"] + valor, 2)
        vi["modelos"].append(l.modelo)
        if l.ultima_em and (vi["ultima_em"] is None or l.ultima_em.isoformat() > vi["ultima_em"]):
            vi["ultima_em"] = l.ultima_em.isoformat()
        vm = por_modelo.setdefault(l.modelo, {"modelo": l.modelo, "analises": 0,
                                              "veiculos": 0, "valor_brl": 0.0,
                                              "preco_brl": preco})
        vm["analises"] += l.analises
        vm["veiculos"] += 1
        vm["valor_brl"] = round(vm["valor_brl"] + valor, 2)

    return {
        "mes": mes,
        "meses_disponiveis": list(meses),
        "imeis_ativos": len(por_imei),
        "total_analises": sum(l.analises for l in linhas),
        "preco_analise_brl": tenant.preco_analise_brl or 0.0,
        "precos_modelo": tenant.precos_modelo or {},
        "valor_total_brl": round(valor_total, 2),
        "por_modelo": sorted(por_modelo.values(), key=lambda x: -x["valor_brl"]),
        "por_imei": sorted(por_imei.values(), key=lambda x: -x["analises"]),
        "detalhes": detalhes,
    }


@router.get("/monitoramento")
def monitoramento(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Saúde do serviço + operação da empresa + log de acesso recente (admin)."""
    acessos = db.scalars(select(AccessLog).where(AccessLog.tenant_id == tenant.id)
                         .order_by(AccessLog.created_at.desc()).limit(30)).all()
    return {
        "servico": monitoring.status_servico(db, tenant.id),
        "acessos": [{
            "action": a.action, "email": a.email, "ip": a.ip,
            "em": a.created_at.isoformat(), "detalhe": a.detail,
        } for a in acessos],
    }


@router.get("/casos")
def listar_casos(
    tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db),
    visibilidade: str = Query(default="feed"), deteccao: str | None = None,
    veredito: str | None = None, q: str | None = None, limite: int = 100,
):
    limite = max(1, min(limite, 500))                 # teto anti-abuso
    stmt = select(Caso).where(Caso.tenant_id == tenant.id).order_by(Caso.created_at.desc()).limit(limite)
    if visibilidade != "todos":
        stmt = stmt.where(Caso.visibility == visibilidade)
    if veredito:
        stmt = stmt.where(Caso.verdict == veredito)
    casos = db.scalars(stmt).all()
    if deteccao:
        casos = [c for c in casos if deteccao in (c.detections or [])]
    if q:
        ql = q.lower()
        casos = [c for c in casos if ql in (c.license_plate or "").lower()
                 or ql in c.imei or ql in (c.driver_name or "").lower()]
    return [_caso_resumo(c) for c in casos]


@router.get("/casos/{caso_id}")
def detalhe_caso(caso_id: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    caso = db.get(Caso, caso_id)
    if caso is None or caso.tenant_id != tenant.id:
        raise HTTPException(status_code=404)
    tl = db.scalars(select(CasoTimeline).where(CasoTimeline.caso_id == caso.id)
                    .order_by(CasoTimeline.ts)).all()
    notifs = db.scalars(select(Notification).where(Notification.caso_id == caso.id)).all()
    return {
        **_caso_resumo(caso),
        "gps": {"lat": caso.gps_lat, "lng": caso.gps_lng, "speed": caso.speed},
        "tokens": {"in": caso.tokens_in, "out": caso.tokens_out},
        "latencia_ms": sum(f.get("latencia_ms", 0) for f in (caso.fases or [])),
        "fases": caso.fases or [],
        "politica_versao": caso.policy_version,
        # URLs assinadas: <img>/<video> do navegador não mandam o header Authorization,
        # então a evidência é servida por token temporário na própria URL (C3).
        "grid_url": _grid_url_assinada(caso),
        "amostra_url": _amostra_url_assinada(caso),
        "midias": [{"id": m.id, "arquivo": m.file_name, "canal": m.channel, "tipo": m.kind,
                    "status": m.status, "url": _midia_url_assinada(m)} for m in caso.medias],
        "alarmes_agregados": len(caso.alarms),
        "timeline": [{"ts": t.ts.isoformat(), "label": t.label, "detalhe": t.detail} for t in tl],
        "notificacoes": [{"assunto": n.subject, "status": n.status,
                          "em": n.created_at.isoformat()} for n in notifs],
    }


def _grid_url_assinada(caso: Caso) -> str | None:
    if not caso.grid_path:
        return None
    if config.AUTH_SECRET:
        return f"/api/portal/evidencia/{caso.id}/grade?t={auth.gerar_token_evidencia(caso.id, ttl_h=24)}"
    return f"/api/portal/casos/{caso.id}/grade"


def _amostra_url_assinada(caso: Caso) -> str | None:
    """Evidência para DOWNLOAD: a grade com as caixas da detecção pintadas."""
    if not caso.grid_path:
        return None
    if config.AUTH_SECRET:
        return f"/api/portal/evidencia/{caso.id}/amostra?t={auth.gerar_token_evidencia(caso.id, ttl_h=24)}"
    return f"/api/portal/casos/{caso.id}/amostra"


def _midia_url_assinada(m: Media) -> str:
    if config.AUTH_SECRET:
        return f"/api/portal/evidencia/midia/{m.id}?t={auth.gerar_token_midia(m.id)}"
    return f"/api/portal/midias/{m.id}"


@router.get("/casos/{caso_id}/amostra")
def amostra_do_caso(caso_id: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    caso = db.get(Caso, caso_id)
    if caso is None or caso.tenant_id != tenant.id or not caso.grid_path:
        raise HTTPException(status_code=404)
    from .. import pipeline
    p = pipeline.gerar_amostra(caso)
    if not p or not p.exists():
        raise HTTPException(status_code=404)
    return FileResponse(p, media_type="image/jpeg", filename=f"caso-{caso.id}-evidencia.jpg")


@router.get("/evidencia/{caso_id}/amostra")
def amostra_por_token(caso_id: int, t: str, db: Session = Depends(get_db)):
    """Download da evidência anotada (grade + caixas) via URL assinada — o botão
    'Evidência' do portal usa esta rota (Content-Disposition força o download)."""
    if auth.validar_token_evidencia(t) != caso_id:
        raise HTTPException(status_code=403, detail="token de evidência inválido ou expirado")
    caso = db.get(Caso, caso_id)
    if caso is None or not caso.grid_path:
        raise HTTPException(status_code=404)
    from .. import pipeline
    p = pipeline.gerar_amostra(caso)
    if not p or not p.exists():
        raise HTTPException(status_code=404)
    return FileResponse(p, media_type="image/jpeg", filename=f"caso-{caso_id}-evidencia.jpg")


@router.get("/casos/{caso_id}/grade")
def grade_do_caso(caso_id: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    caso = db.get(Caso, caso_id)
    if caso is None or caso.tenant_id != tenant.id or not caso.grid_path:
        raise HTTPException(status_code=404)
    return FileResponse(caso.grid_path, media_type="image/jpeg")


@router.get("/evidencia/{caso_id}/grade")
def grade_por_token(caso_id: int, t: str, db: Session = Depends(get_db)):
    """Evidência via URL assinada (token temporário) — usada pelo portal (<img> não
    manda headers) e pela YUV/automação. O token amarra o caso e expira."""
    if auth.validar_token_evidencia(t) != caso_id:
        raise HTTPException(status_code=403, detail="token de evidência inválido ou expirado")
    caso = db.get(Caso, caso_id)
    if caso is None or not caso.grid_path:
        raise HTTPException(status_code=404)
    return FileResponse(caso.grid_path, media_type="image/jpeg")


@router.get("/evidencia/midia/{media_id}")
def midia_por_token(media_id: int, t: str, db: Session = Depends(get_db)):
    """Mídia (vídeo/foto) via URL assinada — mesmo racional da grade."""
    if auth.validar_token_midia(t) != media_id:
        raise HTTPException(status_code=403, detail="token de mídia inválido ou expirado")
    m = db.get(Media, media_id)
    if m is None or not m.local_path:
        raise HTTPException(status_code=404)
    tipo = "video/mp4" if m.kind == "video" else "image/jpeg"
    return FileResponse(m.local_path, media_type=tipo)


@router.get("/midias/{media_id}")
def servir_midia(media_id: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    m = db.get(Media, media_id)
    if m is None or m.tenant_id != tenant.id or not m.local_path:
        raise HTTPException(status_code=404)
    tipo = "video/mp4" if m.kind == "video" else "image/jpeg"
    return FileResponse(m.local_path, media_type=tipo)


# ------------------------------ regras (US-13) ------------------------------ #
class NovaPolitica(BaseModel):
    config: dict
    autor: str = "portal"
    grupo: str | None = None      # ao editar as detecções de um grupo específico


@router.get("/regras")
def obter_regras(tenant: Tenant = Depends(get_tenant), grupo: str | None = None,
                 db: Session = Depends(get_db)):
    pv = get_active_policy(db, tenant.id)
    cfg = pv.config if pv else {"grupos": []}
    grupos = _grupos_da_config(cfg)
    alvo = next((g for g in grupos if g.get("nome") == grupo), None) or \
        next((g for g in grupos if g.get("default")), grupos[0] if grupos else {"deteccoes": {}})
    historico = db.scalars(select(PolicyVersion).where(PolicyVersion.tenant_id == tenant.id)
                           .order_by(PolicyVersion.version.desc()).limit(10)).all()
    return {
        "versao": pv.version if pv else None,
        "grupo_atual": alvo.get("nome"),
        "grupos": [g.get("nome") for g in grupos],
        "config": {"deteccoes": alvo.get("deteccoes", {}), "teto_custo_mes_brl": cfg.get("teto_custo_mes_brl")},
        "catalogo": DETECCOES_EPI,
        "historico": [{"versao": p.version, "autor": p.author, "em": p.created_at.isoformat(),
                       "ativa": p.active} for p in historico],
    }


def _grupos_da_config(cfg: dict) -> list[dict]:
    if cfg.get("grupos"):
        return cfg["grupos"]
    return [{"nome": "Padrão", "default": True, "imeis": [], "deteccoes": cfg.get("deteccoes", {})}]


def _publicar_policy(db: Session, tenant: Tenant, config: dict, autor: str, acao: str) -> int:
    atual = get_active_policy(db, tenant.id)
    if atual:
        atual.active = False
    nova = PolicyVersion(tenant_id=tenant.id, version=(atual.version + 1 if atual else 1),
                         config=config, author=autor, active=True)
    db.add(nova)
    db.add(Audit(tenant_id=tenant.id, actor=autor, action=acao, detail={"versao": nova.version}))
    db.commit()
    return nova.version


@router.post("/regras")
def publicar_regras(body: NovaPolitica, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    import copy
    # shape antigo {deteccoes}: edita as detecções do grupo alvo, preserva o resto
    if "grupos" not in body.config and "deteccoes" in body.config:
        pv = get_active_policy(db, tenant.id)
        cfg = copy.deepcopy(pv.config) if pv else copy.deepcopy(_POLITICA_VAZIA)
        grupos = _grupos_da_config(cfg)
        alvo = next((g for g in grupos if g.get("nome") == body.grupo), None) or \
            next((g for g in grupos if g.get("default")), grupos[0])
        alvo["deteccoes"] = body.config["deteccoes"]
        cfg["grupos"] = grupos
        config = cfg
    else:
        config = body.config
    grupos = config.get("grupos")
    if not grupos:
        raise HTTPException(status_code=422, detail="config precisa de 'grupos'")
    imeis_vistos: set[str] = set()
    for g in grupos:
        for key in (g.get("deteccoes") or {}):
            if key not in DETECCOES_EPI:
                raise HTTPException(status_code=422, detail=f"detecção desconhecida: {key}")
        for imei in (g.get("imeis") or []):
            if imei in imeis_vistos:
                raise HTTPException(status_code=422, detail=f"IMEI {imei} está em mais de um grupo")
            imeis_vistos.add(imei)
    versao = _publicar_policy(db, tenant, config, body.autor, "regras.publicar")
    return {"ok": True, "versao": versao}


_POLITICA_VAZIA = {"grupos": [{"nome": "Padrão", "default": True, "imeis": [], "deteccoes": {}}]}


# ------------------------------ grupos de detecção -------------------------- #
@router.get("/grupos")
def listar_grupos(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    pv = get_active_policy(db, tenant.id)
    cfg = pv.config if pv else {"grupos": []}
    grupos = _grupos_da_config(cfg)
    # modelos que podem ser vinculados a um grupo (projeto especial): último de cada key
    vistos: dict[str, dict] = {}
    for m in db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc())):
        vistos.setdefault(m.key, {"key": m.key, "versao": m.version, "etapa": m.stage,
                                  "status": m.status, "deteccoes": m.detection_scope})
    from ..policy import ALARMES_YUV
    from ..policy import somente_imeis_cadastrados as _somente
    return {
        "versao": pv.version if pv else None,
        "catalogo": DETECCOES_EPI,
        "catalogo_alarmes": ALARMES_YUV,
        "somente_imeis_cadastrados": _somente(cfg),
        "modelos_disponiveis": list(vistos.values()),
        "grupos": [{
            "nome": g.get("nome", "—"),
            "default": bool(g.get("default")),
            "imeis": g.get("imeis") or [],
            "canais": g.get("canais") or {},
            "alarmes": g.get("alarmes") or [],
            "modelo": g.get("modelo") or None,
            "deteccoes_ativas": [k for k, d in (g.get("deteccoes") or {}).items() if d.get("ativa")],
        } for g in grupos],
    }


class AtribuirImei(BaseModel):
    imei: str
    grupo: str            # nome do grupo destino
    canais: list[int] | None = None   # canais de câmera a validar (vazio/None = todos)
    autor: str = "portal"


@router.post("/grupos/atribuir-imei")
def atribuir_imei(body: AtribuirImei, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    pv = get_active_policy(db, tenant.id)
    if pv is None:
        raise HTTPException(status_code=404, detail="sem política ativa")
    import copy
    cfg = copy.deepcopy(pv.config)
    grupos = _grupos_da_config(cfg)
    if not any(g.get("nome") == body.grupo for g in grupos):
        raise HTTPException(status_code=404, detail=f"grupo '{body.grupo}' não existe")
    for g in grupos:                                   # remove o IMEI de qualquer grupo
        g["imeis"] = [i for i in (g.get("imeis") or []) if i != body.imei]
        if body.imei in (g.get("canais") or {}):
            del g["canais"][body.imei]
    for g in grupos:
        if g.get("nome") == body.grupo:
            g["imeis"].append(body.imei)
            if body.canais:                            # canais liberados p/ validação (vazio = todos)
                g.setdefault("canais", {})[body.imei] = [int(c) for c in body.canais]
    cfg["grupos"] = grupos
    versao = _publicar_policy(db, tenant, cfg, body.autor, "grupos.atribuir_imei")
    return {"ok": True, "versao": versao, "imei": body.imei, "grupo": body.grupo,
            "canais": body.canais or "todos"}


class VincularModelo(BaseModel):
    grupo: str                       # nome do grupo
    modelo: str | None = None        # ModelVersion.key; None/"" desvincula (usa default)
    autor: str = "portal"


@router.post("/grupos/atribuir-modelo")
def atribuir_modelo(body: VincularModelo, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Vincula um modelo treinado (projeto especial) ao grupo de IMEIs. O pipeline
    passa a usar os params/few-shot desse modelo para os IMEIs do grupo."""
    pv = get_active_policy(db, tenant.id)
    if pv is None:
        raise HTTPException(status_code=404, detail="sem política ativa")
    if body.modelo and db.scalar(select(ModelVersion).where(ModelVersion.key == body.modelo)) is None:
        raise HTTPException(status_code=404, detail=f"modelo '{body.modelo}' não existe no catálogo")
    import copy
    cfg = copy.deepcopy(pv.config)
    grupos = _grupos_da_config(cfg)
    alvo = next((g for g in grupos if g.get("nome") == body.grupo), None)
    if alvo is None:
        raise HTTPException(status_code=404, detail=f"grupo '{body.grupo}' não existe")
    alvo["modelo"] = body.modelo or None
    cfg["grupos"] = grupos
    versao = _publicar_policy(db, tenant, cfg, body.autor, "grupos.atribuir_modelo")
    return {"ok": True, "versao": versao, "grupo": body.grupo, "modelo": alvo["modelo"]}


class SomenteCadastrados(BaseModel):
    ligado: bool
    autor: str = "portal"


@router.post("/grupos/somente-cadastrados")
def alternar_somente_cadastrados(body: SomenteCadastrados, tenant: Tenant = Depends(get_tenant),
                                 db: Session = Depends(get_db)):
    """Ligado: a YUV manda a frota toda, mas só IMEIs listados em algum grupo geram
    caso/análise — o resto é arquivado sem custo."""
    cfg, _ = _cfg_grupos(db, tenant)
    cfg["somente_imeis_cadastrados"] = bool(body.ligado)
    versao = _publicar_policy(db, tenant, cfg, body.autor, "grupos.somente_cadastrados")
    return {"ok": True, "versao": versao, "somente_imeis_cadastrados": cfg["somente_imeis_cadastrados"]}


class NovoGrupo(BaseModel):
    nome: str
    deteccoes: list[str]              # chaves do catálogo (capacete, celular, …)
    alarmes: list[int] | None = None  # alarmTypeId da YUV analisados (vazio = gatilhos por detecção)
    autor: str = "portal"


class EditarGrupo(BaseModel):
    nome: str                         # nome atual (identificador)
    novo_nome: str | None = None
    deteccoes: list[str] | None = None
    alarmes: list[int] | None = None  # None mantém; [] limpa (volta aos gatilhos por detecção)
    autor: str = "portal"


def _cfg_grupos(db: Session, tenant: Tenant):
    pv = get_active_policy(db, tenant.id)
    if pv is None:
        raise HTTPException(status_code=404, detail="sem política ativa")
    import copy
    cfg = copy.deepcopy(pv.config)
    return cfg, _grupos_da_config(cfg)


@router.post("/grupos")
def criar_grupo(body: NovoGrupo, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Cria um grupo com um nome e o conjunto de detecções desejado."""
    nome = body.nome.strip()
    if not nome:
        raise HTTPException(status_code=400, detail="informe um nome para o grupo")
    chaves = [k for k in body.deteccoes if k in DETECCOES_EPI]
    if not chaves:
        raise HTTPException(status_code=400, detail="selecione ao menos uma detecção válida")
    cfg, grupos = _cfg_grupos(db, tenant)
    if any((g.get("nome") or "").strip().lower() == nome.lower() for g in grupos):
        raise HTTPException(status_code=409, detail=f"já existe um grupo chamado '{nome}'")
    grupos.append({"nome": nome, "default": False, "imeis": [], "modelo": None,
                   "alarmes": [int(a) for a in (body.alarmes or [])],
                   "deteccoes": _det_subset(chaves)})
    cfg["grupos"] = grupos
    versao = _publicar_policy(db, tenant, cfg, body.autor, "grupos.criar")
    return {"ok": True, "versao": versao, "nome": nome, "deteccoes": chaves}


@router.post("/grupos/editar")
def editar_grupo(body: EditarGrupo, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Renomeia o grupo e/ou troca quais detecções ele roda. Preserva os ajustes
    finos feitos em Regras para as detecções que permanecem, além de IMEIs e modelo."""
    cfg, grupos = _cfg_grupos(db, tenant)
    alvo = next((g for g in grupos if g.get("nome") == body.nome), None)
    if alvo is None:
        raise HTTPException(status_code=404, detail=f"grupo '{body.nome}' não existe")
    if body.novo_nome is not None:
        novo = body.novo_nome.strip()
        if not novo:
            raise HTTPException(status_code=400, detail="novo nome não pode ser vazio")
        if novo != body.nome and any((g.get("nome") or "") == novo for g in grupos):
            raise HTTPException(status_code=409, detail=f"já existe um grupo chamado '{novo}'")
        alvo["nome"] = novo
    if body.alarmes is not None:                       # [] limpa → volta gatilhos por detecção
        alvo["alarmes"] = [int(a) for a in body.alarmes]
    if body.deteccoes is not None:
        chaves = [k for k in body.deteccoes if k in DETECCOES_EPI]
        if not chaves:
            raise HTTPException(status_code=400, detail="o grupo precisa de ao menos uma detecção")
        atual = alvo.get("deteccoes") or {}
        nova: dict = {}
        for k in chaves:
            nova[k] = atual.get(k) or dict(_DET_DEFAULT[k])   # mantém tuning existente
            nova[k]["ativa"] = True
        alvo["deteccoes"] = nova
    cfg["grupos"] = grupos
    versao = _publicar_policy(db, tenant, cfg, body.autor, "grupos.editar")
    return {"ok": True, "versao": versao, "nome": alvo["nome"]}


@router.post("/grupos/remover")
def remover_grupo(body: EditarGrupo, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Remove um grupo (não o padrão). Os IMEIs dele voltam para o grupo padrão."""
    cfg, grupos = _cfg_grupos(db, tenant)
    alvo = next((g for g in grupos if g.get("nome") == body.nome), None)
    if alvo is None:
        raise HTTPException(status_code=404, detail=f"grupo '{body.nome}' não existe")
    if alvo.get("default"):
        raise HTTPException(status_code=400, detail="não é possível remover o grupo padrão")
    padrao = next((g for g in grupos if g.get("default")), None)
    if padrao is not None and alvo.get("imeis"):
        padrao["imeis"] = sorted({*(padrao.get("imeis") or []), *(alvo.get("imeis") or [])})
    cfg["grupos"] = [g for g in grupos if g is not alvo]
    versao = _publicar_policy(db, tenant, cfg, body.autor, "grupos.remover")
    return {"ok": True, "versao": versao, "removido": body.nome,
            "imeis_reatribuidos": len(alvo.get("imeis") or [])}


# ------------------------------ modelos (US-14) ----------------------------- #
@router.get("/modelos")
def listar_modelos(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    # templates globais (tenant_id NULL) + versões aprendidas desta empresa
    modelos = db.scalars(select(ModelVersion).where(
        (ModelVersion.tenant_id == tenant.id) | (ModelVersion.tenant_id.is_(None))
    ).order_by(ModelVersion.key, ModelVersion.created_at.desc())).all()
    from ..analyzers import nome_analisador_ativo
    if config.GEMINI_API_KEY:
        obs = f"VLM real ativo — Gemini ({config.GEMINI_MODEL})"
    elif config.ANTHROPIC_API_KEY:
        obs = f"VLM real ativo — Claude ({config.VLM_MODEL})"
    else:
        obs = "sem VLM configurado — analisador simulado (não decide, envia à revisão)"
    from ..policy import vlm_audita_yolo as _audita
    pv = get_active_policy(db, tenant.id)
    return {
        "em_uso_runtime": nome_analisador_ativo(),
        "observacao": obs,
        "vlm_audita_yolo": _audita(pv.config if pv else {}),
        "aprendizado": learning.status_aprendizado(db, tenant.id),
        "distilacao": learning.status_distilacao(db, tenant.id),
        "modelos": [{
            "id": m.id, "key": m.key, "versao": m.version, "tipo": m.kind, "etapa": m.stage,
            "status": m.status, "deteccoes": m.detection_scope, "notas": m.notes,
            "metricas": {k: v for k, v in (m.metrics or {}).items() if k != "few_shot"},
            "em": m.created_at.isoformat(),
        } for m in modelos],
    }


@router.post("/modelos/retreinar")
def retreinar_agora(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Dispara o ciclo de retreino manualmente (sem esperar o limiar)."""
    resultado = learning.retreinar_prompt_epi(db, tenant.id, autor="portal")
    if resultado.get("ok"):
        db.add(Audit(tenant_id=tenant.id, actor="portal", action="modelos.retreinar", detail=resultado))
        db.commit()
    return resultado


@router.post("/modelos/retreinar-tudo")
def retreinar_tudo(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Retreino da CADEIA INTEIRA: MediaPipe (limiares) + YOLO (fine-tune, background)
    + prompt do VLM. Tudo em shadow; promoção manual."""
    resultado = learning.retreinar_tudo(db, tenant.id, autor="portal")
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="modelos.retreinar_tudo",
                 detail={k: bool((v or {}).get("ok")) for k, v in resultado.items()}))
    db.commit()
    return resultado


@router.post("/modelos/recalibrar-facial")
def recalibrar_facial(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Recalibra os limiares faciais (sonolência/distração) pelos rótulos do VLM
    (destilação): registra nova versão em shadow se houver dados e ganho; senão,
    devolve a prévia do que os dados já sugerem. Promoção é sempre manual."""
    resultado = learning.recalibrar_facial(db, tenant.id)
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="modelos.recalibrar_facial",
                 detail={"ok": resultado.get("ok")}))
    db.commit()
    return resultado


class AuditaVlm(BaseModel):
    ligado: bool
    autor: str = "portal"


@router.post("/modelos/vlm-audita-yolo")
def alternar_vlm_audita(body: AuditaVlm, tenant: Tenant = Depends(get_tenant),
                        db: Session = Depends(get_db)):
    """Botão 'VLM audita YOLO': ligado = o VLM revê tudo (audita o grátis + gera
    destilação, custa mais); desligado = o que o YOLO resolve morre no YOLO."""
    pv = get_active_policy(db, tenant.id)
    if pv is None:
        raise HTTPException(status_code=404, detail="sem política ativa")
    import copy
    cfg = copy.deepcopy(pv.config)
    cfg["vlm_audita_yolo"] = bool(body.ligado)
    versao = _publicar_policy(db, tenant, cfg, body.autor, "modelos.vlm_audita_yolo")
    return {"ok": True, "versao": versao, "vlm_audita_yolo": cfg["vlm_audita_yolo"]}


@router.post("/modelos/exportar-dataset")
def exportar_dataset(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Materializa o dataset YOLO a partir dos exemplos do VLM (com caixa) — a imagem
    de cada evento volta rotulada para o treino do detector grátis."""
    res = learning.exportar_dataset_yolo(tenant.id)
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="modelos.exportar_dataset",
                 detail={"rotulos": res.get("rotulos"), "por_classe": res.get("por_classe")}))
    db.commit()
    return res


@router.post("/modelos/{model_id}/promover")
def promover_modelo(model_id: int, forcar: bool = False,
                    tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    alvo = db.get(ModelVersion, model_id)
    # só promove modelo da própria empresa (templates globais não são promovíveis por tenant)
    if alvo is None or alvo.tenant_id != tenant.id:
        raise HTTPException(status_code=404)
    # Guard-rail mensurável hoje: a versão em shadow precisa ter nascido de um
    # volume mínimo de rótulos humanos. `forcar=true` (com confirmação no portal)
    # pula o guard — a promoção é decisão humana, auditada.
    rotulos = int((alvo.metrics or {}).get("rotulos_usados", 0))
    if not forcar and alvo.status == "shadow" and rotulos < config.RETREINO_APOS:
        raise HTTPException(status_code=409,
                            detail=f"guard-rail: versão treinada com {rotulos} rótulo(s) "
                                   f"(mínimo {config.RETREINO_APOS} revisões humanas). "
                                   f"Confirme para promover mesmo assim.")
    # arquiva só a produção DESTA empresa para a mesma key (não toca em outros tenants)
    for m in db.scalars(select(ModelVersion).where(
            ModelVersion.key == alvo.key, ModelVersion.status == "producao",
            ModelVersion.tenant_id == tenant.id)):
        m.status = "arquivada"
    alvo.status = "producao"
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="modelos.promover",
                 detail={"key": alvo.key, "versao": alvo.version, "forcado": forcar}))
    db.commit()
    resp: dict = {"ok": True, "key": alvo.key, "versao": alvo.version}
    if alvo.key == "yolo-epi":
        pesos = (alvo.metrics or {}).get("weights")
        if pesos:
            resp["aviso"] = (f"Pesos novos NÃO entram sozinhos no yolo-service: reinicie-o com "
                             f"DV_YOLO_WEIGHTS incluindo {pesos}")
    return resp


# ------------------- log de ingestão (recusados/ignorados da YUV) ------------------- #
@router.get("/ingest-log")
def log_de_ingestao(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db),
                    motivo: str | None = None, limite: int = 200):
    """Tudo que a YUV tentou mandar e foi recusado (401/413) ou ignorado
    (IMEI não cadastrado, imagem descartada, canal não liberado, duplicado…)."""
    base = (IngestLog.tenant_id == tenant.id) | (IngestLog.tenant_id.is_(None))
    stmt = select(IngestLog).where(base).order_by(IngestLog.id.desc()).limit(min(limite, 500))
    if motivo:
        stmt = select(IngestLog).where(base, IngestLog.motivo == motivo) \
            .order_by(IngestLog.id.desc()).limit(min(limite, 500))
    linhas = db.scalars(stmt).all()
    contagem = {m: n for m, n in db.execute(
        select(IngestLog.motivo, func.count(IngestLog.id)).where(base).group_by(IngestLog.motivo))}
    return {
        "total_por_motivo": contagem,
        "linhas": [{
            "id": l.id, "em": l.created_at.isoformat(), "endpoint": l.endpoint,
            "motivo": l.motivo, "detalhe": l.detalhe, "imei": l.imei,
            "arquivo": l.file_name, "http": l.http_status,
        } for l in linhas],
    }


# ------------------------- integração (API segura de conexão) ------------------------- #
def _webhook_urls(tenant: Tenant) -> dict:
    base, wk = config.BASE_PUBLICA, tenant.webhook_key
    return {
        "pushAlarm": f"{base}/yuv/{wk}/jc450/pushAlarm",
        "pushAlarmFile": f"{base}/yuv/{wk}/jc450/pushAlarmFile",
        "eco": f"{base}/yuv/{wk}/eco",
        "pubkey_ed25519": f"{base}/yuv/.well-known/datavision-ed25519.pem",
    }


@router.get("/integracao")
def obter_integracao(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    ult = db.scalars(select(ResultDelivery).where(ResultDelivery.tenant_id == tenant.id)
                     .order_by(ResultDelivery.id.desc()).limit(10)).all()
    return {
        "entrada": {
            "webhook_key": tenant.webhook_key,
            "urls": _webhook_urls(tenant),
            "yuv_push_token_configurado": bool(tenant.yuv_push_token),
            "hmac_configurado": bool(tenant.webhook_secret),
            "hmac_exigido": config.WEBHOOK_EXIGE_ASSINATURA or bool(tenant.webhook_secret),
            "cabecalhos": {"assinatura": security.CAB_ASSINATURA, "timestamp": security.CAB_TIMESTAMP},
            "tolerancia_seg": config.WEBHOOK_SIG_TOLERANCIA_SEG,
        },
        "retorno": {
            "callback_url": tenant.result_callback_url,
            "callback_secret_configurado": bool(tenant.result_callback_secret),
            "politica": tenant.result_callback_policy or "confirmado",
            "cabecalhos": {"hmac": security.CAB_ASSINATURA, "ed25519": security.CAB_ED25519,
                           "timestamp": security.CAB_TIMESTAMP, "evento": security.CAB_EVENTO},
            "ed25519_disponivel": crypto.DISPONIVEL,
            "amostra_ttl_seg": config.AMOSTRA_TTL_SEG,
        },
        "seguranca": {
            "segredos_cifrados_em_repouso": crypto.DISPONIVEL,
            "webhook_secret_cifrado": crypto.cifrado(tenant.webhook_secret),
            "callback_secret_cifrado": crypto.cifrado(tenant.result_callback_secret),
        },
        "entregas_recentes": [{
            "id": d.id, "caso_id": d.caso_id, "status": d.status, "http": d.http_status,
            "tentativas": d.tentativas, "host": d.url_host, "erro": d.ultimo_erro,
            "em": d.created_at.isoformat(),
            "entregue_em": d.delivered_at.isoformat() if d.delivered_at else None,
        } for d in ult],
    }


class ConfigIntegracao(BaseModel):
    result_callback_url: str | None = None
    result_callback_policy: str | None = None      # confirmado|confirmado_incerto|todos|nenhum
    gerar_yuv_push_token: bool = False             # token p/ colar no cadastro do webhook na YUV
    gerar_webhook_secret: bool = False
    gerar_callback_secret: bool = False
    autor: str = "portal"


@router.post("/integracao")
def configurar_integracao(body: ConfigIntegracao, tenant: Tenant = Depends(get_tenant),
                          db: Session = Depends(get_db)):
    """Configura o retorno e rotaciona segredos. Segredos gerados são exibidos UMA
    vez na resposta (guardados cifrados em repouso; nunca relidos em claro)."""
    resp: dict = {"ok": True}
    if body.result_callback_url is not None:
        url = body.result_callback_url.strip()
        if url:
            try:
                security.validar_url_saida(url)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=f"callback inválido: {e}")
        tenant.result_callback_url = url or None
    if body.result_callback_policy is not None:
        if body.result_callback_policy not in ("confirmado", "confirmado_incerto", "todos", "nenhum"):
            raise HTTPException(status_code=400, detail="política de retorno inválida")
        tenant.result_callback_policy = body.result_callback_policy
    if body.gerar_yuv_push_token:
        token = security.novo_segredo(24)
        tenant.yuv_push_token = crypto.cifrar(token)
        resp["yuv_push_token"] = token               # exibido UMA vez — cole no cadastro da YUV
    if body.gerar_webhook_secret:
        segredo = security.novo_segredo()
        tenant.webhook_secret = crypto.cifrar(segredo)
        resp["webhook_secret"] = segredo
    if body.gerar_callback_secret:
        segredo = security.novo_segredo()
        tenant.result_callback_secret = crypto.cifrar(segredo)
        resp["callback_secret"] = segredo
    db.add(Audit(tenant_id=tenant.id, actor=body.autor, action="integracao.configurar",
                 detail={"callback_host": security.host_de(tenant.result_callback_url),
                         "politica": tenant.result_callback_policy,
                         "rotacionou_webhook_secret": body.gerar_webhook_secret,
                         "rotacionou_callback_secret": body.gerar_callback_secret}))
    db.commit()
    return resp


@router.post("/integracao/testar")
def testar_retorno(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Envia um retorno de TESTE assinado ao callback configurado e reporta o status HTTP."""
    if not tenant.result_callback_url:
        raise HTTPException(status_code=400, detail="configure o callback_url primeiro")
    from .. import pipeline
    resultado = pipeline.enviar_retorno_teste(tenant)
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="integracao.testar",
                 detail={"host": resultado.get("host"), "ok": resultado.get("ok"),
                         "http": resultado.get("http_status")}))
    db.commit()
    return resultado


@router.post("/casos/{caso_id}/reavaliar")
def reavaliar_caso(caso_id: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    """Humano discorda do RESULTADO publicado → caso volta à fila de revisão.
    A revisão finalizada vira rótulo ground-truth que retreina as 3 IAs."""
    caso = db.get(Caso, caso_id)
    if caso is None or caso.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="caso não encontrado")
    if caso.status != "concluido":
        raise HTTPException(status_code=409, detail="caso ainda não concluído")
    caso.visibility = VIS_REVISAO
    db.add(CasoTimeline(caso_id=caso.id, label="Reavaliação humana solicitada",
                        detail="resultado contestado no portal — a revisão finalizada vira "
                               "rótulo de retreino (YOLO/MediaPipe/prompt)"))
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="casos.reavaliar",
                 detail={"caso_id": caso.id, "veredito_anterior": caso.verdict}))
    db.commit()
    return {"ok": True, "caso_id": caso.id, "fila": "revisao"}


# ------------------------------ revisão (US-15) ------------------------------ #
class ItemCorrigido(BaseModel):
    deteccao: str
    veredito: str           # infracao | conforme | nao_visivel
    evidencia: str | None = None


class Decisao(BaseModel):
    decisao: str            # confirmado | rejeitado
    autor: str = "analista"
    itens: list[ItemCorrigido] | None = None   # correção por item de EPI


@router.get("/revisao")
def fila_revisao(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    casos = db.scalars(select(Caso).where(Caso.tenant_id == tenant.id,
                                          Caso.visibility == VIS_REVISAO)
                       .order_by(Caso.created_at)).all()
    return [_caso_resumo(c) for c in casos]


@router.post("/revisao/{caso_id}")
def decidir(caso_id: int, body: Decisao, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    if body.decisao not in (V_CONFIRMADO, V_REJEITADO):
        raise HTTPException(status_code=422, detail="decisão deve ser confirmado|rejeitado")
    caso = db.get(Caso, caso_id)
    if caso is None or caso.tenant_id != tenant.id:
        raise HTTPException(status_code=404)
    # A revisão só decide caso TERMINAL — senão o pipeline analisaria depois e
    # sobrescreveria a decisão humana (e dispararia automação em duplicidade).
    from ..models import S_CONCLUIDO, S_ERRO_MIDIA
    if caso.status not in (S_CONCLUIDO, S_ERRO_MIDIA):
        raise HTTPException(status_code=409, detail="caso ainda em processamento — aguarde a análise")
    # idempotência real (unique no banco): retry/duplo-clique/concorrência não duplicam
    if db.scalar(select(Review).where(Review.caso_id == caso.id)):
        return {"ok": True, "ja_revisado": True, "decisao": caso.review_decision}
    try:
        with db.begin_nested():
            db.add(Review(tenant_id=tenant.id, caso_id=caso.id, decision=body.decisao,
                          verdict_auto=caso.verdict, author=body.autor))
            db.flush()
    except Exception:
        return {"ok": True, "ja_revisado": True, "decisao": caso.review_decision}
    caso.review_decision = body.decisao
    caso.verdict = body.decisao
    caso.visibility = VIS_FEED if body.decisao == V_CONFIRMADO else VIS_SUPRIMIDO
    if body.itens:
        correcoes = {i.deteccao: i for i in body.itens}
        # cópia profunda: mutar os dicts carregados do banco impede o SQLAlchemy
        # de detectar a mudança na coluna JSON (antigo e novo ficam aliased)
        resultados = [dict(item) for item in (caso.results or [])]
        for item in resultados:
            corr = correcoes.get(item["deteccao"])
            if corr is None:
                continue
            item["veredito"] = corr.veredito
            item["status"] = V_CONFIRMADO if corr.veredito == "infracao" else (
                V_REJEITADO if corr.veredito == "conforme" else V_INCERTO)
            item["confianca"] = 1.0
            item["evidencia"] = (corr.evidencia or item.get("evidencia", "")) + " — corrigido por revisão humana"
            item["estagio"] = "revisao_humana"
        caso.results = resultados
        caso.confidence = 1.0
    db.add(CasoTimeline(caso_id=caso.id, label=f"Revisão humana → {body.decisao}",
                        detail=f"por {body.autor}" + (" · itens corrigidos" if body.itens else "")))
    db.add(Audit(tenant_id=tenant.id, actor=body.autor, action="revisao.decidir",
                 detail={"caso": caso.id, "decisao": body.decisao}))
    from ..pipeline import disparar_automacoes
    disparar_automacoes(db, caso, "revisao_humana")   # detecção confirmada/corrigida → fluxo do cliente
    db.commit()

    # ciclo de aprendizado contínuo: rótulo exportado; retreino automático no limiar.
    # A decisão já está commitada — uma falha aqui não pode derrubar (500) a revisão.
    retreino = None
    try:
        review = db.scalar(select(Review).where(Review.caso_id == caso.id)
                           .order_by(Review.created_at.desc()))
        retreino = learning.apos_revisao(db, caso, review)
        if retreino and retreino.get("ok"):
            db.add(Audit(tenant_id=tenant.id, actor="ciclo_automatico", action="modelos.retreinar",
                         detail=retreino))
            db.commit()
    except Exception:                                  # noqa: BLE001
        import logging
        logging.getLogger("datavision.portal").exception("aprendizado pós-revisão falhou (decisão já salva)")
    return {"ok": True, "retreino": retreino}


# ------------------------------ qualidade (US-16) ---------------------------- #
@router.get("/qualidade")
def qualidade(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    casos = db.scalars(select(Caso).where(Caso.tenant_id == tenant.id,
                                          Caso.analyzed_at.isnot(None))).all()
    total = len(casos)
    por_veredito = {v: 0 for v in (V_CONFIRMADO, V_REJEITADO, V_INCERTO)}
    por_deteccao: dict[str, dict] = {}
    latencias: list[float] = []
    custo_total = 0.0
    for c in casos:
        if c.verdict in por_veredito:
            por_veredito[c.verdict] += 1
        custo_total += c.cost_brl or 0
        if c.analyzed_at and c.created_at:
            latencias.append((c.analyzed_at - c.created_at).total_seconds())
        for item in (c.results or []):
            d = por_deteccao.setdefault(item["deteccao"], {"infracao": 0, "conforme": 0, "incerto": 0})
            status = item.get("status")
            if status == V_CONFIRMADO:
                d["infracao"] += 1
            elif status == V_REJEITADO:
                d["conforme"] += 1
            else:
                d["incerto"] += 1
    latencias.sort()
    p95 = latencias[int(len(latencias) * 0.95) - 1] if latencias else None

    # precisão amostrada: revisões humanas vs veredito automático
    revisoes = db.scalars(select(Review).where(Review.tenant_id == tenant.id,
                                               Review.verdict_auto == V_CONFIRMADO)).all()
    precisao = (sum(1 for r in revisoes if r.decision == V_CONFIRMADO) / len(revisoes)
                if revisoes else None)

    pendentes = db.scalar(select(func.count(Caso.id)).where(
        Caso.tenant_id == tenant.id, Caso.visibility == VIS_REVISAO)) or 0
    # Pré-fila: pushAlarm chegou, vídeo ainda não (contrato YUV: alarme vem antes;
    # conexão ruim atrasa o vídeo). Só entra na fila de análise com o vídeo ok.
    pre_fila = db.scalar(select(func.count(Caso.id)).where(
        Caso.tenant_id == tenant.id,
        Caso.status.in_(["aguardando_midia", "midia_parcial"]))) or 0
    em_analise = db.scalar(select(func.count(Caso.id)).where(
        Caso.tenant_id == tenant.id, Caso.status == "analisando")) or 0
    hoje = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    analisados_dia = db.scalar(select(func.count(Caso.id)).where(
        Caso.tenant_id == tenant.id, Caso.analyzed_at >= hoje)) or 0
    # vídeos descartados hoje: descartes na ingestão (log) + mídia descartada pós-download
    _v = (".mp4", ".avi", ".mov", ".mkv", ".h264", ".ts")
    desc_log = sum(1 for l in db.scalars(select(IngestLog).where(
        IngestLog.created_at >= hoje, IngestLog.file_name.isnot(None)))
        if (l.file_name or "").lower().endswith(_v))
    desc_media = db.scalar(select(func.count(Media.id)).where(
        Media.tenant_id == tenant.id, Media.kind == "video",
        Media.status.like("descartada%"), Media.created_at >= hoje)) or 0
    # Índice de falso alerta do EQUIPAMENTO: a câmera alertou X; a IA confirmou?
    fa: dict = {}
    for c in casos:
        d = c.device_check or {}
        if not d.get("deteccao"):
            continue
        b = fa.setdefault(d["deteccao"], {"total": 0, "confirmado": 0, "falso_alerta": 0, "nao_visivel": 0})
        b["total"] += 1
        b[d.get("resultado", "nao_visivel")] = b.get(d.get("resultado", "nao_visivel"), 0) + 1
    for det, b in fa.items():
        decididos = b["confirmado"] + b["falso_alerta"]
        b["taxa_falso"] = round(b["falso_alerta"] / decididos, 3) if decididos else None
    return {
        "pre_fila": pre_fila,
        "em_analise": em_analise,
        "analisados_dia": analisados_dia,
        "videos_descartados_dia": desc_log + desc_media,
        "falso_alerta_equipamento": fa,
        "total_analisados": total, "por_veredito": por_veredito, "por_deteccao": por_deteccao,
        "custo_total_brl": round(custo_total, 4),
        "custo_medio_brl": round(custo_total / total, 4) if total else 0,
        "latencia_p95_seg": round(p95, 1) if p95 is not None else None,
        "precisao_amostrada": round(precisao, 4) if precisao is not None else None,
        "fila_revisao": pendentes,
    }


# ------------------------------ automações (US-17) --------------------------- #
class AutomacaoIn(BaseModel):
    name: str
    connector: str = "webhook"                 # webhook | email
    active: bool = True
    url: str | None = None
    secret: str | None = None
    headers: dict = {}
    email_to: str | None = None
    eventos: list[str] = []                    # [] = todos
    vereditos: list[str] = []                  # [] = todos
    deteccoes: list[str] = []                  # [] = todas
    grupos: list[str] = []                     # [] = todos
    min_confianca: float = 0.0
    opcoes: dict = {}                          # por conector (yuv: status_map, observacoes, driver_id_default)


# Valor de header mascarado na leitura (credenciais não voltam em texto claro).
# No write, um valor igual à máscara mantém o valor guardado (não sobrescreve).
MASK_HEADER = "••••••"


def _automacao_dict(a: Automation) -> dict:
    return {
        "id": a.id, "nome": a.name, "conector": a.connector, "ativa": a.active,
        "url": a.url, "tem_secret": bool(a.secret),
        "headers": {k: MASK_HEADER for k in (a.headers or {})},   # chaves visíveis, valores mascarados
        "email_to": a.email_to, "eventos": a.eventos or [], "vereditos": a.vereditos or [],
        "deteccoes": a.deteccoes or [], "grupos": a.grupos or [],
        "min_confianca": a.min_confianca, "opcoes": a.opcoes or {},
        "criada_em": a.created_at.isoformat(), "atualizada_em": a.updated_at.isoformat(),
    }


def _grupos_nomes(db: Session, tenant_id: int) -> list[str]:
    pv = get_active_policy(db, tenant_id)
    return [g.get("nome") for g in _grupos_da_config(pv.config)] if pv else []


def _validar_automacao(body: AutomacaoIn) -> None:
    if body.connector not in automations.CONECTORES:
        raise HTTPException(status_code=422, detail=f"conector inválido: {body.connector}")
    if body.connector == "webhook" and not (body.url or "").strip():
        raise HTTPException(status_code=422, detail="webhook exige uma URL de destino")
    if body.connector == "email" and not (body.email_to or "").strip():
        raise HTTPException(status_code=422, detail="e-mail exige ao menos um destinatário")
    if body.connector == "yuv" and not (body.url or "").strip():
        raise HTTPException(status_code=422,
                            detail="conector YUV exige a URL de callback que a YUV vai expor")
    for ev in body.eventos:
        if ev not in automations.EVENTOS:
            raise HTTPException(status_code=422, detail=f"evento desconhecido: {ev}")
    for v in body.vereditos:
        if v not in automations.VEREDITOS:
            raise HTTPException(status_code=422, detail=f"veredito desconhecido: {v}")
    for d in body.deteccoes:
        if d not in DETECCOES_EPI:
            raise HTTPException(status_code=422, detail=f"detecção desconhecida: {d}")


@router.get("/automacoes")
def listar_automacoes(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    autos = db.scalars(select(Automation).where(Automation.tenant_id == tenant.id)
                       .order_by(Automation.created_at.desc())).all()
    return {
        "automacoes": [_automacao_dict(a) for a in autos],
        "catalogo": {
            "conectores": automations.CONECTORES,
            "eventos": automations.EVENTOS,
            "vereditos": automations.VEREDITOS,
            "deteccoes": {k: v["rotulo"] for k, v in DETECCOES_EPI.items()},
            "presets": automations.PRESETS,
            "grupos": _grupos_nomes(db, tenant.id),
            "yuv_vereditos": automations.YUV_VEREDITOS,
        },
        "exemplo_evento": automations.evento_exemplo(tenant.id),
    }


def _aplicar(a: Automation, body: AutomacaoIn) -> None:
    a.name = body.name
    a.connector = body.connector
    a.active = body.active
    a.url = body.url
    old = a.headers or {}                           # valor mascarado no write mantém o guardado
    merged: dict = {}
    for k, v in (body.headers or {}).items():
        val = old.get(k) if v == MASK_HEADER else v
        if val is not None:
            merged[k] = val
    a.headers = merged
    a.email_to = body.email_to
    a.eventos = body.eventos
    a.vereditos = body.vereditos
    a.deteccoes = body.deteccoes
    a.grupos = body.grupos
    a.min_confianca = body.min_confianca
    a.opcoes = body.opcoes or {}
    a.updated_at = datetime.utcnow()


@router.post("/automacoes")
def criar_automacao(body: AutomacaoIn, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    _validar_automacao(body)
    a = Automation(tenant_id=tenant.id, secret=(body.secret or None))
    _aplicar(a, body)
    db.add(a)
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="automacoes.criar",
                 detail={"nome": a.name, "conector": a.connector}))
    db.commit()
    return {"ok": True, "id": a.id}


@router.post("/automacoes/{auto_id}")
def atualizar_automacao(auto_id: int, body: AutomacaoIn,
                        tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    a = db.get(Automation, auto_id)
    if a is None or a.tenant_id != tenant.id:
        raise HTTPException(status_code=404)
    _validar_automacao(body)
    _aplicar(a, body)
    if body.secret is not None:                    # "" limpa; ausente mantém o atual
        a.secret = body.secret or None
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="automacoes.atualizar",
                 detail={"id": a.id, "nome": a.name}))
    db.commit()
    return {"ok": True, "id": a.id}


@router.delete("/automacoes/{auto_id}")
def excluir_automacao(auto_id: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    a = db.get(Automation, auto_id)
    if a is None or a.tenant_id != tenant.id:
        raise HTTPException(status_code=404)
    db.delete(a)
    db.add(Audit(tenant_id=tenant.id, actor="portal", action="automacoes.excluir",
                 detail={"id": auto_id, "nome": a.name}))
    db.commit()
    return {"ok": True}


@router.post("/automacoes/{auto_id}/testar")
def testar_automacao(auto_id: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    a = db.get(Automation, auto_id)
    if a is None or a.tenant_id != tenant.id:
        raise HTTPException(status_code=404)
    return automations.testar(db, a)


@router.get("/automacoes/{auto_id}/entregas")
def entregas_automacao(auto_id: int, tenant: Tenant = Depends(get_tenant),
                       db: Session = Depends(get_db), limite: int = 30):
    a = db.get(Automation, auto_id)
    if a is None or a.tenant_id != tenant.id:
        raise HTTPException(status_code=404)
    linhas = db.scalars(select(AutomationDelivery)
                        .where(AutomationDelivery.automation_id == auto_id)
                        .order_by(AutomationDelivery.created_at.desc()).limit(limite)).all()
    return [{
        "id": d.id, "caso_id": d.caso_id, "evento": d.evento, "status": d.status,
        "tentativas": d.tentativas, "response_code": d.response_code, "erro": d.erro,
        "criada_em": d.created_at.isoformat(),
        "entregue_em": d.delivered_at.isoformat() if d.delivered_at else None,
    } for d in linhas]


@router.get("/auditoria")
def auditoria(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    linhas = db.scalars(select(Audit).where(Audit.tenant_id == tenant.id)
                        .order_by(Audit.created_at.desc()).limit(100)).all()
    suprimidos = db.scalars(select(Caso).where(Caso.tenant_id == tenant.id,
                                               Caso.visibility == VIS_SUPRIMIDO)
                            .order_by(Caso.created_at.desc()).limit(50)).all()
    return {
        "eventos": [{"em": a.created_at.isoformat(), "ator": a.actor, "acao": a.action,
                     "detalhe": a.detail} for a in linhas],
        "casos_suprimidos": [_caso_resumo(c) for c in suprimidos],
    }
