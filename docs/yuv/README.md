# Documentação YUV Cloud Services — espelho local

Snapshot de **2026-08-04** da documentação oficial em <https://docs.yuv.com.br/>. A doc é publicada via Apidog: cada página tem uma versão markdown acessível adicionando `.md` à URL, e o índice completo fica em `https://docs.yuv.com.br/llms.txt` (sitemap em `/sitemap.xml`).

Para atualizar o espelho, baixe novamente as páginas com `curl <url>.md`.

> **Exceção — não é espelho:** [`result-callback.md`](result-callback.md) é um
> documento **nosso** (não da YUV): o **contrato do endpoint que a YUV precisa
> implementar** para receber de volta o resultado da análise da DataVision. É a
> peça que fecha o ciclo `YUV → DataVision → YUV`.

## Digest da integração

- **Base URL da API:** `https://api.cloud-services.yuv.com.br`
- **Autenticação:** Bearer Token em todas as requisições (token emitido pelo gestor comercial YUV).
- **Data Push (webhook):** a YUV envia JSON (`content-type: application/json`) para a URL base configurada pelo gestor comercial. O receptor **deve responder HTTP 200 em ≤ 3 s**; sem resposta válida há novas tentativas **a cada 10 min por até 3 dias**, depois o dado é **descartado** → idempotência é obrigatória do nosso lado.
- **Rate limit (API):** Escrita & Controle 80 req/s · Leitura & Consulta 100 req/s · excedeu → `429` (usar backoff exponencial).
- **Correlação alarme ↔ mídia:** `pushAlarm` traz `alarmLabel` com vírgulas (`30,31,35,...`); o arquivo em `pushAlarmFile` chega com o mesmo label sem vírgulas embutido no nome (`{imei}_{alarmLabel}_{tipo}_{seq}.ext`). Remova as vírgulas e case os dois. Alarme e arquivos chegam **separados e sem ordem garantida**.
- **Mídia:** URLs de arquivo apontam para CloudFront da YUV — **baixar e re-hospedar imediatamente** (não linkar URL de terceiro no produto).
- **Download ativo (vídeo sob demanda):**
  1. `POST /download/request-file-list` (`deviceImei`, `channel`, `date`) → `requestId`
  2. Webhook `/{modelo}/pushFileList` devolve `resources[]` (`channel`, `beginTime`, `endTime`, `fileSize`, …)
  3. `POST /download/request-file` — **JC400:** `fileName` exato · **JC450/JC181/JC371:** `fileName` = `beginTime` + `channel` obrigatório → `requestId`
  4. Webhook `/pushFileDownloadRequest` devolve `url` + `downloadRequestId`
- **Ocorrências:** webhook `/occurrence` (occurrenceId, alarmType, severity, alarms[], driver) · tratativa via `POST /occurrence/{occurrenceId}/handle` (`driverId`, `status` ex.: `withRisk`, `observations`).
- **Comandos & streaming:** `POST /device/send-command` (síncrono) · `POST /device/open-streaming` → `urlRtmp/urlFlv/urlHls` · playback próprio.
- **Canais por modelo:** JC400A/P/D/AD = 1–2 · JC450/JC181/JC371 = 1–5 · F6N = 1–8.

## Arquivos

### Retorno do resultado (contrato nosso, a implementar pela YUV)
- [result-callback.md](result-callback.md) — endpoint que a YUV expõe p/ receber o resultado da análise (schema `datavision.result.v1`, HMAC, idempotência, `tratativa_sugerida`)

### Guia
- [Introdução](introdução-1026691m0.md) — funcionamento, base URL, auth, Data Push, rate limits
- [Referências](referências-1335233m0.md) — **51 tipos de alarme**, modelos de equipamento, firmwares, operadoras, canais

### Data Push (webhooks recebidos)
- [pushFileDownloadRequest](pushfiledownloadrequest-1031740m0.md) — arquivo solicitado ficou pronto (url + downloadRequestId)
- [occurrence](occurrence-1442592m0.md) — ocorrência gerada
- JC450: [pushAlarm](jc450pushalarm-1036419m0.md) · [pushAlarmFile](jc450pushalarmfile-1036444m0.md) · [pushFileList](jc450pushfilelist-1031718m0.md)
- JC400: [pushAlarm](jc400pushalarm-1031632m0.md) · [pushAlarmFile](jc400pushalarmfile-1031641m0.md)
- (JC181 e JC371 seguem o mesmo padrão do JC450 — páginas na doc oficial)

### API (chamadas que fazemos)
- [Requisitar lista de arquivos](requisitar-lista-de-arquivos-17094647e0.md) — `POST /download/request-file-list`
- [Requisitar arquivo](requisitar-arquivo-17097334e0.md) — `POST /download/request-file`
- [Obter alarmes](obter-alarmes-20496434e0.md) — histórico por IMEI (reconciliação)
- [Enviar comando](enviar-comando-17060229e0.md) — `POST /device/send-command`
- [Abrir streaming](abrir-streaming-17060619e0.md) — live (RTMP/FLV/HLS)
- [Playback streaming](streaming-21030605e0.md)
- [Tratativa de ocorrência](tratativa-18873238e0.md) — `POST /occurrence/{id}/handle`
- [Equipamentos — obter lista](obter-lista-19848705e0.md)
