"""Testes de autenticação, cadastro de empresa, conexão YUV e faturamento."""
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, config
from app.db import SessionLocal
from app.main import app
from app.models import Caso, Tenant, UsageCounter, V_CONFIRMADO
from sqlalchemy import select


# ------------------------------ unidade: auth ------------------------------- #
def test_hash_e_confere_senha():
    h = auth.hash_senha("senha-forte-123")
    assert auth.conferir_senha("senha-forte-123", h)
    assert not auth.conferir_senha("errada", h)


def test_senha_curta_rejeitada():
    with pytest.raises(ValueError):
        auth.hash_senha("curta")


def test_token_assina_valida_e_expira(monkeypatch):
    monkeypatch.setattr(config, "AUTH_SECRET", "seg")
    t = auth.gerar_token(42, agora=1000)
    assert auth.validar_token(t, agora=1000) == 42
    assert auth.validar_token(t, agora=1000 + config.AUTH_TOKEN_TTL_H * 3600 + 1) is None   # expirou
    assert auth.validar_token(t + "x", agora=1000) is None                                  # assinatura ruim


def test_token_evidencia(monkeypatch):
    monkeypatch.setattr(config, "AUTH_SECRET", "seg")
    t = auth.gerar_token_evidencia(7, agora=0)
    assert auth.validar_token_evidencia(t, agora=0) == 7
    assert auth.validar_token_evidencia(t, agora=10**12) is None
    # um token de sessão não vale como evidência (domínios separados)
    assert auth.validar_token_evidencia(auth.gerar_token(7, agora=0), agora=0) is None


# ------------------------------ fluxo HTTP ---------------------------------- #
def test_signup_login_e_isolamento():
    with TestClient(app) as c:
        r = c.post("/api/auth/signup", json={"empresa": "Frota X", "email": "a@x.com",
                                             "senha": "senha-forte-1", "nome": "Ana"})
        assert r.status_code == 200, r.text
        tok = r.json()["token"]
        assert r.json()["empresa"]["nome"] == "Frota X"

        # e-mail duplicado → 409
        assert c.post("/api/auth/signup", json={"empresa": "Y", "email": "a@x.com",
                                                "senha": "senha-forte-1"}).status_code == 409
        # login ok / senha errada
        assert c.post("/api/auth/login", json={"email": "a@x.com", "senha": "senha-forte-1"}).status_code == 200
        assert c.post("/api/auth/login", json={"email": "a@x.com", "senha": "x"}).status_code == 401

        h = {"Authorization": f"Bearer {tok}"}
        assert c.get("/api/portal/me", headers=h).json()["nome"] == "Frota X"
        # sem auth → 401
        assert c.get("/api/portal/casos").status_code == 401
        assert c.get("/api/portal/casos", headers={"Authorization": "Bearer lixo"}).status_code == 401



