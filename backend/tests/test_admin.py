"""Painel da plataforma (superadmin), governança de preço, suspensão, watchdog,
guard de revisão, evidência assinada e não-cobrança de falha."""
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import config, pipeline
from app.db import SessionLocal
from app.main import app
from app.models import (S_AGUARDANDO_MIDIA, S_ANALISANDO, S_CONCLUIDO,
                        Caso, Tenant, UsageCounter, V_CONFIRMADO)


def _admin(c):
    tok = c.post("/api/auth/login", json={"email": "admin@datavision.local",
                                          "senha": "datavision-admin"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def test_admin_cria_empresa_e_ve_visao():
    with TestClient(app) as c:
        ha = _admin(c)
        r = c.post("/api/admin/empresas", headers=ha, json={
            "nome": "Cliente Plataforma", "email_admin": "cp@cliente.com",
            "preco_analise_brl": 0.10, "precos_modelo": {"dms": 0.20}})
        assert r.status_code == 200, r.text
        dados = r.json()
        assert dados["senha_temporaria"]                       # mostrada uma vez
        assert dados["webhook_url"].startswith("/yuv/")
        # o admin da empresa criada consegue logar com a senha temporária
        r2 = c.post("/api/auth/login", json={"email": "cp@cliente.com",
                                             "senha": dados["senha_temporaria"]})
        assert r2.status_code == 200
        # visão de gestão lista a empresa com os preços definidos pela plataforma
        visao = c.get("/api/admin/visao", headers=ha).json()
        emp = next(e for e in visao["empresas"] if e["nome"] == "Cliente Plataforma")
        assert emp["preco_padrao_brl"] == 0.10 and emp["precos_modelo"] == {"dms": 0.20}
        assert "previsto_mes_brl" in visao and "empresas_total" in visao


def test_admin_exige_superadmin():
    with TestClient(app) as c:
        tok = c.post("/api/auth/signup", json={"empresa": "Sem Poder", "email": "sp@x.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        assert c.get("/api/admin/visao", headers=h).status_code == 403
        assert c.post("/api/admin/empresas", headers=h, json={
            "nome": "X", "email_admin": "x@x.com"}).status_code == 403


def test_suspensao_bloqueia_login_e_portal():
    with TestClient(app) as c:
        ha = _admin(c)
        r = c.post("/api/admin/empresas", headers=ha, json={
            "nome": "Suspensa Ltda", "email_admin": "su@x.com", "senha": "senha-forte-1"})
        tid = r.json()["id"]
        tok = c.post("/api/auth/login", json={"email": "su@x.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        assert c.get("/api/portal/me", headers=h).status_code == 200
        # plataforma suspende → login e portal bloqueados (403)
        c.put(f"/api/admin/empresas/{tid}", headers=ha, json={"ativa": False})
        assert c.get("/api/portal/me", headers=h).status_code == 403
        assert c.post("/api/auth/login", json={"email": "su@x.com",
                                               "senha": "senha-forte-1"}).status_code == 403
        # reativa → volta
        c.put(f"/api/admin/empresas/{tid}", headers=ha, json={"ativa": True})
        assert c.get("/api/portal/me", headers=h).status_code == 200


def test_watchdog_solta_caso_travado_sem_cobrar():
    with TestClient(app) as c:                       # boot: seed + workers
        db = SessionLocal()
        t = db.scalar(select(Tenant))
        caso = Caso(tenant_id=t.id, imei="WD-1", trigger_alarm_type_id=25,
                    alarm_label_norm="lwd", detections=["capacete"],
                    status=S_ANALISANDO,
                    claimed_at=datetime.utcnow() - timedelta(minutes=config.MONITOR_ANALISE_TRAVADA_MIN + 5))
        db.add(caso); db.commit()
        pipeline._soltar_casos_travados(db)
        db.refresh(caso)
        assert caso.status != S_ANALISANDO           # liberado pelo watchdog
        assert caso.verdict == "incerto"
        # falha NÃO fatura
        assert db.scalar(select(UsageCounter).where(UsageCounter.imei == "WD-1")) is None


def test_revisao_exige_caso_terminal():
    with TestClient(app) as c:
        tok = c.post("/api/auth/signup", json={"empresa": "Rev Guard", "email": "rg@x.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        db = SessionLocal()
        t = db.scalar(select(Tenant).where(Tenant.key.like("rev-guard-%")))
        caso = Caso(tenant_id=t.id, imei="RG-1", trigger_alarm_type_id=25,
                    alarm_label_norm="lrg", detections=["capacete"],
                    status=S_AGUARDANDO_MIDIA)       # ainda em processamento
        db.add(caso); db.commit()
        r = c.post(f"/api/portal/revisao/{caso.id}", headers=h,
                   json={"decisao": "confirmado", "autor": "t"})
        assert r.status_code == 409                  # decisão humana não pode ser sobrescrita depois
        caso.status = S_CONCLUIDO; caso.verdict = V_CONFIRMADO; db.commit()
        assert c.post(f"/api/portal/revisao/{caso.id}", headers=h,
                      json={"decisao": "confirmado", "autor": "t"}).status_code == 200


def test_evidencia_assinada_no_detalhe():
    with TestClient(app) as c:
        tok = c.post("/api/auth/signup", json={"empresa": "Evid Co", "email": "ev@x.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        db = SessionLocal()
        t = db.scalar(select(Tenant).where(Tenant.key.like("evid-co-%")))
        # caso com grade real em disco
        from PIL import Image
        grade = config.GRID_DIR / "caso_evid.jpg"
        grade.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 40), "#222").save(grade, "JPEG")
        caso = Caso(tenant_id=t.id, imei="EV-1", trigger_alarm_type_id=25,
                    alarm_label_norm="lev", detections=["capacete"],
                    status=S_CONCLUIDO, grid_path=str(grade))
        db.add(caso); db.commit()
        det = c.get(f"/api/portal/casos/{caso.id}", headers=h).json()
        assert det["grid_url"] and "?t=" in det["grid_url"]       # URL assinada (C3)
        # <img> não manda headers: a URL assinada funciona SEM Authorization
        assert c.get(det["grid_url"]).status_code == 200
        # token adulterado → 403
        assert c.get(det["grid_url"][:-2] + "xx").status_code == 403