"""Analyses confrontées à des solutions connues : A(t) = A0 exp(-k t), optimums et fronts exacts."""

import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from sim_core.analysis import (
    ANALYSIS,
    AnalysisError,
    Engine,
    Sample,
    analyse,
    available_responses,
    core_engine,
    problems,
)
from sim_core.models import LIBRARY
from sim_core.spec import (
    Boundary,
    Diffusion1D,
    Heat1D,
    Layer,
    MassBoundary,
    ModelSpec,
    Study,
    Threshold,
    from_library,
    simulate_spec,
)
from test_calibration import K1, K2, chain, decay, q

K = "model.reactions.0.rate.parameters.k"
A0 = "model.species.A"
FINAL = {"name": "A", "stat": "final"}


def run(spec: ModelSpec, data: dict[str, Any], engine: Engine | None = None) -> dict[str, Any]:
    a = ANALYSIS.validate_python(data)
    if engine is None:
        assert problems(spec, a, available_responses(spec)) == []
    return analyse(engine or core_engine(spec), spec, a, 60.0)


def formula(f: Any) -> Engine:
    """Moteur de test : réponses calculées depuis k et A0 par une formule connue."""

    def solve(spec: ModelSpec) -> Sample:
        data = spec.model_dump()["model"]
        k = data["reactions"][0]["rate"]["parameters"]["k"]["value"]
        out = f(k, data["species"]["A"]["value"])
        return Sample(out, {}, dict.fromkeys(out, "K"))

    return Engine(run=solve, refined=lambda s, _v, _f: solve(s))


def two(k: tuple[float, float], a0: tuple[float, float]) -> list[dict[str, Any]]:
    return [
        {"path": K, "low": k[0], "high": k[1]},
        {"path": A0, "low": a0[0], "high": a0[1]},
    ]


# --- Plans d'expériences -----------------------------------------------------------------------


def test_sweep_matches_the_exact_solution_at_every_point() -> None:
    r = run(
        decay(),
        {
            "kind": "design",
            "factors": [{"path": K, "low": 5e-4, "high": 2e-3}],
            "points": 4,
            "responses": [FINAL],
        },
    )
    k = np.array(r["x"])[:, 0]
    np.testing.assert_allclose(k, np.linspace(5e-4, 2e-3, 4))
    np.testing.assert_allclose(np.array(r["y"])[:, 0], 10 * np.exp(-k * 2000), rtol=1e-4)
    assert r["runs"] == 5 and r["failed"] == 0


def test_response_surface_recovers_a_quadratic_and_reports_its_error() -> None:
    spec = decay()
    plan = {
        "kind": "design",
        "method": "central_composite",
        "factors": two((-1.0, 1.0), (-1.0, 1.0)),
        "responses": [{"name": "y"}],
    }
    exact = run(spec, plan, formula(lambda a, b: {"y": 3 + 2 * a - b + 0.5 * a * b + a * a}))
    s = exact["surfaces"][0]
    terms = dict(zip(map(tuple, s["terms"]), s["coefficients"], strict=True))
    assert s["constant"] == pytest.approx(3) and terms[(0,)] == pytest.approx(2)
    assert terms[(0, 1)] == pytest.approx(0.5) and terms[(1, 1)] == pytest.approx(0, abs=1e-9)
    assert s["q2"] == pytest.approx(1)
    # Réponse oscillante : la validation croisée le dit, avec assez de points distincts (les trois
    # niveaux d'un plan composite, eux, ne peuvent pas montrer une oscillation).
    spread = plan | {"method": "latin_hypercube", "points": 30}
    wavy = run(spec, spread, formula(lambda a, b: {"y": math.sin(6 * a) * math.cos(6 * b)}))
    assert wavy["surfaces"][0]["q2"] < 0.5


# --- Sensibilité -------------------------------------------------------------------------------


def test_local_sensitivity_moves_one_factor_at_a_time() -> None:
    r = run(
        decay(),
        {"kind": "sensitivity", "factors": two((9e-4, 1.1e-3), (9, 11)), "responses": [FINAL]},
    )
    low, high = np.array(r["low"])[:, 0], np.array(r["high"])[:, 0]
    np.testing.assert_allclose(low, [10 * math.exp(-1.8), 9 * math.exp(-2)], rtol=1e-4)
    np.testing.assert_allclose(high, [10 * math.exp(-2.2), 11 * math.exp(-2)], rtol=1e-4)


