"""Base de matériaux : fiches versionnées dont chaque propriété cite sa source.

Une propriété est une constante, une loi (expression vérifiée dimensionnellement) ou une table en
température. Elle porte son domaine de validité, son incertitude publiée et sa source d'origine.
Le catalogue public est le fichier ``catalogue.json`` ; les fiches d'une organisation ont le même
schéma et sont fournies par l'appelant (``lookup``).

Dans une étude, une valeur de source ``material_db`` cite « id@version/propriété (T=293.15 K) ».
``check_materials`` recalcule cette valeur depuis la fiche : une référence inventée ou une valeur
modifiée est refusée.
"""

import itertools
import json
import math
import re
from collections.abc import Callable, Mapping
from functools import cache, cached_property
from importlib import resources
from typing import Annotated, Literal, Self

import pint
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from sim_core.contract import UNITS
from sim_core.expressions import ExpressionError, parse_expression
from sim_core.spec import Law, Quantity, Source, sourced

# Propriété → unité dans laquelle elle est remise à une étude. None : l'unité dépend de la loi
# (une constante de vitesse dépend de l'ordre de la réaction).
PROPERTIES: dict[str, str | None] = {
    "density": "kg/m**3",
    "heat_capacity": "J/(kg*K)",
    "conductivity": "W/(m*K)",
    "diffusivity": "m**2/s",
    "young": "GPa",
    "poisson": "dimensionless",
    "expansion": "1/K",
    "viscosity": "Pa*s",
    "activation_energy": "kJ/mol",
    "rate_constant": None,
}
_SIGNED = {"expansion", "poisson"}  # propriétés qui peuvent être négatives ou nulles

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Constant(_Strict):
    value: float
    unit: str = Field(min_length=1, max_length=64)


class Axis(_Strict):
    """Variable d'une propriété et son domaine de validité ; ``T`` est la température en K."""

    name: str = Field(pattern=r"^[A-Za-z]\w{0,19}$")
    unit: str = Field(min_length=1, max_length=64)
    low: float | None = None
    high: float | None = None
    default: float | None = None  # valeur courante, proposée à l'utilisateur (ex. 101325 Pa)
    label: Text = ""

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.name == "T" and self.unit != "K":
            raise ValueError("la température T s'exprime en K")
        if self.low is not None and self.high is not None and not self.low < self.high:
            raise ValueError(f"{self.name} : bornes du domaine inversées")
        return self


