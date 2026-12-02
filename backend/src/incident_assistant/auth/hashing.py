"""Hashing de contraseñas con `scrypt` de la biblioteca estándar (R-13, D-05; FR-001).

Formato autodescriptivo `scrypt$N$r$p$salt$hash` (sal y clave en base64): cada *hash* se verifica
con sus propios parámetros, de modo que el coste puede endurecerse sin migrar los existentes. La
contraseña y el *hash* nunca se registran ni se devuelven.
"""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass

SCHEME = "scrypt"
SALT_BYTES = 16
KEY_BYTES = 32
# El cálculo necesita ≈ 128·N·r bytes; con margen ×2 son 256 MiB con N=2¹⁷, r=8 (el límite por
# defecto de 32 MiB de OpenSSL lo rechazaría).
MAXMEM_FACTOR = 256
# Cotas de verificación: un *hash* almacenado nunca debe poder forzar un coste desproporcionado.
# Se aplican también al crear hashes, para no generar nunca uno que luego no pudiera verificarse.
MIN_N = 2
MAX_VERIFY_MEMORY = 1024 * 1024 * 1024
MAX_R = 32
MAX_P = 16
MAX_KEY_BYTES = 128
_DUMMY_SALT = bytes(SALT_BYTES)
_DUMMY_KEY = bytes(KEY_BYTES)


@dataclass(frozen=True)
class ScryptParams:
    n: int
    r: int
    p: int

    @property
    def maxmem(self) -> int:
        return MAXMEM_FACTOR * self.n * self.r

    def is_valid(self) -> bool:
        return (
            self.n >= MIN_N
            and self.n & (self.n - 1) == 0
            and 1 <= self.r <= MAX_R
            and 1 <= self.p <= MAX_P
            and 128 * self.n * self.r <= MAX_VERIFY_MEMORY
        )


def _derive(password: str, salt: bytes, params: ScryptParams, key_bytes: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=params.n,
        r=params.r,
        p=params.p,
        maxmem=params.maxmem,
        dklen=key_bytes,
    )


def _encode(params: ScryptParams, salt: bytes, key: bytes) -> str:
    fields = (
        SCHEME,
        str(params.n),
        str(params.r),
        str(params.p),
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(key).decode("ascii"),
    )
    return "$".join(fields)


def hash_password(password: str, params: ScryptParams) -> str:
    if not params.is_valid():
        raise ValueError("Parámetros de scrypt no válidos.")
    salt = secrets.token_bytes(SALT_BYTES)
    return _encode(params, salt, _derive(password, salt, params, KEY_BYTES))


def dummy_hash(params: ScryptParams) -> str:
    """*Hash* con el coste indicado que ninguna contraseña verifica: equipara el tiempo de un
    usuario inexistente al de uno existente (mitiga la enumeración por tiempo)."""
    return _encode(params, _DUMMY_SALT, _DUMMY_KEY)


def _parse(stored: str) -> tuple[ScryptParams, bytes, bytes] | None:
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != SCHEME:
        return None
    try:
        params = ScryptParams(int(parts[1]), int(parts[2]), int(parts[3]))
        salt = base64.b64decode(parts[4], validate=True)
        key = base64.b64decode(parts[5], validate=True)
    except ValueError:
        return None
    if not params.is_valid() or not salt or not 0 < len(key) <= MAX_KEY_BYTES:
        return None
    return params, salt, key


def verify_password(password: str, stored: str) -> bool:
    """Verifica con los parámetros del propio *hash*; un *hash* inválido nunca verifica."""
    parsed = _parse(stored)
    if parsed is None:
        return False
    params, salt, expected = parsed
    try:
        derived = _derive(password, salt, params, len(expected))
    except ValueError:
        return False
    return hmac.compare_digest(derived, expected)
