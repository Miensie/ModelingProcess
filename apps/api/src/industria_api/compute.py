"""Calcul d'un run, dans le processus isolé lancé par le worker (industria_api.sandbox)."""

import hashlib
import logging
import math
import os
import time
from multiprocessing.connection import Connection
from typing import Any

import numpy as np
from engine_fem.fem import HeatResult
from engine_fem.geometry import FemError, MeshError
from engine_fem.study import FemStudy, fem_engine, simulate_fem
from sim_core import __version__ as sim_core_version
from sim_core.analysis import ANALYSIS, AnalysisError, analyse, core_engine
from sim_core.contract import RunResult
from sim_core.models import LIBRARY
from sim_core.solver import ParameterError, SolverSettings, simulate
from sim_core.spec import ModelSpec, simulate_spec

from industria_api.sandbox import _isolate

log = logging.getLogger("industria.worker")


def _finite(x: float) -> float | None:
    return x if math.isfinite(x) else None  # JSONB refuse NaN : « jamais atteint » devient null


def _library_payload(result: RunResult, obtained: str) -> dict[str, Any]:
    res: dict[str, Any] = {
        "series": {k: v.tolist() for k, v in result.series.items()},
        "units": dict(result.units),
    }
    if result.time_s.size:
        res["time_s"] = result.time_s.tolist()
    if result.position_m is not None:  # profils (stationnaire) ou champ 1D
        res["position_m"] = result.position_m.tolist()
    if result.position_m is not None or result.outputs:
        res["outputs"] = {k: _finite(v) for k, v in result.outputs.items()}
    if result.field_tx is not None:
        res["field_tx"] = result.field_tx.tolist()
    return {
        "sim_core_version": result.sim_core_version,
        "fingerprint": result.fingerprint,
        "status": result.status,
        "message": result.message,
        "solver_report": {
            "method": result.stats.method,
            "rtol": result.stats.rtol,
            "atol": result.stats.atol,
            "steps": result.stats.steps,
            "rhs_evaluations": result.stats.rhs_evaluations,
            "jacobian_evaluations": result.stats.jacobian_evaluations,
            "message": result.message,
            "isolation": obtained,
        },
        "warnings": [{"variable": w.variable, "message": w.message} for w in result.warnings],
        "result": res,
    }


MAX_FIELD_POINTS = 200_000
MAX_FRAMES = 25  # instants d'un champ transitoire
MAX_FRAME_VALUES = 300_000  # au-delà, moins d'instants : le résultat reste léger à lire


