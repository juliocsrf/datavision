"""Pipeline: correlação (US-02), mídia (US-03), dedupe (US-05), keyframes (US-06),
análise (US-08) e veredito/visibilidade (US-09). Processamento assíncrono após o
ack do webhook — fila em memória + varredor periódico."""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import httpx
from PIL import Image, ImageDraw
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config, crypto, security
from .analyzers import analisar_em_cadeia
from .db import SessionLocal
from .models import (S_AGUARDANDO_MIDIA, S_ANALISANDO, S_CONCLUIDO,
                     S_ERRO_MIDIA, S_MIDIA_PARCIAL, S_PRONTO, V_CONFIRMADO,
                     V_INCERTO, V_REJEITADO, VIS_FEED, VIS_REVISAO,
                     VIS_SUPRIMIDO, AlarmEvent, Caso, CasoTimeline, Media,
                     Notification, Occurrence, RawEvent, ResultDelivery,
                     Tenant, UsageCounter)
from .policy import (DETECCOES_EPI, canais_do_imei, config_da_deteccao,
                     deteccoes_do_imei, frames_para_caso, get_active_policy,
                     grupo_do_imei, imei_cadastrado, janela_dedupe_min,
                     modelo_do_grupo, resolver_deteccoes,
                     resolver_deteccoes_grupo, somente_imeis_cadastrados)
from .yuv_utils import normalize_alarm_label, parse_file_name

log = logging.getLogger("datavision.pipeline")

# Recriada no lifespan (main.py) para ligar ao event loop em execução — evita que a
# fila fique presa a um loop antigo (produção: 1 loop; testes: vários TestClient).
fila: asyncio.Queue = asyncio.Queue()


def timeline(db: Session, caso_id: int, label: str, detail: str = "") -> None:
    db.add(CasoTimeline(caso_id=caso_id, label=label, detail=detail))


def _checar_alerta_equipamento(db: Session, caso: Caso) -> None:
    """Índice de falso alerta: o EQUIPAMENTO alertou X (alarmTypeId); a IA confirmou?
    Se não confirmou, é falso alerta da câmera que a IA pegou — e registramos o que a
    IA viu no lugar. É o coração do valor da reanálise."""
    from .policy import ALARME_PARA_DETECCAO
    origem = ALARME_PARA_DETECCAO.get(caso.trigger_alarm_type_id)
    if not origem:
        return
    itens = {i["deteccao"]: i for i in (caso.results or [])}
    it = itens.get(origem)
    if it is None:
        return
    v = it.get("veredito")
    outros = [d for d, i in itens.items() if d != origem and i.get("veredito") == "infracao"]
    resultado = "confirmado" if v == "infracao" else (
        "nao_visivel" if v == "nao_visivel" else "falso_alerta")
    caso.device_check = {"alarm_type_id": caso.trigger_alarm_type_id, "deteccao": origem,
                         "ia_veredito": v, "resultado": resultado, "outros_achados": outros}
    if resultado == "falso_alerta":
        timeline(db, caso.id, "FALSO ALERTA do equipamento (IA corrigiu)",
                 f"câmera alertou '{origem}', IA não confirmou"
                 + (f" · IA detectou no lugar: {', '.join(outros)}" if outros else " · nada detectado"))
    elif resultado == "confirmado":
        timeline(db, caso.id, "Alerta do equipamento CONFIRMADO pela IA", f"'{origem}' verdadeiro")


def _midia_dms(m: "Media", camera_model: str | None) -> bool:
    """A mídia é da câmera DMS (interna)? Regra pragmática: FRONTAL é o canal 1 em
    todas as famílias da tabela (e o marcador F do formato EVENT) — todo o resto
    (2/3 conforme o modelo, marcador I, canal desconhecido) conta como DMS.
    Obs.: o `camera_model` vem do PATH do webhook (não do device real), então
    exigir o canal exato do modelo estrangulava a fila — não confiar nele aqui."""
    ch = m.channel or 0
    return ch not in (1, config.CANAL_MARCADOR_FRONTAL)


def log_ingestao(db: Session, tenant_id: int | None, endpoint: str, motivo: str,
                 detalhe: str = "", imei: str | None = None,
                 file_name: str | None = None, http_status: int = 200) -> None:
    """Registra o que a YUV mandou e foi RECUSADO ou IGNORADO (tela Log YUV)."""
    from .models import IngestLog
    db.add(IngestLog(tenant_id=tenant_id, endpoint=endpoint, motivo=motivo,
                     detalhe=detalhe[:240], imei=imei, file_name=file_name,
                     http_status=http_status))


