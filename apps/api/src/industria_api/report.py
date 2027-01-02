"""Dossier PDF d'un run : PDF/UA-1 balisé (langue, titres, tableaux, texte alternatif).

``build_html`` pour les modèles de la bibliothèque, ``build_spec_html`` pour les études avancées
(1D, cinétique, éléments finis). Les deux citent la source de chaque valeur.

shortcut: généré dans le processus de l'API (quelques centaines de ms pour M1/M3) ; passer par
le worker si les rapports s'alourdissent (plusieurs runs, nombreuses courbes).
"""

import base64
from datetime import UTC, datetime
from html import escape
from typing import Any, NotRequired, TypedDict, Unpack, cast

import numpy as np
import numpy.typing as npt
from engine_fem.study import FemStudy
from sim_core.contract import Model, Variable
from sim_core.models import LIBRARY
from sim_core.spec import (
    Diffusion1D,
    Heat1D,
    Kinetics,
    Law,
    LibraryModelRef,
    ModelSpec,
    Source,
    sourced,
)

from industria_api.i18n import LOCALE, tr
from industria_api.library import pretty_unit
from industria_api.tables import SimulationRun

COLORS = ("#0e7490", "#1d4ed8", "#b45309", "#15803d")
DASHES = ("", "6 4", "2 3", "10 3 2 3")
TABLE_ROWS = 25
SUMMARY_HEAD = ["Variable", "Initiale", "Finale", "Min", "Max", "Unité"]
INPUT_HEAD = ["Grandeur", "Type", "Valeur", "Unité", "Source"]
PROFILE_HEAD = ["Profil", "En x = 0", "En x = L", "Min", "Max", "Unité"]


def _n(x: float) -> str:
    """Nombre à 6 chiffres significatifs, virgule décimale en français."""
    text = f"{x:.6g}" if LOCALE.get() == "en" else f"{x:.6g}".replace(".", ",")
    return text.replace("-", "\u2212")  # signe moins typographique


def _svg(
    title: str, unit: str, t: list[float], lines: list[tuple[str, list[float]]], *, spatial: bool
) -> str:
    """Courbes en SVG statique ; les traits pointillés doublent la couleur."""
    w, h, left, bottom, top, right = 640, 260, 70, 40, 28, 15
    hours = not spatial and t[-1] >= 7200
    tt = [x / 3600 for x in t] if hours else t
    x_label = "x [m]" if spatial else ("t [h]" if hours else "t [s]")
    ys = [y for _, values in lines for y in values]
    y0, y1 = min(ys), max(ys)
    if y1 == y0:
        y0, y1 = y0 - 1, y1 + 1
    x1 = tt[-1] or 1.0

    def px(x: float) -> float:
        return left + (w - left - right) * x / x1

    def py(y: float) -> float:
        return top + (h - top - bottom) * (1 - (y - y0) / (y1 - y0))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'font-family="DejaVu Sans, sans-serif" font-size="11">'
    ]
    for k in range(6):
        xv, yv = x1 * k / 5, y0 + (y1 - y0) * k / 5
        parts.append(
            f'<line x1="{px(xv)}" y1="{top}" x2="{px(xv)}" y2="{h - bottom}" stroke="#cbd5e1"/>'
        )
        parts.append(
            f'<line x1="{left}" y1="{py(yv)}" x2="{w - right}" y2="{py(yv)}" stroke="#cbd5e1"/>'
        )
        parts.append(
            f'<text x="{px(xv)}" y="{h - bottom + 14}" text-anchor="middle">{_n(xv)}</text>'
        )
        parts.append(f'<text x="{left - 6}" y="{py(yv) + 4}" text-anchor="end">{_n(yv)}</text>')
    parts.append(f'<text x="{(w + left) / 2}" y="{h - 6}" text-anchor="middle">{x_label}</text>')
    parts.append(f'<text x="12" y="14">[{escape(unit)}]</text>')
    for i, (name, values) in enumerate(lines):
        points = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in zip(tt, values, strict=True))
        dash = DASHES[i % len(DASHES)]
        style = (
            f'fill="none" stroke="{COLORS[i % len(COLORS)]}" stroke-width="2"'
            + f' stroke-dasharray="{dash}"' * bool(dash)
        )
        parts.append(f'<polyline {style} points="{points}"/>')
        x = left + i * (w - left - right) / len(lines)
        parts.append(f'<line x1="{x}" y1="10" x2="{x + 26}" y2="10" {style}/>')
        parts.append(f'<text x="{x + 30}" y="14">{escape(name)}</text>')
    parts.append("</svg>")
    return base64.b64encode("".join(parts).encode()).decode()


def _table(caption: str, head: list[str], rows: list[list[str]], css: str = "") -> str:
    th = "".join(f'<th scope="col">{escape(tr(c))}</th>' for c in head)
    body = "".join(
        "<tr>" + f'<th scope="row">{r[0]}</th>' + "".join(f"<td>{c}</td>" for c in r[1:]) + "</tr>"
        for r in rows
    )
    short = ' class="short"' * (len(rows) <= 12)  # tableau court : jamais coupé, avec son titre
    return (
        f'<div{short}><table class="{css}"><caption>{escape(tr(caption))}</caption>'
        f"<thead><tr>{th}</tr></thead>"
        f"<tbody>{body}</tbody></table></div>"
    )


