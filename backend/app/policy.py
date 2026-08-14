"""Motor de políticas (US-07): regras de negócio declarativas por tenant × detecção.

Catálogo de detecções (EPI + DMS). Cada uma indica o `metodo` de primeira linha
no pré-filtro CV (yolo-service) — o que o YOLO/MediaPipe resolvem antes do VLM:
  yolo     → detecção de objeto (capacete, celular, passageiro/contagem de pessoas)
  facial   → MediaPipe (sonolência: olhos fechados/PERCLOS, bocejo)
  vlm      → só o VLM decide (óculos e cinto: sinal fraco no ângulo interno)
Gatilhos = alarmTypeId da YUV (docs/yuv/referências).
"""
from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PolicyVersion

# Tabela oficial de alarmes da YUV (docs/yuv/referências) — id → nome.
# Usada no vínculo por grupo: quais alarmTypeId disparam análise.
ALARMES_YUV = {
    1: "Armazenamento de vídeo", 2: "Risco de colisão", 3: "Vibração",
    4: "Vídeo remoto", 5: "Foto remota", 6: "Calibração anormal",
    7: "Nenhum rosto detectado", 8: "Olhos fechados", 9: "Bocejo",
    10: "Distração", 11: "Olhando para baixo", 12: "Fumando",
    13: "Uso de celular", 14: "Câmera coberta", 15: "SOS",
    16: "Aceleração rápida", 17: "Desaceleração rápida", 18: "Curva brusca",
    19: "Excesso de velocidade", 20: "Cansado", 21: "Cartão quase cheio",
    22: "Sem cartão de memória", 23: "Desconexão elétrica", 24: "Baixa voltagem",
    25: "Foto/vídeo cronometrado", 26: "RFID", 27: "Saída de faixa",
    28: "Proximidade do veículo à frente", 29: "Risco de colisão com pedestre",
    30: "Troca de faixa frequente", 31: "Limite de velocidade da estrada",
    32: "Obstáculo", 33: "Sinal de trânsito", 34: "Captura ativa",
    35: "Fadiga", 36: "Motorista não reconhecido", 37: "Sem cinto",
    38: "Reboque/roubo", 39: "Entrada em ponto cego GPS", 40: "Saída de ponto cego GPS",
    41: "Desligamento", 42: "Violação", 43: "Desligamento por bateria baixa",
    44: "Tampa removida", 45: "Bateria interna baixa", 46: "Com cinto",
    47: "Falha no reconhecimento facial", 48: "Reconhecimento facial",
    49: "Colisão", 50: "Restaurar óleo/energia", 51: "Desconectar óleo/energia",
}

# Origem do alerta do EQUIPAMENTO → detecção da IA correspondente. Base do índice
# de falso alerta: a câmera alertou X; a IA confirmou X? (o produto da DataVision)
ALARME_PARA_DETECCAO = {
    8: "sonolencia", 9: "sonolencia", 20: "sonolencia", 35: "sonolencia",
    10: "distracao", 11: "distracao",
    12: "fumar", 13: "celular", 14: "camera_obstruida", 37: "cinto",
}

