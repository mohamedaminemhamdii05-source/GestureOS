"""Encryption of biometric templates and hashing of the admin PIN."""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import os
import sys
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE = 12
_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}


class CryptoError(RuntimeError):
    """Stored data cannot be decrypted (wrong Windows account or tampering)."""


class TemplateCipher:
    """AES-256-GCM; ``context`` binds a ciphertext to its database row."""

    def __init__(self, key: bytes) -> None:
        self._aead = AESGCM(key)

    def encrypt(self, plain: bytes, context: str) -> bytes:
        nonce = os.urandom(_NONCE)
        return nonce + self._aead.encrypt(nonce, plain, context.encode())

    def decrypt(self, blob: bytes, context: str) -> bytes:
        try:
            return self._aead.decrypt(blob[:_NONCE], blob[_NONCE:], context.encode())
        except (InvalidTag, ValueError) as exc:
            raise CryptoError("stored face data is corrupted or was modified") from exc


def hash_pin(pin: str) -> bytes:
    """Salted scrypt hash: 16 bytes of salt followed by the digest."""
    salt = os.urandom(16)
    return salt + hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)


def verify_pin(pin: str, stored: bytes) -> bool:
    digest = hashlib.scrypt(pin.encode(), salt=stored[:16], **_SCRYPT)
    return hmac.compare_digest(digest, stored[16:])


if sys.platform == "win32":
    class _Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]

    def _dpapi(function: str, data: bytes) -> bytes:
        source = _Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)),
                                              ctypes.POINTER(ctypes.c_char)))
        result = _Blob()
        ui_forbidden = 0x1
        call = getattr(ctypes.WinDLL("crypt32", use_last_error=True), function)
        if not call(ctypes.byref(source), None, None, None, None, ui_forbidden,
                    ctypes.byref(result)):
            raise CryptoError(f"{function} failed (error {ctypes.get_last_error()})")
        try:
            return ctypes.string_at(result.data, result.size)
        finally:
            local_free = ctypes.WinDLL("kernel32").LocalFree
            local_free.argtypes = [ctypes.c_void_p]
            local_free(ctypes.cast(result.data, ctypes.c_void_p))

    def protect(data: bytes) -> bytes:
        """Encrypt with the current Windows account (DPAPI)."""
        return _dpapi("CryptProtectData", data)

    def unprotect(data: bytes) -> bytes:
        return _dpapi("CryptUnprotectData", data)
else:
    def protect(data: bytes) -> bytes:
        """No OS key store is assumed here: the key file is only protected by its mode."""
        return data

    def unprotect(data: bytes) -> bytes:
        return data


def load_or_create_key(path: Path) -> bytes:
    """Return the template key, creating it on first run."""
    if path.exists():
        key = unprotect(path.read_bytes())
        if len(key) != 32:
            raise CryptoError(f"invalid key file: {path}")
        return key
    key = AESGCM.generate_key(bit_length=256)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(protect(key))
    return key