# --------------------------------------------------------------------------- #
#  pushAlarm → caso (correlação + dedupe)
# --------------------------------------------------------------------------- #
def _parse_dt(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def processar_push_alarm(db: Session, tenant: Tenant, item: dict, camera_model: str) -> None:
    alarm_type_id = int(item.get("alarmTypeId") or 0)
    imei = str(item.get("imei") or "")
    label = normalize_alarm_label(item.get("alarmLabel"))
    if not imei or not alarm_type_id:
        return

    pv = get_active_policy(db, tenant.id)
    policy = pv.config if pv else {"grupos": []}

    # Frota cadastrada: a YUV manda a frota TODA — quando o filtro está ligado,
    # IMEI fora dos grupos é só arquivado (sem caso, sem download, sem custo).
    if somente_imeis_cadastrados(policy) and not imei_cadastrado(policy, imei):
        db.add(AlarmEvent(tenant_id=tenant.id, alarm_type_id=alarm_type_id,
                          alarm_label_norm=label, imei=imei,
                          gate_time=_parse_dt(item.get("gateTime")), payload=item))
        log_ingestao(db, tenant.id, "pushAlarm", "imei_nao_cadastrado",
                     f"alarmTypeId {alarm_type_id} arquivado sem análise", imei=imei)
        db.commit()
        log.info("alarme de IMEI não cadastrado arquivado (…%s)", imei[-4:])
        return

    det_cfg = deteccoes_do_imei(policy, imei)               # grupo do IMEI
    grupo_cfg = grupo_do_imei(policy, imei)
    grupo = grupo_cfg.get("nome", "—")
    detections = resolver_deteccoes_grupo(grupo_cfg, alarm_type_id, f"{imei}:{label}")

    alarme = AlarmEvent(
        tenant_id=tenant.id, alarm_type_id=alarm_type_id, alarm_label_norm=label,
        imei=imei, gate_time=_parse_dt(item.get("gateTime")), payload=item,
    )
    db.add(alarme)

    if not detections:            # nenhum módulo ativo dispara → só arquivado
        # mídia deste label que chegou ANTES do alarme: descarta (não será analisada)
        for m in db.scalars(select(Media).where(
                Media.tenant_id == tenant.id, Media.alarm_label_norm == label,
                Media.caso_id.is_(None))):
            if m.local_path:
                Path(m.local_path).unlink(missing_ok=True)
                m.local_path = None
            m.status = "descartada_sem_alarme"
        db.commit()
        return

    # mesmo label = mesmo alarme físico (retransmissão) → mesmo caso
    caso = db.scalar(select(Caso).where(
        Caso.tenant_id == tenant.id, Caso.imei == imei, Caso.alarm_label_norm == label))

    if caso is None:
        # dedupe por janela: mesmo device + mesmo conjunto de detecções (US-05)
        janela = janela_dedupe_min(det_cfg, detections)
        limite = datetime.utcnow() - timedelta(minutes=janela)
        candidato = db.scalar(
            select(Caso).where(
                Caso.tenant_id == tenant.id, Caso.imei == imei,
                Caso.created_at >= limite,
                Caso.status.in_([S_AGUARDANDO_MIDIA, S_MIDIA_PARCIAL, S_PRONTO, S_ANALISANDO]),
            ).order_by(Caso.created_at.desc()))
        if candidato and set(candidato.detections) == set(detections):
            caso = candidato
            timeline(db, caso.id, "Alarme agregado ao caso (dedupe)",
                     f"alarmTypeId {alarm_type_id} · janela {janela} min")

    if caso is None:
        novo = Caso(
            tenant_id=tenant.id, imei=imei,
            license_plate=str(item.get("licensePlate") or ""),
            driver_name=item.get("driverName"),
            driver_id=item.get("driverId"),
            camera_model=camera_model,
            trigger_alarm_type_id=alarm_type_id,
            alarm_label_norm=label, detections=detections,
            gps_lat=item.get("latitude"), gps_lng=item.get("longitude"),
            speed=item.get("speed"), gate_time=_parse_dt(item.get("gateTime")),
            policy_version=pv.version if pv else None,
            media_timeout_at=datetime.utcnow() + timedelta(seconds=config.TIMEOUT_MIDIA_SEG),
        )
        try:
            with db.begin_nested():                # unique (tenant,imei,label): réplica perdedora
                db.add(novo)                       # não duplica caso/análise/cobrança
                db.flush()
            caso = novo
            timeline(db, caso.id, "pushAlarm recebido da YUV",
                     f"alarmTypeId {alarm_type_id} · grupo '{grupo}' · detecções: {', '.join(detections)}")
            timeline(db, caso.id, "Pré-fila — aguardando o vídeo",
                     "o alarme chega antes do vídeo (conexão da câmera); só entra na fila de "
                     f"análise quando o vídeo chegar (espera até {config.TIMEOUT_MIDIA_SEG // 60} min)")
            _vincular_occurrence_ao_caso(db, caso)  # ocorrência que já chegou antes (fora de ordem)
        except Exception:                          # outra réplica criou antes → usa o existente
            caso = db.scalar(select(Caso).where(
                Caso.tenant_id == tenant.id, Caso.imei == imei,
                Caso.alarm_label_norm == label))
            if caso is None:
                return

    alarme.caso_id = caso.id

    # mídia órfã que chegou antes do alarme (fora de ordem — US-02)
    orfas = db.scalars(select(Media).where(
        Media.tenant_id == tenant.id, Media.imei == imei,
        Media.alarm_label_norm.in_([label, ""]), Media.caso_id.is_(None))).all()
    for m in orfas:
        m.caso_id = caso.id
        caso.last_media_at = datetime.utcnow()
        if caso.status == S_AGUARDANDO_MIDIA:
            caso.status = S_MIDIA_PARCIAL
        timeline(db, caso.id, "Mídia vinculada ao caso", f"{m.file_name} (chegou antes do alarme)")

    # O pushAlarm real DECLARA os arquivos do evento (campo `files`): pré-registra
    # cada um já vinculado ao caso — o pushAlarmFile baixa direto no registro certo
    # (correlação exata, sem depender de label/ordem).
    for fn in (item.get("files") or []):
        pf = parse_file_name(str(fn))
        if not pf:
            continue
        if config.SOMENTE_VIDEO and pf.kind == "image":
            continue                                   # imagem seria descartada de todo modo
        if config.SOMENTE_VIDEO and config.EXIGE_VIDEO_DMS \
                and pf.kind == "video" and pf.tipo in (config.CANAL_MARCADOR_FRONTAL, 1):
            continue                                   # frontal não entra na análise
        if db.scalar(select(Media).where(Media.tenant_id == tenant.id,
                                         Media.file_name == str(fn))):
            continue
        db.add(Media(tenant_id=tenant.id, imei=pf.imei,
                     alarm_label_norm=caso.alarm_label_norm, file_name=str(fn),
                     channel=pf.tipo, seq=pf.seq, kind=pf.kind,
                     source_url="", status="aguardando", caso_id=caso.id))
    db.commit()


# --------------------------------------------------------------------------- #
#  pushAlarmFile → download imediato + vínculo (US-03/T-03.1)
# --------------------------------------------------------------------------- #
def _url_segura(url: str) -> str:
    """Guardas anti-SSRF: a URL vem de fora e nunca é logada por inteiro."""
    import ipaddress
    import socket
    parsed = urlparse(url)
    if parsed.scheme == "file":
        if not config.DEV_MODE:
            raise ValueError("file:// só em modo dev")
        return "file://…"
    if parsed.scheme != "https" and not (config.DEV_MODE and parsed.scheme == "http"):
        raise ValueError(f"esquema não permitido: {parsed.scheme}")
    host = (parsed.hostname or "").lower()
    if not any(host == p or host.endswith("." + p) for p in config.MEDIA_HOSTS_PERMITIDOS):
        raise ValueError(f"host fora da allowlist: {host}")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ValueError(f"host não resolve: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if host not in ("localhost", "127.0.0.1") and (
                ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved):
            raise ValueError("host resolve para IP privado/reservado")
    return f"{parsed.scheme}://{host}/…"             # forma segura p/ log


def _baixar(url: str, destino: Path) -> int:
    destino.parent.mkdir(parents=True, exist_ok=True)
    _url_segura(url)
    parsed = urlparse(url)
    limite = config.MEDIA_MAX_MB * 1024 * 1024
    if parsed.scheme == "file":                       # modo dev/simulador
        origem = Path(url2pathname(parsed.path))
        if origem.stat().st_size > limite:
            raise ValueError("mídia acima do limite")
        shutil.copyfile(origem, destino)
        return destino.stat().st_size
    # HEAD antes do download; sem redirects; teto de tamanho aplicado no stream
    try:
        head = httpx.head(url, timeout=15, follow_redirects=False)
        tam = int(head.headers.get("content-length") or 0)
        if tam > limite:
            raise ValueError(f"mídia acima do limite ({tam} bytes)")
    except httpx.HTTPError:
        pass                                          # nem todo storage responde HEAD
    baixado = 0
    with httpx.stream("GET", url, timeout=60, follow_redirects=False) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for chunk in r.iter_bytes():
                baixado += len(chunk)
                if baixado > limite:
                    raise ValueError("mídia excedeu o limite durante o download")
                f.write(chunk)
    return destino.stat().st_size


def processar_push_alarm_file(db: Session, tenant: Tenant, item: dict) -> None:
    file_name = str(item.get("fileName") or "")
    url = str(item.get("url") or "")
    parsed = parse_file_name(file_name)
    if not parsed or not url:
        log_ingestao(db, tenant.id, "pushAlarmFile", "nome_fora_padrao",
                     "fileName fora do padrão {imei}_{label}_{tipo}_{seq}", file_name=file_name)
        db.commit()
        log.warning("pushAlarmFile ignorado (nome fora do padrão): %s", file_name)
        return

    # A análise é sobre o VÍDEO — imagem do Data Push é descartada (nem baixa).
    if config.SOMENTE_VIDEO and parsed.kind == "image":
        log_ingestao(db, tenant.id, "pushAlarmFile", "imagem_descartada",
                     f"análise usa vídeo · canal {parsed.tipo}", imei=parsed.imei, file_name=file_name)
        db.commit()
        log.info("imagem descartada (análise usa vídeo): canal %s (…%s)",
                 parsed.tipo, parsed.imei[-4:])
        return

    ja_existe = db.scalar(select(Media).where(
        Media.tenant_id == tenant.id, Media.file_name == file_name))
    # Pré-registrada pelo pushAlarm (campo `files`) e ainda sem download → seguimos
    # para baixar NELA; qualquer outro caso de repetição é retransmissão da YUV.
    if ja_existe is not None and not (ja_existe.status == "aguardando" and not ja_existe.local_path):
        return

    pv = get_active_policy(db, tenant.id)
    policy = pv.config if pv else {"grupos": []}
    # Frota cadastrada: IMEI fora dos grupos não baixa mídia (custo zero).
    if somente_imeis_cadastrados(policy) and not imei_cadastrado(policy, parsed.imei):
        log_ingestao(db, tenant.id, "pushAlarmFile", "imei_nao_cadastrado",
                     "mídia de IMEI fora dos grupos — não baixada", imei=parsed.imei, file_name=file_name)
        db.commit()
        log.info("mídia de IMEI não cadastrado ignorada (…%s)", parsed.imei[-4:])
        return
    # Vídeo declaradamente FRONTAL (marcador F do formato EVENT): a análise é só
    # DMS — nem baixa (custo zero).
    if config.SOMENTE_VIDEO and config.EXIGE_VIDEO_DMS \
            and parsed.kind == "video" \
            and parsed.tipo in (config.CANAL_MARCADOR_FRONTAL, 1):
        log_ingestao(db, tenant.id, "pushAlarmFile", "video_nao_dms",
                     "vídeo da câmera FRONTAL (marcador F / canal 1) — análise usa só a DMS",
                     imei=parsed.imei, file_name=file_name)
        db.commit()
        return

    # Canais liberados no cadastro do IMEI: mídia de outro canal é ignorada.
    canais = canais_do_imei(policy, parsed.imei)
    if canais and 0 < parsed.tipo < 90 and parsed.tipo not in canais:   # 0/98/99 = marcadores, não filtra
        log_ingestao(db, tenant.id, "pushAlarmFile", "canal_nao_liberado",
                     f"canal {parsed.tipo} fora dos liberados {canais}", imei=parsed.imei, file_name=file_name)
        db.commit()
        log.info("mídia ignorada: canal %s fora dos liberados %s (…%s)",
                 parsed.tipo, canais, parsed.imei[-4:])
        return

    # Antes de gastar download: se o ALARME deste label já chegou e NÃO virou caso
    # (alarmTypeId fora dos gatilhos da política), a mídia não interessa.
    if parsed.label:
        ae = db.scalar(select(AlarmEvent).where(
            AlarmEvent.tenant_id == tenant.id,
            AlarmEvent.alarm_label_norm == parsed.label).order_by(AlarmEvent.id.desc()))
        if ae is not None and ae.caso_id is None:
            log_ingestao(db, tenant.id, "pushAlarmFile", "alarme_nao_mapeado",
                         f"alarmTypeId {ae.alarm_type_id} não dispara nenhuma detecção — mídia não baixada",
                         imei=parsed.imei, file_name=file_name)
            db.commit()
            return

    if ja_existe is not None:                         # pré-registrada pelo pushAlarm (files)
        media = ja_existe
        media.source_url = url
        media.status = "baixando"
    else:
        media = Media(
            tenant_id=tenant.id, imei=parsed.imei, alarm_label_norm=parsed.label,
            file_name=file_name, channel=parsed.tipo, seq=parsed.seq,
            kind=parsed.kind, source_url=url,
        )
        try:
            with db.begin_nested():                   # unique (tenant,file_name): réplica
                db.add(media)                         # perdedora não duplica download
                db.flush()
        except Exception:                             # outra réplica registrou antes
            return

    dia = datetime.utcnow().strftime("%Y-%m-%d")
    destino = config.MEDIA_DIR / tenant.key / parsed.imei / dia / file_name
    try:
        media.size_bytes = _baixar(url, destino)      # nunca depender da URL da YUV depois
        media.local_path = str(destino)
        media.status = "ok"
    except Exception as exc:                          # noqa: BLE001
        media.status = "erro"
        # nunca logar a URL completa (pode carregar credencial temporária)
        log.error("falha ao baixar mídia %s: %s", file_name, type(exc).__name__)

    if media.caso_id:                                  # pré-vinculada pelo pushAlarm (files)
        caso = db.get(Caso, media.caso_id)
    elif parsed.label:
        caso = db.scalar(select(Caso).where(
            Caso.tenant_id == tenant.id, Caso.imei == parsed.imei,
            Caso.alarm_label_norm == parsed.label))
        if caso is None:
            # Alarme foi FUNDIDO por dedupe num caso com OUTRO label — o AlarmEvent
            # guarda label→caso. Sem isso o vídeo do 2º alarme ficava órfão.
            ae = db.scalar(select(AlarmEvent).where(
                AlarmEvent.tenant_id == tenant.id,
                AlarmEvent.alarm_label_norm == parsed.label,
                AlarmEvent.caso_id.isnot(None)).order_by(AlarmEvent.id.desc()))
            caso = db.get(Caso, ae.caso_id) if ae else None
    else:
        # Formato EVENT_ (real): sem label no nome → o alarme chegou antes (pré-fila);
        # vincula ao caso ABERTO mais recente do mesmo IMEI.
        caso = db.scalar(select(Caso).where(
            Caso.tenant_id == tenant.id, Caso.imei == parsed.imei,
            Caso.status.in_([S_AGUARDANDO_MIDIA, S_MIDIA_PARCIAL, S_PRONTO, S_ANALISANDO]))
            .order_by(Caso.created_at.desc()))
    if caso:
        media.caso_id = caso.id
        if not media.alarm_label_norm:
            media.alarm_label_norm = caso.alarm_label_norm
        caso.last_media_at = datetime.utcnow()
        if caso.status == S_AGUARDANDO_MIDIA and media.status == "ok":
            caso.status = S_MIDIA_PARCIAL
        timeline(db, caso.id, "Mídia vinculada ao caso",
                 f"{file_name} · canal {parsed.tipo or '?'} · {media.status}"
                 + ("" if parsed.label else " · correlação por IMEI (formato EVENT)"))
    db.commit()


# --------------------------------------------------------------------------- #
#  /occurrence → correlação com o caso (retorno da tratativa à YUV — US-18)
# --------------------------------------------------------------------------- #
def _ref_ocorrencia(occ: Occurrence) -> datetime:
    return occ.first_alarm_at or occ.last_alarm_at or occ.created_at


def _janela_ocorrencia(occ: Occurrence) -> tuple[datetime, datetime]:
    tol = timedelta(seconds=config.OCCURRENCE_MATCH_TOLERANCIA_SEG)
    ini = (occ.first_alarm_at or occ.created_at) - tol
    fim = (occ.last_alarm_at or occ.first_alarm_at or occ.created_at) + tol
    return ini, fim


def _vincular(db: Session, caso: Caso, occ: Occurrence) -> None:
    caso.occurrence_id = occ.occurrence_id
    if caso.driver_id is None and occ.driver_id is not None:
        caso.driver_id = occ.driver_id
    occ.caso_id = caso.id
    timeline(db, caso.id, "Ocorrência YUV correlacionada",
             f"occurrenceId {occ.occurrence_id} (para tratativa)")


def _vincular_occurrence_ao_caso(db: Session, caso: Caso) -> None:
    """Caso recém-criado/analisado: procura a ocorrência (sem caso) do mesmo IMEI
    cuja janela cubra o horário do caso, escolhendo a de referência MAIS PRÓXIMA
    do gate_time (evita casar o alarme errado quando há vários na janela)."""
    if caso.occurrence_id is not None:
        return
    ref = caso.gate_time or caso.created_at or datetime.utcnow()
    cand = db.scalars(select(Occurrence).where(
        Occurrence.tenant_id == caso.tenant_id, Occurrence.imei == caso.imei,
        Occurrence.caso_id.is_(None),
        Occurrence.created_at >= datetime.utcnow() - timedelta(seconds=config.OCCURRENCE_MATCH_TOLERANCIA_SEG * 4),
    )).all()
    elegiveis = []
    for occ in cand:
        ini, fim = _janela_ocorrencia(occ)
        if ini <= ref <= fim:
            elegiveis.append((abs((_ref_ocorrencia(occ) - ref).total_seconds()), occ))
    if elegiveis:
        _vincular(db, caso, min(elegiveis, key=lambda t: t[0])[1])


def _match_caso_para_occurrence(db: Session, occ: Occurrence) -> Caso | None:
    """Ocorrência recebida: procura o caso do mesmo IMEI (sem occurrenceId) cujo
    gate_time caia na janela, escolhendo o MAIS PRÓXIMO da referência da ocorrência."""
    ini, fim = _janela_ocorrencia(occ)
    ref = _ref_ocorrencia(occ)
    casos = db.scalars(select(Caso).where(
        Caso.tenant_id == occ.tenant_id, Caso.imei == occ.imei,
        Caso.occurrence_id.is_(None),
        Caso.created_at >= datetime.utcnow() - timedelta(seconds=config.OCCURRENCE_MATCH_TOLERANCIA_SEG * 8),
    )).all()
    elegiveis = []
    for caso in casos:
        cref = caso.gate_time or caso.created_at
        if cref and ini <= cref <= fim:
            elegiveis.append((abs((cref - ref).total_seconds()), caso))
    return min(elegiveis, key=lambda t: t[0])[1] if elegiveis else None


def processar_occurrence(db: Session, tenant: Tenant, item: dict) -> None:
    occ_id = int(item.get("occurrenceId") or 0)
    imei = str(item.get("deviceImei") or "")
    if not occ_id or not imei:
        return
    occ = db.scalar(select(Occurrence).where(
        Occurrence.tenant_id == tenant.id, Occurrence.occurrence_id == occ_id))
    if occ is None:
        occ = Occurrence(
            tenant_id=tenant.id, occurrence_id=occ_id, imei=imei,
            driver_id=item.get("driverId"), alarm_type=item.get("alarmType"),
            first_alarm_at=_parse_dt(item.get("firstAlarmAt")),
            last_alarm_at=_parse_dt(item.get("lastAlarmAt")), payload=item,
        )
        try:
            with db.begin_nested():                   # uq_occurrence: corrida entre réplicas
                db.add(occ)                           # não envenena o lote de eventos
                db.flush()
        except Exception:
            occ = db.scalar(select(Occurrence).where(
                Occurrence.tenant_id == tenant.id, Occurrence.occurrence_id == occ_id))
            if occ is None:
                return
    if occ.caso_id is None:
        caso = _match_caso_para_occurrence(db, occ)
        if caso:
            _vincular(db, caso, occ)
    db.commit()


# --------------------------------------------------------------------------- #
#  Keyframes: grade N×N com carimbo de tempo (US-06)
# --------------------------------------------------------------------------- #
def _nitidez(img: Image.Image) -> float:
    """Score barato de nitidez: variância da imagem filtrada por bordas (PIL puro)."""
    from PIL import ImageFilter, ImageStat
    pequena = img.convert("L").resize((160, 100))
    bordas = pequena.filter(ImageFilter.FIND_EDGES)
    return ImageStat.Stat(bordas).var[0]


def _quase_preto(img: Image.Image) -> bool:
    from PIL import ImageStat
    return ImageStat.Stat(img.convert("L").resize((64, 40))).mean[0] < 12


def _ahash(img: Image.Image) -> int:
    peq = img.convert("L").resize((8, 8))
    px = list(peq.getdata())
    media = sum(px) / 64
    bits = 0
    for p in px:
        bits = (bits << 1) | (1 if p > media else 0)
    return bits


def _distancia(h1: int, h2: int) -> int:
    return bin(h1 ^ h2).count("1")


def _melhores_por_janela(candidatos: list[Image.Image], n: int) -> list[Image.Image]:
    """Divide os candidatos em N janelas temporais e escolhe o mais nítido de cada,
    rejeitando frames pretos e quase-duplicados (dedupe por average-hash)."""
    if not candidatos:
        return []
    n = max(n, 1)
    janela = max(len(candidatos) // n, 1)
    escolhidos: list[Image.Image] = []
    hashes: list[int] = []
    for j in range(n):
        fatia = candidatos[j * janela:(j + 1) * janela] or candidatos[-1:]
        fatia = [f for f in fatia if not _quase_preto(f)] or fatia
        fatia.sort(key=_nitidez, reverse=True)
        for cand in fatia:
            h = _ahash(cand)
            if all(_distancia(h, existente) >= 6 for existente in hashes):
                escolhidos.append(cand)
                hashes.append(h)
                break
    return escolhidos or candidatos[:1]


def _ffmpeg_1fps(path: Path, fps: float, teto: int) -> list[Image.Image]:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "f_%03d.jpg"
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(path),
             "-vf", f"fps={fps},scale=640:-1", "-frames:v", str(teto), str(out)],
            check=True, capture_output=True, timeout=180,
        )
        arquivos = sorted(Path(tmp).glob("f_*.jpg"))
        return [Image.open(a).convert("RGB").copy() for a in arquivos]


