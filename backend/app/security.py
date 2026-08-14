"""Assinatura HMAC de webhooks (entrada e retorno), tokens de amostra expiráveis,
geração de segredos e guarda anti-SSRF de saída. Todas as comparações de segredo
são em tempo constante (hmac.compare_digest) para não vazar informação por timing.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import socket
import time
from urllib.parse import urlparse

from . import config

# Cabeçalhos do contrato de assinatura (entrada e retorno)
CAB_ASSINATURA = "X-DV-Signature"            # HMAC-SHA256 (segredo compartilhado)
CAB_TIMESTAMP = "X-DV-Timestamp"             # epoch (s) — janela anti-replay
CAB_ED25519 = "X-DV-Signature-Ed25519"       # assinatura assimétrica (verifica com nossa pubkey)
CAB_EVENTO = "X-DV-Event"
CAB_ENTREGA = "X-DV-Delivery-Id"


def novo_segredo(nbytes: int = 32) -> str:
    """Segredo forte, URL-safe (para webhook_secret / callback_secret)."""
    return secrets.token_urlsafe(nbytes)


# --------------------------------------------------------------------------- #
#  HMAC-SHA256 sobre "{timestamp}." + corpo  (mesma convenção nos dois sentidos)
# --------------------------------------------------------------------------- #
def hmac_assinar(segredo: str, ts: int, corpo: bytes) -> str:
    mac = hmac.new(segredo.encode(), f"{ts}.".encode() + corpo, hashlib.sha256).hexdigest()
    return "sha256=" + mac


def hmac_valido(segredo: str | None, ts: str | None, corpo: bytes,
                assinatura: str | None, tolerancia: int) -> bool:
    if not segredo or not assinatura:
        return False
    try:
        ts_i = int(ts)
    except (TypeError, ValueError):
        return False
    if tolerancia and abs(int(time.time()) - ts_i) > tolerancia:
        return False                                  # replay antigo/futuro
    return hmac.compare_digest(hmac_assinar(segredo, ts_i, corpo), assinatura)


def igual_seguro(a: str | None, b: str | None) -> bool:
    return hmac.compare_digest((a or "").encode(), (b or "").encode())


# --------------------------------------------------------------------------- #
#  Token de amostra: a URL é pública, mas só serve com HMAC(caso_id, exp) válido
# --------------------------------------------------------------------------- #
def token_amostra(caso_id: int, exp: int, segredo: str | None) -> str:
    base = (segredo or config.ASSINATURA_SEGREDO).encode()
    return hmac.new(base, f"amostra.{caso_id}.{exp}".encode(), hashlib.sha256).hexdigest()[:40]


def token_amostra_valido(caso_id: int, exp: int, token: str | None, segredo: str | None) -> bool:
    if exp < int(time.time()):
        return False                                  # expirou
    return hmac.compare_digest(token_amostra(caso_id, exp, segredo), token or "")


# --------------------------------------------------------------------------- #
#  SSRF de saída: o callback é configurado pelo cliente, mas nunca sai p/ IP interno
# --------------------------------------------------------------------------- #
def validar_url_saida(url: str) -> str:
    p = urlparse(url)
    if p.scheme != "https" and not (config.DEV_MODE and p.scheme == "http"):
        raise ValueError("o callback precisa ser HTTPS")
    host = (p.hostname or "").lower()
    if not host:
        raise ValueError("callback sem host")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise ValueError(f"host do callback não resolve: {host}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        loopback_ok = config.DEV_MODE and host in ("localhost", "127.0.0.1")
        if not loopback_ok and (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved):
            raise ValueError("callback resolve para IP privado/reservado")
    return f"{p.scheme}://{host}"


def host_de(url: str | None) -> str:
    try:
        return (urlparse(url or "").hostname or "")[:160]
    except Exception:                                 # noqa: BLE001
        return ""
