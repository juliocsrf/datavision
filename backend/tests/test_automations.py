"""Testes das automações de saída (US-17): filtros, evento, assinatura e anti-SSRF."""
import hashlib
import hmac

import pytest

from app import automations, config
from app.models import (V_CONFIRMADO, V_INCERTO, V_REJEITADO, Automation, Caso)


def _caso(**kw):
    base = dict(tenant_id=1, imei="123", trigger_alarm_type_id=25, alarm_label_norm="x",
                detections=["capacete", "cinto"], verdict=V_CONFIRMADO, confidence=0.9,
                results=[{"deteccao": "capacete", "veredito": "infracao",
                          "status": V_CONFIRMADO, "confianca": 0.9}])
    base.update(kw)
    return Caso(**base)


def _auto(**kw):
    base = dict(tenant_id=1, name="a", connector="webhook", active=True, url="https://x/y",
                eventos=[], vereditos=[], deteccoes=[], grupos=[], min_confianca=0.0)
    base.update(kw)
    return Automation(**base)


def test_casa_sem_filtros_aceita_tudo():
    assert automations._casa(_auto(), _caso(), "analise_concluida", "Padrão") is True


def test_casa_inativa_nunca_dispara():
    assert automations._casa(_auto(active=False), _caso(), "analise_concluida", "Padrão") is False


def test_casa_filtra_por_evento_e_veredito():
    a = _auto(eventos=["revisao_humana"], vereditos=[V_CONFIRMADO])
    assert automations._casa(a, _caso(), "analise_concluida", None) is False   # evento fora
    assert automations._casa(a, _caso(), "revisao_humana", None) is True
    assert automations._casa(a, _caso(verdict=V_REJEITADO), "revisao_humana", None) is False


def test_casa_filtra_por_confianca_deteccao_e_grupo():
    assert automations._casa(_auto(min_confianca=0.95), _caso(confidence=0.9), "analise_concluida", "P") is False
    assert automations._casa(_auto(deteccoes=["celular"]), _caso(), "analise_concluida", "P") is False
    # o caso cobre [capacete, cinto] mas só capacete é infração confirmada
    assert automations._casa(_auto(deteccoes=["capacete"]), _caso(), "analise_concluida", "P") is True
    assert automations._casa(_auto(deteccoes=["cinto"]), _caso(), "analise_concluida", "P") is False
    assert automations._casa(_auto(grupos=["Motofrete"]), _caso(), "analise_concluida", "Padrão") is False
    assert automations._casa(_auto(grupos=["Motofrete"]), _caso(), "analise_concluida", "Motofrete") is True


def test_deteccoes_alvo_usa_infracoes_e_cai_para_cobertura():
    # com infração confirmada → só a infração conta
    assert automations._deteccoes_alvo(_caso()) == {"capacete"}
    # caso rejeitado (sem infração confirmada) → cai para a cobertura do caso
    rejeitado = _caso(verdict=V_REJEITADO,
                      results=[{"deteccao": "capacete", "status": V_REJEITADO}])
    assert automations._deteccoes_alvo(rejeitado) == {"capacete", "cinto"}
    # automação escutando rejeitados por detecção ainda dispara
    a = _auto(vereditos=[V_REJEITADO], deteccoes=["cinto"])
    assert automations._casa(a, rejeitado, "analise_concluida", "P") is True


def test_limpo_remove_crlf_do_assunto():
    sujo = "PLACA\r\nBcc: attacker@x.com"
    limpo = automations._limpo(sujo)
    assert "\r" not in limpo and "\n" not in limpo     # sem injeção de header
    assert limpo.startswith("PLACA")


def test_montar_evento_tem_contrato_estavel():
    ev = automations.montar_evento(_caso(), "analise_concluida", "Padrão")
    assert ev["evento"] == "analise_concluida"
    assert ev["caso"]["veredito"] == V_CONFIRMADO
    assert ev["veiculo"]["imei"] == "123"
    assert ev["caso"]["infracoes"] == ["Capacete de segurança"]
    assert ev["itens"][0]["rotulo"] == "Capacete de segurança"


def test_assinatura_hmac():
    corpo = b'{"evento":"teste"}'
    assert automations.assinar("k", corpo) == "sha256=" + hmac.new(b"k", corpo, hashlib.sha256).hexdigest()