def _pyav_1fps(path: Path, fps: float, teto: int) -> list[Image.Image]:
    """Amostra 1 frame por segundo (fps configurável) via PyAV — sem ffmpeg no sistema."""
    import av
    frames: list[Image.Image] = []
    passo_seg = 1.0 / max(fps, 0.01)
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        tb = stream.time_base
        proximo = 0.0
        for frame in container.decode(stream):
            t = float(frame.pts * tb) if frame.pts is not None else None
            if t is None or t + 1e-6 >= proximo:
                img = frame.to_image()
                if img.width > 640:
                    img = img.resize((640, int(img.height * 640 / img.width)))
                frames.append(img)
                proximo = (t if t is not None else proximo) + passo_seg
            if len(frames) >= teto:
                break
    return frames


def _frames_de_video(path: Path) -> list[Image.Image]:
    """Amostra a 1 fps (todos os segundos do clipe), rejeitando frames pretos.
    Cobertura temporal densa — pega eventos curtos de sonolência que a amostragem
    esparsa perdia. Mantém a ordem cronológica (importante para PERCLOS)."""
    fps, teto = config.FPS_AMOSTRAGEM, config.FRAMES_MAX_TOTAL
    if shutil.which("ffmpeg"):
        frames = _ffmpeg_1fps(path, fps, teto)
    else:
        try:
            frames = _pyav_1fps(path, fps, teto)
        except ImportError as exc:
            raise RuntimeError("nem ffmpeg nem PyAV disponíveis para decodificar vídeo") from exc
    validos = [f for f in frames if not _quase_preto(f)]
    return validos or frames[:1]


