# Capacidade — 15.000 veículos × 80 alertas/dia

Análise honesta de escala para a frota-alvo: **1.200.000 alertas/dia**. Resumo: a
arquitetura aguenta; o setup de desenvolvimento (1 processo + SQLite) **não** — o
gargalo e o custo estão na análise, e é para isso que existem dedupe, amostragem,
pré-filtro YOLO e trilho batch.

Rode o teste você mesmo: `backend/.venv/bin/python scripts/loadtest.py --n 5000 --conc 32`

## 1. Ingestão (ack ≤ 3 s) — **não é o gargalo**

Teste de carga **medido** (1 uvicorn + SQLite com WAL, 5.000 requisições):

| Concorrência | Throughput | Ack p50 / p95 / p99 | Acima de 3 s | Erros |
|---:|---:|---|---:|---:|
| **32** (realista) | **281 req/s** | 76 ms / 316 ms / 489 ms | 0% | 0 |
| 96 (estresse) | 111 req/s | 459 ms / 3,07 s / 4,97 s | 5,3% | 0 |

- **Média da frota:** 1,2M / 86400 = **~14 alertas/s**.
- **Pico estimado (×4):** ~56 alertas/s → bem abaixo dos 281/s a conc. 32.
- O SQLite serializa escritas: **WAL + busy_timeout** (já configurado) elimina os
  "database is locked" e derruba a cauda de latência; a conc. 96 já força o teto do
  SQLite. Em produção use **PostgreSQL** (sem esse limite) + 2 instâncias atrás do
  balanceador para HA. A ingestão é folgada. **Não é o problema.**

## 2. Análise (a cadeia YOLO → VLM) — **o gargalo real**

Latência medida por caso: YOLO ~0,3–1,5 s (CPU, grátis) + VLM ~10–12 s (Gemini, ~R$ 0,0012).

O que reduz o volume que chega ao VLM, na ordem:

| Alavanca | Efeito |
|---|---|
| **Dedupe por janela** (US-05) | −~30% → ~840k casos/dia |
| **Amostragem por política** (EPI: 1 a cada 3) | corta o volume de EPI a ~1/3 |
| **Pré-filtro YOLO** | resolve os óbvios (ex.: capacete) sem VLM |
| **Trilho batch (EPI, SLA 4 h)** | dilui na média do dia, não no pico |

Como o EPI roda em **batch** (SLA 4 h), dimensiona-se pela **média diária**, não pelo pico:
~840k casos/dia ÷ 86400 = **~10 casos/s**. O VLM é I/O-bound (espera a API), então cada
worker sustenta muitas chamadas concorrentes. Na prática: um punhado de instâncias ARM
(VM.Standard.A1.Flex) com alta concorrência, com **autoscaling pela profundidade da fila**.

> ⚠️ **O worker dev processa em sequência (~7.200 análises/dia).** A 1,2M/dia ele forma
> uma fila gigante. Produção exige o desenho do blueprint: **OCI Queue + pool de workers
> com autoscaling** — não o processo único do dev.

## 3. Custo mensal do VLM

Por caso: ~R$ 0,0012 (Gemini flash). Cenários por veículo/mês (÷ 15.000):

| Cenário | Casos ao VLM/dia | VLM/mês | Por veículo/mês |
|---|---:|---:|---:|
| Tudo ao VLM (sem otimização) | 1,2M | ~R$ 43.000 | ~R$ 2,90 |
| Com dedupe | 840k | ~R$ 30.000 | ~R$ 2,00 |
| Dedupe + amostragem EPI 1/3 | ~280k | ~R$ 10.000 | ~R$ 0,67 |
| + YOLO resolvendo parte | ~150–200k | ~R$ 5.500–7.200 | ~R$ 0,37–0,48 |

Todos abaixo do preço-alvo de **R$ 20/veículo/mês**. Some storage (só derivados,
~R$ 90–450/mês), fila/functions/DB (~R$ 100–300) e workers ARM (~R$ 0–300): o custo de
infra fica em **~R$ 0,5–0,9/veículo/mês**, como no blueprint.

## 4. Limites a confirmar com o provedor de IA

