"""Automações de saída (US-17): quando um caso é tratado, o DataVision entrega o
evento ao fluxo de automação do cliente — n8n, Make, Zapier ou qualquer HTTP
(conector `webhook`, POST JSON assinado por HMAC) e e-mail (conector `email`).

Filosofia: o DataVision **emite** um evento normalizado; o n8n & cia. já trazem
"todos os conectores" e fazem o fan-out para onde o cliente quiser (Slack, ERP,
planilha, WhatsApp…). Aqui cuidamos de: filtrar o que dispara, montar o payload,
assinar, entregar com retentativa (backoff) e registrar cada entrega (auditável).

Segue o mesmo princípio de "persistir e processar assíncrono" da ingestão: a
análise só cria as entregas (rápido, no banco); o worker as entrega em varredura.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import socket
from datetime import datetime, timedelta
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .db import SessionLocal
from .models import (D_DESCARTADA, D_ENTREGUE, D_FALHOU, D_PENDENTE,
                     D_REGISTRADA, V_CONFIRMADO, V_INCERTO, V_REJEITADO,
                     Automation, AutomationDelivery, Caso, Notification)
from .policy import DETECCOES_EPI, get_active_policy, grupo_do_imei

log = logging.getLogger("datavision.automations")

# Catálogo do que uma automação pode escutar (exposto ao portal).
EVENTO_ANALISE = "analise_concluida"     # a IA fechou o veredito
EVENTO_REVISAO = "revisao_humana"        # um analista decidiu na revisão
EVENTOS = {
    EVENTO_ANALISE: "Análise concluída (veredito da IA)",
    EVENTO_REVISAO: "Revisão humana (decisão do analista)",
}
VEREDITOS = {
    V_CONFIRMADO: "Infração confirmada",
    V_REJEITADO: "Sem infração (rejeitado)",
    V_INCERTO: "Incerto (revisão)",
}
CONECTORES = {
    "webhook": "Webhook (n8n · Make · Zapier · HTTP genérico)",
    "email": "E-mail",
    "yuv": "YUV (devolver tratativa da ocorrência)",
}
# Presets ajudam o portal a preencher o formulário.
PRESETS = {
    "n8n": {"connector": "webhook", "dica": "Cole a URL do nó Webhook do seu fluxo n8n."},
    "make": {"connector": "webhook", "dica": "Use a URL do módulo 'Custom webhook' do Make."},
    "zapier": {"connector": "webhook", "dica": "Use a URL do trigger 'Catch Hook' do Zapier."},
    "http": {"connector": "webhook", "dica": "Qualquer endpoint HTTP que aceite POST JSON."},
    "email": {"connector": "email", "dica": "Um ou mais e-mails separados por vírgula."},
    "yuv": {"connector": "yuv", "dica": "URL de callback que a YUV vai expor; recebe o resultado completo (ver docs/yuv/result-callback.md)."},
}
# Vereditos que a tratativa sugerida à YUV mapeia para o 'status' que ela usa.
YUV_VEREDITOS = [V_CONFIRMADO, V_REJEITADO, V_INCERTO]
# Versão do contrato do callback de resultado enviado à YUV.
RESULT_SCHEMA = "datavision.result.v1"


# --------------------------------------------------------------------------- #
#  Montagem do evento
# --------------------------------------------------------------------------- #
def _abs_url(caminho: str) -> str:
    base = config.PORTAL_BASE_URL
    return f"{base}{caminho}" if base else caminho


def montar_evento(caso: Caso, tipo_evento: str, grupo_nome: str | None = None) -> dict:
    """Payload normalizado entregue ao fluxo do cliente. Estável e autoexplicativo:
    é o contrato que o n8n & cia. consomem."""
    itens = [{
        "deteccao": i.get("deteccao"),
        "rotulo": DETECCOES_EPI.get(i.get("deteccao"), {}).get("rotulo", i.get("deteccao")),
        "veredito": i.get("veredito"),
        "status": i.get("status"),
        "confianca": i.get("confianca"),
        "evidencia": i.get("evidencia"),
    } for i in (caso.results or [])]
    infracoes = [i["rotulo"] for i in itens if i.get("status") == V_CONFIRMADO]
    return {
        "evento": tipo_evento,
        "emitido_em": datetime.utcnow().isoformat() + "Z",
        "tenant": {"id": caso.tenant_id},
        "caso": {
            "id": caso.id,
            "veredito": caso.verdict,
            "visibilidade": caso.visibility,
            "confianca": caso.confidence,
            "deteccoes": caso.detections,
            "infracoes": infracoes,
            "revisao": caso.review_decision,
            "occurrence_id": caso.occurrence_id,
            "driver_id": caso.driver_id,
            "criado_em": caso.created_at.isoformat() + "Z" if caso.created_at else None,
            "analisado_em": caso.analyzed_at.isoformat() + "Z" if caso.analyzed_at else None,
        },
        "veiculo": {
            "imei": caso.imei,
            "placa": caso.license_plate or None,
            "motorista": caso.driver_name,
            "motorista_id": caso.driver_id,
            "camera": caso.camera_model,
            "grupo": grupo_nome,
        },
        "gps": {"lat": caso.gps_lat, "lng": caso.gps_lng, "velocidade": caso.speed},
        "itens": itens,
        "modelo": {"key": caso.model_key, "versao": caso.model_version},
        "custo_brl": caso.cost_brl,
        # Evidência: URL assinada (token temporário) — a YUV/n8n baixa a grade sem
        # precisar da chave do portal. Cai para a rota autenticada se não houver segredo.
        "evidencias": {
            "grade": _url_grade(caso) if caso.grid_path else None,
            "portal": _abs_url(f"/portal/#caso/{caso.id}"),
        },
    }


def _url_grade(caso: Caso) -> str:
    if config.AUTH_SECRET:
        from .auth import gerar_token_evidencia
        return _abs_url(f"/api/portal/evidencia/{caso.id}/grade?t={gerar_token_evidencia(caso.id)}")
    return _abs_url(f"/api/portal/casos/{caso.id}/grade")   # requer X-Portal-Key


def evento_exemplo(tenant_id: int) -> dict:
    """Evento sintético para o botão 'Testar' — mesma forma de um evento real."""
    return {
        "evento": "teste",
        "emitido_em": datetime.utcnow().isoformat() + "Z",
        "tenant": {"id": tenant_id},
        "caso": {
            "id": 0, "veredito": V_CONFIRMADO, "visibilidade": "feed", "confianca": 0.97,
            "deteccoes": ["capacete"], "infracoes": ["Capacete de segurança"],
            "revisao": None, "occurrence_id": 154872, "driver_id": 102,
            "criado_em": None, "analisado_em": None,
        },
        "veiculo": {"imei": "0000000000", "placa": "TESTE-0000", "motorista": "Motorista Exemplo",
                    "motorista_id": 102, "camera": "jc450", "grupo": "Padrão (todos os veículos)"},
        "gps": {"lat": -25.4284, "lng": -49.2733, "velocidade": 42},
        "itens": [{"deteccao": "capacete", "rotulo": "Capacete de segurança",
                   "veredito": "infracao", "status": V_CONFIRMADO, "confianca": 0.97,
                   "evidencia": "evento de teste do DataVision"}],
        "modelo": {"key": "teste", "versao": "v1"}, "custo_brl": 0.0,
        "evidencias": {"grade": None, "portal": _abs_url("/portal/")},
    }


# --------------------------------------------------------------------------- #
#  Filtros: uma automação "casa" com um caso?
# --------------------------------------------------------------------------- #
def _deteccoes_alvo(caso: Caso) -> set[str]:
    """Detecções que o filtro deve considerar: as infrações CONFIRMADAS do caso
    (para 'agir quando X for infração'); se o caso não tem infração confirmada
    (rejeitado/incerto), cai para a cobertura, para não silenciar automações que
    escutam vereditos negativos por detecção."""
    infr = {i.get("deteccao") for i in (caso.results or []) if i.get("status") == V_CONFIRMADO}
    return infr or set(caso.detections or [])


def _casa(auto: Automation, caso: Caso, tipo_evento: str, grupo_nome: str | None) -> bool:
    if not auto.active:
        return False
    if auto.eventos and tipo_evento not in auto.eventos:
        return False
    if auto.vereditos and caso.verdict not in auto.vereditos:
        return False
    if auto.min_confianca and (caso.confidence or 0.0) < auto.min_confianca:
        return False
    if auto.deteccoes and not (set(auto.deteccoes) & _deteccoes_alvo(caso)):
        return False
    if auto.grupos and grupo_nome not in auto.grupos:
        return False
    return True


# --------------------------------------------------------------------------- #
#  Enfileiramento (chamado pela análise / revisão) — só cria as entregas
# --------------------------------------------------------------------------- #
def enfileirar_entregas(db: Session, caso: Caso, tipo_evento: str) -> int:
    """Cria uma entrega pendente por automação que casa com o caso. Rápido: só
    grava no banco. A entrega HTTP acontece depois, na varredura do worker."""
    autos = db.scalars(select(Automation).where(
        Automation.tenant_id == caso.tenant_id, Automation.active.is_(True))).all()
    if not autos:
        return 0
    pv = get_active_policy(db, caso.tenant_id)
    grupo_nome = grupo_do_imei(pv.config, caso.imei).get("nome") if pv else None
    evento = montar_evento(caso, tipo_evento, grupo_nome)   # idêntico p/ todas as automações do caso
    criadas = 0
    for auto in autos:
        if not _casa(auto, caso, tipo_evento, grupo_nome):
            continue
        db.add(AutomationDelivery(
            tenant_id=caso.tenant_id, automation_id=auto.id, caso_id=caso.id,
            evento=tipo_evento, connector=auto.connector, status=D_PENDENTE,
            proximo_retry_at=datetime.utcnow(), payload=evento,
        ))
        criadas += 1
    return criadas


# --------------------------------------------------------------------------- #
#  Entrega: webhook (HMAC) e e-mail
# --------------------------------------------------------------------------- #
def assinar(secret: str, corpo: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), corpo, hashlib.sha256).hexdigest()


def _validar_url_saida(url: str) -> None:
    """Anti-SSRF no destino do webhook (a URL é configurada pelo cliente, mas o
    servidor não pode ser usado para alcançar a rede interna)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"esquema não permitido: {parsed.scheme or '—'}")
    if parsed.scheme == "http" and not config.AUTOMACAO_PERMITIR_HOST_PRIVADO:
        raise ValueError("HTTPS obrigatório para destinos públicos")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("URL sem host")
    if config.AUTOMACAO_PERMITIR_HOST_PRIVADO:
        return                                     # dev / n8n auto-hospedado
    # Nota: o httpx re-resolve o DNS na hora do POST (janela de DNS-rebinding, como
    # em pipeline._url_segura). Risco baixo: a URL é do próprio cliente e follow_redirects
    # está desligado. Mitigação plena (pinar o IP resolvido) fica para uma evolução.
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ValueError(f"host não resolve: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("destino resolve para IP privado/reservado")


def _entregar_webhook(auto: Automation, evento: dict,
                      entrega_id: int | None = None) -> tuple[int, str | None]:
    if not auto.url:
        raise ValueError("automação sem URL de destino")
    _validar_url_saida(auto.url)
    corpo = json.dumps(evento, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "DataVision-Automations/1",
        "X-DataVision-Event": str(evento.get("evento", "")),
    }
    if entrega_id is not None:                        # dedupe no receptor (at-least-once)
        headers["X-DataVision-Delivery"] = str(entrega_id)
    if isinstance(auto.headers, dict):
        headers.update({str(k): str(v) for k, v in auto.headers.items()})
    if auto.secret:
        headers["X-DataVision-Signature"] = assinar(auto.secret, corpo)
    r = httpx.post(auto.url, content=corpo, headers=headers,
                   timeout=config.AUTOMACAO_TIMEOUT_SEG, follow_redirects=False)
    r.raise_for_status()
    return r.status_code, None


def _limpo(valor: str) -> str:
    """Remove CR/LF — dado externo (placa/imei) não pode injetar headers no e-mail."""
    return str(valor or "").replace("\r", " ").replace("\n", " ").strip()


def _entregar_email(db: Session, auto: Automation, evento: dict) -> tuple[int, str | None]:
    caso = evento.get("caso", {})
    veic = evento.get("veiculo", {})
    infr = ", ".join(caso.get("infracoes") or []) or (caso.get("veredito") or "evento")
    assunto = _limpo(f"[DataVision] {infr} — {veic.get('placa') or veic.get('imei')}")
    destinos = [_limpo(e) for e in (auto.email_to or "").split(",") if e.strip()]
    if not destinos:
        raise ValueError("automação de e-mail sem destinatários")
    caso_id = (caso.get("id") or None)             # 0/None (teste) → sem Notification

    def _registrar(status: str) -> None:
        if caso_id:                                # só registra vinculado a um caso real
            db.add(Notification(tenant_id=auto.tenant_id, caso_id=caso_id,
                                channel="email", subject=assunto, status=status))

    if not config.SMTP_HOST:                        # v1 sem SMTP: registrada, não enviada
        _registrar("registrada")
        return 0, D_REGISTRADA
    _enviar_smtp(destinos, assunto, evento)         # falha aqui → retry, sem Notification duplicada
    _registrar("enviada")
    return 250, None                                # 250 = SMTP OK → D_ENTREGUE


def _enviar_smtp(destinos: list[str], assunto: str, evento: dict) -> None:
    import smtplib
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["From"] = config.SMTP_FROM
    msg["To"] = ", ".join(destinos)
    msg["Subject"] = assunto
    msg.set_content(json.dumps(evento, ensure_ascii=False, indent=2))
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=config.AUTOMACAO_TIMEOUT_SEG) as s:
        if config.SMTP_TLS:
            s.starttls()
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASS)
        s.send_message(msg)


