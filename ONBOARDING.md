# DataVision — Guia de Handover

> **Para quem está assumindo o projeto.** Este guia passa a ideia, a arquitetura, como rodar
> em 15 minutos e onde está cada coisa (código, modelos treinados, datasets, credenciais).
> Dono anterior: João Gomes (Jimi IoT Brasil). Repo privado: `github.com/jmgomespr-blip/datavision`.

## 1. A ideia em um parágrafo

A **DataVision** é um SaaS B2B de **reanálise de videotelemetria**: recebe alerta + vídeo das
câmeras veiculares via **Data Push da YUV Cloud** (webhook), **reanalisa com IA própria** e
mostra o resultado num portal multi-tenant — apontando inclusive **falso alerta do equipamento**
(a câmera alertou sonolência; a IA confirma ou desmente). O modelo de negócio: cobrança por
análise (veículo × modelo de detecção), com custo de IA caindo ao longo do tempo porque a IA
paga (VLM) **ensina** a IA grátis (destilação).

## 2. As 3 IAs (conceito central)

| Camada | O que é | De quem | Como melhora |
|---|---|---|---|
| **1ª análise** | YOLO próprio (yolo11n + fine-tunes) + MediaPipe facial (EAR/PERCLOS/pose) — roda em `yolo-service/`, grátis | **Nossa** | Botão **"Retreinar tudo"**: fine-tune YOLO com caixas do VLM + recalibração dos limiares faciais |
| **VLM** | Google **Gemini** (`gemini-flash-latest`), pago por chamada | Terceiro | Só o prompt/few-shot é retreinado (revisões humanas) |
| **VLM próprio** | *Não existe ainda* — **Fase 2**: modelo open-source (ex.: Qwen2.5-VL) numa GPU, fine-tunado com `handover/datasets/treino_vlm.jsonl` | — | Substituirá o Gemini por custo fixo |

