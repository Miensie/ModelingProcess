"""Analyses lancées par l'API : de la demande au résultat, au CSV et au dossier PDF."""

import json
import math
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from industria_api import compute, worker
from industria_api.report import analysis_rows, build_spec_html
from industria_api.tables import SimulationRun
from sim_core.spec import ModelSpec
from support import Register
from test_advanced import DECAY, HEAT_SQUARE, spec_study
from test_simulation import project

K = "model.reactions.0.rate.parameters.k"
FINAL = {"name": "A", "stat": "final"}
SWEEP = {
    "kind": "design",
    "factors": [{"path": K, "low": 1e-2, "high": 3e-2}],
    "points": 3,
    "responses": [FINAL],
}


def post(client: TestClient, version_id: str, analysis: dict[str, Any]) -> Any:
    return client.post(
        f"/api/study-versions/{version_id}/scenarios", json={"name": "S", "analysis": analysis}
    )


def analysed(client: TestClient, version_id: str, analysis: dict[str, Any]) -> dict[str, Any]:
    s = post(client, version_id, analysis)
    assert s.status_code == 201, s.text
    r = client.post(f"/api/scenarios/{s.json()['id']}/runs")
    assert r.status_code == 202, r.text
    assert worker.process_one(("fast",)) is None  # une analyse ne bloque pas « fast »
    assert worker.process_one(("heavy",)) == uuid.UUID(r.json()["id"])
    d = dict(client.get(f"/api/runs/{r.json()['id']}").json())
    assert d["status"] == "succeeded", d["error"]
    pdf = client.get(f"/api/runs/{d['id']}/report.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    return d


def test_sweep_from_request_to_exports(register: Register) -> None:
    client = register("eng@a.example")
    study = spec_study(client, DECAY)
    version_id = study["latest_version"]["id"]
    options = client.get(f"/api/study-versions/{version_id}/analysis-options").json()
    assert {"path": K, "unit": "1/s", "value": 1e-2} in options["factors"]
    assert {"name": "A", "unit": "mol/m**3", "series": True} in options["responses"]
    assert options["convergence"] == [] and options["calibration"]
    d = analysed(client, version_id, SWEEP)
    found = d["result"]["analysis"]
    expected = [math.exp(-100 * k) for k in (1e-2, 2e-2, 3e-2)]
    assert [y[0] for y in found["y"]] == pytest.approx(expected, rel=1e-4)
    csv = client.get(f"/api/runs/{d['id']}/export.csv").text.splitlines()
    assert csv[0] == f'{K} [1/s],"A, valeur finale [mol/m**3]"' and len(csv) == 4
    runs = client.get(f"/api/studies/{study['id']}/runs").json()
    assert runs[0]["analysis"] == "design"


def test_library_study_can_be_optimised(register: Register) -> None:
    """Un modèle de la bibliothèque passe par le même chemin, avec ses équations dans le PDF."""
    client = register("eng@a.example")
    study = client.post(
        f"/api/projects/{project(client)}/studies", json={"name": "E", "model_id": "heated-tank"}
    ).json()
    version_id = study["latest_version"]["id"]
    options = client.get(f"/api/study-versions/{version_id}/analysis-options").json()
    factor = next(
        f for f in options["factors"] if f["path"].startswith("parameters.") and f["value"]
    )
    response = next(r for r in options["responses"] if r["series"])
    low, high = sorted((0.8 * factor["value"], 1.2 * factor["value"]))
    d = analysed(
        client,
        version_id,
        {
            "kind": "optimization",
            "factors": [{"path": factor["path"], "low": low, "high": high}],
            "objectives": [{"response": {"name": response["name"], "stat": "final"}}],
            "budget": 20,
        },
    )
    found = d["result"]["analysis"]
    best = found["y"][found["best"]][0]
    assert found["feasible"] and best == min(y[0] for y in found["y"])
    assert best <= found["responses"][0]["base"]


def test_fem_convergence_runs_in_the_sandbox(register: Register) -> None:
    client = register("eng@a.example")
    study = spec_study(client, HEAT_SQUARE)
    d = analysed(
        client,
        study["latest_version"]["id"],
        {"kind": "convergence", "response": {"name": "T_max"}, "tolerance": 0.1},
    )
    found = d["result"]["analysis"]
    assert found["verified"] and found["study_value"] == pytest.approx(373.15)


def test_calibration_recovers_the_rate_constant(register: Register) -> None:
    client = register("eng@a.example")
    study = spec_study(client, DECAY)
    rows = "\n".join(f"{t},{math.exp(-0.02 * t):.6g}" for t in range(0, 101, 10))
    d = analysed(
        client,
        study["latest_version"]["id"],
        {
            "kind": "calibration",
            "dataset": "essai 1",
            "csv": f"t [s],A [mol/m**3]\n{rows}",
            "factors": [{"path": K, "low": 1e-3, "high": 1e-1}],
        },
    )
    value = d["result"]["analysis"]["values"][0]
    assert value["value"] == pytest.approx(0.02, rel=1e-3)
    csv = client.get(f"/api/runs/{d['id']}/export.csv?sep=semicolon").text
    assert csv.splitlines()[1].startswith(f"{K};1/s;0,01;")


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"kind": "inconnu"}, "analysis"),
        ({"responses": [{"name": "Z", "stat": "final"}]}, "réponse inconnue"),
        ({"factors": [{"path": "model.nope", "low": 0, "high": 1}]}, "model.nope"),
    ],
)
def test_impossible_analyses_are_refused_at_creation(
    register: Register, change: dict[str, Any], problem: str
) -> None:
    client = register("eng@a.example")
    study = spec_study(client, DECAY)
    r = post(client, study["latest_version"]["id"], {**SWEEP, **change})
    assert r.status_code == 422 and problem in " ".join(r.json()["detail"]["problems"])


