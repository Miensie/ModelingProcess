"""Analyses autour d'une étude : plans d'expériences, sensibilité, incertitudes, optimisation,
convergence numérique et calage (module 8, docs/v2-simulation/13).

Une analyse relance le vrai solveur pour chaque point : aucun résultat n'est interpolé ni estimé,
sauf la surface de réponse, donnée à part avec son erreur de validation croisée. Le moteur est
injecté (``Engine``) : noyaux de sim-core ici, éléments finis dans engine_fem.study.

Les facteurs sont des grandeurs de la spécification, désignées par leur chemin et variées dans
leur unité ; les réponses sont en unités SI, comme les résultats des runs.
"""

import itertools
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, Self

import numpy as np
import pint
from pydantic import BaseModel, Field, TypeAdapter, model_validator

from sim_core.calibration import calibrate, read_csv
from sim_core.contract import UNITS, FloatArray, RunResult
from sim_core.models import LIBRARY
from sim_core.spec import (
    Diffusion1D,
    Heat1D,
    Kinetics,
    LibraryModelRef,
    ModelSpec,
    _Strict,
    quantity_at,
    simulate_spec,
    with_value,
)

MAX_RUNS = 5000


class AnalysisError(ValueError):
    """Analyse impossible ; le message s'adresse à l'utilisateur."""


# --- Description d'une analyse ----------------------------------------------------------------

