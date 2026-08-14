"""Testes de integração do fluxo (US-17/US-18): correlação de ocorrência,
dados de treinamento (destilação + rótulos) e entrega de automação.

Usam o banco real (SQLite em DV_DATA_DIR) — cada teste isola por IMEI/tenant.
"""
import json

from sqlalchemy import select

from app import config, learning, pipeline
from app.db import SessionLocal, init_db
from app.models import (V_CONFIRMADO, V_REJEITADO, Automation,
                        AutomationDelivery, Caso, Review, Tenant)
from app.seed import seed


def _setup():
    init_db()
    db = SessionLocal()
    seed(db)                                   # tenant demo + catálogo de modelos (idempotente)
    return db, db.scalar(select(Tenant))


# --------------------------- correlação /occurrence ------------------------- #
def test_occurrence_correlaciona_por_imei_e_tempo():
    db, t = _setup()
    pipeline.processar_push_alarm(db, t, {
        "imei": "FLOW-OCC1", "alarmTypeId": 25, "alarmLabel": "aa",
        "gateTime": "2025-05-22T13:06:48Z", "driverId": 9}, "jc450")
    pipeline.processar_occurrence(db, t, {
        "occurrenceId": 7777, "deviceImei": "FLOW-OCC1",
        "firstAlarmAt": "2025-05-22T13:00:00Z", "lastAlarmAt": "2025-05-22T13:15:00Z"})
    caso = db.scalar(select(Caso).where(Caso.imei == "FLOW-OCC1"))
    assert caso.occurrence_id == 7777
    assert caso.driver_id == 9                  # driverId veio do pushAlarm


def test_claim_de_caso_evita_analise_duplicada():
    db, t = _setup()
    from app.models import S_AGUARDANDO_MIDIA, S_ANALISANDO
    caso = Caso(tenant_id=t.id, imei="FLOW-CLAIM", trigger_alarm_type_id=25,
                alarm_label_norm="lclaim", detections=["capacete"], status=S_AGUARDANDO_MIDIA)
    db.add(caso); db.commit()
    assert pipeline._reivindicar_caso(db, caso) is True      # 1ª réplica pega
    assert pipeline._reivindicar_caso(db, caso) is False     # 2ª não pega (já ANALISANDO)
    db.refresh(caso)
    assert caso.status == S_ANALISANDO


def test_occurrence_fora_da_janela_nao_correlaciona():
    db, t = _setup()
    pipeline.processar_push_alarm(db, t, {
        "imei": "FLOW-OCC2", "alarmTypeId": 25, "alarmLabel": "bb",
        "gateTime": "2025-05-22T13:06:48Z"}, "jc450")
    pipeline.processar_occurrence(db, t, {
        "occurrenceId": 8888, "deviceImei": "FLOW-OCC2",
        "firstAlarmAt": "2030-01-01T00:00:00Z", "lastAlarmAt": "2030-01-01T00:10:00Z"})
    caso = db.scalar(select(Caso).where(Caso.imei == "FLOW-OCC2"))
    assert caso.occurrence_id is None           # janela distante → não casa


# --------------------------- dados de treinamento --------------------------- #
def test_distilacao_gera_exemplo_de_treino():
    db, t = _setup()
    caso = Caso(
        tenant_id=t.id, imei="FLOW-TR1", trigger_alarm_type_id=25, alarm_label_norm="ltr1",
        detections=["capacete"], verdict=V_CONFIRMADO,
        fases=[
            {"fase": "yolo", "modelo": "yolo", "status": "ok",
             "itens": [{"deteccao": "capacete", "veredito": "conforme"}]},
            {"fase": "vlm", "modelo": "vlm",
             "itens": [{"deteccao": "capacete", "veredito": "infracao",
                        "confianca": 0.9, "evidencia": "sem capacete"}]},
        ])
    db.add(caso); db.commit()
    r = learning.registrar_distilacao(db, caso)  # yolo=conforme vs vlm=infracao → divergência
    db.commit()                                  # como na produção (analisar_caso comita ao final)
    assert r["registrado"] == 1 and r["divergiu"] == 1
    arq = config.DATA_DIR / "dataset" / f"tenant_{t.id}" / "distilacao.jsonl"
    assert arq.exists()
    ultima = json.loads(arq.read_text(encoding="utf-8").splitlines()[-1])
    assert ultima["deteccao"] == "capacete" and ultima["label_vlm"] == "infracao"


def test_revisao_exporta_rotulo_de_treino():
    db, t = _setup()
    caso = Caso(tenant_id=t.id, imei="FLOW-TR2", trigger_alarm_type_id=25, alarm_label_norm="ltr2",
                detections=["capacete"], verdict=V_REJEITADO,
                results=[{"deteccao": "capacete", "veredito": "conforme", "status": V_REJEITADO}])
    db.add(caso); db.commit()
    rev = Review(tenant_id=t.id, caso_id=caso.id, decision=V_CONFIRMADO,
                 verdict_auto=V_REJEITADO, author="analista")
    db.add(rev); db.commit()
    learning.exportar_rotulo(db, caso, rev)
    arq = config.DATA_DIR / "dataset" / f"tenant_{t.id}" / "rotulos.jsonl"
    assert arq.exists()
    linhas = [json.loads(l) for l in arq.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(l["caso_id"] == caso.id and l["decisao_caso"] == V_CONFIRMADO for l in linhas)


# --------------------------- automação ponta a ponta ------------------------ #
def test_enfileira_e_entrega_yuv(monkeypatch):
    monkeypatch.setattr(config, "AUTOMACAO_PERMITIR_HOST_PRIVADO", True)
    cap = {}

    class _Resp:
        status_code = 200
        def raise_for_status(self): pass

    monkeypatch.setattr(automations_httpx(), "post",
                        lambda url, content=None, headers=None, **k: (cap.update(url=url, body=content) or _Resp()))
    db, t = _setup()
    pipeline.processar_push_alarm(db, t, {
        "imei": "FLOW-YUV", "alarmTypeId": 25, "alarmLabel": "cc",
        "gateTime": "2025-05-22T13:06:48Z", "driverId": 5}, "jc450")
    pipeline.processar_occurrence(db, t, {
        "occurrenceId": 4242, "deviceImei": "FLOW-YUV",
        "firstAlarmAt": "2025-05-22T13:00:00Z", "lastAlarmAt": "2025-05-22T13:15:00Z"})
    caso = db.scalar(select(Caso).where(Caso.imei == "FLOW-YUV"))
    caso.verdict = V_CONFIRMADO; caso.confidence = 0.95
    caso.results = [{"deteccao": "capacete", "veredito": "infracao", "status": V_CONFIRMADO, "confianca": 0.95}]
    db.add(Automation(tenant_id=t.id, name="YUV", connector="yuv",
                      url="https://api.yuv.com.br/datavision/resultado", headers={}, eventos=[],
                      vereditos=[], deteccoes=[], grupos=[],
                      opcoes={"status_map": {"confirmado": "withRisk"}}))
    db.commit()
    from app import automations
    assert automations.enfileirar_entregas(db, caso, "analise_concluida") == 1
    db.commit()
    automations.varrer_entregas()
    d = db.scalars(select(AutomationDelivery).where(AutomationDelivery.caso_id == caso.id)).first()
    assert d.status == "entregue"
    assert cap["url"] == "https://api.yuv.com.br/datavision/resultado"
    body = json.loads(cap["body"])
    assert body["occurrenceId"] == 4242 and body["resultado"]["veredito"] == V_CONFIRMADO


def automations_httpx():
    from app import automations
    return automations.httpx