def _render_obs(template: str, caso: dict) -> str:
    """Interpola o texto da observação da tratativa de forma segura (sem KeyError)."""
    campos = {
        "infracoes": ", ".join(caso.get("infracoes") or []) or "sem infração",
        "veredito": caso.get("veredito") or "",
        "confianca": caso.get("confianca") or "",
        "caso_id": caso.get("id") or "",
    }
    out = template or "DataVision: {veredito} — {infracoes}"
    for k, v in campos.items():
        out = out.replace("{" + k + "}", str(v))
    return _limpo(out)[:1000]


def _tratativa_sugerida(caso: dict, opcoes: dict) -> dict | None:
    """Bloco pronto para a YUV chamar a própria Tratativa (/occurrence/{id}/handle):
    veredito mapeado para o `status` que ela usa + observação + driverId. Só é
    incluído quando há mapeamento de status para o veredito do caso."""
    status = (opcoes.get("status_map") or {}).get(caso.get("veredito"))
    if not status:
        return None
    driver_id = caso.get("driver_id")
    if driver_id is None:
        driver_id = opcoes.get("driver_id_default")
    return {
        "driverId": int(driver_id) if driver_id is not None else None,
        "status": status,
        "observations": _render_obs(opcoes.get("observacoes"), caso),
    }


