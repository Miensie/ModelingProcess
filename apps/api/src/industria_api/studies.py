"""Études, versions immuables, scénarios et runs (exigences B2, B4, B6, C1 à C4, C7)."""

import csv
import io
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from engine_fem.study import FemStudy, fem_engine
from engine_fem.study import available_responses as fem_responses
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, StringConstraints, ValidationError
from sim_core.analysis import (
    ANALYSIS,
    Available,
    available_responses,
    core_engine,
    problems,
)
from sim_core.contract import Model
from sim_core.materials import check_quantity
from sim_core.solver import MAX_POINTS, ParameterError, SolverSettings, ValidatedInputs, validate
from sim_core.spec import (
    LibraryModelRef,
    ModelSpec,
    Quantity,
    Source,
    assess,
    illustrative,
    sourced,
    with_value,
)
from sim_core.spec import Study as SpecStudy
from sqlalchemy import func, select, text

from industria_api import audit, materials, report
from industria_api.config import get_settings
from industria_api.deps import OrgContext, listed, now, require, unprocessable
from industria_api.i18n import tr, tr_any
from industria_api.library import ModelCard, card, get_model
from industria_api.security import Permission
from industria_api.tables import Organization, Project, Scenario, SimulationRun, Study, StudyVersion

router = APIRouter(prefix="/api", tags=["studies"])

Viewer = Annotated[OrgContext, Depends(require(Permission.VIEW))]
Editor = Annotated[OrgContext, Depends(require(Permission.EDIT))]
Runner = Annotated[OrgContext, Depends(require(Permission.RUN_SIMULATIONS))]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
VarName = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Values = Annotated[dict[VarName, float], Field(max_length=100)]


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} introuvable.")


def _invalid(error: ParameterError) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {"message": "Entrées invalides.", "problems": error.problems},
    )


# --- Schémas ---------------------------------------------------------------------------------


class StudyIn(BaseModel):
    name: Name
    model_id: Annotated[str, StringConstraints(max_length=80)]


class SourceIn(BaseModel):
    source: Source
    reference: Annotated[str, StringConstraints(max_length=500)] = ""


class VersionIn(BaseModel):
    parameters: Values = {}
    initial_state: Values = {}
    # Source déclarée d'une valeur (hypothèse justifiée, fiche matériau…). Sans déclaration :
    # « user » si la valeur est saisie ou modifiée, sinon la source de la version précédente.
    sources: Annotated[dict[VarName, SourceIn], Field(max_length=200)] = {}
    comment: Annotated[str, StringConstraints(max_length=500)] = ""


class SpecStudyIn(BaseModel):
    name: Name
    spec: dict[str, Any]  # ModelSpec (sim-core) ou FemStudy (« kind »: « fem »)


class SpecVersionIn(BaseModel):
    spec: dict[str, Any]
    comment: Annotated[str, StringConstraints(max_length=500)] = ""


class SettingsIn(BaseModel):
    horizon_s: Annotated[float, Field(gt=0, le=1e9)] | None = None
    method: Literal["RK45", "DOP853", "BDF", "Radau", "LSODA"] | None = None
    rtol: Annotated[float, Field(ge=1e-12, le=1e-2)] = 1e-6
    atol: Annotated[float, Field(gt=0, le=1)] = 1e-9
    n_points: Annotated[int, Field(ge=2, le=MAX_POINTS)] = 501


class ScenarioIn(BaseModel):
    name: Name
    overrides: Values = {}
    initial_state: Values = {}
    settings: SettingsIn = SettingsIn()
    # Analyse autour de ces valeurs (sim_core.analysis) ; absente : un seul calcul.
    analysis: dict[str, Any] | None = None


class VersionOut(BaseModel):
    id: uuid.UUID
    number: int
    model_id: str
    model_version: str
    parameters: dict[str, float]
    initial_state: dict[str, float]
    sources: dict[str, SourceIn]
    spec: dict[str, Any] | None  # études avancées ; sources dans la spécification elle-même
    comment: str
    created_at: datetime


class StudyOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    model_id: str
    created_at: datetime
    latest_version: VersionOut


