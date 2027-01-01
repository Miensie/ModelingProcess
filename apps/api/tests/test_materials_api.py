"""Base de matériaux par l'API : catalogue, fiches d'une organisation, usage dans les études."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from industria_api import report
from support import FakeMailer, Register
from test_advanced import HEAT_SQUARE, q, run, spec_study
from test_copilot import ScriptedLLM, call, conversation, result, say, send
from test_copilot import llm as llm  # fixture
from test_rbac import join
from test_simulation import project, study

STEEL = "inox-304l"
PLATE: dict[str, Any] = {
    "kind": "heat1d",
    "geometry": "slab",
    "size": q(10, "mm", "user"),
    "initial_temperature": q(600, "degC", "user"),
    "inner": {"kind": "symmetry"},
    "outer": {"kind": "temperature", "temperature": q(30, "degC", "user")},
    "cells": 20,
}
SHEET: dict[str, Any] = {
    "name": "Résine maison",
    "category": "polymer",
    "properties": [
        {
            "key": "conductivity",
            "unit": "W/(m*K)",
            "points": [[293.15, 0.2], [373.15, 0.3]],
            "variables": [{"name": "T", "unit": "K", "low": 293.15, "high": 373.15}],
            "citation": "Rapport d'essai 2026-12",
        }
    ],
}


def values(client: TestClient, material: str, keys: list[str], **body: Any) -> dict[str, Any]:
    r = client.post(
        f"/api/materials/{material}/values",
        json={"properties": [{"key": k} for k in keys], **body},
    )
    assert r.status_code == 200, r.text
    assert [v["problem"] for v in r.json()] == [None] * len(keys)
    return {v["key"]: v["value"] for v in r.json()}


def plate(client: TestClient, law: bool) -> dict[str, Any]:
    keys = ["conductivity", "density", "heat_capacity"]
    at = {} if law else {"T": 298.15}
    found = values(client, STEEL, keys, at=at, law=law)
    return {"model": PLATE | found, "study": {"horizon": q(5, "s", "user"), "n_points": 5}}


def test_catalogue_is_readable_and_translated(register: Register) -> None:
    client = register("eng@a.example")
    listed = client.get("/api/materials").json()
    assert len(listed) >= 30 and not any(m["own"] for m in listed)
    english = client.get("/api/materials/eau-liquide", headers={"Accept-Language": "en"}).json()
    assert english["name"] == "Liquid water"
    density = next(p for p in english["details"] if p["key"] == "density")
    assert density["label"] == "Density" and density["url"].startswith("https://")
    assert density["curve"][0][0] == 273.15 and density["curve"][-1][0] == 372.75
    assert client.get("/api/materials/eau-liquide?version=9").status_code == 404
    out_of_range = client.post(
        "/api/materials/eau-liquide/values",
        json={"properties": [{"key": "density"}, {"key": "young"}], "at": {"T": 500}},
    ).json()
    assert [v["value"] for v in out_of_range] == [None, None]
    assert "hors du domaine" in out_of_range[0]["problem"]


def test_study_uses_sheet_laws_and_the_report_cites_the_source(
    register: Register, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = register("eng@a.example")
    created = spec_study(client, plate(client, law=True))
    done = run(client, created["latest_version"]["id"], {})
    assert done["status"] == "succeeded", done["error"]
    assert done["warnings"] == [] and done["confidence"]["level"] == "unverified"
    pages: list[str] = []

    def keep(html: str) -> bytes:
        pages.append(html)
        return b"%PDF"

    monkeypatch.setattr(report, "render_pdf", keep)
    assert client.get(f"/api/runs/{done['id']}/report.pdf").status_code == 200
    assert "ANL-75-55" in pages[0] and "inox-304l@1" in pages[0]


def test_a_value_that_is_not_on_the_sheet_is_refused(register: Register) -> None:
    client = register("eng@a.example")
    spec = plate(client, law=False)
    spec["model"]["conductivity"]["value"] *= 1.01
    url = f"/api/projects/{project(client)}/spec-studies"
    r = client.post(url, json={"name": "A", "spec": spec})
    assert r.status_code == 422
    [problem] = r.json()["detail"]["problems"]
    assert problem.startswith("model.conductivity : la valeur")
    # Une nouvelle version d'étude passe par le même contrôle.
    ok = spec_study(client, plate(client, law=False))
    r = client.post(f"/api/studies/{ok['id']}/spec-versions", json={"spec": spec})
    assert r.status_code == 422
    # Éléments finis : même règle.
    fem = HEAT_SQUARE | {
        "materials": [
            {
                "domains": "tout",
                "conductivity": q(1, "W/(m*K)", "material_db") | {"reference": "inconnu@1/x"},
            }
        ]
    }
    assert client.post(url, json={"name": "A", "spec": fem}).status_code == 422


def test_library_study_checks_a_declared_sheet(register: Register) -> None:
    client = register("eng@a.example")
    t = study(client)
    v = t["latest_version"]
    name = sorted(v["parameters"])[0]
    source = {"source": "material_db", "reference": "eau-liquide@1/density (T=293.15 K)"}
    body = {"parameters": v["parameters"], "sources": {name: source}}
    r = client.post(f"/api/studies/{t['id']}/versions", json=body)
    assert r.status_code == 422, r.text
    assert "fiche" in r.json()["detail"]["problems"][0]


def test_own_sheets_are_versioned_private_and_still_resolved_once_archived(
    register: Register, mailer: FakeMailer
) -> None:
    owner, other = register("a@a.example", "A"), register("b@b.example", "B")
    created = owner.post("/api/materials", json={"sheet": SHEET})
    assert created.status_code == 201, created.text
    material = created.json()["id"]
    assert created.json()["own"] and owner.get("/api/materials").json()[0]["id"] == material
    k = values(owner, material, ["conductivity"], at={"T": 333.15})["conductivity"]
    assert k["value"] == pytest.approx(0.25) and k["reference"].startswith(f"{material}@1/")

    # Une autre organisation ne voit ni ne cite la fiche, même avec son identifiant.
    assert other.get(f"/api/materials/{material}").status_code == 404
    fem = HEAT_SQUARE | {"materials": [{"domains": "tout", "conductivity": k}]}
    r = other.post(f"/api/projects/{project(other)}/spec-studies", json={"name": "A", "spec": fem})
    assert r.status_code == 422 and "introuvable" in r.json()["detail"]["problems"][0]

    # Lecture seule : consulte, ne crée ni ne modifie.
    viewer = register("v@v.example", "V")
    join(owner, viewer, "v@v.example", "viewer", mailer)
    assert viewer.get(f"/api/materials/{material}").status_code == 200
    assert viewer.post("/api/materials", json={"sheet": SHEET}).status_code == 403
    assert viewer.delete(f"/api/materials/{material}").status_code == 403

    changed = SHEET | {"properties": [SHEET["properties"][0] | {"points": [[293, 1], [400, 2]]}]}
    r = owner.post(f"/api/materials/{material}/versions", json={"sheet": changed})
    assert r.status_code == 201 and r.json()["version"] == 2
    old = owner.get(f"/api/materials/{material}?version=1").json()
    assert old["details"][0]["points"][0] == [293.15, 0.2]

    assert owner.delete(f"/api/materials/{material}").status_code == 204
    assert owner.get(f"/api/materials/{material}").status_code == 404
    spec_study(owner, fem)  # la valeur de la version 1 reste vérifiable
    # Le catalogue public ne se modifie pas.
    assert owner.delete(f"/api/materials/{STEEL}").status_code == 404


def test_invalid_sheets_are_refused_with_the_reason(register: Register) -> None:
    client = register("eng@a.example")
    bad = SHEET | {"properties": [{"key": "density", "unit": "kg", "value": 1, "citation": ""}]}
    r = client.post("/api/materials", json={"sheet": bad})
    assert r.status_code == 422 and "citation" in r.json()["detail"]["problems"][0]
    r = client.post("/api/materials", json={"sheet": {**SHEET, "id": "eau-liquide"}})
    assert r.status_code == 201 and r.json()["id"].startswith("org-")  # l'identifiant est imposé


def test_copilot_reads_sheets_and_cannot_invent_one(register: Register, llm: ScriptedLLM) -> None:
    client = register("eng@a.example")
    target = project(client)
    spec: dict[str, Any] = {}

    def create(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        found = {v["key"]: v["value"] for v in result(messages)}
        spec.update(model=PLATE | found, study={"horizon": q(5, "s", "user"), "n_points": 5})
        return call("create_spec_study", project_id=target, name="Plaque", spec=spec)(messages)

    def forge(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        assert "study_id" in result(messages)
        fake = spec["model"]["density"] | {"value": 1234.0}
        forged = spec | {"model": spec["model"] | {"density": fake}}
        return call("check_spec", spec=forged)(messages)

    def refused(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        assert "model.density : la valeur 1234" in str(messages[-1])
        return say("Fait.")(messages)

    def values_of(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        assert STEEL in [m["id"] for m in result(messages)]
        keys = ["conductivity", "density", "heat_capacity"]
        return call(
            "material_values",
            material_id=STEEL,
            at={"T": 298.15},
            properties=[{"key": k} for k in keys],
        )(messages)

    llm.steps = [call("search_materials", query="inox"), values_of, create, forge, refused]
    ask = "Plaque de 10 mm en inox 304L à 600 °C, bord à 30 °C, pendant 5 s."
    send(client, conversation(client), ask)
    assert not llm.steps