def montar_payload_yuv(evento: dict, opcoes: dict) -> dict:
    """Contrato do callback de resultado que a YUV implementa (schema versionado).
    Documentado em docs/yuv/result-callback.md."""
    caso = evento.get("caso") or {}
    veic = evento.get("veiculo") or {}
    return {
        "schema": RESULT_SCHEMA,
        "evento": evento.get("evento"),
        "emitido_em": evento.get("emitido_em"),
        "occurrenceId": caso.get("occurrence_id"),      # null se o /occurrence não foi correlacionado
        "resultado": {
            "veredito": caso.get("veredito"),
            "confianca": caso.get("confianca"),
            "infracoes": caso.get("infracoes") or [],
            "revisao": caso.get("revisao"),
            "itens": evento.get("itens") or [],
        },
        "veiculo": {"imei": veic.get("imei"), "placa": veic.get("placa"),
                    "motorista": veic.get("motorista"), "driverId": veic.get("motorista_id")},
        "caso": {"id": caso.get("id"), "criado_em": caso.get("criado_em"),
                 "analisado_em": caso.get("analisado_em")},
        "modelo": evento.get("modelo"),
        "evidencias": evento.get("evidencias"),
        "tratativa_sugerida": _tratativa_sugerida(caso, opcoes),
    }