class MaterialProperty(_Strict):
    key: str
    variant: str = Field(default="", max_length=60, pattern=r"^[^():/@]*$")  # sens, nuance…
    unit: str = Field(min_length=1, max_length=64)
    # Exactement une des trois formes.
    value: float | None = None
    expression: str = Field(default="", max_length=500)
    points: tuple[tuple[float, float], ...] = Field(default=(), max_length=100)  # (T en K, valeur)
    parameters: dict[str, Constant] = Field(default={}, max_length=20)
    variables: tuple[Axis, ...] = Field(default=(), max_length=3)
    uncertainty: float | None = Field(default=None, gt=0, le=100)  # %, tel que publié
    citation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    url: str = Field(default="", max_length=500, pattern=r"^(https?://\S+)?$")
    note: Text = ""

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.key not in PROPERTIES:
            raise ValueError(f"propriété inconnue : « {self.key} »")
        if (self.value is not None) + bool(self.expression) + bool(self.points) != 1:
            raise ValueError(f"{self.key} : donner une valeur, une loi ou une table (une seule)")
        names = [a.name for a in self.variables]
        if len(set(names)) != len(names) or set(names) & set(self.parameters):
            raise ValueError(f"{self.key} : un nom de variable est utilisé deux fois")
        self._check_unit()
        if self.points:
            temperatures = [t for t, _ in self.points]
            if len(self.points) < 2 or any(b <= a for a, b in itertools.pairwise(temperatures)):
                raise ValueError(
                    f"{self.key} : une table demande au moins deux températures croissantes"
                )
            axis = self.axis("T")
            if names != ["T"] or axis is None or axis.low is None or axis.high is None:
                raise ValueError(f"{self.key} : une table a T pour seule variable, avec ses bornes")
            if axis.low < temperatures[0] or axis.high > temperatures[-1]:
                raise ValueError(f"{self.key} : le domaine dépasse les températures de la table")
        for at in self._corners():
            self.evaluate(at)
        return self

    def _check_unit(self) -> None:
        expected = PROPERTIES[self.key]
        try:
            q = UNITS.Quantity(1.0, self.unit)
            _ = q * q
            if expected is not None and not q.is_compatible_with(expected):
                raise ValueError(
                    f"{self.key} : unité « {self.unit} » incompatible avec « {expected} »"
                )
            if self.expression:
                _ = self._formula
        except pint.errors.OffsetUnitCalculusError as e:
            raise ValueError(f"{self.key} : unité à décalage interdite : « {self.unit} »") from e
        except pint.errors.UndefinedUnitError as e:
            raise ValueError(f"unité inconnue : « {self.unit} »") from e
        except ExpressionError as e:
            raise ValueError(f"{self.key} : {e}") from e

    @cached_property
    def _formula(self) -> Callable[[Mapping[str, float]], float]:
        units = {a.name: a.unit for a in self.variables}
        units |= {n: c.unit for n, c in self.parameters.items()}
        expression = parse_expression(self.expression, self.unit, units)
        fixed = {n: c.value for n, c in self.parameters.items()}
        return lambda at: float(expression.evaluate(fixed | dict(at)))

    def _corners(self) -> list[dict[str, float]]:
        """Extrémités du domaine (et points d'une table) : une loi fausse à ses propres bornes est
        refusée à la saisie."""
        if self.points:
            axis = self.variables[0]
            low, high = axis.low or 0.0, axis.high or 0.0
            return [{"T": low}, {"T": high}, *({"T": t} for t, _ in self.points if low < t < high)]
        ends: list[dict[str, float]] = [{}]
        for a in self.variables:
            values = {v for v in (a.low, a.high, a.default) if v is not None}
            if not values:
                return []
            ends = [e | {a.name: v} for e in ends for v in values]
        return ends

    def axis(self, name: str) -> Axis | None:
        return next((a for a in self.variables if a.name == name), None)

    def evaluate(self, at: Mapping[str, float]) -> float:
        """Valeur dans l'unité de la fiche ; refuse une condition absente ou hors du domaine."""
        for a in self.variables:
            # Une constante a pu être mesurée sur un intervalle : T n'est alors pas exigée.
            if a.name not in at:
                if self.value is not None:
                    continue
                raise ValueError(f"{self.key} : indiquer {a.name} (en {a.unit})")
            x = at[a.name]
            low = -math.inf if a.low is None else a.low
            high = math.inf if a.high is None else a.high
            if not low <= x <= high:
                raise ValueError(
                    f"{self.key} : {a.name} = {x:g} {a.unit} est hors du domaine de la fiche "
                    f"[{low:g}, {high:g}]"
                )
        if self.value is not None:
            y = self.value
        elif self.points:
            y = _interpolate(self.points, at["T"])
        else:
            y = self._formula({a.name: at[a.name] for a in self.variables})
        if not math.isfinite(y) or (y <= 0 and self.key not in _SIGNED):
            raise ValueError(f"{self.key} : valeur physiquement impossible ({y:g} {self.unit})")
        if self.key == "poisson" and not -1 < y < 0.5:
            raise ValueError("poisson : un coefficient de Poisson est compris entre -1 et 0,5")
        return y


def _interpolate(points: tuple[tuple[float, float], ...], x: float) -> float:
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


Category = Literal["metal", "ceramic", "polymer", "composite", "liquid", "gas", "other"]


class Material(_Strict):
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
    version: int = Field(ge=1)
    name: Name
    category: Category
    composition: Text = ""
    description: Text = ""
    properties: tuple[MaterialProperty, ...] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _check(self) -> Self:
        seen = [(p.key, p.variant) for p in self.properties]
        for key, variant in seen:
            if seen.count((key, variant)) > 1:
                raise ValueError(f"propriété en double : « {key} » {variant}".rstrip())
        return self

    def property(self, key: str, variant: str = "") -> MaterialProperty:
        for p in self.properties:
            if (p.key, p.variant) == (key, variant):
                return p
        raise ValueError(f"{self.name} : pas de propriété « {key} » {variant}".rstrip())


