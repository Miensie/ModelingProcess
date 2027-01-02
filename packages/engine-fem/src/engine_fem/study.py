"""Étude par éléments finis décrite par une spécification validée (docs/v2 F17 à F19).

Comme la ModelSpec de sim-core : chaque valeur physique est une grandeur avec unité et source
(sim_core.spec.Quantity) ; les coordonnées de la géométrie sont dans l'unité de la géométrie.
Températures converties en kelvins pour le calcul ; les résultats sont en unités SI, sauf les
concentrations, qui restent dans l'unité déclarée par la diffusion.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self

import numpy as np
import pint
from pydantic import Field, model_validator
from sim_core.analysis import Available, Engine, Sample
from sim_core.contract import UNITS, DomainWarning, FloatArray
from sim_core.expressions import ExpressionError
from sim_core.spec import Law, Property, Quantity
from sim_core.transport1d import validity_warnings

from engine_fem.geometry import FemError, Geometry, Mesh, Name, _Strict, build_mesh

if TYPE_CHECKING:  # scikit-fem et SciPy : chargés au calcul, pas par l'API ni le worker
    from engine_fem.fem import Coef, Discretization, ElasticResult, HeatResult, State


class Material(_Strict):
    """Propriétés d'une sélection de domaines ; seules celles des physiques actives sont exigées.
    Lois : en T (K) pour la chaleur, en C et T pour la diffusivité ; la mécanique est constante."""

    domains: Name
    conductivity: Property | None = None  # W/(m·K)
    density: Property | None = None  # kg/m³
    heat_capacity: Property | None = None  # J/(kg·K)
    # Absente des données si elle est vide : les empreintes des études existantes ne changent pas.
    diffusivity: Property | None = Field(default=None, exclude_if=lambda v: v is None)  # m²/s
    young: Quantity | None = None  # Pa
    poisson: Quantity | None = None  # sans dimension
    expansion: Quantity | None = None  # 1/K


class HeatBoundary(_Strict):
    boundary: Name
    kind: Literal["temperature", "convection", "flux"]
    value: Quantity  # température imposée, température extérieure, ou flux entrant (W/m²)
    h: Quantity | None = None  # W/(m²·K), convection uniquement

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.kind == "convection") != (self.h is not None):
            raise ValueError(
                f"« {self.boundary} » : h est requis pour la convection, et seulement là"
            )
        return self


class InitialValue(_Strict):
    domains: Name
    value: Quantity


class VolumeSource(_Strict):
    """Production dans un domaine, négative si elle consomme ; celles d'un même domaine s'ajoutent.
    Chaleur : W/m³, loi en T, t, x, y (z en 3D). Diffusion : (unité de C)/s, loi en C, T, t, x,
    y (z). Les coordonnées sont en mètres, t en secondes."""

    domains: Name
    value: Property


class Heat(_Strict):
    """Stationnaire sans ``horizon`` ; sinon transitoire (Euler implicite, pas ``step``)."""

    boundaries: list[HeatBoundary] = Field(default_factory=list)
    # Liste ordonnée : aux nœuds communs à deux domaines, le dernier cité l'emporte. Pas de
    # dictionnaire ici, PostgreSQL (JSONB) ne conserve pas l'ordre des clés.
    initial: list[InitialValue] = Field(default_factory=list)
    horizon: Quantity | None = None
    step: Quantity | None = None
    sources: list[VolumeSource] = Field(default_factory=list, exclude_if=lambda v: not v)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.horizon is None) != (self.step is None):
            raise ValueError("régime transitoire : indiquer l'horizon et le pas de temps")
        if self.horizon is not None and not self.initial:
            raise ValueError("régime transitoire : indiquer l'état initial de chaque domaine")
        return self


class MassBoundary(_Strict):
    boundary: Name
    kind: Literal["concentration", "convection", "flux"]
    value: Quantity  # concentration imposée ou extérieure, ou flux entrant ((unité de C)·m/s)
    h: Quantity | None = None  # m/s, convection uniquement

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.kind == "convection") != (self.h is not None):
            raise ValueError(
                f"« {self.boundary} » : h est requis pour la convection, et seulement là"
            )
        return self


class Diffusion(_Strict):
    """Diffusion de Fick d'une espèce, avec réaction : dC/dt = div(D grad C) + r. Stationnaire
    sans ``horizon``. La concentration est continue entre domaines (pas de partage).

    ``temperature`` : milieu isotherme ; absente avec la chaleur, dont le champ stationnaire donne
    alors T aux lois (couplage à sens unique)."""

    species: str = Field(min_length=1, max_length=80)
    unit: str = Field(min_length=1, max_length=64)  # ex. "mol/m**3"
    temperature: Quantity | None = None
    boundaries: list[MassBoundary] = Field(default_factory=list)
    initial: list[InitialValue] = Field(default_factory=list)
    sources: list[VolumeSource] = Field(default_factory=list)
    horizon: Quantity | None = None
    step: Quantity | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        try:
            UNITS.Unit(self.unit)
        except (pint.errors.UndefinedUnitError, ValueError, AssertionError) as e:
            raise ValueError(f"unité de concentration inconnue : « {self.unit} »") from e
        if (self.horizon is None) != (self.step is None):
            raise ValueError("régime transitoire : indiquer l'horizon et le pas de temps")
        if self.horizon is not None and not self.initial:
            raise ValueError("régime transitoire : indiquer l'état initial de chaque domaine")
        return self


class Support(_Strict):
    boundary: Name
    components: list[Literal["x", "y", "z"]] = Field(min_length=1)


class Traction(_Strict):
    boundary: Name
    vector: list[Quantity] = Field(min_length=2, max_length=3)  # Pa


class Mechanics(_Strict):
    supports: list[Support] = Field(min_length=1)
    tractions: list[Traction] = Field(default_factory=list)
    reference_temperature: Quantity | None = None  # dilatation nulle ; requis avec la chaleur
    plane: Literal["stress", "strain"] = "stress"


class Probe(_Strict):
    name: Name
    point: list[float] = Field(min_length=2, max_length=3)  # unité de la géométrie


class Threshold(_Strict):
    """Premier instant où la sonde passe sous (ou au-dessus de) ``value`` : température, ou
    concentration quand c'est la diffusion qui est transitoire."""

    probe: Name
    value: Quantity
    crossing: Literal["below", "above"] = "below"