def _admin_headers(c):
    """Login do superadmin demo (seed de dev) — preços só são definidos pela plataforma."""
    tok = c.post("/api/auth/login", json={"email": "admin@datavision.local",
                                          "senha": "datavision-admin"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def _definir_precos(c, tenant_id: int, padrao: float, modelos: dict | None = None):
    r = c.put(f"/api/admin/empresas/{tenant_id}", headers=_admin_headers(c),
              json={"preco_analise_brl": padrao, "precos_modelo": modelos or {}})
    assert r.status_code == 200, r.text


def test_empresa_conexao_yuv_mascara_token():
    with TestClient(app) as c:
        tok = c.post("/api/auth/signup", json={"empresa": "Frota Z", "email": "z@z.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        c.put("/api/portal/empresa", headers=h, json={
            "yuv_api_base": "https://api.yuv.com.br", "yuv_api_token": "tok-secreto-123",
            "preco_analise_brl": 0.05})                       # tentativa do cliente: IGNORADA
        emp = c.get("/api/portal/empresa", headers=h).json()
        assert emp["yuv_api_base"] == "https://api.yuv.com.br"
        assert emp["tem_yuv_token"] and "secreto" not in (emp["yuv_api_token_mascarado"] or "")
        assert emp["preco_analise_brl"] == 0.0                 # cliente NÃO define preço (C1)
        assert emp["webhook_url"].startswith("/yuv/")
        db = SessionLocal()
        tenant = db.scalar(select(Tenant).where(Tenant.key.like("frota-z-%")))
        _definir_precos(c, tenant.id, 0.05)                    # plataforma define
        assert c.get("/api/portal/empresa", headers=h).json()["preco_analise_brl"] == 0.05


def test_faturamento_conta_por_imei():
    with TestClient(app) as c:
        tok = c.post("/api/auth/signup", json={"empresa": "Frota F", "email": "f@f.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        db = SessionLocal()
        tenant = db.scalar(select(Tenant).where(Tenant.key.like("frota-f-%")))
        _definir_precos(c, tenant.id, 2.0)                     # preço via plataforma
        from app import pipeline
        for imei, n in [("IMEI-A", 2), ("IMEI-B", 1)]:
            for i in range(n):
                caso = Caso(tenant_id=tenant.id, imei=imei, trigger_alarm_type_id=25,
                            alarm_label_norm=f"lb{imei}{i}", detections=["capacete"], verdict=V_CONFIRMADO)
                db.add(caso); db.flush()
                pipeline._registrar_uso(db, caso)
        db.commit()
        fat = c.get("/api/portal/faturamento", headers=h).json()
        assert fat["total_analises"] == 3
        assert fat["imeis_ativos"] == 2
        assert fat["valor_total_brl"] == 6.0
        por = {r["imei"]: r["analises"] for r in fat["por_imei"]}
        assert por == {"IMEI-A": 2, "IMEI-B": 1}


def test_faturamento_por_veiculo_e_modelo():
    """Cobrança por veículo × modelo: caso DMS+EPI conta 1 análise em cada modelo,
    com preço específico por modelo (fallback no padrão)."""
    with TestClient(app) as c:
        tok = c.post("/api/auth/signup", json={"empresa": "Frota M", "email": "fm@f.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        db = SessionLocal()
        tenant = db.scalar(select(Tenant).where(Tenant.key.like("frota-m-%")))
        _definir_precos(c, tenant.id, 1.0, {"dms": 3.0})       # epi cai no padrão 1.0
        from app import pipeline
        # caso cobrindo EPI (capacete) e DMS (sonolencia) → 1 análise em cada modelo
        caso = Caso(tenant_id=tenant.id, imei="IMEI-M", trigger_alarm_type_id=25,
                    alarm_label_norm="l", detections=["capacete", "sonolencia"],
                    verdict=V_CONFIRMADO)
        db.add(caso); db.flush()
        pipeline._registrar_uso(db, caso)
        db.commit()
        fat = c.get("/api/portal/faturamento", headers=h).json()
        por_mod = {m["modelo"]: m for m in fat["por_modelo"]}
        assert por_mod["dms"]["analises"] == 1 and por_mod["dms"]["valor_brl"] == 3.0
        assert por_mod["epi"]["analises"] == 1 and por_mod["epi"]["valor_brl"] == 1.0
        assert fat["valor_total_brl"] == 4.0
        veic = fat["por_imei"][0]
        assert veic["imei"] == "IMEI-M" and veic["analises"] == 2
        assert sorted(veic["modelos"]) == ["dms", "epi"]


def test_registrar_uso_incremento_atomico():
    """Incrementos repetidos somam corretamente (UPDATE atômico + savepoint)."""
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"empresa": "Frota A2", "email": "a2@f.com",
                                         "senha": "senha-forte-1"})
        db = SessionLocal()
        tenant = db.scalar(select(Tenant).where(Tenant.key.like("frota-a2-%")))
        from app import pipeline
        for i in range(3):
            caso = Caso(tenant_id=tenant.id, imei="IMEI-AT", trigger_alarm_type_id=25,
                        alarm_label_norm=f"lat{i}", detections=["sonolencia"], verdict=V_CONFIRMADO)
            db.add(caso); db.flush()
            pipeline._registrar_uso(db, caso)
        db.commit()
        uc = db.scalar(select(UsageCounter).where(UsageCounter.imei == "IMEI-AT"))
        assert uc.analises == 3 and uc.modelo == "dms"