def test_failed_points_are_reported(register: Register) -> None:
    """Un balayage dont tous les points échouent rend un message, pas un résultat vide."""
    client = register("eng@a.example")
    study = spec_study(client, DECAY)
    analysis = {
        **SWEEP,
        "factors": [{"path": "study.horizon", "low": -20, "high": -10}],
    }
    s = post(client, study["latest_version"]["id"], analysis)
    run_id = client.post(f"/api/scenarios/{s.json()['id']}/runs").json()["id"]
    worker.process_one(("heavy",))
    d = client.get(f"/api/runs/{run_id}").json()
    assert d["status"] == "failed" and "aucun calcul n'a abouti" in d["error"]


ANALYSES: list[dict[str, Any]] = [
    {**SWEEP, "points": 5},
    {
        "kind": "sensitivity",
        "factors": [{"path": K, "low": 5e-3, "high": 2e-2}],
        "responses": [FINAL],
    },
    {
        "kind": "sensitivity",
        "method": "sobol",
        "samples": 32,
        "factors": [
            {"path": K, "low": 5e-3, "high": 2e-2},
            {"path": "model.species.A", "low": 0.5, "high": 1.5},
        ],
        "responses": [FINAL],
    },
    {
        "kind": "uncertainty",
        "factors": [{"path": K, "spread": 1e-3}],
        "samples": 20,
        "responses": [FINAL],
        "limits": [{"response": FINAL, "kind": "at_most", "limit": 0.4}],
    },
    {
        "kind": "optimization",
        "factors": [{"path": K, "low": 5e-3, "high": 2e-2}],
        "objectives": [
            {"response": FINAL},
            {"response": {"name": "A", "stat": "mean"}, "goal": "max"},
        ],
        "constraints": [{"response": FINAL, "kind": "at_most", "limit": 0.4}],
        "budget": 30,
    },
]


@pytest.mark.parametrize("analysis", ANALYSES, ids=lambda a: a["kind"] + a.get("method", ""))
def test_every_analysis_has_its_report_section(analysis: dict[str, Any]) -> None:
    spec = ModelSpec.model_validate(DECAY)
    inputs = {"spec": spec.model_dump(mode="json"), "analysis": analysis}
    payload = compute._analysis_payload(inputs, 60, "none")
    json.dumps(payload, allow_nan=False)  # enregistrable en JSONB
    run = SimulationRun(
        model_id="spec:kinetics",
        status="succeeded",
        queued_at=datetime.now(UTC),
        solver_report=payload["solver_report"],
        warnings=payload["warnings"],
        result=payload["result"],
    )
    html = build_spec_html(run, spec, study="É", scenario="S", org="O", confidence="c", reasons=[])
    assert "<h3>" in html and "None" not in html and "nan" not in html
    head, rows = analysis_rows(payload["result"]["analysis"])
    assert rows and all(len(row) == len(head) for row in rows)
