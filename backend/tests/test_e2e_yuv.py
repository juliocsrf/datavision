"""E2E: simula a jornada completa com o DataVision devolvendo o resultado à YUV.

Sobe um servidor HTTP fingindo ser o endpoint de callback da YUV, cadastra uma
empresa, configura a automação YUV apontando para esse servidor, envia o Data Push
(pushAlarm + pushAlarmFile + /occurrence) pelos webhooks reais, deixa o worker
analisar e verifica que a "YUV" recebeu o resultado (schema, occurrenceId, veredito)."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import config
from app.main import app


def _jpg(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (320, 200), "#334455").save(path, "JPEG")


def test_e2e_yuv_recebe_resultado(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SIMULADO_DECIDE", True)      # simulado decide pelo cenário do nome
    recebidos = []

    class YUV(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("content-length", 0))
            recebidos.append({
                "path": self.path,
                "sig": self.headers.get("X-DataVision-Signature"),
                "schema": self.headers.get("X-DataVision-Schema"),
                "body": json.loads(self.rfile.read(n) or b"{}"),
            })
            self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 8791), YUV)
    threading.Thread(target=lambda: [srv.handle_request() for _ in range(4)], daemon=True).start()

    imei = "869247060253001"                                 # IMEI numérico (formato YUV)
    label_raw = "30,31,35,33,31,32,36,25,05,22,10,51,27,00,05,00"
    label = "30313533313236250522105127000500"               # normalizado (hex, sem vírgulas)
    # mídia com dica de cenário no nome (o simulado lê após "__")
    url_path = tmp_path / f"{imei}_{label}_3_01__sem_capacete_com_oculos_com_cinto.jpg"
    _jpg(url_path)

    with TestClient(app) as c:
        tok = c.post("/api/auth/signup", json={"empresa": "Frota E2E", "email": "e2e@x.com",
                                              "senha": "senha-forte-1"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        wk = c.get("/api/portal/empresa", headers=h).json()["webhook_url"].split("/yuv/")[1]

        # automação YUV → nosso servidor "YUV"
        c.post("/api/portal/automacoes", headers=h, json={
            "name": "Retorno YUV", "connector": "yuv",
            "url": "http://127.0.0.1:8791/datavision/resultado", "secret": "seg-e2e",
            "opcoes": {"status_map": {"confirmado": "withRisk", "rejeitado": "noRisk",
                                      "incerto": "pending"}, "observacoes": "DataVision: {infracoes}"}})

        # Data Push da YUV (como a câmera → YUV → DataVision)
        c.post(f"/yuv/{wk}/jc450/pushAlarm", json=[{
            "imei": imei, "alarmTypeId": 25, "alarmLabel": label_raw,
            "gateTime": "2025-05-22T13:06:48Z", "driverId": 55, "licensePlate": "ABC1D23"}])
        c.post(f"/yuv/{wk}/jc450/pushAlarmFile", json=[{
            "fileName": f"{imei}_{label}_3_01.jpg", "url": f"file://{url_path}"}])
        c.post(f"/yuv/{wk}/occurrence", json=[{
            "occurrenceId": 555001, "deviceImei": imei, "driverId": 55,
            "firstAlarmAt": "2025-05-22T13:00:00Z", "lastAlarmAt": "2025-05-22T13:15:00Z"}])

        # espera o worker analisar e entregar à "YUV"
        for _ in range(25):
            if recebidos:
                break
            time.sleep(1)

    assert recebidos, "a YUV não recebeu o resultado"
    ev = recebidos[0]
    assert ev["path"] == "/datavision/resultado"
    assert ev["schema"] == "datavision.result.v1"
    assert ev["sig"] and ev["sig"].startswith("sha256=")     # assinado (HMAC)
    body = ev["body"]
    assert body["occurrenceId"] == 555001                    # ocorrência correlacionada
    assert body["veiculo"]["imei"] == imei
    assert body["veiculo"]["driverId"] == 55
    # análise real (não caminho de timeout): infração de capacete confirmada pelo cenário
    assert body["resultado"]["veredito"] == "confirmado"
    assert "Capacete de segurança" in body["resultado"]["infracoes"]
    assert body["tratativa_sugerida"]["status"] == "withRisk"   # pronto p/ a Tratativa da YUV
    assert body["tratativa_sugerida"]["driverId"] == 55
