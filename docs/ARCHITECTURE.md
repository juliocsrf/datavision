# Arquitetura da DataVision

Documento técnico do sistema. Complementa o blueprint de produto (`datavision-blueprint.html`) com o que foi de fato construído.

## Princípio

Fluxo principal em um sentido só: **YUV → analisa → mostra no portal**. A DataVision não envia comando ao veículo e (na v1) não baixa vídeo ativamente — começa quando a YUV chama o webhook com o alerta e a mídia. A única escrita de volta é **opt-in**: o conector de automação **YUV (retorno do resultado)** devolve o resultado à YUV, num callback que ela expõe, quando o cliente configura (ver camada 4b).

A partir do veredito há um ponto de saída deliberado: as **automações** (camada 4b), que empurram o evento do caso para o fluxo do cliente (n8n & cia.). Uma delas é o conector **YUV (retorno do resultado)**, que fecha o ciclo devolvendo o resultado à própria YUV — via um callback que a YUV expõe (contrato em [`yuv/result-callback.md`](yuv/result-callback.md)) — a única escrita de volta na YUV, e opt-in por automação.

## Camadas

```
┌── 0. Origem ──────────────────────────────────────────────┐
│  Câmera embarcada (JC450/JC400AD…) → YUV Cloud Services    │
└───────────────────────────────────────────────────────────┘
             │ Data Push (webhook JSON, ack ≤ 3 s)
┌── 1. Ingestão (borda pública) ────────────────────────────┐
│  /yuv/{tenant}/{modelo}/pushAlarm | pushAlarmFile          │
│  valida chave · grava payload bruto · idempotência · fila  │
└───────────────────────────────────────────────────────────┘
             │ assíncrono
┌── 2. Correlação & mídia ──────────────────────────────────┐
│  casa alarme↔mídia via alarmLabel · máquina de estados     │
│  do caso · dedupe por janela · baixa e re-hospeda a mídia  │
└───────────────────────────────────────────────────────────┘
             │ caso pronto
┌── 3. Análise (cadeia) ────────────────────────────────────┐
│  keyframes (grade N×N, seleção do melhor por janela)       │
│  Fase 1: YOLO próprio (nuvem, CPU) → decide os óbvios      │
│  Fase 2: VLM (Gemini/Claude) → reanalisa o que restar      │
└───────────────────────────────────────────────────────────┘
             │ veredito por item de EPI
┌── 4. Veredito & visibilidade ─────────────────────────────┐
│  confirmado → feed · rejeitado → suprimido · incerto → fila │
│  e-mail opcional por política                               │
└───────────────────────────────────────────────────────────┘
             │ evento do caso
┌── 4b. Automações de saída (US-17/US-18) ──────────────────┐
│  filtra (evento/veredito/detecção/grupo/confiança) →       │
│  monta evento JSON → assina (HMAC) → entrega com retry →   │
│  n8n · Make · Zapier · HTTP · e-mail · YUV (callback)      │
│  YUV: devolve o resultado no callback que a YUV expõe       │
└───────────────────────────────────────────────────────────┘
             │
┌── 5. Portal (React + shadcn) ─────────────────────────────┐
│  resultados · regras · grupos · automações · modelos ·      │
│  revisão · qualidade · auditoria                           │
│  revisão humana → rótulo → retreino contínuo (shadow)      │
└───────────────────────────────────────────────────────────┘
```

## A cadeia de análise (o núcleo)

Cada caso passa por **fases** registradas explicitamente (com custo e latência de cada uma — visível no portal):

1. **Keyframes** (`pipeline.py`) — o ffmpeg/PyAV extrai ~3× candidatos e escolhe o melhor frame por janela temporal, rejeitando borrado, preto e quase-duplicado (average-hash). Monta uma grade N×N com carimbo de tempo (N vem da política).

2. **Fase 1 — YOLO próprio** (`yolo-service/`, chamado por `analyzers.YoloEpiAnalyzer`) — roda em nuvem, analisa frame a frame e decide os itens em que tem confiança acima da faixa. O que ficar abaixo **escala** para a fase 2. Se o serviço não estiver no ar (sem pesos), todos os itens vão direto ao VLM — e isso fica registrado na fase.