# nome mantido por compatibilidade; hoje é o catálogo completo (EPI + DMS)
DETECCOES_EPI = {
    "capacete": {
        "rotulo": "Capacete de segurança",
        "grupo": "epi", "metodo": "yolo",
        "gatilhos": [25, 4, 5],
        "pergunta": "O motorista está usando capacete de segurança?",
    },
    "oculos": {
        "rotulo": "Óculos de segurança",
        "grupo": "epi", "metodo": "vlm",
        "gatilhos": [25, 4, 5],
        "pergunta": "O motorista está usando óculos de segurança?",
    },
    "cinto": {
        "rotulo": "Cinto de segurança",
        "grupo": "epi", "metodo": "vlm",
        "gatilhos": [37, 46, 25, 4, 5],
        "pergunta": "O motorista está com o cinto de segurança afivelado?",
    },
    "celular": {
        "rotulo": "Uso de celular",
        "grupo": "dms", "metodo": "yolo",
        "gatilhos": [13, 10, 11, 25],
        "pergunta": "O motorista está manuseando um celular?",
    },
    "sonolencia": {
        "rotulo": "Sonolência",
        "grupo": "dms", "metodo": "facial",
        "gatilhos": [35, 8, 20, 9, 25],
        "pergunta": "O motorista aparenta sonolência — olhos fechados por tempo prolongado, cabeça caindo ou bocejo?",
    },
    "distracao": {
        "rotulo": "Distração",
        "grupo": "dms", "metodo": "facial",
        "gatilhos": [10, 11, 25],
        "pergunta": "O motorista está distraído — cabeça virada para fora da via, olhando para baixo ou para cima por tempo prolongado?",
    },
    "passageiro": {
        "rotulo": "Passageiro / carona",
        "grupo": "dms", "metodo": "yolo",
        "gatilhos": [25, 4, 5, 34],
        "pergunta": "Quantas pessoas há na cabine? Informe a CONTAGEM e se há passageiro/carona "
                    "além do motorista (infração quando há 2 ou mais pessoas).",
    },
    "fumar": {
        "rotulo": "Fumar ao volante",
        "grupo": "dms", "metodo": "vlm",
        "gatilhos": [25, 10, 11, 13],
        "pergunta": "O motorista está fumando (cigarro, vape ou similar) enquanto dirige?",
    },
    "camera_obstruida": {
        "rotulo": "Câmera obstruída/adulterada",
        "grupo": "dms", "metodo": "vlm",
        "gatilhos": [25, 10, 11, 13],
        "pergunta": "A câmera do motorista está coberta, obstruída, borrada ou desviada de "
                    "propósito (sem visão do rosto/cabine)?",
    },
    "fone": {
        "rotulo": "Fone de ouvido",
        "grupo": "dms", "metodo": "vlm",
        "gatilhos": [25, 10, 11, 13],
        "pergunta": "O motorista está usando fone de ouvido ou headset enquanto dirige?",
    },
    "comer_beber": {
        "rotulo": "Comer ou beber ao volante",
        "grupo": "dms", "metodo": "vlm",
        "gatilhos": [25, 10, 11, 13],
        "pergunta": "O motorista está comendo ou bebendo enquanto dirige?",
    },
    "maos_fora_volante": {
        "rotulo": "Mãos fora do volante",
        "grupo": "dms", "metodo": "vlm",
        "gatilhos": [25, 10, 11, 13],
        "pergunta": "O motorista está com as duas mãos fora do volante por tempo prolongado?",
    },
    "motorista_ausente": {
        "rotulo": "Motorista ausente",
        "grupo": "dms", "metodo": "vlm",
        "gatilhos": [25, 10, 11, 13],
        "pergunta": "O assento do motorista está vazio com o veículo aparentemente em operação?",
    },
}

_DET_DEFAULT: dict[str, Any] = {
        "capacete": {
            "ativa": True,
            "gatilhos": [25, 4, 5],
            "amostragem": {"modo": "todos"},
            "frames": 4,
            "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "resumo_diario",
            "janela_dedupe_min": 10,
            "trilho": "batch",
        },
        "oculos": {
            "ativa": True,
            "gatilhos": [25, 4, 5],
            "amostragem": {"modo": "todos"},
            "frames": 4,
            "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "resumo_diario",
            "janela_dedupe_min": 10,
            "trilho": "batch",
        },
        "cinto": {
            "ativa": True,
            "gatilhos": [37, 46, 25, 4, 5],
            "amostragem": {"modo": "todos"},
            "frames": 4,
            "faixas": {"confirma": 0.88, "rejeita": 0.85},
            "notificacao": "email_imediato",
            "janela_dedupe_min": 10,
            "trilho": "batch",
        },
        "celular": {
            "ativa": True,
            "gatilhos": [13, 10, 11, 25],
            "amostragem": {"modo": "todos"},
            "frames": 9,
            "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "email_imediato",
            "janela_dedupe_min": 10,
            "trilho": "critico",
        },
        "sonolencia": {
            "ativa": True,
            "gatilhos": [35, 8, 20, 9, 25],
            "amostragem": {"modo": "todos"},
            "frames": 9,
            "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "email_imediato",
            "janela_dedupe_min": 10,
            "trilho": "critico",
        },
        "distracao": {
            "ativa": True,
            "gatilhos": [10, 11, 25],
            "amostragem": {"modo": "todos"},
            "frames": 9,
            "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "email_imediato",
            "janela_dedupe_min": 10,
            "trilho": "critico",
        },
        "passageiro": {
            "ativa": True,
            "gatilhos": [25, 4, 5, 34],
            "amostragem": {"modo": "todos"},
            "frames": 4,
            "faixas": {"confirma": 0.80, "rejeita": 0.80},
            "notificacao": "resumo_diario",
            "janela_dedupe_min": 10,
            "trilho": "batch",
        },
        # --- DMS ampliado (metodo=vlm; roda no clipe interno que a YUV já envia) ---
        "fumar": {
            "ativa": True, "gatilhos": [25, 10, 11, 13], "amostragem": {"modo": "todos"},
            "frames": 9, "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "resumo_diario", "janela_dedupe_min": 10, "trilho": "batch",
        },
        "camera_obstruida": {
            "ativa": True, "gatilhos": [25, 10, 11, 13], "amostragem": {"modo": "todos"},
            "frames": 4, "faixas": {"confirma": 0.80, "rejeita": 0.80},
            "notificacao": "email_imediato", "janela_dedupe_min": 10, "trilho": "critico",
        },
        "fone": {
            "ativa": True, "gatilhos": [25, 10, 11, 13], "amostragem": {"modo": "todos"},
            "frames": 9, "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "resumo_diario", "janela_dedupe_min": 10, "trilho": "batch",
        },
        "comer_beber": {
            "ativa": True, "gatilhos": [25, 10, 11, 13], "amostragem": {"modo": "todos"},
            "frames": 9, "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "resumo_diario", "janela_dedupe_min": 10, "trilho": "batch",
        },
        "maos_fora_volante": {
            "ativa": True, "gatilhos": [25, 10, 11, 13], "amostragem": {"modo": "todos"},
            "frames": 9, "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "resumo_diario", "janela_dedupe_min": 10, "trilho": "batch",
        },
        "motorista_ausente": {
            "ativa": True, "gatilhos": [25, 10, 11, 13], "amostragem": {"modo": "todos"},
            "frames": 4, "faixas": {"confirma": 0.85, "rejeita": 0.85},
            "notificacao": "email_imediato", "janela_dedupe_min": 10, "trilho": "critico",
        },
}


