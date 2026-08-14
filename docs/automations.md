# Automações de saída — criar ações a partir das detecções

A DataVision detecta; o **seu fluxo** age. Quando um caso é tratado, o DataVision
envia um evento para o endpoint que você configurar — o nó **Webhook** do n8n, um
**Custom webhook** do Make, um **Catch Hook** do Zapier ou qualquer HTTP que aceite
`POST`. A partir daí você usa **qualquer conector** da sua plataforma (Slack,
WhatsApp, e-mail, planilha, ERP, banco de dados…) para criar o que quiser: abrir
chamado, notificar o gestor da frota, lançar a infração no sistema de RH, etc.

> A ideia: a DataVision não reimplementa centenas de conectores — ela **entrega o
> evento** e o n8n/Make/Zapier já trazem os conectores prontos.

## Saída adicional, não substituição

As automações são um canal **a mais**. O resultado continua indo para quem
acompanha o caso (o portal do cliente); as automações **somam** novas saídas
programáveis a partir da mesma detecção. Nada do fluxo existente muda.

Para **devolver o veredito à YUV** (fechar o ciclo na origem), use o conector
nativo **YUV (tratativa)** — descrito abaixo. Para devolver a qualquer outro
sistema, aponte uma automação `webhook` para o endpoint dele.

## Conector YUV (devolver o resultado à YUV)

Fecha o ciclo: a YUV manda o alarme/vídeo → o DataVision analisa → ao concluir,
**devolve o resultado à YUV** com um `POST` no endpoint de callback que **a YUV
expõe**. Como a YUV ainda não tem esse endpoint, o contrato completo (payload,
cabeçalhos, assinatura, idempotência) está em
**[yuv/result-callback.md](yuv/result-callback.md)** — é o que o time da YUV
implementa.

O `occurrenceId` da YUV vai **no corpo** para a YUV amarrar o resultado à
ocorrência. Ele vem do Data Push `/occurrence` (habilite-o apontando para
`POST /yuv/{sua-chave}/occurrence`) e é **correlacionado ao caso por IMEI +
janela de tempo** — o `gate_time` do caso dentro de `firstAlarmAt..lastAlarmAt`
da ocorrência (tolerância `DV_OCCURRENCE_TOLERANCIA_SEG`), pois não há chave
compartilhada com o `pushAlarm`. Sem o `/occurrence`, o `occurrenceId` vai `null`
e a YUV correlaciona por IMEI + horário.

Configuração da automação (conector **YUV**):

- **URL de callback** — o endpoint que a YUV expôs (ex.: `https://api.yuv.com.br/datavision/resultado`).
- **Autenticação** — via cabeçalho (ex.: `Authorization: Bearer <token>`), no campo de cabeçalhos.
- **Segredo (HMAC)** — recomendado; assina o corpo (a YUV valida).
- **Mapa de status** (opcional) — preenche o bloco `tratativa_sugerida` do payload
  (`confirmado → withRisk`, etc.), pronto para a Tratativa da YUV.
- **Observação** (opcional) — texto da tratativa sugerida, com variáveis
  `{infracoes}`, `{veredito}`, `{confianca}`, `{caso_id}`.
- **driverId padrão** (opcional) — reserva quando o caso não traz motorista.

A entrega tem **retentativa com backoff**; se a ocorrência for correlacionada
depois do enfileiramento, a retentativa já inclui o `occurrenceId` (o caso é
relido na hora da entrega).

## Onde configurar

Portal → **Configuração → Automações**. Cada automação tem:

- **Conector**: `Webhook` (n8n/Make/Zapier/HTTP) ou `E-mail`.
- **Destino**: a URL do webhook (ou os e-mails, no conector de e-mail).
- **Segredo** (opcional, recomendado): assina o corpo para você verificar a origem.
- **Cabeçalhos extras** (opcional): ex. `Authorization: Bearer …`.
- **Filtros** (tudo opcional; vazio = "todos"):
  - **Evento**: `analise_concluida` (IA fechou o veredito) · `revisao_humana` (analista decidiu).
  - **Veredito**: `confirmado` · `rejeitado` · `incerto`.
  - **Detecção**: capacete, óculos, cinto, celular, sonolência, distração, passageiro.
  - **Grupo** de veículos e **confiança mínima**.

