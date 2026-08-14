# Aprendizado contínuo

O modelo melhora sozinho com o uso, por **dois caminhos** que geram dados de treino:

1. **Destilação (automática, a cada análise)** — o VLM (professor caro) corrige o
   pré-filtro grátis (YOLO/MediaPipe). Toda análise vira comparação; as divergências
   viram exemplos de treino rotulados pelo VLM. **Sem humano no meio.**
2. **Revisão humana (rótulo forte)** — cada decisão do analista vira um rótulo; a
   cada X revisões, uma nova versão do `prompt-epi` nasce em *shadow*.

Implementação em [`backend/app/learning.py`](../backend/app/learning.py). Os dois
caminhos são disparados dentro do pipeline logo após o veredito (`pipeline.analisar_caso`
→ `registrar_distilacao`; `portal.decidir` → `apos_revisao`) e **antes** de acionar
as automações de saída — o resultado sai já com os dados de treino registrados.

## Destilação: o professor ensina o aluno grátis

```
   caso analisado ─► fases YOLO (aluno) + VLM (professor)
                              │
                 registrar_distilacao()  compara item a item
                              │
        concorda ─► sobe a confiança de deixar o modelo grátis decidir sozinho
        diverge  ─► exemplo rotulado pelo VLM  →  dataset/tenant_N/distilacao.jsonl
                              │
             massa suficiente ─► fine-tune do YOLO roda fora (ultralytics) ─► novo .pt
```

- **`registrar_distilacao`** — para cada detecção que o pré-filtro resolve (`yolo`/`facial`)
  e que o VLM viu, compara os vereditos. Concordância acumula métrica; divergência vira
  linha JSONL (frames + veredito do VLM) para retreinar o modelo grátis. É o que reduz o
  custo do VLM ao longo do tempo (a alavanca de margem).
- **`status_distilacao`** — quanto o modelo grátis já concorda com o VLM, por detecção
  (aba **Modelos** do portal). Quanto maior, menos o VLM é necessário.

## Revisão humana: o ciclo do rótulo forte

```
   caso incerto ─► fila de Revisão ─► analista corrige cada item de EPI
                                              │
                                    decisão + correções por item
                                              │
                         exportar_rotulo()  →  dataset/tenant_N/rotulos.jsonl
                                              │
                      contou X revisões novas? (DV_RETREINO_APOS, default 25)
                                              │  sim
                         retreinar_prompt_epi()  →  nova versão em SHADOW
                                              │
                       roda em paralelo, sem afetar o veredito de produção
                                              │
                    gestor compara no portal e promove (guard-rail) ─► produção
```

## O que cada peça faz

- **`exportar_rotulo`** — toda decisão de revisão vira uma linha JSONL com: os frames do caso, o veredito automático, o veredito humano corrigido por item, a evidência e o autor. É o dataset de treino do tenant.

- **`retreinar_prompt_epi`** — gera uma nova versão do `prompt-epi` em *shadow*. Prioriza os casos em que o modelo **errou** (os que ensinam) e embute os erros corrigidos como **exemplos calibradores** no prompt (few-shot). Totalmente automático.

- **`few_shot_do_modelo_ativo`** — a versão em produção carrega seus exemplos calibradores; o VLM os recebe em toda análise, então o aprendizado já vale assim que a versão é promovida.

- **`status_aprendizado`** — quantos rótulos existem, quantos desde o último treino, e se o limiar foi atingido. É o que a barra de progresso do portal mostra (aba **Modelos**).

## Dois tipos de modelo, dois caminhos de retreino

| Modelo | Como retreina |
|---|---|
| **`prompt-epi`** (VLM) | Automático: os exemplos corrigidos entram no prompt. Nova versão em shadow a cada X revisões. |
| **`yolo-epi`** (CV próprio) | Os frames + rótulos acumulam em `data/dataset/`. O fine-tune do YOLO roda fora (ultralytics) com essa massa; o novo `.pt` entra pelo `yolo-service`. Ver [yolo-service/README.md](../yolo-service/README.md). |

## Promoção é sempre manual

Retreinar **nunca** troca o modelo de produção sozinho. A nova versão nasce em *shadow*, roda em paralelo e só vai a produção quando o gestor promove no portal — com guard-rail (mínimo de execuções em shadow e precisão ≥ a versão atual). Aba **Modelos** → botão **Promover**.

## Configuração

| Variável | Default | Efeito |
|---|---|---|
| `DV_RETREINO_APOS` | 25 | revisões novas para disparar o retreino automático |
| `DV_RETREINO_EXEMPLOS` | 6 | máximo de exemplos calibradores embutidos no prompt |

Também dá para disparar o retreino manualmente: aba **Modelos** → **Retreinar agora** (`POST /api/portal/modelos/retreinar`).