class StudyDetail(StudyOut):
    versions: list[VersionOut]
    model: ModelCard | None  # None pour une étude avancée (spécification complète)


class ScenarioOut(BaseModel):
    id: uuid.UUID
    study_version_id: uuid.UUID
    name: str
    overrides: dict[str, float]
    initial_state: dict[str, float]
    settings: dict[str, Any]
    analysis: dict[str, Any] | None
    created_at: datetime


class RunSummary(BaseModel):
    id: uuid.UUID
    scenario_id: uuid.UUID
    status: str
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None


class ConfidenceOut(BaseModel):
    level: str
    label: str
    reasons: list[str]


class RunDetail(RunSummary):
    study_id: uuid.UUID
    study_name: str
    scenario_name: str
    model_id: str
    model_version: str
    inputs: dict[str, Any]
    sim_core_version: str | None
    fingerprint: str | None
    solver_report: dict[str, Any] | None
    warnings: list[dict[str, str]]
    result: dict[str, Any] | None
    cpu_seconds: float | None
    credits: float  # réservés tant que le run n'est pas terminé, puis consommés
    confidence: ConfidenceOut
    model: ModelCard | None


# --- Accès filtrés par organisation (RLS + filtre explicite) ---------------------------------


def _project(ctx: OrgContext, project_id: uuid.UUID) -> Project:
    p = ctx.db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.organization_id == ctx.org_id,
            Project.deleted_at.is_(None),
        )
    )
    if p is None:
        raise _not_found("Projet")
    return p


def _study(ctx: OrgContext, study_id: uuid.UUID) -> Study:
    t = ctx.db.scalar(
        select(Study).where(
            Study.id == study_id, Study.organization_id == ctx.org_id, Study.deleted_at.is_(None)
        )
    )
    if t is None:
        raise _not_found("Étude")
    return t


def _version(ctx: OrgContext, version_id: uuid.UUID) -> StudyVersion:
    v = ctx.db.scalar(
        select(StudyVersion).where(
            StudyVersion.id == version_id, StudyVersion.organization_id == ctx.org_id
        )
    )
    if v is None:
        raise _not_found("Version")
    return v


def _scenario(ctx: OrgContext, scenario_id: uuid.UUID) -> Scenario:
    s = ctx.db.scalar(
        select(Scenario).where(Scenario.id == scenario_id, Scenario.organization_id == ctx.org_id)
    )
    if s is None:
        raise _not_found("Scénario")
    return s


def _run(ctx: OrgContext, run_id: uuid.UUID) -> SimulationRun:
    r = ctx.db.scalar(
        select(SimulationRun).where(
            SimulationRun.id == run_id, SimulationRun.organization_id == ctx.org_id
        )
    )
    if r is None:
        raise _not_found("Run")
    return r


def _versions(ctx: OrgContext, study_id: uuid.UUID) -> list[StudyVersion]:
    return list(
        ctx.db.scalars(
            select(StudyVersion)
            .where(StudyVersion.study_id == study_id)
            .order_by(StudyVersion.number.desc())
        )
    )


def _version_out(v: StudyVersion) -> VersionOut:
    return VersionOut(
        id=v.id,
        number=v.number,
        model_id=v.model_id,
        model_version=v.model_version,
        parameters=v.parameters,
        initial_state=v.initial_state,
        sources={n: SourceIn.model_validate(e) for n, e in _sources_of(v).items()},
        spec=v.spec,
        comment=v.comment,
        created_at=v.created_at,
    )


def _study_out(t: Study, latest: StudyVersion) -> StudyOut:
    return StudyOut(
        id=t.id,
        project_id=t.project_id,
        name=t.name,
        model_id=t.model_id,
        created_at=t.created_at,
        latest_version=_version_out(latest),
    )


def _scenario_out(s: Scenario) -> ScenarioOut:
    return ScenarioOut(
        id=s.id,
        study_version_id=s.study_version_id,
        name=s.name,
        overrides=s.overrides,
        initial_state=s.initial_state,
        settings=s.settings,
        analysis=s.analysis,
        created_at=s.created_at,
    )


