"""Champs réels de la page d'accueil, calculés par engine-fem depuis les études de départ D5 et D6.

À relancer si le moteur ou ces études changent :
  wsl sh wsl-run.sh uv run python apps/web/scripts/build-showcase.py
"""

import json
from pathlib import Path

import numpy as np
from engine_fem.study import FemStudy, simulate_fem

WEB = Path(__file__).parents[1]
SPECS = {
    t["id"]: t["spec"]
    for t in json.loads((WEB / "src/lib/spec-templates.json").read_text(encoding="utf-8"))
}
TIMES_S = [1, 2, 4, 6, 10, 15, 20, 30, 45, 60]


def write(name: str, data: dict[str, object]) -> None:
    path = WEB / "public" / "simulations" / f"{name}.json"
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    print(path.name, path.stat().st_size // 1024, "ko")


def rounded(values: np.ndarray, digits: int) -> list[float]:
    return np.round(np.asarray(values, dtype=float), digits).tolist()


# D5 : température du moule et de la pièce à plusieurs instants, sur le même maillage.
frames, mesh = [], None
initial = None
for t in TIMES_S:
    spec = json.loads(json.dumps(SPECS["moule"]))
    spec["heat"]["horizon"]["value"] = float(t)
    r = simulate_fem(FemStudy.model_validate(spec))
    if mesh is not None and not np.array_equal(mesh.points, r.mesh.points):
        raise RuntimeError("maillage non reproductible")
    mesh = r.mesh
    frames.append(rounded(r.heat.at_vertices() - 273.15, 1))
    last = r
print("D5", last.outputs)
write(
    "moule",
    {
        "points": rounded(mesh.points * 1e3, 3),  # mm
        "cells": mesh.cells[:, :3].tolist(),
        "times": TIMES_S,
        "frames": frames,  # °C
        "centre": {
            "t": rounded(last.heat.time_s, 2),
            "T": rounded(last.heat.probes["centre"] - 273.15, 1),
        },
        "outputs": {k: float(v) for k, v in last.outputs.items()},
    },
)

# D6 : contrainte de von Mises et déplacement, faces extérieures seulement.
r = simulate_fem(FemStudy.model_validate(SPECS["patte"]))
faces: dict[tuple[int, ...], tuple[list[int], int] | None] = {}
for i, (a, b, c, d) in enumerate(r.mesh.cells[:, :4].tolist()):
    for face in ([a, b, c], [a, b, d], [a, c, d], [b, c, d]):
        key = tuple(sorted(face))
        faces[key] = None if key in faces else (face, i)
outer = [f for f in faces.values() if f]
used = sorted({n for face, _ in outer for n in face})
index = {n: i for i, n in enumerate(used)}
print("D6", r.outputs)
write(
    "patte",
    {
        "points": rounded(r.mesh.points[used] * 1e3, 3),  # mm
        "faces": [[index[n] for n in face] for face, _ in outer],
        "u": rounded(r.mechanics.displacement[used] * 1e6, 2),  # µm
        "T": rounded(r.heat.at_vertices()[used] - 273.15, 1),  # °C
        "von_mises": rounded(np.array([r.mechanics.von_mises[i] for _, i in outer]) / 1e6, 2),
        "outputs": {k: float(v) for k, v in r.outputs.items()},
    },
)
