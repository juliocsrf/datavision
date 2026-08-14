"""Analisadores — o "modelo de IA" que dá o veredito por detecção (US-08).

Primeiro modelo do catálogo: **prompt-epi** (capacete, óculos, cinto) via VLM.
Sem ANTHROPIC_API_KEY o sistema usa **simulado-epi**, um analisador
determinístico que permite rodar o fluxo completo localmente.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .policy import DETECCOES_EPI

VEREDITOS_ITEM = ("infracao", "conforme", "nao_visivel")


@dataclass
class ResultadoAnalise:
    itens: list[dict]                 # [{deteccao, veredito, confianca, evidencia, frames, box_2d?}]
    model_key: str
    model_version: str
    tokens_in: int = 0
    tokens_out: int = 0
    custo_brl: float = 0.0
    latencia_ms: int = 0
    bruto: str = field(default="", repr=False)


PROMPT_EPI = """Você é um analisador de segurança veicular da DataVision.
A imagem é uma grade de frames da câmera interna da cabine de um veículo de frota
(carimbo de tempo em cada célula, muitas vezes em preto e branco / infravermelho à noite).
Avalie APENAS os itens de EPI pedidos, de forma independente, considerando o motorista no assento.

Itens a avaliar: {itens}

Responda SOMENTE com JSON válido, sem texto fora do JSON, no formato:
{{"itens":[{{"deteccao":"<chave>","veredito":"infracao|conforme|nao_visivel",
"confianca":0.0,"evidencia":"frase curta em pt-BR citando o que se vê",
"frames":[indices das células relevantes, começando em 1],
"box_2d":[ymin,xmin,ymax,xmax]}}]}}

O campo box_2d é a caixa delimitadora da REGIÃO da imagem em que você baseou o veredito
(a cabeça para capacete, os olhos para óculos, o tronco para cinto), em coordenadas
normalizadas de 0 a 1000 sobre a imagem inteira da grade. Use a melhor célula.

As células da grade estão em ORDEM CRONOLÓGICA (t cresce da esquerda para a direita,
de cima para baixo — o carimbo em cada célula indica o segundo). Avalie a SEQUÊNCIA,
não um instante isolado.

Regras:
- "infracao" = comportamento/ausência de EPI presente. "conforme" = tudo certo. "nao_visivel" = não dá para afirmar (não chute).
- Cinto: faixa diagonal atravessando o tronco do ombro ao quadril.
- Capacete: item rígido cobrindo a cabeça; cabelo/boné exposto = ausente.
- Óculos de segurança: lentes de proteção sobre os olhos; rosto descoberto = ausente.
- Celular: aparelho na mão / manuseando.
- Passageiro: mais de uma pessoa na cabine.
- Sonolência (TEMPORAL): olhos fechados por VÁRIAS células consecutivas = microssono (infração);
  uma piscada isolada (1 célula) NÃO é sonolência. Considere também cabeça pendendo e bocejo.
- Distração (TEMPORAL): cabeça virada para fora da via, olhando para baixo (colo/celular) ou para cima
  por várias células seguidas = infração; um relance rápido (mirar retrovisor) NÃO é distração.
