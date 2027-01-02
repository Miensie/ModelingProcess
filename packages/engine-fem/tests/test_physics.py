"""Sources, propriétés variables et diffusion 2D : comparaison à des solutions exactes et au 1D."""

import copy
import math
from typing import Any, Literal

import numpy as np
import pytest
from engine_fem.fem import HeatProblem, discretize, solve_heat
from engine_fem.geometry import FemError
from engine_fem.study import FemStudy, available_responses, fem_engine, simulate_fem
from pydantic import ValidationError
from scipy.special import i0, i1
from sim_core.analysis import ANALYSIS, analyse
from sim_core.materials import as_law, public
from sim_core.spec import ModelSpec, simulate_spec
from test_fem import square


def q(value: float, unit: str) -> dict[str, Any]:
    return {"value": value, "unit": unit, "source": "user"}


def law(expression: str, unit: str, **parameters: Any) -> dict[str, Any]:
    return {"expression": expression, "unit": unit, "parameters": parameters, "source": "user"}


def slab(material: dict[str, Any], size: float = 0.1, **physics: Any) -> dict[str, Any]:
    """Bande de 1 m sur 0,2 m : solution 1D en x si le haut et le bas sont isolés."""
    return {
        "kind": "fem",
        "element_order": 2,
        "geometry": {
            "dim": 2,
            "unit": "m",
            "shapes": [{"kind": "rectangle", "id": "s", "x": 0, "y": 0, "width": 1, "height": 0.2}],
            "selections": [
                {"kind": "domains", "name": "tout", "shapes": ["s"]},
                {"kind": "boundaries", "name": "gauche", "box": [0, 0, 0, 0, 0.2, 0]},
                {"kind": "boundaries", "name": "droite", "box": [1, 0, 0, 1, 0.2, 0]},
            ],
            "mesh": {"size_max": size},
        },
        "materials": [{"domains": "tout", **material}],
        **physics,
    }


def imposed(name: str, value: dict[str, Any], kind: str = "temperature") -> dict[str, Any]:
    return {"boundary": name, "kind": kind, "value": value}


def solve(data: dict[str, Any], **options: Any) -> Any:
    return simulate_fem(FemStudy.model_validate(data), **options)


def test_uniform_source_gives_the_exact_parabola() -> None:
    """k T'' + q = 0, T = 300 K aux deux faces : T = 300 + q x (1 - x) / 2k. Les sources d'un même
    domaine s'ajoutent."""
    r = solve(
        slab(
            {"conductivity": q(2, "W/(m*K)")},
            heat={
                "boundaries": [imposed(b, q(300, "K")) for b in ("gauche", "droite")],
                "sources": [
                    {"domains": "tout", "value": q(300, "W/m**3")},
                    {"domains": "tout", "value": q(0.1, "kW/m**3")},
                ],
            },
        )
    )
    x = r.mesh.points[:, 0]
    np.testing.assert_allclose(r.heat.at_vertices(), 300 + 400 * x * (1 - x) / 4, atol=1e-8)


def test_conductivity_law_matches_the_kirchhoff_transform() -> None:
    """k = k0 (1 + b (T - T0)) entre T0 et T1, sans source : la transformée de Kirchhoff
    θ + b θ²/2 varie linéairement avec x."""
    b, dt = 0.01, 200.0
    r = solve(
        slab(
            {
                "conductivity": law(
                    "k0*(1 + b*(T - T0))",
                    "W/(m*K)",
                    k0=q(1, "W/(m*K)"),
                    b=q(b, "1/K"),
                    T0=q(300, "K"),
                )
            },
            heat={
                "boundaries": [
                    imposed("gauche", q(300, "K")),
                    imposed("droite", q(300 + dt, "K")),
                ]
            },
        )
    )
    x = r.mesh.points[:, 0]
    exact = 300 + (np.sqrt(1 + 2 * b * (dt + b * dt**2 / 2) * x) - 1) / b
    np.testing.assert_allclose(r.heat.at_vertices(), exact, atol=0.02)