Path = Annotated[str, Field(min_length=1, max_length=200)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
Seed = Annotated[int, Field(ge=0, le=2**31 - 1)]


class Factor(_Strict):
    path: Path
    low: Finite  # dans l'unité de la grandeur
    high: Finite

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.low < self.high:
            raise ValueError(f"« {self.path} » : la borne basse doit être sous la borne haute")
        return self


class Response(_Strict):
    """Nombre tiré d'un run : une grandeur calculée (« value ») ou une statistique d'une série."""

    name: Annotated[str, Field(min_length=1, max_length=200)]
    stat: Literal["value", "final", "min", "max", "mean"] = "value"


class Objective(_Strict):
    response: Response
    goal: Literal["min", "max"] = "min"


class Constraint(_Strict):
    response: Response
    kind: Literal["at_most", "at_least"]
    limit: Finite
    unit: Annotated[str, Field(max_length=100)] = ""  # vide : unité SI de la réponse


class Uncertain(_Strict):
    path: Path
    distribution: Literal["normal", "uniform"] = "normal"
    spread: Annotated[float, Field(gt=0, allow_inf_nan=False)]  # écart type, ou demi-largeur


Factors = Annotated[tuple[Factor, ...], Field(min_length=1, max_length=10)]
Responses = Annotated[tuple[Response, ...], Field(min_length=1, max_length=10)]


class Design(_Strict):
    """Plan d'expériences numériques : grille (balayage), hypercube latin ou composite centré."""

    kind: Literal["design"] = "design"
    method: Literal["grid", "latin_hypercube", "central_composite"] = "grid"
    factors: Factors
    points: int = Field(default=11, ge=2, le=MAX_RUNS)  # par facteur (grille) ou au total
    responses: Responses
    seed: Seed = 0


class Sensitivity(_Strict):
    """« local » : un facteur à la fois ; « sobol » : indices globaux (variance expliquée)."""

    kind: Literal["sensitivity"] = "sensitivity"
    method: Literal["local", "sobol"] = "local"
    factors: Factors
    samples: Literal[32, 64, 128, 256, 512] = 128  # Sobol : (facteurs + 2) * samples calculs
    responses: Responses
    seed: Seed = 0

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.method == "sobol" and len(self.factors) < 2:
            raise ValueError("les indices de Sobol comparent au moins deux facteurs")
        return self


class Uncertainty(_Strict):
    """Monte-Carlo (hypercube latin) : tirages indépendants autour des valeurs de l'étude."""

    kind: Literal["uncertainty"] = "uncertainty"
    factors: Annotated[tuple[Uncertain, ...], Field(min_length=1, max_length=10)]
    samples: int = Field(default=200, ge=20, le=2000)
    responses: Responses
    limits: Annotated[tuple[Constraint, ...], Field(max_length=10)] = ()
    seed: Seed = 0


class Optimization(_Strict):
    """Une ou deux grandeurs à optimiser, sous contraintes, avec un nombre maximal de calculs."""

    kind: Literal["optimization"] = "optimization"
    factors: Factors
    objectives: Annotated[tuple[Objective, ...], Field(min_length=1, max_length=2)]
    constraints: Annotated[tuple[Constraint, ...], Field(max_length=10)] = ()
    budget: int = Field(default=150, ge=20, le=MAX_RUNS)
    seed: Seed = 0


class Convergence(_Strict):
    """Trois niveaux de raffinement ; l'erreur du niveau de l'étude est comparée à la tolérance."""

    kind: Literal["convergence"] = "convergence"
    variable: Literal["mesh", "time_step"] = "mesh"
    response: Response
    tolerance: Annotated[float, Field(gt=0, allow_inf_nan=False)]  # unité SI de la réponse


class CalibrationAnalysis(_Strict):
    kind: Literal["calibration"] = "calibration"
    factors: Factors  # grandeurs à caler, avec leurs bornes
    dataset: Annotated[str, Field(min_length=1, max_length=200)]
    csv: Annotated[str, Field(min_length=1, max_length=1_000_000)]


Analysis = Annotated[
    Design | Sensitivity | Uncertainty | Optimization | Convergence | CalibrationAnalysis,
    Field(discriminator="kind"),
]
ANALYSIS: TypeAdapter[Analysis] = TypeAdapter(Analysis)


# --- Moteur ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sample:
    """Résultat d'un calcul, réduit à ce que lisent les analyses. ``series`` est ordonné."""

    outputs: Mapping[str, float]
    series: Mapping[str, FloatArray]
    units: Mapping[str, str]


@dataclass(frozen=True)
class Engine:
    """``run`` lève ValueError si le calcul échoue. ``refined(spec, variable, facteur)`` résout
    avec un maillage ou un pas de temps divisé par le facteur."""

    run: Callable[[Any], Sample]
    refined: Callable[[Any, str, float], Sample]
    # Facteurs de raffinement et ordre théorique (None s'il dépend de la grandeur), par variable.
    levels: Mapping[str, tuple[tuple[float, ...], float | None]] = field(default_factory=dict)


@dataclass(frozen=True)
class Available:
    name: str
    unit: str
    series: bool


def available_responses(spec: ModelSpec) -> list[Available]:
    """Réponses d'une étude, connues sans la calculer (contrôles et choix dans l'interface)."""
    m = spec.model
    if isinstance(m, LibraryModelRef):
        model = LIBRARY[m.model_id]
        return [Available(v.name, v.unit, False) for v in model.outputs] + [
            Available(v.name, v.unit, True) for v in model.states
        ]
    threshold = [Available("t_threshold", "s", False)] if m.threshold else []
    if isinstance(m, Kinetics):
        species = [Available(n, m.unit, True) for n in m.species]
        return [*threshold, *species, Available("T", "K", True)]

    def metres(value: float, unit: str) -> float:
        return float(UNITS.Quantity(value, unit).to("m").magnitude)

    thicknesses = [m.size] if isinstance(m, Heat1D) else [la.thickness for la in m.layers]
    length = sum(metres(q.value, q.unit) for q in thicknesses)
    symbol, unit = ("T", "K") if isinstance(m, Heat1D) else ("C", m.unit)
    flux = "W/m**2" if isinstance(m, Heat1D) else f"({m.unit})*m/s"
    probes = [metres(q.value, q.unit) for q in m.probes] or [0.0, length]
    out = [Available(f"{symbol}(x={x:g} m)", unit, True) for x in probes]
    out.append(Available(f"{symbol} moyen", unit, True))
    out.append(Available("flux entrant (x=0)", flux, True))
    out.append(Available(f"flux entrant (x={length:g} m)", flux, True))
    if isinstance(m, Diffusion1D):
        for side, name in ((m.inner, "intérieur"), (m.outer, "extérieur")):
            if side.kind == "reservoir":
                out.append(Available(f"{symbol} du milieu ({name})", unit, True))
    return threshold + out


def _sample(spec: ModelSpec, result: RunResult) -> Sample:
    if result.status != "converged":
        raise AnalysisError(result.message)
    units = dict(result.units) | {a.name: a.unit for a in available_responses(spec) if not a.series}
    return Sample(result.outputs, result.series, units)


def _refined_1d(spec: ModelSpec, _variable: str, factor: float) -> Sample:
    from sim_core.transport1d import simulate_1d  # évite un import circulaire

    # Intégration en temps resserrée : l'erreur mesurée est celle de l'espace.
    tight = spec.model_copy(
        update={"study": spec.study.model_copy(update={"rtol": 1e-10, "atol": 1e-10})}
    )
    return _sample(spec, simulate_1d(tight, int(factor)))


def core_engine(spec: ModelSpec) -> Engine:
    spatial = isinstance(spec.model, Heat1D | Diffusion1D)
    return Engine(
        run=lambda s: _sample(s, simulate_spec(s)),
        refined=_refined_1d,
        levels={"mesh": ((1.0, 2.0, 4.0), 2.0)} if spatial else {},
    )


# --- Contrôles ---------------------------------------------------------------------------------


def planned_runs(a: Analysis) -> int:
    """Nombre maximal de calculs, hors calcul de référence."""
    if isinstance(a, Design):
        k = len(a.factors)
        if a.method == "grid":
            return int(a.points**k)
        return a.points if a.method == "latin_hypercube" else 2**k + 2 * k + 1
    if isinstance(a, Sensitivity):
        k = len(a.factors)
        return 2 * k if a.method == "local" else a.samples * (k + 2)
    if isinstance(a, Uncertainty):
        return a.samples
    if isinstance(a, Optimization):
        return a.budget
    if isinstance(a, Convergence):
        return 3
    return 20 * (len(a.factors) + 1)  # estimation : moindres carrés, jacobienne par différences


def _responses(a: Analysis) -> list[Response]:
    """Réponses d'une analyse, sans doublon : colonnes du tableau des calculs."""
    found: list[Response] = []
    if isinstance(a, Design | Sensitivity):
        found = list(a.responses)
    elif isinstance(a, Uncertainty):
        found = [*a.responses, *(c.response for c in a.limits)]
    elif isinstance(a, Optimization):
        found = [*(o.response for o in a.objectives), *(c.response for c in a.constraints)]
    elif isinstance(a, Convergence):
        found = [a.response]
    return list(dict.fromkeys(found))


def _limit(c: Constraint, unit: str) -> float:
    try:
        return float(UNITS.Quantity(c.limit, c.unit or unit).to(unit).magnitude)
    except (pint.errors.DimensionalityError, pint.errors.UndefinedUnitError) as e:
        raise ValueError(f"limite : unité « {c.unit} » incompatible avec « {unit} »") from e


def problems(spec: BaseModel, a: Analysis, available: Sequence[Available]) -> list[str]:
    """Tout ce qui empêche l'analyse, trouvé sans aucun calcul."""
    out = []
    factors = () if isinstance(a, Convergence) else a.factors
    if len({f.path for f in factors}) < len(factors):
        out.append("une même grandeur est citée deux fois")
    # Ces deux analyses partent de la valeur de l'étude : elle doit être entre les bornes.
    around = isinstance(a, CalibrationAnalysis | Sensitivity)
    for f in factors:
        try:
            q = quantity_at(spec, f.path)
        except ValueError as e:
            out.append(str(e))
            continue
        if around and isinstance(f, Factor) and not f.low <= q.value <= f.high:
            out.append(f"« {f.path} » : la valeur de l'étude ({q.value:g}) sort des bornes")
    known = {x.name: x for x in available}
    for r in _responses(a):
        if r.name not in known:
            out.append(f"réponse inconnue : « {r.name} »")
        elif known[r.name].series == (r.stat == "value"):
            out.append(f"« {r.name} » : statistique « {r.stat} » impossible pour cette réponse")
    if isinstance(a, Optimization | Uncertainty):
        for c in a.constraints if isinstance(a, Optimization) else a.limits:
            if c.response.name in known:
                try:
                    _limit(c, known[c.response.name].unit)
                except ValueError as e:
                    out.append(str(e))
    if isinstance(a, Optimization) and len({o.response for o in a.objectives}) < len(a.objectives):
        out.append("les deux objectifs doivent porter sur des réponses différentes")
    if isinstance(a, CalibrationAnalysis):
        if not isinstance(spec, ModelSpec):
            out.append("le calage n'est pas disponible pour les éléments finis")
        try:
            series = {x.name for x in available if x.series}
            out += [
                f"la série « {o.series} » n'existe pas dans les résultats du modèle"
                for o in read_csv(a.csv)
                if o.series not in series
            ]
        except ValueError as e:
            out.append(str(e))
    if (n := planned_runs(a)) > MAX_RUNS:
        out.append(f"{n} calculs demandés : au plus {MAX_RUNS}")
    return out


# --- Exécution ---------------------------------------------------------------------------------


class _BudgetSpentError(Exception):
    pass


class _Runs:
    """Lance les calculs, garde chaque point, compte les échecs et surveille le temps."""

    def __init__(self, engine: Engine, spec: BaseModel, a: Analysis, limit_s: float) -> None:
        self.engine, self.spec, self.limit_s = engine, spec, limit_s
        self.paths = [] if isinstance(a, Convergence) else [f.path for f in a.factors]
        self.responses = _responses(a)
        self.planned = planned_runs(a)
        self.quantities = [quantity_at(spec, p) for p in self.paths]
        base = engine.run(spec)  # un échec ici est celui de l'étude : message rendu tel quel
        self.names = list(base.series)
        self.units = [base.units.get(r.name, "") for r in self.responses]
        self.base = self.read(base)
        self.start = time.monotonic()  # après la référence, qui paie aussi le maillage
        self.x: list[FloatArray] = []
        self.y: list[FloatArray] = []
        self.failed = 0
        self.error = ""
        self._seen: dict[bytes, FloatArray] = {}

    def read(self, s: Sample) -> FloatArray:
        # Par position : le nom d'une série 1D contient l'abscisse, qui peut être un facteur.
        series = dict(zip(self.names, s.series.values(), strict=True))
        out = []
        for r in self.responses:
            if r.stat == "value":
                out.append(float(s.outputs[r.name]))
            else:
                v = series[r.name]
                out.append(float(v[-1] if r.stat == "final" else getattr(np, r.stat)(v)))
        return np.array(out)

    def __call__(self, x: FloatArray) -> FloatArray:
        """Réponses au point ``x`` (unités des facteurs) ; NaN si le calcul échoue."""
        key = x.tobytes()
        if key in self._seen:
            return self._seen[key]
        if len(self.x) >= self.planned:
            raise _BudgetSpentError
        try:
            spec = self.spec
            for p, v in zip(self.paths, x, strict=True):
                spec = with_value(spec, p, float(v))
            y = self.read(self.engine.run(spec))
        except (ValueError, ArithmeticError, RuntimeError) as e:
            y = np.full(len(self.responses), np.nan)
            self.failed += 1
            self.error = self.error or str(e).splitlines()[0]
        self._seen[key] = y
        self.x.append(x.copy())
        self.y.append(y)
        n, elapsed = len(self.x), time.monotonic() - self.start
        # Deux secondes de recul : les tout premiers calculs ne sont pas représentatifs.
        if n >= 3 and elapsed > 2 and (total := elapsed / n * self.planned) > self.limit_s:
            raise AnalysisError(
                f"{self.planned} calculs demanderaient environ {total:.0f} s, au-delà du délai de "
                f"{self.limit_s:.0f} s : réduire leur nombre, ou alléger le maillage"
            )
        return y

    def all(self, points: FloatArray) -> FloatArray:
        ys = np.array([self(x) for x in points])
        if self.failed == len(self.x):
            raise AnalysisError(f"aucun calcul n'a abouti : {self.error}")
        return ys

    def summary(self) -> dict[str, Any]:
        return {
            "factors": [
                {"path": p, "unit": q.unit, "value": q.value}
                for p, q in zip(self.paths, self.quantities, strict=True)
            ],
            "responses": [
                {"name": r.name, "stat": r.stat, "unit": u, "base": float(b)}
                for r, u, b in zip(self.responses, self.units, self.base, strict=True)
            ],
            "runs": len(self.x) + 1,
            "failed": self.failed,
            "error": self.error,
            "x": [x.tolist() for x in self.x],
            "y": [y.tolist() for y in self.y],
        }


def _bounds(factors: Sequence[Factor]) -> tuple[FloatArray, FloatArray]:
    return np.array([f.low for f in factors]), np.array([f.high for f in factors])


def _design_points(a: Design) -> FloatArray:
    """Points du plan, en coordonnées réduites [0, 1]."""
    from scipy.stats import qmc  # à l'appel : l'API et le worker ne calculent pas

    k = len(a.factors)
    if a.method == "grid":
        return np.array(list(itertools.product(np.linspace(0.0, 1.0, a.points), repeat=k)))
    if a.method == "latin_hypercube":
        return np.asarray(qmc.LatinHypercube(k, rng=a.seed).random(a.points), dtype=np.float64)
    # Composite à faces centrées : reste dans les bornes. Un seul point au centre, un calcul
    # déterministe n'ayant pas d'erreur de répétition.
    corners = list(itertools.product((0.0, 1.0), repeat=k))
    faces = [[v if j == i else 0.5 for j in range(k)] for i in range(k) for v in (0.0, 1.0)]
    return np.array([*corners, *faces, [0.5] * k])


def _surface(z: FloatArray, y: FloatArray) -> dict[str, Any] | None:
    """Polynôme de degré 2 (ou 1) en coordonnées réduites [-1, 1], ajusté par moindres carrés.
    ``q2`` vient de la validation croisée « un point retiré », exacte pour un modèle linéaire."""
    ok = np.isfinite(y)
    z, y = z[ok], y[ok]
    if y.size < 3 or np.ptp(y) == 0:
        return None
    k = z.shape[1]
    linear: list[tuple[int, ...]] = [(i,) for i in range(k)]
    quadratic = [*linear, *itertools.combinations_with_replacement(range(k), 2)]
    for terms in (quadratic, linear):
        x = np.column_stack([np.ones(y.size), *(np.prod(z[:, t], axis=1) for t in terms)])
        if y.size <= x.shape[1] or np.linalg.matrix_rank(x) < x.shape[1]:
            continue
        leverage = np.sum(np.linalg.qr(x)[0] ** 2, axis=1)
        if np.any(leverage > 1 - 1e-9):
            continue
        coefficients = np.linalg.lstsq(x, y, rcond=None)[0]
        residual = y - x @ coefficients
        total = float(np.sum((y - y.mean()) ** 2))
        press = float(np.sum((residual / (1 - leverage)) ** 2))
        return {
            "terms": [list(t) for t in terms],
            "constant": float(coefficients[0]),
            "coefficients": coefficients[1:].tolist(),
            "r2": 1 - float(residual @ residual) / total,
            "q2": 1 - press / total,
            "rmse_cv": math.sqrt(press / y.size),
        }
    return None


def _run_design(runs: _Runs, a: Design) -> dict[str, Any]:
    u = _design_points(a)
    lo, hi = _bounds(a.factors)
    y = runs.all(lo + u * (hi - lo))
    return {
        "method": a.method,
        "bounds": [[f.low, f.high] for f in a.factors],
        "surfaces": [_surface(2 * u - 1, y[:, j]) for j in range(y.shape[1])],
    }


def _run_sensitivity(runs: _Runs, a: Sensitivity) -> dict[str, Any]:
    from scipy.stats import (  # à l'appel : l'API et le worker ne calculent pas
        sobol_indices,
        uniform,
    )

    common = {"method": a.method, "bounds": [[f.low, f.high] for f in a.factors]}
    if a.method == "local":
        base = np.array([q.value for q in runs.quantities])
        points = np.repeat(base[None, :], 2 * base.size, axis=0)
        for i, f in enumerate(a.factors):
            points[2 * i, i], points[2 * i + 1, i] = f.low, f.high
        y = runs.all(points)
        return common | {"low": y[0::2].tolist(), "high": y[1::2].tolist()}

    def evaluate(x: FloatArray) -> FloatArray:
        y = runs.all(x.T)
        if runs.failed:  # les indices n'ont pas de sens si des tirages manquent
            raise AnalysisError(
                f"indices de Sobol impossibles, un calcul a échoué : {runs.error} "
                "(resserrer les bornes)"
            )
        if not np.all(np.isfinite(y)):
            raise AnalysisError(
                "indices de Sobol impossibles : une réponse n'est pas définie sur tout le domaine "
                "(seuil jamais atteint ?), resserrer les bornes"
            )
        return y.T

    with np.errstate(divide="ignore", invalid="ignore"):  # réponse constante : traitée ensuite
        result = sobol_indices(
            func=evaluate,
            n=a.samples,
            dists=[uniform(loc=f.low, scale=f.high - f.low) for f in a.factors],  # type: ignore[misc]
            rng=a.seed,
        )
    # Réponse constante : variance nulle, indices sans objet (rendus en NaN).
    constant = np.ptp(np.array(runs.y), axis=0) == 0
    shape = (len(runs.responses), len(a.factors))
    first = np.array(result.first_order, dtype=np.float64).reshape(shape)
    total = np.array(result.total_order, dtype=np.float64).reshape(shape)
    first[constant] = total[constant] = np.nan
    return common | {"first": first.tolist(), "total": total.tolist()}


def _run_uncertainty(runs: _Runs, a: Uncertainty) -> dict[str, Any]:
    from scipy.stats import norm, qmc, spearmanr  # à l'appel : l'API et le worker ne calculent pas

    u = qmc.LatinHypercube(len(a.factors), rng=a.seed).random(a.samples)
    x = np.empty_like(u)
    for j, (f, q) in enumerate(zip(a.factors, runs.quantities, strict=True)):
        if f.distribution == "normal":
            x[:, j] = norm.ppf(u[:, j], loc=q.value, scale=f.spread)
        else:
            x[:, j] = q.value + (2 * u[:, j] - 1) * f.spread
    y = runs.all(x)
    stats: list[dict[str, Any]] = []
    for j in range(y.shape[1]):
        ok = np.isfinite(y[:, j])
        v = y[ok, j]
        if v.size < 3:
            stats.append({"count": int(v.size)})
            continue
        low, median, high = np.percentile(v, [2.5, 50, 97.5])
        varies = np.ptp(v) > 0
        stats.append(
            {
                "count": int(v.size),
                "mean": float(v.mean()),
                "std": float(v.std(ddof=1)),
                "p025": float(low),
                "p50": float(median),
                "p975": float(high),
                "rank_correlation": [
                    float(spearmanr(x[ok, i], v).statistic) if varies else math.nan
                    for i in range(x.shape[1])
                ],
            }
        )
    limits = []
    for c in a.limits:
        j = runs.responses.index(c.response)
        limit = _limit(c, runs.units[j])
        # Un calcul en échec ou un seuil jamais atteint (NaN) ne respecte pas la limite.
        met = y[:, j] <= limit if c.kind == "at_most" else y[:, j] >= limit
        limits.append(
            {"response": j, "kind": c.kind, "limit": limit, "probability": float(met.mean())}
        )
    return {
        "spreads": [{"distribution": f.distribution, "spread": f.spread} for f in a.factors],
        "stats": stats,
        "limits": limits,
    }


VIOLATION_TOL = 1e-6  # relative à la limite


def _run_optimization(runs: _Runs, a: Optimization) -> dict[str, Any]:
    """Recherche globale (évolution différentielle), puis locale sans dérivées (COBYQA). Deux
    objectifs : front par la méthode des ε-contraintes. Seuls des points calculés sont rendus."""
    from scipy.optimize import (  # à l'appel : l'API et le worker ne calculent pas
        NonlinearConstraint,
        differential_evolution,
        minimize,
    )
    from scipy.stats import qmc

    lo, hi = _bounds(a.factors)
    k = len(a.factors)
    sign = np.array([1.0 if o.goal == "min" else -1.0 for o in a.objectives])
    columns = [runs.responses.index(o.response) for o in a.objectives]
    limits = [
        (j := runs.responses.index(c.response), _limit(c, runs.units[j]), c.kind)
        for c in a.constraints
    ]

    def split(y: FloatArray) -> tuple[FloatArray, FloatArray]:
        """(objectifs à minimiser, écarts relatifs aux limites) d'un ou de plusieurs points."""
        g = [
            (y[..., j] - v) / (abs(v) or 1.0) * (1.0 if kind == "at_most" else -1.0)
            for j, v, kind in limits
        ]
        return sign * y[..., columns], np.stack(g, axis=-1) if g else np.zeros((*y.shape[:-1], 1))

    def at(u: FloatArray) -> tuple[FloatArray, FloatArray]:
        return split(runs(lo + np.clip(u, 0.0, 1.0) * (hi - lo)))

    def archive() -> tuple[FloatArray, FloatArray, FloatArray]:
        f, g = split(np.array(runs.y))
        return (np.array(runs.x) - lo) / (hi - lo), f, g.max(axis=1)

    def pick(cost: FloatArray, violation: FloatArray) -> int:
        """Meilleur point qui respecte les limites, sinon le moins éloigné de les respecter."""
        good = (violation <= VIOLATION_TOL) & np.isfinite(cost)
        if good.any():
            return int(np.argmin(np.where(good, cost, np.inf)))
        return int(np.argmin(np.where(np.isfinite(violation), violation, np.inf)))

    box = [(0.0, 1.0)] * k

    def search(objective: int, calls: int) -> None:
        size = max(5, min(8 * k, calls // 3))
        population = qmc.LatinHypercube(k, rng=a.seed + objective).random(size)
        study = np.array([q.value for q in runs.quantities])
        if np.all((study >= lo) & (study <= hi)):
            population[0] = (study - lo) / (hi - lo)  # le point de l'étude est toujours comparé
        within = NonlinearConstraint(lambda u: np.nan_to_num(at(u)[1], nan=1e6), -np.inf, 0.0)
        differential_evolution(
            lambda u: float(np.nan_to_num(at(u)[0][objective], nan=np.inf)),
            box,
            init=population,
            maxiter=max(1, calls // size - 1),
            polish=False,
            rng=a.seed,
            constraints=within if limits else (),
        )

    def refine(objective: int, calls: int, cap: float | None = None) -> None:
        """Recherche locale depuis le meilleur point connu ; ``cap`` borne le second objectif."""
        if calls < 2 * k + 3:
            return
        u, f, violation = archive()
        if cap is not None:
            violation = np.maximum(violation, f[:, 1] - cap)
        scale = float(np.nanmax(np.abs(f[:, objective]))) or 1.0

        def within(v: FloatArray) -> FloatArray:
            f, g = at(v)
            return g if cap is None else np.append(g, (f[1] - cap) / (abs(cap) or 1.0))

        minimize(  # type: ignore[call-overload]  # options propres à COBYQA, absentes des stubs
            lambda v: float(at(v)[0][objective]) / scale,
            u[pick(f[:, objective], violation)],
            method="COBYQA",
            bounds=box,
            constraints=NonlinearConstraint(within, -np.inf, 0.0),
            options={"maxfev": calls, "initial_tr_radius": 0.1, "final_tr_radius": 1e-4},
        )

    def left() -> int:
        return a.budget - len(runs.x)

    try:
        for i in range(len(columns)):
            search(i, int(0.65 * a.budget) // len(columns))
        if not any(np.isfinite(y).all() for y in runs.y):
            raise AnalysisError(
                "aucun calcul n'a donné toutes les réponses demandées entre ces bornes "
                f"({runs.error or 'seuil jamais atteint'})"
            )
        if len(columns) == 1:
            refine(0, left())
        else:
            _, f, violation = archive()
            f = f[(violation <= VIOLATION_TOL) & np.isfinite(f).all(axis=1)]
            if len(f):
                levels = np.linspace(f[:, 1].min(), f[np.argmin(f[:, 0]), 1], 8)
                for n, level in enumerate(levels):
                    refine(0, left() // (len(levels) - n), float(level))
    except _BudgetSpentError:
        pass
    _, f, violation = archive()
    best = pick(f[:, 0], violation)
    good = np.flatnonzero((violation <= VIOLATION_TOL) & np.isfinite(f).all(axis=1))
    front = [
        int(i)
        for i in good
        if not np.any(np.all(f[good] <= f[i], axis=1) & np.any(f[good] < f[i], axis=1))
    ]
    x, margin = runs.x[best], 1e-3 * (hi - lo)
    return {
        "bounds": [[f.low, f.high] for f in a.factors],
        "objectives": [
            {"response": j, "goal": o.goal} for j, o in zip(columns, a.objectives, strict=True)
        ],
        "feasible": bool(good.size),
        "best": best,
        "at_bound": ((x - lo <= margin) | (hi - x <= margin)).tolist(),
        "limits": [
            {
                "response": j,
                "kind": kind,
                "limit": v,
                "active": bool(abs(runs.y[best][j] - v) <= 1e-3 * abs(v)),
            }
            for j, v, kind in limits
        ],
        "front": sorted(front, key=lambda i: f[i, 0]) if len(columns) == 2 else [],
    }


def _run_convergence(runs: _Runs, a: Convergence) -> dict[str, Any]:
    if a.variable not in runs.engine.levels:
        raise AnalysisError(
            "étude de convergence sans objet : ce calcul n'a pas de maillage ou de pas à raffiner"
        )
    factors, expected = runs.engine.levels[a.variable]
    values = [
        float(runs.read(runs.engine.refined(runs.spec, a.variable, factor))[0])
        for factor in factors
    ]
    if not all(math.isfinite(v) for v in values):
        raise AnalysisError("la réponse n'est pas définie à tous les niveaux de raffinement")
    coarse, medium, fine = values
    study = values[factors.index(1.0)]
    ratio = factors[1] / factors[0]
    order = extrapolated = None
    first, second = coarse - medium, medium - fine
    if max(abs(first), abs(second)) <= 1e-9 * max(abs(v) for v in values):
        extrapolated = fine  # déjà indépendant du raffinement
    elif first * second > 0 and abs(first) > abs(second):
        order = math.log(first / second) / math.log(ratio)
        extrapolated = fine - second / (ratio**order - 1)
    # Sans décroissance régulière, l'extrapolation n'a pas de sens : trois fois l'écart observé,
    # estimation prudente d'Eça et Hoekstra (J. Comput. Phys. 262, 2014).
    spread = max(values) - min(values)
    error = 3 * spread if extrapolated is None else abs(study - extrapolated)
    return {
        "variable": a.variable,
        "levels": [{"factor": f, "value": v} for f, v in zip(factors, values, strict=True)],
        "order": order,
        "expected_order": expected,
        "extrapolated": extrapolated,
        "study_value": study,
        "error": error,
        "tolerance": a.tolerance,
        "verified": error <= a.tolerance,
    }


def _run_calibration(spec: ModelSpec, a: CalibrationAnalysis) -> dict[str, Any]:
    observations = read_csv(a.csv)
    paths = [f.path for f in a.factors]
    bounds = {f.path: (f.low, f.high) for f in a.factors}
    try:
        fit = calibrate(spec, paths, observations, a.dataset, bounds)
    except ValueError as e:
        raise AnalysisError(str(e)) from e
    after = simulate_spec(fit.spec)
    return {
        "dataset": a.dataset,
        "reference": quantity_at(fit.spec, paths[0]).reference,
        "success": fit.success,
        "points": fit.n_points,
        "rmse": fit.rmse,
        "values": [
            {
                "path": p,
                "unit": fit.units[i],
                "start": quantity_at(spec, p).value,
                "value": float(fit.values[i]),
                "std": float(fit.standard_errors[i]),
                "low": float(fit.confidence_95[i, 0]),
                "high": float(fit.confidence_95[i, 1]),
            }
            for i, p in enumerate(paths)
        ],
        "correlation": fit.correlation.tolist(),
        "fit": [
            {
                "series": o.series,
                "unit": after.units[o.series],
                "time_s": o.time_s.tolist(),
                "measured": np.asarray(
                    UNITS.Quantity(o.values, o.unit).to(after.units[o.series]).magnitude
                ).tolist(),
                "model_time_s": after.time_s.tolist(),
                "model": after.series[o.series].tolist(),
            }
            for o in observations
        ],
    }


def analyse(engine: Engine, spec: BaseModel, a: Analysis, limit_s: float) -> dict[str, Any]:
    """Exécute l'analyse. ``limit_s`` : temps disponible, comparé à l'estimation dès les premiers
    calculs pour ne pas consommer tout le délai en vain."""
    if isinstance(a, CalibrationAnalysis):
        if not isinstance(spec, ModelSpec):
            raise AnalysisError("le calage n'est pas disponible pour les éléments finis")
        return {"kind": a.kind, **_run_calibration(spec, a)}
    runs = _Runs(engine, spec, a, limit_s)
    if isinstance(a, Design):
        specific = _run_design(runs, a)
    elif isinstance(a, Sensitivity):
        specific = _run_sensitivity(runs, a)
    elif isinstance(a, Uncertainty):
        specific = _run_uncertainty(runs, a)
    elif isinstance(a, Optimization):
        specific = _run_optimization(runs, a)
    else:
        specific = _run_convergence(runs, a)
    return {"kind": a.kind, **runs.summary(), **specific}