def _run_summary(r: SimulationRun) -> RunSummary:
    return RunSummary(
        id=r.id,
        scenario_id=r.scenario_id,
        status=r.status,
        queued_at=r.queued_at,
        started_at=r.started_at,
        finished_at=r.finished_at,
        error=tr(r.error) if r.error else None,
    )


ILLUSTRATIVE = {"source": Source.ILLUSTRATIVE.value, "reference": ""}
USER = {"source": Source.USER.value, "reference": ""}
CONFIDENCE_LABELS = {
    "exploratory": "Exploratoire : valeurs non confirmées",
    "unverified": "Valeurs sourcées, résolution non vérifiée",
}


def _sources_of(v: StudyVersion) -> dict[str, dict[str, str]]:
    """Source de chaque valeur ; une valeur sans source enregistrée est illustrative."""
    return {n: v.sources.get(n, ILLUSTRATIVE) for n in (*v.parameters, *v.initial_state)}


def _value_sources(
    ctx: OrgContext,
    model: Model,
    body: VersionIn,
    inputs: ValidatedInputs,
    previous: StudyVersion | None,
) -> dict[str, dict[str, str]]:
    given = body.parameters | body.initial_state
    old = (previous.parameters | previous.initial_state) if previous else {}
    old_sources = _sources_of(previous) if previous else {}
    variables = {v.name: v for v in (*model.parameters, *model.states)}
    values = inputs.parameters | inputs.initial_state
    problems = [
        f"source déclarée pour une grandeur inconnue : « {n} »"
        for n in body.sources
        if n not in values
    ]
    sources: dict[str, dict[str, str]] = {}
    for name, value in values.items():
        if name in body.sources:
            entry = body.sources[name].model_dump(mode="json")
        elif name in old and old[name] == value:
            entry = old_sources[name]
        elif name in given:
            entry = USER
        elif variables[name].illustrative_default:
            entry = ILLUSTRATIVE
        else:
            ref = f"valeur par défaut du modèle {model.id} v{model.version}"
            entry = {"source": Source.ASSUMPTION.value, "reference": ref}
        try:
            q = Quantity.model_validate({"value": value, "unit": variables[name].unit, **entry})
            if q.source is Source.MATERIAL_DB and name in body.sources:
                if (problem := check_quantity(q, materials.lookup(ctx))) is not None:
                    problems.append(f"{name} : {problem}")
        except ValidationError as e:
            problems.append(f"{name} : {e.errors()[0]['msg'].removeprefix('Value error, ')}")
        sources[name] = entry
    if problems:
        raise ParameterError(problems)
    return sources


def _new_version(
    ctx: OrgContext,
    study: Study,
    model: Model,
    body: VersionIn,
    number: int,
    previous: StudyVersion | None = None,
) -> StudyVersion:
    try:
        inputs = validate(model, body.parameters, body.initial_state)
        sources = _value_sources(ctx, model, body, inputs, previous)
    except ParameterError as e:
        raise _invalid(e) from e
    version = StudyVersion(
        organization_id=ctx.org_id,
        study_id=study.id,
        number=number,
        model_id=model.id,
        model_version=model.version,
        parameters=inputs.parameters,
        initial_state=inputs.initial_state,
        sources=sources,
        comment=body.comment,
        created_by=ctx.user.id,
    )
    ctx.db.add(version)
    ctx.db.flush()
    audit.record(
        ctx.db,
        "study.version_created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="study",
        target_id=study.id,
        number=number,
    )
    return version


# --- Études et versions ----------------------------------------------------------------------


@router.post("/projects/{project_id}/studies", status_code=status.HTTP_201_CREATED)
def create_study(project_id: uuid.UUID, body: StudyIn, ctx: Editor) -> StudyOut:
    _project(ctx, project_id)
    model = get_model(body.model_id)
    study = Study(
        organization_id=ctx.org_id,
        project_id=project_id,
        name=body.name,
        model_id=model.id,
        created_by=ctx.user.id,
    )
    ctx.db.add(study)
    ctx.db.flush()
    version = _new_version(ctx, study, model, VersionIn(comment="Valeurs par défaut du modèle"), 1)
    audit.record(
        ctx.db,
        "study.created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="study",
        target_id=study.id,
        model=model.id,
    )
    return _study_out(study, version)