class FemStudy(_Strict):
    kind: Literal["fem"] = "fem"
    geometry: Geometry
    element_order: Literal[1, 2] = 1
    materials: list[Material] = Field(min_length=1)
    heat: Heat | None = None
    diffusion: Diffusion | None = Field(default=None, exclude_if=lambda v: v is None)
    mechanics: Mechanics | None = None
    probes: list[Probe] = Field(default_factory=list)
    threshold: Threshold | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.heat is None and self.mechanics is None and self.diffusion is None:
            raise ValueError("indiquer au moins une physique (chaleur, diffusion, mécanique)")
        g = self.geometry
        domains = {s.name for s in g.selections if s.kind == "domains"}
        boundaries = {s.name for s in g.selections if s.kind == "boundaries"}
        used_domains = [m.domains for m in self.materials]
        used_boundaries = []
        for physics in (self.heat, self.diffusion):
            if physics:
                used_domains += [i.domains for i in physics.initial]
                used_domains += [s.domains for s in physics.sources]
                used_boundaries += [b.boundary for b in physics.boundaries]
        if self.mechanics:
            used_boundaries += [s.boundary for s in self.mechanics.supports]
            used_boundaries += [t.boundary for t in self.mechanics.tractions]
            if any(len(t.vector) != g.dim for t in self.mechanics.tractions):
                raise ValueError(f"traction : {g.dim} composantes attendues")
            if self.heat and self.mechanics.reference_temperature is None:
                raise ValueError("thermomécanique : indiquer la température de référence")
        if bad := sorted(set(used_domains) - domains):
            raise ValueError(f"sélection(s) de domaines inconnue(s) : {bad}")
        if bad := sorted(set(used_boundaries) - boundaries):
            raise ValueError(f"sélection(s) de frontières inconnue(s) : {bad}")
        if any(len(p.point) != g.dim for p in self.probes):
            raise ValueError(f"sonde : {g.dim} coordonnées attendues")
        if self.threshold and self.threshold.probe not in {p.name for p in self.probes}:
            raise ValueError(f"seuil : sonde « {self.threshold.probe} » inconnue")
        if self.threshold and self.transient is None:
            raise ValueError("un seuil demande un régime transitoire")
        if self.diffusion:
            if self.heat and self.heat.horizon:
                raise ValueError(
                    "chaleur et diffusion ensemble : la chaleur doit être stationnaire "
                    "(retirer son horizon et son pas de temps)"
                )
            if (self.diffusion.temperature is None) != (self.heat is not None):
                raise ValueError(
                    "diffusion : indiquer la température du milieu, ou la physique « heat », "
                    "mais pas les deux"
                )
        self._check_laws()
        return self

    @property
    def transient(self) -> Literal["heat", "diffusion"] | None:
        """Physique transitoire : une seule à la fois (validé ci-dessus)."""
        if self.heat and self.heat.horizon:
            return "heat"
        return "diffusion" if self.diffusion and self.diffusion.horizon else None

    def _check_laws(self) -> None:
        place = source_state(self.geometry.dim)
        concentration = {"C": self.diffusion.unit} if self.diffusion else {}
        found: list[tuple[str, object, dict[str, str]]] = []
        for i, m in enumerate(self.materials):
            for name in ("conductivity", "density", "heat_capacity"):
                found.append((f"materials.{i}.{name}", getattr(m, name), {"T": "K"}))
            if m.diffusivity is not None and not self.diffusion:
                raise ValueError(f"materials.{i}.diffusivity : l'étude n'a pas de diffusion")
            found.append((f"materials.{i}.diffusivity", m.diffusivity, {"T": "K"} | concentration))
        for key, physics in (("heat", self.heat), ("diffusion", self.diffusion)):
            state = {"T": "K"} | place | (concentration if key == "diffusion" else {})
            for i, s in enumerate(physics.sources if physics else []):
                found.append((f"{key}.sources.{i}.value", s.value, state))
        for path, law, state in found:
            if isinstance(law, Law):
                try:
                    law.compile(state)
                except (ExpressionError, ValueError) as e:
                    raise ValueError(f"{path} : {e}") from e