def test_sobol_indices_match_a_linear_model() -> None:
    """y = 3a + b, a et b uniformes sur [0, 1] : S = 9/10 et 1/10, sans interaction."""
    r = run(
        decay(),
        {
            "kind": "sensitivity",
            "method": "sobol",
            "samples": 512,
            "factors": two((0, 1), (0, 1)),
            "responses": [{"name": "y"}, {"name": "constante"}],
        },
        formula(lambda a, b: {"y": 3 * a + b, "constante": 1.0}),
    )
    np.testing.assert_allclose(r["first"][0], [0.9, 0.1], atol=0.03)
    np.testing.assert_allclose(r["total"][0], [0.9, 0.1], atol=0.03)
    assert np.isnan(r["first"][1]).all()  # réponse constante : indices sans objet


def test_sobol_refuses_missing_samples() -> None:
    def partial(a: float, _b: float) -> dict[str, float]:
        if a > 0.5:
            raise ValueError("hors domaine")
        return {"y": a}

    with pytest.raises(AnalysisError, match="hors domaine"):
        run(
            decay(),
            {
                "kind": "sensitivity",
                "method": "sobol",
                "samples": 32,
                "factors": two((0, 1), (0, 1)),
                "responses": [{"name": "y"}],
            },
            formula(partial),
        )


# --- Incertitudes ------------------------------------------------------------------------------


def test_uncertainty_matches_the_lognormal_solution() -> None:
    """ln A(t) = ln A0 - k t : A est log-normale si k est normale. Quantiles exacts."""
    r = run(
        decay(),
        {
            "kind": "uncertainty",
            "factors": [{"path": K, "spread": 1e-4}],
            "samples": 200,
            "responses": [FINAL],
            "limits": [{"response": FINAL, "kind": "at_most", "limit": 10 * math.exp(-2)}],
        },
    )
    s = r["stats"][0]
    assert s["p50"] == pytest.approx(10 * math.exp(-2), rel=5e-3)
    assert s["p975"] == pytest.approx(10 * math.exp(-2 + 1.96 * 0.2), rel=0.03)
    assert s["mean"] == pytest.approx(10 * math.exp(-2 + 0.02), rel=0.01)
    assert s["rank_correlation"][0] == pytest.approx(-1)
    assert r["limits"][0]["probability"] == pytest.approx(0.5, abs=0.02)


# --- Optimisation ------------------------------------------------------------------------------


def test_constrained_optimum_of_a_real_model() -> None:
    """Plus grande charge A0 dont il reste au plus 1 mol/m³ : k maximal, A0 = exp(k t)."""
    r = run(
        decay(),
        {
            "kind": "optimization",
            "factors": two((5e-4, 1.5e-3), (5, 40)),
            "objectives": [{"response": {"name": "A", "stat": "max"}, "goal": "max"}],
            "constraints": [
                {"response": FINAL, "kind": "at_most", "limit": 1000, "unit": "mmol/m**3"}
            ],
            "budget": 150,
        },
    )
    assert r["feasible"] and r["runs"] <= 151
    x, y = r["x"][r["best"]], r["y"][r["best"]]
    assert x[0] == pytest.approx(1.5e-3, rel=5e-3)
    assert x[1] == pytest.approx(math.exp(3), rel=2e-2)
    assert y[1] <= 1 + 1e-5 and r["limits"][0]["active"]
    # Le point rendu est un vrai calcul : la solution exacte en ce point redonne sa valeur.
    assert y[1] == pytest.approx(x[1] * math.exp(-x[0] * 2000), rel=1e-3)


def test_nonlinear_constrained_optimum() -> None:
    """Rosenbrock limité au disque unité : optimum connu en (0,7864 ; 0,6177), f = 0,0457."""
    r = run(
        decay(),
        {
            "kind": "optimization",
            "factors": two((-1.5, 1.5), (-1.5, 1.5)),
            "objectives": [{"response": {"name": "f"}}],
            "constraints": [{"response": {"name": "r2"}, "kind": "at_most", "limit": 1}],
            "budget": 600,
        },
        formula(lambda a, b: {"f": 100 * (b - a * a) ** 2 + (1 - a) ** 2, "r2": a * a + b * b}),
    )
    assert r["y"][r["best"]][0] == pytest.approx(0.0457, abs=2e-3)
    np.testing.assert_allclose(r["x"][r["best"]], [0.7864, 0.6177], atol=0.02)
    assert r["limits"][0]["active"]