def _entregar_yuv(db: Session, auto: Automation, evento: dict,
                  entrega_id: int | None = None) -> tuple[int, str | None]:
    """Devolve o resultado à YUV: POST na URL de callback que a YUV expõe, com o
    payload de resultado (schema `datavision.result.v1`). O `occurrenceId` (do
    Data Push /occurrence, correlacionado ao caso) vai no corpo para a YUV amarrar
    à ocorrência. O snapshot já é atualizado em _atualizar_payload (correlação tardia)."""
    url = (auto.url or "").strip()
    if not url:
        raise ValueError("conector YUV sem URL de callback (endpoint que a YUV vai expor)")
    _validar_url_saida(url)
    corpo = json.dumps(montar_payload_yuv(evento, auto.opcoes or {}),
                       ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "DataVision-Automations/1",
               "X-DataVision-Event": str(evento.get("evento", "")),
               "X-DataVision-Schema": RESULT_SCHEMA}
    if entrega_id is not None:                        # dedupe no receptor (at-least-once)
        headers["X-DataVision-Delivery"] = str(entrega_id)
    if isinstance(auto.headers, dict):
        headers.update({str(k): str(v) for k, v in auto.headers.items()})
    if auto.secret:
        headers["X-DataVision-Signature"] = assinar(auto.secret, corpo)
    r = httpx.post(url, content=corpo, headers=headers,
                   timeout=config.AUTOMACAO_TIMEOUT_SEG, follow_redirects=False)
    r.raise_for_status()
    return r.status_code, None