@router.get("/projects/{project_id}/studies")
def list_studies(project_id: uuid.UUID, ctx: Viewer) -> list[StudyOut]:
    _project(ctx, project_id)
    studies = ctx.db.scalars(
        select(Study)
        .where(
            Study.project_id == project_id,
            Study.organization_id == ctx.org_id,
            Study.deleted_at.is_(None),
        )
        .order_by(Study.created_at.desc())
    ).all()
    return [_study_out(t, _versions(ctx, t.id)[0]) for t in studies]


@router.get("/studies/{study_id}")
def get_study(study_id: uuid.UUID, ctx: Viewer) -> StudyDetail:
    study = _study(ctx, study_id)
    versions = _versions(ctx, study.id)
    base = _study_out(study, versions[0])
    return StudyDetail(
        **base.model_dump(),
        versions=[_version_out(v) for v in versions],
        model=None if _advanced(study.model_id) else card(get_model(study.model_id)),
    )


@router.post("/studies/{study_id}/versions", status_code=status.HTTP_201_CREATED)
def create_version(study_id: uuid.UUID, body: VersionIn, ctx: Editor) -> VersionOut:
    study = _study(ctx, study_id)
    if _advanced(study.model_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Étude avancée : utiliser /spec-versions.")
    previous = _versions(ctx, study.id)[0]
    model = get_model(study.model_id)
    return _version_out(_new_version(ctx, study, model, body, previous.number + 1, previous))


# --- Études avancées : spécification complète (1D, cinétique, éléments finis) ----------------

ADVANCED = "spec:"
Spec = ModelSpec | FemStudy


def _advanced(model_id: str) -> bool:
    return model_id.startswith(ADVANCED)


def _parse_spec(data: dict[str, Any]) -> Spec:
    try:
        if data.get("kind") == "fem":
            return FemStudy.model_validate(data)
        return ModelSpec.model_validate(data)
    except ValidationError as e:
        raise unprocessable("Spécification invalide.", listed(e, "spec")) from e


def _kind(spec: Spec) -> str:
    return ADVANCED + ("fem" if isinstance(spec, FemStudy) else spec.model.kind)


def _spec_version(
    ctx: OrgContext, study: Study, spec: Spec, number: int, comment: str
) -> StudyVersion:
    version = StudyVersion(
        organization_id=ctx.org_id,
        study_id=study.id,
        number=number,
        model_id=study.model_id,
        model_version="spec-1",
        parameters={},
        initial_state={},
        sources={},
        spec=spec.model_dump(mode="json"),
        comment=comment,
        created_by=ctx.user.id,
    )
    ctx.db.add(version)
    ctx.db.flush()
    audit.record(
        ctx.db,
        "study.version_created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="study",
        target_id=study.id,
        number=number,
    )
    return version


@router.post("/projects/{project_id}/spec-studies", status_code=status.HTTP_201_CREATED)
def create_spec_study(project_id: uuid.UUID, body: SpecStudyIn, ctx: Editor) -> StudyOut:
    _project(ctx, project_id)
    spec = _parse_spec(body.spec)
    materials.check(ctx, spec)
    study = Study(
        organization_id=ctx.org_id,
        project_id=project_id,
        name=body.name,
        model_id=_kind(spec),
        created_by=ctx.user.id,
    )
    ctx.db.add(study)
    ctx.db.flush()
    version = _spec_version(ctx, study, spec, 1, "Version initiale")
    audit.record(
        ctx.db,
        "study.created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="study",
        target_id=study.id,
        model=study.model_id,
    )
    return _study_out(study, version)


@router.post("/studies/{study_id}/spec-versions", status_code=status.HTTP_201_CREATED)
def create_spec_version(study_id: uuid.UUID, body: SpecVersionIn, ctx: Editor) -> VersionOut:
    study = _study(ctx, study_id)
    if not _advanced(study.model_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Étude de la bibliothèque : /versions.")
    spec = _parse_spec(body.spec)
    if _kind(spec) != study.model_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {
                "message": "Spécification invalide.",
                "problems": [f"une nouvelle version garde le type de l'étude ({study.model_id})"],
            },
        )
    materials.check(ctx, spec)
    previous = _versions(ctx, study.id)[0]
    return _version_out(_spec_version(ctx, study, spec, previous.number + 1, body.comment))


def _scenario_spec(version: StudyVersion, overrides: dict[str, float]) -> Spec:
    """Spécification de la version avec les valeurs du scénario (source « user »)."""
    spec = _parse_spec(version.spec or {})
    bad = []
    for path, value in overrides.items():
        try:
            spec = with_value(spec, path, value)
        except (ValueError, ValidationError) as e:
            bad.append(f"{path} : {str(e).splitlines()[0]}")
    if bad:
        raise unprocessable("Entrées invalides.", bad)
    return spec


@router.delete("/studies/{study_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_study(study_id: uuid.UUID, ctx: Editor) -> None:
    study = _study(ctx, study_id)
    study.deleted_at = now()
    audit.record(
        ctx.db,
        "study.deleted",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="study",
        target_id=study.id,
    )


# --- Scénarios -------------------------------------------------------------------------------


@router.post("/study-versions/{version_id}/scenarios", status_code=status.HTTP_201_CREATED)
def create_scenario(version_id: uuid.UUID, body: ScenarioIn, ctx: Editor) -> ScenarioOut:
    version = _version(ctx, version_id)
    _study(ctx, version.study_id)  # étude non supprimée
    if version.spec is not None and body.initial_state:
        raise unprocessable(
            "Entrées invalides.",
            ["étude avancée : modifier les valeurs par leur chemin (overrides)"],
        )
    scenario = Scenario(
        organization_id=ctx.org_id,
        study_version_id=version.id,
        name=body.name,
        overrides=body.overrides,
        initial_state=body.initial_state,
        settings=body.settings.model_dump(),
        created_by=ctx.user.id,
    )
    spec, _ = _resolved(version, scenario)
    if body.analysis is not None:
        scenario.analysis = _checked_analysis(spec, body.analysis)
    ctx.db.add(scenario)
    ctx.db.flush()
    audit.record(
        ctx.db,
        "scenario.created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="scenario",
        target_id=scenario.id,
    )
    return _scenario_out(scenario)


@router.get("/studies/{study_id}/scenarios")
def list_scenarios(study_id: uuid.UUID, ctx: Viewer) -> list[ScenarioOut]:
    study = _study(ctx, study_id)
    rows = ctx.db.scalars(
        select(Scenario)
        .join(StudyVersion, StudyVersion.id == Scenario.study_version_id)
        .where(StudyVersion.study_id == study.id)
        .order_by(Scenario.created_at.desc())
    )
    return [_scenario_out(s) for s in rows]


# --- Analyses autour d'une étude (sim_core.analysis) ------------------------------------------


def _available(spec: Spec) -> list[Available]:
    return fem_responses(spec) if isinstance(spec, FemStudy) else available_responses(spec)


def _checked_analysis(spec: Spec, data: dict[str, Any]) -> dict[str, Any]:
    try:
        analysis = ANALYSIS.validate_python(data)
    except ValidationError as e:
        raise unprocessable("Analyse invalide.", listed(e, "analysis")) from e
    if found := problems(spec, analysis, _available(spec)):
        raise unprocessable("Analyse invalide.", found)
    return ANALYSIS.dump_python(analysis, mode="json")  # type: ignore[no-any-return]


class FactorOption(BaseModel):
    path: str
    unit: str
    value: float


class ResponseOption(BaseModel):
    name: str
    unit: str
    series: bool  # vrai : statistique d'une série (finale, min, max, moyenne)


class AnalysisOptions(BaseModel):
    factors: list[FactorOption]
    responses: list[ResponseOption]
    convergence: list[str]  # « mesh », « time_step » : ce qui peut être raffiné
    calibration: bool


@router.get("/study-versions/{version_id}/analysis-options")
def analysis_options(version_id: uuid.UUID, ctx: Viewer) -> AnalysisOptions:
    """Grandeurs à faire varier et réponses d'une version, sans lancer de calcul."""
    version = _version(ctx, version_id)
    empty = Scenario(overrides={}, initial_state={}, settings=SettingsIn().model_dump())
    spec, _ = _resolved(version, empty)
    engine = fem_engine(spec) if isinstance(spec, FemStudy) else core_engine(spec)
    return AnalysisOptions(
        factors=[
            FactorOption(path=path, unit=q.unit, value=q.value)
            for path, q in sourced(spec)
            if isinstance(q, Quantity)
        ],
        responses=[
            ResponseOption(name=a.name, unit=a.unit, series=a.series) for a in _available(spec)
        ],
        convergence=list(engine.levels),
        calibration=isinstance(spec, ModelSpec),
    )


# --- Crédits de calcul (1 crédit = 1 vCPU-heure) ----------------------------------------------


class CreditsOut(BaseModel):
    granted: float
    used: float  # runs terminés, et réservations des runs en file ou en cours
    balance: float
    reserve: dict[str, float]  # maximum débité par run, selon sa file de calcul


def reservation(queue: str) -> float:
    """Plafond d'un run : son délai maximal sur un cœur. Il ne peut pas consommer davantage."""
    s = get_settings()
    return (s.run_timeout_heavy_s if queue == "heavy" else s.run_timeout_s) / 3600


@router.get("/credits")
def get_credits(ctx: Viewer) -> CreditsOut:
    granted = ctx.db.get_one(Organization, ctx.org_id).credits_granted
    used = ctx.db.scalar(
        select(func.coalesce(func.sum(SimulationRun.credits), 0.0)).where(
            SimulationRun.organization_id == ctx.org_id
        )
    )
    return CreditsOut(
        granted=granted,
        used=float(used or 0),
        balance=granted - float(used or 0),
        reserve={q: reservation(q) for q in ("fast", "heavy")},
    )


# --- Runs ------------------------------------------------------------------------------------


def _run_spec(
    model: Model, version: StudyVersion, scenario: Scenario, inputs: ValidatedInputs
) -> ModelSpec:
    src = _sources_of(version)
    units = {v.name: v.unit for v in (*model.parameters, *model.states)}

    def q(name: str, value: float, overridden: bool) -> Quantity:
        entry = USER if overridden else src[name]
        return Quantity.model_validate({"value": value, "unit": units[name], **entry})

    s = scenario.settings
    horizon = None
    if model.steady is None:
        default = {"source": Source.ASSUMPTION.value, "reference": "horizon par défaut du modèle"}
        entry = USER if s.get("horizon_s") is not None else default
        horizon = Quantity.model_validate({"value": inputs.horizon_s, "unit": "s", **entry})
    return ModelSpec(
        model=LibraryModelRef(model_id=model.id, model_version=model.version),
        parameters={n: q(n, x, n in scenario.overrides) for n, x in inputs.parameters.items()},
        initial_state={
            n: q(n, x, n in scenario.initial_state) for n, x in inputs.initial_state.items()
        },
        study=SpecStudy(
            horizon=horizon,
            method=None if model.steady else inputs.method,
            rtol=s["rtol"],
            atol=s["atol"],
            n_points=s["n_points"],
        ),
    )


def _confidence(r: SimulationRun) -> ConfidenceOut:
    if _advanced(r.model_id):
        spec = _parse_spec(r.inputs["spec"])
        reasons = list(assess(spec).reasons if isinstance(spec, ModelSpec) else illustrative(spec))
        level = "exploratory" if reasons else "unverified"
        return ConfidenceOut(level=level, label=CONFIDENCE_LABELS[level], reasons=reasons)
    if "spec" not in r.inputs:
        reasons = ["run antérieur au suivi des sources des valeurs"]
        return ConfidenceOut(
            level="exploratory", label=CONFIDENCE_LABELS["exploratory"], reasons=reasons
        )
    a = assess(ModelSpec.model_validate(r.inputs["spec"]))
    return ConfidenceOut(level=a.level, label=CONFIDENCE_LABELS[a.level], reasons=list(a.reasons))


@router.post("/scenarios/{scenario_id}/runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(scenario_id: uuid.UUID, ctx: Runner) -> RunSummary:
    scenario = _scenario(ctx, scenario_id)
    version = _version(ctx, scenario.study_version_id)
    # Sérialise les lancements d'une même organisation : sans ce verrou, deux requêtes
    # simultanées comptent le même nombre de runs actifs et dépassent ensemble le quota.
    ctx.db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:org))"), {"org": str(ctx.org_id)})
    active = ctx.db.scalar(
        select(func.count())
        .select_from(SimulationRun)
        .where(
            SimulationRun.organization_id == ctx.org_id,
            SimulationRun.status.in_(("queued", "running")),
        )
    )
    if (active or 0) >= get_settings().max_active_runs_per_org:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Trop de runs en cours pour votre organisation. Patientez.",
        )
    spec, inputs = _resolved(version, scenario)
    if scenario.analysis is not None:
        inputs["analysis"] = scenario.analysis
    heavy = isinstance(spec, FemStudy) or scenario.analysis is not None
    run = SimulationRun(
        organization_id=ctx.org_id,
        scenario_id=scenario.id,
        status="queued",
        queue="heavy" if heavy else "fast",
        model_id=version.model_id,
        model_version=version.model_version,
        requested_by=ctx.user.id,
        inputs=inputs,
    )
    return _queued(ctx, run)