def test_impossible_constraints_are_reported_not_hidden() -> None:
    r = run(
        decay(),
        {
            "kind": "optimization",
            "factors": two((1e-4, 2e-4), (10, 20)),
            "objectives": [{"response": FINAL}],
            "constraints": [{"response": FINAL, "kind": "at_most", "limit": 0.1}],
            "budget": 60,
        },
    )
    assert r["feasible"] is False
    assert r["x"][r["best"]][0] == pytest.approx(2e-4, rel=0.1)  # le moins éloigné


def test_two_objectives_give_the_known_front() -> None:
    """Schaffer : f1 = a², f2 = (a - 2)² ; front exact : sqrt(f1) + sqrt(f2) = 2."""
    r = run(
        decay(),
        {
            "kind": "optimization",
            "factors": [{"path": K, "low": -5, "high": 5}],
            "objectives": [{"response": {"name": "f1"}}, {"response": {"name": "f2"}}],
            "budget": 200,
        },
        formula(lambda a, _b: {"f1": a * a, "f2": (a - 2) ** 2}),
    )
    front = np.array([r["y"][i] for i in r["front"]])
    assert len(front) >= 10
    np.testing.assert_allclose(np.sqrt(front).sum(axis=1), 2, atol=1e-3)
    assert front[:, 0].min() < 0.05 and front[:, 1].min() < 0.05  # les deux extrémités


def test_failed_points_are_counted_and_excluded() -> None:
    def partial(a: float, b: float) -> dict[str, float]:
        if a < 0:
            raise ValueError("domaine interdit")
        return {"f": (a - 0.3) ** 2 + b * b}

    r = run(
        decay(),
        {
            "kind": "optimization",
            "factors": two((-1, 1), (-1, 1)),
            "objectives": [{"response": {"name": "f"}}],
            "budget": 150,
        },
        formula(partial),
    )
    assert r["failed"] > 0 and r["error"] == "domaine interdit"
    np.testing.assert_allclose(r["x"][r["best"]], [0.3, 0], atol=0.05)


# --- Convergence et calage ---------------------------------------------------------------------


def slab() -> ModelSpec:
    return ModelSpec(
        model=Heat1D(
            geometry="slab",
            size=q(0.01, "m"),
            cells=10,
            conductivity=q(1.0, "W/(m*K)"),
            density=q(1000.0, "kg/m**3"),
            heat_capacity=q(1000.0, "J/(kg*K)"),
            initial_temperature=q(100.0, "degC"),
            inner=Boundary(kind="symmetry"),
            outer=Boundary(kind="temperature", temperature=q(0.0, "degC")),
            threshold=Threshold(value=q(50.0, "degC"), position=q(0.0, "m")),
        ),
        study=Study(horizon=q(60.0, "s")),
    )


def test_convergence_estimates_the_true_error() -> None:
    """Seuil au centre d'une plaque : temps exact par la série de Fourier (100 termes)."""
    spec = slab()
    n = np.arange(100)
    lam = (n + 0.5) * np.pi

    def centre(fo: float) -> float:
        return float(np.sum(2 * (-1.0) ** n / lam * np.exp(-(lam**2) * fo)))

    lo, hi = 0.1, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if centre(mid) > 0.5 else (lo, mid)
    exact = lo * 0.01**2 / 1e-6
    data = {"kind": "convergence", "response": {"name": "t_threshold"}, "tolerance": 0.5}
    r = run(spec, data)
    assert r["order"] == pytest.approx(2, abs=0.3) and r["verified"]
    assert r["extrapolated"] == pytest.approx(exact, rel=2e-3)
    assert r["error"] == pytest.approx(abs(r["study_value"] - exact), rel=0.2)
    assert not run(spec, data | {"tolerance": r["error"] / 2})["verified"]


def test_irregular_convergence_is_not_extrapolated() -> None:
    """Valeurs 1, 3, 2 : pas d'ordre mesurable, erreur prudente de trois fois l'écart."""
    values = {1.0: 1.0, 2.0: 3.0, 4.0: 2.0}
    engine = Engine(
        run=lambda _s: Sample({"y": 1.0}, {}, {"y": "K"}),
        refined=lambda _s, _v, factor: Sample({"y": values[factor]}, {}, {"y": "K"}),
        levels={"mesh": ((1.0, 2.0, 4.0), 2.0)},
    )
    data = {"kind": "convergence", "response": {"name": "y"}, "tolerance": 5}
    r = run(decay(), data, engine)
    assert r["order"] is None and r["error"] == 6 and not r["verified"]