3. **Fase 2 — VLM** (`GeminiEpiAnalyzer` / `VlmEpiAnalyzer`) — recebe a grade e devolve, por item de EPI, um JSON `{veredito, confianca, evidencia, frames, box_2d}`. O `box_2d` (normalizado 0–1000) é a **região onde a IA baseou o veredito** — o portal a desenha colorida sobre os frames (vermelho = infração, verde = conforme, âmbar = não visível).

O resultado consolidado vira **veredito do caso**, mapeado pelas faixas da política em `confirmado` / `rejeitado` / `incerto`.

### Sem modelo real, ninguém decide

Se não houver `DV_GEMINI_API_KEY` nem `ANTHROPIC_API_KEY` nem YOLO com pesos, o analisador **simulado** roda mas **não decide** — todo caso vai para revisão humana com aviso. É uma decisão de produto: melhor não dar veredito do que dar um veredito falso.

## Dados (SQLite no dev, PostgreSQL em produção)

Tabelas principais (`models.py`): `tenants` (empresa cliente da YUV — com `yuv_api_base`/`yuv_api_token` e `preco_analise_brl`), `users` (login por empresa), `usage_counters` (faturamento: análises por IMEI/mês), `raw_events` (payload bruto, idempotência), `casos`, `alarm_events`, `medias`, `occurrences` (ocorrências do `/occurrence`, com o `occurrenceId` para o retorno YUV), `policy_versions`, `model_versions` (com `tenant_id` — templates globais + versões aprendidas por empresa), `reviews`, `caso_timeline`, `audit`, `notifications`, `automations` (integrações de saída por tenant) e `automation_deliveries` (cada tentativa de entrega, com retry/backoff). Tudo carrega `tenant_id` (isolamento multi-tenant).

O caso guarda `results` (por item, com `box_2d`) e `fases` (a cadeia, com custo/latência por etapa) — é o que o portal renderiza.

## Multi-tenant, autenticação e faturamento

- **Empresa = tenant = cliente da YUV.** O cadastro (`/api/auth/signup`) cria a
  empresa, o usuário admin e a política default. A YUV tem vários clientes; cada um
  guarda a **própria conexão** (`yuv_api_base` + `yuv_api_token`) e recebe o Data Push
  numa `webhook_key` própria (`/yuv/<webhook_key>/…`).
- **Autenticação** (`auth.py`): senha PBKDF2 (stdlib) e **token de sessão stateless**
  (HMAC-SHA256 sobre `uid:exp`) — sem tabela de sessão a consultar por request. O
  portal aceita `Authorization: Bearer <token>` (login) ou `X-Portal-Key` (M2M);
  **nunca** injeta credencial automaticamente. `DV_AUTH_SECRET` assina os tokens.
- **Isolamento**: toda query carrega `tenant_id`; `ModelVersion` ganhou `tenant_id`
  para que os **few-shot aprendidos** (que podem conter dados do cliente) e a promoção
  de modelo fiquem **isolados por empresa** (templates globais têm `tenant_id` NULL).
- **Plano de plataforma (superadmin)**: o papel `superadmin` (env `DV_SUPERADMIN_*`
  ou demo em dev) acessa `/api/admin` e o painel **Administração**: cadastra empresas
  (com senha temporária), faz o setup, suspende/reativa e vê consumo/faturamento
  consolidado (com **previsto do mês**, pró-rata). **Governança de cobrança**: preços
  são definidos SÓ pela plataforma — o portal do cliente exibe o plano, não edita.
- **Faturamento — por VEÍCULO × MODELO (pós-processamento avulso)**: cada análise
  concluída incrementa `usage_counters (tenant, imei, ano_mes, modelo)` com **UPDATE
  atômico** (+ savepoint na 1ª inserção) — correto sob múltiplas réplicas. O `modelo`
  é o pacote de detecção coberto pelo caso (`dms`, `epi`, ou a key de um modelo
  personalizado; um caso DMS+EPI conta 1 análise em cada). Preço: `precos_modelo`
  (JSON por modelo) com fallback em `preco_analise_brl`. A aba **Faturamento** mostra
  o valor por modelo e por veículo. A dimensão `modelo` é aberta — **novos modelos
  entram na cobrança sem mudança de schema**.
