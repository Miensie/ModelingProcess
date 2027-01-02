"""Dossier de simulation des études avancées (F14) : contenu, sources, images, langue."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from engine_fem.study import FemStudy
from industria_api.compute import _fem_payload, _library_payload
from industria_api.i18n import LOCALE
from industria_api.report import _triangles, build_spec_html, render_pdf
from industria_api.studies import _kind, _parse_spec
from industria_api.tables import SimulationRun
from sim_core.spec import simulate_spec

TEMPLATES = {
    t["id"]: t["spec"]
    for t in json.loads(
        (Path(__file__).parents[2] / "web/src/lib/spec-templates.json").read_text("utf-8")
    )
}


def dossier(data: dict[str, Any], lang: str = "fr") -> str:
    spec = _parse_spec(data)
    payload = (
        _fem_payload(spec, "none")
        if isinstance(spec, FemStudy)
        else _library_payload(simulate_spec(spec), "none")
    )
    run = SimulationRun(
        status="succeeded",
        model_id=_kind(spec),
        queued_at=datetime.now(UTC),
        cpu_seconds=1.5,
        **{k: v for k, v in payload.items() if k not in ("status", "message")},
    )
    token = LOCALE.set(lang)
    try:
        return build_spec_html(
            run,
            spec,
            study="É",
            scenario="<script>",
            org="O",
            confidence="C",
            reasons=["raison 1"],
        )
    finally:
        LOCALE.reset(token)


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_dossier_has_every_required_section(name: str) -> None:
    html = dossier(TEMPLATES[name])
    for title in (
        "Problème étudié",
        "Hypothèses",
        "Équations",
        "Grandeurs et sources",
        "Géométrie, conditions, maillage et réglages",
        "Résultats",
        "Diagnostics numériques",
        "Incertitudes",
    ):
        assert title in html, title
    assert "raison 1" in html and "&lt;script&gt;" in html and "<script>" not in html
    assert "<td>Illustrative</td>" in html
    assert re.search(r'<img src="[^"]+" alt="[^"]{20,}"', html)
    assert render_pdf(html).startswith(b"%PDF")


def test_dossier_cites_problem_assumptions_and_values_inside_laws() -> None:
    spec = json.loads(json.dumps(TEMPLATES["cinetique"]))
    spec["problem"] = {"objective": "Durée du lot", "targets": ["B maximal"]}
    spec["assumptions"] = [{"text": "Mélange parfait", "status": "validated"}]
    k1 = spec["model"]["reactions"][0]["rate"]["parameters"]["k1"]
    k1.update(source="assumption", reference="essai du 3 mars")
    html = dossier(spec)
    assert "Durée du lot" in html and "B maximal" in html
    assert "Mélange parfait (validée)" in html
    assert "rate.parameters.k1" in html and "Hypothèse (essai du 3 mars)" in html
    assert "r1 = k1 * A   (A -&gt; B)" in html


def test_dossier_warns_about_stress_singularities_and_is_translated() -> None:
    assert "singularité" in dossier(TEMPLATES["patte"])
    english = dossier(TEMPLATES["patte"], "en")
    assert "singularity" in english and 'lang="en"' in english
    for french in ("Hypothèses", "Contrainte", "Grandeur", "Température", "Élément"):
        assert french not in english, french
    curves = dossier(TEMPLATES["granule"], "en")
    assert "flux entrant" not in curves and "moyen" not in curves


def test_3d_map_draws_only_the_visible_outer_faces() -> None:
    # Un cube coupé en 6 tétraèdres autour de sa diagonale : 12 triangles extérieurs, 6 visibles.
    points = [[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    paths = ((1, 3), (1, 5), (2, 3), (2, 6), (4, 5), (4, 6))
    cells = [[0, a, b, 7] for a, b in paths]
    field = {"points": points, "cells": cells, "point_data": {"T": [5.0] * 8}, "cell_data": {}}
    drawn = _triangles(field, "T")
    assert drawn is not None
    corners, values = drawn
    assert corners.shape == (6, 3, 2)
    np.testing.assert_allclose(values, 5.0)


def test_dossier_describes_sources_laws_and_diffusion() -> None:
    bar, grain = dossier(TEMPLATES["barreau"]), dossier(TEMPLATES["catalyseur"])
    assert "cp ∂T/∂t = ∇·(k ∇T) + q" in bar and "méthode de Newton" in bar
    assert "Ni source interne" not in bar and "inox-304l@1/conductivity" in bar
    assert "∂C/∂t = ∇·(D ∇C) + r" in grain and "Concentration moyenne" in grain
    assert "<td>mol/m³</td>" in grain and "-k*C" in grain