Use **Testar** para disparar um evento de exemplo agora e **Entregas** para ver o
histórico (status, código HTTP, tentativas, erro).

## O evento (contrato)

`POST` com `Content-Type: application/json`. Forma estável:

```json
{
  "evento": "analise_concluida",
  "emitido_em": "2026-01-01T12:00:00Z",
  "tenant": { "id": 1 },
  "caso": {
    "id": 123,
    "veredito": "confirmado",
    "visibilidade": "feed",
    "confianca": 0.97,
    "deteccoes": ["capacete"],
    "infracoes": ["Capacete de segurança"],
    "revisao": null,
    "criado_em": "2026-01-01T11:59:30Z",
    "analisado_em": "2026-01-01T12:00:00Z"
  },
  "veiculo": {
    "imei": "0000000000",
    "placa": "ABC1D23",
    "motorista": "Fulano",
    "camera": "jc450",
    "grupo": "Carga / rodoviário"
  },
  "gps": { "lat": -25.4284, "lng": -49.2733, "velocidade": 42 },
  "itens": [
    { "deteccao": "capacete", "rotulo": "Capacete de segurança",
      "veredito": "infracao", "status": "confirmado", "confianca": 0.97,
      "evidencia": "…" }
  ],
  "modelo": { "key": "prompt-epi", "versao": "v2" },
  "custo_brl": 0.0012,
  "evidencias": {
    "grade": "/api/portal/casos/123/grade",
    "portal": "/portal/#caso/123"
  }
}
```

As URLs em `evidencias` exigem o header `X-Portal-Key` para baixar a imagem/grade
(configure a chave do portal no seu fluxo). Defina `DV_PORTAL_BASE_URL` para que
elas saiam absolutas (`https://seu-dominio/…`).

## Verificar a assinatura (HMAC)

Se você definir um **segredo**, o corpo vem assinado no header:

```
X-DataVision-Signature: sha256=<hmac_sha256_do_corpo_com_o_segredo>
X-DataVision-Event: analise_concluida
```

Confira antes de confiar no payload (exemplo em Node, dentro de um Function node do n8n):

```js
import crypto from "crypto";
const assinatura = "sha256=" + crypto
  .createHmac("sha256", SEGREDO)
  .update(corpoBrutoDaRequisicao)   // bytes exatos recebidos, sem reserializar
  .digest("hex");
if (assinatura !== headers["x-datavision-signature"]) throw new Error("assinatura inválida");
```

## Entrega e retentativa

- A entrega roda **fora** do caminho da análise (não atrasa o veredito).
- Falhas (timeout, 5xx, conexão) são reprocessadas com **backoff exponencial** até
  `DV_AUTOMACAO_MAX_TENTATIVAS` (padrão 5); depois a entrega fica `falhou`.
- Responda **2xx** rápido para confirmar o recebimento. Se você precisa de
  processamento longo, aceite o webhook e trate de forma assíncrona no seu fluxo.

## Segurança do destino (anti-SSRF)

O destino precisa ser **público e HTTPS** — IPs privados/loopback são bloqueados
por padrão (seguro por padrão, `DV_AUTOMACAO_PERMITIR_HOST_PRIVADO=false`). Para
n8n **auto-hospedado em rede privada** (inclusive testes locais), ligue
`DV_AUTOMACAO_PERMITIR_HOST_PRIVADO=true` explicitamente.

## Receita rápida no n8n

1. Crie um workflow, adicione o nó **Webhook** (método `POST`) e copie a **Production URL**.
2. Cole a URL no destino da automação; defina um segredo.
3. Adicione um nó **Function** para validar `X-DataVision-Signature` (acima).
4. Conecte o conector que quiser (Slack, Google Sheets, HTTP, e-mail…) usando os
   campos do evento (`caso.id`, `veiculo.placa`, `caso.infracoes`, `evidencias.portal`).
5. No portal, clique **Testar** e confirme que o evento chegou.
