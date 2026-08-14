from datetime import datetime

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


# ----- status do caso (US-02) -----
S_AGUARDANDO_MIDIA = "aguardando_midia"
S_MIDIA_PARCIAL = "midia_parcial"
S_PRONTO = "pronto_analise"
S_ANALISANDO = "analisando"
S_CONCLUIDO = "concluido"
S_ERRO_MIDIA = "erro_midia"

# ----- vereditos / visibilidade (US-09) -----
V_CONFIRMADO = "confirmado"
V_REJEITADO = "rejeitado"
V_INCERTO = "incerto"
VIS_FEED = "feed"
VIS_SUPRIMIDO = "suprimido"
VIS_REVISAO = "revisao"


class Tenant(Base):
    """Empresa cliente (multi-tenant). Cada empresa é um cliente da YUV com sua
    própria API/token e contrato de pós-processamento avulso (faturado por análise)."""
    __tablename__ = "tenants"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    webhook_key: Mapped[str] = mapped_column(String(64), unique=True)
    portal_key: Mapped[str] = mapped_column(String(64), unique=True)
    # Conexão com a API da YUV (por cliente) — token guardado, exposto mascarado.
    yuv_api_base: Mapped[str | None] = mapped_column(Text, nullable=True)
    yuv_api_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Faturamento do pós-processamento avulso: preço por análise (BRL).
    # preco_analise_brl é o preço padrão; precos_modelo sobrepõe por modelo
    # (ex.: {"dms": 0.08, "epi": 0.05, "meu-modelo-custom": 0.12}).
    preco_analise_brl: Mapped[float] = mapped_column(Float, default=0.0)
    precos_modelo: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)   # suspensão pela plataforma
    # Integração segura — segredos SEMPRE cifrados em repouso (crypto.cifrar):
    yuv_push_token: Mapped[str | None] = mapped_column(String(200), nullable=True)       # token que a YUV envia no Data Push
    webhook_secret: Mapped[str | None] = mapped_column(String(200), nullable=True)       # HMAC da entrada
    result_callback_url: Mapped[str | None] = mapped_column(Text, nullable=True)          # retorno p/ cliente/YUV
    result_callback_secret: Mapped[str | None] = mapped_column(String(200), nullable=True)  # HMAC do retorno
    result_callback_policy: Mapped[str] = mapped_column(String(24), default="confirmado")   # confirmado|confirmado_incerto|todos|nenhum
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class User(Base):
    """Usuário do portal, vinculado a uma empresa (tenant). Login por e-mail/senha."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(120), default="")
    role: Mapped[str] = mapped_column(String(16), default="admin")   # admin | operador
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AccessLog(Base):
    """Log de acesso: autenticação e eventos sensíveis (login/cadastro/logout).
    tenant_id nulo em login falho (empresa ainda não resolvida)."""
    __tablename__ = "access_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(24), index=True)   # login_ok|login_falha|cadastro|logout
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(256), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class UsageCounter(Base):
    """Medição de faturamento: análises por VEÍCULO (IMEI) × MODELO por mês.
    'modelo' é o pacote de detecção (dms, epi, ou a key de um modelo
    personalizado) — a dimensão cresce junto com o catálogo de modelos."""
    __tablename__ = "usage_counters"
    __table_args__ = (UniqueConstraint("tenant_id", "imei", "ano_mes", "modelo",
                                       name="uq_usage"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    imei: Mapped[str] = mapped_column(String(32), index=True)
    ano_mes: Mapped[str] = mapped_column(String(7), index=True)      # "2026-08"
    modelo: Mapped[str] = mapped_column(String(64), default="geral", index=True)
    analises: Mapped[int] = mapped_column(Integer, default=0)
    ultima_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class IngestLog(Base):
    """Tudo que a YUV tentou mandar e nós RECUSAMOS (401/413) ou IGNORAMOS
    (IMEI não cadastrado, imagem descartada, canal não liberado, duplicado…).
    tenant_id nulo quando a webhook_key não resolve empresa."""
    __tablename__ = "ingest_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    endpoint: Mapped[str] = mapped_column(String(80), default="")
    motivo: Mapped[str] = mapped_column(String(32), index=True)   # token_invalido|imei_nao_cadastrado|…
    detalhe: Mapped[str] = mapped_column(String(240), default="")
    imei: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    file_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    http_status: Mapped[int] = mapped_column(Integer, default=200)  # 200=ack porém ignorado; 401/413=recusado
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class RawEvent(Base):
    """Payload bruto de todo webhook — idempotência por hash (T-01.3)."""
    __tablename__ = "raw_events"
    __table_args__ = (UniqueConstraint("tenant_id", "endpoint", "hash", name="uq_raw_idem"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    endpoint: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSON)
    hash: Mapped[str] = mapped_column(String(64), index=True)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Caso(Base):
    __tablename__ = "casos"
    # 1 caso por alarme físico (label) — absorve duplicata entre réplicas
    __table_args__ = (UniqueConstraint("tenant_id", "imei", "alarm_label_norm",
                                       name="uq_caso_alarme"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    imei: Mapped[str] = mapped_column(String(32), index=True)
    license_plate: Mapped[str] = mapped_column(String(16), default="")
    driver_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    driver_id: Mapped[int | None] = mapped_column(Integer, nullable=True)        # da YUV (pushAlarm/occurrence)
    occurrence_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)  # correlacionado do /occurrence
    camera_model: Mapped[str] = mapped_column(String(16), default="jc450")
    trigger_alarm_type_id: Mapped[int] = mapped_column(Integer)
    alarm_label_norm: Mapped[str] = mapped_column(String(64), index=True)
    detections: Mapped[list] = mapped_column(JSON)            # ["capacete","oculos","cinto"]
    status: Mapped[str] = mapped_column(String(24), default=S_AGUARDANDO_MIDIA, index=True)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    visibility: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    results: Mapped[list | None] = mapped_column(JSON, nullable=True)   # por detecção
    device_check: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # alerta do equipamento vs IA (falso alerta)
    fases: Mapped[list | None] = mapped_column(JSON, nullable=True)     # YOLO → VLM (custo/latência)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    speed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gate_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    grid_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    policy_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_brl: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    last_media_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    media_timeout_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # lease da análise
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_decision: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_audit_sample: Mapped[bool] = mapped_column(Boolean, default=False)

    alarms: Mapped[list["AlarmEvent"]] = relationship(back_populates="caso")
    medias: Mapped[list["Media"]] = relationship(back_populates="caso")


class Occurrence(Base):
    """Ocorrência do Data Push /occurrence da YUV. Guarda o occurrenceId para o
    retorno da tratativa (POST /occurrence/{id}/handle). Correlacionada ao caso
    por IMEI + janela de tempo (não há chave compartilhada com o pushAlarm)."""
    __tablename__ = "occurrences"
    __table_args__ = (UniqueConstraint("tenant_id", "occurrence_id", name="uq_occurrence"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    occurrence_id: Mapped[int] = mapped_column(Integer, index=True)
    imei: Mapped[str] = mapped_column(String(32), index=True)
    driver_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alarm_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    first_alarm_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_alarm_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    caso_id: Mapped[int | None] = mapped_column(ForeignKey("casos.id"), nullable=True, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class AlarmEvent(Base):
    """Alarmes agregados a um caso (dedupe por janela — US-05)."""
    __tablename__ = "alarm_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    caso_id: Mapped[int | None] = mapped_column(ForeignKey("casos.id"), nullable=True, index=True)
    alarm_type_id: Mapped[int] = mapped_column(Integer)
    alarm_label_norm: Mapped[str] = mapped_column(String(64), index=True)
    imei: Mapped[str] = mapped_column(String(32), index=True)
    gate_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    caso: Mapped[Caso | None] = relationship(back_populates="alarms")


class Media(Base):
    __tablename__ = "medias"
    __table_args__ = (UniqueConstraint("tenant_id", "file_name", name="uq_media_arquivo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    caso_id: Mapped[int | None] = mapped_column(ForeignKey("casos.id"), nullable=True, index=True)
    imei: Mapped[str] = mapped_column(String(32), index=True)
    alarm_label_norm: Mapped[str] = mapped_column(String(64), index=True)
    file_name: Mapped[str] = mapped_column(Text)
    channel: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(8), default="image")  # image|video
    source_url: Mapped[str] = mapped_column(Text)
    local_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="baixando")  # baixando|ok|erro
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    caso: Mapped[Caso | None] = relationship(back_populates="medias")


class PolicyVersion(Base):
    """Regras de negócio declarativas, versionadas (US-07/US-13)."""
    __tablename__ = "policy_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict] = mapped_column(JSON)
    author: Mapped[str] = mapped_column(String(120), default="sistema")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ModelVersion(Base):
    """Catálogo de modelos de IA com versões e status (US-14).

    tenant_id NULL = template global (catálogo base, seed). tenant_id definido =
    versão aprendida daquela empresa (few-shot da revisão humana) — isola os
    exemplos calibradores (que podem conter dados do cliente) por tenant."""
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    key: Mapped[str] = mapped_column(String(64), index=True)       # ex.: prompt-epi
    version: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(24))                  # vlm_prompt | simulado | cv
    stage: Mapped[str] = mapped_column(String(24), default="vlm")  # pre_filtro | regras | vlm
    status: Mapped[str] = mapped_column(String(16), default="producao")  # producao|shadow|arquivada
    detection_scope: Mapped[list] = mapped_column(JSON)            # detecções cobertas
    notes: Mapped[str] = mapped_column(Text, default="")
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("caso_id", name="uq_review_caso"),)  # 1 decisão por caso
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    caso_id: Mapped[int] = mapped_column(ForeignKey("casos.id"), index=True)
    decision: Mapped[str] = mapped_column(String(16))              # confirmado|rejeitado
    verdict_auto: Mapped[str | None] = mapped_column(String(16), nullable=True)
    author: Mapped[str] = mapped_column(String(120), default="analista")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    actor: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    caso_id: Mapped[int | None] = mapped_column(ForeignKey("casos.id"), nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(16), default="email")
    subject: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="registrada")  # v1: registra, não envia SMTP
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ResultDelivery(Base):
    """Retorno da análise ao sistema do cliente/YUV — assinado, com retry/backoff.
    Guardamos só o HOST do destino (nunca a URL inteira, que pode carregar token)."""
    __tablename__ = "result_deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    caso_id: Mapped[int] = mapped_column(ForeignKey("casos.id"), index=True)
    evento: Mapped[str] = mapped_column(String(40), default="analise.concluida")
    url_host: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(16), default="pendente", index=True)  # pendente|entregue|falha
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tentativas: Mapped[int] = mapped_column(Integer, default=0)
    proximo_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    ultimo_erro: Mapped[str | None] = mapped_column(String(240), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CasoTimeline(Base):
    __tablename__ = "caso_timeline"
    id: Mapped[int] = mapped_column(primary_key=True)
    caso_id: Mapped[int] = mapped_column(ForeignKey("casos.id"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    label: Mapped[str] = mapped_column(String(120))
    detail: Mapped[str] = mapped_column(Text, default="")


# ----- automações de saída (US-17): detecção → fluxo do cliente (n8n/Make/Zapier) -----
D_ENTREGUE = "entregue"
D_REGISTRADA = "registrada"   # e-mail sem SMTP: registrado, não enviado
D_FALHOU = "falhou"
D_PENDENTE = "pendente"
D_DESCARTADA = "descartada"


class Automation(Base):
    """Integração de saída por tenant: quando um caso é tratado, o DataVision
    entrega o evento ao fluxo de automação do cliente. O conector `webhook`
    cobre n8n/Make/Zapier/HTTP genérico (POST JSON assinado por HMAC); o
    conector `email` registra/dispara notificação. Filtros decidem o que dispara."""
    __tablename__ = "automations"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    connector: Mapped[str] = mapped_column(String(16), default="webhook")  # webhook | email | yuv
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # destino (webhook / base da API no conector yuv)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret: Mapped[str | None] = mapped_column(String(120), nullable=True)   # HMAC-SHA256
    headers: Mapped[dict] = mapped_column(JSON, default=dict)                # headers extras
    # destino (email)
    email_to: Mapped[str | None] = mapped_column(Text, nullable=True)        # csv de destinatários
    # gatilhos / filtros
    eventos: Mapped[list] = mapped_column(JSON, default=list)                # analise_concluida | revisao_humana
    vereditos: Mapped[list] = mapped_column(JSON, default=list)              # confirmado | rejeitado | incerto
    deteccoes: Mapped[list] = mapped_column(JSON, default=list)              # [] = todas
    grupos: Mapped[list] = mapped_column(JSON, default=list)                 # [] = todos os grupos
    min_confianca: Mapped[float] = mapped_column(Float, default=0.0)
    opcoes: Mapped[dict] = mapped_column(JSON, default=dict)                 # opções por conector (ex.: yuv: status_map, observacoes)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AutomationDelivery(Base):
    """Registro de cada tentativa de entrega — auditável e com retentativa (backoff)."""
    __tablename__ = "automation_deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    automation_id: Mapped[int] = mapped_column(ForeignKey("automations.id"), index=True)
    caso_id: Mapped[int | None] = mapped_column(ForeignKey("casos.id"), nullable=True, index=True)
    evento: Mapped[str] = mapped_column(String(32))
    connector: Mapped[str] = mapped_column(String(16), default="webhook")
    status: Mapped[str] = mapped_column(String(16), default=D_PENDENTE, index=True)
    tentativas: Mapped[int] = mapped_column(Integer, default=0)
    proximo_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    response_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
