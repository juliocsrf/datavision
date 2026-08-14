"""Ambiente de teste: liga dev/seed demo e um segredo de auth antes de importar o app.
Os defaults de produção são seguros (sem seed demo, sem auto-login); os testes
precisam do tenant demo e de um segredo para exercitar login e endpoints."""
import os

os.environ.setdefault("DV_DEV_MODE", "true")
os.environ.setdefault("DV_SEED_DEMO", "true")
os.environ.setdefault("DV_AUTH_SECRET", "test-secret-conftest")
os.environ.setdefault("DV_AUTOMACAO_PERMITIR_HOST_PRIVADO", "true")
# Os testes/simulador usam IMAGENS como mídia; produção exige vídeo (DV_SOMENTE_VIDEO).
os.environ.setdefault("DV_SOMENTE_VIDEO", "false")
os.environ.setdefault("DV_EXIGE_VIDEO_DMS", "false")
# Worker rápido para os testes E2E (evita esperas de segundos).
os.environ.setdefault("DV_SWEEP_INTERVALO_SEG", "1")
# Todos os TestClient compartilham o IP "testclient" — sem isso o throttle de
# login/signup estoura na suíte completa.
os.environ.setdefault("DV_AUTH_THROTTLE_MAX", "10000")
os.environ.setdefault("DV_GRACE_MIDIA_SEG", "1")
os.environ.setdefault("DV_TIMEOUT_MIDIA_SEG", "20")