@dataclass(frozen=True)
class FemResult:
    mesh: Mesh
    heat: HeatResult | None
    mechanics: ElasticResult | None
    outputs: dict[str, float]  # SI : K, m, Pa, s ; concentrations dans l'unité de la diffusion
    diffusion: HeatResult | None = None  # même équation que la chaleur, u = C
    warnings: tuple[DomainWarning, ...] = ()


def _si(q: Quantity, unit: str, what: str) -> float:
    try:
        return float(UNITS.Quantity(q.value, q.unit).to(unit).magnitude)
    except pint.errors.DimensionalityError as e:
        raise FemError(f"{what} : unité « {q.unit} » incompatible avec « {unit} »") from e


def _property(study: FemStudy, field: str, unit: str) -> dict[str, float]:
    out = {}
    for m in study.materials:
        q = getattr(m, field)
        if q is None:
            raise FemError(f"matériau « {m.domains} » : propriété « {field} » manquante")
        out[m.domains] = _si(q, unit, f"{m.domains}.{field}")
    return out


def source_state(dim: int) -> dict[str, str]:
    """Variables de temps et d'espace offertes aux lois des sources."""
    return {"t": "s"} | dict.fromkeys("xyz"[:dim], "m")


def _coef(
    p: Property, unit: str, what: str, state: dict[str, str], keys: Mapping[str, str]
) -> Coef:
    """Coefficient du solveur, dans l'unité ``unit``. ``state`` : variables de la loi et unités ;
    ``keys`` : leur nom dans l'état du solveur, s'il diffère."""
    if isinstance(p, Quantity):
        return _si(p, unit, what)
    if not UNITS.Quantity(1.0, p.unit).is_compatible_with(unit):
        raise FemError(f"{what} : unité « {p.unit} » incompatible avec « {unit} »")
    law = p.compile(state)
    constants = {n: c.for_expression()[0] for n, c in p.parameters.items()}
    scale = float(UNITS.Quantity(1.0, p.unit).to(unit).magnitude)

    def evaluate(s: State) -> FloatArray:
        values = constants | {n: s[keys.get(n, n)] for n in state}
        return np.broadcast_to(law.evaluate(values) * scale, s["u"].shape)

    return evaluate


