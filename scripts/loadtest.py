#!/usr/bin/env python3
"""Teste de carga da ingestão (o caminho crítico do contrato YUV: ack ≤ 3 s).

Dispara N pushAlarm concorrentes e mede a latência de ack (p50/p95/p99) e o
throughput. Usa um alarmTypeId que NÃO dispara detecção de EPI, então mede a
ingestão pura — sem acionar análise (VLM/YOLO) nem gastar tokens.

Uso: backend/.venv/bin/python scripts/loadtest.py --n 3000 --conc 64
"""
from __future__ import annotations

import argparse
import asyncio
import os
import time

import httpx

ALARM_NAO_EPI = 3   # "Vibração" — não está em nenhuma política de EPI → não cria caso

BASE = os.getenv("DV_LOADTEST_BASE", "http://localhost:8300")
WEBHOOK_KEY = os.getenv("DV_LOADTEST_WEBHOOK_KEY", "demo-webhook-key")


async def _um(client: httpx.AsyncClient, i: int, sem: asyncio.Semaphore, path: str) -> tuple[float, int]:
    payload = [{
        "imei": f"999{i:012d}", "licensePlate": f"LT{i:05d}", "speed": 40,
        "alarmTypeId": ALARM_NAO_EPI, "alarmLabel": f"{i:032x}",
        "gateTime": "2026-08-04T18:00:00.000Z", "driverName": f"m{i}",
    }]
    async with sem:
        t0 = time.perf_counter()
        try:
            r = await client.post(BASE + path, json=payload,
                                  headers={"Content-Type": "application/json"})
            return (time.perf_counter() - t0) * 1000, r.status_code
        except Exception:
            return (time.perf_counter() - t0) * 1000, 0


async def rodar(n: int, conc: int) -> None:
    path = f"/yuv/{WEBHOOK_KEY}/jc450/pushAlarm"
    sem = asyncio.Semaphore(conc)
    limits = httpx.Limits(max_connections=conc, max_keepalive_connections=conc)
    async with httpx.AsyncClient(timeout=30, limits=limits) as client:
        # aquecimento
        await _um(client, 0, sem, path)
        t0 = time.perf_counter()
        res = await asyncio.gather(*[_um(client, i, sem, path) for i in range(1, n + 1)])
        wall = time.perf_counter() - t0

    lat = sorted(l for l, _ in res)
    ok = sum(1 for _, c in res if c == 200)
    err = len(res) - ok
    acima_3s = sum(1 for l in lat if l > 3000)
    pct = lambda p: lat[min(int(len(lat) * p), len(lat) - 1)]

    print(f"\n{'='*54}\n  TESTE DE CARGA · INGESTÃO (ack do Data Push)\n{'='*54}")
    print(f"  requisições ......... {n}")
    print(f"  concorrência ........ {conc}")
    print(f"  tempo total ......... {wall:.2f} s")
    print(f"  throughput .......... {n/wall:,.0f} req/s")
    print(f"  sucesso (200) ....... {ok}   erros: {err}")
    print(f"  --- latência de ack (ms) ---")
    print(f"  p50 ................. {pct(0.50):.1f}")
    print(f"  p95 ................. {pct(0.95):.1f}")
    print(f"  p99 ................. {pct(0.99):.1f}")
    print(f"  máx ................. {lat[-1]:.1f}")
    print(f"  acima de 3 s (SLA YUV) {acima_3s}  ({acima_3s/n*100:.2f}%)")

    # projeção para a frota
    print(f"\n{'='*54}\n  PROJEÇÃO · 15.000 veículos × 80 alertas/dia\n{'='*54}")
    alertas_dia = 15000 * 80
    print(f"  alertas/dia ......... {alertas_dia:,}")
    med_seg = alertas_dia / 86400
    print(f"  média ............... {med_seg:.1f} alertas/s")
    print(f"  pico estimado (×4) .. {med_seg*4:.1f} alertas/s")
    print(f"  ingestão medida ..... {n/wall:,.0f} req/s por instância")
    inst = max(1, round((med_seg*4) / (n/wall) + 0.5))
    print(f"  → instâncias de ingest p/ o pico: ~{inst}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--conc", type=int, default=64)
    a = ap.parse_args()
    asyncio.run(rodar(a.n, a.conc))
