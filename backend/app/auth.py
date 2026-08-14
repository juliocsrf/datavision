"""Autenticação do portal: senha (PBKDF2, stdlib) e token de sessão assinado.

Sem dependências externas — hashing e token usam só a biblioteca padrão. O token
é stateless (HMAC-SHA256 sobre `user_id:expiração`), então não há tabela de sessão
para consultar a cada request (importante sob carga alta)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from . import config

_PBKDF2_ITER = 200_000


# --------------------------------------------------------------------------- #
#  Senha
# --------------------------------------------------------------------------- #
def hash_senha(senha: str) -> str:
    if not senha or len(senha) < 8:
        raise ValueError("senha precisa de ao menos 8 caracteres")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt, _PBKDF2_ITER)
    return f"pbkdf2_sha256${_PBKDF2_ITER}${salt.hex()}${dk.hex()}"


def conferir_senha(senha: str, armazenado: str) -> bool:
    try:
        algo, iters, salt_hex, hash_hex = armazenado.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


# --------------------------------------------------------------------------- #
#  Token de sessão (stateless, assinado)
# --------------------------------------------------------------------------- #
def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(txt: str) -> bytes:
    return base64.urlsafe_b64decode(txt + "=" * (-len(txt) % 4))


def _segredo() -> bytes:
    if not config.AUTH_SECRET:
        raise RuntimeError("DV_AUTH_SECRET não configurado (obrigatório em produção)")
    return config.AUTH_SECRET.encode("utf-8")


def gerar_token(user_id: int, agora: float | None = None) -> str:
    exp = int((agora if agora is not None else time.time()) + config.AUTH_TOKEN_TTL_H * 3600)
    corpo = _b64(json.dumps({"uid": user_id, "exp": exp}).encode("utf-8"))
    assin = _b64(hmac.new(_segredo(), corpo.encode(), hashlib.sha256).digest())
    return f"{corpo}.{assin}"


def validar_token(token: str, agora: float | None = None) -> int | None:
    """Devolve o user_id se o token for válido e não expirado; senão None."""
    try:
        corpo, assin = token.split(".")
        esperado = _b64(hmac.new(_segredo(), corpo.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(assin, esperado):
            return None
        dados = json.loads(_unb64(corpo))
        if int(dados["exp"]) < int(agora if agora is not None else time.time()):
            return None
        return int(dados["uid"])
    except Exception:                                  # noqa: BLE001 — token malformado
        return None


# --------------------------------------------------------------------------- #
#  Token de evidência (URL assinada p/ a YUV baixar a grade sem chave do portal)
# --------------------------------------------------------------------------- #
def _assinar_evidencia(caso_id: int, exp: int) -> str:
    corpo = _b64(json.dumps({"cid": caso_id, "exp": exp}).encode("utf-8"))
    assin = _b64(hmac.new(_segredo(), ("ev:" + corpo).encode(), hashlib.sha256).digest())
    return f"{corpo}.{assin}"


def gerar_token_evidencia(caso_id: int, ttl_h: int = 720, agora: float | None = None) -> str:
    exp = int((agora if agora is not None else time.time()) + ttl_h * 3600)
    return _assinar_evidencia(caso_id, exp)


def validar_token_evidencia(token: str, agora: float | None = None) -> int | None:
    """Devolve o caso_id se o token de evidência for válido/não expirado; senão None."""
    try:
        corpo, assin = token.split(".")
        esperado = _b64(hmac.new(_segredo(), ("ev:" + corpo).encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(assin, esperado):
            return None
        dados = json.loads(_unb64(corpo))
        if int(dados["exp"]) < int(agora if agora is not None else time.time()):
            return None
        return int(dados["cid"])
    except Exception:                                  # noqa: BLE001
        return None


def gerar_token_midia(media_id: int, ttl_h: int = 24, agora: float | None = None) -> str:
    """URL assinada de mídia (portal usa em <img>/<video>, que não mandam headers)."""
    exp = int((agora if agora is not None else time.time()) + ttl_h * 3600)
    corpo = _b64(json.dumps({"mid": media_id, "exp": exp}).encode("utf-8"))
    assin = _b64(hmac.new(_segredo(), ("mv:" + corpo).encode(), hashlib.sha256).digest())
    return f"{corpo}.{assin}"


def validar_token_midia(token: str, agora: float | None = None) -> int | None:
    try:
        corpo, assin = token.split(".")
        esperado = _b64(hmac.new(_segredo(), ("mv:" + corpo).encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(assin, esperado):
            return None
        dados = json.loads(_unb64(corpo))
        if int(dados["exp"]) < int(agora if agora is not None else time.time()):
            return None
        return int(dados["mid"])
    except Exception:                                  # noqa: BLE001
        return None
