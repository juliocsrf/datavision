#!/usr/bin/env python3
"""Simulador do Data Push da YUV — faz o papel da YUV para testar o sistema local.

Gera cenas sintéticas de cabine (Pillow: motorista com/sem capacete, óculos e
cinto), envia /jc450/pushAlarm + /jc450/pushAlarmFile no formato documentado
(docs/yuv/) e deixa o pipeline fazer o resto.

Uso:
  python3 scripts/simular_yuv.py                      # 6 cenários padrão
  python3 scripts/simular_yuv.py --n 3
  python3 scripts/simular_yuv.py --arquivo caminho/para/foto_ou_video.mp4
  (com mídia real: coloque arquivos em samples/ e use --samples)
"""
from __future__ import annotations

import argparse
import json
import random
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

BASE = "http://localhost:8300"
WEBHOOK_KEY = "demo-webhook-key"
PROJETO = Path(__file__).resolve().parent.parent
SAIDA = PROJETO / "data" / "simulador"

CENARIOS = [
    # (alarmTypeId, capacete, oculos, cinto, descricao)
    (37, False, True, False, "alarme 'sem cinto' — motorista também sem capacete"),
    (25, True, True, True, "mídia cronometrada — tudo conforme"),
    (25, False, False, True, "mídia cronometrada — sem capacete e sem óculos"),
    (37, True, True, True, "alarme 'sem cinto' falso — cinto visível (rejeitar)"),
    (25, True, False, True, "mídia cronometrada — sem óculos"),
    (37, False, False, False, "alarme 'sem cinto' — nenhum EPI em uso"),
]


def desenhar_cena(capacete: bool, oculos: bool, cinto: bool, destino: Path, canal: int) -> None:
    """Cabine estilizada: cabeça, tronco, banco; EPI desenhado quando presente."""
    W, H = 640, 400
    img = Image.new("RGB", (W, H), "#20233F")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 300, W, H], fill="#181A30")                       # painel
    d.rectangle([40, 60, 240, 340], fill="#2A2D52", outline="#3A3E6E")  # banco
    d.polygon([(400, 0), (W, 0), (W, 220), (430, 140)], fill="#141633")  # janela
    cx, cy = 150, 130                                                  # cabeça
    d.ellipse([cx - 42, cy - 46, cx + 42, cy + 46], fill="#C99B77")
    d.rectangle([cx - 60, cy + 40, cx + 70, 320], fill="#3E6E8E")      # tronco/camisa
    if capacete:
        d.pieslice([cx - 52, cy - 72, cx + 52, cy + 20], 180, 360, fill="#E3B505")
        d.rectangle([cx - 56, cy - 30, cx + 56, cy - 18], fill="#E3B505")
    if oculos:
        d.rectangle([cx - 34, cy - 12, cx - 6, cy + 6], outline="#101126", width=4)
        d.rectangle([cx + 6, cy - 12, cx + 34, cy + 6], outline="#101126", width=4)
        d.line([cx - 6, cy - 4, cx + 6, cy - 4], fill="#101126", width=4)
    else:
        for ex in (cx - 20, cx + 20):
            d.ellipse([ex - 6, cy - 8, ex + 6, cy + 2], fill="#4A3222")
    if cinto:
        d.line([(cx - 55, cy + 55), (cx + 62, 315)], fill="#D9DCEC", width=16)
    d.text((10, 8), f"JC450 CH{canal} {datetime.now():%d/%m/%Y %H:%M:%S}", fill="#B9BDDC")
    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, "JPEG", quality=90)


def post(caminho: str, payload) -> dict:
    req = urllib.request.Request(
        f"{BASE}/yuv/{WEBHOOK_KEY}/{caminho}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def gerar_label() -> str:
    """alarmLabel no formato da YUV: pares hex separados por vírgula."""
    pares = [f"{random.randint(0, 255):02x}" for _ in range(16)]
    return ",".join(pares)


def enviar_cenario(idx: int, alarm_type: int, capacete: bool, oculos: bool, cinto: bool,
                   descricao: str, arquivo_real: Path | None) -> None:
    imei = f"86924706025{3000 + idx}"
    placa = f"DVX{1000 + idx}"
    label = gerar_label()
    label_norm = label.replace(",", "")
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    print(f"\n→ cenário {idx}: {descricao}")
    post("jc450/pushAlarm", [{
        "imei": imei, "licensePlate": placa,
        "latitude": -19.9 + idx / 100, "longitude": -43.9 - idx / 100,
        "speed": random.randint(0, 90), "gpsTime": agora, "gateTime": agora,
        "alarmTypeId": alarm_type, "alarmLabel": label,
        "driverId": 100 + idx, "driverName": f"Motorista {idx:02d}",
    }])
    print("  pushAlarm ok")

    # dica de cenário viaja no nome (o analisador simulado a respeita; o VLM ignora)
    dicas = "_".join([
        "com_capacete" if capacete else "sem_capacete",
        "com_oculos" if oculos else "sem_oculos",
        "com_cinto" if cinto else "sem_cinto",
    ])
    arquivos = []
    for canal in (1, 2):
        if arquivo_real:
            caminho = arquivo_real
            ext = arquivo_real.suffix.lstrip(".") or "jpg"
        else:
            caminho = SAIDA / f"cena_{idx}_c{canal}__{dicas}.jpg"
            desenhar_cena(capacete, oculos, cinto, caminho, canal)
            ext = "jpg"
        # fileName segue exatamente o padrão documentado pela YUV;
        # a dica de cenário viaja apenas no arquivo de origem (source_url)
        nome = f"{imei}_{label_norm}_{canal}_0{canal}.{ext}"
        arquivos.append({"deviceImei": imei, "fileName": nome,
                         "url": caminho.resolve().as_uri()})
    post("jc450/pushAlarmFile", arquivos)
    print(f"  pushAlarmFile ok ({len(arquivos)} mídia(s))")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, default=len(CENARIOS), help="quantos cenários enviar")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--arquivo", type=Path, default=None,
                    help="usar uma foto/vídeo real no lugar da cena sintética")
    args = ap.parse_args()
    globals()["BASE"] = args.base

    with urllib.request.urlopen(f"{args.base}/yuv/{WEBHOOK_KEY}/eco", timeout=5) as r:
        print("eco:", json.loads(r.read()))

    for i, cen in enumerate(CENARIOS[: args.n], start=1):
        enviar_cenario(i, *cen, arquivo_real=args.arquivo)
        time.sleep(0.4)

    print("\nEnviado. O pipeline analisa em segundos — acompanhe em "
          f"{args.base}/portal/ (Resultados, Revisão e Auditoria).")


if __name__ == "__main__":
    main()
