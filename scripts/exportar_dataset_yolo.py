#!/usr/bin/env python3
"""Exporta os exemplos de destilação (rotulados pelo VLM, com caixa) como dataset
YOLO — images/ + labels/*.txt + data.yaml (formato Ultralytics). Mapeia a caixa da
grade de keyframes de volta para o frame de origem: é o "a imagem volta para treinar
o YOLO". Só usa caixas POSITIVAS (objeto presente). O treino é offline (ultralytics).

Uso:
  cd backend && .venv/bin/python ../scripts/exportar_dataset_yolo.py [--tenant 1] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app import learning                              # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Exporta dataset YOLO da destilação do VLM")
    ap.add_argument("--tenant", type=int, default=1)
    ap.add_argument("--out", default=None, help="diretório de saída (default data/dataset/tenant_N/yolo)")
    args = ap.parse_args()
    res = learning.exportar_dataset_yolo(args.tenant, args.out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if res.get("ok") and res.get("rotulos", 0) < 50:
        print("\nAVISO: poucos rótulos — colete mais eventos antes de treinar o YOLO de verdade.")


if __name__ == "__main__":
    main()
