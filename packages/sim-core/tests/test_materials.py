"""Base de matériaux : valeurs comparées à celles que les sources publient, usage dans une étude."""

from typing import Any

import pytest
from pydantic import ValidationError
from sim_core.materials import (
    Material,
    MaterialProperty,
    as_law,
    as_quantity,
    catalogue,
    check_materials,
    public,
    resolve,
)
from sim_core.spec import Law, ModelSpec, Quantity, Source, simulate_spec, with_value


def sheet(material_id: str) -> Material:
    found = public(material_id, 1)
    assert found is not None
    return found


def value(material_id: str, key: str, variant: str = "", **at: float) -> float:
    m = sheet(material_id)
    return as_quantity(m, m.property(key, variant), at).value


@pytest.mark.parametrize(
    ("got", "published", "tolerance"),
    [
        # ANL-75-55, tableaux 7 et 10 (les équations du catalogue en sont l'ajustement).
        (lambda: value("inox-304l", "density", T=300), 7894, 1e-4),
        (lambda: value("inox-304l", "density", T=1600), 7264, 1e-4),
        (lambda: value("inox-316l", "density", T=300), 7954, 1e-4),
        (lambda: value("inox-316l", "density", T=1500), 7365, 1e-4),
        (lambda: value("inox-304l", "conductivity", T=1000), 24.29, 1e-3),
        (lambda: value("inox-316l", "conductivity", T=1000), 24.96, 1e-3),
        # Pátek et al. 2009, tableau 8, à 298,15 K.
        (lambda: value("eau-liquide", "density", T=298.15), 997.047013, 5e-4),
        (lambda: value("eau-liquide", "heat_capacity", T=298.15), 4181.44618, 5e-4),
        (lambda: value("eau-liquide", "conductivity", T=298.15), 0.607198237, 1e-6),
        (lambda: value("eau-liquide", "viscosity", T=298.15), 889.996774e-6, 1e-6),
        # U.S. Standard Atmosphere 1976, niveau de la mer (288,15 K, 101325 Pa).
        (lambda: value("air-sec", "density", T=288.15, p=101325), 1.2250, 1e-4),
        (lambda: value("air-sec", "conductivity", T=288.15), 0.025326, 1e-4),
        (lambda: value("air-sec", "viscosity", T=288.15), 1.7894e-5, 1e-4),
        # NIST SRD 150 : alumine à 1000 °C.
        (lambda: value("alumine-frittee", "conductivity", T=1273.15), 7.22, 1e-9),
        (lambda: value("alumine-frittee", "young", T=1273.15), 364, 1e-9),
    ],
)
def test_catalogue_reproduces_published_values(
    got: Any, published: float, tolerance: float
) -> None:
    assert got() == pytest.approx(published, rel=tolerance)


def test_two_independent_sources_agree() -> None:
    """Inox 304 à 299 K : le NIST (≤ 300 K) et Argonne (≥ 298 K). L'écart le plus grand, 15 % sur la
    conductivité, est dans les sources (dit dans la fiche) ; une erreur d'unité donnerait plus."""
    for key in ("conductivity", "heat_capacity", "density", "expansion"):
        assert value("inox-304", key, T=299) == pytest.approx(
            value("inox-304l", key, T=299), rel=0.18
        )


def test_steel_expansion_follows_from_its_density() -> None:
    """Le tableau publié contredit l'équation (22) ; la masse volumique, elle, la confirme."""
    rho0 = value("inox-304l", "density", T=298.15)
    for t in (400, 1000, 1600):
        mean = ((rho0 / value("inox-304l", "density", T=t)) ** (1 / 3) - 1) / (t - 298.15)
        assert value("inox-304l", "expansion", T=t) == pytest.approx(mean, rel=0.03)


def test_every_sheet_gives_values_and_laws_that_pass_the_check() -> None:
    assert len(catalogue()) >= 30
    for m in catalogue():
        for p in m.properties:
            assert p.citation and p.url.startswith("http")
            at = {a.name: a.high or a.low or 1.0 for a in p.variables}
            q = as_quantity(m, p, at)
            found = resolve(q.reference, public)
            assert found is not None and found[2] == at
            if p.axis("T") and p.value is None:
                fixed = {n: v for n, v in at.items() if n != "T"}
                law = as_law(m, p, fixed)
                constants = {n: c.value for n, c in law.parameters.items()}
                got = float(law.compile({"T": "K"}).evaluate(constants | {"T": at["T"]}))
                assert got == pytest.approx(p.evaluate(at), rel=1e-6)


