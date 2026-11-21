"""Sealed cache values: an entry is stored encrypted and authenticated, never as readable text.

The sealing key is derived from the request (see keys.py), so an entry can only be opened by a request with the same question, user, scope
and filters; the store itself holds no question, chunk or answer text. The construction uses only the standard library (no new
dependency): HMAC-SHA256 in counter mode as the key stream and encrypt-then-MAC with a separate HMAC-SHA256 tag, with keys separated by
label and a random 16-byte nonce per entry. A wrong key, a changed byte or a truncated value fails the tag check and is treated as a miss.
"""
import hashlib
import hmac
import os

NONCE_BYTES = 16
TAG_BYTES = 32
BLOCK = 32


class SealError(ValueError):
    """The value cannot be opened with this key (wrong key, tampered, truncated)."""


def _subkey(key: bytes, label: bytes) -> bytes:
    return hmac.new(key, label, hashlib.sha256).digest()


def _stream(key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = (hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest() for counter in range((length + BLOCK - 1) // BLOCK))
    return b"".join(blocks)[:length]


def seal(key: bytes, plaintext: bytes) -> bytes:
    if len(key) < 32:
        raise SealError("key too short")
    nonce = os.urandom(NONCE_BYTES)
    encryption, authentication = _subkey(key, b"enc"), _subkey(key, b"mac")
    body = bytes(a ^ b for a, b in zip(plaintext, _stream(encryption, nonce, len(plaintext))))
    return nonce + body + hmac.new(authentication, nonce + body, hashlib.sha256).digest()


def open_sealed(key: bytes, sealed: bytes) -> bytes:
    if len(key) < 32 or len(sealed) < NONCE_BYTES + TAG_BYTES:
        raise SealError("not a sealed value")
    nonce, body, tag = sealed[:NONCE_BYTES], sealed[NONCE_BYTES:-TAG_BYTES], sealed[-TAG_BYTES:]
    if not hmac.compare_digest(tag, hmac.new(_subkey(key, b"mac"), nonce + body, hashlib.sha256).digest()):
        raise SealError("tag mismatch")
    return bytes(a ^ b for a, b in zip(body, _stream(_subkey(key, b"enc"), nonce, len(body))))