- confianca reflete sua certeza (0 a 1). Na dúvida entre infracao e conforme, use nao_visivel.{calibracao}"""


def _bloco_calibracao(few_shot: list[dict] | None) -> str:
    """Exemplos aprendidos de revisões humanas (ciclo de aprendizado contínuo)."""
    if not few_shot:
        return ""
    linhas = [f'  - {DETECCOES_EPI.get(e["deteccao"], {}).get("rotulo", e["deteccao"])}: '
              f'veredito correto "{e["veredito_correto"]}" quando {e["descricao"]}'
              for e in few_shot if e.get("descricao")]
    if not linhas:
        return ""
    return ("\n\nExemplos calibradores (casos reais corrigidos por revisão humana — "
            "aprenda com eles):\n" + "\n".join(linhas))


def _extrair_json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto, re.DOTALL)
    if not m:
        raise ValueError("resposta sem JSON")
    return json.loads(m.group(0))


def _validar_itens(payload: dict, detections: list[str]) -> list[dict]:
    itens_ok: list[dict] = []
    recebidos = {i.get("deteccao"): i for i in payload.get("itens", []) if isinstance(i, dict)}
    for det in detections:
        item = recebidos.get(det)
        if not item or item.get("veredito") not in VEREDITOS_ITEM:
            itens_ok.append({"deteccao": det, "veredito": "nao_visivel", "confianca": 0.0,
                             "evidencia": "resposta do modelo inválida para este item", "frames": []})
            continue
        conf = float(item.get("confianca") or 0.0)
        box = item.get("box_2d") or item.get("box")
        box_norm = None
        if isinstance(box, list) and len(box) == 4:
            try:
                box_norm = [max(0, min(1000, int(v))) for v in box]   # [ymin,xmin,ymax,xmax] 0..1000
            except (TypeError, ValueError):
                box_norm = None
        itens_ok.append({
            "deteccao": det,
            "veredito": item["veredito"],
            "confianca": max(0.0, min(conf, 1.0)),
            "evidencia": str(item.get("evidencia") or "")[:500],
            "frames": [int(f) for f in (item.get("frames") or []) if isinstance(f, (int, float))][:9],
            "box_2d": box_norm,
        })
    return itens_ok


def _itens_txt(detections: list[str]) -> str:
    return "; ".join(
        f'{d} = "{DETECCOES_EPI[d]["rotulo"]}" ({DETECCOES_EPI[d]["pergunta"]})'
        for d in detections
    )


class GeminiEpiAnalyzer:
    """prompt-epi via API Gemini (Google) — REST, sem SDK. O VLM do blueprint de custo."""

    key = "prompt-epi"
    version = "v1-gemini"

    def __init__(self, few_shot: list[dict] | None = None):
        self.few_shot = few_shot or []

    def analisar(self, grid_path: Path, detections: list[str]) -> ResultadoAnalise:
        import httpx

        prompt = PROMPT_EPI.format(itens=_itens_txt(detections),
                                   calibracao=_bloco_calibracao(self.few_shot))
        img_b64 = base64.standard_b64encode(grid_path.read_bytes()).decode()
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{config.GEMINI_MODEL}:generateContent")
        body = {
            "contents": [{"parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}},
            ]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        data = None
        for tentativa in range(4):                    # backoff em 429/503 (cota/limite)
            r = httpx.post(url, params={"key": config.GEMINI_API_KEY}, json=body, timeout=60)
            if r.status_code in (429, 503) and tentativa < 3:
                import time
                time.sleep(2 ** tentativa)             # 1s, 2s, 4s
                continue
            r.raise_for_status()
            data = r.json()
            break
        cand = data["candidates"][0]
        texto = "".join(p.get("text", "") for p in cand["content"]["parts"])
        itens = _validar_itens(_extrair_json(texto), detections)
        uso = data.get("usageMetadata", {})
        t_in = int(uso.get("promptTokenCount", 0))
        t_out = int(uso.get("candidatesTokenCount", 0))
        custo_usd = (t_in / 1e6) * config.GEMINI_PRECO_IN_USD_MTOK + (t_out / 1e6) * config.GEMINI_PRECO_OUT_USD_MTOK
        return ResultadoAnalise(
            itens=itens, model_key=self.key, model_version=self.version,
            tokens_in=t_in, tokens_out=t_out,
            custo_brl=round(custo_usd * config.USD_BRL, 4), bruto=texto,
        )


class VlmEpiAnalyzer:
    """prompt-epi via API Anthropic (visão) — alternativa ao Gemini."""

    key = "prompt-epi"
    version = "v1-claude"

    def __init__(self, few_shot: list[dict] | None = None):
        self.few_shot = few_shot or []

    def analisar(self, grid_path: Path, detections: list[str]) -> ResultadoAnalise:
        import anthropic  # import tardio: dependência só é exigida quando há chave

        prompt = PROMPT_EPI.format(itens=_itens_txt(detections),
                                   calibracao=_bloco_calibracao(self.few_shot))
        img_b64 = base64.standard_b64encode(grid_path.read_bytes()).decode()
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        msg = client.messages.create(
            model=config.VLM_MODEL,
            max_tokens=config.VLM_MAX_TOKENS,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img_b64}},
                    {"type": "text", "text": prompt},
                ],
            }],
        )
        texto = "".join(b.text for b in msg.content if b.type == "text")
        itens = _validar_itens(_extrair_json(texto), detections)
        t_in = msg.usage.input_tokens
        t_out = msg.usage.output_tokens
        custo_usd = (t_in / 1e6) * config.VLM_PRECO_IN_USD_MTOK + (t_out / 1e6) * config.VLM_PRECO_OUT_USD_MTOK
        return ResultadoAnalise(
            itens=itens, model_key=self.key, model_version=self.version,
            tokens_in=t_in, tokens_out=t_out,
            custo_brl=round(custo_usd * config.USD_BRL, 4), bruto=texto,
        )


class SimuladoEpiAnalyzer:
    """Determinístico por hash — mantém o pipeline demonstrável sem chave de API.
    Se o nome do arquivo de mídia contiver dicas (sem_capacete, com_cinto...),
    o simulado as respeita — o simulador da YUV usa isso nos cenários."""

    key = "simulado-epi"
    version = "v1"

    _DICAS = {
        "capacete": ("sem_capacete", "com_capacete"),
        "oculos": ("sem_oculos", "com_oculos"),
        "cinto": ("sem_cinto", "com_cinto"),
    }

    def analisar(self, grid_path: Path, detections: list[str]) -> ResultadoAnalise:
        nome = grid_path.name.lower()
        itens: list[dict] = []
        for det in detections:
            dica_sem, dica_com = self._DICAS.get(det, (f"__{det}_sem__", f"__{det}_com__"))
            if dica_sem in nome:
                veredito, conf = "infracao", 0.93
            elif dica_com in nome:
                veredito, conf = "conforme", 0.94
            else:
                h = int(hashlib.sha256(f"{grid_path.name}:{det}".encode()).hexdigest()[:8], 16) % 100
                if h < 30:
                    veredito, conf = "infracao", 0.90 + (h % 8) / 100
                elif h < 80:
                    veredito, conf = "conforme", 0.90 + (h % 9) / 100
                else:
                    veredito, conf = "nao_visivel", 0.45 + (h % 20) / 100
            rotulo = DETECCOES_EPI.get(det, {}).get("rotulo", det).lower()
            evid = {
                "infracao": f"motorista aparece sem {rotulo} nos frames analisados (análise simulada)",
                "conforme": f"{rotulo} visível e em uso correto (análise simulada)",
                "nao_visivel": f"ângulo/qualidade não permitem avaliar {rotulo} (análise simulada)",
            }[veredito]
            frames = [1 + int(hashlib.sha256(f"f:{grid_path.name}:{det}".encode()).hexdigest()[:2], 16) % 4]
            itens.append({"deteccao": det, "veredito": veredito, "confianca": round(conf, 2),
                          "evidencia": evid, "frames": frames})
        return ResultadoAnalise(itens=itens, model_key=self.key, model_version=self.version)


def analyzer_disponivel(few_shot: list[dict] | None = None):
    """Escolhe o melhor VLM disponível: Gemini > Anthropic > simulado (dev)."""
    if config.GEMINI_API_KEY:
        return GeminiEpiAnalyzer(few_shot=few_shot)
    if config.ANTHROPIC_API_KEY:
        try:
            import anthropic  # noqa: F401
            return VlmEpiAnalyzer(few_shot=few_shot)
        except ImportError:
            pass
    return SimuladoEpiAnalyzer()


def nome_analisador_ativo() -> str:
    if config.GEMINI_API_KEY:
        return f"prompt-epi (Gemini · {config.GEMINI_MODEL})"
    if config.ANTHROPIC_API_KEY:
        return f"prompt-epi (Claude · {config.VLM_MODEL})"
    return "simulado-epi (sem VLM configurado)"


# --------------------------------------------------------------------------- #
#  Etapa 1 — YOLO próprio em nuvem (yolo-service/), análise frame a frame
# --------------------------------------------------------------------------- #
# Mapeia classes do SEU modelo YOLO → detecção DataVision + polaridade.
# Cobre os nomes usuais de datasets abertos (Roboflow) e nomes em pt-BR.
# mapeamento classe do modelo → veredito, por detecção de objeto simples
YOLO_CLASS_MAP: dict[str, dict[str, list[str]]] = {
    "capacete": {
        "conforme": ["helmet", "hardhat", "hard-hat", "capacete", "com_capacete"],
        "infracao": ["no-helmet", "no_helmet", "no-hardhat", "head", "sem_capacete"],
    },
    # celular: presença do objeto é a infração; ausência não é conclusiva (escala)
    "celular": {"conforme": [], "infracao": ["cell phone", "cellphone", "phone", "celular"]},
}

# limiares do pré-filtro facial — sonolência e distração são decisões TEMPORAIS
# (avaliam a sequência de frames a 1 fps, não um instante só)
EAR_OLHO_FECHADO = 0.18       # abaixo disso, olho claramente fechado
EAR_OLHO_CAINDO = 0.24        # entre isto e "fechado": olho caindo/meio fechado (sonolência incipiente)
PERCLOS_INFRACAO = 0.40       # ≥40% do tempo com olhos fechados → fadiga
MAR_BOCEJO = 0.60             # boca muito aberta → bocejo
# microssono e mínimo de frames fechados vêm de config (tunáveis / aprendidos no retreino)
YAW_DISTRACAO = 30.0          # cabeça virada além disso (graus)
PITCH_DISTRACAO = 22.0        # olhar para baixo/cima além disso (graus, vs. baseline da câmera)
DISTRACAO_FRAMES = 3          # desvio sustentado por ≥3 s seguidos
DISTRACAO_FRAC = 0.5          # ou metade do clipe desviado


def _maior_sequencia(flags: list[bool]) -> int:
    """Maior corrida de True consecutivos (eventos sustentados no tempo)."""
    maior = atual = 0
    for f in flags:
        atual = atual + 1 if f else 0
        maior = max(maior, atual)
    return maior


# Parâmetros faciais default (source of truth). O recalibrador (learning) pode
# aprender novos valores dos dados do VLM e registrá-los como versão do modelo
# 'facial-epi'; ao promover, o pipeline passa esses params aqui.
def params_faciais_default() -> dict:
    return {
        "ear_fechado": EAR_OLHO_FECHADO, "ear_caindo": EAR_OLHO_CAINDO,
        "microssono_frames": config.MICROSSONO_FRAMES, "perclos": PERCLOS_INFRACAO,
        "min_fechados": config.SONOLENCIA_MIN_FECHADOS, "mar_bocejo": MAR_BOCEJO,
        "yaw": YAW_DISTRACAO, "pitch": PITCH_DISTRACAO,
        "distracao_frames": DISTRACAO_FRAMES, "distracao_frac": DISTRACAO_FRAC,
    }


class YoloEpiAnalyzer:
    """Pré-filtro CV próprio (yolo-service): YOLO de objeto + MediaPipe facial.

    Resolve o que dá para resolver com confiança:
      - capacete, celular → detecção de objeto (YOLO)
      - passageiro → contagem de pessoas (YOLO)
      - sonolência → EAR/PERCLOS e bocejo (MediaPipe)
    Óculos e cinto não têm sinal confiável no ângulo interno → escala ao VLM.
    """

    key = "yolo-epi"
    version = "v2"

    def __init__(self, base_url: str | None = None, params: dict | None = None):
        self.base_url = (base_url or config.YOLO_URL).rstrip("/")
        self.fp = {**params_faciais_default(), **(params or {})}   # params faciais (aprendíveis)

    def saudavel(self) -> bool:
        import httpx
        try:
            r = httpx.get(f"{self.base_url}/health", timeout=3)
            return r.status_code == 200 and r.json().get("epi_pronto") is True
        except Exception:            # noqa: BLE001
            return False

    def _inferir(self, frames: list[Path]) -> tuple[list[list[dict]], list[dict]]:
        import httpx
        arquivos = [("files", (f.name, f.read_bytes(), "image/jpeg")) for f in frames]
        r = httpx.post(f"{self.base_url}/inferir", files=arquivos, timeout=config.YOLO_TIMEOUT_SEG)
        r.raise_for_status()
        data = r.json()
        return data.get("resultados", []), data.get("facial", [])

    # ---- por método de detecção ----
    def _objeto(self, det: str, por_frame: list[list[dict]]) -> dict:
        mapa = YOLO_CLASS_MAP.get(det, {"conforme": [], "infracao": []})
        melhor = None
        for idx, dets in enumerate(por_frame, start=1):
            for d in dets:
                classe = str(d.get("classe", "")).lower()
                conf = float(d.get("confianca") or 0)
                v = "infracao" if classe in mapa["infracao"] else ("conforme" if classe in mapa["conforme"] else None)
                if v and (melhor is None or conf > melhor[1] or (v == "infracao" and melhor[0] == "conforme")):
                    melhor = (v, conf, idx)
        rotulo = DETECCOES_EPI[det]["rotulo"].lower()
        infr = {"capacete": "motorista sem capacete", "celular": "celular na mão do motorista"}.get(det, f"violação de {rotulo}")
        conf_txt = {"capacete": "capacete em uso", "celular": "sem celular à vista"}.get(det, f"{rotulo} em conformidade")
        if melhor and melhor[1] >= config.YOLO_CONF_MIN:
            v, conf, idx = melhor
            evid = f"YOLO detectou {infr if v == 'infracao' else conf_txt} (conf {conf:.2f})"
            return {"deteccao": det, "veredito": v, "confianca": round(conf, 2), "evidencia": evid, "frames": [idx]}
        return _incerto(det)

    def _passageiro(self, por_frame: list[list[dict]]) -> dict:
        max_pessoas, conf_ref, idx_ref = 0, 0.0, 0
        for idx, dets in enumerate(por_frame, start=1):
            pessoas = [float(d.get("confianca") or 0) for d in dets if str(d.get("classe", "")).lower() == "person"]
            if len(pessoas) > max_pessoas:
                max_pessoas, conf_ref, idx_ref = len(pessoas), min(pessoas), idx
        if max_pessoas >= 2 and conf_ref >= config.YOLO_CONF_MIN:
            return {"deteccao": "passageiro", "veredito": "infracao", "confianca": round(conf_ref, 2),
                    "evidencia": f"YOLO detectou {max_pessoas} pessoas na cabine (passageiro presente)", "frames": [idx_ref]}
        if max_pessoas == 1:
            return {"deteccao": "passageiro", "veredito": "conforme", "confianca": 0.85,
                    "evidencia": "YOLO detectou apenas o motorista na cabine", "frames": [idx_ref or 1]}
        return _incerto("passageiro")

    def _sonolencia(self, facial: list[dict]) -> dict:
        """Decisão temporal: microssono (olho fechado sustentado) + PERCLOS + bocejo,
        sobre a SEQUÊNCIA de frames (1 fps, em ordem cronológica)."""
        com_rosto = [f for f in facial if f.get("rosto")]
        if not com_rosto:
            return _incerto("sonolencia")
        ears = [(f.get("ear") or 1) for f in com_rosto]
        fechados = [e < self.fp["ear_fechado"] for e in ears]  # em ordem cronológica
        n_fechados = sum(fechados)
        max_consec = _maior_sequencia(fechados)               # microssono = fechado por N s seguidos
        perclos = n_fechados / len(fechados)
        bocejos = sum(1 for f in com_rosto if (f.get("mar") or 0) > self.fp["mar_bocejo"])
        # infração só com fechamento SUSTENTADO (N frames seguidos) ou PERCLOS alto —
        # uma piscada pesada (1 frame isolado) não confirma sonolência.
        if max_consec >= self.fp["microssono_frames"]:
            return {"deteccao": "sonolencia", "veredito": "infracao", "confianca": round(min(0.99, 0.75 + 0.05 * max_consec), 2),
                    "evidencia": f"MediaPipe: olhos fechados por ~{max_consec} s seguidos — microssono (não é piscada)", "frames": []}
        if perclos >= self.fp["perclos"]:
            return {"deteccao": "sonolencia", "veredito": "infracao", "confianca": round(min(0.95, 0.6 + perclos), 2),
                    "evidencia": f"MediaPipe: olhos fechados {perclos*100:.0f}% do tempo (PERCLOS)", "frames": []}
        # Escalar ao VLM só em casos LIMÍTROFES (perto de confirmar). Piscadas isoladas e
        # pequenas quedas de EAR NÃO escalam — senão o pré-filtro grátis mandaria tudo ao VLM.
        quase_microssono = max_consec >= max(2, self.fp["microssono_frames"] - 1)  # ~microssono
        perclos_limitrofe = perclos >= self.fp["perclos"] * 0.6                     # perto do PERCLOS de infração
        if quase_microssono or perclos_limitrofe or bocejos >= 2:
            return {"deteccao": "sonolencia", "veredito": "nao_visivel", "confianca": 0.0,
                    "evidencia": f"MediaPipe: sinal limítrofe — até {max_consec}s de olho fechado seguidos, "
                                 f"PERCLOS {perclos*100:.0f}%, {bocejos} bocejo(s) — VLM confirma", "frames": []}
        return {"deteccao": "sonolencia", "veredito": "conforme", "confianca": 0.82,
                "evidencia": f"MediaPipe: sem fechamento sustentado (máx {max_consec}s seguido; "
                             f"piscada não conta) · PERCLOS {perclos*100:.0f}%", "frames": []}

    def _distracao(self, facial: list[dict]) -> dict:
        """Decisão temporal por head pose: cabeça virada (yaw) ou olhando para baixo/cima
        (pitch vs. baseline da câmera), de forma sustentada na sequência de frames."""
        com_pose = [f for f in facial if f.get("rosto") and f.get("yaw") is not None]
        if not com_pose:
            return _incerto("distracao")             # sem rosto/pose → VLM decide
        # baseline = olhar "normal" do motorista (mediana) — absorve o ângulo de montagem da câmera;
        # distração é o DESVIO sustentado desse baseline, não um yaw absoluto.
        yaws = sorted(f["yaw"] for f in com_pose)
        pitches = sorted(f["pitch"] for f in com_pose if f.get("pitch") is not None)
        base_yaw = yaws[len(yaws) // 2]
        base_pitch = pitches[len(pitches) // 2] if pitches else 0.0
        desvio = [abs(f["yaw"] - base_yaw) > self.fp["yaw"] or abs((f.get("pitch") or base_pitch) - base_pitch) > self.fp["pitch"]
                  for f in com_pose]
        max_consec = _maior_sequencia(desvio)
        frac = sum(desvio) / len(desvio)
        if max_consec >= self.fp["distracao_frames"] or frac >= self.fp["distracao_frac"]:
            pico = max(abs(f["yaw"] - base_yaw) for f in com_pose)
            return {"deteccao": "distracao", "veredito": "infracao", "confianca": round(min(0.95, 0.6 + frac * 0.4), 2),
                    "evidencia": f"MediaPipe: olhar desviado da via em {frac*100:.0f}% do clipe "
                                 f"(até {max_consec} s seguidos, desvio ~{pico:.0f}°)", "frames": []}
        return {"deteccao": "distracao", "veredito": "conforme", "confianca": 0.8,
                "evidencia": "MediaPipe: motorista olhando para a via ao longo do clipe", "frames": []}

    def analisar(self, frames: list[Path], detections: list[str]) -> ResultadoAnalise:
        por_frame, facial = self._inferir(frames)
        itens: list[dict] = []
        for det in detections:
            metodo = DETECCOES_EPI.get(det, {}).get("metodo", "vlm")
            if det == "passageiro":
                itens.append(self._passageiro(por_frame))
            elif det == "sonolencia":
                itens.append(self._sonolencia(facial))
            elif det == "distracao":
                itens.append(self._distracao(facial))
            elif metodo == "yolo" and det in YOLO_CLASS_MAP:
                itens.append(self._objeto(det, por_frame))
            else:
                itens.append(_incerto(det))          # óculos, cinto → VLM
        return ResultadoAnalise(itens=itens, model_key=self.key, model_version=self.version)


def _incerto(det: str) -> dict:
    return {"deteccao": det, "veredito": "nao_visivel", "confianca": 0.0,
            "evidencia": "sem sinal confiável no pré-filtro — escalar ao VLM", "frames": []}


_SEVERIDADE = {"infracao": 2, "nao_visivel": 1, "conforme": 0}


def _analisar_grades(vlm, grades: list[Path], detections: list[str]) -> ResultadoAnalise:
    """VLM analisa cada grade (1 fps) e agrega por detecção o resultado mais severo —
    assim um evento curto (olho fechado por 1–2 s) numa grade não se perde."""
    por_det: dict[str, dict] = {}
    t_in = t_out = 0
    custo = 0.0
    for g in grades:
        r = vlm.analisar(g, detections)
        t_in += r.tokens_in
        t_out += r.tokens_out
        custo += r.custo_brl
        for item in r.itens:
            atual = por_det.get(item["deteccao"])
            mais_severo = atual is None or _SEVERIDADE[item["veredito"]] > _SEVERIDADE[atual["veredito"]] or (
                item["veredito"] == atual["veredito"] and item["confianca"] > atual["confianca"])
            if mais_severo:
                por_det[item["deteccao"]] = item
    return ResultadoAnalise(
        itens=[por_det[d] for d in detections if d in por_det],
        model_key=vlm.key, model_version=vlm.version,
        tokens_in=t_in, tokens_out=t_out, custo_brl=round(custo, 5),
    )


def analisar_em_cadeia(frames: list[Path], grades: list[Path], detections: list[str],
                       few_shot: list[dict] | None = None,
                       params_faciais: dict | None = None,
                       vlm_audita_yolo: bool = True,
                       faixas: dict | None = None) -> tuple[ResultadoAnalise, list[dict]]:
    """Cadeia de análise:
      - Fase 1 · pré-filtro CV próprio (YOLO objeto + MediaPipe facial) — sinal rápido/grátis
      - Fase 2 · VLM. Por padrão só nas detecções que o pré-filtro NÃO resolveu
        (escalados) — o que o YOLO decide com confiança "morre no YOLO", sem custo.
        Com `vlm_audita_yolo=True` (botão do portal), o VLM revê TUDO (audita o grátis
        e gera dados de destilação) ao custo de rodar sempre.

    Quando o VLM roda, ele é a autoridade; o pré-filtro preenche o que o VLM marcar
    como não-visível; em sonolência o MediaPipe (PERCLOS) é conservador e prevalece.
    """
    import time

    fases: list[dict] = []
    pre: dict[str, dict] = {}
    tokens_in = tokens_out = 0
    custo_total = 0.0
    model_keys: list[str] = []

    # ---- Fase 1: pré-filtro CV (YOLO + MediaPipe) ----
    yolo = YoloEpiAnalyzer(params=params_faciais)
    if yolo.saudavel():
        t0 = time.monotonic()
        try:
            r1 = yolo.analisar(frames, detections)
            ms = int((time.monotonic() - t0) * 1000)
            model_keys.append(r1.model_key)
            for item in r1.itens:
                metodo = DETECCOES_EPI.get(item["deteccao"], {}).get("metodo", "yolo")
                pre[item["deteccao"]] = {**item, "estagio": "facial" if metodo == "facial" else "yolo"}
            resolvidos = [i["deteccao"] for i in r1.itens if i["veredito"] in ("infracao", "conforme")]
            fases.append({
                "fase": "yolo", "modelo": f"{r1.model_key} {r1.model_version}",
                "status": "resolveu" if resolvidos else "sem_decisao",
                "detalhe": (f"pré-filtro resolveu {', '.join(resolvidos)}" if resolvidos
                            else "nada conclusivo no pré-filtro"),
                "latencia_ms": ms, "custo_brl": r1.custo_brl,
                "resolvidos": resolvidos, "escalados": [d for d in detections if d not in resolvidos],
                "itens": r1.itens,
            })
            custo_total += r1.custo_brl
        except Exception as exc:      # noqa: BLE001
            fases.append({"fase": "yolo", "modelo": "yolo-epi", "status": "erro",
                          "detalhe": str(exc)[:120], "latencia_ms": int((time.monotonic() - t0) * 1000),
                          "custo_brl": 0.0, "resolvidos": [], "escalados": list(detections), "itens": []})
    else:
        fases.append({"fase": "yolo", "modelo": "yolo-epi", "status": "indisponivel",
                      "detalhe": "pré-filtro não configurado — o VLM faz toda a análise",
                      "latencia_ms": 0, "custo_brl": 0.0,
                      "resolvidos": [], "escalados": list(detections), "itens": []})

    # ---- Fase 2: VLM. Só nos escalados (o YOLO mata o que resolve), a menos que o
    #      botão "VLM audita YOLO" esteja ligado — aí revê tudo. ----
    # "Resolvido" = decidiu E com confiança dentro da faixa da política; decisão fraca
    # (abaixo da faixa) escala ao VLM — senão o caso morreria em 'incerto' sem o VLM ver.
    def _dentro_da_faixa(d: str, p: dict) -> bool:
        fx = (faixas or {}).get(d, {})
        minimo = float(fx.get("confirma", 0.85)) if p["veredito"] == "infracao" \
            else float(fx.get("rejeita", 0.85))
        return float(p.get("confianca") or 0) >= minimo

    resolvidos_pre = {d for d, p in pre.items()
                      if p.get("veredito") in ("infracao", "conforme") and _dentro_da_faixa(d, p)}
    escalados = [d for d in detections if d not in resolvidos_pre]
    alvo_vlm = list(detections) if vlm_audita_yolo else escalados
    vlm_itens: dict[str, dict] = {}
    if alvo_vlm:
        vlm = analyzer_disponivel(few_shot=few_shot)
        t0 = time.monotonic()
        r2 = _analisar_grades(vlm, grades, alvo_vlm)
        ms = int((time.monotonic() - t0) * 1000)
        model_keys.append(r2.model_key)
        tokens_in, tokens_out = r2.tokens_in, r2.tokens_out
        custo_total += r2.custo_brl
        etapa = "simulado" if "simulado" in r2.model_key else "vlm"
        vlm_itens = {i["deteccao"]: {**i, "estagio": etapa} for i in r2.itens}
        fases.append({
            "fase": "vlm", "modelo": f"{r2.model_key} {r2.model_version}",
            "status": "auditoria_completa" if vlm_audita_yolo else "so_escalados",
            "detalhe": (f"auditou o YOLO — análise completa: {', '.join(alvo_vlm)}" if vlm_audita_yolo
                        else f"só o que o YOLO não resolveu: {', '.join(alvo_vlm)}"),
            "latencia_ms": ms, "custo_brl": r2.custo_brl,
            "tokens_in": r2.tokens_in, "tokens_out": r2.tokens_out, "itens": r2.itens,
        })
    else:
        fases.append({
            "fase": "vlm", "modelo": "—", "status": "nao_acionado",
            "detalhe": "YOLO resolveu tudo e 'VLM audita YOLO' está desligado — sem custo de VLM",
            "latencia_ms": 0, "custo_brl": 0.0, "tokens_in": 0, "tokens_out": 0, "itens": [],
        })

    # ---- Consolidação: VLM autoritativo; pré-filtro preenche/eleva ----
    consolidado: dict[str, dict] = {}
    for det in detections:
        v = vlm_itens.get(det)
        p = pre.get(det)
        escolha = v or p or _incerto(det)
        # o VLM viu, mas não conseguiu → usa o sinal do pré-filtro, se houver
        if v and v["veredito"] == "nao_visivel" and p and p["veredito"] in ("infracao", "conforme"):
            escolha = p
        # sonolência: MediaPipe é conservador — se acusa, prevalece (segurança)
        if det == "sonolencia" and p and p["veredito"] == "infracao" and escolha["veredito"] != "infracao":
            escolha = {**p, "evidencia": p["evidencia"] + " · confirmado pelo pré-filtro facial (prevalece por segurança)"}
        # concordância pré-filtro × VLM eleva a confiança
        if v and p and v["veredito"] == p["veredito"] and v["veredito"] in ("infracao", "conforme"):
            escolha = {**escolha, "confianca": round(min(0.99, max(v["confianca"], p["confianca"]) + 0.03), 2),
                       "estagio": "yolo+vlm" if p["estagio"] == "yolo" else "facial+vlm"}
        consolidado[det] = escolha

    resultado = ResultadoAnalise(
        itens=[consolidado[d] for d in detections if d in consolidado],
        model_key=" + ".join(dict.fromkeys(model_keys)) if model_keys else "indefinido",
        model_version="cadeia",
        tokens_in=tokens_in, tokens_out=tokens_out, custo_brl=custo_total,
        latencia_ms=sum(f["latencia_ms"] for f in fases),
    )
    return resultado, fases
