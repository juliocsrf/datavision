"""Configuração central — tudo sobrescritível por variável de ambiente DV_*."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent          # backend/
PROJECT_DIR = BASE_DIR.parent                               # raiz do repo


def _carregar_env() -> None:
    """Carrega backend/.env (gitignored) sem depender de python-dotenv.
    Segredos ficam fora do código e do controle de versão."""
    env = BASE_DIR / ".env"
    if not env.exists():
        return
    for linha in env.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


_carregar_env()

DATA_DIR = Path(os.getenv("DV_DATA_DIR", PROJECT_DIR / "data"))
MEDIA_DIR = DATA_DIR / "media"
GRID_DIR = DATA_DIR / "grids"
DB_PATH = DATA_DIR / "datavision.db"

# Banco: SQLite (dev, default) ou PostgreSQL em produção (recomendado para escala).
# Ex.: DV_DATABASE_URL=postgresql+psycopg://user:senha@host:5432/datavision
DATABASE_URL = (os.getenv("DV_DATABASE_URL") or os.getenv("DATABASE_URL")
                or f"sqlite:///{DB_PATH}")

# Seguro por padrão: DEV_MODE relaxa só a aquisição de mídia (file://, http) e é
# usado pelo simulador. NUNCA abre a autenticação do portal (isso é sempre exigido).
DEV_MODE = os.getenv("DV_DEV_MODE", "false").lower() == "true"

# Seed do tenant demo (credenciais conhecidas) — só em dev por padrão. Em produção
# deixe desligado (DV_SEED_DEMO=false) para não criar credenciais previsíveis.
SEED_DEMO = os.getenv("DV_SEED_DEMO", "true" if DEV_MODE else "false").lower() == "true"

# Superadmin da plataforma (painel de gestão): criado/promovido no boot quando
# definidos. Em dev (SEED_DEMO) um superadmin demo é criado automaticamente.
SUPERADMIN_EMAIL = os.getenv("DV_SUPERADMIN_EMAIL", "").strip().lower()
SUPERADMIN_PASSWORD = os.getenv("DV_SUPERADMIN_PASSWORD", "")

# --- Autenticação (login/cadastro de empresa) ---
# Segredo para assinar os tokens de sessão. OBRIGATÓRIO em produção (defina um valor
# forte e estável); sem ele, os tokens não sobrevivem a reinício e ficam previsíveis.
AUTH_SECRET = os.getenv("DV_AUTH_SECRET", "dev-inseguro-troque-em-producao" if DEV_MODE else "")
AUTH_TOKEN_TTL_H = int(os.getenv("DV_AUTH_TOKEN_TTL_H", "168"))   # validade do token (h)

# --- Monitoramento / observabilidade ---
# /metrics (Prometheus) — se um token for definido, exige ?token= ou header p/ raspar.
METRICS_TOKEN = os.getenv("DV_METRICS_TOKEN", "")
# Worker considerado "parado" se a última varredura passou deste tempo.
MONITOR_WORKER_TIMEOUT_SEG = int(os.getenv("DV_MONITOR_WORKER_TIMEOUT_SEG", "30"))
# Caso "travado" em análise além deste tempo (sinal de saúde).
MONITOR_ANALISE_TRAVADA_MIN = int(os.getenv("DV_MONITOR_ANALISE_TRAVADA_MIN", "15"))

# O analisador simulado NUNCA decide por padrão: sem modelo real (VLM/YOLO),
# todo caso vai para revisão humana com aviso. Ligue só para demonstrações.
SIMULADO_DECIDE = os.getenv("DV_SIMULADO_DECIDE", "false").lower() == "true"

# Contrato YUV: ack ≤ 3 s → tudo assíncrono após persistir o bruto (US-01/T-01.3)
JANELA_DEDUPE_MIN_DEFAULT = int(os.getenv("DV_JANELA_DEDUPE_MIN", "10"))
TIMEOUT_MIDIA_SEG = int(os.getenv("DV_TIMEOUT_MIDIA_SEG", "120"))   # espera por mídia antes de analisar parcial
GRACE_MIDIA_SEG = int(os.getenv("DV_GRACE_MIDIA_SEG", "8"))         # espera curta por mais canais após a 1ª mídia
SWEEP_INTERVALO_SEG = float(os.getenv("DV_SWEEP_INTERVALO_SEG", "3"))

# YOLO próprio em nuvem (etapa 1 da análise) — serviço em yolo-service/, apontado por URL.
YOLO_URL = os.getenv("DV_YOLO_URL", "http://localhost:8400")
YOLO_CONF_MIN = float(os.getenv("DV_YOLO_CONF_MIN", "0.60"))
YOLO_TIMEOUT_SEG = float(os.getenv("DV_YOLO_TIMEOUT_SEG", "30"))

# --- Modelos VLM. Ordem de preferência: Gemini > Anthropic > simulado (dev). ---
# Gemini (Google) — barato e rápido, o VLM do blueprint de custo.
GEMINI_API_KEY = os.getenv("DV_GEMINI_API_KEY", os.getenv("GEMINI_API_KEY", ""))
GEMINI_MODEL = os.getenv("DV_GEMINI_MODEL", "gemini-flash-latest")
GEMINI_PRECO_IN_USD_MTOK = float(os.getenv("DV_GEMINI_PRECO_IN_USD_MTOK", "0.10"))
GEMINI_PRECO_OUT_USD_MTOK = float(os.getenv("DV_GEMINI_PRECO_OUT_USD_MTOK", "0.40"))

# Anthropic (fallback/alternativa).
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
VLM_MODEL = os.getenv("DV_VLM_MODEL", "claude-haiku-4-5-20251001")
VLM_MAX_TOKENS = int(os.getenv("DV_VLM_MAX_TOKENS", "1024"))
VLM_PRECO_IN_USD_MTOK = float(os.getenv("DV_VLM_PRECO_IN_USD_MTOK", "1.00"))
VLM_PRECO_OUT_USD_MTOK = float(os.getenv("DV_VLM_PRECO_OUT_USD_MTOK", "5.00"))
USD_BRL = float(os.getenv("DV_USD_BRL", "5.50"))

GRID_MAX_LADO_PX = 1568   # limite ótimo de resolução p/ visão (US-06)
FRAMES_DEFAULT = 4

# Amostragem temporal: 1 frame por segundo cobre todos os instantes do clipe
# (essencial para sonolência — um olho fechado de 1–2 s não pode escapar).
FPS_AMOSTRAGEM = float(os.getenv("DV_FPS_AMOSTRAGEM", "1.0"))
# Janela central: a câmera DMS centra o clipe no evento → a infração fica perto do meio.
# Pegamos uma janela fixa em torno do meio (metade antes, metade depois): custo travado
# em 1 grade e foco no momento do evento. 0 desliga (usa o vídeo inteiro).
FRAMES_JANELA = int(os.getenv("DV_FRAMES_JANELA", "14"))       # 7 antes + 7 depois do meio
GRID_MAX_FRAMES = int(os.getenv("DV_GRID_MAX_FRAMES", "16"))   # até 4×4 por grade
MAX_GRADES = int(os.getenv("DV_MAX_GRADES", "3"))              # teto de grades enviadas ao VLM (custo)
FRAMES_MAX_TOTAL = int(os.getenv("DV_FRAMES_MAX_TOTAL", "60")) # teto absoluto de frames extraídos

# A análise usa VÍDEO; imagens do Data Push são descartadas na ingestão (nem
# baixam) e a análise espera o vídeo chegar. Desligue só para dev/simulador.
SOMENTE_VIDEO = os.getenv("DV_SOMENTE_VIDEO", "true").lower() == "true"
# O vídeo que destrava (e alimenta) a análise é o da DMS — câmera interna do
# motorista. O CANAL da DMS varia por modelo: JC450=3 · JC371/JC400*/JC181=2.
# Frontal não entra na análise (nem destrava). Sobrescritível por env:
#   DV_DMS_CANAIS="jc450:3,jc400:2,jc371:2,jc181:2,jc200:2"
EXIGE_VIDEO_DMS = os.getenv("DV_EXIGE_VIDEO_DMS", "true").lower() == "true"


def _dms_canais() -> dict[str, int]:
    base = {"jc450": 3, "jc400": 2, "jc371": 2, "jc181": 2, "jc200": 2}
    for par in os.getenv("DV_DMS_CANAIS", "").split(","):
        if ":" in par:
            k, _, v = par.partition(":")
            try:
                base[k.strip().lower()] = int(v)
            except ValueError:
                pass
    return base


DMS_CANAL_POR_MODELO = _dms_canais()
# Marcadores de face vindos do nome EVENT_: I=interna(DMS) · F=frontal
CANAL_MARCADOR_DMS = 99
CANAL_MARCADOR_FRONTAL = 98


def canal_dms_do_modelo(camera_model: str | None) -> int:
    m = (camera_model or "").lower()
    for chave, canal in DMS_CANAL_POR_MODELO.items():
        if m.startswith(chave):
            return canal
    return 2

# Aquisição de mídia — proteção SSRF + custo (a URL vem de fora):
# localhost/127.0.0.1 só entram na allowlist em DEV (simulador). Em produção o
# default é estritamente os hosts públicos da YUV/CDN.
MEDIA_MAX_MB = int(os.getenv("DV_MEDIA_MAX_MB", "50"))
_MEDIA_HOSTS_DEFAULT = "cloudfront.net,oraclecloud.com,yuv.com.br" + (
    ",localhost,127.0.0.1" if DEV_MODE else "")
MEDIA_HOSTS_PERMITIDOS = [h.strip() for h in os.getenv(
    "DV_MEDIA_HOSTS", _MEDIA_HOSTS_DEFAULT).split(",") if h.strip()]

# Aprendizado contínuo: a cada X revisões humanas, nova versão do modelo em shadow.
RETREINO_APOS = int(os.getenv("DV_RETREINO_APOS", "25"))
RETREINO_EXEMPLOS = int(os.getenv("DV_RETREINO_EXEMPLOS", "6"))

# Sonolência: nº de frames CONSECUTIVOS de olhos fechados (a 1 fps ≈ segundos) para
# confirmar microssono. 3 = evita confundir com piscada pesada; suba para ser ainda
# mais conservador. E o mínimo de frames fechados no total para sequer escalar ao VLM.
MICROSSONO_FRAMES = int(os.getenv("DV_MICROSSONO_FRAMES", "3"))
SONOLENCIA_MIN_FECHADOS = int(os.getenv("DV_SONOLENCIA_MIN_FECHADOS", "2"))

# Retenção: vídeo original só vira evidência quando interessa (custo + LGPD).
#   alerta = mantém mídia de confirmados e incertos; descarta a de rejeitados
#   sempre = mantém tudo · nunca = descarta tudo após derivar frames/grade
RETER_VIDEO = os.getenv("DV_RETER_VIDEO", "alerta")

# --- Automações de saída (US-17): detecção → fluxo do cliente (n8n/Make/Zapier). ---
AUTOMACAO_TIMEOUT_SEG = float(os.getenv("DV_AUTOMACAO_TIMEOUT_SEG", "15"))
AUTOMACAO_MAX_TENTATIVAS = int(os.getenv("DV_AUTOMACAO_MAX_TENTATIVAS", "5"))
AUTOMACAO_BACKOFF_BASE_SEG = int(os.getenv("DV_AUTOMACAO_BACKOFF_BASE_SEG", "5"))
AUTOMACAO_LOTE = int(os.getenv("DV_AUTOMACAO_LOTE", "20"))     # entregas processadas por varredura
# Anti-SSRF: por padrão o destino do webhook precisa ser público (bloqueia IP
# privado/loopback/reservado). Seguro por padrão — NÃO herda o DV_DEV_MODE (que
# vem 'true'). Para apontar um n8n auto-hospedado em rede privada durante o
# desenvolvimento, ligue explicitamente DV_AUTOMACAO_PERMITIR_HOST_PRIVADO=true.
AUTOMACAO_PERMITIR_HOST_PRIVADO = os.getenv(
    "DV_AUTOMACAO_PERMITIR_HOST_PRIVADO", "false").lower() == "true"
# Base pública do portal para montar URLs de evidência no evento (opcional).
PORTAL_BASE_URL = os.getenv("DV_PORTAL_BASE_URL", "").rstrip("/")
# Correlação /occurrence ↔ caso (retorno da tratativa à YUV): não há chave
# compartilhada com o pushAlarm, então casamos por IMEI + janela de tempo.
OCCURRENCE_MATCH_TOLERANCIA_SEG = int(os.getenv("DV_OCCURRENCE_TOLERANCIA_SEG", "600"))

# E-mail (conector nativo): sem SMTP configurado a notificação é registrada, não enviada.
SMTP_HOST = os.getenv("DV_SMTP_HOST", "")
SMTP_PORT = int(os.getenv("DV_SMTP_PORT", "587"))
SMTP_USER = os.getenv("DV_SMTP_USER", "")
SMTP_PASS = os.getenv("DV_SMTP_PASS", "")
SMTP_FROM = os.getenv("DV_SMTP_FROM", "datavision@localhost")
SMTP_TLS = os.getenv("DV_SMTP_TLS", "true").lower() == "true"

# --------------------------------------------------------------------------- #
#  Integração segura: entrada (YUV → DataVision) e retorno (DataVision → cliente/YUV)
# --------------------------------------------------------------------------- #
# Base pública deste serviço — monta amostra_url/links nos payloads de saída.
BASE_PUBLICA = os.getenv("DV_BASE_PUBLICA", "http://localhost:8000")

# Entrada: assinatura HMAC opcional além da webhook_key na URL (defense-in-depth).
WEBHOOK_MAX_BODY_MB = int(os.getenv("DV_WEBHOOK_MAX_BODY_MB", "8"))
WEBHOOK_SIG_TOLERANCIA_SEG = int(os.getenv("DV_WEBHOOK_SIG_TOLERANCIA_SEG", "300"))
# Se true, todo tenant precisa de webhook_secret e assinatura válida (recusa sem ela).
WEBHOOK_EXIGE_ASSINATURA = os.getenv("DV_WEBHOOK_EXIGE_ASSINATURA", "false").lower() == "true"

# Retorno: callback assinado ao sistema do cliente/YUV, com retry/backoff exponencial.
RESULTADO_CALLBACK_TIMEOUT_SEG = float(os.getenv("DV_RESULTADO_CALLBACK_TIMEOUT_SEG", "15"))
RESULTADO_CALLBACK_MAX_TENTATIVAS = int(os.getenv("DV_RESULTADO_CALLBACK_MAX_TENTATIVAS", "6"))
RESULTADO_CALLBACK_BACKOFF_SEG = float(os.getenv("DV_RESULTADO_CALLBACK_BACKOFF_SEG", "30"))

# Amostra da análise: URL assinada e expirável (não vaza portal nem credencial da YUV).
AMOSTRA_TTL_SEG = int(os.getenv("DV_AMOSTRA_TTL_SEG", str(7 * 24 * 3600)))

# Criptografia. MASTER_KEY (idealmente Fernet urlsafe-b64 de 32 bytes) cifra os
# segredos em repouso; em produção venha de um cofre (OCI Vault/KMS). Sem ela, o
# modo dev deriva uma chave local e AVISA — nunca use assim em produção.
MASTER_KEY = os.getenv("DV_MASTER_KEY", "")
KEYS_DIR = DATA_DIR / "keys"          # par Ed25519 persistido (permissão 0600)
# Fallback p/ assinar tokens de amostra quando o tenant ainda não tem segredo próprio.
ASSINATURA_SEGREDO = os.getenv("DV_ASSINATURA_SEGREDO", "datavision-dev-troque-em-producao")

# Auditoria por amostragem: 1 a cada N eventos concluídos vai à revisão humana
# INDEPENDENTE do veredito automático — o humano audita e gera rótulo ground-truth
# (pega erros do próprio VLM/pré-filtro). 0 desliga.
AUDITORIA_AMOSTRA = int(os.getenv("DV_AUDITORIA_AMOSTRA", "20"))

# "VLM audita YOLO": ligado, o VLM revê TODAS as detecções (audita o pré-filtro grátis
# e gera destilação) — custa rodar sempre. Desligado (default), o VLM só entra no que o
# YOLO não resolve ("mata no YOLO"). O botão no portal sobrepõe por tenant (na política).
VLM_AUDITA_YOLO = os.getenv("DV_VLM_AUDITA_YOLO", "false").lower() == "true"


def ensure_dirs() -> None:
    for d in (DATA_DIR, MEDIA_DIR, GRID_DIR, KEYS_DIR):
        d.mkdir(parents=True, exist_ok=True)
