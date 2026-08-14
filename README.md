<div align="center">

# DataVision

**Computação visual em nuvem.**
IA de visão aplicada a vídeo — o mercado forte é **gestão de frotas**: análise do
**comportamento do motorista** (sonolência, distração, celular) e EPI, integrada à
YUV (plataforma parceira homologada).
Recebe o alerta + vídeo → analisa com IA → devolve a análise em endpoint + portal.

`FastAPI` · `Gemini / YOLO próprio` · `React + shadcn/ui` · `OCI (referência)`

</div>

---

A DataVision faz quatro coisas, bem feitas:

1. **Recebe** o alerta e o vídeo das câmeras embarcadas via **Data Push da YUV Cloud Services** (webhook, sem baixar da câmera).
2. **Analisa** o vídeo com um pipeline de IA em cadeia: **YOLO próprio em nuvem** (pré-filtro) → **VLM** (Gemini/Claude) reanalisa o que restar.
3. **Mostra o resultado no portal**: infração confirmada com evidência e caixas de detecção, rejeitado suprimido (auditável) ou incerto para revisão humana.
4. **Aciona o fluxo do cliente**: cada detecção tratada dispara uma **automação** — um evento assinado para o n8n, Make, Zapier ou qualquer HTTP (e e-mail), para o cliente criar ações a partir da detecção com **qualquer conector** — ou **devolve o resultado à própria YUV** (tratativa da ocorrência), fechando o ciclo.

O primeiro módulo é **detecção de EPI**: capacete de segurança, óculos de segurança e cinto de segurança. O cliente cria as regras de negócio e gerencia os modelos de IA no próprio portal, sem deploy.

**Multi-tenant / SaaS:** cada **empresa** (cliente da YUV) faz login, cadastra a
**conexão da própria API YUV** e é cobrada por **pós-processamento avulso** —
faturamento por **IMEI × análises no mês**. Login/cadastro, isolamento de dados por
empresa e faturamento estão no portal. Deploy em **[docs/DEPLOY.md](docs/DEPLOY.md)**.

## Como rodar

Pré-requisitos: Python 3.11+, Node 20+ (só para reconstruir o portal).

```bash
# 1. backend (cria o venv na 1ª vez, sobe em http://localhost:8300)
bash scripts/dev.sh
```

Abra **http://localhost:8300/portal/**. O `dev.sh` liga o modo dev e provisiona o
tenant demo — entre com **`demo@datavision.local` / `datavision-demo`**, ou
**Cadastrar empresa** para criar uma nova. (Em produção os defaults são seguros: sem
demo e login obrigatório — ver **[docs/DEPLOY.md](docs/DEPLOY.md)**.)

Para ver o fluxo completo sem a YUV real, simule o Data Push em outro terminal:

```bash
backend/.venv/bin/python scripts/simular_yuv.py
```

Ele envia cenários de EPI (`pushAlarm` + `pushAlarmFile` no formato documentado) com cenas sintéticas de cabine; em segundos os casos aparecem no portal. Para analisar um vídeo real:

```bash
backend/.venv/bin/python scripts/simular_yuv.py --arquivo /caminho/para/video.mp4
```

### Ligar o VLM real (Gemini)

Sem chave, o sistema usa um analisador **simulado que não decide** — todo caso vai para revisão humana (para nunca dar um veredito falso). Com uma chave, a análise é real:

```bash
echo "DV_GEMINI_API_KEY=sua-chave" >> backend/.env   # Google AI Studio
# ou ANTHROPIC_API_KEY=... para usar Claude
```

Custo observado: **~R$ 0,001–0,002 por vídeo** com `gemini-flash-latest`.

### Reconstruir o portal (após mexer no frontend)

```bash
cd frontend && npm install && npm run build
```

## Arquitetura em uma olhada

```
Câmera → YUV Cloud → [Data Push webhook] → DataVision
                                              │
   ingestão (ack ≤ 3s) → correlação alarme↔mídia → keyframes (grade N×N)
                                              │
              ┌───────────── cadeia de análise ─────────────┐
              │  Fase 1: YOLO próprio (nuvem, CPU)           │  ← decide os óbvios
              │  Fase 2: VLM (Gemini/Claude) reanalisa       │  ← o que restar
              └──────────────────────────────────────────────┘
                                              │
        veredito → { confirmado → feed · rejeitado → auditoria · incerto → revisão }
                                              │
                    revisão humana → rótulo → retreino automático (shadow)
```

Detalhes em **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## Estrutura do repositório

| Pasta | O que é |
|---|---|
| [`backend/`](backend/README.md) | FastAPI: ingestão Data Push, pipeline de análise, portal (API + build do frontend). |
| [`frontend/`](frontend/README.md) | Portal do cliente em React + Tailwind + shadcn/ui (build vai para `backend/app/static/portal/`). |
| [`yolo-service/`](yolo-service/README.md) | O YOLO próprio: serviço de inferência independente, pronto para container em nuvem. |
| [`scripts/`](scripts/) | `dev.sh` (sobe o backend) e `simular_yuv.py` (simula o Data Push da YUV). |
| [`docs/`](docs/) | Blueprint, arquitetura, design system, integração YUV, aprendizado contínuo. |
| `datavision-blueprint.html` | Blueprint de produto (visão, backlog, arquitetura, tasks, mockups) — abra no navegador. |

## Documentação

- **[docs/RODAR-NO-MAC.md](docs/RODAR-NO-MAC.md)** — rodar no seu Mac para testar (Docker ou Python direto).
- **[docs/DEPLOY.md](docs/DEPLOY.md)** — guia de produção (devops): variáveis, segredos, PostgreSQL, escala, checklist.
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — o sistema por dentro: fases, dados, multi-tenant, custo.
- **[docs/automations.md](docs/automations.md)** — automações de saída: conectar detecções ao n8n/Make/Zapier, e-mail e YUV; contrato do evento e assinatura.
- **[docs/yuv/result-callback.md](docs/yuv/result-callback.md)** — contrato do retorno do resultado à YUV (endpoint que a YUV implementa).
- **[docs/continuous-learning.md](docs/continuous-learning.md)** — dados de treino: destilação (a cada análise) + revisão → rótulo → retreino.
- **[docs/design-system.md](docs/design-system.md)** — identidade visual (cores, tipografia, componentes).
- **[docs/yuv/](docs/yuv/README.md)** — espelho da documentação da YUV + digest da integração.

## O ciclo completo

```
YUV ─(alarme + vídeo + /occurrence)─▶ DataVision ─▶ analisa (YOLO→VLM) ─▶ veredito
                                                        │
                          ┌─────────────────────────────┼─────────────────────────────┐
                          ▼                             ▼                              ▼
                 dados de treino              resultado no portal            automações de saída
             (destilação + rótulos)        (evidência, revisão)      (n8n/Make/Zapier/HTTP · e-mail · YUV)
                                                                                  │
                                                                    YUV recebe o resultado de volta
```

## Status

MVP funcional: recebe Data Push, correlaciona (alarme↔mídia e ocorrência↔caso), analisa EPI com Gemini real, mostra no portal com caixas de detecção, custo/latência por fase, revisão humana, retreino contínuo (destilação + rótulos) e **automações de saída** (n8n/Make/Zapier/HTTP, e-mail e retorno à YUV). Próximos passos: treinar os pesos do YOLO próprio (reduz o custo do VLM), a YUV implementar o [callback de resultado](docs/yuv/result-callback.md) e confirmar o contrato de acesso à mídia.
