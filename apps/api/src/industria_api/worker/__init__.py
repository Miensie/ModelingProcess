"""Worker de simulation : python -m industria_api.worker

Réclame les runs de ses files (PostgreSQL, SKIP LOCKED) et exécute chacun dans un processus
séparé : délai dur, limite mémoire, aucun fichier écrit, réseau coupé. Aucun calcul n'a lieu dans
le processus de l'API. Ce module reste léger : il ne charge aucune bibliothèque de calcul.
Plusieurs workers peuvent tourner en parallèle, sur des files différentes :
  python -m industria_api.worker --queues fast
  python -m industria_api.worker --queues heavy
"""

import argparse
import logging
import multiprocessing as mp
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import text

from industria_api.config import get_settings
from industria_api.db import open_session, set_tenant
from industria_api.sandbox import run_compute
from industria_api.tables import SimulationRun

log = logging.getLogger("industria.worker")


QUEUES = ("fast", "heavy")


def _execute(run: SimulationRun) -> None:
    settings = get_settings()
    heavy = run.queue == "heavy"
    timeout = settings.run_timeout_heavy_s if heavy else settings.run_timeout_s
    receiver, sender = mp.Pipe(duplex=False)
    child = mp.get_context("spawn").Process(
        target=run_compute,
        args=(
            run.inputs,
            run.model_id,
            settings.run_memory_heavy_mb if heavy else settings.run_memory_mb,
            settings.run_network_isolation,
            sender,
            0.8 * timeout,  # marge : démarrage du processus, calcul de référence, envoi
        ),
        daemon=True,
    )
    child.start()
    sender.close()
    ready = receiver.poll(timeout)
    crashed = False
    try:
        outcome = receiver.recv() if ready else None
    except EOFError:  # l'enfant est mort sans rien envoyer (plantage natif, processus tué)
        outcome, crashed = None, True
    if child.is_alive():
        child.kill()
    child.join(5)
    run.finished_at = datetime.now(UTC)
    # Un échec n'est pas facturé ; un dépassement de délai consomme toute sa réservation.
    reserved, run.credits = run.credits, 0.0
    if crashed:
        run.status = "failed"
        run.error = "Le processus de calcul s'est arrêté sans rendre de résultat."
        return
    if outcome is None:
        run.status, run.credits = "timeout", reserved
        run.error = (
            f"Calcul interrompu après {timeout:g} s (délai maximal). "
            "Réduisez l'horizon ou le nombre de points, ou essayez la méthode BDF."
        )
        return
    kind, payload, cpu = outcome
    run.cpu_seconds = cpu
    if kind == "error":
        run.status, run.error = "failed", payload
        return
    run.sim_core_version = payload["sim_core_version"]
    run.fingerprint = payload["fingerprint"]
    run.solver_report = payload["solver_report"]
    run.warnings = payload["warnings"]
    if payload["status"] == "converged":
        run.status, run.result = "succeeded", payload["result"]
        run.credits = min(reserved, cpu / 3600)
    else:
        run.status, run.error = "failed", payload["message"]


def process_one(queues: tuple[str, ...] = QUEUES) -> uuid.UUID | None:
    """Réclame et exécute un run de ces files. Rend son identifiant, ou None si elles sont vides."""
    with open_session() as db:
        claimed = db.execute(
            text("SELECT run_id, org_id FROM claim_next_run(:q)"), {"q": list(queues)}
        ).one()
        db.commit()
    run_id: uuid.UUID | None = claimed.run_id
    org_id: uuid.UUID | None = claimed.org_id
    if run_id is None:
        return None
    with open_session() as db:
        set_tenant(db, user_id=None, org_id=org_id)
        run = db.get_one(SimulationRun, run_id)
        _execute(run)
        db.commit()
    log.info("Run %s : %s", run_id, run.status)
    return run_id


def reap_stale() -> int:
    with open_session() as db:
        reaped = db.scalar(
            text("SELECT reap_stale_runs(make_interval(secs => :s))"),
            # Le plus long délai possible : un run « heavy » en cours n'est pas bloqué.
            {"s": 2 * max(get_settings().run_timeout_s, get_settings().run_timeout_heavy_s) + 60},
        )
        db.commit()
    return reaped or 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Worker de simulation Matprocess")
    parser.add_argument("--queues", nargs="+", choices=QUEUES, default=list(QUEUES))
    queues = tuple(parser.parse_args().queues)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("Worker démarré, files : %s", ", ".join(queues))
    last_reap = 0.0
    while True:
        if time.monotonic() - last_reap > 60:
            if count := reap_stale():
                log.warning("%d run(s) bloqué(s) marqué(s) en échec", count)
            last_reap = time.monotonic()
        try:
            if process_one(queues) is None:
                time.sleep(1.0)
        except Exception:
            log.exception("Erreur du worker ; nouvelle tentative dans 5 s")
            time.sleep(5.0)
