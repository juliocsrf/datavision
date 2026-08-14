# Retorno do resultado à YUV — contrato de callback (a implementar pela YUV)

> **Para o time da YUV.** Este documento especifica o endpoint que a **YUV precisa
> expor** para receber, de volta, o resultado da análise de IA da DataVision.
> A DataVision faz um `POST` HTTP com o resultado assim que termina de analisar o
> vídeo/alarme; a YUV recebe, valida a assinatura e faz o que precisar (dar
> tratativa à ocorrência, notificar, arquivar).

## Visão geral do ciclo

```
YUV ──(Data Push: pushAlarm + pushAlarmFile + /occurrence)──▶ DataVision
                                                                  │  analisa (IA)
                                                                  │  gera dados de treino
DataVision ──(POST resultado, este contrato)──────────────────▶ YUV (endpoint novo)
```

- A DataVision **já consome** os Data Push da YUV (`/jc450/pushAlarm`,
  `/jc450/pushAlarmFile` e `/occurrence`).
- O **retorno** é o que falta do lado da YUV: um endpoint HTTP que receba o
  resultado. Este documento é o contrato desse endpoint.
- É **opt-in por cliente**: só dispara quando o cliente configura uma automação
  do tipo **YUV** no portal DataVision, apontando para a URL abaixo.

## O que a YUV precisa expor

| Item | Valor |
|---|---|
| Método | `POST` |
| URL | Livre (a YUV escolhe; ex.: `https://api.yuv.com.br/datavision/resultado`). É essa URL que o cliente cola no portal. |
| TLS | **HTTPS obrigatório** (a DataVision bloqueia destino não-HTTPS/privado em produção). |
| Content-Type | `application/json` |
| Resposta | `2xx` rápido (idealmente < 5 s). Qualquer não-2xx é tratado como falha e **re-tentado** com backoff. |

### Cabeçalhos enviados pela DataVision

| Cabeçalho | Descrição |
|---|---|
| `Content-Type` | `application/json` |
| `X-DataVision-Event` | `analise_concluida` (IA fechou) ou `revisao_humana` (analista decidiu) |
| `X-DataVision-Schema` | versão do contrato: `datavision.result.v1` |
| `X-DataVision-Signature` | `sha256=<hmac>` do corpo (quando há segredo configurado — **recomendado**) |
| cabeçalhos extras | os que o cliente configurar (ex.: `Authorization: Bearer <token da YUV>`) |

## Corpo (payload) — `datavision.result.v1`

```json
{
  "schema": "datavision.result.v1",
  "evento": "analise_concluida",
  "emitido_em": "2026-01-01T12:00:00Z",
  "occurrenceId": 154872,
  "resultado": {
    "veredito": "confirmado",
    "confianca": 0.97,
    "infracoes": ["Capacete de segurança"],
    "revisao": null,
    "itens": [
      { "deteccao": "capacete", "rotulo": "Capacete de segurança",
        "veredito": "infracao", "status": "confirmado", "confianca": 0.97,
        "evidencia": "motorista sem capacete no frame central" }
    ]
  },
  "veiculo": { "imei": "0000000000", "placa": "ABC1D23", "motorista": "Fulano", "driverId": 102 },
  "caso": { "id": 123, "criado_em": "2026-01-01T11:59:30Z", "analisado_em": "2026-01-01T12:00:00Z" },
  "modelo": { "key": "prompt-epi", "versao": "v2" },
  "evidencias": {
    "grade": "https://portal-datavision/api/portal/casos/123/grade",
    "portal": "https://portal-datavision/portal/#caso/123"
  },
  "tratativa_sugerida": { "driverId": 102, "status": "withRisk", "observations": "DataVision: Capacete de segurança" }
}
```

### Dicionário de campos

| Campo | Tipo | Descrição |
|---|---|---|
| `schema` | string | Versão do contrato. A YUV deve rejeitar versões que não reconhece. |
| `evento` | string | `analise_concluida` \| `revisao_humana`. |
| `emitido_em` | string (ISO 8601, UTC) | Quando a DataVision emitiu o resultado. |
| `occurrenceId` | int \| null | ID da ocorrência da YUV (do `/occurrence`), correlacionado ao caso por IMEI + janela de tempo. **`null`** quando o Data Push `/occurrence` não está habilitado — nesse caso, correlacione por `veiculo.imei` + `caso.analisado_em`. |
| `resultado.veredito` | string | `confirmado` (infração) \| `rejeitado` (sem infração) \| `incerto` (revisão). |
| `resultado.confianca` | float | 0–1. |
| `resultado.infracoes` | string[] | Rótulos das infrações confirmadas. |
| `resultado.revisao` | string \| null | Decisão humana, se houve (`confirmado`/`rejeitado`). |
| `resultado.itens[]` | array | Por detecção: `deteccao`, `rotulo`, `veredito`, `status`, `confianca`, `evidencia`. |
| `veiculo` | obj | `imei`, `placa`, `motorista`, `driverId`. |
| `caso` | obj | `id` (chave estável na DataVision), `criado_em`, `analisado_em`. |
| `modelo` | obj | Modelo de IA que decidiu (`key`, `versao`). |
| `evidencias` | obj | `grade` (imagem dos keyframes) e `portal` (link do caso). Baixar a grade exige o header `X-Portal-Key` do cliente. |
| `tratativa_sugerida` | obj \| null | Pronto para a Tratativa da YUV (ver abaixo). `null` se o cliente não configurou o mapa de status. |

## Como amarrar à ocorrência e dar tratativa

1. **Correlação:** use `occurrenceId` quando presente. Se vier `null`, correlacione
   por `veiculo.imei` + `caso.analisado_em`/`resultado`.
2. **Tratativa automática (opcional):** o bloco `tratativa_sugerida` já vem no
   formato da API de Tratativa da YUV (`POST /occurrence/{occurrenceId}/handle`,
   ver [tratativa](tratativa-18873238e0.md)) — `{ driverId, status, observations }`.
   O `status` é mapeado pelo cliente (ex.: `confirmado → withRisk`). A YUV pode
   repassar direto para o `handle`, ou aplicar a própria regra.

## Verificação da assinatura (HMAC-SHA256)

Quando o cliente define um segredo, o corpo vem assinado. **Sempre verifique**
antes de confiar no conteúdo:

```js
import crypto from "crypto";
const esperado = "sha256=" + crypto
  .createHmac("sha256", SEGREDO_COMPARTILHADO)
  .update(corpoBruto)          // os bytes exatos recebidos, sem reserializar o JSON
  .digest("hex");
if (esperado !== req.headers["x-datavision-signature"]) return res.status(401).end();
```

## Entrega, retentativa e idempotência

- A DataVision entrega **fora do caminho da análise**, com **backoff exponencial**
  até esgotar as tentativas — então o mesmo resultado **pode chegar mais de uma vez**.
- Trate como **idempotente**: dedupe por (`caso.id` + `evento`) ou por `occurrenceId`.
- Responda `2xx` só depois de persistir/enfileirar do seu lado; se precisar de
  processamento longo, aceite e trate de forma assíncrona.
- Se `occurrenceId` chegar `null` numa primeira tentativa e a ocorrência for
  correlacionada depois, uma retentativa posterior pode trazer o `occurrenceId`
  preenchido.

## Como o cliente ativa (lado DataVision)

Portal → **Configuração → Automações → Nova → conector YUV**: cola a URL deste
endpoint, define o segredo (HMAC) e, opcionalmente, o mapa de status
(veredito → status da YUV) que preenche `tratativa_sugerida`. Ver
[automations.md](../automations.md).