Lookup = Callable[[str, int], Material | None]


@cache
def _catalogue() -> dict[tuple[str, int], Material]:
    text = resources.files("sim_core").joinpath("catalogue.json").read_text(encoding="utf-8")
    sheets = [Material.model_validate(m) for m in json.loads(text)]
    found = {(m.id, m.version): m for m in sheets}
    if len(found) != len(sheets):
        raise ValueError("catalogue : fiche en double")
    return found


def catalogue() -> list[Material]:
    """Dernière version de chaque fiche publique, dans l'ordre du fichier."""
    latest: dict[str, Material] = {}
    for m in _catalogue().values():
        if m.id not in latest or m.version > latest[m.id].version:
            latest[m.id] = m
    return list(latest.values())


def public(material_id: str, version: int) -> Material | None:
    """Fiche publique ; les anciennes versions restent dans le fichier (études déjà faites)."""
    return _catalogue().get((material_id, version))


# --- D'une fiche à une étude --------------------------------------------------------------------


def _reference(m: Material, p: MaterialProperty, at: Mapping[str, float]) -> str:
    text = f"{m.id}@{m.version}/{p.key}" + (f":{p.variant}" if p.variant else "")
    given = [f"{a.name}={float(at[a.name])!r} {a.unit}" for a in p.variables if a.name in at]
    return f"{text} ({', '.join(given)})" if given else text


def as_quantity(m: Material, p: MaterialProperty, at: Mapping[str, float]) -> Quantity:
    """Valeur de la propriété aux conditions ``at``, dans l'unité usuelle."""
    unit = PROPERTIES[p.key] or p.unit
    y = float(UNITS.Quantity(p.evaluate(at), p.unit).to(unit).magnitude)
    # 7 chiffres : bien au-delà de la précision des sources, et lisible dans l'éditeur.
    return Quantity(
        value=float(f"{y:.7g}"),
        unit=unit,
        source=Source.MATERIAL_DB,
        reference=_reference(m, p, at),
    )


def as_law(m: Material, p: MaterialProperty, at: Mapping[str, float]) -> Law:
    """Loi en température de la propriété. Les autres variables (masse molaire…) deviennent des
    paramètres saisis par l'utilisateur, aux valeurs de ``at``."""
    axis = p.axis("T")
    if axis is None or p.value is not None:
        raise ValueError(f"{p.key} : la fiche ne donne pas de loi en température")
    reference = _reference(m, p, {})

    def constant(value: float, unit: str) -> Quantity:
        return Quantity(value=value, unit=unit, source=Source.MATERIAL_DB, reference=reference)

    if p.points:
        expression = _table_expression(p.points)
        parameters = {"y1": constant(1.0, p.unit), "T1": constant(1.0, "K")}
    else:
        expression = p.expression
        parameters = {n: constant(c.value, c.unit) for n, c in p.parameters.items()}
        for a in p.variables:
            if a.name != "T":
                if a.name not in at:
                    raise ValueError(f"{p.key} : indiquer {a.name} (en {a.unit})")
                parameters[a.name] = Quantity(value=at[a.name], unit=a.unit, source=Source.USER)
    for t in (axis.low, axis.high):  # vérifie les autres variables sur leur domaine
        if t is not None:
            p.evaluate({**at, "T": t})
    law = Law(
        expression=expression,
        unit=p.unit,
        parameters=parameters,
        source=Source.MATERIAL_DB,
        reference=reference,
        valid={"T": (axis.low, axis.high)},
    )
    try:
        law.compile({"T": "K"})
    except ExpressionError as e:
        raise ValueError(f"{p.key} : {e}") from e
    return law


