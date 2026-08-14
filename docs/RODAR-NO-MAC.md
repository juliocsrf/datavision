# Rodar no seu Mac (para testar o sistema)

Dois caminhos. O **A (Docker)** é o mais fiel à produção; o **B (Python direto)**
é o mais rápido para desenvolvimento. Ambos terminam com o portal em
`http://localhost:8300/portal/`.

## Caminho A — Docker (recomendado) · **zero configuração**

Pré-requisito: [Docker Desktop para Mac](https://www.docker.com/products/docker-desktop/)
instalado **e aberto** (baleia no menu superior sem "starting").

```bash
git clone https://github.com/jmgomespr-blip/datavision.git
cd datavision
docker compose -f docker-compose.dev.yml up -d --build
```

Aguarde o build (alguns minutos na 1ª vez) e confira:

```bash
curl -s http://localhost:8300/health   # {"ok":true,...}
```

Abra **http://localhost:8300/portal/** → landing → **Entrar**:
- login demo: `demo@datavision.local` / `datavision-demo`
- ou **Cadastrar empresa** para criar a sua.

> O `docker-compose.dev.yml` é só para teste (segredos de dev embutidos, sem
> `.env`). Produção usa `docker-compose.yml` + `.env` (ver [DEPLOY.md](DEPLOY.md)).

Parar: `docker compose -f docker-compose.dev.yml down` (dados ficam; `down -v` apaga).

### "Não sobe" — reinstalar do zero

> Cole **uma linha por vez** (colar o bloco inteiro com comentários pode
> concatenar linhas e dar `syntax error` no bash).

```bash
cd datavision
git fetch origin
git reset --hard origin/main
git clean -fd
docker compose -f docker-compose.dev.yml down -v
docker compose -f docker-compose.dev.yml build --no-cache
docker compose -f docker-compose.dev.yml up -d
docker compose -f docker-compose.dev.yml logs -f app
```

O `reset --hard` + `clean -fd` descartam qualquer edição local (inclusive
conflitos de merge pela metade) e alinham exatamente com a `main` — é o
"reinstalar" do repositório. Alternativa total: apagar a pasta e clonar de novo.

| Erro na tela | Causa e solução |
|---|---|
| `Pulling is not possible because you have unmerged files` | O clone local tem um conflito antigo; o pull nunca completa e os arquivos novos não chegam. Sendo clone de teste: `git fetch origin && git reset --hard origin/main && git clean -fd` (descarta edições locais). |
| `no such file or directory: docker-compose.dev.yml` | O `git pull` não trouxe os arquivos novos (ver linha acima) — alinhe com `origin/main` e tente de novo. |
| `Cannot connect to the Docker daemon` | Docker Desktop não está aberto — rode `open -a Docker`, espere a baleia ficar estável (~30–60s), confirme com `docker info` e repita o `up`. |
| `env file .env not found` | Versão antiga do repo — rode `git pull` (o `.env` agora é opcional). |
| `docker-compose: command not found` / erro de `version` | Você está com o compose v1 antigo. Use `docker compose` (com espaço) do Docker Desktop atual. |
| `port is already allocated` (8300) | Outra coisa usa a porta: `lsof -i :8300` e encerre, ou troque a porta no compose (`"8301:8300"`). |
| Página em branco / API 401 | Limpe o site data do navegador (token velho) e recarregue. |
| Ainda travado | `docker compose -f docker-compose.dev.yml logs app | tail -50` e me mande a saída. |

## Caminho B — Python direto (sem Docker)

Pré-requisitos (uma vez):

```bash
# Homebrew (se não tiver): https://brew.sh
brew install python@3.11 ffmpeg      # ffmpeg = extração de keyframes
```

Rodar:

```bash
git clone https://github.com/jmgomespr-blip/datavision.git
cd datavision
bash scripts/dev.sh                  # cria o venv, instala deps e sobe em :8300
```

O `dev.sh` já liga o modo dev (tenant demo + segredo de teste). Abra
**http://localhost:8300/portal/** e entre com `demo@datavision.local` / `datavision-demo`.

> No Apple Silicon (M1/M2/M3) tudo roda nativo; nenhuma configuração extra.

## Testar o fluxo completo sem a YUV real

Em outro terminal, simule o Data Push (alarme + vídeo sintético):

```bash
backend/.venv/bin/python scripts/simular_yuv.py            # cenários de EPI/DMS
backend/.venv/bin/python scripts/simular_yuv.py --arquivo /caminho/video.mp4  # um vídeo seu
```

Em segundos os casos aparecem no portal (Resultados/Revisão). Para ver o
**retorno em endpoint**: crie uma automação (Configuração → Automações) apontando
para um webhook de teste (ex.: um fluxo n8n local ou https://webhook.site) e
clique **Testar**.

## O que conferir no teste

- **Landing** → login/cadastro de empresa.
- **Resultados**: casos com veredito, evidência e caixas de detecção.
- **Empresa & YUV**: URL de Data Push da sua empresa + conexão da API YUV.
- **Automações**: webhook assinado (HMAC), e-mail, retorno YUV; log de entregas.
- **Faturamento**: análises por IMEI no mês.
- **Monitoramento**: saúde dos workers, fila e log de acesso.
- `http://localhost:8300/metrics` (Prometheus) e `/health`.

## Problemas comuns

| Sintoma | Causa/solução |
|---|---|
| `login indisponível` no log | Falta `DV_AUTH_SECRET` — defina no `.env` (Docker) ou use o `dev.sh` (define sozinho). |
| Nenhum caso aparece ao simular | Confirme `DV_DEV_MODE=true` (o simulador usa mídia `file://`). |
| Todo caso vai para revisão | Esperado sem chave de IA (o simulado não decide). Defina `DV_GEMINI_API_KEY` p/ análise real. |
| Porta 8300 ocupada | `lsof -i :8300` e mate o processo, ou mude a porta no compose/dev.sh. |
