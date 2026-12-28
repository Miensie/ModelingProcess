"""Primitives de sécurité : mots de passe (Argon2id), jetons opaques, rôles et permissions."""

import hashlib
import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, status

_hasher = PasswordHasher()  # Argon2id, profil RFC 9106 « faible mémoire » (64 Mio, t=3, p=4)
# Haché factice : une connexion sur un compte inconnu coûte le même temps qu'un vrai essai.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

PASSWORD_MIN, PASSWORD_MAX = 12, 128

# Un hachage à la fois (64 Mio chacun, machine de 512 Mo) et une file courte : au-delà, refus
# immédiat, pour ne pas occuper tous les fils de l'API ni toutes les connexions à la base.
_hashing = threading.Lock()
_queue = threading.BoundedSemaphore(8)


@contextmanager
def _hash_slot() -> Iterator[None]:
    if not _queue.acquire(blocking=False):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Le serveur est très sollicité. Réessayez dans quelques secondes.",
            headers={"Retry-After": "5"},
        )
    try:
        with _hashing:
            yield
    finally:
        _queue.release()


def hash_password(password: str) -> str:
    with _hash_slot():
        return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    with _hash_slot():
        try:
            matches = _hasher.verify(password_hash or _DUMMY_HASH, password)
        except VerificationError, InvalidHashError:
            return False
    return matches and password_hash is not None


def new_token() -> tuple[str, str]:
    """Jeton opaque de 256 bits et son empreinte SHA-256 (seule l'empreinte est stockée)."""
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    ENGINEER = "engineer"
    ANALYST = "analyst"
    VIEWER = "viewer"


class Permission(StrEnum):
    MANAGE_ORGANIZATION = "manage_organization"
    MANAGE_MEMBERS = "manage_members"
    EDIT = "edit"  # projets, études, scénarios
    RUN_SIMULATIONS = "run_simulations"
    VIEW = "view"
    VIEW_AUDIT = "view_audit"


# docs/04 §4. Les actions des phases suivantes (données, copilote) s'ajouteront ici.
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(Permission),
    Role.ADMIN: frozenset(Permission) - {Permission.MANAGE_ORGANIZATION},
    Role.ENGINEER: frozenset({Permission.EDIT, Permission.RUN_SIMULATIONS, Permission.VIEW}),
    Role.ANALYST: frozenset({Permission.RUN_SIMULATIONS, Permission.VIEW}),
    Role.VIEWER: frozenset({Permission.VIEW}),
}