def test_convergence_needs_a_mesh() -> None:
    data = {"kind": "convergence", "response": FINAL, "tolerance": 1}
    with pytest.raises(AnalysisError, match="sans objet"):
        run(decay(), data)


def test_calibration_returns_values_intervals_and_fit() -> None:
    truth = simulate_spec(chain(2e-3, 5e-4))
    rows = [
        ",".join(f"{np.interp(t, truth.time_s, truth.series[n]):.8g}" for n in ("A", "B"))
        for t in range(100, 4001, 200)
    ]
    csv = "\n".join(f"{t},{r}" for t, r in zip(range(100, 4001, 200), rows, strict=True))
    r = run(
        chain(1e-3, 1e-3),
        {
            "kind": "calibration",
            "dataset": "essai-1",
            "csv": f"t [s],A [mol/m**3],B [mol/m**3]\n{csv}",
            "factors": [{"path": p, "low": 1e-4, "high": 1e-2} for p in (K1, K2)],
        },
    )
    np.testing.assert_allclose([v["value"] for v in r["values"]], [2e-3, 5e-4], rtol=1e-2)
    assert all(v["low"] <= v["value"] <= v["high"] for v in r["values"])
    assert r["reference"] == "calage sur essai-1"
    assert [f["series"] for f in r["fit"]] == ["A", "B"]


# --- Contrôles ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"factors": [{"path": "model.nope", "low": 0, "high": 1}]}, "chemin introuvable"),
        ({"responses": [{"name": "Z", "stat": "final"}]}, "réponse inconnue"),
        ({"responses": [{"name": "A"}]}, "statistique"),
        ({"factors": two((0, 1), (0, 1)) * 2}, "deux fois"),
        ({"factors": two((0, 1), (0, 1)), "points": 100}, "au plus 5000"),
    ],
)
def test_impossible_analyses_are_refused_before_any_run(
    change: dict[str, Any], message: str
) -> None:
    base = {"kind": "design", "factors": two((0, 1), (0, 1))[:1], "responses": [FINAL]}
    a = ANALYSIS.validate_python(base | change)
    spec = decay()
    assert any(message in p for p in problems(spec, a, available_responses(spec)))


def test_too_long_analyses_stop_early(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter(range(0, 10_000, 10))  # chaque calcul « dure » dix secondes
    fake = SimpleNamespace(monotonic=lambda: float(next(clock)))
    monkeypatch.setattr("sim_core.analysis.time", fake)
    a = {
        "kind": "design",
        "factors": two((0, 1), (0, 1))[:1],
        "points": 50,
        "responses": [{"name": "y"}],
    }
    with pytest.raises(AnalysisError, match="500 s"):
        run(decay(), a, formula(lambda a, _b: {"y": a}))


def diffusion() -> ModelSpec:
    return ModelSpec(
        model=Diffusion1D(
            geometry="slab",
            species="A",
            unit="mol/m**3",
            temperature=q(25.0, "degC"),
            layers=(
                Layer(
                    thickness=q(1.0, "mm"), diffusivity=q(1e-9, "m**2/s"), initial=q(1, "mol/m**3")
                ),
            ),
            inner=MassBoundary(kind="symmetry"),
            outer=MassBoundary(
                kind="reservoir",
                depth=q(5.0, "mm"),
                partition=q(1.0, "dimensionless"),
                initial=q(0.0, "mol/m**3"),
            ),
        ),
        study=Study(horizon=q(100.0, "s"), n_points=5),
    )


@pytest.mark.parametrize(
    "spec", [decay(), slab(), diffusion(), *(from_library(m) for m in LIBRARY.values())]
)
def test_announced_responses_are_those_of_the_solver(spec: ModelSpec) -> None:
    announced = available_responses(spec)
    result = simulate_spec(spec)
    assert [a.name for a in announced if a.series] == list(result.series)
    assert {a.name for a in announced if not a.series} == set(result.outputs)
    assert all(a.unit == result.units[a.name] for a in announced if a.series)


def test_a_varying_thickness_keeps_its_series() -> None:
    """Le nom « flux entrant (x=0.01 m) » change avec l'épaisseur : suivi par sa place."""
    data = slab().model_dump(mode="json")
    data["model"]["threshold"] = None
    r = run(
        ModelSpec.model_validate(data),
        {
            "kind": "design",
            "factors": [{"path": "model.size", "low": 0.005, "high": 0.02}],
            "points": 3,
            "responses": [{"name": "flux entrant (x=0.01 m)", "stat": "final"}],
        },
    )
    assert r["failed"] == 0 and np.isfinite(r["y"]).all()
