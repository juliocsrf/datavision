"""DataVision · yolo-service — detector próprio em nuvem (multi-modelo).

Serviço de inferência independente do backend. Roda um ou mais modelos YOLO e
devolve, por frame, todas as detecções. O backend agrega por detecção de negócio
(celular, passageiro, capacete…) e escala ao VLM o que o YOLO não resolver.

Modelos (DV_YOLO_WEIGHTS, separados por vírgula):
  - yolo11n.pt         → COCO: `person` (passageiro) e `cell phone` (celular)
  - modelos/epi.pt     → capacete (Hardhat / NO-Hardhat)

O que o YOLO faz bem aqui: OBJETOS (celular, pessoa, capacete). Sonolência é estado
temporal do rosto (olhos fechados/PERCLOS) — não é detecção de objeto; fica com o
pré-filtro facial (MediaPipe, Fase 3) ou com o VLM.

Rodar:  DV_YOLO_WEIGHTS="yolo11n.pt,modelos/epi.pt" uvicorn app:app --port 8400
"""
from __future__ import annotations

import io
import logging
import math
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile
from PIL import Image

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("datavision.yolo")

WEIGHTS = os.getenv("DV_YOLO_WEIGHTS", "yolo11n.pt,modelos/epi.pt")
CONF_MIN = float(os.getenv("DV_YOLO_CONF", "0.25"))
FACIAL_ON = os.getenv("DV_FACIAL", "true").lower() == "true"

# --- MediaPipe facial: EAR (olhos), MAR (bocejo) e head pose (yaw/pitch) ---
_EYE_L = [33, 160, 158, 133, 153, 144]
_EYE_R = [362, 385, 387, 263, 373, 380]
# solvePnP: pontos 3D canônicos de um rosto (mm) e landmarks MediaPipe correspondentes
_POSE_3D = None
_POSE_LM = [1, 152, 33, 263, 61, 291]   # nariz, queixo, olho-E, olho-D, boca-E, boca-D


def _dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _ear(lm, e) -> float:
    return (_dist(lm[e[1]], lm[e[5]]) + _dist(lm[e[2]], lm[e[4]])) / (2 * _dist(lm[e[0]], lm[e[3]]) + 1e-9)


def _head_pose(lm, w: int, h: int):
    """yaw (virar a cabeça) e pitch (cima/baixo) em graus, via solvePnP."""
    global _POSE_3D
    import numpy as np
    import cv2
    if _POSE_3D is None:
        _POSE_3D = np.array([(0, 0, 0), (0, -63.6, -12.5), (-43.3, 32.7, -26),
                             (43.3, 32.7, -26), (-28.9, -28.9, -24.1), (28.9, -28.9, -24.1)], dtype="double")
    pts = np.array([(lm[i].x * w, lm[i].y * h) for i in _POSE_LM], dtype="double")
    cam = np.array([[w, 0, w / 2], [0, w, h / 2], [0, 0, 1]], dtype="double")
    ok, rv, tv = cv2.solvePnP(_POSE_3D, pts, cam, np.zeros((4, 1)), flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return None, None
    rmat, _ = cv2.Rodrigues(rv)
    yaw, pitch = cv2.decomposeProjectionMatrix(np.hstack((rmat, tv)))[6].flatten()[:2][::-1]
    pitch = pitch - 180 if pitch > 90 else (pitch + 180 if pitch < -90 else pitch)
    return round(float(yaw), 1), round(float(pitch), 1)


def _clahe(img):
    """Equalização adaptativa de contraste (CLAHE) no canal L — clareia IR/noite
    sem estourar as luzes. Chave para o rosto aparecer no infravermelho."""
    import numpy as np
    import cv2
    lab = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(l)
    from PIL import Image as _Img
    return _Img.fromarray(cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2RGB))


def _candidatos_rosto(img, person_boxes: list[list[float]]):
    """Regiões onde procurar o rosto, em ordem de facilidade: recortes de pessoa
    (YOLO) ampliados + CLAHE — resolve rosto pequeno/distante e o layout dual-câmera —
    depois o frame inteiro clareado, e por fim o cru."""
    cands = []
    caixas = sorted(person_boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)[:2]
    for x1, y1, x2, y2 in caixas:
        crop = img.crop((max(0, int(x1) - 10), max(0, int(y1) - 10), int(x2) + 10, int(y2) + 10))
        if crop.width < 16 or crop.height < 16:
            continue
        if crop.width < 320:                          # amplia rosto pequeno
            f = 320 / crop.width
            crop = crop.resize((int(crop.width * f), int(crop.height * f)))
        cands.append(_clahe(crop))
    cands.append(_clahe(img))
    cands.append(img)
    return cands