- **Crescimento de modelos / aprendizado contínuo**: o catálogo `model_versions`
  comporta N modelos (templates globais `tenant_id NULL` + versões aprendidas por
  empresa), com retreino automático em *shadow* e promoção manual com guard-rail.
  Para uma nova detecção personalizada: registra-se no catálogo de detecções
  (`policy.DETECCOES_EPI` — chave, rótulo, `grupo` = key do modelo p/ cobrança,
  gatilhos e método do pré-filtro) e o pipeline, as regras por grupo de veículos,
  a medição e o aprendizado contínuo passam a valer para ela automaticamente.
- **Segurança por padrão**: `DV_DEV_MODE=false`, sem seed demo, login obrigatório,
  anti-SSRF ligado — ver [DEPLOY.md](DEPLOY.md).

## Contrato da YUV (o que impõe o design)

- **Ack ≤ 3 s ou o dado é perdido** (retry 10 min por 3 dias): ingestão valida o mínimo, grava bruto, enfileira e responde — nada processado inline.
- **Idempotência**: retransmissões chegam por dias; hash do payload evita caso duplicado.
- **Ordem não garantida**: a mídia pode chegar antes do alarme → correlação é máquina de estados.
- **Mídia efêmera**: URLs de terceiro; baixa na hora, re-hospeda, nunca serve URL externa.
- Detalhes e espelho da doc em [`docs/yuv/`](yuv/README.md).

## Segurança da aquisição de mídia (SSRF)

A URL da mídia vem de fora. Guardas em `pipeline._url_segura`: só HTTPS, allowlist de hosts (`DV_MEDIA_HOSTS`), sem redirects, bloqueio de IP privado/reservado, `HEAD` antes, teto de tamanho (`DV_MEDIA_MAX_MB`), e a URL **nunca** é logada inteira (pode conter credencial temporária).

## Automações de saída (camada 4b)

Módulo `automations.py`. Quando um caso é tratado (`pipeline.analisar_caso` → `analise_concluida`; `portal.decidir` → `revisao_humana`), o sistema **enfileira** uma entrega por automação que casa com os filtros — operação barata, só grava em `automation_deliveries` (status `pendente`). O worker do pipeline roda `automations.varrer_entregas` a cada varredura e faz a entrega HTTP fora do caminho crítico da análise, com **backoff exponencial** até `DV_AUTOMACAO_MAX_TENTATIVAS`.

- **Conector `webhook`** (n8n · Make · Zapier · HTTP genérico): `POST` do evento JSON. Com segredo, o corpo é assinado em `X-DataVision-Signature: sha256=<hmac>` (HMAC-SHA256) — o cliente verifica a autenticidade. Headers extras são configuráveis.
- **Conector `email`**: registra uma `Notification` e, se houver SMTP (`DV_SMTP_*`), envia; sem SMTP, apenas registra (v1).
- **Conector `yuv` (retorno do resultado)**: devolve o resultado à YUV com um `POST` no **endpoint de callback que a YUV expõe** (a YUV ainda não o tem — contrato em [`yuv/result-callback.md`](yuv/result-callback.md), schema `datavision.result.v1`). O corpo traz o resultado completo + o `occurrenceId` (do Data Push `/occurrence`, em `pipeline.processar_occurrence`, **correlacionado ao caso por IMEI + janela de tempo** — `DV_OCCURRENCE_TOLERANCIA_SEG` — pois não há chave compartilhada com o `pushAlarm`) + um bloco `tratativa_sugerida` opcional (veredito → `status` da YUV via `opcoes.status_map`) pronto para a Tratativa (`/occurrence/{id}/handle`). O caso é relido na entrega, então correlação tardia do `occurrenceId` entra nas retentativas.
- **Filtros por automação**: evento, veredito, detecção, grupo e confiança mínima. Vazio = "todos".
- **Anti-SSRF no destino**: como a URL é do cliente, `_validar_url_saida` bloqueia IP privado/loopback/link-local/reservado e exige HTTPS. **Seguro por padrão** (`DV_AUTOMACAO_PERMITIR_HOST_PRIVADO=false`, independente do `DV_DEV_MODE`); ligue explicitamente só para apontar um n8n auto-hospedado em rede privada. Resta a janela de DNS-rebinding (o httpx re-resolve no POST), mitigável pinando o IP resolvido — evolução futura, também aplicável a `pipeline._url_segura`.
- **Entrega isolada**: roda em worker próprio (`automations.worker_loop`), nunca no caminho da análise; um claim atômico por *lease* (`_reivindicar`) evita entrega duplicada com múltiplos processos e devolve a entrega à fila se o worker cair no meio.
- **Auditável**: cada tentativa fica em `automation_deliveries` (status, código HTTP, erro, nº de tentativas) e aparece no portal (aba Automações → Entregas). Contrato do evento e verificação da assinatura em [`automations.md`](automations.md).