def extrair_frames(caso: Caso, medias: list[Media], n_frames: int) -> list[tuple[Image.Image, str]]:
    """Frames individuais (imagem, carimbo) — insumo do YOLO próprio e da grade."""
    imagens: list[tuple[Image.Image, str]] = []
    for m in medias:
        if m.status != "ok" or not m.local_path:
            continue
        p = Path(m.local_path)
        try:
            if m.kind == "video":
                passo = 1.0 / max(config.FPS_AMOSTRAGEM, 0.01)
                for i, img in enumerate(_frames_de_video(p)):   # 1 fps, ordem cronológica
                    imagens.append((img, f"c{m.channel} t{i * passo:.0f}s"))
            else:
                imagens.append((Image.open(p).convert("RGB"), f"c{m.channel} s{m.seq}"))
        except Exception as exc:                      # noqa: BLE001
            log.error("mídia ilegível %s: %s", m.file_name, exc)
    return imagens[: config.FRAMES_MAX_TOTAL]


def janela_central(imagens: list[tuple[Image.Image, str]], n: int) -> list[tuple[Image.Image, str]]:
    """Recorta n frames em torno do MEIO do clipe (a câmera DMS centra o vídeo no evento).
    n=0 ou clipe curto → mantém tudo. Custo do VLM travado (cabe em 1 grade)."""
    if n <= 0 or len(imagens) <= n:
        return imagens
    meio = len(imagens) // 2
    ini = max(0, min(meio - n // 2, len(imagens) - n))
    return imagens[ini:ini + n]


def salvar_frames(caso: Caso, imagens: list[tuple[Image.Image, str]]) -> list[Path]:
    destino_dir = config.GRID_DIR / f"caso_{caso.id}_frames"
    destino_dir.mkdir(parents=True, exist_ok=True)
    caminhos: list[Path] = []
    for i, (img, _) in enumerate(imagens, start=1):
        p = destino_dir / f"f{i:02d}.jpg"
        img.save(p, "JPEG", quality=88)
        caminhos.append(p)
    return caminhos


def _montar_uma_grade(imagens: list[tuple[Image.Image, str]], destino: Path) -> Path:
    n = len(imagens)
    cols = 1 if n == 1 else (2 if n <= 4 else (3 if n <= 9 else 4))
    rows = -(-n // cols)
    cel_w = min(config.GRID_MAX_LADO_PX // cols, 640)
    cel_h = int(cel_w * 0.625)
    grade = Image.new("RGB", (cel_w * cols, cel_h * rows), "#101126")
    draw = ImageDraw.Draw(grade)
    for i, (img, carimbo) in enumerate(imagens):
        img = img.resize((cel_w, cel_h))
        x, y = (i % cols) * cel_w, (i // cols) * cel_h
        grade.paste(img, (x, y))
        draw.rectangle([x + 4, y + cel_h - 18, x + 4 + 6 * len(carimbo) + 6, y + cel_h - 4], fill="#101126")
        draw.text((x + 8, y + cel_h - 16), carimbo, fill="#B9BDDC")
    maior = max(grade.size)
    if maior > config.GRID_MAX_LADO_PX:
        fator = config.GRID_MAX_LADO_PX / maior
        grade = grade.resize((int(grade.width * fator), int(grade.height * fator)))
    destino.parent.mkdir(parents=True, exist_ok=True)
    grade.save(destino, "JPEG", quality=85)
    return destino


def montar_grades(caso: Caso, medias: list[Media], imagens: list[tuple[Image.Image, str]]) -> list[Path]:
    """Divide os frames (1 fps) em várias grades de até GRID_MAX_FRAMES, limitadas a
    MAX_GRADES para conter o custo do VLM. A 1ª grade repete a dica do simulador no nome."""
    if not imagens:
        return []
    por_grade = config.GRID_MAX_FRAMES
    blocos = [imagens[i:i + por_grade] for i in range(0, len(imagens), por_grade)][: config.MAX_GRADES]
    dicas = "_".join(sorted({Path(urlparse(m.source_url).path).stem.split("__")[-1]
                             for m in medias if "__" in m.source_url}))
    sufixo = f"__{dicas}" if dicas else ""
    grades: list[Path] = []
    for idx, bloco in enumerate(blocos):
        nome = f"caso_{caso.id}{sufixo}.jpg" if idx == 0 else f"caso_{caso.id}_g{idx+1}.jpg"
        grades.append(_montar_uma_grade(bloco, config.GRID_DIR / nome))
    return grades


# --------------------------------------------------------------------------- #
#  Análise + veredito (US-08/US-09)
# --------------------------------------------------------------------------- #
def _mapear_veredito(itens: list[dict], deteccoes: dict) -> tuple[str, float]:
    tem_confirmado = tem_incerto = False
    conf_final = 0.0
    for item in itens:
        faixas = config_da_deteccao(deteccoes, item["deteccao"]).get("faixas", {})
        conf = item["confianca"]
        if item["veredito"] == "infracao" and conf >= float(faixas.get("confirma", 0.85)):
            item["status"] = V_CONFIRMADO
            tem_confirmado = True
            conf_final = max(conf_final, conf)
        elif item["veredito"] == "conforme" and conf >= float(faixas.get("rejeita", 0.85)):
            item["status"] = V_REJEITADO
            conf_final = max(conf_final, conf)
        else:
            item["status"] = V_INCERTO
            tem_incerto = True
    if tem_confirmado:
        return V_CONFIRMADO, conf_final
    if tem_incerto:
        return V_INCERTO, conf_final
    return V_REJEITADO, conf_final


def _modelos_do_caso(caso: Caso) -> list[str]:
    """Dimensão de cobrança 'modelo': os grupos de detecção que o caso cobriu
    (dms, epi, ou a key de um modelo personalizado). Detecção fora do catálogo
    conta como 'geral' — assim novos modelos entram sem mudar a medição."""
    grupos = {DETECCOES_EPI.get(d, {}).get("grupo") or "geral" for d in (caso.detections or [])}
    return sorted(grupos) or ["geral"]


def _registrar_uso(db: Session, caso: Caso) -> None:
    """Medição de faturamento: +1 análise por (tenant, IMEI, mês, MODELO) para cada
    modelo coberto pelo caso. Incremento ATÔMICO (UPDATE ... SET n = n + 1): seguro
    com múltiplas réplicas. Chamada uma vez por caso concluído (o claim de análise
    garante um único processador por caso)."""
    quando = caso.analyzed_at or datetime.utcnow()
    ano_mes = quando.strftime("%Y-%m")
    for modelo in _modelos_do_caso(caso):
        afetadas = db.query(UsageCounter).filter(
            UsageCounter.tenant_id == caso.tenant_id, UsageCounter.imei == caso.imei,
            UsageCounter.ano_mes == ano_mes, UsageCounter.modelo == modelo,
        ).update({UsageCounter.analises: UsageCounter.analises + 1,
                  UsageCounter.ultima_em: quando}, synchronize_session=False)
        if afetadas == 0:                              # primeira análise do trio no mês
            try:
                with db.begin_nested():                # SAVEPOINT: um insert perdedor na corrida
                    db.add(UsageCounter(tenant_id=caso.tenant_id, imei=caso.imei,
                                        ano_mes=ano_mes, modelo=modelo, analises=1,
                                        ultima_em=quando))
                    db.flush()                         # não desfaz o veredito do caso
            except Exception:                          # outra réplica inseriu antes → soma na linha dela
                db.query(UsageCounter).filter(
                    UsageCounter.tenant_id == caso.tenant_id, UsageCounter.imei == caso.imei,
                    UsageCounter.ano_mes == ano_mes, UsageCounter.modelo == modelo,
                ).update({UsageCounter.analises: UsageCounter.analises + 1,
                          UsageCounter.ultima_em: quando}, synchronize_session=False)


def _terminar_sem_veredito(db: Session, caso: Caso, status: str, label: str, detalhe: str) -> None:
    """Caminho terminal quando a análise não produziu resultado da IA (erro de mídia,
    VLM indisponível, timeout, watchdog): grava incerto → revisão e dispara as
    automações — o cliente recebe um 'não analisado'. NÃO fatura: análise que
    falhou não gera cobrança (só casos com resultado real medem uso)."""
    caso.status = status
    caso.verdict = V_INCERTO
    caso.visibility = VIS_REVISAO
    timeline(db, caso.id, label, detalhe)
    disparar_automacoes(db, caso, "analise_concluida")
    db.commit()


def _amostra_auditoria(db: Session, caso: Caso) -> bool:
    """1 a cada N eventos concluídos do tenant (config.AUDITORIA_AMOSTRA), determinístico
    por contagem e independente do veredito automático. É a rede de segurança contra o
    erro do próprio VLM: o humano audita e o rótulo dele vira ground-truth de treino."""
    n = config.AUDITORIA_AMOSTRA
    if n <= 0:
        return False
    total = db.scalar(select(func.count(Caso.id)).where(
        Caso.tenant_id == caso.tenant_id, Caso.status == S_CONCLUIDO)) or 0
    return (total + 1) % n == 0            # este é o (total+1)-ésimo caso concluído


def analisar_caso(db: Session, caso: Caso) -> None:
    caso.status = S_ANALISANDO
    _vincular_occurrence_ao_caso(db, caso)     # ocorrência pode ter chegado após a criação do caso
    db.commit()

    from .policy import get_active_policy  # sessão fresca
    pv = get_active_policy(db, caso.tenant_id)
    policy = pv.config if pv else {"grupos": []}
    det_cfg = deteccoes_do_imei(policy, caso.imei)         # detecções do grupo do IMEI
    medias_ok = [m for m in caso.medias if m.status == "ok"]
    # Só a câmera DMS alimenta a análise — nada de misturar frontal na grade.
    if config.SOMENTE_VIDEO and config.EXIGE_VIDEO_DMS:
        medias_ok = [m for m in medias_ok if _midia_dms(m, caso.camera_model)]

    # Estágio de mídia/keyframes protegido: um arquivo corrompido não pode deixar
    # o caso preso em S_ANALISANDO (o sweep não reprocessa esse estado).
    try:
        imagens = extrair_frames(caso, medias_ok, frames_para_caso(det_cfg, caso.detections))
        imagens = janela_central(imagens, config.FRAMES_JANELA)   # foca no meio (evento) e trava o custo
        grades = montar_grades(caso, medias_ok, imagens)
        frames_paths = salvar_frames(caso, imagens) if grades else []
    except Exception as exc:                          # noqa: BLE001
        log.error("estágio de keyframes falhou no caso %s: %s", caso.id, exc)
        _terminar_sem_veredito(db, caso, S_ERRO_MIDIA, "Erro de mídia",
                               f"falha ao decodificar/gerar keyframes: {type(exc).__name__}")
        return
    if not grades:
        _terminar_sem_veredito(db, caso, S_ERRO_MIDIA, "Erro de mídia",
                               "nenhuma mídia legível — caso enviado à revisão")
        return
    caso.grid_path = str(grades[0])                        # grade de capa (portal)
    timeline(db, caso.id, "Keyframes extraídos (janela central, 1 fps)",
             f"{len(frames_paths)} frame(s) em torno do meio do clipe · {len(grades)} grade(s) para o VLM")

    try:
        from .learning import few_shot_do_modelo_ativo, params_faciais_ativos
        modelo_grupo = modelo_do_grupo(policy, caso.imei)     # modelo treinado do grupo, se houver
        if modelo_grupo:
            timeline(db, caso.id, "Modelo do grupo aplicado", f"projeto especial · '{modelo_grupo}'")
        few_shot = few_shot_do_modelo_ativo(db, caso.tenant_id, modelo_grupo)
        fp = params_faciais_ativos(db, caso.tenant_id, modelo_grupo)
        from .policy import vlm_audita_yolo as _audita
        fx = {d: config_da_deteccao(det_cfg, d).get("faixas", {}) for d in caso.detections}
        resultado, fases = analisar_em_cadeia(frames_paths, grades, list(caso.detections),
                                              few_shot, fp, vlm_audita_yolo=_audita(policy),
                                              faixas=fx)
        caso.fases = fases
        for f in fases:
            timeline(db, caso.id,
                     f"Fase {f['fase'].upper()} · {f['modelo']}",
                     f"{f['detalhe']} · {f['latencia_ms']} ms · R$ {f['custo_brl']:.5f}")
    except Exception as exc:                          # noqa: BLE001
        log.error("análise falhou no caso %s: %s", caso.id, exc)
        caso.analyzed_at = datetime.utcnow()
        _terminar_sem_veredito(db, caso, S_CONCLUIDO, "VLM indisponível → incerto prioritário",
                               str(exc)[:200])
        return

    # Consolidação protegida (C2): erro aqui (ex.: valor de política malformado)
    # não pode deixar o caso preso em S_ANALISANDO — cai no terminal com automação.
    try:
        verdict, conf = _mapear_veredito(resultado.itens, det_cfg)
    except Exception as exc:                          # noqa: BLE001
        log.error("consolidação do veredito falhou no caso %s: %s", caso.id, exc)
        caso.analyzed_at = datetime.utcnow()
        _terminar_sem_veredito(db, caso, S_CONCLUIDO, "Erro ao consolidar o veredito",
                               f"política/resultado inválido: {str(exc)[:180]}")
        return

    # Simulado é placeholder de dev: sem modelo real ele não tem autoridade
    # para confirmar nem rejeitar — vai para revisão humana com aviso.
    if "simulado" in resultado.model_key and not config.SIMULADO_DECIDE:
        for item in resultado.itens:
            item["status"] = V_INCERTO
        verdict = V_INCERTO
        timeline(db, caso.id, "Sem modelo real configurado → revisão humana",
                 "analisador simulado não decide (defina ANTHROPIC_API_KEY ou DV_YOLO_URL "
                 "com pesos EPI; DV_SIMULADO_DECIDE=true libera apenas para demonstração)")

    caso.results = resultado.itens
    caso.verdict = verdict
    caso.confidence = round(conf, 3)
    caso.model_key = resultado.model_key
    caso.model_version = resultado.model_version
    caso.tokens_in = resultado.tokens_in
    caso.tokens_out = resultado.tokens_out
    caso.cost_brl = resultado.custo_brl
    caso.analyzed_at = datetime.utcnow()
    caso.status = S_CONCLUIDO
    caso.visibility = {V_CONFIRMADO: VIS_FEED, V_REJEITADO: VIS_SUPRIMIDO, V_INCERTO: VIS_REVISAO}[verdict]

    # Auditoria por amostragem: 1 a cada N eventos vai à revisão humana mesmo quando
    # o automático "decidiu" — é assim que pegamos erros do próprio VLM e geramos
    # rótulo ground-truth (o humano é o professor de última instância).
    if _amostra_auditoria(db, caso):
        caso.is_audit_sample = True
        caso.visibility = VIS_REVISAO
        timeline(db, caso.id, "Amostra de auditoria humana",
                 f"1 a cada {config.AUDITORIA_AMOSTRA} eventos → revisão humana p/ rótulo "
                 f"ground-truth (audita o próprio VLM)")

    _checar_alerta_equipamento(db, caso)              # índice de falso alerta da câmera
    _aplicar_retencao(db, caso)
    _registrar_uso(db, caso)                          # medição de faturamento (por IMEI/mês)

    # Dados de treinamento a cada análise:
    #  1) captura VLM (weak supervision) — sempre, mesmo sem o pré-filtro YOLO;
    #  2) destilação — quando o pré-filtro rodou, corrige o modelo grátis.
    try:
        from .learning import registrar_distilacao, registrar_treino_vlm
        tr = registrar_treino_vlm(db, caso)
        if tr.get("registrado"):
            timeline(db, caso.id, "Dados de treino registrados",
                     f"{tr['registrado']} rótulo(s) do VLM (weak supervision)")
        dist = registrar_distilacao(db, caso)
        if dist.get("registrado"):
            timeline(db, caso.id, "Destilação para o modelo grátis",
                     f"VLM corrigiu {dist['registrado']} item(ns) do pré-filtro → exemplo(s) de retreino")
    except Exception as exc:                          # noqa: BLE001
        log.error("falha ao registrar dados de treino do caso %s: %s", caso.id, exc)

    detalhe = " · ".join(f"{i['deteccao']}={i['veredito']}({i['confianca']:.2f})" for i in resultado.itens)
    timeline(db, caso.id, f"Análise concluída → {verdict} ({conf:.2f})",
             f"{resultado.model_key} {resultado.model_version} · {detalhe} · R$ {caso.cost_brl:.4f}")
    if verdict == V_CONFIRMADO:
        timeline(db, caso.id, "Resultado publicado no portal", "feed de resultados")
        _notificar(db, caso, det_cfg)
    elif verdict == V_REJEITADO:
        timeline(db, caso.id, "Resultado suprimido", "sem infração — visível apenas em Auditoria")
    else:
        timeline(db, caso.id, "Encaminhado à revisão humana", "fila de incertos do portal")
    disparar_automacoes(db, caso, "analise_concluida")   # automações do cliente (n8n/Make/…)
    _enfileirar_retorno(db, caso)                         # retorno assinado opcional (se callback configurado)
    db.commit()


def disparar_automacoes(db: Session, caso: Caso, tipo_evento: str) -> None:
    """Enfileira as entregas às automações do cliente (n8n/Make/Zapier/HTTP/e-mail).
    Nunca deixa uma falha de integração derrubar a análise/revisão."""
    try:
        from . import automations
        n = automations.enfileirar_entregas(db, caso, tipo_evento)
        if n:
            timeline(db, caso.id, "Automações acionadas",
                     f"{n} integração(ões) na fila de entrega ({tipo_evento})")
    except Exception as exc:                           # noqa: BLE001
        log.error("falha ao enfileirar automações do caso %s: %s", caso.id, exc)


def _aplicar_retencao(db: Session, caso: Caso) -> None:
    """Vídeo original só vira evidência quando interessa (custo + LGPD):
    a YUV já guarda o vídeo; nós retemos derivados (frames/grade) sempre,
    e o original apenas em confirmados/incertos (modo 'alerta')."""
    modo = config.RETER_VIDEO
    if modo == "sempre":
        return
    descartar = modo == "nunca" or (modo == "alerta" and caso.verdict == V_REJEITADO)
    if not descartar:
        return
    apagadas = 0
    for m in caso.medias:
        if m.local_path:
            Path(m.local_path).unlink(missing_ok=True)
            m.local_path = None
            m.status = "descartada_pos_analise"
            apagadas += 1
    if apagadas:
        timeline(db, caso.id, "Mídia original descartada (retenção)",
                 f"{apagadas} arquivo(s) · derivados mantidos · modo {modo}")


def _notificar(db: Session, caso: Caso, deteccoes: dict) -> None:
    """v1: e-mail é o único canal de saída — registrado, não enviado por SMTP."""
    imediato = any(
        config_da_deteccao(deteccoes, i["deteccao"]).get("notificacao") == "email_imediato"
        for i in (caso.results or []) if i.get("status") == V_CONFIRMADO
    )
    if imediato:
        infracoes = ", ".join(DETECCOES_EPI.get(i["deteccao"], {}).get("rotulo", i["deteccao"])
                              for i in caso.results if i.get("status") == V_CONFIRMADO)
        db.add(Notification(
            tenant_id=caso.tenant_id, caso_id=caso.id,
            subject=f"[DataVision] Infração confirmada — {infracoes} · {caso.license_plate or caso.imei}",
        ))
        timeline(db, caso.id, "E-mail registrado (imediato)", infracoes)


# --------------------------------------------------------------------------- #
#  Retorno da análise ao sistema do cliente/YUV (assinado, com amostra e retry)
# --------------------------------------------------------------------------- #
_CORES_AMOSTRA = {V_CONFIRMADO: "#E5484D", V_INCERTO: "#F5A623", V_REJEITADO: "#30A46C"}


def gerar_amostra(caso: Caso) -> Path | None:
    """Amostra visual da análise: a grade de capa com as CAIXAS onde a IA baseou o
    veredito (box_2d, 0–1000). É o que devolvemos ao cliente/YUV como evidência."""
    if not caso.grid_path:
        return None
    origem = Path(caso.grid_path)
    if not origem.exists():
        return None
    destino = config.GRID_DIR / f"caso_{caso.id}_amostra.jpg"
    if destino.exists() and destino.stat().st_mtime >= origem.stat().st_mtime:
        return destino                                # cache
    img = Image.open(origem).convert("RGB")
    draw = ImageDraw.Draw(img)
    w, h = img.size
    for it in (caso.results or []):
        box = it.get("box_2d")
        if not box or len(box) != 4:
            continue
        ymin, xmin, ymax, xmax = box
        x1, y1, x2, y2 = xmin / 1000 * w, ymin / 1000 * h, xmax / 1000 * w, ymax / 1000 * h
        cor = _CORES_AMOSTRA.get(it.get("status"), "#8B8D98")
        for k in range(3):
            draw.rectangle([x1 - k, y1 - k, x2 + k, y2 + k], outline=cor)
        rot = DETECCOES_EPI.get(it["deteccao"], {}).get("rotulo", it["deteccao"])
        etiq = f"{rot}: {it['veredito']}"
        draw.rectangle([x1, max(0, y1 - 16), x1 + 7 * len(etiq) + 8, max(14, y1)], fill=cor)
        draw.text((x1 + 4, max(0, y1 - 15)), etiq, fill="#FFFFFF")
    draw.rectangle([0, h - 16, 250, h], fill="#101126")
    draw.text((6, h - 15), f"DataVision · caso {caso.id} · {caso.verdict}", fill="#B9BDDC")
    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, "JPEG", quality=85)
    return destino


def _payload_resultado(caso: Caso, tenant: Tenant) -> dict:
    """Corpo do retorno: veredito por detecção + amostra_url assinada/expirável."""
    exp = int(time.time()) + config.AMOSTRA_TTL_SEG
    seg = crypto.decifrar(tenant.result_callback_secret) if tenant.result_callback_secret else None
    tok = security.token_amostra(caso.id, exp, seg)
    amostra_url = f"{config.BASE_PUBLICA}/yuv/resultado/{caso.id}/amostra.jpg?exp={exp}&sig={tok}"
    deteccoes = []
    for it in (caso.results or []):
        meta = DETECCOES_EPI.get(it["deteccao"], {})
        deteccoes.append({
            "chave": it["deteccao"], "rotulo": meta.get("rotulo", it["deteccao"]),
            "veredito": it["veredito"], "status": it.get("status"),
            "confianca": it.get("confianca"), "metodo": meta.get("metodo"),
            "box_2d": it.get("box_2d"), "evidencia": it.get("evidencia"),
        })
    return {
        "evento": "analise.concluida", "contrato": "1.0",
        "datavision_caso_id": caso.id,
        "dispositivo": {"imei": caso.imei, "placa": caso.license_plate or None,
                        "motorista": caso.driver_name, "camera": caso.camera_model},
        "alarme": {"alarmTypeId": caso.trigger_alarm_type_id, "alarmLabel": caso.alarm_label_norm},
        "veredito": caso.verdict, "confianca": caso.confidence,
        "deteccoes": deteccoes,
        "amostra_url": amostra_url,
        "modelo": {"chave": caso.model_key, "versao": caso.model_version},
        "custo_brl": caso.cost_brl,
        "localizacao": {"lat": caso.gps_lat, "lng": caso.gps_lng, "velocidade": caso.speed},
        "gate_time": (caso.gate_time.isoformat() + "Z") if caso.gate_time else None,
        "analisado_em": (caso.analyzed_at.isoformat() + "Z") if caso.analyzed_at else None,
    }


_POLITICA_RETORNO = {
    "confirmado": {V_CONFIRMADO},
    "confirmado_incerto": {V_CONFIRMADO, V_INCERTO},
    "todos": {V_CONFIRMADO, V_INCERTO, V_REJEITADO},
}


def _enfileirar_retorno(db: Session, caso: Caso) -> None:
    tenant = db.get(Tenant, caso.tenant_id)
    if not tenant or not tenant.result_callback_url:
        return
    politica = tenant.result_callback_policy or "confirmado"
    if caso.verdict not in _POLITICA_RETORNO.get(politica, _POLITICA_RETORNO["confirmado"]):
        return
    db.add(ResultDelivery(
        tenant_id=tenant.id, caso_id=caso.id, evento="analise.concluida",
        url_host=security.host_de(tenant.result_callback_url),
        status="pendente", proximo_em=datetime.utcnow(),
        payload=_payload_resultado(caso, tenant),
    ))
    timeline(db, caso.id, "Retorno enfileirado para o cliente/YUV",
             f"destino {security.host_de(tenant.result_callback_url)} · política '{politica}'")


def _entregar_uma(db: Session, entrega: ResultDelivery) -> None:
    tenant = db.get(Tenant, entrega.tenant_id)
    if not tenant or not tenant.result_callback_url:
        entrega.status = "falha"
        entrega.ultimo_erro = "callback não configurado"
        db.commit()
        return
    url = tenant.result_callback_url
    corpo = json.dumps(entrega.payload, ensure_ascii=False, separators=(",", ":")).encode()
    ts = int(time.time())
    seg = crypto.decifrar(tenant.result_callback_secret) if tenant.result_callback_secret else None
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "DataVision/1.0",
        security.CAB_EVENTO: entrega.evento,
        security.CAB_ENTREGA: str(entrega.id),
        security.CAB_TIMESTAMP: str(ts),
    }
    if seg:                                            # HMAC (segredo compartilhado)
        headers[security.CAB_ASSINATURA] = security.hmac_assinar(seg, ts, corpo)
    ed = crypto.assinar_ed25519(f"{ts}.".encode() + corpo)
    if ed:                                             # Ed25519 (verifica com nossa pubkey)
        headers[security.CAB_ED25519] = ed

    entrega.tentativas += 1
    try:
        security.validar_url_saida(url)                # SSRF: nunca sai p/ IP interno
        r = httpx.post(url, content=corpo, headers=headers,
                       timeout=config.RESULTADO_CALLBACK_TIMEOUT_SEG, follow_redirects=False)
        entrega.http_status = r.status_code
        if not (200 <= r.status_code < 300):
            raise RuntimeError(f"HTTP {r.status_code}")
        entrega.status = "entregue"
        entrega.delivered_at = datetime.utcnow()
        entrega.ultimo_erro = None
        timeline(db, entrega.caso_id, "Retorno entregue ao cliente/YUV",
                 f"HTTP {r.status_code} · {entrega.url_host} · tentativa {entrega.tentativas}")
    except Exception as exc:                           # noqa: BLE001
        entrega.ultimo_erro = f"{type(exc).__name__}: {exc}"[:240]
        if entrega.tentativas >= config.RESULTADO_CALLBACK_MAX_TENTATIVAS:
            entrega.status = "falha"
            timeline(db, entrega.caso_id, "Retorno falhou (tentativas esgotadas)",
                     f"{entrega.url_host} · {entrega.ultimo_erro}")
        else:
            atraso = config.RESULTADO_CALLBACK_BACKOFF_SEG * (2 ** (entrega.tentativas - 1))
            entrega.proximo_em = datetime.utcnow() + timedelta(seconds=atraso)
            log.warning("retorno %s adiado (tentativa %s): %s",
                        entrega.id, entrega.tentativas, type(exc).__name__)   # nunca logar a URL/token
    db.commit()


def _entregar_pendentes() -> None:
    db = SessionLocal()
    try:
        agora = datetime.utcnow()
        pendentes = db.scalars(select(ResultDelivery).where(
            ResultDelivery.status == "pendente",
            (ResultDelivery.proximo_em.is_(None)) | (ResultDelivery.proximo_em <= agora),
        ).order_by(ResultDelivery.id).limit(20)).all()
        for entrega in pendentes:
            _entregar_uma(db, entrega)
    finally:
        db.close()


def enviar_retorno_teste(tenant: Tenant) -> dict:
    """POST único de um evento de teste assinado (HMAC + Ed25519) ao callback —
    usado pelo botão 'testar' do portal para validar a conexão de retorno."""
    if not tenant.result_callback_url:
        return {"ok": False, "erro": "callback não configurado"}
    payload = {"evento": "teste", "contrato": "1.0",
               "mensagem": "Retorno de teste do DataVision — verifique a assinatura e responda 2xx.",
               "enviado_em": datetime.utcnow().isoformat() + "Z"}
    corpo = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    ts = int(time.time())
    seg = crypto.decifrar(tenant.result_callback_secret) if tenant.result_callback_secret else None
    headers = {"Content-Type": "application/json", "User-Agent": "DataVision/1.0",
               security.CAB_EVENTO: "teste", security.CAB_TIMESTAMP: str(ts)}
    if seg:
        headers[security.CAB_ASSINATURA] = security.hmac_assinar(seg, ts, corpo)
    ed = crypto.assinar_ed25519(f"{ts}.".encode() + corpo)
    if ed:
        headers[security.CAB_ED25519] = ed
    host = security.host_de(tenant.result_callback_url)
    try:
        security.validar_url_saida(tenant.result_callback_url)
        r = httpx.post(tenant.result_callback_url, content=corpo, headers=headers,
                       timeout=config.RESULTADO_CALLBACK_TIMEOUT_SEG, follow_redirects=False)
        return {"ok": 200 <= r.status_code < 300, "http_status": r.status_code, "host": host}
    except Exception as exc:                          # noqa: BLE001
        return {"ok": False, "erro": f"{type(exc).__name__}: {exc}"[:200], "host": host}


# --------------------------------------------------------------------------- #
#  Worker: fila de webhooks + varredor de prontidão/timeout
# --------------------------------------------------------------------------- #
def _tratar_evento(evento: dict) -> None:
    db = SessionLocal()
    try:
        tenant = db.get(Tenant, evento["tenant_id"])
        if tenant is None:
            return
        endpoint: str = evento["endpoint"]
        payload = evento["payload"]
        if endpoint.endswith("pushAlarm"):
            camera = endpoint.split("/")[0] if "/" in endpoint else "jc450"
            itens = payload if isinstance(payload, list) else [payload]
            for item in itens:
                processar_push_alarm(db, tenant, item, camera)
        elif endpoint.endswith("pushAlarmFile"):
            itens = payload if isinstance(payload, list) else [payload]
            for item in itens:
                processar_push_alarm_file(db, tenant, item)
        elif endpoint.endswith("occurrence"):
            itens = payload if isinstance(payload, list) else [payload]
            for item in itens:
                processar_occurrence(db, tenant, item)
        # demais endpoints: 200 + arquivado bruto (já persistido no router)
        raw_id = evento.get("raw_id")
        if raw_id is not None:                          # durabilidade: marca como processado
            raw = db.get(RawEvent, raw_id)
            if raw is not None:
                raw.processed = True
                db.commit()
    finally:
        db.close()


def reenfileirar_pendentes() -> int:
    """No startup, recoloca na fila os RawEvent não processados (processáveis) — o
    processo pode ter caído após o ack 200 e antes de processar. Idempotência das
    operações downstream (hash do RawEvent, unique de occurrence/mídia) evita duplicar."""
    from .routers.webhooks import ENDPOINTS_PROCESSADOS
    db = SessionLocal()
    n = 0
    try:
        pend = db.scalars(select(RawEvent).where(RawEvent.processed.is_(False))
                          .order_by(RawEvent.received_at)).all()
        for raw in pend:
            if raw.endpoint.rsplit("/", 1)[-1] in ENDPOINTS_PROCESSADOS:
                fila.put_nowait({"tenant_id": raw.tenant_id, "endpoint": raw.endpoint,
                                 "payload": raw.payload, "raw_id": raw.id})
                n += 1
    finally:
        db.close()
    return n


def _reivindicar_caso(db: Session, caso: Caso) -> bool:
    """Claim atômico do caso para análise (transição para S_ANALISANDO só se ainda
    pendente). Grava claimed_at (lease) — o reaper solta casos travados. Exclui casos
    já decididos por revisão humana (a decisão do analista nunca é sobrescrita)."""
    n = db.query(Caso).filter(
        Caso.id == caso.id,
        Caso.status.in_([S_AGUARDANDO_MIDIA, S_MIDIA_PARCIAL]),
        Caso.review_decision.is_(None),
    ).update({Caso.status: S_ANALISANDO, Caso.claimed_at: datetime.utcnow()},
             synchronize_session=False)
    db.commit()
    return n == 1


def _soltar_casos_travados(db: Session) -> None:
    """Reaper (C2): caso preso em S_ANALISANDO além do lease (crash/erro no meio da
    análise) é finalizado como erro → revisão humana + automações. Nunca fica mudo."""
    limite = datetime.utcnow() - timedelta(minutes=config.MONITOR_ANALISE_TRAVADA_MIN)
    presos = db.scalars(select(Caso).where(
        Caso.status == S_ANALISANDO,
        Caso.claimed_at.isnot(None), Caso.claimed_at < limite)).all()
    for caso in presos:
        log.warning("caso %s preso em análise desde %s — liberando como erro", caso.id, caso.claimed_at)
        _terminar_sem_veredito(db, caso, S_ERRO_MIDIA, "Análise interrompida (watchdog)",
                               "processo caiu ou travou durante a análise — caso enviado à revisão")


def _varrer_casos() -> None:
    db = SessionLocal()
    try:
        agora = datetime.utcnow()
        pendentes = db.scalars(select(Caso).where(
            Caso.status.in_([S_AGUARDANDO_MIDIA, S_MIDIA_PARCIAL]))).all()
        for caso in pendentes:
            # A análise espera o VÍDEO — e especificamente o da DMS (canal por
            # modelo: JC450=3, JC400/371/181=2; marcador I do formato EVENT).
            # Frontal sozinho não destrava. Dev (DV_SOMENTE_VIDEO=false): qualquer mídia.
            def _destrava(m) -> bool:
                if m.status != "ok":
                    return False
                if not config.SOMENTE_VIDEO:
                    return True
                if m.kind != "video":
                    return False
                return (not config.EXIGE_VIDEO_DMS) or _midia_dms(m, caso.camera_model)
            tem_midia = any(_destrava(m) for m in caso.medias)
            grace_ok = caso.last_media_at and (agora - caso.last_media_at).total_seconds() >= config.GRACE_MIDIA_SEG
            timeout = caso.media_timeout_at and agora >= caso.media_timeout_at
            if tem_midia and (grace_ok or timeout):
                if _reivindicar_caso(db, caso):
                    analisar_caso(db, caso)
            elif timeout and not tem_midia:
                if _reivindicar_caso(db, caso):
                    # Triagem do timeout: sem vídeo NADA foi analisado — só vale tomar o
                    # tempo do revisor quando a ORIGEM do alerta é crítica (sonolência,
                    # celular…). Snapshot periódico/afins sem vídeo → Auditoria.
                    from .policy import ALARME_PARA_DETECCAO
                    critico = caso.trigger_alarm_type_id in ALARME_PARA_DETECCAO
                    if critico:
                        _terminar_sem_veredito(db, caso, S_ERRO_MIDIA, "Timeout de mídia",
                                               "nenhum vídeo DMS chegou no prazo — alerta crítico → revisão")
                    else:
                        caso.status = S_ERRO_MIDIA
                        caso.verdict = V_INCERTO
                        caso.visibility = VIS_SUPRIMIDO
                        timeline(db, caso.id, "Timeout de mídia (arquivado)",
                                 "sem vídeo DMS e alerta não-crítico — arquivado em Auditoria, "
                                 "sem tomar tempo de revisão humana")
                        db.commit()
        _soltar_casos_travados(db)                    # watchdog de casos presos (C2)
    finally:
        db.close()


async def worker_loop() -> None:
    from . import monitoring
    log.info("worker do pipeline iniciado (sweep a cada %.0fs)", config.SWEEP_INTERVALO_SEG)
    while True:
        try:
            monitoring.bater("pipeline")              # heartbeat de saúde
            try:
                evento = await asyncio.wait_for(fila.get(), timeout=config.SWEEP_INTERVALO_SEG)
                await asyncio.to_thread(_tratar_evento, evento)
                fila.task_done()
            except asyncio.TimeoutError:
                pass
            await asyncio.to_thread(_varrer_casos)
            # As automações do cliente rodam em worker próprio (automations.worker_loop).
            await asyncio.to_thread(_entregar_pendentes)   # retornos assinados pendentes (retry/backoff)
        except asyncio.CancelledError:
            raise
        except Exception:                             # noqa: BLE001
            log.exception("erro no worker do pipeline")
            await asyncio.sleep(1)
