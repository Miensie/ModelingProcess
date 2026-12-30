"""Base de matériaux : catalogue public (sim_core.materials) et fiches de l'organisation (M3).

Une étude ne reçoit que des valeurs calculées ici depuis une fiche, avec leur référence ;
``check`` les recalcule à l'enregistrement de l'étude.
"""

import uuid
from typing import Annotated, Any, Literal

from engine_fem.study import FemStudy
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, ValidationError
from sim_core.materials import (
    Category,
    Lookup,
    Material,
    MaterialProperty,
    as_law,
    as_quantity,
    catalogue,
    check_materials,
    public,
    resolve,
)
from sim_core.spec import ModelSpec, Source, sourced
from sqlalchemy import func, select

from industria_api import audit
from industria_api.deps import OrgContext, listed, now, require, unprocessable
from industria_api.i18n import tr
from industria_api.library import pretty_unit
from industria_api.security import Permission
from industria_api.tables import MaterialRow, MaterialVersion, new_id

router = APIRouter(prefix="/api/materials", tags=["materials"])

Viewer = Annotated[OrgContext, Depends(require(Permission.VIEW))]
Editor = Annotated[OrgContext, Depends(require(Permission.EDIT))]

OWN = "org-"  # préfixe des fiches de l'organisation, absent du catalogue public
CURVE_POINTS = 41
LABELS = {
    "density": "Masse volumique",
    "heat_capacity": "Capacité thermique",
    "conductivity": "Conductivité thermique",
    "diffusivity": "Coefficient de diffusion",
    "young": "Module d'Young",
    "poisson": "Coefficient de Poisson",
    "expansion": "Dilatation linéaire",
    "viscosity": "Viscosité dynamique",
    "activation_energy": "Énergie d'activation",
    "rate_constant": "Constante de vitesse",
}


class AxisOut(BaseModel):
    name: str
    unit: str
    low: float | None
    high: float | None
    default: float | None
    label: str


class PropertyOut(BaseModel):
    key: str
    variant: str
    label: str
    form: Literal["value", "expression", "points"]
    unit: str  # unité de la fiche, notation d'ingénieur
    value: float | None
    expression: str
    points: list[tuple[float, float]]
    parameters: dict[str, str]
    axes: list[AxisOut]
    uncertainty: float | None
    citation: str
    url: str
    note: str
    curve: list[tuple[float, float]]  # (T en K, valeur dans curve_unit), vide si constante
    curve_unit: str


class MaterialSummary(BaseModel):
    id: str
    version: int
    name: str
    category: Category
    composition: str
    own: bool
    properties: list[str]  # libellés, sans doublon


class MaterialOut(MaterialSummary):
    description: str
    sheet: dict[str, Any]  # contenu tel que saisi, pour préparer une nouvelle version
    details: list[PropertyOut]


class SheetIn(BaseModel):
    sheet: dict[str, Any]


class Pick(BaseModel):
    key: str = Field(max_length=40)
    variant: str = Field(default="", max_length=60)


class ValuesIn(BaseModel):
    version: int | None = None
    at: dict[str, float] = Field(default={}, max_length=10)  # T en K, autres dans l'unité de l'axe
    law: bool = False  # vrai : loi en température quand la fiche en donne une
    properties: list[Pick] = Field(min_length=1, max_length=60)


class ValueOut(BaseModel):
    key: str
    variant: str
    label: str
    value: dict[str, Any] | None  # grandeur ou loi, à placer telle quelle dans une étude
    problem: str | None


# --- Lecture des fiches ------------------------------------------------------------------------