def _resolved(version: StudyVersion, scenario: Scenario) -> tuple[Spec, dict[str, Any]]:
    """Spécification complète du scénario, et entrées à enregistrer avec le run."""
    if version.spec is not None:
        spec = _scenario_spec(version, scenario.overrides)
        return spec, {"spec": spec.model_dump(mode="json")}
    model = get_model(version.model_id, version.model_version)
    try:
        inputs = validate(
            model,
            version.parameters | scenario.overrides,
            version.initial_state | scenario.initial_state,
            SolverSettings(**scenario.settings),
        )
    except ParameterError as e:
        raise _invalid(e) from e
    library_spec = _run_spec(model, version, scenario, inputs)
    return library_spec, {
        "parameters": inputs.parameters,
        "initial_state": inputs.initial_state,
        "settings": scenario.settings | {"horizon_s": inputs.horizon_s, "method": inputs.method},
        # Spécification complète du run, avec la source de chaque valeur (traçabilité).
        "spec": library_spec.model_dump(mode="json"),
    }


def _queued(ctx: OrgContext, run: SimulationRun) -> RunSummary:
    # Sous le verrou pris par start_run : deux lancements simultanés ne réservent pas le même solde.
    run.credits = reservation(run.queue or "fast")
    if get_credits(ctx).balance < run.credits:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            "Crédits de calcul insuffisants pour lancer ce run.",
        )
    ctx.db.add(run)
    ctx.db.flush()
    audit.record(
        ctx.db,
        "run.queued",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="run",
        target_id=run.id,
    )
    return _run_summary(run)