def test_outside_the_validity_domain_or_without_a_condition_is_refused() -> None:
    with pytest.raises(ValueError, match="hors du domaine"):
        value("eau-liquide", "density", T=400)
    with pytest.raises(ValueError, match="indiquer M"):
        value("pebd", "diffusivity", T=300)
    with pytest.raises(ValueError, match="hors du domaine"):
        m = sheet("pebd")
        as_law(m, m.property("diffusivity"), {"M": 5000})


def cooled_plate(**properties: Quantity | Law) -> ModelSpec:
    def q(v: float, unit: str) -> dict[str, Any]:
        return {"value": v, "unit": unit, "source": "user"}

    return ModelSpec.model_validate(
        {
            "model": {
                "kind": "heat1d",
                "geometry": "slab",
                "size": q(10, "mm"),
                "initial_temperature": q(600, "degC"),
                "inner": {"kind": "symmetry"},
                "outer": {"kind": "temperature", "temperature": q(30, "degC")},
                "cells": 20,
                **{k: v.model_dump() for k, v in properties.items()},
            },
            "study": {"horizon": q(5, "s"), "n_points": 5},
        }
    )


def steel(material_id: str, law: bool = True) -> ModelSpec:
    m = sheet(material_id)
    props = {k: m.property(k) for k in ("conductivity", "density", "heat_capacity")}
    return cooled_plate(
        **{
            k: as_law(m, p, {}) if law and p.value is None else as_quantity(m, p, {"T": 298.15})
            for k, p in props.items()
        }
    )


def test_a_study_uses_the_laws_and_is_warned_outside_their_domain() -> None:
    varying, constant = steel("inox-304l"), steel("inox-304l", law=False)
    assert check_materials(varying, public) == check_materials(constant, public) == []
    r, r0 = simulate_spec(varying), simulate_spec(constant)
    assert r.warnings == ()
    # k augmente avec T : la plaque chaude refroidit plus vite qu'avec k pris à 25 °C.
    assert r.series["T moyen"][1] < r0.series["T moyen"][1] - 1
    warned = simulate_spec(steel("inox-304")).warnings  # lois du NIST, valables jusqu'à 300 K
    assert {w.variable for w in warned} == {"model.conductivity", "model.heat_capacity"}


def test_changed_or_invented_values_are_refused() -> None:
    spec = steel("inox-304l", law=False)
    path = "model.conductivity"
    ref = "inox-304l@1/conductivity (T=298.15 K)"
    db = Source.MATERIAL_DB
    [problem] = check_materials(with_value(spec, path, 15.0, db, ref), public)
    assert problem.startswith(f"{path} : la valeur 15") and "12.94" in problem
    [problem] = check_materials(with_value(spec, path, 15.0, db, "inox-999@1/conductivity"), public)
    assert "introuvable" in problem
    # Une valeur changée avec sa propre source n'appartient plus à la fiche.
    assert check_materials(with_value(spec, path, 15.0), public) == []
    # Loi : un paramètre calé garde la loi, un paramètre falsifié est refusé.
    law = steel("inox-304l")
    y1 = f"{path}.parameters.y1"
    assert check_materials(with_value(law, y1, 1.1), public) == []
    [problem] = check_materials(with_value(law, y1, 1.1, db, "inox-304l@1/conductivity"), public)
    assert "y1" in problem


BASE = {"key": "conductivity", "unit": "W/(m*K)", "citation": "Essai interne 12"}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"value": 1.0, "unit": "W/m"}, "incompatible"),
        ({"value": -1.0}, "impossible"),
        ({}, "une seule"),
        ({"value": 1.0, "points": [[300, 1], [400, 2]]}, "une seule"),
        (
            {"points": [[400, 1], [300, 2]], "variables": [{"name": "T", "unit": "K"}]},
            "croissantes",
        ),
        (
            {
                "points": [[300, 1], [400, 2]],
                "variables": [{"name": "T", "unit": "K", "low": 200, "high": 400}],
            },
            "dépasse",
        ),
        ({"expression": "k0*T", "parameters": {"k0": {"value": 1, "unit": "W/(m*K)"}}}, "inconnue"),
        ({"expression": "__import__('os')"}, "autoris"),
        ({"value": 1.0, "url": "javascript:alert(1)"}, "pattern"),
        ({"value": 1.0, "citation": ""}, "at least 3"),
        ({"value": 0.6, "key": "poisson", "unit": "dimensionless"}, "Poisson"),
    ],
)
def test_wrong_properties_are_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        MaterialProperty.model_validate(BASE | change)