def _own_id(material_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(material_id.removeprefix(OWN)) if material_id.startswith(OWN) else None
    except ValueError:
        return None


def _material(v: MaterialVersion) -> Material:
    return Material.model_validate({**v.sheet, "id": f"{OWN}{v.material_id}", "version": v.number})


def lookup(ctx: OrgContext) -> Lookup:
    """Fiche exacte citée par une étude ; une fiche retirée reste lisible par ses références."""

    def find(material_id: str, version: int) -> Material | None:
        own = _own_id(material_id)
        if own is None:
            return public(material_id, version)
        row = ctx.db.scalar(
            select(MaterialVersion).where(
                MaterialVersion.material_id == own,
                MaterialVersion.number == version,
                MaterialVersion.organization_id == ctx.org_id,
            )
        )
        return _material(row) if row else None

    return find


def _latest(ctx: OrgContext) -> list[Material]:
    rows = ctx.db.scalars(
        select(MaterialVersion)
        .join(MaterialRow, MaterialRow.id == MaterialVersion.material_id)
        .where(MaterialVersion.organization_id == ctx.org_id, MaterialRow.deleted_at.is_(None))
        .order_by(MaterialVersion.material_id, MaterialVersion.number)
    )
    return list({v.material_id: _material(v) for v in rows}.values())


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Matériau introuvable.")


def find(ctx: OrgContext, material_id: str, version: int | None) -> Material:
    if version is not None:
        found = lookup(ctx)(material_id, version)
    else:
        known = _latest(ctx) if material_id.startswith(OWN) else catalogue()
        found = next((m for m in known if m.id == material_id), None)
    if found is None:
        raise _not_found()
    return found


def _label(p: MaterialProperty, own: bool) -> str:
    variant = p.variant if own else tr(p.variant)
    return tr(LABELS[p.key]) + (f" ({variant})" if p.variant else "")


def _curve(p: MaterialProperty) -> list[tuple[float, float]]:
    axis = p.axis("T")
    others = {a.name: a.default for a in p.variables if a.name != "T"}
    if p.value is not None or axis is None or axis.low is None or axis.high is None:
        return []
    fixed = {n: x for n, x in others.items() if x is not None}
    if len(fixed) < len(others):
        return []
    step = (axis.high - axis.low) / (CURVE_POINTS - 1)
    # Les nœuds d'une table sont ajoutés : la courbe passe exactement par les points publiés.
    at = {axis.low + i * step for i in range(CURVE_POINTS - 1)} | {axis.high}
    at |= {t for t, _ in p.points if axis.low <= t <= axis.high}
    curve = []
    for t in sorted(at):
        try:
            curve.append((t, p.evaluate({**fixed, "T": t})))
        except ValueError:
            continue  # loi d'une organisation, fausse entre ses bornes : point absent
    return curve


def _summary(m: Material) -> MaterialSummary:
    own = m.id.startswith(OWN)
    return MaterialSummary(
        id=m.id,
        version=m.version,
        name=m.name if own else tr(m.name),
        category=m.category,
        composition=m.composition if own else tr(m.composition),
        own=own,
        properties=list(dict.fromkeys(tr(LABELS[p.key]) for p in m.properties)),
    )


def _out(m: Material) -> MaterialOut:
    summary = _summary(m)

    def shown(text: str) -> str:
        return text if summary.own else tr(text)

    details = [
        PropertyOut(
            key=p.key,
            variant=p.variant,
            label=_label(p, summary.own),
            form="points" if p.points else "expression" if p.expression else "value",
            unit=pretty_unit(p.unit),
            value=p.value,
            expression=p.expression,
            points=list(p.points),
            parameters={n: f"{c.value:g} {pretty_unit(c.unit)}" for n, c in p.parameters.items()},
            axes=[
                AxisOut(**a.model_dump(exclude={"label"}), label=shown(a.label))
                for a in p.variables
            ],
            uncertainty=p.uncertainty,
            citation=p.citation,
            url=p.url,
            note=shown(p.note),
            curve=_curve(p),
            curve_unit=pretty_unit(p.unit),
        )
        for p in m.properties
    ]
    return MaterialOut(
        **summary.model_dump(),
        description=shown(m.description),
        sheet=m.model_dump(mode="json", exclude={"id", "version"}),
        details=details,
    )


@router.get("")
def list_materials(ctx: Viewer) -> list[MaterialSummary]:
    return [_summary(m) for m in (*_latest(ctx), *catalogue())]


@router.get("/{material_id}")
def get_material(material_id: str, ctx: Viewer, version: int | None = None) -> MaterialOut:
    return _out(find(ctx, material_id, version))


@router.post("/{material_id}/values")
def material_values(material_id: str, body: ValuesIn, ctx: Viewer) -> list[ValueOut]:
    """Valeurs prêtes à placer dans une étude, chacune avec sa référence à la fiche."""
    m = find(ctx, material_id, body.version)
    out = []
    for pick in body.properties:
        value: dict[str, Any] | None = None
        problem: str | None = None
        label = tr(LABELS.get(pick.key, pick.key))
        try:
            p = m.property(pick.key, pick.variant)
            label = _label(p, m.id.startswith(OWN))
            varies = p.value is None and p.axis("T") is not None
            found = (as_law if body.law and varies else as_quantity)(m, p, body.at)
            value = found.model_dump(mode="json")
        except (ValueError, ArithmeticError) as e:
            problem = tr(str(e))
        out.append(
            ValueOut(key=pick.key, variant=pick.variant, label=label, value=value, problem=problem)
        )
    return out


# --- Fiches de l'organisation ------------------------------------------------------------------


def _add_version(
    ctx: OrgContext, material_id: uuid.UUID, number: int, sheet: dict[str, Any]
) -> Material:
    try:
        m = Material.model_validate({**sheet, "id": f"{OWN}{material_id}", "version": number})
    except ValidationError as e:
        raise unprocessable("Fiche invalide.", listed(e, "sheet")) from e
    ctx.db.add(
        MaterialVersion(
            organization_id=ctx.org_id,
            material_id=material_id,
            number=number,
            sheet=m.model_dump(mode="json", exclude={"id", "version"}),
            created_by=ctx.user.id,
        )
    )
    ctx.db.flush()
    audit.record(
        ctx.db,
        "material.version_created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="material",
        target_id=material_id,
        number=number,
    )
    return m


def _row(ctx: OrgContext, material_id: str) -> MaterialRow:
    row = ctx.db.scalar(
        select(MaterialRow)
        .where(
            MaterialRow.id == _own_id(material_id),
            MaterialRow.organization_id == ctx.org_id,
            MaterialRow.deleted_at.is_(None),
        )
        .with_for_update()  # deux versions simultanées auraient le même numéro
    )
    if row is None:
        raise _not_found()
    return row


@router.post("", status_code=status.HTTP_201_CREATED)
def create_material(body: SheetIn, ctx: Editor) -> MaterialOut:
    row = MaterialRow(id=new_id(), organization_id=ctx.org_id, created_by=ctx.user.id)
    ctx.db.add(row)
    ctx.db.flush()
    return _out(_add_version(ctx, row.id, 1, body.sheet))


@router.post("/{material_id}/versions", status_code=status.HTTP_201_CREATED)
def create_material_version(material_id: str, body: SheetIn, ctx: Editor) -> MaterialOut:
    row = _row(ctx, material_id)
    last = ctx.db.scalar(
        select(func.max(MaterialVersion.number)).where(MaterialVersion.material_id == row.id)
    )
    return _out(_add_version(ctx, row.id, (last or 0) + 1, body.sheet))


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_material(material_id: str, ctx: Editor) -> None:
    row = _row(ctx, material_id)
    row.deleted_at = now()
    audit.record(
        ctx.db,
        "material.deleted",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="material",
        target_id=row.id,
    )


# --- Études ------------------------------------------------------------------------------------


def check(ctx: OrgContext, spec: ModelSpec | FemStudy) -> None:
    problems = check_materials(spec, lookup(ctx))
    if problems:
        raise unprocessable("Entrées invalides.", problems)


def citations(ctx: OrgContext, spec: ModelSpec | FemStudy) -> list[list[str]]:
    """Source d'origine de chaque grandeur tirée d'une fiche, pour le dossier."""
    rows = []
    for path, q in sourced(spec):
        if q.source is not Source.MATERIAL_DB or ".parameters." in path:
            continue
        found = resolve(q.reference, lookup(ctx))
        if found is None:
            continue
        m, p, _ = found
        own = m.id.startswith(OWN)
        name = m.name if own else tr(m.name)
        validity = [
            f"{a.name} [{'…' if a.low is None else f'{a.low:g}'} ; "
            f"{'…' if a.high is None else f'{a.high:g}'}] {pretty_unit(a.unit)}"
            for a in p.variables
        ]
        if p.uncertainty is not None:
            validity.append(f"± {p.uncertainty:g} %")
        if p.note:
            validity.append(p.note if own else tr(p.note))
        origin = f"{p.citation} {p.url}".strip()
        rows.append([path, f"{name} ({m.id}@{m.version})", origin, " · ".join(validity) or "—"])
    return rows