@router.get("/scenarios/{scenario_id}/runs")
def list_runs(scenario_id: uuid.UUID, ctx: Viewer) -> list[RunSummary]:
    scenario = _scenario(ctx, scenario_id)
    rows = ctx.db.scalars(
        select(SimulationRun)
        .where(SimulationRun.scenario_id == scenario.id)
        .order_by(SimulationRun.queued_at.desc())
        .limit(100)
    )
    return [_run_summary(r) for r in rows]


class StudyRun(RunSummary):
    scenario_name: str
    analysis: str | None  # type d'analyse ; None pour un calcul simple, seul comparable


@router.get("/studies/{study_id}/runs")
def list_study_runs(study_id: uuid.UUID, ctx: Viewer) -> list[StudyRun]:
    """Runs de tous les scénarios de l'étude, les plus récents d'abord (choix d'une comparaison)."""
    study = _study(ctx, study_id)
    rows = ctx.db.execute(
        select(SimulationRun, Scenario.name, Scenario.analysis["kind"].astext)
        .join(Scenario, Scenario.id == SimulationRun.scenario_id)
        .join(StudyVersion, StudyVersion.id == Scenario.study_version_id)
        .where(StudyVersion.study_id == study.id)
        .order_by(SimulationRun.queued_at.desc())
        .limit(100)
    )
    return [
        StudyRun(**_run_summary(r).model_dump(), scenario_name=name, analysis=kind)
        for r, name, kind in rows
    ]


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, ctx: Viewer) -> RunDetail:
    r = _run(ctx, run_id)
    scenario = _scenario(ctx, r.scenario_id)
    study = ctx.db.get_one(Study, _version(ctx, scenario.study_version_id).study_id)
    confidence = _confidence(r)
    return RunDetail(
        **_run_summary(r).model_dump(),
        study_id=study.id,
        study_name=study.name,
        scenario_name=scenario.name,
        model_id=r.model_id,
        model_version=r.model_version,
        inputs=r.inputs,
        sim_core_version=r.sim_core_version,
        fingerprint=r.fingerprint,
        # Messages enregistrés en français par le worker : traduits à la lecture.
        solver_report=tr_any(r.solver_report),
        warnings=[{**w, "message": tr(w["message"])} for w in r.warnings or []],
        result=r.result,
        cpu_seconds=r.cpu_seconds,
        credits=r.credits,
        confidence=confidence.model_copy(
            update={"label": tr(confidence.label), "reasons": [tr(x) for x in confidence.reasons]}
        ),
        model=None if _advanced(r.model_id) else card(get_model(r.model_id, r.model_version)),
    )