def _table_expression(points: tuple[tuple[float, float], ...]) -> str:
    """Interpolation linéaire écrite avec abs() : a + b·T + Σ (saut de pente / 2)·|T - Ti|."""
    slopes = [(y1 - y0) / (x1 - x0) for (x0, y0), (x1, y1) in itertools.pairwise(points)]
    knots = [
        ((after - before) / 2, x)
        for before, after, (x, _) in zip(slopes, slopes[1:], points[1:], strict=False)
    ]
    b = (slopes[0] + slopes[-1]) / 2
    x0, y0 = points[0]
    a = y0 - b * x0 - sum(c * abs(x0 - x) for c, x in knots)
    terms = "".join(f"{c:+.8g}*abs(T/T1-{x:.8g})" for c, x in knots if c)
    if len(terms) > 440 or len(knots) > 9:  # limites de sim_core.expressions
        raise ValueError("table trop longue pour une loi : choisir une valeur à une température")
    return f"y1*({a:.10g}{b:+.10g}*T/T1{terms})"


_REFERENCE = re.compile(
    r"^(?P<id>[a-z0-9-]{1,80})@(?P<version>\d{1,6})/(?P<key>\w+)"
    r"(?::(?P<variant>[^():/@]+))?(?: \((?P<at>[^()]*)\))?$"
)


def resolve(
    reference: str, lookup: Lookup
) -> tuple[Material, MaterialProperty, dict[str, float]] | None:
    """Fiche, propriété et conditions citées par une référence ; None si elle ne mène à rien."""
    m = _REFERENCE.match(reference)
    if m is None:
        return None
    sheet = lookup(m["id"], int(m["version"]))
    if sheet is None:
        return None
    try:
        p = sheet.property(m["key"], m["variant"] or "")
        at = {}
        for part in filter(None, (m["at"] or "").split(", ")):
            name, _, rest = part.partition("=")
            at[name] = float(rest.split(" ")[0])
    except ValueError:
        return None
    return sheet, p, at


def _same(a: Quantity, b: Quantity) -> bool:
    qa, qb = UNITS.Quantity(a.value, a.unit), UNITS.Quantity(b.value, b.unit)
    return qa.is_compatible_with(qb.units) and math.isclose(
        qa.to(qb.units).magnitude, b.value, rel_tol=1e-6
    )


def check_quantity(q: Quantity | Law, lookup: Lookup) -> str | None:
    """Écart entre une valeur de source ``material_db`` et la fiche qu'elle cite (None : aucun)."""
    found = resolve(q.reference, lookup)
    if found is None:
        return f"la fiche « {q.reference} » est introuvable dans la base de matériaux"
    sheet, p, at = found
    try:
        if isinstance(q, Quantity):
            expected = as_quantity(sheet, p, at)
            return (
                None
                if _same(q, expected)
                else f"la valeur {q.value:g} {q.unit} n'est pas celle de la fiche "
                f"({expected.value:g} {expected.unit}) ; pour une autre valeur, changer la source"
            )
        others = {}
        for a in p.variables:
            given = q.parameters.get(a.name)
            if a.name != "T" and given is not None:
                others[a.name] = float(UNITS.Quantity(given.value, given.unit).to(a.unit).magnitude)
        law = as_law(sheet, p, others)
    except pint.errors.DimensionalityError:
        return "unité incompatible avec celle de la fiche"
    except ValueError as e:
        return str(e)
    # Un paramètre remplacé (calage, essai) porte sa propre source : il n'est plus à la fiche.
    same = (q.expression, q.unit, q.valid) == (law.expression, law.unit, law.valid)
    if not same or q.parameters.keys() != law.parameters.keys():
        return "la loi n'est pas celle de la fiche ; pour une autre loi, changer la source"
    for name, given in q.parameters.items():
        if given.source is Source.MATERIAL_DB and not _same(given, law.parameters[name]):
            return f"le paramètre {name} n'est pas celui de la fiche"
    return None


def check_materials(spec: BaseModel, lookup: Lookup) -> list[str]:
    """Problèmes des valeurs qui déclarent venir de la base de matériaux."""
    problems = []
    laws: list[str] = []
    for path, q in sourced(spec):
        if any(path.startswith(f"{law}.parameters.") for law in laws):
            continue
        if q.source is not Source.MATERIAL_DB:
            continue
        if isinstance(q, Law):
            laws.append(path)
        if (problem := check_quantity(q, lookup)) is not None:
            problems.append(f"{path} : {problem}")
    return problems