**Fluxo de um evento:** pushAlarm (chega ANTES) → caso em **pré-fila** → pushAlarmFile (vídeo)
→ só o **vídeo DMS** (câmera interna; frontal = canal 1/marcador F é descartado) destrava →
pré-filtro grátis decide o que estiver dentro da faixa de confiança → **VLM só nos escalados**
(botão "VLM audita YOLO" liga revisão completa) → veredito por detecção ("detectado/não
detectado") → feed/revisão/auditoria → 1 a cada 20 vai a humano (auditoria) → rótulos humanos
retreinam as 3 pontas.

## 3. Rodar no Mac em 15 minutos

```bash
git clone git@github.com:jmgomespr-blip/datavision.git && cd datavision

# Backend (Python 3.14) — o script cria o venv e sobe na porta 8300
bash scripts/dev.sh

# yolo-service (Python 3.11! torch/mediapipe não têm wheel p/ 3.14)
cd yolo-service && /usr/local/bin/python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
DV_YOLO_WEIGHTS="yolo11n.pt,modelos/epi.pt,../handover/modelos/yolo-epi-v3-auto-best.pt" \
  DV_FACIAL=true .venv/bin/python -m uvicorn app:app --port 8400
```

- Portal: `http://localhost:8300/portal` — login dev `demo@datavision.local` / `datavision-demo`
  (superadmin: `admin@datavision.local` / `datavision-admin`).
- Guia de integração YUV: `http://localhost:8300/guia-integracao` (ou host `docs.localhost`).
- Testes: `cd backend && DV_DATA_DIR=/tmp/dvtest DV_GEMINI_API_KEY= ANTHROPIC_API_KEY= \
  DV_AUDITORIA_AMOSTRA=0 .venv/bin/python -m pytest` → **48/48**.
- Docker/Postgres (produção): `docs/DEPLOY.md` + `docker-compose.yml`.

### Segredos (NÃO estão no git — pedir ao João)
Criar `backend/.env` com: `DV_GEMINI_API_KEY` (conta própria do Google AI Studio serve),
`DV_MASTER_KEY` (cofre, cifra segredos em repouso), `DV_AUTH_SECRET`. Opcionais úteis:
`DV_AUDITORIA_AMOSTRA=20`, `DV_GRACE_MIDIA_SEG=45`, `DV_TIMEOUT_MIDIA_SEG=3600`,
`DV_BASE_PUBLICA=<url pública>`. ⚠️ O loader do .env NÃO aceita comentário na mesma linha.

## 4. Integração YUV (o coração)

1. **Entrada**: cadastre na YUV o webhook `https://<base>/yuv/{webhook_key}/jc450` + **token**
   (gerar em Portal → Integração → "Gerar token da YUV"; validado como Bearer/header/query).
2. O pushAlarm real traz `files[]` (nomes dos vídeos) → pré-registramos a mídia no caso.
   Formatos de arquivo: `{imei}_{label}_{tipo}_{seq}.ext` **e** `EVENT_{imei}_..._{I|F}_{cod}.ext`
   (I = câmera interna/DMS, F = frontal; parser em `backend/app/yuv_utils.py`).
3. **Grupos** (Portal → Grupos): cadastre IMEIs (+ canais liberados), escolha detecções e
   **quais alarmTypeId disparam análise** (tabela oficial 1-51 + extensões reais 54/75/76…).
   Toggle "Somente IMEIs cadastrados" evita processar a frota inteira da YUV.
4. **Retorno** (opcional): callback assinado (HMAC + Ed25519) com resultado + amostra —
   contrato em `docs/yuv/result-callback.md`; a YUV ainda precisa implementar o receptor.
5. Exposição local: `cloudflared tunnel --url http://localhost:8300` (URL muda a cada
   restart — atualizar na YUV e no `DV_BASE_PUBLICA`). Produção de verdade: deploy OCI.

## 5. O que está treinado e onde (pasta `handover/`)

- `modelos/yolo-epi-v3-auto-best.pt` — fine-tune YOLO (25 caixas do VLM: cinto/óculos/passageiro).
  **Honesto: overfit (sem split de validação)** — está em produção no catálogo mas o catálogo
  de detecções ainda usa o VLM para cinto/óculos; o detector amadurece com volume.
- `dataset-yolo/` — imagens + labels (formato Ultralytics) usados no fine-tune.
- `datasets/*.jsonl` — destilação (VLM corrige pré-filtro, com `box_2d`), rótulos humanos,
  weak-supervision do VLM (insumo da Fase 2). *Nota: os campos `frames` apontam paths locais
  da máquina anterior; os rótulos/caixas continuam válidos.*
- `registro-modelos.json` — as 25 versões (params faciais aprendidos do `facial-epi v3` em
  produção: ear_fechado 0.21, microssono 2 frames, perclos 0.30) + few-shot do `prompt-epi v7`.
- `politica-atual.json` — grupos/alarmes/flags como estão em produção (v23).

**Ciclo de retreino** (Portal → Modelos → "Retreinar tudo"): MediaPipe recalibra + YOLO
fine-tune em background + prompt novo → tudo nasce em **shadow** → promover manualmente
(guard-rail confirmável). ⚠️ Promover `yolo-epi` exige reiniciar o yolo-service com o novo
`best.pt` no `DV_YOLO_WEIGHTS` (o portal avisa o caminho).

## 6. Estado atual e decisões abertas

- **Validado com tráfego real da YUV** (centenas de eventos/dia): ingestão, pré-fila,
  análise, falso-alerta (achado: distração/sonolência do equipamento com ~100% de falso
  nas primeiras amostras — é o argumento de venda), Log YUV de recusados/ignorados.
- **Gasto Gemini até o handover: ~R$ 0,34 / 87 análises** (~R$ 0,004/vídeo).
- **Pendências conhecidas:** (1) frota atual é rodoviária — **remover capacete/óculos dos
  grupos** para o feed virar 100% comportamento (recomendado, decisão de negócio);
  (2) VLM próprio (Fase 2); (3) deploy OCI (runbook pronto — `docs/orcamento-deploy.html`);
  (4) volume p/ o detector de cinto decidir sozinho (~100+ caixas).

## 7. Checklist de transferência

- [ ] Acesso ao repo GitHub (convite) + `git clone`
- [ ] Receber do João: chave Gemini (ou criar), `DV_MASTER_KEY`, `DV_AUTH_SECRET`
- [ ] Rodar local (seção 3) e abrir o portal
- [ ] Ler `docs/ARCHITECTURE.md`, `docs/continuous-learning.md`, `docs/DEPLOY.md`, `docs/yuv/`
- [ ] Atualizar o cadastro do webhook na YUV para a SUA URL/token
- [ ] Cadastrar os IMEIs reais em Grupos (com canais) e revisar os alarmes vinculados
- [ ] Decidir: EPI fora dos grupos rodoviários? · Fase 2 (VLM próprio) · Deploy OCI
