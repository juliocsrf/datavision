"""Recepção do Data Push da YUV (US-01) + suporte ao retorno assinado.

Contrato de ENTRADA (docs/yuv/): responder HTTP 200 em ≤ 3 s; retentativas a cada
10 min por até 3 dias. Aqui: valida a chave do tenant, opcionalmente exige assinatura
HMAC (defense-in-depth), limita o corpo, persiste o bruto com idempotência por hash
e enfileira — o processamento é assíncrono.

Também expõe (RETORNO): a amostra da análise por URL assinada/expirável e a chave
pública Ed25519 com que o receptor verifica os callbacks.
"""
from __future__ import annotations

import hashlib
import json
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .. import config, crypto, pipeline, security
from ..db import SessionLocal
from ..models import Caso, RawEvent, Tenant

log = logging.getLogger("datavision.webhooks")
router = APIRouter(prefix="/yuv", tags=["yuv-data-push"])

ENDPOINTS_PROCESSADOS = {"pushAlarm", "pushAlarmFile", "occurrence"}
FAMILIAS = {"jc450", "jc400", "jc181", "jc371", "jc200"}


# --------------------------------------------------------------------------- #
#  RETORNO: amostra assinada + chave pública (rotas específicas antes das genéricas)
# --------------------------------------------------------------------------- #
@router.get("/.well-known/datavision-ed25519.pem", response_class=PlainTextResponse)
def pubkey_pem():
    """Chave pública Ed25519 (PEM) — o receptor verifica a assinatura dos retornos."""
    pem = crypto.chave_publica_pem()
    if not pem:
        raise HTTPException(status_code=404, detail="Ed25519 indisponível (lib cryptography ausente)")
    return pem


@router.get("/.well-known/datavision-ed25519.json")
def pubkey_json():
    return {"alg": "Ed25519", "public_key_b64": crypto.chave_publica_b64(),
            "verifica": "assinatura em X-DV-Signature-Ed25519 sobre '{X-DV-Timestamp}.'+corpo"}


@router.get("/resultado/{caso_id}/amostra.jpg")
def amostra_resultado(caso_id: int, exp: int, sig: str):
    """Amostra visual da análise (grade anotada). URL pública, mas só serve com
    HMAC(caso_id, exp) válido e dentro da validade — não expõe portal nem credencial."""
    db = SessionLocal()
    try:
        caso = db.get(Caso, caso_id)
        if caso is None:
            raise HTTPException(status_code=404, detail="caso não encontrado")
        tenant = db.get(Tenant, caso.tenant_id)
        segredo = crypto.decifrar(tenant.result_callback_secret) if tenant else None
        if not security.token_amostra_valido(caso_id, exp, sig, segredo):
            raise HTTPException(status_code=403, detail="token de amostra inválido ou expirado")
        caminho = pipeline.gerar_amostra(caso)
        if not caminho or not caminho.exists():
            raise HTTPException(status_code=404, detail="amostra indisponível")
        return FileResponse(caminho, media_type="image/jpeg",
                            headers={"Cache-Control": "private, max-age=3600"})
    finally:
        db.close()


# --------------------------------------------------------------------------- #
#  ENTRADA: recepção do Data Push
# --------------------------------------------------------------------------- #
def _verificar_token_yuv(tenant: Tenant, request: Request) -> None:
    """Token do Data Push (o que se cola no cadastro do webhook na YUV). Quando o
    tenant tem um token gerado, TODA entrada precisa trazê-lo — aceito nos formatos
    comuns: Authorization: Bearer X · header 'token' · query ?token=X."""
    if not tenant.yuv_push_token:
        return                                        # sem token configurado → só a webhook_key
    esperado = crypto.decifrar(tenant.yuv_push_token)
    auth = request.headers.get("authorization", "")
    recebido = (auth.split(" ", 1)[1].strip() if auth.lower().startswith("bearer ") else "") \
        or request.headers.get("token", "") or request.query_params.get("token", "")
    if not security.igual_seguro(esperado, recebido):
        raise HTTPException(status_code=401, detail="token do Data Push inválido")


def _verificar_assinatura(tenant: Tenant, request: Request, corpo: bytes) -> None:
    """HMAC opcional (ligado quando o tenant tem webhook_secret) ou obrigatório
    (DV_WEBHOOK_EXIGE_ASSINATURA). Janela anti-replay pelo timestamp."""
    segredo = crypto.decifrar(tenant.webhook_secret) if tenant.webhook_secret else None
    exige = config.WEBHOOK_EXIGE_ASSINATURA or bool(segredo)
    if not exige:
        return
    if not segredo:
        raise HTTPException(status_code=401,
                            detail="assinatura exigida, mas o tenant não tem webhook_secret")
    ts = request.headers.get(security.CAB_TIMESTAMP)
    sig = request.headers.get(security.CAB_ASSINATURA)
    if not security.hmac_valido(segredo, ts, corpo, sig, config.WEBHOOK_SIG_TOLERANCIA_SEG):
        raise HTTPException(status_code=401, detail="assinatura HMAC inválida")


