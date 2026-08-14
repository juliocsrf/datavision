# backend — DataVision

FastAPI: recebe o Data Push da YUV, roda o pipeline de análise de EPI e serve o portal.

## Rodar

```bash
bash ../scripts/dev.sh        # cria o venv e sobe em http://localhost:8300
```

Ou manualmente:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8300
```

Testes: `.venv/bin/python -m pytest`

## Mapa dos módulos (`app/`)

| Arquivo | Responsabilidade |
|---|---|
| `main.py` | app FastAPI; sobe **dois workers** (pipeline + automações); re-enfileira eventos no restart; monta o portal em `/portal/` |
| `config.py` | configuração via env `DV_*` + carga do `.env` (segredos); `DATABASE_URL` (SQLite dev / PostgreSQL prod) |
| `db.py` | engine SQLAlchemy — SQLite (WAL) em dev, PostgreSQL (pool) em produção |
| `auth.py` | autenticação: senha PBKDF2 + token de sessão/evidência (HMAC, stdlib) |
| `routers/auth.py` | login e **cadastro de empresa** (signup cria tenant + admin + política) |
| `models.py` | tabelas (SQLAlchemy): tenant, caso, mídia, `occurrence`, política, modelo, revisão, auditoria, `automation`, `automation_delivery` |
| `yuv_utils.py` | regras de correlação da YUV (normalização do `alarmLabel`, parse do fileName) |
| `routers/webhooks.py` | endpoints do Data Push (ingestão com ack ≤ 3 s + idempotência): `pushAlarm`, `pushAlarmFile`, `occurrence` |
| `routers/portal.py` | API interna do portal (casos, regras, grupos, modelos, revisão, qualidade, auditoria, **automações**) |
| `policy.py` | motor de políticas — regras de negócio por tenant × detecção (EPI/DMS) |
| `pipeline.py` | correlação alarme↔mídia e **ocorrência↔caso**, anti-SSRF, dedupe, keyframes, veredito, retenção, disparo das automações |
| `automations.py` | **automações de saída**: evento, filtros, HMAC, entrega (webhook/e-mail/YUV) com retry/backoff + worker dedicado |
| `analyzers.py` | os modelos: YOLO próprio, Gemini, Claude, simulado + a cadeia YOLO→VLM |
| `learning.py` | aprendizado contínuo: **destilação** (a cada análise) + revisão → rótulo → retreino em shadow |
| `seed.py` | tenant demo + política default + catálogo de modelos |

## Fluxo de um caso

`webhooks` recebe (alarme, mídia e `/occurrence`) → `pipeline` correlaciona e monta o caso
→ `analyzers.analisar_em_cadeia` (YOLO → VLM) → veredito → **dados de treino**
(`learning.registrar_distilacao`) → **automações de saída** (`automations`: webhook/e-mail/**YUV**)
→ `portal` expõe ao frontend. O retorno à YUV usa o contrato
[../docs/yuv/result-callback.md](../docs/yuv/result-callback.md). Detalhes em
[../docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md).

## Segredos

Chaves de API ficam em `backend/.env` (gitignored). Exemplo:

```
DV_GEMINI_API_KEY=...
```