@router.get("/runs/{run_id}/export.csv")
def export_run_csv(
    run_id: uuid.UUID,
    ctx: Viewer,
    sep: Annotated[Literal["comma", "semicolon"], Query()] = "comma",
) -> Response:
    r = _run(ctx, run_id)
    if r.status != "succeeded" or r.result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce run n'a pas de résultat à exporter.")
    if "analysis" in r.result:
        return _csv_response(r.id, sep, *report.analysis_rows(r.result["analysis"]))
    # Ordre du modèle : JSONB ne conserve pas l'ordre des clés.
    names = (
        sorted(r.result["series"])
        if _advanced(r.model_id)
        else [v.name for v in get_model(r.model_id, r.model_version).states]
    )
    units = r.result["units"]
    spatial = "position_m" in r.result
    axis = r.result["position_m"] if spatial else r.result["time_s"]
    return _csv_response(
        r.id,
        sep,
        ["x [m]" if spatial else "t [s]", *(f"{n} [{units[n]}]" for n in names)],
        [[t, *(r.result["series"][n][i] for n in names)] for i, t in enumerate(axis)],
    )


def _csv_response(run_id: uuid.UUID, sep: str, head: list[str], rows: list[list[Any]]) -> Response:
    # Uniquement des nombres et des noms validés (bibliothèque, chemins et séries de la spec) :
    # pas de risque d'injection de formule à l'ouverture dans un tableur.
    semicolon = sep == "semicolon"
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";" if semicolon else ",")
    writer.writerow(head)

    def cell(x: Any) -> str:
        if x is None or isinstance(x, str):
            return x or ""
        # Le format point-virgule vise Excel en français : virgule décimale.
        return repr(x).replace(".", ",") if semicolon else repr(x)

    writer.writerows([cell(x) for x in row] for row in rows)
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="run-{run_id}.csv"'},
    )


@router.get("/runs/{run_id}/report.pdf")
def export_run_report(run_id: uuid.UUID, ctx: Viewer) -> Response:
    r = _run(ctx, run_id)
    if r.status != "succeeded" or r.result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce run n'a pas de résultat à exporter.")
    scenario = _scenario(ctx, r.scenario_id)
    study = ctx.db.get_one(Study, _version(ctx, scenario.study_version_id).study_id)
    org = ctx.db.get_one(Organization, ctx.org_id)
    confidence = _confidence(r)
    names: report.Names = {
        "study": study.name,
        "scenario": scenario.name,
        "org": org.name,
        "confidence": confidence.label,
        "reasons": confidence.reasons,
        "materials": (
            materials.citations(ctx, _parse_spec(r.inputs["spec"])) if "spec" in r.inputs else []
        ),
    }
    if _advanced(r.model_id) or "analysis" in r.result:
        html = report.build_spec_html(r, _parse_spec(r.inputs["spec"]), **names)
    else:
        html = report.build_html(r, get_model(r.model_id, r.model_version), **names)
    audit.record(
        ctx.db,
        "run.report_exported",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="run",
        target_id=r.id,
    )
    return Response(
        report.render_pdf(html),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="rapport-{r.id}.pdf"'},
    )