@pytest.mark.parametrize(("order", "expected"), [(1, 2.0), (2, 3.0)])
def test_source_in_space_converges_at_the_theoretical_order(
    order: Literal[1, 2], expected: float
) -> None:
    """Solution manufacturée sin(πx) sin(πy) avec k = 1 + u : non-linéarité et source en x, y."""
    pi = math.pi

    def source(s: Any) -> Any:  # -div((1 + u) grad u) = -(1 + u) Δu - |grad u|²
        u = np.sin(pi * s["x"]) * np.sin(pi * s["y"])
        gx = pi * np.cos(pi * s["x"]) * np.sin(pi * s["y"])
        gy = pi * np.sin(pi * s["x"]) * np.cos(pi * s["y"])
        return (1 + u) * 2 * pi**2 * u - gx**2 - gy**2

    errors, sizes = [], [0.1, 0.05]
    for h in sizes:
        r = solve_heat(
            discretize(square(h), order),
            HeatProblem(
                conductivity={"tout": lambda s: 1 + s["u"]},
                source=[("tout", source)],
                temperature={"bord": 0.0},
            ),
        )
        x = np.asarray(r.basis.global_coordinates())
        gap = np.asarray(r.basis.interpolate(r.values))
        gap = gap - np.sin(pi * x[0]) * np.sin(pi * x[1])
        errors.append(math.sqrt(float((gap**2 * r.basis.dx).sum())))
    observed = math.log(errors[0] / errors[1]) / math.log(sizes[0] / sizes[1])
    assert observed == pytest.approx(expected, abs=0.35)


def test_stored_energy_is_exact_with_a_variable_heat_capacity() -> None:
    """Pièce isolée chauffée uniformément : r c0 (θ + a θ²/2) = q t, θ = T - T0."""
    a, t_end, power = 0.01, 100.0, 5e5
    r = solve(
        slab(
            {
                "conductivity": q(1, "W/(m*K)"),
                "density": q(1000, "kg/m**3"),
                "heat_capacity": law(
                    "c0*(1 + a*(T - T0))",
                    "J/(kg*K)",
                    c0=q(500, "J/(kg*K)"),
                    a=q(a, "1/K"),
                    T0=q(300, "K"),
                ),
            },
            heat={
                "initial": [{"domains": "tout", "value": q(300, "K")}],
                "sources": [{"domains": "tout", "value": q(power, "W/m**3")}],
                "horizon": q(t_end, "s"),
                "step": q(5, "s"),
            },
        )
    )
    theta = (math.sqrt(1 + 2 * a * power * t_end / (1000 * 500)) - 1) / a
    np.testing.assert_allclose(r.heat.at_vertices(), 300 + theta, rtol=1e-9)


def test_constant_law_and_constant_value_agree() -> None:
    """Le chemin non linéaire (Newton) rend le résultat du chemin linéaire."""
    base = {"density": q(1000, "kg/m**3"), "heat_capacity": q(1000, "J/(kg*K)")}
    heat = {
        "boundaries": [
            {**imposed("droite", q(20, "degC"), "convection"), "h": q(50, "W/(m**2*K)")},
            imposed("gauche", q(200, "W/m**2"), "flux"),
        ],
        "initial": [{"domains": "tout", "value": q(80, "degC")}],
        "horizon": q(2e5, "s"),
        "step": q(1e4, "s"),
    }
    plain = solve(slab({"conductivity": q(3, "W/(m*K)"), **base}, heat=heat))
    same = law("k0 + 0*k1*T", "W/(m*K)", k0=q(3, "W/(m*K)"), k1=q(1, "W/(m*K**2)"))
    newton = solve(slab({"conductivity": same, **base}, heat=heat))
    np.testing.assert_allclose(newton.heat.values, plain.heat.values, rtol=1e-9)


def test_source_varying_in_time_is_integrated() -> None:
    r = solve(
        slab(
            {
                "conductivity": q(1, "W/(m*K)"),
                "density": q(1, "kg/m**3"),
                "heat_capacity": q(1, "J/(kg*K)"),
            },
            heat={
                "initial": [{"domains": "tout", "value": q(300, "K")}],
                "sources": [{"domains": "tout", "value": law("a*t", "W/m**3", a=q(2, "W/m**3/s"))}],
                "horizon": q(1, "s"),
                "step": q(0.01, "s"),
            },
        ),
        frames=5,
    )
    assert r.outputs["T_max"] == pytest.approx(301, abs=2e-2)  # ∫ 2 t dt = 1
    assert list(r.heat.snapshots) == pytest.approx([0, 0.25, 0.5, 0.75, 1])
    np.testing.assert_allclose(r.heat.snapshots[0.5], 300.25, atol=1e-2)


def explosion(delta: float) -> dict[str, Any]:
    """Frank-Kamenetskii : θ'' + δ exp(θ) = 0 sur une épaisseur 1 (demi-épaisseur 1/2)."""
    rate = law(
        "q0*exp((T - T0)/w)", "W/m**3", q0=q(4 * delta, "W/m**3"), T0=q(300, "K"), w=q(1, "K")
    )
    return slab(
        {"conductivity": q(1, "W/(m*K)")},
        heat={
            "boundaries": [imposed(b, q(300, "K")) for b in ("gauche", "droite")],
            "sources": [{"domains": "tout", "value": rate}],
        },
    )


