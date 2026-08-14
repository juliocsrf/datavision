# Deploy (devops)

Guia para colocar a DataVision em produção. A aplicação é um serviço FastAPI
(ASGI) que serve a API + o portal e roda dois workers internos (análise e entrega
de automações). Estado fica no banco (PostgreSQL em produção) e em disco (mídia).

## 1. Pré-requisitos

- **Python 3.11+**
- **PostgreSQL 14+** (produção; SQLite é só dev)
- **ffmpeg** no host (extração de keyframes; sem ele o app cai para PyAV)
- Disco para mídia/derivados (ver retenção) e volume persistente para o banco
- (Opcional) **YOLO service** em rede acessível (`DV_YOLO_URL`) para o pré-filtro

## 2. Variáveis de ambiente

### Obrigatórias / segurança
| Variável | Efeito |
|---|---|
| `DV_DEV_MODE` | **`false` em produção** (default já é `false`). `true` relaxa a aquisição de mídia (http/file://). |
| `DV_SEED_DEMO` | **`false` em produção** (default segue o DEV_MODE). `true` cria o tenant demo com credenciais conhecidas. |
| `DV_AUTH_SECRET` | **Obrigatório.** Segredo forte e estável para assinar os tokens de sessão. Sem ele o login fica indisponível. Gere com `python -c "import secrets;print(secrets.token_urlsafe(48))"`. |
| `DV_DATABASE_URL` | `postgresql+psycopg://user:senha@host:5432/datavision`. Default: SQLite em `DV_DATA_DIR`. |
| `DV_AUTOMACAO_PERMITIR_HOST_PRIVADO` | **`false` em produção** (default). Anti-SSRF nos destinos de automação (bloqueia IP privado). Só ligue para n8n auto-hospedado em rede privada. |
| `DV_SUPERADMIN_EMAIL` / `DV_SUPERADMIN_PASSWORD` | Cria/promove o **superadmin da plataforma** no boot (painel Administração: cadastrar empresas, definir preços, suspender). Em dev o demo é `admin@datavision.local` / `datavision-admin`. |

### Banco / dados
| Variável | Default | Efeito |
|---|---|---|
| `DV_DATA_DIR` | `./data` | Raiz de dados locais (mídia, grades, SQLite dev). Monte em volume persistente. |
| `DV_DB_POOL` / `DV_DB_MAX_OVERFLOW` | 10 / 20 | Pool de conexões (Postgres). |
| `DV_AUTH_TOKEN_TTL_H` | 168 | Validade do token de sessão (horas). |
| `DV_METRICS_TOKEN` | — | Se definido, `/metrics` exige `?token=` (proteja a raspagem). |
| `DV_MONITOR_WORKER_TIMEOUT_SEG` | 30 | Idade máx. do heartbeat antes de marcar worker parado. |
| `DV_MONITOR_ANALISE_TRAVADA_MIN` | 15 | Caso em análise além disso conta como "travado". |
| `DV_RETER_VIDEO` | `alerta` | Retenção do vídeo original: `alerta` (confirmados/incertos) · `sempre` · `nunca`. |
| `DV_MEDIA_HOSTS` | cloudfront…,yuv… | Allowlist de hosts de mídia (anti-SSRF na aquisição). |
| `DV_MEDIA_MAX_MB` | 50 | Teto por arquivo de mídia. |

### Análise (IA)
| Variável | Efeito |
|---|---|
| `DV_GEMINI_API_KEY` | Liga o VLM Gemini (recomendado — barato). |
| `ANTHROPIC_API_KEY` | Alternativa: VLM Claude. |
| `DV_YOLO_URL` | Pré-filtro YOLO próprio (reduz custo do VLM). |
| `DV_SIMULADO_DECIDE` | `true` só para demo (sem IA real, deixa o simulado decidir). **Nunca em produção.** |

> Sem `DV_GEMINI_API_KEY`/`ANTHROPIC_API_KEY`/YOLO, o analisador **simulado não
> decide** — todo caso vai para revisão humana. Configure ao menos um VLM.

### Automações / retorno YUV
| Variável | Default | Efeito |
|---|---|---|
| `DV_PORTAL_BASE_URL` | — | Base pública do portal p/ montar URLs de evidência no evento (ex.: `https://datavision.suaempresa.com`). |
| `DV_AUTOMACAO_MAX_TENTATIVAS` / `_BACKOFF_BASE_SEG` / `_TIMEOUT_SEG` | 5 / 5 / 15 | Retentativa e timeout das entregas. |
| `DV_OCCURRENCE_TOLERANCIA_SEG` | 600 | Janela de correlação `/occurrence` ↔ caso (retorno YUV). |
| `DV_SMTP_HOST` … `DV_SMTP_FROM` | — | Conector de e-mail (sem SMTP, o e-mail é só registrado). |

(Parâmetros de tuning da análise — fps, janela de frames, grades — em [ARCHITECTURE.md](ARCHITECTURE.md).)

## 3. Banco de dados

O schema é criado no boot (`Base.metadata.create_all`) — **cria tabelas que faltam,
mas não altera colunas existentes** (não há framework de migração; recomenda-se
adotar **Alembic** antes do segundo deploy). Em produção:

1. Crie o banco vazio e aponte `DV_DATABASE_URL`; o primeiro boot cria as tabelas.
2. Em upgrades sobre banco existente, aplique os `ALTER TABLE` da versão.

**ALTERs desta versão** (se estiver atualizando um banco criado antes dela — em
banco novo o boot cria tudo):

```sql
ALTER TABLE tenants        ADD COLUMN precos_modelo JSON     DEFAULT '{}';
ALTER TABLE tenants        ADD COLUMN active        BOOLEAN  DEFAULT TRUE;
ALTER TABLE casos          ADD COLUMN claimed_at    TIMESTAMP NULL;
ALTER TABLE usage_counters ADD COLUMN modelo        VARCHAR(64) DEFAULT 'geral';
-- refaça a unique de usage_counters: (tenant_id, imei, ano_mes, modelo)
-- e crie as uniques novas: casos(tenant_id,imei,alarm_label_norm),
-- medias(tenant_id,file_name), reviews(caso_id)
```

## 4. Rodar

### Opção A — docker compose (recomendado, já inclui PostgreSQL)

```bash
cp .env.example .env      # edite: DV_AUTH_SECRET, POSTGRES_PASSWORD, DV_GEMINI_API_KEY, DV_PORTAL_BASE_URL
docker compose up -d --build
curl -fsS http://localhost:8300/health
```

O compose sobe `db` (Postgres 16, volume `pgdata`) e `app` (esta imagem, volume
`dvdata` para mídia/derivados), com a `DV_DATABASE_URL` já apontando para o `db`.
O schema é criado no 1º boot.

### Opção B — sem Docker

```bash
pip install -r backend/requirements.txt        # inclui psycopg (Postgres)
export DV_DEV_MODE=false DV_SEED_DEMO=false
export DV_AUTH_SECRET="<segredo forte>"
export DV_DATABASE_URL="postgresql+psycopg://user:senha@db:5432/datavision"
export DV_GEMINI_API_KEY="..."
cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8300
```

Coloque um proxy TLS (nginx/ALB) na frente. O portal fica em `/portal/`, a API do
portal em `/api/portal/…`, a auth em `/api/auth/…` e o Data Push da YUV em `/yuv/…`.

## 5. Escala (milhares de análises/dia)

- **Ingestão (ack ≤ 3 s):** o caminho crítico só grava o evento bruto e enfileira.
  Teste de carga (SQLite+WAL, 1 instância): ~281 req/s a conc. 32 com **p95 316 ms**
  (ver [capacity.md](capacity.md)). Projeção 15.000 veículos × 80 alertas/dia = ~14/s
  médio, ~56/s de pico → **1 instância** já atende com folga; escale
  horizontalmente atrás do balanceador se precisar.
- **Banco:** use **PostgreSQL** (o SQLite serializa escritas — só dev).
- **Workers internos:** cada instância roda 1 worker de análise + 1 de entrega. A
  análise é sequencial por instância; para mais vazão, rode mais réplicas. Tanto a
  **análise** (claim atômico do caso → `S_ANALISANDO`, com lease + watchdog que
  libera casos travados) quanto as **entregas** (lease) usam transição atômica no
  banco; casos/mídias/ocorrências têm **unique constraints** que absorvem corrida
  entre réplicas — sem análise, faturamento nem entrega duplicados (com PostgreSQL).
- **⚠️ Storage compartilhado para múltiplas réplicas:** mídia e grades ficam em
  disco (`DV_DATA_DIR`). Com mais de 1 réplica, monte um volume **compartilhado**
  (EFS/NFS/objeto) — senão a réplica que analisa pode não ter o arquivo que outra
  baixou. Com 1 réplica (suficiente para a carga projetada), qualquer volume serve.
- **Fila:** a fila de trabalho é em memória, mas os eventos são persistidos
  (`raw_events`) e **re-enfileirados no restart** — sem perda no deploy/rolling.

## 6. Onboarding de um cliente (empresa)

1. O cliente acessa o portal e faz **Cadastro de empresa** (`/api/auth/signup`).
2. Em **Empresa & YUV**, informa a **URL base + token da API YUV** dele e o **preço
   por análise**.
3. Copia o **Data Push URL** (`/yuv/<webhook_key>/…`) e passa para a YUV configurar
   o envio de `pushAlarm`, `pushAlarmFile` e `/occurrence`.
4. (Retorno à YUV) A YUV implementa o [callback de resultado](yuv/result-callback.md)
   e o cliente cria uma automação **YUV** apontando para esse endpoint.

## 7. Segurança — checklist de produção

- [ ] `DV_DEV_MODE=false` e `DV_SEED_DEMO=false`
- [ ] `DV_AUTH_SECRET` forte e estável (não commitado)
- [ ] `DV_AUTOMACAO_PERMITIR_HOST_PRIVADO=false`
- [ ] TLS na frente (HTTPS); portal e API nunca expostos em HTTP puro
- [ ] Segredos por variável de ambiente / secret manager (não no repositório)
- [ ] Backup do banco + do diretório de mídia (`DV_DATA_DIR`)
- [ ] Rotacionar `webhook_key`/tokens se vazarem (por tenant, no portal)

## 8. Saúde, monitoramento e logs

**Endpoints de monitoramento (para o devops / Prometheus):**

| Endpoint | Uso |
|---|---|
| `GET /health` | Liveness/readiness **profundo**: banco + heartbeats dos workers. `200` saudável, **`503` degradado** (use no load balancer / k8s probes). |
| `GET /metrics` | Métricas **Prometheus**: `datavision_up`, `..._db_up`, `..._worker_heartbeat_age_seconds{worker=…}`, `..._ingest_queue_depth`, `..._cases_total{status=…}`, `..._deliveries_total{status=…}`, `..._cases_stuck`, `..._review_queue`, `..._occurrences_uncorrelated`, `..._analyses_month`. Proteja com `DV_METRICS_TOKEN` (`?token=…`). |
| `GET /api/portal/monitoramento` | Saúde do serviço + operação da empresa + log de acesso (autenticado; aba **Monitoramento** do portal). |

**Alertas sugeridos:** `datavision_up == 0`, `worker_heartbeat_age_seconds > 30`,
`cases_stuck > 0`, `deliveries_total{status="falhou"}` subindo, `ingest_queue_depth`
crescente.

**Logs:**
- **Acesso (uso):** 1 linha estruturada por request no stdout (`datavision.access`) —
  método, rota, status, latência, IP — para agregação (Loki/CloudWatch/ELK).
- **Autenticação:** `login_ok` / `login_falha` / `cadastro` gravados em `access_logs`
  (com IP e user-agent) e visíveis no portal.
- **Operação:** timeline por caso, auditoria (aba **Auditoria**), entregas de
  automação (aba **Automações → Entregas**), qualidade/custo (aba **Qualidade**) e
  faturamento por IMEI (aba **Faturamento**).

## 9. Backup & retenção

- **Banco:** backup regular (casos, políticas, usuários, faturamento, entregas).
- **Mídia/derivados:** `DV_DATA_DIR/media` e `/grids`. Retenção do original por
  `DV_RETER_VIDEO`; derivados (frames/grade) são mantidos como evidência.
- **Dataset de treino:** `DV_DATA_DIR/dataset/tenant_*/` (rótulos, destilação, VLM).