O teto prático não é o nosso código, é a **cota da API de VLM**. A ~10 casos/s, é preciso
que a conta Gemini (paga) suporte o RPM/quota correspondente — pedir aumento de cota.
O YOLO próprio (rodando em nuvem, sob nosso controle) não tem esse limite e é a alavanca
para reduzir a dependência do VLM.

## 5. O pré-filtro roda de graça? (YOLO + MediaPipe)

**Sim — a inferência é gratuita.** YOLO (Ultralytics) e MediaPipe (Google) são
bibliotecas open-source que rodam **na CPU do nosso servidor**, sem API e sem custo
por chamada. O único componente pago por uso é o **VLM (Gemini)**. Por isso a
destilação importa: cada caso que o pré-filtro grátis resolve é um caso que não
paga VLM. Quanto melhor o modelo grátis fica (aprendendo com o VLM), menor a conta.

Você paga apenas o **servidor** onde o pré-filtro roda — não a inferência.

## 6. Servidor e custo na OCI

Medido: o pré-filtro leva ~3 s de CPU por caso (1 fps ≈ 15 frames × [2 YOLO + MediaPipe]).
Volume: ~840k casos/dia (após dedupe) → 840k × 3 s = **~700 CPU-h/dia = ~29 vCPU 24/7**.

| Componente | Shape OCI | Dimensionamento | Custo/mês (aprox.) |
|---|---|---|---:|
| **Pré-filtro** (YOLO+MediaPipe) | VM.Standard.**A1.Flex** (Ampere ARM, sem GPU) | ~32 OCPU · pool de 8×(4 OCPU/24 GB), autoscaling pela fila | **~R$ 1.100** (4 OCPU são *always free*) |
| Ingestão + workers + portal | Container Instances / A1 | 2–4 OCPU, HA | ~R$ 300–600 |
| Banco | Database with PostgreSQL | 2 OCPU gerenciado | ~R$ 400–800 |
| Fila + Functions + Logging | OCI Queue / Functions / Logging | por uso | ~R$ 200–400 |
| Storage (só derivados) | Object Storage | ~700 GB c/ lifecycle | ~R$ 90–450 |
| **VLM (Gemini)** — *externo, não OCI* | API paga | ver trajetória abaixo | R$ 5k–50k |

**GPU não é necessária** para operar: os modelos nano (YOLO) e o MediaPipe rodam bem
em CPU ARM. GPU (Compute A10) só entra se/quando treinarmos um modelo próprio maior
(Fase futura) — e o A1 Ampere tem ótimo custo-benefício em São Paulo, sem egress
intra-região.

### Trajetória do custo do VLM (a parte que importa)

O VLM hoje faz a análise completa de todo caso (constрói o dataset de destilação):
- **Início:** ~840k casos/dia × ~R$ 0,002 = **~R$ 50k/mês (~R$ 3,30/veíc.)**.
- **Conforme a destilação melhora o modelo grátis** (concordância YOLO↔VLM sobe),
  o VLM passa a ser chamado só nos casos incertos + 2% de auditoria → o volume pago
  despenca para **~R$ 5–15k/mês (~R$ 0,30–1,00/veíc.)**.

Somando OCI (~R$ 2–3k/mês fixo) + VLM (decrescente), o custo por veículo sai de
~R$ 3,5 e converge para **< R$ 1,5/veículo/mês** — bem abaixo do preço-alvo de R$ 20.
A infraestrutura OCI é barata e estável; a alavanca de margem é a destilação
reduzir a dependência do VLM.

## Veredito

- **Ingestão:** aguenta com folga, até no dev. ✅
- **Análise:** a arquitetura aguenta com o pool de workers + fila + autoscaling do
  blueprint; o processo único do dev, não. Migrar SQLite→PostgreSQL e o worker→pool é
  pré-requisito de produção (já previsto). ✅ (com a implementação de produção)
- **Custo:** saudável (R$ 0,4–2,9/veículo/mês no VLM conforme as otimizações), dentro do
  preço-alvo. ✅
- **Ação:** treinar os pesos do YOLO com imagens da frota (hoje é um modelo genérico de
  obra) e dimensionar a cota do Gemini. Essas duas coisas definem a margem em escala.
