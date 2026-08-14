"""Criptografia da plataforma — a camada de segurança de mais alto nível.

Dois usos:
  1) Segredos em repouso (webhook/callback) cifrados com AEAD (Fernet = AES-128-CBC
     + HMAC-SHA256). A master key vem de DV_MASTER_KEY (em produção, de um cofre:
     OCI Vault/KMS). Guardamos no banco só o texto cifrado — nunca o segredo cru.
  2) Assinatura assimétrica Ed25519 dos retornos: o receptor (YUV/cliente) verifica
     com a NOSSA chave pública, sem precisar compartilhar segredo. A chave privada
     nunca sai do servidor (arquivo 0600, fora do versionamento).

Degrada com elegância: sem a lib `cryptography`, os segredos ficam com prefixo claro
`plain:` e o Ed25519 fica indisponível (o HMAC continua). O status é exposto no
/health e nos docs para não haver falsa sensação de segurança.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
from pathlib import Path

from . import config

log = logging.getLogger("datavision.crypto")

try:
    from cryptography.fernet import Fernet, InvalidToken
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    DISPONIVEL = True
except Exception:                                     # noqa: BLE001
    DISPONIVEL = False
    log.warning("lib 'cryptography' ausente — cifragem em repouso e Ed25519 desativados "
                "(HMAC segue ativo). Instale 'cryptography' para segurança de produção.")


# --------------------------------------------------------------------------- #
#  Segredos em repouso (AEAD autenticado)
# --------------------------------------------------------------------------- #
def _fernet():
    if not DISPONIVEL:
        return None
    chave = config.MASTER_KEY
    if not chave:
        if not config.DEV_MODE:
            raise RuntimeError("DV_MASTER_KEY é obrigatória em produção (cofre/KMS)")
        semente = hashlib.sha256(f"datavision-dev::{config.PROJECT_DIR}".encode()).digest()
        chave = base64.urlsafe_b64encode(semente).decode()
        log.warning("DV_MASTER_KEY ausente — usando chave DEV derivada (NÃO use em produção)")
    else:
        # aceita uma chave Fernet pronta (32 bytes b64) ou qualquer string (deriva 32 bytes)
        try:
            if len(base64.urlsafe_b64decode(chave)) != 32:
                raise ValueError
        except Exception:                             # noqa: BLE001
            chave = base64.urlsafe_b64encode(hashlib.sha256(chave.encode()).digest()).decode()
    return Fernet(chave)


def cifrar(texto: str | None) -> str | None:
    """Cifra um segredo para guardar no banco. Retorna 'enc:…' (ou 'plain:…' sem lib)."""
    if not texto:
        return texto
    f = _fernet()
    if f is None:
        return "plain:" + texto
    return "enc:" + f.encrypt(texto.encode()).decode()


def decifrar(guardado: str | None) -> str | None:
    if not guardado:
        return guardado
    if guardado.startswith("plain:"):
        return guardado[len("plain:"):]
    if guardado.startswith("enc:"):
        f = _fernet()
        if f is None:
            raise RuntimeError("segredo cifrado no banco, mas 'cryptography' está indisponível")
        try:
            return f.decrypt(guardado[len("enc:"):].encode()).decode()
        except InvalidToken as e:
            raise RuntimeError("falha ao decifrar segredo (master key trocada?)") from e
    return guardado                                   # legado sem prefixo


def cifrado(guardado: str | None) -> bool:
    return bool(guardado) and guardado.startswith("enc:")


# --------------------------------------------------------------------------- #
#  Assinatura assimétrica Ed25519 (retorno verificável sem segredo compartilhado)
# --------------------------------------------------------------------------- #
def _priv_path() -> Path:
    return config.KEYS_DIR / "ed25519.key"


def _carregar_priv():
    if not DISPONIVEL:
        return None
    p = _priv_path()
    if p.exists():
        return serialization.load_pem_private_key(p.read_bytes(), password=None)
    p.parent.mkdir(parents=True, exist_ok=True)
    priv = Ed25519PrivateKey.generate()
    p.write_bytes(priv.private_bytes(serialization.Encoding.PEM,
                                     serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    os.chmod(p, 0o600)
    log.info("par Ed25519 gerado para assinatura de retornos: %s", p)
    return priv


def assinar_ed25519(corpo: bytes) -> str | None:
    priv = _carregar_priv()
    return base64.b64encode(priv.sign(corpo)).decode() if priv else None


def chave_publica_b64() -> str | None:
    priv = _carregar_priv()
    if priv is None:
        return None
    raw = priv.public_key().public_bytes(serialization.Encoding.Raw,
                                         serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def chave_publica_pem() -> str | None:
    priv = _carregar_priv()
    if priv is None:
        return None
    return priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