## Custo e retenção

- **Custo por vídeo** ≈ R$ 0,001–0,002 no VLM (Gemini flash). O YOLO próprio, quando treinado, resolve os casos óbvios e reduz o escape ao VLM — é a alavanca de margem.
- **Retenção** (`DV_RETER_VIDEO`, default `alerta`): a YUV já guarda o vídeo; nós retemos os derivados (frames/grade) sempre e o **original** só como evidência de confirmados/incertos. Rejeitados descartam o original após a análise (custo + LGPD).

## Referência de nuvem (OCI)

Compartimento `datavision-prod`, VCN com sub-rede pública (API Gateway) e privada (workers, banco). Equivalências OCI ↔ AWS na aba Arquitetura do blueprint. Os workers do YOLO são ARM (VM.Standard.A1.Flex), sem IP público, acessando a mídia por Service Gateway.

## Variáveis de ambiente

| Variável | Efeito |
|---|---|
| `DV_GEMINI_API_KEY` | liga o VLM Gemini (via `backend/.env`, gitignored) |
| `DV_GEMINI_MODEL` | modelo Gemini (default `gemini-flash-latest`) |
| `ANTHROPIC_API_KEY` | alternativa: VLM Claude |
| `DV_YOLO_URL` | endpoint do YOLO próprio (default `http://localhost:8400`) |
| `DV_RETER_VIDEO` | `alerta` (default) · `sempre` · `nunca` |
| `DV_MEDIA_HOSTS` | allowlist de hosts de mídia (anti-SSRF) |
| `DV_RETREINO_APOS` | nº de revisões para disparar retreino automático (default 25) |
| `DV_SIMULADO_DECIDE` | `true` libera o simulado a decidir (só para demonstração) |
| `DV_AUTOMACAO_MAX_TENTATIVAS` | retentativas por entrega antes de marcar `falhou` (default 5) |
| `DV_AUTOMACAO_BACKOFF_BASE_SEG` | base do backoff exponencial entre tentativas (default 5) |
| `DV_AUTOMACAO_TIMEOUT_SEG` | timeout de cada entrega (default 15) |
| `DV_AUTOMACAO_PERMITIR_HOST_PRIVADO` | libera destino em IP privado (default `false` — seguro; ligue em dev p/ n8n local) |
| `DV_PORTAL_BASE_URL` | base pública do portal p/ montar URLs de evidência no evento |
| `DV_SMTP_HOST` … `DV_SMTP_FROM` | SMTP do conector de e-mail (sem isso, e-mail é só registrado) |
| `DV_OCCURRENCE_TOLERANCIA_SEG` | janela de correlação /occurrence ↔ caso p/ a tratativa YUV (default 600) |
| `DV_DEV_MODE` | `false` (default, seguro). `true` relaxa a aquisição de mídia (http/file://) |
| `DV_SEED_DEMO` | cria o tenant demo (default = DEV_MODE). Desligar em produção |
| `DV_AUTH_SECRET` | segredo p/ assinar tokens de sessão — **obrigatório em produção** |
| `DV_DATABASE_URL` | PostgreSQL em produção (default: SQLite dev) |

Lista completa e guia de produção em **[DEPLOY.md](DEPLOY.md)**.