def _analisar_rosto(img, person_boxes: list[list[float]] | None = None) -> dict:
    """Sinais do rosto por frame: EAR (olhos), MAR (bocejo), yaw/pitch (pose).
    Robusto a IR/noite e rosto pequeno: tenta recortes de pessoa ampliados + CLAHE."""
    import numpy as np
    fm = estado.get("facemesh")
    if fm is None:
        return {"rosto": False}
    for cand in _candidatos_rosto(img, person_boxes or []):
        res = fm.process(np.asarray(cand))
        if not res.multi_face_landmarks:
            continue
        lm = res.multi_face_landmarks[0].landmark
        w, h = cand.size
        ear = (_ear(lm, _EYE_L) + _ear(lm, _EYE_R)) / 2
        mar = _dist(lm[13], lm[14]) / (_dist(lm[78], lm[308]) + 1e-9)
        yaw, pitch = _head_pose(lm, w, h)
        return {"rosto": True, "ear": round(ear, 3), "mar": round(mar, 3), "yaw": yaw, "pitch": pitch}
    return {"rosto": False}

# classes que o backend sabe usar (qualquer interseção habilita o detector)
CLASSES_UTEIS = {
    "person", "cell phone",                                   # COCO: passageiro, celular
    "hardhat", "no-hardhat", "helmet", "head", "no-helmet",   # capacete
    "seatbelt", "no-seatbelt", "glasses", "goggles",          # cinto/óculos (se houver modelo)
}

estado: dict = {"models": [], "classes": set(), "pronto": False, "erro": None}


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from ultralytics import YOLO
        modelos, classes = [], set()
        for peso in [w.strip() for w in WEIGHTS.split(",") if w.strip()]:
            m = YOLO(peso)
            nomes = [str(v).lower() for v in m.names.values()]
            modelos.append((peso, m, nomes))
            classes.update(nomes)
            log.info("modelo carregado: %s (%d classes)", peso, len(nomes))
        estado.update(models=modelos, classes=classes,
                      pronto=bool(CLASSES_UTEIS & classes))
        log.info("detector pronto=%s · classes úteis: %s",
                 estado["pronto"], sorted(CLASSES_UTEIS & classes))
        if FACIAL_ON:
            import mediapipe as mp
            estado["facemesh"] = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True, max_num_faces=1, refine_landmarks=True)
            log.info("MediaPipe facial ativo (sonolência: EAR/PERCLOS, bocejo)")
    except Exception as exc:                          # noqa: BLE001
        estado["erro"] = str(exc)
        log.error("falha ao carregar modelos (%s): %s", WEIGHTS, exc)
    yield


app = FastAPI(title="DataVision · yolo-service", version="0.2.0", lifespan=lifespan)


@app.get("/health")
def health():
    return {
        "ok": bool(estado["models"]),
        "pesos": WEIGHTS,
        "classes": sorted(estado["classes"]),
        "epi_pronto": estado["pronto"],   # nome mantido por compatibilidade com o backend
        "facial": estado.get("facemesh") is not None,
        "detecta": sorted(CLASSES_UTEIS & estado["classes"]),
        "erro": estado["erro"],
    }


@app.post("/inferir")
async def inferir(files: list[UploadFile]):
    """Recebe N frames; devolve, por frame:
      - resultados: detecções de objeto [{classe, confianca, bbox}] (COCO + EPI)
      - facial: sinais do rosto {rosto, ear, mar, pitch} (MediaPipe, p/ sonolência)
    """
    if not estado["models"]:
        return {"resultados": [], "facial": [], "erro": estado["erro"] or "sem modelo carregado"}
    resultados: list[list[dict]] = []
    facial: list[dict] = []
    for f in files:
        img = Image.open(io.BytesIO(await f.read())).convert("RGB")
        dets: list[dict] = []
        for _peso, m, _nomes in estado["models"]:
            pred = m.predict(img, conf=CONF_MIN, verbose=False)[0]
            nomes = pred.names
            for box in pred.boxes:
                dets.append({
                    "classe": str(nomes[int(box.cls)]).lower(),
                    "confianca": round(float(box.conf), 4),
                    "bbox": [round(float(v), 1) for v in box.xyxy[0].tolist()],
                })
        resultados.append(dets)
        # o facial usa as caixas de PESSOA do YOLO para recortar/ampliar o rosto (robustez IR/noite)
        pessoas = [d["bbox"] for d in dets if d["classe"] == "person"]
        facial.append(_analisar_rosto(img, pessoas) if FACIAL_ON else {"rosto": False})
    return {"resultados": resultados, "facial": facial}