def _laws(
    study: FemStudy, field: str, unit: str, state: dict[str, str], keys: Mapping[str, str]
) -> dict[str, Coef]:
    out: dict[str, Coef] = {}
    for m in study.materials:
        p = getattr(m, field)
        if p is None:
            raise FemError(f"matériau « {m.domains} » : propriété « {field} » manquante")
        out[m.domains] = _coef(p, unit, f"{m.domains}.{field}", state, keys)
    return out


def _crossing_time(time: FloatArray, values: FloatArray, level: float, below: bool) -> float:
    """Premier franchissement, interpolé dans le pas de temps ; NaN s'il n'a pas lieu."""
    hit = values < level if below else values > level
    if not hit.any():
        return math.nan
    i = int(np.argmax(hit))
    if i == 0:
        return float(time[0])
    part = (level - values[i - 1]) / (values[i] - values[i - 1])
    return float(time[i - 1] + part * (time[i] - time[i - 1]))


def _frames(horizon: float, step: float, count: int) -> list[float]:
    """``count`` instants au plus, répartis sur les pas du calcul, bornes comprises."""
    steps = round(horizon / step)
    if count < 2 or steps < 1:
        return []
    return [i * step for i in np.unique(np.linspace(0, steps, count).round()).tolist()]


def _solve_heat(
    study: FemStudy, h: Heat, d: Discretization, probes: dict[str, list[float]], frames: int
) -> HeatResult:
    from engine_fem.fem import HeatProblem, solve_heat

    state, keys = {"T": "K"}, {"T": "u"}
    place = source_state(study.geometry.dim)
    capacity: dict[str, Coef] | None = None
    if h.horizon and h.step:
        rho = _laws(study, "density", "kg/m**3", state, keys)
        cp = _laws(study, "heat_capacity", "J/(kg*K)", state, keys)
        capacity = {k: _product(rho[k], cp[k]) for k in rho}
    t_end = _si(h.horizon, "s", "horizon") if h.horizon else 0.0
    dt = _si(h.step, "s", "pas de temps") if h.step else 0.0
    return solve_heat(
        d,
        HeatProblem(
            conductivity=_laws(study, "conductivity", "W/(m*K)", state, keys),
            capacity=capacity,
            source=[
                (s.domains, _coef(s.value, "W/m**3", f"source.{s.domains}", state | place, keys))
                for s in h.sources
            ],
            temperature={
                b.boundary: _si(b.value, "K", b.boundary)
                for b in h.boundaries
                if b.kind == "temperature"
            },
            convection={
                b.boundary: (_si(b.h, "W/(m**2*K)", b.boundary), _si(b.value, "K", b.boundary))
                for b in h.boundaries
                if b.h is not None
            },
            flux={
                b.boundary: _si(b.value, "W/m**2", b.boundary)
                for b in h.boundaries
                if b.kind == "flux"
            },
            initial={i.domains: _si(i.value, "K", f"initial.{i.domains}") for i in h.initial},
            t_end=t_end,
            dt=dt,
            probes=probes,
            snapshots=_frames(t_end, dt, frames) if dt > 0 else [],
        ),
    )


def _product(a: Coef, b: Coef) -> Coef:
    if not callable(a) and not callable(b):
        return a * b

    def value(c: Coef, s: State) -> FloatArray | float:
        return c(s) if callable(c) else c

    return lambda s: np.asarray(value(a, s) * value(b, s))