def _entregar(db: Session, auto: Automation, evento: dict,
              entrega_id: int | None = None) -> tuple[int, str | None]:
    """Retorna (código, status_override). status_override != None força o status
    da entrega (ex.: 'registrada' para e-mail sem SMTP); None → 'entregue'."""
    if auto.connector == "email":
        return _entregar_email(db, auto, evento)
    if auto.connector == "yuv":
        return _entregar_yuv(db, auto, evento, entrega_id)
    return _entregar_webhook(auto, evento, entrega_id)


# --------------------------------------------------------------------------- #
#  Varredura de entregas pendentes (worker) + teste manual
# --------------------------------------------------------------------------- #
def _agendar_retry(entrega: AutomationDelivery) -> None:
    """Backoff exponencial limitado; esgota tentativas → falhou definitivo."""
    entrega.tentativas += 1
    if entrega.tentativas >= config.AUTOMACAO_MAX_TENTATIVAS:
        entrega.status = D_FALHOU
        entrega.proximo_retry_at = None
        return
    atraso = min(2 ** entrega.tentativas, 720) * config.AUTOMACAO_BACKOFF_BASE_SEG
    entrega.status = D_PENDENTE
    entrega.proximo_retry_at = datetime.utcnow() + timedelta(seconds=atraso)


def _atualizar_payload(db: Session, entrega: AutomationDelivery) -> None:
    """Antes de entregar, atualiza o snapshot com occurrenceId/driverId frescos do
    caso — a ocorrência pode ter correlacionado depois do enfileiramento. Vale para
    TODOS os conectores (webhook/e-mail/YUV), não só o YUV."""
    if not entrega.caso_id:
        return
    caso = db.get(Caso, entrega.caso_id)
    if caso is None:
        return
    p = dict(entrega.payload or {})
    c = dict(p.get("caso") or {})
    c["occurrence_id"] = caso.occurrence_id
    c["driver_id"] = caso.driver_id
    p["caso"] = c
    v = dict(p.get("veiculo") or {})
    v["motorista_id"] = caso.driver_id
    p["veiculo"] = v
    entrega.payload = p                               # novo dict → SQLAlchemy detecta a mudança


def _processar_uma(db: Session, entrega: AutomationDelivery) -> None:
    auto = db.get(Automation, entrega.automation_id)
    if auto is None or not auto.active:
        entrega.status = D_DESCARTADA
        entrega.erro = "automação inexistente ou inativa"
        entrega.proximo_retry_at = None
        return
    _atualizar_payload(db, entrega)
    try:
        code, status_override = _entregar(db, auto, entrega.payload, entrega.id)
        entrega.status = status_override or D_ENTREGUE
        entrega.response_code = code
        entrega.erro = None
        entrega.delivered_at = datetime.utcnow()
        entrega.proximo_retry_at = None
        entrega.tentativas += 1
    except httpx.HTTPStatusError as exc:
        entrega.response_code = exc.response.status_code
        entrega.erro = f"HTTP {exc.response.status_code}"
        _agendar_retry(entrega)
    except Exception as exc:                        # noqa: BLE001
        entrega.response_code = None
        entrega.erro = f"{type(exc).__name__}: {exc}"[:280]
        _agendar_retry(entrega)


