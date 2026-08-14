"""Testes das regras de negócio centrais (correlação, políticas, agregação YOLO)."""
from app.analyzers import SimuladoEpiAnalyzer, YoloEpiAnalyzer
from app.policy import (POLITICA_DEFAULT, deteccoes_do_imei, grupo_do_imei,
                        resolver_deteccoes)
from app.yuv_utils import normalize_alarm_label, parse_file_name
from pathlib import Path


def test_normalize_alarm_label():
    # exemplo real da documentação YUV
    label = "30,31,35,33,31,32,36,25,05,22,10,51,27,00,05,00"
    assert normalize_alarm_label(label) == "30313533313236250522105127000500"


def test_parse_file_name_casa_com_alarm_label():
    nome = "12345678910111213_30313533313236250522105127000500_3_01.jpg"
    p = parse_file_name(nome)
    assert p is not None
    assert p.imei == "12345678910111213"
    assert p.label == "30313533313236250522105127000500"
    assert p.tipo == 3 and p.seq == 1 and p.kind == "image"


def test_parse_file_name_video_e_invalido():
    p = parse_file_name("869247060253001_aabbcc00112233445566778899aabbcc_1_01.mp4")
    assert p is not None and p.kind == "video"
    assert parse_file_name("arquivo_estranho.jpg") is None


def test_resolver_deteccoes_epi():
    # detecções do grupo default (IMEI não atribuído)
    det = deteccoes_do_imei(POLITICA_DEFAULT, "imei-qualquer")
    assert resolver_deteccoes(det, 37, "imei:label") == ["cinto"]
    assert {"capacete", "oculos", "cinto", "celular", "sonolencia", "passageiro", "distracao"} \
        <= set(resolver_deteccoes(det, 25, "imei:label"))            # base + DMS ampliado (extras)
    assert "celular" in resolver_deteccoes(det, 13, "imei:label")    # uso de celular (+ DMS ampliado)
    assert {"celular", "distracao"} <= set(resolver_deteccoes(det, 10, "imei:label"))  # distração (10)
    assert resolver_deteccoes(det, 99, "imei:label") == []           # alarme sem detecção


def test_grupo_do_imei():
    # IMEI atribuído ao grupo Motofrete só passa por capacete/celular/sonolência
    pol = {"grupos": [
        {"nome": "Padrão", "default": True, "imeis": [], "deteccoes": {"cinto": {"ativa": True, "gatilhos": [25]}}},
        {"nome": "Moto", "default": False, "imeis": ["555"], "deteccoes": {"capacete": {"ativa": True, "gatilhos": [25]}}},
    ]}
    assert grupo_do_imei(pol, "555")["nome"] == "Moto"
    assert grupo_do_imei(pol, "999")["nome"] == "Padrão"        # não atribuído → default
    assert resolver_deteccoes(deteccoes_do_imei(pol, "555"), 25, "k") == ["capacete"]
    assert resolver_deteccoes(deteccoes_do_imei(pol, "999"), 25, "k") == ["cinto"]


def test_simulado_respeita_dicas_do_cenario():
    r = SimuladoEpiAnalyzer().analisar(Path("caso_1__sem_capacete_com_oculos_com_cinto.jpg"),
                                       ["capacete", "oculos", "cinto"])
    por = {i["deteccao"]: i["veredito"] for i in r.itens}
    assert por == {"capacete": "infracao", "oculos": "conforme", "cinto": "conforme"}


def test_yolo_agrega_por_deteccao(monkeypatch):
    y = YoloEpiAnalyzer(base_url="http://fake")
    # pré-filtro retorna objetos (por frame) + sinais faciais (por frame)
    monkeypatch.setattr(y, "_inferir", lambda frames: (
        [  # objetos
            [{"classe": "no-hardhat", "confianca": 0.91}, {"classe": "person", "confianca": 0.9},
             {"classe": "cell phone", "confianca": 0.8}, {"classe": "person", "confianca": 0.7}],
            [{"classe": "hardhat", "confianca": 0.40}],
        ],
        [  # facial: olhos fechados nos dois frames → sonolência
            {"rosto": True, "ear": 0.10, "mar": 0.2}, {"rosto": True, "ear": 0.12, "mar": 0.2},
        ],
    ))
    r = y.analisar([Path("f1.jpg"), Path("f2.jpg")],
                   ["capacete", "celular", "passageiro", "sonolencia", "oculos"])
    por = {i["deteccao"]: i for i in r.itens}
    assert por["capacete"]["veredito"] == "infracao"       # no-hardhat 0.91
    assert por["celular"]["veredito"] == "infracao"        # cell phone 0.80
    assert por["passageiro"]["veredito"] == "infracao"     # 2 pessoas
    assert por["sonolencia"]["veredito"] == "infracao"     # PERCLOS 100%
    assert por["oculos"]["veredito"] == "nao_visivel"      # sem sinal → escala ao VLM