def _det_subset(chaves: list[str]) -> dict:
    """Recorta o catálogo default só com as detecções escolhidas (para um grupo)."""
    return {k: dict(_DET_DEFAULT[k]) for k in chaves if k in _DET_DEFAULT}


# Grupos de detecção: cada grupo tem um conjunto de detecções e uma lista de IMEIs.
# Um IMEI só passa pelas verificações do seu grupo. O grupo 'default' cobre os IMEIs
# não atribuídos. Exemplos prontos ilustram frotas com necessidades diferentes.
POLITICA_DEFAULT: dict[str, Any] = {
    "grupos": [
        {"nome": "Padrão (todos os veículos)", "default": True, "imeis": [],
         "deteccoes": _DET_DEFAULT},
        {"nome": "Motofrete", "default": False, "imeis": [],
         "deteccoes": _det_subset(["capacete", "celular", "sonolencia", "distracao"])},
        {"nome": "Carga / rodoviário", "default": False, "imeis": [],
         "deteccoes": _det_subset(["cinto", "sonolencia", "distracao", "celular", "passageiro"])},
        {"nome": "DMS ampliado (comportamento do motorista)", "default": False, "imeis": [],
         "deteccoes": _det_subset(["celular", "sonolencia", "distracao", "passageiro", "fumar",
                                   "camera_obstruida", "fone", "comer_beber", "maos_fora_volante",
                                   "motorista_ausente"])},
    ],
    "teto_custo_mes_brl": 3000.0,
}


def get_active_policy(db: Session, tenant_id: int) -> PolicyVersion | None:
    return db.scalar(
        select(PolicyVersion)
        .where(PolicyVersion.tenant_id == tenant_id, PolicyVersion.active.is_(True))
        .order_by(PolicyVersion.version.desc())
    )


def _amostragem_aceita(cfg: dict, chave: str) -> bool:
    """Amostragem determinística por hash — reproduzível e sem estado (US-07/T-07.2)."""
    modo = (cfg or {}).get("modo", "todos")
    h = int(hashlib.sha256(chave.encode()).hexdigest()[:8], 16) % 100
    if modo == "todos":
        return True
    if modo == "percentual":
        return h < int(cfg.get("valor", 100))
    if modo == "um_a_cada":
        return h % max(int(cfg.get("n", 1)), 1) == 0
    return True


def grupos_da_policy(policy: dict) -> list[dict]:
    """Lista de grupos da política (compat: shape antigo vira um grupo default)."""
    if policy.get("grupos"):
        return policy["grupos"]
    return [{"nome": "Padrão", "default": True, "imeis": [], "deteccoes": policy.get("deteccoes", {})}]