def _items(title: str, items: tuple[str, ...]) -> str:
    lis = "".join(f"<li>{escape(tr(i))}</li>" for i in items)
    return f"<h2>{escape(tr(title))}</h2><ul>{lis}</ul>"


def _var(v: Variable) -> str:
    return f"{escape(tr(v.description))} ({escape(v.name)})"


SOURCES = {
    Source.USER: "Saisie",
    Source.MATERIAL_DB: "Base de matériaux",
    Source.DATASET: "Jeu de mesures",
    Source.ASSUMPTION: "Hypothèse",
    Source.ILLUSTRATIVE: "Illustrative",
}


class Names(TypedDict):
    study: str
    scenario: str
    org: str
    confidence: str
    reasons: list[str]  # pourquoi ce statut de confiance
    materials: NotRequired[list[list[str]]]  # grandeur, fiche, source d'origine, validité


def _source(source: Source, reference: str) -> str:
    label = tr(SOURCES[source])
    return escape(f"{label} ({tr(reference)})" if reference else label)


def _mono(text: str) -> str:
    return f'<span class="mono">{escape(text)}</span>'


def _samples(n: int) -> list[int]:
    step = max(1, -(-n // TABLE_ROWS))
    return sorted({*range(0, n, step), n - 1})


def _meta(run: SimulationRun, model: str, names: Names) -> list[list[str]]:
    return [
        [tr("Organisation"), escape(names["org"])],
        [tr("Étude"), escape(names["study"])],
        [tr("Scénario"), escape(names["scenario"])],
        [tr("Modèle"), escape(model)],
        [tr("Statut de confiance"), escape(tr(names["confidence"]))],
        [tr("Run lancé le"), f"{run.queued_at:%d/%m/%Y %H:%M} UTC"],
        [tr("Rapport généré le"), f"{datetime.now(UTC):%d/%m/%Y %H:%M} UTC"],
        [tr("sim-core"), escape(run.sim_core_version or "—")],
        [tr("Empreinte"), _mono(run.fingerprint or "—")],
    ]


def _materials(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    head = ["Grandeur", "Fiche", "Source d'origine", "Validité"]
    cells = [[_mono(path), *map(escape, rest)] for path, *rest in rows]
    return _table("Propriétés tirées de la base de matériaux", head, cells, "text")


def _warnings(run: SimulationRun) -> str:
    messages = tuple(w["message"] for w in run.warnings or [])
    return _items("Avertissements", messages) if messages else ""


EVALUATED = {  # ce que chaque analyse dit, ou ne dit pas, de la fiabilité du résultat
    None: "Résolution unique : ni les incertitudes ni la convergence du maillage et du pas de "
    "temps n'ont été évaluées pour ce run.",
    "uncertainty": "L'incertitude évaluée est celle des grandeurs tirées, supposées "
    "indépendantes ; l'erreur numérique et celle du modèle ne sont pas comprises.",
    "convergence": "L'erreur évaluée est numérique, pour une seule réponse ; l'incertitude des "
    "données et celle du modèle ne sont pas comprises.",
    "calibration": "Les intervalles viennent du seul écart aux mesures ; le modèle calé reste à "
    "valider sur d'autres essais.",
}


def _uncertainty(reasons: list[str], analysis: str | None = None) -> str:
    fallback = (
        "Ni l'incertitude des données ni la convergence numérique n'ont été évaluées par cette "
        "analyse."
    )
    return _items("Incertitudes", (EVALUATED.get(analysis, fallback), *reasons))


def _page(scenario: str, body: str) -> str:
    title = escape(tr(f"Rapport de simulation : {scenario}"))
    return f"""<!DOCTYPE html>
<html lang="{LOCALE.get()}"><head><meta charset="utf-8">
<title>{title}</title>
<meta name="author" content="Matprocess">
<style>
  @page {{ size: A4; margin: 18mm 16mm;
    @bottom-right {{ content: counter(page) " / " counter(pages); font-size: 8pt; }} }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 9.5pt; color: #0b1220; }}
  h1 {{ font-size: 17pt; margin: 0 0 4mm; }} h2 {{ font-size: 12.5pt; margin: 6mm 0 2mm; }}
  h3 {{ font-size: 10.5pt; margin: 4mm 0 1mm; }}
  table {{ border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; }}
  caption {{ text-align: left; font-weight: bold; margin-bottom: 1mm; }}
  th, td {{ border-bottom: 0.5pt solid #94a3b8; padding: 1mm 2mm; text-align: left; }}
  td, thead th {{ text-align: right; overflow-wrap: anywhere; }}
  thead th:first-child {{ text-align: left; }}
  tbody th {{ font-weight: normal; }} tbody th .mono {{ white-space: nowrap; }}
  .text td, .text th {{ text-align: left; }}
  .short, figure {{ break-inside: avoid; }}
  .mono {{ font-family: "DejaVu Sans Mono", monospace; font-size: 8.5pt; overflow-wrap: anywhere; }}
  .scope {{ border: 0.8pt solid #b45309; padding: 2mm 3mm; }}
  figure {{ margin: 3mm 0; }} img {{ width: 100%; }}
</style></head><body>
<h1>{title}</h1>
{body}
</body></html>"""


def build_html(
    run: SimulationRun,
    model: Model,
    **names: Unpack[Names],
) -> str:
    result: dict[str, Any] = run.result or {}
    solver: dict[str, Any] = run.solver_report or {}
    inputs = run.inputs
    spatial = "position_m" in result  # modèle stationnaire : profils le long de x
    t: list[float] = result["position_m"] if spatial else result["time_s"]
    axis_label = "x [m]" if spatial else "t [s]"
    along = tr("de la position le long de l'échange") if spatial else tr("du temps")
    series: dict[str, list[float]] = result["series"]
    groups: dict[str, list[Variable]] = {}
    for v in model.states:
        groups.setdefault(v.unit, []).append(v)

    label = f"{tr(model.title)} ({model.id}, version {model.version})"
    meta = _meta(run, label, names)
    # Runs antérieurs au suivi des sources : pas de spécification enregistrée.
    spec = ModelSpec.model_validate(inputs["spec"]) if "spec" in inputs else None

    def origin(kind: str, name: str) -> str:
        q = getattr(spec, kind).get(name) if spec else None
        return _source(q.source, q.reference) if q else "—"

    values = [
        [
            _var(v),
            tr("Paramètre"),
            _n(inputs["parameters"][v.name]),
            escape(pretty_unit(v.unit)),
            origin("parameters", v.name),
        ]
        for v in model.parameters
    ] + [
        [
            _var(v),
            tr("Condition initiale"),
            _n(inputs["initial_state"][v.name]),
            escape(pretty_unit(v.unit)),
            origin("initial_state", v.name),
        ]
        for v in ([] if spatial else model.states)
    ]
    s = inputs["settings"]
    computed = [
        [_var(v), _n(result["outputs"][v.name]), escape(pretty_unit(v.unit))] for v in model.outputs
    ]
    summary = [
        [
            _var(v),
            _n(series[v.name][0]),
            _n(series[v.name][-1]),
            _n(min(series[v.name])),
            _n(max(series[v.name])),
            escape(pretty_unit(v.unit)),
        ]
        for v in model.states
    ]
    idx = _samples(len(t))

    figures = []
    for raw_unit, vars_ in groups.items():
        unit = pretty_unit(raw_unit)
        title = ", ".join(tr(v.description) for v in vars_)
        legend = " ; ".join(
            tr(f"{v.name} en pointillés") if i % 2 else tr(f"{v.name} en trait plein")
            for i, v in enumerate(vars_)
        )
        alt = tr(
            f"Courbe de {title} en {unit} en fonction {along}, de {_n(series[vars_[0].name][0])}"
            f" à {_n(series[vars_[0].name][-1])} {unit}. {legend}. Valeurs dans le tableau suivant."
        )
        img = _svg(title, unit, t, [(v.name, series[v.name]) for v in vars_], spatial=spatial)
        data = _table(
            tr(f"{title} : valeurs échantillonnées ({len(idx)} points sur {len(t)})"),
            [axis_label, *(f"{v.name} [{pretty_unit(v.unit)}]" for v in vars_)],
            [[_n(t[i]), *(_n(series[v.name][i]) for v in vars_)] for i in idx],
        )
        figures.append(_figure(img, alt, f"{title} [{unit}]") + data)

    equations = "".join(f'<p class="mono">{escape(eq)}</p>' for eq in model.equations)
    scope = (
        f"{model.title} est un modèle simplifié, valable dans le domaine indiqué et sous les "
        "hypothèses listées plus bas. Ce rapport ne constitue ni une simulation certifiée ni une "
        "garantie de comportement de l'installation réelle."
    )
    method = escape(str(solver.get("method", "—")))
    state = "réussi" if run.status == "succeeded" else run.status
    detail = (
        "régime stationnaire, solution analytique"
        if spatial
        else f"méthode {method} · {solver.get('steps', '—')} pas · "
        f"{solver.get('rhs_evaluations', '—')} évaluations · tolérances relative {s['rtol']} "
        f"et absolue {s['atol']}"
    )
    status = f"Statut : {state} · {detail}"
    horizon = "" if spatial else tr(f"Horizon {_n(s['horizon_s'] / 3600)} h · ")
    return _page(
        names["scenario"],
        f"""
{_table("Identification", ["Champ", "Valeur"], meta)}
<p class="scope"><strong>{tr("Portée.")}</strong> {escape(tr(scope))}</p>
<h2>{tr("État du calcul")}</h2>
<p>{escape(tr(status))}.</p>
{_warnings(run)}
<h2>{tr("Entrées")}</h2>
{_table("Paramètres" if spatial else "Paramètres et conditions initiales", INPUT_HEAD, values)}
{_materials(names.get("materials", []))}
<p>{horizon}{s["n_points"]} points.</p>
<h2>{tr("Résultats")}</h2>
{_table("Grandeurs calculées", ["Grandeur", "Valeur", "Unité"], computed) if computed else ""}
{_table("Synthèse par variable", PROFILE_HEAD if spatial else SUMMARY_HEAD, summary)}
{"".join(figures)}
<h2>{tr("Équations")}</h2>
<p>{tr("Notation LaTeX :")}</p>{equations}
{_items("Hypothèses", model.assumptions)}
{_uncertainty(names["reasons"])}
{_items("Limites", model.limits)}
{_items("Références", model.references)}
""",
    )


# --- Études avancées -------------------------------------------------------------------------

DIAGNOSTICS = {
    "method": "Méthode",
    "message": "Message du solveur",
    "rtol": "Tolérance relative",
    "atol": "Tolérance absolue",
    "steps": "Pas de temps",
    "rhs_evaluations": "Évaluations du second membre",
    "jacobian_evaluations": "Évaluations du jacobien",
    "elements": "Éléments du maillage",
    "nodes": "Nœuds du maillage",
    "mesh_quality_min": "Qualité minimale des éléments (0 à 1)",
    "runs": "Nombre de calculs",
}
OUTPUTS = {  # unités SI rendues par les moteurs
    "T_min": ("Température minimale", "K"),
    "T_max": ("Température maximale", "K"),
    "C_min": ("Concentration minimale", ""),  # unité déclarée par l'étude
    "C_max": ("Concentration maximale", ""),
    "C_mean": ("Concentration moyenne", ""),
    "t_threshold": ("Temps de franchissement du seuil", "s"),
    "displacement_max": ("Déplacement maximal", "m"),
    "von_mises_max": ("Contrainte de von Mises maximale", "Pa"),
}
FIELDS = {
    "T": "Température",
    "C": "Concentration",
    "u": "Déplacement",
    "von_mises": "Contrainte de von Mises",
}
ASSUMPTION_STATUS = {"proposed": "proposée", "validated": "validée", "rejected": "rejetée"}
MAX_TRIANGLES = 20_000
VIRIDIS = (  # 12 classes, lisible en niveaux de gris
    "#440154 #482173 #433e85 #38588c #2d708e #25858e #1e9b8a #2ab07f #52c569 #86d549 #c2df23 "
    "#fde725"
).split()
FloatArray = npt.NDArray[np.float64]


def _physics(spec: ModelSpec | FemStudy) -> tuple[list[str], list[str], list[str]]:
    """(équations, hypothèses, limites) du moteur qui a résolu l'étude."""
    if isinstance(spec, FemStudy):
        eq, hyp, limits = [], [], []
        if spec.heat:
            q = " + q" * bool(spec.heat.sources)
            steady = spec.heat.horizon is None
            eq.append(f"∇·(k ∇T){q} = 0" if steady else f"ρ cp ∂T/∂t = ∇·(k ∇T){q}")
            hyp += [
                "Ni changement de phase, ni rayonnement."
                if q
                else "Ni source interne de chaleur, ni changement de phase, ni rayonnement.",
                "Contact thermique parfait entre domaines voisins.",
            ]
        if mass := spec.diffusion:
            rate = " + r" * bool(mass.sources)
            eq.append(f"∇·(D ∇C){rate} = 0" if mass.horizon is None else f"∂C/∂t = ∇·(D ∇C){rate}")
            hyp += [
                "Diffusion de Fick : une seule espèce, sans convection dans le milieu.",
                "Concentration continue entre domaines voisins (pas d'équilibre de partage).",
                "La température agit sur la diffusion, sans effet en retour."
                if spec.heat
                else "Température uniforme et constante.",
            ]
        if spec.heat or spec.diffusion:
            laws = any(isinstance(p, Law) for _, p in sourced(spec))
            hyp.append(
                "Lois évaluées en chaque point ; système non linéaire résolu par la méthode de "
                "Newton."
                if laws
                else "Propriétés constantes dans chaque domaine."
            )
        if spec.mechanics:
            eq += ["∇·σ = 0", "ε = ½ (∇u + ∇uᵀ)"]
            eq.append("σ = D (ε − α (T − T_ref) I)" if spec.heat else "σ = D ε")
            hyp.append("Petites déformations, élasticité linéaire isotrope.")
            if spec.geometry.dim == 2:
                plane = spec.mechanics.plane
                hyp.append("Contraintes planes." if plane == "stress" else "Déformations planes.")
            if spec.heat:
                hyp.append("Couplage à sens unique : la température agit sur la mécanique.")
            limits.append(
                "À un encastrement ou à un angle vif, la contrainte calculée croît quand le "
                "maillage s'affine (singularité) : son maximum brut n'est pas une valeur physique."
            )
        return eq, hyp, limits
    m = spec.model
    if isinstance(m, LibraryModelRef):
        model = LIBRARY[m.model_id]
        return list(model.equations), list(model.assumptions), list(model.limits)
    if not isinstance(m, Kinetics):
        n = {"slab": 0, "cylinder": 1, "sphere": 2}[m.geometry]
        hyp = ["Transport dans une seule direction (épaisseur ou rayon)."]
        if isinstance(m, Heat1D):
            hyp.append("Ni source interne de chaleur, ni changement de phase, ni rayonnement.")
            return [f"ρ cp ∂T/∂t = x^(−{n}) ∂/∂x (x^{n} k ∂T/∂x)"], hyp, []
        eq = [f"∂C/∂t = x^(−{n}) ∂/∂x (x^{n} D ∂C/∂x)" + " + r(C, T)" * (m.reaction is not None)]
        if len(m.layers) > 1:
            eq.append("C₂ / C₁ = S₂ / S₁")
            hyp.append("Équilibre de partage instantané entre couches voisines.")
        return eq, [*hyp, "Diffusion de Fick, température uniforme et constante."], []
    reactions = [
        f"r{i} = {r.rate.expression}   ({r.equation})" for i, r in enumerate(m.reactions, 1)
    ]
    return (
        ["dCᵢ/dt = Σⱼ νᵢⱼ rⱼ(C, T)", *reactions],
        ["Milieu homogène, de volume constant : concentrations et température uniformes."],
        [],
    )


# --- Analyses (sim_core.analysis) ----------------------------------------------------------------

ANALYSES = {
    "design": "Plan d'expériences numériques",
    "sensitivity": "Analyse de sensibilité",
    "uncertainty": "Propagation des incertitudes",
    "optimization": "Optimisation",
    "convergence": "Convergence numérique",
    "calibration": "Calage sur des mesures",
}
STATS = {
    "final": "valeur finale",
    "min": "minimum",
    "max": "maximum",
    "mean": "moyenne",
}
SIGNS = {"at_most": "≤", "at_least": "≥"}


def _response(r: dict[str, Any]) -> str:
    name = tr(OUTPUTS[r["name"]][0]) if r["name"] in OUTPUTS else tr(r["name"])
    return f"{name}, {tr(STATS[r['stat']])}" if r["stat"] in STATS else name


def analysis_rows(a: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """Tableau exporté en CSV : un calcul par ligne ; valeurs calées pour un calage."""
    if a["kind"] == "calibration":
        keys = ["path", "unit", "start", "value", "std", "low", "high"]
        return keys, [[v[k] for k in keys] for v in a["values"]]
    y = [f"{_response(r)} [{r['unit']}]" for r in a["responses"]]
    if a["kind"] == "convergence":
        return [tr("Raffinement"), *y], [[v["factor"], v["value"]] for v in a["levels"]]
    head = [f"{f['path']} [{f['unit']}]" for f in a["factors"]]
    return [*head, *y], [[*x, *row] for x, row in zip(a["x"], a["y"], strict=True)]


def _num(x: float | None) -> str:
    return "—" if x is None else _n(x)


def _points(a: dict[str, Any], rows: list[int], caption: str) -> str:
    """Tableau de calculs : une ligne par point, facteurs puis réponses."""
    head = [f"{f['path']} [{pretty_unit(f['unit'])}]" for f in a["factors"]]
    head += [f"{_response(r)} [{pretty_unit(r['unit'])}]" for r in a["responses"]]
    body = [[str(i + 1), *(_num(v) for v in (*a["x"][i], *a["y"][i]))] for i in rows]
    return _table(caption, ["Calcul", *head], body)


def _limits(a: dict[str, Any], last: str, value: Any) -> str:
    rows = [
        [
            escape(_response(r := a["responses"][c["response"]])),
            f"{SIGNS[c['kind']]} {_n(c['limit'])}",
            escape(pretty_unit(r["unit"])),
            value(c),
        ]
        for c in a["limits"]
    ]
    return _table("Contraintes", ["Réponse", "Limite", "Unité", last], rows) if rows else ""


def _analysis(a: dict[str, Any]) -> str:
    """Résultats d'une analyse. Les tableaux longs sont échantillonnés ; le CSV est complet."""
    kind = a["kind"]
    title = f"<h3>{escape(tr(ANALYSES[kind]))}</h3>"
    if kind == "calibration":
        keys = ("start", "value", "std", "low", "high")
        rows = [
            [_mono(v["path"]), *(_num(v[k]) for k in keys), escape(pretty_unit(v["unit"]))]
            for v in a["values"]
        ]
        head = ["Grandeur", "Départ", "Valeur calée", "Écart type", "IC 95 % bas", "IC 95 % haut"]
        text = f"Mesures : {a['dataset']}, {a['points']} points. Écart quadratique {_n(a['rmse'])}."
        return f"{title}<p>{escape(tr(text))}</p>" + _table(
            "Valeurs calées", [*head, "Unité"], rows
        )
    responses = a["responses"]
    units = [pretty_unit(r["unit"]) for r in responses]
    labels = [_response(r) for r in responses]
    if kind == "convergence":
        rows = [[_n(v["factor"]), _num(v["value"])] for v in a["levels"]]
        checks = [
            [tr("Ordre observé"), _num(a["order"])],
            [tr("Ordre théorique"), _num(a["expected_order"])],
            [tr("Valeur extrapolée"), _num(a["extrapolated"])],
            [tr("Erreur numérique estimée"), _num(a["error"])],
            [tr("Tolérance demandée"), _num(a["tolerance"])],
            [tr("Tolérance respectée"), tr("oui") if a["verified"] else tr("non")],
        ]
        return (
            title
            + _table(f"{_response(responses[0])} [{units[0]}]", ["Raffinement", "Valeur"], rows)
            + _table("Erreur numérique", ["Champ", "Valeur"], checks)
        )
    n = len(a["x"])
    text = f"{a['runs']} calculs, dont {a['failed']} en échec, exclus."
    title += f"<p>{escape(tr(text))}</p>"
    points = _points(a, _samples(n), tr(f"Calculs ({len(_samples(n))} affichés sur {n})"))
    paths = [f["path"] for f in a["factors"]]
    if kind == "design":
        rows = [
            [escape(labels[j]), _n(s["r2"]), _n(s["q2"]), _n(s["rmse_cv"]), escape(units[j])]
            for j, s in enumerate(a["surfaces"])
            if s is not None
        ]
        head = ["Réponse", "R²", "Q² (validation croisée)", "Erreur de prédiction", "Unité"]
        return title + (_table("Surfaces de réponse", head, rows) if rows else "") + points
    if kind == "sensitivity":
        low, high = ("low", "high") if a["method"] == "local" else ("first", "total")
        tables = []
        for j, label in enumerate(labels):
            if a["method"] == "local":
                rows = [
                    [_mono(p), _num(a[low][i][j]), _num(a[high][i][j])] for i, p in enumerate(paths)
                ]
                head = ["Facteur", "À la borne basse", "À la borne haute"]
                caption = tr(
                    f"{label} [{units[j]}], valeur de l'étude {_num(responses[j]['base'])}"
                )
            else:
                rows = [
                    [_mono(p), _num(a[low][j][i]), _num(a[high][j][i])] for i, p in enumerate(paths)
                ]
                head = ["Facteur", "Indice du premier ordre", "Indice total"]
                caption = label
            tables.append(_table(caption, head, rows))
        return title + "".join(tables)
    if kind == "uncertainty":
        keys = ("mean", "std", "p025", "p50", "p975")
        rows = [
            [escape(labels[j]), *(_num(s.get(k)) for k in keys), escape(units[j])]
            for j, s in enumerate(a["stats"])
        ]
        head = ["Réponse", "Moyenne", "Écart type", "2,5 %", "Médiane", "97,5 %", "Unité"]
        chance = _limits(a, "Probabilité de respect", lambda c: _n(c["probability"]))
        return title + _table("Distribution des réponses", head, rows) + chance
    best = "Meilleur calcul" if a["feasible"] else "Calcul le plus proche des contraintes"
    reached = _limits(a, "Limite atteinte", lambda c: tr("oui") if c["active"] else tr("non"))
    front = _points(a, a["front"], "Compromis entre les deux objectifs") if a["front"] else ""
    return title + _points(a, [a["best"]], best) + reached + front


def _configuration(node: Any, path: str = "") -> list[list[str]]:
    """Choix du modèle qui ne sont pas des grandeurs sourcées (géométrie, types de conditions,
    maillage, réglages) : une ligne par objet. Seul le contenu des fichiers STEP est omis."""
    if isinstance(node, list):
        return [row for i, v in enumerate(node) for row in _configuration(v, f"{path}.{i}")]
    if not isinstance(node, dict) or {"unit", "source"} <= node.keys():  # Quantity ou Law
        return []
    own, nested = [], []
    for k, v in node.items():
        if v is None or v == [] or (not path and k in ("problem", "assumptions")):
            continue
        if k == "content":
            own.append(f"{k} = {len(v)} octets")
        elif isinstance(v, list) and not any(isinstance(x, dict | list) for x in v):
            own.append(f"{k} = ({' ; '.join(_scalar(x) for x in v)})")
        elif isinstance(v, dict | list):
            nested += _configuration(v, f"{path}.{k}" if path else k)
        else:
            own.append(f"{k} = {_scalar(v)}")
    row = [[_mono(path or "—"), escape(", ".join(own))]] if own else []
    return row + nested


def _scalar(x: Any) -> str:
    return _n(x) if isinstance(x, int | float) and not isinstance(x, bool) else str(x)


def _triangles(field: dict[str, Any], name: str) -> tuple[FloatArray, FloatArray] | None:
    """(sommets 2D (n, 3, 2), valeurs (n,)) à dessiner : mailles en 2D ; en 3D, faces extérieures
    tournées vers l'observateur, des plus lointaines aux plus proches."""
    points = np.asarray(field["points"], dtype=np.float64)
    cells = np.asarray(field["cells"], dtype=np.int64)
    in_cells = name in field["cell_data"]
    raw = np.asarray(field["cell_data" if in_cells else "point_data"][name], dtype=np.float64)
    data = raw if raw.ndim == 1 else np.linalg.norm(raw, axis=1)
    if cells.shape[1] == 3:
        tri, owner = cells, np.arange(len(cells))
        flat = points[:, :2]
    else:
        faces = np.concatenate([np.delete(cells, i, axis=1) for i in range(4)])
        apex = np.concatenate([cells[:, i] for i in range(4)])
        owners = np.tile(np.arange(len(cells)), 4)
        _, first, count = np.unique(
            np.sort(faces, axis=1), axis=0, return_index=True, return_counts=True
        )
        outer = first[count == 1]
        tri, owner = faces[outer], owners[outer]
        a, b, c = (points[tri[:, i]] for i in range(3))
        normal = np.cross(b - a, c - a)
        inward = np.einsum("ij,ij->i", normal, points[apex[outer]] - a) > 0
        normal[inward] *= -1
        eye = np.array([1.0, -1.3, 0.9])  # vue de trois quarts
        # shortcut: tri par sommet le plus lointain, exact pour des pièces simples ; passer à un
        # tampon de profondeur si des formes imbriquées se dessinent mal.
        depth = (points[tri] @ eye).min(axis=1)
        keep = np.flatnonzero(normal @ eye > 0)
        keep = keep[np.argsort(depth[keep])]
        tri, owner = tri[keep], owner[keep]
        right = np.cross([0.0, 0.0, 1.0], eye)
        up = np.cross(eye, right)
        flat = points @ np.stack([right / np.linalg.norm(right), up / np.linalg.norm(up)], axis=1)
    if len(tri) > MAX_TRIANGLES:
        return None
    return flat[tri], data[owner] if in_cells else data[tri].mean(axis=1)


def _map(corners: FloatArray, values: FloatArray, unit: str) -> str:
    """Champ coloré par triangle, arêtes du maillage en gris, avec l'échelle des couleurs."""
    w, h, bar = 640.0, 360.0, 110.0
    low, high = corners.min(axis=(0, 1)), corners.max(axis=(0, 1))
    scale = min((w - bar - 10) / (high[0] - low[0]), (h - 20) / (high[1] - low[1]))
    height = (high[1] - low[1]) * scale + 20
    height = max(height, 200.0)  # place pour l'échelle
    xy = (corners - low) * scale + 5
    xy[..., 1] = height - xy[..., 1]
    v0, v1 = float(values.min()), float(values.max())
    n = len(VIRIDIS)
    classes = np.minimum(((values - v0) / ((v1 - v0) or 1.0) * n).astype(int), n - 1)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{height:.0f}" '
        f'font-family="DejaVu Sans, sans-serif" font-size="11">'
    ]
    for corner, k in zip(xy, classes, strict=True):
        points = " ".join(f"{x:.1f},{y:.1f}" for x, y in corner)
        parts.append(
            f'<polygon points="{points}" fill="{VIRIDIS[k]}" stroke="#000" '
            'stroke-opacity="0.3" stroke-width="0.3"/>'
        )
    x, step = w - bar, 150 / n
    for k, color in enumerate(VIRIDIS):
        parts.append(
            f'<rect x="{x}" y="{170 - (k + 1) * step}" width="14" height="{step}" fill="{color}"/>'
        )
    for y, v in ((174, v0), (99, (v0 + v1) / 2), (24, v1)):
        parts.append(f'<text x="{x + 18}" y="{y}">{_n(v)}</text>')
    parts.append(f'<text x="{x}" y="12">[{escape(unit)}]</text></svg>')
    return base64.b64encode("".join(parts).encode()).decode()


def _figure(svg: str, alt: str, caption: str) -> str:
    return (
        f'<figure><img src="data:image/svg+xml;base64,{svg}" alt="{escape(alt)}">'
        f"<figcaption>{escape(caption)}</figcaption></figure>"
    )


def _curves(result: dict[str, Any]) -> str:
    """Courbes par unité, quatre au plus par figure, chacune suivie de son tableau."""
    t: list[float] = result["time_s"]
    series, units = result["series"], result["units"]
    idx = _samples(len(t))
    out = []
    for raw in sorted({units[n] for n in series}):
        same = sorted(n for n in series if units[n] == raw)
        unit = pretty_unit(raw)
        for names in (same[i : i + 4] for i in range(0, len(same), 4)):
            shown = [tr(n) for n in names]
            title = ", ".join(shown)
            svg = _svg(
                title,
                unit,
                t,
                [(s, series[n]) for s, n in zip(shown, names, strict=True)],
                spatial=False,
            )
            alt = tr(f"Courbes en fonction du temps : {title}. Valeurs dans le tableau suivant.")
            out.append(_figure(svg, alt, f"{title} [{unit}]"))
            out.append(
                _table(
                    tr(f"{title} : valeurs échantillonnées ({len(idx)} points sur {len(t)})"),
                    ["t [s]", *(f"{s} [{unit}]" for s in shown)],
                    [[_n(t[i]), *(_n(series[n][i]) for n in names)] for i in idx],
                )
            )
    return "".join(out)


def _profile(result: dict[str, Any], symbol: str, unit: str) -> str:
    x, last = result["position_m"], result["field_tx"][-1]
    idx = _samples(len(x))
    title = tr(f"Profil de {symbol} à la fin du calcul (t = {_n(result['time_s'][-1])} s)")
    svg = _svg(title, unit, x, [(symbol, last)], spatial=True)
    alt = tr(f"{title}. Valeurs dans le tableau suivant.")
    rows = [[_n(x[i]), _n(last[i])] for i in idx]
    return _figure(svg, alt, f"{title} [{unit}]") + _table(
        title, ["x [m]", f"{symbol} [{unit}]"], rows
    )


def _maps(field: dict[str, Any]) -> str:
    out = []
    for name in [*field["point_data"], *field["cell_data"]]:
        title, unit = tr(FIELDS[name]), pretty_unit(field["units"][name])
        drawn = _triangles(field, name)
        if drawn is None:
            out.append(f"<p>{escape(tr(f'{title} : maillage trop fin pour une image ici.'))}</p>")
            continue
        corners, values = drawn
        low, high = _n(float(values.min())), _n(float(values.max()))
        # Moyenne par triangle affiché : l'extremum nodal figure dans les grandeurs calculées.
        alt = tr(f"Carte du champ {title}, de {low} à {high} {unit} (moyenne par triangle).")
        out.append(_figure(_map(corners, values, unit), alt, f"{title} [{unit}]"))
    return "".join(out)


def build_spec_html(
    run: SimulationRun,
    spec: ModelSpec | FemStudy,
    **names: Unpack[Names],
) -> str:
    """Dossier d'une étude avancée : problème, hypothèses, équations, valeurs et sources,
    géométrie et maillage, résultats, diagnostics, limites, versions (docs/v2 F14)."""
    result: dict[str, Any] = run.result or {}
    problem = spec.problem if isinstance(spec, ModelSpec) else None
    assumptions = spec.assumptions if isinstance(spec, ModelSpec) else ()
    equations, built_in, limits = _physics(spec)
    values = []
    for path, q in sourced(spec):
        shown = q.expression if isinstance(q, Law) else _n(q.value)
        origin = _source(q.source, q.reference)
        values.append([_mono(path), escape(shown), escape(pretty_unit(q.unit)), origin])
    outputs = []
    units = result.get("units", {})
    for name, x in sorted((result.get("outputs") or {}).items()):
        label, unit = OUTPUTS[name]
        unit = unit or escape(pretty_unit(units.get(name, "")))
        outputs.append([tr(label), tr("jamais atteint") if x is None else _n(x), unit])
    report: dict[str, Any] = run.solver_report or {}
    diagnostics = [
        [tr(label), escape(tr(_scalar(report[key])))]
        for key, label in DIAGNOSTICS.items()
        if key in report
    ]
    if run.cpu_seconds is not None:
        diagnostics.append([tr("Temps de calcul"), f"{_n(run.cpu_seconds)} s CPU"])
    stated = [
        f"{tr(a.text)} ({tr(ASSUMPTION_STATUS[a.status])})"
        + (f". {tr(a.rationale)}" if a.rationale else "")
        for a in assumptions
    ]
    objective = (problem.objective if problem else "") or tr("Objectif non renseigné.")
    targets = "".join(f"<li>{escape(x)}</li>" for x in (problem.targets if problem else ()))
    profile = ""
    if "field_tx" in result and isinstance(spec, ModelSpec):
        m = spec.model
        symbol, unit = ("C", pretty_unit(m.unit)) if isinstance(m, Diffusion1D) else ("T", "K")
        profile = _profile(result, symbol, unit)
    scope = (
        "Ce dossier décrit un calcul, valable sous les hypothèses et pour les valeurs indiquées. "
        "Il ne constitue ni une simulation certifiée ni une garantie de comportement de "
        "l'installation réelle."
    )
    meta = _meta(run, run.model_id.removeprefix("spec:"), names)
    head = ["Grandeur", "Valeur", "Unité", "Source"]
    choices = _configuration(spec.model_dump(mode="json"))
    return _page(
        names["scenario"],
        f"""
{_table("Identification", ["Champ", "Valeur"], meta)}
<p class="scope"><strong>{tr("Portée.")}</strong> {escape(tr(scope))}</p>
<h2>{tr("Problème étudié")}</h2>
<p>{escape(objective)}</p>{f"<ul>{targets}</ul>" if targets else ""}
{_items("Hypothèses", (*built_in, *stated))}
<h2>{tr("Équations")}</h2>
{"".join(f'<p class="mono">{escape(e)}</p>' for e in equations)}
<h2>{tr("Entrées")}</h2>
{_table("Grandeurs et sources", head, values)}
{_materials(names.get("materials", []))}
{_table("Géométrie, conditions, maillage et réglages", ["Élément", "Choix"], choices, "text")}
<h2>{tr("Résultats")}</h2>
{_table("Grandeurs calculées", ["Grandeur", "Valeur", "Unité"], outputs) if outputs else ""}
{_analysis(result["analysis"]) if "analysis" in result else ""}
{_maps(result["field"]) if "field" in result else ""}
{profile}
{_curves(result) if result.get("time_s") and result["series"] else ""}
<h2>{tr("Diagnostics numériques")}</h2>
{_table("Solveur et maillage", ["Champ", "Valeur"], diagnostics)}
{_warnings(run)}
{_uncertainty(names["reasons"], result.get("analysis", {}).get("kind"))}
{_items("Limites", tuple(limits)) if limits else ""}
""",
    )


def render_pdf(html: str) -> bytes:
    from weasyprint import HTML  # au premier rapport : 27 Mo, inutiles avant

    # Sans fichier cible, WeasyPrint rend les octets du PDF.
    return cast(bytes, HTML(string=html).write_pdf(pdf_variant="pdf/ua-1"))