def test_thermal_explosion_threshold() -> None:
    """Plaque : équilibre pour δ < 0,878 ; au-delà, aucun régime stationnaire n'existe."""
    delta = 0.5
    low, high = 1.0, 1.5  # θ_max : δ = 2 exp(-θ) arccosh(exp(θ/2))², branche basse
    low = 0.0
    for _ in range(60):
        middle = (low + high) / 2 if (low + high) / 2 < 1.18 else 1.18
        value = 2 * math.exp(-middle) * math.acosh(math.exp(middle / 2)) ** 2
        low, high = (middle, high) if value < delta else (low, middle)
    assert solve(explosion(delta)).outputs["T_max"] == pytest.approx(300 + low, abs=2e-3)
    with pytest.raises(FemError, match="aucun équilibre"):
        solve(explosion(1.2))


def pellet(rate: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Section d'un cylindre de rayon 1 cm : diffusion et réaction."""
    return {
        "kind": "fem",
        "element_order": 2,
        "geometry": {
            "dim": 2,
            "unit": "mm",
            "shapes": [{"kind": "disk", "id": "d", "x": 0, "y": 0, "radius": 10}],
            "selections": [
                {"kind": "domains", "name": "grain", "shapes": ["d"]},
                {"kind": "boundaries", "name": "surface", "of": ["d"]},
            ],
            "mesh": {"size_max": 1.0},
        },
        "materials": [{"domains": "grain", "diffusivity": q(1e-9, "m**2/s")}],
        "diffusion": {
            "species": "A",
            "unit": "mol/m**3",
            "temperature": q(25, "degC"),
            "boundaries": [imposed("surface", q(100, "mol/m**3"), "concentration")],
            "sources": [{"domains": "grain", "value": rate}],
            **changes,
        },
        "probes": [{"name": "centre", "point": [0, 0]}],
    }


def test_first_order_reaction_in_a_cylinder_matches_bessel() -> None:
    """Module de Thiele φ = R √(k/D) = 2 : C(r) = Cs I0(φ r/R) / I0(φ) ; efficacité 2 I1/(φ I0)."""
    k = 4e-5  # 1/s
    r = solve(pellet(law("-k*C", "mol/m**3/s", k=q(k, "1/s"))))
    radius = np.hypot(*r.mesh.points.T[:2]) / 0.01
    np.testing.assert_allclose(r.diffusion.at_vertices(), 100 * i0(2 * radius) / i0(2), rtol=2e-3)
    assert r.outputs["C_mean"] == pytest.approx(100 * i1(2) / i0(2), rel=5e-3)


def test_transient_nonlinear_diffusion_agrees_with_the_1d_engine() -> None:
    """D(C) et réaction d'ordre 2 dans un cylindre : volumes finis 1D contre éléments finis 2D."""
    diffusivity = law(
        "D0*(1 + b*C)*exp(-E/(R*T))",
        "m**2/s",
        D0=q(1e-6, "m**2/s"),
        b=q(0.01, "m**3/mol"),
        E=q(15, "kJ/mol"),
    )
    rate = law("-k*C**2", "mol/m**3/s", k=q(1e-6, "m**3/mol/s"))
    study = pellet(
        rate,
        initial=[{"domains": "grain", "value": q(0, "mol/m**3")}],
        horizon=q(1.5e4, "s"),
        step=q(250, "s"),
    )
    study["geometry"]["mesh"]["size_max"] = 2.0
    study["materials"][0]["diffusivity"] = diffusivity
    study["threshold"] = {"probe": "centre", "value": q(30, "mol/m**3"), "crossing": "above"}
    parsed = FemStudy.model_validate(study)
    fem = simulate_fem(parsed)
    one = simulate_spec(
        ModelSpec.model_validate(
            {
                "model": {
                    "kind": "diffusion1d",
                    "species": "A",
                    "unit": "mol/m**3",
                    "geometry": "cylinder",
                    "temperature": q(25, "degC"),
                    "layers": [
                        {
                            "thickness": q(10, "mm"),
                            "diffusivity": diffusivity,
                            "initial": q(0, "mol/m**3"),
                        }
                    ],
                    "reaction": rate,
                    "inner": {"kind": "symmetry"},
                    "outer": {"kind": "concentration", "concentration": q(100, "mol/m**3")},
                    "cells": 200,
                },
                "study": {"horizon": q(1.5e4, "s")},
            }
        )
    )
    assert fem.outputs["C_mean"] == pytest.approx(one.series["C moyen"][-1], rel=5e-3)
    centre = one.series["C(x=0 m)"]
    assert fem.diffusion and fem.diffusion.probes["centre"][-1] == pytest.approx(
        centre[-1], rel=5e-3
    )
    crossing = float(np.interp(30, centre, one.time_s))
    assert fem.outputs["t_threshold"] == pytest.approx(crossing, abs=250)  # un pas de temps
    announced = available_responses(parsed)
    assert {a.name for a in announced if not a.series} == set(fem.outputs)
    analysis = ANALYSIS.validate_python(
        {
            "kind": "convergence",
            "variable": "time_step",
            "response": {"name": "C_mean"},
            "tolerance": 1.0,
        }
    )
    found = analyse(fem_engine(parsed), parsed, analysis, 100.0)
    assert found["verified"] and found["order"] == pytest.approx(1, abs=0.2)


def test_diffusivity_follows_the_steady_temperature_field() -> None:
    """T de 300 à 600 K, D = D0 T/T0 : flux constant, donc C = ln(1 + x) / ln 2."""
    study = slab(
        {
            "conductivity": q(1, "W/(m*K)"),
            "diffusivity": law("D0*T/T0", "m**2/s", D0=q(1e-9, "m**2/s"), T0=q(300, "K")),
        },
        heat={"boundaries": [imposed("gauche", q(300, "K")), imposed("droite", q(600, "K"))]},
        diffusion={
            "species": "A",
            "unit": "mol/m**3",
            "boundaries": [
                imposed("gauche", q(0, "mol/m**3"), "concentration"),
                imposed("droite", q(1, "mol/m**3"), "concentration"),
            ],
        },
    )
    r = solve(study)
    x = r.mesh.points[:, 0]
    np.testing.assert_allclose(r.diffusion.at_vertices(), np.log1p(x) / math.log(2), atol=1e-4)
    # Chaleur transitoire et diffusion ensemble : refusé, le couplage n'existe pas encore.
    study["heat"] |= {
        "initial": [{"domains": "tout", "value": q(300, "K")}],
        "horizon": q(1, "s"),
        "step": q(1, "s"),
    }
    with pytest.raises(ValidationError, match="stationnaire"):
        FemStudy.model_validate(study)


def test_law_of_a_sheet_warns_outside_its_range() -> None:
    sheet = public("inox-304l", 1)
    assert sheet
    k = as_law(sheet, sheet.property("conductivity"), {}).model_dump(mode="json")

    def run(cold: float) -> Any:
        ends = [imposed("gauche", q(cold, "K")), imposed("droite", q(900, "K"))]
        return solve(slab({"conductivity": k}, heat={"boundaries": ends}))

    assert run(310).warnings == ()
    (warning,) = run(200).warnings
    assert warning.variable == "materials.0.conductivity"


def test_bad_laws_and_units_are_refused() -> None:
    base = pellet(q(0, "mol/m**3/s"))
    for value, message in (
        (law("k*z", "mol/m**3/s", k=q(1, "mol/m**4/s")), "variable inconnue"),  # étude 2D
        (law("-k*C", "mol/m**3/s", k=q(1, "m/s")), "attendu"),
    ):
        study = copy.deepcopy(base)
        study["diffusion"]["sources"][0]["value"] = value
        with pytest.raises(ValidationError, match=message):
            FemStudy.model_validate(study)
    study = copy.deepcopy(base)
    study["diffusion"]["sources"][0]["value"] = q(1, "W/m**3")
    with pytest.raises(FemError, match="incompatible"):
        solve(study)
    study = copy.deepcopy(base)
    study["materials"][0]["diffusivity"] = law(
        "D0*(1 - C/C0)", "m**2/s", D0=q(1e-9, "m**2/s"), C0=q(50, "mol/m**3")
    )
    with pytest.raises(FemError, match="négative"):
        solve(study)


def test_existing_studies_keep_their_fingerprint_data() -> None:
    """Les champs ajoutés n'apparaissent pas dans les données d'une étude qui ne s'en sert pas."""
    study = slab(
        {"conductivity": q(1, "W/(m*K)")}, heat={"boundaries": [imposed("gauche", q(300, "K"))]}
    )
    data = FemStudy.model_validate(study).model_dump(mode="json")
    assert "diffusion" not in data and "sources" not in data["heat"]
    assert "diffusivity" not in data["materials"][0]
