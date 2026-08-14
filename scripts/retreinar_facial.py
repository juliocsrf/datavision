#!/usr/bin/env python3
"""Recalibra os limiares faciais (sonolência/distração) pelos rótulos do VLM.

Lê os exemplos de destilação (data/dataset/tenant_N/distilacao.jsonl), re-extrai os
sinais faciais dos frames salvos via yolo-service e faz grid-search dos limiares que
mais concordam com o VLM (professor). Registra a nova versão em SHADOW quando há
dados e ganho — a promoção para produção é sempre MANUAL (portal).

Requer o yolo-service no ar (DV_YOLO_URL) para re-extrair os sinais.

Uso:
  cd backend && .venv/bin/python ../scripts/retreinar_facial.py [--tenant 1] [--min 15]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app import learning                            # noqa: E402
from app.db import SessionLocal, init_db            # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Recalibrador facial (destilação do VLM)")
    ap.add_argument("--tenant", type=int, default=1, help="id do tenant (demo = 1)")
    ap.add_argument("--min", type=int, default=15,
                    help="mínimo de exemplos por detecção para registrar nova versão")
    args = ap.parse_args()

    init_db()
    db = SessionLocal()
    try:
        resultado = learning.recalibrar_facial(db, args.tenant, min_exemplos=args.min)
    finally:
        db.close()
    print(json.dumps(resultado, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
