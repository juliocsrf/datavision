"""Aprendizado contínuo (ciclo revisão → rótulo → retreino).

Cada decisão de revisão humana vira um rótulo persistido no dataset do tenant.
A cada X rótulos novos (DV_RETREINO_APOS), o sistema gera automaticamente uma
nova versão do modelo:

- prompt-epi (VLM): nova versão em SHADOW com os erros corrigidos embutidos
  como exemplos calibradores no prompt — totalmente automático.
- yolo-epi (CV): os frames + rótulos ficam acumulados em data/dataset/ como
  manifesto de treino; o fine-tune do YOLO roda fora (ultralytics) e o novo
  .pt entra pelo yolo-service. O manifesto diz quando há massa nova suficiente.

Promoção continua manual (guard-rail do catálogo) — retreinar nunca troca o
modelo de produção sozinho.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Caso, ModelVersion, Review
from .policy import DETECCOES_EPI

log = logging.getLogger("datavision.learning")

DATASET_DIR = config.DATA_DIR / "dataset"


def exportar_rotulo(db: Session, caso: Caso, review: Review) -> None:
    """Persiste a decisão humana como exemplo de treino (JSONL por tenant)."""
    destino = DATASET_DIR / f"tenant_{caso.tenant_id}" / "rotulos.jsonl"
    destino.parent.mkdir(parents=True, exist_ok=True)
    frames_dir = config.GRID_DIR / f"caso_{caso.id}_frames"
    frames = sorted(str(p) for p in frames_dir.glob("*.jpg")) if frames_dir.exists() else []
    linha = {
        "caso_id": caso.id,
        "imei": caso.imei,
        "camera": caso.camera_model,
        "frames": frames,
        "grade": caso.grid_path,
        "decisao_caso": review.decision,
        "veredito_automatico": review.verdict_auto,
        "modelo_automatico": f"{caso.model_key} {caso.model_version}",
        "itens": [
            {"deteccao": i["deteccao"], "veredito": i["veredito"],
             "evidencia": i.get("evidencia", ""), "etapa": i.get("estagio", "")}
            for i in (caso.results or [])
        ],
        "autor": review.author,
        "em": datetime.utcnow().isoformat(),
    }
    with open(destino, "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def _rotulos_do_tenant(tenant_id: int) -> list[dict]:
    arq = DATASET_DIR / f"tenant_{tenant_id}" / "rotulos.jsonl"
    if not arq.exists():
        return []
    return [json.loads(l) for l in arq.read_text(encoding="utf-8").splitlines() if l.strip()]


def status_aprendizado(db: Session, tenant_id: int) -> dict:
    rotulos = _rotulos_do_tenant(tenant_id)
    ultimo = db.scalar(select(ModelVersion)
                       .where(ModelVersion.key == "prompt-epi",
                              ModelVersion.tenant_id == tenant_id)
                       .order_by(ModelVersion.created_at.desc()))
    treinados = int((ultimo.metrics or {}).get("rotulos_usados", 0)) if ultimo else 0
    novos = max(len(rotulos) - treinados, 0)
    return {
        "rotulos_total": len(rotulos),
        "rotulos_desde_ultimo_treino": novos,
        "limiar_retreino": config.RETREINO_APOS,
        "retreino_automatico": novos >= config.RETREINO_APOS,
        "frames_no_dataset": sum(len(r.get("frames", [])) for r in rotulos),
    }


def _selecionar_exemplos(rotulos: list[dict], maximo: int) -> list[dict]:
    """Prioriza os casos em que o modelo automático ERROU — são os que ensinam."""
    def foi_erro(r: dict) -> bool:
        return any(i.get("etapa") == "revisao_humana" for i in r["itens"])
    erros = [r for r in rotulos if foi_erro(r)]
    acertos = [r for r in rotulos if not foi_erro(r)]
    return (erros + acertos)[:maximo]


def retreinar_prompt_epi(db: Session, tenant_id: int, autor: str = "sistema") -> dict:
    """Gera nova versão do prompt-epi em shadow com exemplos calibradores."""
    rotulos = _rotulos_do_tenant(tenant_id)
    if not rotulos:
        return {"ok": False, "motivo": "nenhum rótulo no dataset ainda"}

    exemplos = []
    for r in _selecionar_exemplos(rotulos, config.RETREINO_EXEMPLOS):
        for item in r["itens"]:
            if item.get("etapa") == "revisao_humana" and item.get("evidencia"):
                exemplos.append({
                    "deteccao": item["deteccao"],
                    "veredito_correto": item["veredito"],
                    "descricao": item["evidencia"].replace(" — corrigido por revisão humana", ""),
                })
    exemplos = exemplos[: config.RETREINO_EXEMPLOS]

    atual = db.scalar(select(ModelVersion).where(
        ModelVersion.key == "prompt-epi", ModelVersion.tenant_id == tenant_id)
        .order_by(ModelVersion.created_at.desc()))
    try:
        n = int((atual.version if atual else "v1").lstrip("v")) + 1
    except ValueError:
        n = 2
    nova = ModelVersion(
        tenant_id=tenant_id,
        key="prompt-epi", version=f"v{n}", kind="vlm_prompt", stage="vlm", status="shadow",
        detection_scope=list(DETECCOES_EPI.keys()),
        notes=f"Gerada pelo ciclo de aprendizado contínuo a partir de {len(rotulos)} rótulo(s) de revisão "
              f"humana ({len(exemplos)} exemplo(s) calibrador(es) de erros corrigidos embutidos no prompt). "
              f"Em shadow — promover pelo catálogo após validação.",
        metrics={"rotulos_usados": len(rotulos), "exemplos_calibradores": len(exemplos),
                 "execucoes": 0, "few_shot": exemplos},
    )
    db.add(nova)
    db.commit()
    log.info("retreino: prompt-epi %s criada em shadow (%d rótulos, %d exemplos)",
             nova.version, len(rotulos), len(exemplos))
    return {"ok": True, "modelo": "prompt-epi", "versao": nova.version,
            "status": "shadow", "rotulos_usados": len(rotulos), "exemplos": len(exemplos)}


def registrar_treino_vlm(db: Session, caso: Caso) -> dict:
    """Weak supervision: guarda o veredito do VLM de TODO caso analisado como sinal
    de treino (frames + rótulo por detecção), independente do pré-filtro YOLO. Garante
    que toda análise gere dado de treino — a destilação (abaixo) refina quando há YOLO."""
    if not caso.results:
        return {"registrado": 0}
    frames_dir = config.GRID_DIR / f"caso_{caso.id}_frames"
    frames = sorted(str(p) for p in frames_dir.glob("*.jpg")) if frames_dir.exists() else []
    destino = DATASET_DIR / f"tenant_{caso.tenant_id}" / "treino_vlm.jsonl"
    destino.parent.mkdir(parents=True, exist_ok=True)
    linha = {
        "caso_id": caso.id, "imei": caso.imei, "camera": caso.camera_model,
        "frames": frames, "grade": caso.grid_path,
        "modelo": f"{caso.model_key} {caso.model_version}",
        "itens": [{"deteccao": i.get("deteccao"), "veredito": i.get("veredito"),
                   "confianca": i.get("confianca"), "evidencia": i.get("evidencia", "")}
                  for i in caso.results],
        "em": datetime.utcnow().isoformat(),
    }
    with open(destino, "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    return {"registrado": len(linha["itens"])}


def registrar_distilacao(db: Session, caso: Caso) -> dict:
    """Destilação: o VLM (professor) corrige o pré-filtro YOLO+MediaPipe (aluno grátis).

    Toda vez que o VLM faz a análise completa, comparamos com o pré-filtro:
      - concordância → sobe a confiança de deixar o modelo grátis decidir sozinho;
      - divergência ou 'não-visível' do pré-filtro → vira exemplo de treino rotulado
        pelo VLM (frames + veredito do VLM), acumulado para o retreino do modelo grátis.
    Sem humano no meio — é o professor caro ensinando o aluno grátis a ficar melhor.
    """
    fases = caso.fases or []
    yolo_f = next((f for f in fases if f["fase"] == "yolo"), None)
    vlm_f = next((f for f in fases if f["fase"] == "vlm"), None)
    if not vlm_f:
        return {"registrado": 0}                       # sem VLM não há professor

    pre = {i["deteccao"]: i for i in (yolo_f or {}).get("itens", [])}
    vlm = {i["deteccao"]: i for i in vlm_f.get("itens", [])}
    frames_dir = config.GRID_DIR / f"caso_{caso.id}_frames"
    frames = sorted(str(p) for p in frames_dir.glob("*.jpg")) if frames_dir.exists() else []
    n_grade = min(len(frames), config.GRID_MAX_FRAMES) or len(frames)  # layout da grade de capa

    destino = DATASET_DIR / f"tenant_{caso.tenant_id}" / "distilacao.jsonl"
    destino.parent.mkdir(parents=True, exist_ok=True)

    novos = correcoes = cobertura = concordou = 0
    metricas = _metricas_yolo(db, caso.tenant_id)
    conc_det = metricas.setdefault("concordancia", {})
    exemplos_det = metricas.setdefault("exemplos_treino", {})   # exemplos COM caixa, por detecção
    with open(destino, "a", encoding="utf-8") as f:
        for det, v in vlm.items():
            if v.get("veredito") == "nao_visivel":
                continue                                # o VLM também não viu → nada a ensinar
            if float(v.get("confianca") or 0) < 0.6:
                continue                                # rótulo fraco não treina bem
            metodo = DETECCOES_EPI.get(det, {}).get("metodo", "vlm")
            p = pre.get(det)
            pre_decidiu = bool(p and p.get("veredito") in ("infracao", "conforme"))

            # Concordância só faz sentido onde o pré-filtro TENTA (yolo/facial) e decidiu.
            if metodo in ("yolo", "facial") and pre_decidiu:
                c = conc_det.setdefault(det, {"concorda": 0, "diverge": 0})
                if p["veredito"] == v["veredito"]:
                    c["concorda"] += 1
                    concordou += 1
                    continue                            # aluno acertou → nada a corrigir
                c["diverge"] += 1
                tipo = "correcao"
                correcoes += 1
            else:
                # pré-filtro NÃO resolveu (nao_visivel) ou não tem modelo (cinto/óculos = vlm):
                # é exatamente o que o VLM ensina o modelo grátis a passar a fazer.
                tipo = "cobertura_nova"
                cobertura += 1

            box = v.get("box_2d")
            f.write(json.dumps({
                "caso_id": caso.id, "deteccao": det, "metodo": metodo, "tipo": tipo,
                "label_vlm": v["veredito"], "confianca_vlm": v.get("confianca"),
                "box_2d": box, "n_grade": n_grade, "frames": frames, "grade": caso.grid_path,
                "pre_filtro": (p or {}).get("veredito", "ausente"),
                "evidencia_vlm": v.get("evidencia", ""), "em": datetime.utcnow().isoformat(),
            }, ensure_ascii=False) + "\n")
            novos += 1
            if box and metodo != "facial":              # exemplo COM caixa → treina detector YOLO
                exemplos_det[det] = int(exemplos_det.get(det, 0)) + 1

    metricas["distilacao_exemplos"] = int(metricas.get("distilacao_exemplos", 0)) + novos
    _salvar_metricas_yolo(db, caso.tenant_id, metricas)
    return {"registrado": novos, "correcoes": correcoes, "cobertura": cobertura,
            "concordou": concordou, "divergiu": correcoes + cobertura}


def _yolo_model(db: Session, tenant_id: int) -> ModelVersion | None:
    """Linha de métricas do pré-filtro POR TENANT (get-or-create) — a concordância
    YOLO↔VLM de uma empresa não vaza para as outras. O template global permanece
    como catálogo (tenant_id NULL)."""
    m = db.scalar(select(ModelVersion).where(
        ModelVersion.key == "yolo-epi", ModelVersion.tenant_id == tenant_id)
        .order_by(ModelVersion.created_at.desc()))
    if m is not None:
        return m
    base = db.scalar(select(ModelVersion).where(
        ModelVersion.key == "yolo-epi", ModelVersion.tenant_id.is_(None)))
    if base is None:
        return None
    m = ModelVersion(tenant_id=tenant_id, key="yolo-epi", version=base.version,
                     kind=base.kind, stage=base.stage, status=base.status,
                     detection_scope=base.detection_scope,
                     notes="Métricas de destilação desta empresa (derivada do template global).",
                     metrics={"execucoes": 0})
    db.add(m)
    db.flush()
    return m


def _metricas_yolo(db: Session, tenant_id: int) -> dict:
    m = _yolo_model(db, tenant_id)
    return dict(m.metrics or {}) if m else {}


def _salvar_metricas_yolo(db: Session, tenant_id: int, metricas: dict) -> None:
    """Só marca a mudança — o commit é de quem chamou (não corta a transação da
    análise no meio, senão o veredito é gravado sem as automações enfileiradas)."""
    m = _yolo_model(db, tenant_id)
    if m:
        m.metrics = metricas


def status_distilacao(db: Session, tenant_id: int) -> dict:
    """Quanto o modelo grátis já concorda com o VLM (quanto mais, menos VLM é preciso)."""
    met = _metricas_yolo(db, tenant_id)
    conc = met.get("concordancia", {})
    por_det, tot_c, tot_d = {}, 0, 0
    for det, c in conc.items():
        a, d = int(c.get("concorda", 0)), int(c.get("diverge", 0))
        tot_c += a
        tot_d += d
        if a + d:
            por_det[det] = {"concordancia": round(a / (a + d), 3), "amostras": a + d}
    total = tot_c + tot_d
    ex = met.get("exemplos_treino", {})               # exemplos COM caixa, por detecção
    candidatos = [d for d in ex if DETECCOES_EPI.get(d, {}).get("metodo") == "vlm"]
    return {
        "concordancia_geral": round(tot_c / total, 3) if total else None,
        "por_deteccao": por_det,
        "exemplos_para_retreino": int(met.get("distilacao_exemplos", 0)),
        "exemplos_com_caixa": {d: int(n) for d, n in ex.items()},
        "total_com_caixa": int(sum(ex.values())),
        "detectores_candidatos": candidatos,          # metodo=vlm que já acumula caixas p/ virar YOLO grátis
        "amostras_comparadas": total,
    }


_PRESENCA = {"capacete": "conforme", "oculos": "conforme", "cinto": "conforme",
             "celular": "infracao", "passageiro": "infracao",
             "fumar": "infracao", "fone": "infracao", "comer_beber": "infracao"}  # veredito = objeto PRESENTE (caixa útil)
_YOLO_CLASSES = ["capacete", "oculos", "cinto", "celular", "passageiro",
                 "fumar", "fone", "comer_beber"]


def _grid_cols(n: int) -> int:
    return 1 if n == 1 else (2 if n <= 4 else (3 if n <= 9 else 4))


def _mapear_caixa(box: list, n: int):
    """box_2d [ymin,xmin,ymax,xmax] 0-1000 na GRADE → (frame_idx, cx,cy,w,h) no frame."""
    cols = _grid_cols(n)
    rows = -(-n // cols)
    ymin, xmin, ymax, xmax = [v / 1000 for v in box]
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    col = min(int(cx * cols), cols - 1)
    row = min(int(cy * rows), rows - 1)
    idx = row * cols + col
    lx1, lx2 = max(0.0, xmin * cols - col), min(1.0, xmax * cols - col)
    ly1, ly2 = max(0.0, ymin * rows - row), min(1.0, ymax * rows - row)
    return idx, ((lx1 + lx2) / 2, (ly1 + ly2) / 2, lx2 - lx1, ly2 - ly1)


def exportar_dataset_yolo(tenant_id: int, out_dir: str | None = None) -> dict:
    """Materializa os exemplos rotulados pelo VLM (com caixa) como dataset YOLO
    (images/ + labels/ + data.yaml), mapeando a caixa da grade para o frame de
    origem — é o 'a imagem volta para treinar o YOLO'. Só usa caixas POSITIVAS
    (objeto presente). O treino em si é offline (ultralytics)."""
    import shutil
    from pathlib import Path
    cid = {c: i for i, c in enumerate(_YOLO_CLASSES)}
    arq = DATASET_DIR / f"tenant_{tenant_id}" / "distilacao.jsonl"
    if not arq.exists():
        return {"ok": False, "motivo": "sem exemplos de destilação ainda"}
    out = Path(out_dir) if out_dir else (DATASET_DIR / f"tenant_{tenant_id}" / "yolo")
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "labels").mkdir(parents=True, exist_ok=True)
    escritos = pulados = 0
    por_classe: dict = {}
    for linha in arq.read_text(encoding="utf-8").splitlines():
        if not linha.strip():
            continue
        r = json.loads(linha)
        det, box = r.get("deteccao"), r.get("box_2d")
        if det not in cid or not box or r.get("label_vlm") != _PRESENCA.get(det):
            pulados += 1
            continue
        frames = r.get("frames") or []
        n = r.get("n_grade") or len(frames)
        if not frames or not n:
            pulados += 1
            continue
        idx, (cx, cy, w, h) = _mapear_caixa(box, n)
        src = Path(frames[idx]) if idx < len(frames) else None
        if not src or not src.exists() or w <= 0 or h <= 0:
            pulados += 1
            continue
        stem = f"c{r['caso_id']}_{det}_{idx}"
        shutil.copyfile(src, out / "images" / f"{stem}.jpg")
        (out / "labels" / f"{stem}.txt").write_text(
            f"{cid[det]} {cx:.5f} {cy:.5f} {w:.5f} {h:.5f}\n", encoding="utf-8")
        escritos += 1
        por_classe[det] = por_classe.get(det, 0) + 1
    (out / "data.yaml").write_text(
        f"path: {out}\ntrain: images\nval: images\n"
        f"nc: {len(_YOLO_CLASSES)}\nnames: {_YOLO_CLASSES}\n", encoding="utf-8")
    return {"ok": True, "rotulos": escritos, "por_classe": por_classe, "pulados": pulados,
            "dir": str(out), "pronto_para_treino": escritos >= 50,
            "treino_cmd": f"yolo detect train data={out}/data.yaml model=yolo11n.pt epochs=100"}


def treinar_yolo(db: Session, tenant_id: int, epochs: int = 40) -> dict:
    """Fine-tune do YOLO com as caixas rotuladas pelo VLM: exporta o dataset e roda
    o treino em BACKGROUND (venv do yolo-service); ao terminar, registra a versão
    em SHADOW. Promoção manual, como sempre."""
    import subprocess
    import threading
    exp = exportar_dataset_yolo(tenant_id)
    if not exp.get("ok") or exp.get("rotulos", 0) < 8:
        return {"ok": False, "motivo": f"dataset insuficiente ({exp.get('rotulos', 0)} caixa(s); mínimo 8)"}
    ybin = config.PROJECT_DIR / "yolo-service" / ".venv" / "bin" / "yolo"
    if not ybin.exists():
        return {"ok": False, "motivo": "yolo-service/.venv sem ultralytics — treino indisponível"}
    out_dir = DATASET_DIR / f"tenant_{tenant_id}" / "treino_yolo"

    def _rodar() -> None:
        from .db import SessionLocal
        try:
            subprocess.run(
                [str(ybin), "detect", "train", f"data={exp['dir']}/data.yaml",
                 "model=yolo11n.pt", f"epochs={epochs}", "imgsz=320", "batch=4",
                 f"project={out_dir.parent}", "name=treino_yolo", "exist_ok=True"],
                cwd=config.PROJECT_DIR / "yolo-service", capture_output=True, timeout=3600, check=True)
            best = out_dir / "weights" / "best.pt"
            db2 = SessionLocal()
            try:
                atual = db2.scalar(select(ModelVersion).where(
                    ModelVersion.key == "yolo-epi", ModelVersion.tenant_id == tenant_id)
                    .order_by(ModelVersion.created_at.desc()))
                try:
                    n = int((atual.version if atual else "v2").lstrip("v").split("-")[0]) + 1
                except ValueError:
                    n = 3
                db2.add(ModelVersion(
                    tenant_id=tenant_id, key="yolo-epi", version=f"v{n}-auto", kind="cv",
                    stage="pre_filtro", status="shadow",
                    detection_scope=sorted((exp.get("por_classe") or {}).keys()),
                    notes=f"Fine-tune automático: {exp['rotulos']} caixa(s) rotulada(s) pelo VLM "
                          f"({exp.get('por_classe')}). Sem split de validação — validar em shadow "
                          f"antes de promover. Ativar: DV_YOLO_WEIGHTS incluir {best}",
                    metrics={"rotulos": exp["rotulos"], "por_classe": exp.get("por_classe", {}),
                             "weights": str(best), "epochs": epochs, "execucoes": 0},
                ))
                db2.commit()
                log.info("treino YOLO concluído: yolo-epi v%s-auto em shadow (%s caixas)", n, exp["rotulos"])
            finally:
                db2.close()
        except Exception as exc:                      # noqa: BLE001
            log.error("treino YOLO falhou: %s", exc)

    threading.Thread(target=_rodar, daemon=True, name="treino-yolo").start()
    return {"ok": True, "status": "treinando_em_background", "rotulos": exp["rotulos"],
            "por_classe": exp.get("por_classe"), "epochs": epochs}


def retreinar_tudo(db: Session, tenant_id: int, autor: str = "portal") -> dict:
    """O fluxo de retreino cobre a CADEIA INTEIRA — prioridade é melhorar a 1ª análise:
      - MediaPipe: recalibra os limiares faciais com os rótulos do VLM (destilação);
      - YOLO: fine-tune com as caixas do VLM (background);
      - VLM: nova versão do prompt com exemplos das revisões humanas.
    Tudo nasce em shadow; promoção manual no catálogo."""
    return {
        "mediapipe": recalibrar_facial(db, tenant_id),
        "yolo": treinar_yolo(db, tenant_id),
        "prompt_vlm": retreinar_prompt_epi(db, tenant_id, autor=autor),
    }


def apos_revisao(db: Session, caso: Caso, review: Review) -> dict | None:
    """Chamado a cada decisão humana: exporta o rótulo e dispara retreino no limiar."""
    exportar_rotulo(db, caso, review)
    st = status_aprendizado(db, caso.tenant_id)
    if st["retreino_automatico"]:
        return retreinar_prompt_epi(db, caso.tenant_id, autor="ciclo_automatico")
    return None


_GRID_SONOLENCIA = [{"ear_fechado": e, "microssono_frames": m, "perclos": p}
                    for e in (0.15, 0.18, 0.21) for m in (2, 3, 4) for p in (0.3, 0.4, 0.5)]
_GRID_DISTRACAO = [{"yaw": y, "distracao_frames": m, "distracao_frac": fr}
                   for y in (25.0, 30.0, 35.0) for m in (2, 3, 4) for fr in (0.4, 0.5, 0.6)]


def recalibrar_facial(db: Session, tenant_id: int, min_exemplos: int = 15) -> dict:
    """Aprende os limiares faciais (sonolência/distração) dos exemplos rotulados pelo
    VLM: re-extrai os sinais dos frames salvos e faz grid-search do conjunto que mais
    concorda com o VLM. Só registra versão nova (shadow) com dados suficientes; abaixo
    disso, mostra a prévia do que os dados sugerem, sem mudar nada."""
    from pathlib import Path
    from .analyzers import YoloEpiAnalyzer, params_faciais_default

    rotulos = [r for r in _rotulos_distilacao_facial(tenant_id)]
    analyzer = YoloEpiAnalyzer()
    if not analyzer.saudavel():
        return {"ok": False, "motivo": "yolo-service indisponível — não dá para re-extrair os sinais"}

    base = params_faciais_default()
    grids = {"sonolencia": _GRID_SONOLENCIA, "distracao": _GRID_DISTRACAO}
    relatorio: dict = {}
    params_novos = dict(base)
    houve_ganho = False

    for det, grid in grids.items():
        exs = [r for r in rotulos if r["deteccao"] == det and r["label_vlm"] in ("infracao", "conforme")]
        # re-extrai os sinais faciais de cada exemplo (frames salvos → yolo-service)
        dados = []
        for r in exs:
            fr = [Path(p) for p in r.get("frames", []) if Path(p).exists()]
            if not fr:
                continue
            _obj, facial = analyzer._inferir(fr)
            dados.append((facial, r["label_vlm"]))

        def score(params: dict):
            a = YoloEpiAnalyzer(params={**base, **params})
            fn = a._sonolencia if det == "sonolencia" else a._distracao
            cor = err = 0
            for facial, label in dados:
                v = fn(facial)["veredito"]
                if v == label:
                    cor += 1
                elif v in ("infracao", "conforme"):
                    err += 1                       # decisivo e errado (o pior)
            return (cor - err, cor)

        if not dados:
            relatorio[det] = {"status": "sem_dados", "n": 0}
            continue
        s_base = score({})
        melhor_p, s_melhor = {}, s_base
        for cand in grid:
            s = score(cand)
            if s > s_melhor:
                s_melhor, melhor_p = s, cand
        conc_base = s_base[1] / len(dados)
        conc_novo = s_melhor[1] / len(dados)
        aplicavel = len(dados) >= min_exemplos and s_melhor > s_base
        relatorio[det] = {
            "status": "ok" if len(dados) >= min_exemplos else "previa_dados_insuficientes",
            "n": len(dados), "min": min_exemplos,
            "concordancia_atual": round(conc_base, 3), "concordancia_sugerida": round(conc_novo, 3),
            "params_sugeridos": {**base, **melhor_p} if melhor_p else base,
            "aplicado": aplicavel,
        }
        if aplicavel:
            params_novos.update(melhor_p)
            houve_ganho = True

    if houve_ganho:
        atual = db.scalar(select(ModelVersion).where(
            ModelVersion.key == "facial-epi", ModelVersion.tenant_id == tenant_id)
            .order_by(ModelVersion.created_at.desc()))
        try:
            n = int((atual.version if atual else "v1").lstrip("v")) + 1
        except ValueError:
            n = 2
        db.add(ModelVersion(
            tenant_id=tenant_id,
            key="facial-epi", version=f"v{n}", kind="facial", stage="facial", status="shadow",
            detection_scope=["sonolencia", "distracao"],
            notes=f"Limiares recalibrados dos rótulos do VLM (destilação). {relatorio}",
            metrics={"params": params_novos, "execucoes": 0},
        ))
        db.commit()
        relatorio["_registrado"] = f"facial-epi v{n} em shadow"
    return {"ok": True, "detalhe": relatorio}


def _rotulos_distilacao_facial(tenant_id: int) -> list[dict]:
    arq = DATASET_DIR / f"tenant_{tenant_id}" / "distilacao.jsonl"
    if not arq.exists():
        return []
    out = []
    for l in arq.read_text(encoding="utf-8").splitlines():
        if not l.strip():
            continue
        r = json.loads(l)
        if r.get("metodo") == "facial":
            out.append(r)
    return out


def params_faciais_ativos(db: Session, tenant_id: int, preferir: str | None = None) -> dict | None:
    """Params faciais do modelo vinculado ao grupo (`preferir`, projeto especial); senão
    o facial-epi em produção da empresa (tenant) e, na falta, o template global.
    None → o pipeline usa os defaults de código."""
    if preferir:
        m = db.scalar(select(ModelVersion).where(
            ModelVersion.key == preferir, ModelVersion.stage == "facial")
            .order_by(ModelVersion.created_at.desc()))
        if m and (m.metrics or {}).get("params"):
            return m.metrics["params"]
    for cond in (ModelVersion.tenant_id == tenant_id, ModelVersion.tenant_id.is_(None)):
        m = db.scalar(select(ModelVersion).where(
            ModelVersion.key == "facial-epi", ModelVersion.status == "producao", cond)
            .order_by(ModelVersion.created_at.desc()))
        if m and (m.metrics or {}).get("params"):
            return m.metrics["params"]
    return None


def few_shot_do_modelo_ativo(db: Session, tenant_id: int, preferir: str | None = None) -> list[dict]:
    """Exemplos calibradores do prompt-epi (VLM). Se o grupo vincula um prompt treinado
    (`preferir`), usa o dele; senão o da versão em produção da empresa (tenant) e, na
    falta, o template global. Isola exemplos (com dados do cliente) por tenant."""
    if preferir:
        m = db.scalar(select(ModelVersion).where(
            ModelVersion.key == preferir, ModelVersion.stage == "vlm")
            .order_by(ModelVersion.created_at.desc()))
        if m and (m.metrics or {}).get("few_shot"):
            return list(m.metrics["few_shot"])
    ativo = db.scalar(select(ModelVersion).where(
        ModelVersion.key == "prompt-epi", ModelVersion.status == "producao",
        ModelVersion.tenant_id == tenant_id).order_by(ModelVersion.created_at.desc()))
    if ativo is None:
        ativo = db.scalar(select(ModelVersion).where(
            ModelVersion.key == "prompt-epi", ModelVersion.status == "producao",
            ModelVersion.tenant_id.is_(None)).order_by(ModelVersion.created_at.desc()))
    return list((ativo.metrics or {}).get("few_shot", [])) if ativo else []