def test_ssrf_bloqueia_privado_e_exige_https(monkeypatch):
    monkeypatch.setattr(config, "AUTOMACAO_PERMITIR_HOST_PRIVADO", False)
    with pytest.raises(ValueError):
        automations._validar_url_saida("http://exemplo.com/x")           # http em prod
    with pytest.raises(ValueError):
        automations._validar_url_saida("https://169.254.169.254/meta")   # link-local
    with pytest.raises(ValueError):
        automations._validar_url_saida("ftp://exemplo.com")              # esquema inválido


def test_ssrf_permite_privado_em_dev(monkeypatch):
    monkeypatch.setattr(config, "AUTOMACAO_PERMITIR_HOST_PRIVADO", True)
    automations._validar_url_saida("http://localhost:5678/webhook/n8n")  # não levanta


# ------------------------------ conector YUV -------------------------------- #
def test_montar_evento_inclui_occurrence_e_driver():
    ev = automations.montar_evento(_caso(occurrence_id=154872, driver_id=77), "analise_concluida", "P")
    assert ev["caso"]["occurrence_id"] == 154872
    assert ev["caso"]["driver_id"] == 77
    assert ev["veiculo"]["motorista_id"] == 77


def test_render_obs_interpola_com_seguranca():
    caso = {"infracoes": ["Capacete de segurança"], "veredito": "confirmado", "confianca": 0.9, "id": 5}
    assert automations._render_obs("{veredito}: {infracoes}", caso) == "confirmado: Capacete de segurança"
    assert automations._render_obs("sem variaveis", caso) == "sem variaveis"       # não quebra
    assert automations._render_obs(None, caso).startswith("DataVision")            # template padrão


def test_montar_payload_yuv_contrato():
    evento = automations.montar_evento(
        _caso(occurrence_id=999, driver_id=77), "analise_concluida", "Padrão")
    p = automations.montar_payload_yuv(evento, {"status_map": {"confirmado": "withRisk"},
                                                "observacoes": "obs {caso_id}"})
    assert p["schema"] == "datavision.result.v1"
    assert p["occurrenceId"] == 999
    assert p["resultado"]["veredito"] == V_CONFIRMADO
    assert p["resultado"]["infracoes"] == ["Capacete de segurança"]
    assert p["veiculo"]["driverId"] == 77
    assert p["tratativa_sugerida"]["status"] == "withRisk"
    assert p["tratativa_sugerida"]["driverId"] == 77


def test_payload_yuv_sem_mapa_omite_tratativa():
    evento = automations.montar_evento(_caso(occurrence_id=None), "analise_concluida", "P")
    p = automations.montar_payload_yuv(evento, {})     # sem status_map
    assert p["occurrenceId"] is None                   # opcional (sem /occurrence correlacionado)
    assert p["tratativa_sugerida"] is None


def test_entregar_yuv_posta_no_callback(monkeypatch):
    monkeypatch.setattr(config, "AUTOMACAO_PERMITIR_HOST_PRIVADO", True)
    cap = {}

    class _Resp:
        status_code = 200
        def raise_for_status(self): pass

    def _fake_post(url, content=None, headers=None, **kw):
        cap["url"] = url; cap["body"] = content; cap["headers"] = headers
        return _Resp()

    monkeypatch.setattr(automations.httpx, "post", _fake_post)

    class _DB:                                          # sem correlação tardia (get → None)
        def get(self, *a):
            return None

    auto = _auto(connector="yuv", url="https://api.yuv.com.br/datavision/resultado",
                 secret="s", headers={"Authorization": "Bearer T"},
                 opcoes={"status_map": {"confirmado": "withRisk"}, "observacoes": "obs {veredito}"})
    evento = automations.montar_evento(_caso(occurrence_id=999, driver_id=77), "analise_concluida", "P")
    code, override = automations._entregar_yuv(_DB(), auto, evento)
    assert code == 200 and override is None
    assert cap["url"] == "https://api.yuv.com.br/datavision/resultado"   # posta no callback, sem /handle
    assert cap["headers"]["X-DataVision-Schema"] == "datavision.result.v1"
    assert cap["headers"]["Authorization"] == "Bearer T"
    assert cap["headers"]["X-DataVision-Signature"].startswith("sha256=")
    import json as _json
    body = _json.loads(cap["body"])
    assert body["occurrenceId"] == 999
    assert body["resultado"]["veredito"] == V_CONFIRMADO
    assert body["tratativa_sugerida"] == {"driverId": 77, "status": "withRisk",
                                          "observations": "obs confirmado"}