def _frames(name: str, r: HeatResult, points: int) -> dict[str, Any] | None:
    """Champ au cours du temps, à 6 chiffres ; la carte finale garde toute sa précision."""
    times = list(r.snapshots)
    count = min(len(times), MAX_FRAME_VALUES // max(points, 1))
    if count < 2:
        return None
    kept = [times[i] for i in np.linspace(0, len(times) - 1, count).round().astype(int)]
    values = [[float(f"{v:.6g}") for v in r.at_vertices(r.snapshots[t])] for t in kept]
    return {"name": name, "time_s": kept, "values": values}


def _fem_payload(spec: FemStudy, obtained: str) -> dict[str, Any]:
    r = simulate_fem(spec, frames=MAX_FRAMES)
    mesh, dim = r.mesh, r.mesh.dim
    res: dict[str, Any] = {
        "series": {},
        "units": {},
        "outputs": {k: _finite(v) for k, v in r.outputs.items()},
    }
    warnings = [{"variable": w.variable, "message": w.message} for w in r.warnings]
    unit = spec.diffusion.unit if spec.diffusion else ""
    if spec.diffusion:
        res["units"] = {n: unit for n in r.outputs if n.startswith("C_")}
    name, followed = "", None
    if spec.transient:
        name = "C" if spec.transient == "diffusion" else "T"
        followed = r.diffusion if name == "C" else r.heat
        assert followed is not None  # noqa: S101  # la physique transitoire a été résolue
        res["time_s"] = followed.time_s.tolist()
        res["series"] = {k: v.tolist() for k, v in followed.probes.items()}
        res["units"] |= dict.fromkeys(followed.probes, unit if name == "C" else "K")
    point_data: dict[str, Any] = {}
    cell_data: dict[str, Any] = {}
    if r.heat is not None:
        point_data["T"] = r.heat.at_vertices().tolist()
    if r.diffusion is not None:
        point_data["C"] = r.diffusion.at_vertices().tolist()
    if r.mechanics is not None:
        point_data["u"] = r.mechanics.displacement.tolist()
        cell_data["von_mises"] = r.mechanics.von_mises.tolist()
    # shortcut: champs en JSONB ; stockage objet quand les maillages dépasseront cette taille.
    if len(mesh.points) <= MAX_FIELD_POINTS:
        res["field"] = {
            "points": mesh.points.tolist(),
            "cells": mesh.cells[:, : dim + 1].tolist(),
            "point_data": point_data,
            "cell_data": cell_data,
            "units": {"T": "K", "u": "m", "von_mises": "Pa"} | ({"C": unit} if unit else {}),
        }
        if followed and (frames := _frames(name, followed, len(mesh.points))):
            res["field"]["frames"] = frames
    else:
        warnings.append({"variable": "champ", "message": "Maillage trop grand : champ non stocké."})
    return {
        "sim_core_version": sim_core_version,
        "fingerprint": hashlib.sha256(
            f"{sim_core_version}|{spec.model_dump_json()}".encode()
        ).hexdigest(),
        "status": "converged",
        "message": "Calcul par éléments finis terminé.",
        "solver_report": {
            "method": f"éléments finis P{spec.element_order}",
            "elements": len(mesh.cells),
            "nodes": len(mesh.points),
            "mesh_quality_min": mesh.quality_min,
            "message": "Solveur direct creux (SciPy)",
            "isolation": obtained,
        },
        "warnings": warnings,
        "result": res,
    }


def _json(node: Any) -> Any:
    if isinstance(node, float):
        return _finite(node)
    if isinstance(node, dict):
        return {k: _json(v) for k, v in node.items()}
    return [_json(v) for v in node] if isinstance(node, list) else node


def _analysis_payload(inputs: dict[str, Any], limit_s: float, obtained: str) -> dict[str, Any]:
    """Analyse autour d'une étude : le même solveur, relancé pour chaque point."""
    fem = inputs["spec"].get("kind") == "fem"
    spec = (FemStudy if fem else ModelSpec).model_validate(inputs["spec"])
    engine = fem_engine(spec) if isinstance(spec, FemStudy) else core_engine(spec)
    analysis = ANALYSIS.validate_python(inputs["analysis"])
    found = analyse(engine, spec, analysis, limit_s)
    warnings = []
    if failed := found.get("failed"):
        text_ = f"{failed} calculs en échec, exclus de l'analyse. Premier motif : {found['error']}"
        warnings.append({"variable": "analyse", "message": text_})
    if found.get("feasible") is False:
        text_ = "Aucun point calculé ne respecte toutes les contraintes."
        warnings.append({"variable": "analyse", "message": text_})
    if any(found.get("at_bound", [])):
        text_ = "L'optimum est sur une borne : l'élargir, si elle le permet, peut l'améliorer."
        warnings.append({"variable": "analyse", "message": text_})
    if found.get("verified") is False:
        text_ = "Erreur numérique au-dessus de la tolérance : affiner le maillage ou le pas."
        warnings.append({"variable": "analyse", "message": text_})
    if found.get("success") is False:
        text_ = "Le calage n'a pas convergé : les valeurs trouvées ne sont pas utilisables."
        warnings.append({"variable": "analyse", "message": text_})
    kept = f"{sim_core_version}|{spec.model_dump_json()}|{ANALYSIS.dump_json(analysis).decode()}"
    solver_report = {"message": "Analyse terminée.", "isolation": obtained}
    if "runs" in found:
        solver_report["runs"] = found["runs"]
    return {
        "sim_core_version": sim_core_version,
        "fingerprint": hashlib.sha256(kept.encode()).hexdigest(),
        "status": "converged",
        "message": "Analyse terminée.",
        "solver_report": solver_report,
        "warnings": warnings,
        "result": {"series": {}, "units": {}, "analysis": _json(found)},
    }


def _cpu_seconds() -> float:
    """Temps CPU de ce processus et de ses enfants terminés (le mailleur Gmsh)."""
    return time.process_time() + sum(os.times()[2:4])  # enfants : résolution de 10 ms


def compute(
    inputs: dict[str, Any],
    model_id: str,
    memory_mb: int,
    isolation: str,
    out: Connection,
    limit_s: float = math.inf,
) -> None:
    """Exécuté dans le processus enfant. Rend (statut, charge utile, secondes CPU)."""
    fem = model_id == "spec:fem"
    obtained = _isolate(memory_mb, files_mb=1024 if fem else 0)  # le mailleur écrit son .msh
    if obtained == "none" and isolation == "required":
        out.send(("error", "Calcul refusé : l'isolement réseau du calcul est indisponible.", 0.0))
        return
    start = _cpu_seconds()
    try:
        if "analysis" in inputs:
            payload = _analysis_payload(inputs, limit_s, obtained)
        elif fem:
            payload = _fem_payload(FemStudy.model_validate(inputs["spec"]), obtained)
        elif model_id.startswith("spec:"):
            payload = _library_payload(
                simulate_spec(ModelSpec.model_validate(inputs["spec"])), obtained
            )
        else:
            payload = _library_payload(
                simulate(
                    LIBRARY[model_id],
                    inputs["parameters"],
                    inputs["initial_state"],
                    SolverSettings(**inputs["settings"]),
                ),
                obtained,
            )
        out.send(("done", payload, _cpu_seconds() - start))
    except MemoryError:
        out.send(("error", "Mémoire maximale dépassée pendant le calcul.", 0.0))
    except (
        ParameterError,
        FemError,
        MeshError,
        AnalysisError,
    ) as e:  # problème de l'étude : message utile
        text_ = "; ".join(e.problems) if isinstance(e, ParameterError) else str(e)
        out.send(("error", f"Calcul impossible : {text_}", 0.0))
    except Exception as e:  # le worker doit toujours rendre un statut, jamais rester muet
        out.send(("error", f"Erreur pendant le calcul : {type(e).__name__}.", 0.0))
        log.exception("Échec du calcul")