async def _receber(webhook_key: str, endpoint: str, request: Request) -> dict:
    from ..pipeline import log_ingestao
    corpo = await request.body()

    db = SessionLocal()
    tenant_id = None
    payload_: dict = {}
    raw_id = None
    ativo = True
    try:
        tenant = db.scalar(select(Tenant).where(Tenant.webhook_key == webhook_key))
        if tenant is None:
            log_ingestao(db, None, endpoint, "webhook_key_invalida",
                         f"chave não reconhecida (…{webhook_key[-4:]})", http_status=401)
            db.commit()
            raise HTTPException(status_code=401, detail="chave de webhook inválida")
        if len(corpo) > config.WEBHOOK_MAX_BODY_MB * 1024 * 1024:
            log_ingestao(db, tenant.id, endpoint, "corpo_grande",
                         f"{len(corpo)} bytes > {config.WEBHOOK_MAX_BODY_MB} MB", http_status=413)
            db.commit()
            raise HTTPException(status_code=413, detail="corpo do webhook acima do limite")
        try:
            _verificar_token_yuv(tenant, request)         # token do cadastro na YUV (se gerado)
            _verificar_assinatura(tenant, request, corpo)  # HMAC opcional/obrigatório
        except HTTPException as e:
            motivo = "token_invalido" if "token" in str(e.detail).lower() else "assinatura_invalida"
            log_ingestao(db, tenant.id, endpoint, motivo, str(e.detail), http_status=e.status_code)
            db.commit()
            raise
        tenant_id, ativo = tenant.id, tenant.active
        if not ativo:
            log_ingestao(db, tenant.id, endpoint, "empresa_suspensa",
                         "ack 200 + bruto arquivado, sem processamento")

        try:
            payload_ = json.loads(corpo) if corpo else {}
        except json.JSONDecodeError:
            payload_ = {"_raw": corpo.decode(errors="replace")}

        h = hashlib.sha256(corpo or endpoint.encode()).hexdigest()
        try:
            raw = RawEvent(tenant_id=tenant.id, endpoint=endpoint, payload=payload_, hash=h)
            db.add(raw)
            db.commit()
            raw_id = raw.id                               # durabilidade: reenfileirar no restart
        except IntegrityError:                            # retransmissão da YUV → idempotente
            db.rollback()
            log_ingestao(db, tenant.id, endpoint, "duplicado",
                         "retransmissão idempotente (mesmo payload)")
            db.commit()
    finally:
        db.close()

    sufixo = endpoint.rsplit("/", 1)[-1]
    # Empresa suspensa: ack 200 (contrato YUV) + bruto arquivado, sem processar.
    if raw_id is not None and sufixo in ENDPOINTS_PROCESSADOS and ativo:
        await pipeline.fila.put({"tenant_id": tenant_id, "endpoint": endpoint,
                                 "payload": payload_, "raw_id": raw_id})
    return {"ok": True}

# --- endpoints por família de câmera (pushAlarm/pushAlarmFile/pushFileList/pushGps/…)
@router.post("/{webhook_key}/{familia}/{evento}")
async def push_familia(webhook_key: str, familia: str, evento: str, request: Request):
    if familia.lower() not in FAMILIAS:
        log.info("família desconhecida arquivada: %s", familia)   # nunca recusar Data Push válido
    return await _receber(webhook_key, f"{familia.lower()}/{evento}", request)


@router.post("/{webhook_key}/pushFileDownloadRequest")
async def push_file_download(webhook_key: str, request: Request):
    return await _receber(webhook_key, "pushFileDownloadRequest", request)


@router.post("/{webhook_key}/occurrence")
async def push_occurrence(webhook_key: str, request: Request):
    return await _receber(webhook_key, "occurrence", request)


@router.get("/{webhook_key}/eco")
async def teste_de_eco(webhook_key: str):
    """Teste de eco do onboarding (US-04/T-04.2)."""
    db = SessionLocal()
    try:
        tenant = db.scalar(select(Tenant).where(Tenant.webhook_key == webhook_key))
        if tenant is None:
            raise HTTPException(status_code=401, detail="chave de webhook inválida")
        exige = config.WEBHOOK_EXIGE_ASSINATURA or bool(tenant.webhook_secret)
    finally:
        db.close()
    return {"ok": True, "servico": "DataVision ingest", "pronto_para": "Data Push YUV",
            "assinatura_hmac": "exigida" if exige else "opcional"}
