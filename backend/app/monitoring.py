"""Monitoramento/observabilidade — garante que o serviço está de pé.

- Heartbeats dos workers (análise e entregas) atualizados a cada varredura.
- status_servico(): saúde agregada (banco, workers, fila, casos travados, entregas).
- metrics_prometheus(): exposição no formato Prometheus para o devops (Grafana/alertas).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import config
from .db import SessionLocal
from .models import (D_FALHOU, D_PENDENTE, S_ANALISANDO, VIS_REVISAO,
                     AutomationDelivery, Caso, Occurrence, UsageCounter)

# nome do worker -> datetime UTC da última varredura
HEARTBEATS: dict[str, datetime] = {}


def bater(nome: str) -> None:
    HEARTBEATS[nome] = datetime.utcnow()


def idade_heartbeat(nome: str) -> float | None:
    ts = HEARTBEATS.get(nome)
    return (datetime.utcnow() - ts).total_seconds() if ts else None


def _banco_ok(db: Session) -> bool:
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:                                  # noqa: BLE001
        return False


def _worker_ok(nome: str) -> bool:
    idade = idade_heartbeat(nome)
    return idade is not None and idade <= config.MONITOR_WORKER_TIMEOUT_SEG


def _fila_profundidade() -> int:
    from . import pipeline
    try:
        return pipeline.fila.qsize()
    except Exception:                                  # noqa: BLE001
        return -1


def _contagens(db: Session, tenant_id: int | None = None) -> dict:
    def escopo(stmt):
        return stmt.where(Caso.tenant_id == tenant_id) if tenant_id else stmt

    travado_antes = datetime.utcnow() - timedelta(minutes=config.MONITOR_ANALISE_TRAVADA_MIN)
    casos_por_status = dict(db.execute(
        escopo(select(Caso.status, func.count(Caso.id))).group_by(Caso.status)).all())
    ent_q = select(AutomationDelivery.status, func.count(AutomationDelivery.id))
    if tenant_id:
        ent_q = ent_q.where(AutomationDelivery.tenant_id == tenant_id)
    entregas_por_status = dict(db.execute(ent_q.group_by(AutomationDelivery.status)).all())

    occ_q = select(func.count(Occurrence.id)).where(Occurrence.caso_id.is_(None))
    casos_q = select(func.count(Caso.id)).where(Caso.status == S_ANALISANDO,
                                                Caso.created_at < travado_antes)
    rev_q = select(func.count(Caso.id)).where(Caso.visibility == VIS_REVISAO)
    ym = datetime.utcnow().strftime("%Y-%m")
    uso_q = select(func.coalesce(func.sum(UsageCounter.analises), 0)).where(UsageCounter.ano_mes == ym)
    if tenant_id:
        occ_q = occ_q.where(Occurrence.tenant_id == tenant_id)
        casos_q = casos_q.where(Caso.tenant_id == tenant_id)
        rev_q = rev_q.where(Caso.tenant_id == tenant_id)
        uso_q = uso_q.where(UsageCounter.tenant_id == tenant_id)

    return {
        "casos_por_status": {k: int(v) for k, v in casos_por_status.items()},
        "entregas_por_status": {k: int(v) for k, v in entregas_por_status.items()},
        "occurrences_sem_caso": int(db.scalar(occ_q) or 0),
        "casos_travados_analisando": int(db.scalar(casos_q) or 0),
        "fila_revisao": int(db.scalar(rev_q) or 0),
        "analises_no_mes": int(db.scalar(uso_q) or 0),
    }


def status_servico(db: Session, tenant_id: int | None = None) -> dict:
    banco = _banco_ok(db)
    workers = {n: {"ok": _worker_ok(n), "idade_seg": idade_heartbeat(n)}
               for n in ("pipeline", "automacoes")}
    cont = _contagens(db, tenant_id)
    entregas_falhas = cont["entregas_por_status"].get(D_FALHOU, 0)
    # Liveness: banco + workers. Condições de DADOS (caso travado, entrega falha)
    # NÃO derrubam o health — o watchdog resolve e o /metrics alerta; um dado ruim
    # não pode reiniciar todas as réplicas em loop.
    saudavel = banco and all(w["ok"] for w in workers.values())
    return {
        "ok": bool(saudavel),
        "banco": banco,
        "workers": workers,
        "fila_ingestao": _fila_profundidade(),
        "entregas_pendentes": cont["entregas_por_status"].get(D_PENDENTE, 0),
        "entregas_falhas": entregas_falhas,
        **cont,
        "em": datetime.utcnow().isoformat() + "Z",
    }


def metrics_prometheus(db: Session) -> str:
    """Formato de exposição Prometheus (global)."""
    s = status_servico(db)
    linhas: list[str] = []

    def g(nome: str, valor, ajuda: str, labels: str = ""):
        linhas.append(f"# HELP {nome} {ajuda}")
        linhas.append(f"# TYPE {nome} gauge")
        linhas.append(f"{nome}{labels} {valor}")

    g("datavision_up", 1 if s["ok"] else 0, "1 se o serviço está saudável")
    g("datavision_db_up", 1 if s["banco"] else 0, "1 se o banco responde")
    g("datavision_ingest_queue_depth", max(s["fila_ingestao"], 0), "itens na fila de ingestão")
    g("datavision_occurrences_uncorrelated", s["occurrences_sem_caso"], "ocorrências sem caso")
    g("datavision_cases_stuck", s["casos_travados_analisando"], "casos travados em análise")
    g("datavision_review_queue", s["fila_revisao"], "casos na fila de revisão")
    g("datavision_analyses_month", s["analises_no_mes"], "análises no mês corrente")
    for nome, w in s["workers"].items():
        idade = w["idade_seg"] if w["idade_seg"] is not None else -1
        linhas.append(f'datavision_worker_heartbeat_age_seconds{{worker="{nome}"}} {idade}')
    for st, n in s["casos_por_status"].items():
        linhas.append(f'datavision_cases_total{{status="{st}"}} {n}')
    for st, n in s["entregas_por_status"].items():
        linhas.append(f'datavision_deliveries_total{{status="{st}"}} {n}')
    return "\n".join(linhas) + "\n"


def health(db: Session) -> tuple[dict, bool]:
    s = status_servico(db)
    checks = {"banco": s["banco"],
              "worker_pipeline": s["workers"]["pipeline"]["ok"],
              "worker_automacoes": s["workers"]["automacoes"]["ok"]}
    return ({"ok": s["ok"], "servico": "datavision", "checks": checks,
             "modo_dev": config.DEV_MODE}, s["ok"])