def _reivindicar(db: Session, entrega: AutomationDelivery) -> bool:
    """Claim atômico (lease): move proximo_retry_at para o futuro só se o valor
    observado não mudou. Garante que, com múltiplos workers/processos, uma entrega
    seja processada por apenas um; e, em caso de crash, ela volta a ficar elegível
    quando o lease expira (não fica presa)."""
    observado = entrega.proximo_retry_at
    lease = datetime.utcnow() + timedelta(seconds=config.AUTOMACAO_TIMEOUT_SEG * 2 + 5)
    afetadas = db.query(AutomationDelivery).filter(
        AutomationDelivery.id == entrega.id,
        AutomationDelivery.status == D_PENDENTE,
        AutomationDelivery.proximo_retry_at == observado,
    ).update({AutomationDelivery.proximo_retry_at: lease}, synchronize_session=False)
    db.commit()
    return afetadas == 1


def varrer_entregas() -> None:
    """Entrega um lote de pendentes cujo horário de retry já venceu. Roda no
    worker de automações (thread própria) — nunca no caminho da análise."""
    db = SessionLocal()
    try:
        agora = datetime.utcnow()
        pendentes = db.scalars(select(AutomationDelivery).where(
            AutomationDelivery.status == D_PENDENTE,
            AutomationDelivery.proximo_retry_at.isnot(None),
            AutomationDelivery.proximo_retry_at <= agora,
        ).order_by(AutomationDelivery.proximo_retry_at).limit(config.AUTOMACAO_LOTE)).all()
        for entrega in pendentes:
            if not _reivindicar(db, entrega):       # outro worker já pegou
                continue
            _processar_uma(db, entrega)
            db.commit()
    finally:
        db.close()


async def worker_loop() -> None:
    """Worker dedicado às entregas — isolado do pipeline para que uma integração
    lenta do cliente não bloqueie a análise, a ingestão nem o download de mídia."""
    import asyncio
    from . import monitoring
    log.info("worker de automações iniciado (varredura a cada %.0fs)", config.SWEEP_INTERVALO_SEG)
    while True:
        try:
            monitoring.bater("automacoes")           # heartbeat de saúde
            await asyncio.to_thread(varrer_entregas)
        except asyncio.CancelledError:
            raise
        except Exception:                              # noqa: BLE001
            log.exception("erro no worker de automações")
        await asyncio.sleep(config.SWEEP_INTERVALO_SEG)


def testar(db: Session, auto: Automation) -> dict:
    """Dispara um evento de teste imediatamente e devolve o resultado (para o portal).
    Para o conector YUV é um DRY-RUN: valida a URL/segredo e monta o payload, mas NÃO
    posta no endpoint real da YUV (evita enviar um resultado falso à ocorrência)."""
    if auto.connector == "yuv":
        try:
            url = (auto.url or "").strip()
            if not url:
                raise ValueError("conector YUV sem URL de callback")
            _validar_url_saida(url)
            preview = montar_payload_yuv(evento_exemplo(auto.tenant_id), auto.opcoes or {})
            return {"ok": True, "status": "dry-run (YUV não é chamada no teste)",
                    "response_code": None, "erro": None, "preview": preview}
        except Exception as exc:                       # noqa: BLE001
            return {"ok": False, "status": "dry-run", "response_code": None,
                    "erro": f"{type(exc).__name__}: {exc}"}
    evento = evento_exemplo(auto.tenant_id)
    entrega = AutomationDelivery(
        tenant_id=auto.tenant_id, automation_id=auto.id, caso_id=None,
        evento="teste", connector=auto.connector, status=D_PENDENTE, payload=evento,
    )
    db.add(entrega)
    db.flush()
    _processar_uma(db, entrega)
    if entrega.status not in (D_ENTREGUE, D_REGISTRADA):   # teste não fica em retry no worker
        entrega.status = D_FALHOU
        entrega.proximo_retry_at = None
    db.commit()
    return {
        "ok": entrega.status in (D_ENTREGUE, D_REGISTRADA),
        "status": entrega.status,
        "response_code": entrega.response_code,
        "erro": entrega.erro,
    }
