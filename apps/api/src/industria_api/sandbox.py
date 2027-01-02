"""Bac à sable des processus de calcul. Module léger, car le worker le charge aussi :
les bibliothèques de calcul ne sont importées que dans le processus enfant."""

import ctypes
import errno
import logging
import os
import platform
import socket
import struct
from typing import Any

log = logging.getLogger("industria.worker")

# Hérité par les processus de calcul, qui importent NumPy avant _isolate : les threads d'OpenBLAS
# feraient refuser l'isolement réseau par le noyau (EINVAL). Un calcul = un cœur, comme facturé.
os.environ["OPENBLAS_NUM_THREADS"] = "1"


def run_compute(*args: Any) -> None:
    """Point d'entrée du processus enfant."""
    from industria_api.compute import compute

    compute(*args)


# Appels refusés au calcul (numéros x86-64) : créer une connexion, ou en prendre une à un autre
# processus. ptrace, process_vm_writev, pidfd_getfd ; io_uring ouvre des connexions sans socket().
_DENIED = {"socket": 41, "ptrace": 101, "vm_writev": 311, "io_uring": 425, "pidfd_getfd": 438}


def _deny_network() -> bool:
    """Filtre seccomp, irréversible et hérité par les sous-processus (Gmsh). Sans privilège :
    il reste possible quand l'hébergeur refuse les espaces de noms."""
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        return False  # shortcut: x86-64 seulement, ajouter les numéros ARM si l'on y déploie
    numbers = list(_DENIED.values())
    deny = len(numbers) + 5  # position de l'instruction « refuser »
    code = [
        (0x20, 0, 0, 4),  # lire l'architecture de l'appel
        (0x15, 0, deny - 2, 0xC000003E),  # autre que x86-64 : refuser
        (0x20, 0, 0, 0),  # lire le numéro de l'appel
        (0x35, deny - 4, 0, 0x40000000),  # variante x32 : refuser
        *((0x15, deny - 5 - i, 0, n) for i, n in enumerate(numbers)),
        (0x06, 0, 0, 0x7FFF0000),  # autoriser
        (0x06, 0, 0, 0x00050000 | errno.EPERM),  # refuser
    ]
    filters = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *c) for c in code))
    program = ctypes.create_string_buffer(
        struct.pack("HxxxxxxQ", len(code), ctypes.addressof(filters))
    )
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl(38, 1, 0, 0, 0)  # PR_SET_NO_NEW_PRIVS, exigé par seccomp
    # seccomp(SECCOMP_SET_MODE_FILTER, TSYNC) : s'applique à tous les threads du processus.
    if libc.syscall(317, 1, 1, program) != 0:
        return False
    try:
        socket.socket().close()
    except PermissionError:
        return True  # constaté, pas supposé
    return False


def _isolate(memory_mb: int, files_mb: int = 0) -> str:
    """Bac à sable du processus de calcul. Rend l'isolement réseau obtenu : "network_off" ou
    "none" (ni espaces de noms, ni filtre seccomp, ou hors Linux)."""
    try:
        import resource  # Linux uniquement : la production et la CI tournent sous Linux

        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        size = files_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))  # aucun fichier, sauf maillage
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except ImportError, ValueError, OSError:
        pass
    try:
        # Nouvel espace réseau vide (pas même de boucle locale active) : aucun accès possible.
        os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNET)
    except (AttributeError, OSError) as e:
        denied = _deny_network()
        log.warning("Espace réseau refusé (%s) ; filtre seccomp : %s", e, denied)
        return "network_off" if denied else "none"
    return "network_off"