def _solve_diffusion(
    study: FemStudy,
    m: Diffusion,
    d: Discretization,
    probes: dict[str, list[float]],
    frames: int,
    heat: HeatResult | None,
) -> HeatResult:
    from engine_fem.fem import HeatProblem, solve_heat

    state, keys = {"C": m.unit, "T": "K"}, {"C": "u", "T": "aux"}
    place = source_state(study.geometry.dim)
    temperature = (
        heat.values
        if heat
        else np.full(d.basis().N, _si(m.temperature, "K", "température") if m.temperature else 0.0)
    )
    t_end = _si(m.horizon, "s", "horizon") if m.horizon else 0.0
    dt = _si(m.step, "s", "pas de temps") if m.step else 0.0
    return solve_heat(
        d,
        HeatProblem(
            conductivity=_laws(study, "diffusivity", "m**2/s", state, keys),
            capacity={x.domains: 1.0 for x in study.materials} if m.horizon else None,
            source=[
                (
                    s.domains,
                    _coef(s.value, f"({m.unit})/s", f"source.{s.domains}", state | place, keys),
                )
                for s in m.sources
            ],
            temperature={
                b.boundary: _si(b.value, m.unit, b.boundary)
                for b in m.boundaries
                if b.kind == "concentration"
            },
            convection={
                b.boundary: (_si(b.h, "m/s", b.boundary), _si(b.value, m.unit, b.boundary))
                for b in m.boundaries
                if b.h is not None
            },
            flux={
                b.boundary: _si(b.value, f"({m.unit})*m/s", b.boundary)
                for b in m.boundaries
                if b.kind == "flux"
            },
            initial={i.domains: _si(i.value, m.unit, f"initial.{i.domains}") for i in m.initial},
            t_end=t_end,
            dt=dt,
            probes=probes,
            snapshots=_frames(t_end, dt, frames) if dt > 0 else [],
            auxiliary=temperature,
        ),
    )


def _warnings(
    study: FemStudy, mesh: Mesh, heat: HeatResult | None, diffusion: HeatResult | None
) -> tuple[DomainWarning, ...]:
    out: list[DomainWarning] = []
    for i, m in enumerate(study.materials):  # chaque loi n'est jugée que dans son domaine
        if heat:
            nodes = np.unique(mesh.cells[mesh.domains[m.domains]])
            low = float(heat.at_vertices(heat.lowest)[nodes].min())
            high = float(heat.at_vertices(heat.highest)[nodes].max())
        elif study.diffusion and study.diffusion.temperature:
            low = high = _si(study.diffusion.temperature, "K", "température")
        else:
            continue
        out += validity_warnings(m, (low, high), f"materials.{i}")
    if diffusion:
        low, high = float(diffusion.lowest.min()), float(diffusion.highest.max())
        if low < -0.01 * max(high, 0.0):
            text = (
                f"La concentration descend à {low:g}, sous zéro : affiner le maillage près des "
                "variations brusques, ou augmenter le pas de temps."
            )
            out.append(DomainWarning("C", text))
    return tuple(out)


def simulate_fem(
    study: FemStudy, mesh_timeout_s: float = 120.0, mesh: Mesh | None = None, frames: int = 0
) -> FemResult:
    """``mesh`` : maillage déjà construit pour cette géométrie (analyses qui varient le reste).
    ``frames`` : nombre maximal d'instants où garder le champ transitoire."""
    from engine_fem.fem import ElasticProblem, discretize, solve_elasticity, volume_weights

    mesh = mesh or build_mesh(study.geometry, mesh_timeout_s)
    d = discretize(mesh, study.element_order)
    scale = float(UNITS.Quantity(1.0, study.geometry.unit).to("m").magnitude)
    probes = {p.name: [c * scale for c in p.point] for p in study.probes}
    outputs: dict[str, float] = {}
    heat = diffusion = None
    if study.heat:
        heat = _solve_heat(study, study.heat, d, probes, frames)
        vertices = heat.at_vertices()
        outputs |= {"T_min": float(vertices.min()), "T_max": float(vertices.max())}
    if study.diffusion:
        diffusion = _solve_diffusion(study, study.diffusion, d, probes, frames, heat)
        vertices = diffusion.at_vertices()
        weights = volume_weights(diffusion.basis)
        outputs |= {
            "C_min": float(vertices.min()),
            "C_max": float(vertices.max()),
            "C_mean": float(weights @ diffusion.values / weights.sum()),
        }
    if th := study.threshold:
        followed = diffusion if study.transient == "diffusion" else heat
        assert followed is not None  # noqa: S101  # garanti par le validateur
        unit = study.diffusion.unit if study.transient == "diffusion" and study.diffusion else "K"
        outputs["t_threshold"] = _crossing_time(
            followed.time_s,
            followed.probes[th.probe],
            _si(th.value, unit, "seuil"),
            th.crossing == "below",
        )
    mechanics = None
    if study.mechanics:
        m = study.mechanics
        mechanics = solve_elasticity(
            d,
            ElasticProblem(
                young=_property(study, "young", "Pa"),
                poisson=_property(study, "poisson", "dimensionless"),
                fixed={s.boundary: s.components for s in m.supports},
                traction={
                    t.boundary: [_si(c, "Pa", t.boundary) for c in t.vector] for t in m.tractions
                },
                expansion=_property(study, "expansion", "1/K") if heat else {},
                temperature=heat,
                reference_temperature=(
                    _si(m.reference_temperature, "K", "température de référence")
                    if m.reference_temperature
                    else 0.0
                ),
                plane=m.plane,
            ),
        )
        outputs |= {
            "displacement_max": float(np.linalg.norm(mechanics.displacement, axis=1).max()),
            "von_mises_max": float(mechanics.von_mises.max()),
        }
    found = _warnings(study, mesh, heat, diffusion)
    return FemResult(mesh, heat, mechanics, outputs, diffusion, found)


