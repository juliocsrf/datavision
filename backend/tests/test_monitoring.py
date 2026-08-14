"""Monitoramento (/health, /metrics, /monitoramento) e logs de acesso."""
import time

from fastapi.testclient import TestClient

from app import config
from app.main import app


def test_health_fica_ok_com_workers_vivos():
    with TestClient(app) as c:
        ok = False
        for _ in range(6):                         # espera o 1º heartbeat dos workers
            r = c.get("/health")
            body = r.json()
            assert "checks" in body and "banco" in body["checks"]
            if r.status_code == 200 and body["ok"]:
                ok = True
                break
            time.sleep(1)
        assert ok, "health não ficou saudável"


def test_metrics_prometheus():
    with TestClient(app) as c:
        r = c.get("/metrics")
        assert r.status_code == 200
        txt = r.text
        assert "datavision_up" in txt
        assert "datavision_worker_heartbeat_age_seconds" in txt
        assert "datavision_cases_total" in txt or "datavision_review_queue" in txt


def test_metrics_protegido_por_token(monkeypatch):
    monkeypatch.setattr(config, "METRICS_TOKEN", "segredo-metrics")
    with TestClient(app) as c:
        assert c.get("/metrics").status_code == 403
        assert c.get("/metrics", params={"token": "errado"}).status_code == 403
        assert c.get("/metrics", params={"token": "segredo-metrics"}).status_code == 200


def test_login_gera_log_de_acesso_e_monitoramento():
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"empresa": "Mon Co", "email": "m@m.com",
                                         "senha": "senha-forte-1"})
        c.post("/api/auth/login", json={"email": "m@m.com", "senha": "errada"})   # falha
        tok = c.post("/api/auth/login", json={"email": "m@m.com", "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        d = c.get("/api/portal/monitoramento", headers=h).json()
        assert "servico" in d and "banco" in d["servico"]
        acoes = [a["action"] for a in d["acessos"]]
        assert "login_ok" in acoes and "login_falha" in acoes and "cadastro" in acoes