def grupo_do_imei(policy: dict, imei: str | None) -> dict:
    """Grupo a que o IMEI pertence; se não estiver atribuído, o grupo default."""
    grupos = grupos_da_policy(policy)
    if imei:
        for g in grupos:
            if imei in (g.get("imeis") or []):
                return g
    for g in grupos:
        if g.get("default"):
            return g
    return grupos[0] if grupos else {"nome": "—", "deteccoes": {}}


def deteccoes_do_imei(policy: dict, imei: str | None) -> dict:
    """Config de detecções efetiva para o IMEI (do seu grupo)."""
    return grupo_do_imei(policy, imei).get("deteccoes", {})


def modelo_do_grupo(policy: dict, imei: str | None) -> str | None:
    """Chave do ModelVersion vinculado ao grupo do IMEI (modelo treinado para um
    projeto especial). None → o pipeline usa os modelos default/ativos do tenant."""
    return grupo_do_imei(policy, imei).get("modelo") or None


def imei_cadastrado(policy: dict, imei: str | None) -> bool:
    """IMEI está explicitamente listado em algum grupo (frota cadastrada)."""
    if not imei:
        return False
    return any(imei in (g.get("imeis") or []) for g in grupos_da_policy(policy))


def canais_do_imei(policy: dict, imei: str | None) -> list[int] | None:
    """Canais de câmera que o cliente liberou para este IMEI (informados no cadastro).
    None/vazio = todos os canais. Mídia de canal fora da lista é ignorada."""
    if not imei:
        return None
    canais = (grupo_do_imei(policy, imei).get("canais") or {}).get(imei)
    if not canais:
        return None
    try:
        return [int(c) for c in canais]
    except (TypeError, ValueError):
        return None


def somente_imeis_cadastrados(policy: dict) -> bool:
    """Quando ligado, alarmes de IMEI que não está em nenhum grupo são ARQUIVADOS
    sem análise (a YUV manda a frota toda; só processamos o que foi cadastrado)."""
    return bool((policy or {}).get("somente_imeis_cadastrados"))


def vlm_audita_yolo(policy: dict) -> bool:
    """Botão 'VLM audita YOLO' (por tenant, na política). Ligado: o VLM revê tudo
    (audita o grátis, gera destilação, custa mais). Desligado: o que o YOLO resolve
    morre no YOLO e o VLM só entra nos escalados. Default: config.VLM_AUDITA_YOLO."""
    from . import config
    v = (policy or {}).get("vlm_audita_yolo")
    return config.VLM_AUDITA_YOLO if v is None else bool(v)


def resolver_deteccoes(deteccoes: dict, alarm_type_id: int, chave_amostragem: str) -> list[str]:
    """Quais detecções ativas este alarmTypeId dispara, já aplicada a amostragem.
    `deteccoes` é a config do grupo do IMEI (ver deteccoes_do_imei)."""
    disparadas: list[str] = []
    for key, det in (deteccoes or {}).items():
        if not det.get("ativa"):
            continue
        if alarm_type_id not in det.get("gatilhos", []):
            continue
        if not _amostragem_aceita(det.get("amostragem"), f"{chave_amostragem}:{key}"):
            continue
        disparadas.append(key)
    return disparadas


def resolver_deteccoes_grupo(grupo: dict, alarm_type_id: int, chave_amostragem: str) -> list[str]:
    """Resolvedor por GRUPO: se o grupo vincula `alarmes` (lista de alarmTypeId da
    YUV), um alarme da lista dispara TODAS as detecções ativas do grupo (com a
    amostragem de cada uma); fora da lista, nada é analisado. Sem `alarmes`
    definido, vale o comportamento clássico (gatilhos por detecção)."""
    deteccoes = grupo.get("deteccoes", {}) or {}
    alarmes = grupo.get("alarmes") or []
    if alarmes:
        if alarm_type_id not in [int(a) for a in alarmes]:
            return []
        return [k for k, det in deteccoes.items()
                if det.get("ativa")
                and _amostragem_aceita(det.get("amostragem"), f"{chave_amostragem}:{k}")]
    return resolver_deteccoes(deteccoes, alarm_type_id, chave_amostragem)


def config_da_deteccao(deteccoes: dict, key: str) -> dict:
    return (deteccoes or {}).get(key, {})


def frames_para_caso(deteccoes: dict, detections: list[str]) -> int:
    valores = [int(config_da_deteccao(deteccoes, d).get("frames", 4)) for d in detections] or [4]
    return max(valores)


def janela_dedupe_min(deteccoes: dict, detections: list[str]) -> int:
    valores = [int(config_da_deteccao(deteccoes, d).get("janela_dedupe_min", 10)) for d in detections] or [10]
    return max(valores)