# --- Analyses (sim_core.analysis) ----------------------------------------------------------------


def available_responses(study: FemStudy) -> list[Available]:
    """Réponses d'une étude, connues sans la calculer."""
    out = []
    if study.threshold:
        out.append(Available("t_threshold", "s", False))
    if study.heat:
        out += [Available(n, "K", False) for n in ("T_min", "T_max")]
    if study.diffusion:
        out += [Available(n, study.diffusion.unit, False) for n in ("C_min", "C_max", "C_mean")]
    if study.mechanics:
        out.append(Available("displacement_max", "m", False))
        out.append(Available("von_mises_max", "Pa", False))
    if kind := study.transient:
        unit = study.diffusion.unit if kind == "diffusion" and study.diffusion else "K"
        out += [Available(p.name, unit, True) for p in study.probes]
    return out


def _refined(study: FemStudy, variable: str, factor: float) -> FemStudy:
    data = study.model_dump(mode="json")
    if variable == "time_step":
        data[study.transient or "heat"]["step"]["value"] /= factor
        return FemStudy.model_validate(data)
    mesh = data["geometry"]["mesh"]
    for key in ("size_max", "size_min"):
        if mesh[key] is not None:
            mesh[key] /= factor
    for r in mesh["refinements"]:
        r["size"] /= factor
    return FemStudy.model_validate(data)


def fem_engine(study: FemStudy) -> Engine:
    """Moteur des analyses. Les facteurs sont des grandeurs physiques, jamais la géométrie : le
    maillage est construit une seule fois."""
    mesh: list[Mesh] = []

    def sample(s: FemStudy, r: FemResult) -> Sample:
        followed = r.diffusion if s.transient == "diffusion" else r.heat
        series = followed.probes if followed and s.transient else {}
        return Sample(r.outputs, series, {a.name: a.unit for a in available_responses(s)})

    def run(s: FemStudy) -> Sample:
        r = simulate_fem(s, mesh=mesh[0] if mesh else None)
        mesh[:] = [r.mesh]
        return sample(s, r)

    # Maillage : un niveau plus grossier et un plus fin que celui de l'étude (en 3D, un facteur 1,5
    # multiplie déjà les éléments par 3,4). L'ordre dépend de la grandeur et des singularités.
    levels: dict[str, tuple[tuple[float, ...], float | None]] = {
        "mesh": ((1 / 1.5, 1.0, 1.5), None)
    }
    if study.transient:
        levels["time_step"] = ((1.0, 2.0, 4.0), 1.0)  # Euler implicite
    return Engine(
        run=run,
        refined=lambda s, variable, factor: sample(s, simulate_fem(_refined(s, variable, factor))),
        levels=levels,
    )
