"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState, type ReactNode } from "react";
import { STATS, pathLabel, prettyUnit, responseLabel } from "@/components/analysis";
import { Plot } from "@/components/Plot";
import { parse } from "@/components/QuantityFields";
import { setIn, type Spec } from "@/components/SpecEditor";
import { Button, ErrorAlert, Panel, inputClass, useSubmit } from "@/components/ui";
import { api } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import type {
  AnalysisResult,
  CalibrationResult,
  ConvergenceResult,
  DesignResult,
  ModelCard,
  OptimizationResult,
  RunDetail,
  SensitivityResult,
  Surface,
  UncertaintyResult,
  ValueSource,
} from "@/lib/types";

const ROWS = 200; // lignes affichées ; le CSV contient tous les calculs
const SIGN = { at_most: "≤", at_least: "≥" };

/** Copie du résultat avec les unités écrites pour être lues (« mol/m³ »). */
function readable<T>(value: T): T {
  return JSON.parse(JSON.stringify(value), (key, v) => (key === "unit" ? prettyUnit(v) : v));
}

export function AnalysisResults({ run, a: raw }: { run: RunDetail; a: AnalysisResult }) {
  const a = useMemo(() => readable(raw), [raw]);
  switch (a.kind) {
    case "design":
      return <Design a={a} model={run.model} />;
    case "sensitivity":
      return <Sensitivity a={a} model={run.model} />;
    case "uncertainty":
      return <Uncertainty a={a} model={run.model} />;
    case "optimization":
      return <Optimization a={a} run={run} />;
    case "convergence":
      return <Convergence a={a} model={run.model} />;
    case "calibration":
      return <Calibration a={a} run={run} />;
  }
}

/** Libellés des facteurs et des réponses, et nombres (tiret si non défini). */
function useLabels(model: ModelCard | null) {
  const { t, fmt } = useT();
  return {
    t,
    fmt,
    num: (x: number | null | undefined) => (x === null || x === undefined ? "—" : fmt(x)),
    factor: (path: string) => pathLabel(path, model, t),
    response: (r: { name: string; stat: keyof typeof STATS | "value" }) => responseLabel(r, model, t),
  };
}

/** Premier texte de chaque ligne en tête de ligne, le reste en nombres. */
function Table({ caption, head, rows }: { caption: string; head: string[]; rows: ReactNode[][] }) {
  return (
    // Zone défilante atteignable au clavier.
    <div className="max-h-96 overflow-auto" tabIndex={0} role="region" aria-label={caption}>
      <table className="tabular w-full text-sm">
        <caption className="mb-2 text-left font-medium">{caption}</caption>
        <thead>
          <tr>
            {head.map((h, i) => (
              <th key={i} scope="col" className={`px-2 align-bottom ${i ? "text-right" : "text-left"}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-t border-border-subtle">
              {row.map((cell, j) =>
                j ? (
                  <td key={j} className="px-2 text-right">
                    {cell}
                  </td>
                ) : (
                  <th key={j} scope="row" className="px-2 text-left font-normal">
                    {cell}
                  </th>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type Sampled = Exclude<AnalysisResult, CalibrationResult>;

function Points({ a, model }: { a: Sampled; model: ModelCard | null }) {
  const { t, num, factor, response } = useLabels(model);
  const caption =
    a.x.length > ROWS
      ? t("{n} premiers calculs sur {total} (tous dans le CSV)", { n: ROWS, total: a.x.length })
      : t("Tous les calculs");
  return (
    <details>
      <summary className="cursor-pointer">{t("Tableau des calculs")}</summary>
      <div className="mt-2">
        <Table
          caption={caption}
          head={[
            t("Calcul"),
            ...a.factors.map((f) => `${factor(f.path)} [${f.unit}]`),
            ...a.responses.map((r) => `${response(r)} [${r.unit}]`),
          ]}
          rows={a.x.slice(0, ROWS).map((x, i) => [i + 1, ...x.map(num), ...a.y[i].map(num)])}
        />
      </div>
    </details>
  );
}

function Select({
  label,
  value,
  onChange,
  names,
}: {
  label: string;
  value: number;
  onChange: (i: number) => void;
  names: string[];
}) {
  return (
    <label className="flex max-w-md flex-1 flex-col gap-1 text-sm">
      {label}
      <select className={inputClass} value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {names.map((n, i) => (
          <option key={i} value={i}>
            {n}
          </option>
        ))}
      </select>
    </label>
  );
}

const predict = (s: Surface, z: number[]) =>
  s.constant + s.terms.reduce((sum, term, i) => sum + s.coefficients[i] * term.reduce((p, k) => p * z[k], 1), 0);

function Design({ a, model }: { a: DesignResult; model: ModelCard | null }) {
  const { t, fmt, num, factor, response } = useLabels(model);
  const [f, setF] = useState(0);
  const names = a.factors.map((x) => factor(x.path));
  const alone = a.factors.length === 1;
  return (
    <>
      <Panel title={t("Effet des grandeurs")}>
        <div className="flex flex-col gap-6">
          {!alone && <Select label={t("Grandeur en abscisse")} value={f} onChange={setF} names={names} />}
          <div className={`grid gap-6 ${a.responses.length > 1 ? "lg:grid-cols-2" : ""}`}>
            {a.responses.map((r, j) => {
              const data = a.x
                .map((x, i) => [x[f], a.y[i][j]])
                .filter((p) => p[1] !== null)
                .sort((p, q) => p[0]! - q[0]!);
              return (
                <Plot
                  key={j}
                  title={response(r)}
                  x={{ name: `${names[f]} [${a.factors[f].unit}]` }}
                  y={{ name: `[${r.unit}]` }}
                  option={(c) => ({
                    tooltip: {
                      trigger: "item",
                      confine: true,
                      formatter: (p: { value: number[] }) =>
                        `${fmt(p.value[0])} ${a.factors[f].unit}<br/><b>${fmt(p.value[1])} ${r.unit}</b>`,
                    },
                    series: [
                      {
                        type: alone ? "line" : "scatter",
                        data,
                        symbol: "circle",
                        symbolSize: 8,
                        lineStyle: { width: 2 },
                        itemStyle: { color: c.one, borderColor: c.surface, borderWidth: 1 },
                      },
                    ],
                  })}
                />
              );
            })}
          </div>
          <Points a={a} model={model} />
        </div>
      </Panel>
      {a.surfaces.some((s) => s !== null) && (
        <Panel title={t("Surface de réponse")}>
          <div className="flex flex-col gap-6">
            <p className="max-w-prose text-text-muted">
              {t("Polynôme ajusté sur les calculs, pour estimer un point sans relancer le solveur. Q² mesure sa capacité à prédire un calcul qu'il n'a pas vu : 1 est parfait.")}
            </p>
            <Table
              caption={t("Qualité de l'ajustement")}
              head={[t("Résultat"), "R²", "Q²", t("Erreur de prédiction")]}
              rows={a.responses.map((r, j) => {
                const s = a.surfaces[j];
                return [response(r), num(s?.r2), num(s?.q2), s ? `${fmt(s.rmse_cv)} ${r.unit}` : "—"];
              })}
            />
            <Predictor a={a} model={model} />
          </div>
        </Panel>
      )}
    </>
  );
}

function Predictor({ a, model }: { a: DesignResult; model: ModelCard | null }) {
  const { t, fmt, factor, response } = useLabels(model);
  const [values, setValues] = useState(
    a.bounds.map(([lo, hi], i) => {
      const v = a.factors[i].value;
      return String(v >= lo && v <= hi ? v : (lo + hi) / 2);
    }),
  );
  const x = values.map(parse);
  // Hors des bornes du plan, le polynôme n'a aucune valeur : pas d'extrapolation.
  const inside = x.every((v, i) => v >= a.bounds[i][0] && v <= a.bounds[i][1]);
  const z = x.map((v, i) => (2 * (v - a.bounds[i][0])) / (a.bounds[i][1] - a.bounds[i][0]) - 1);
  return (
    <fieldset className="flex flex-col gap-4">
      <legend className="mb-2 font-semibold">{t("Estimer un point")}</legend>
      <div className="grid gap-4 sm:grid-cols-2">
        {a.factors.map((f, i) => (
          <label key={f.path} className="flex flex-col gap-1 text-sm">
            <span>
              {factor(f.path)} <span className="font-mono text-xs text-text-muted">[{f.unit}]</span>
            </span>
            <input
              inputMode="decimal"
              className={`${inputClass} tabular`}
              value={values[i]}
              onChange={(e) => setValues(values.map((v, j) => (j === i ? e.target.value : v)))}
            />
            <span className="text-xs text-text-muted">
              {t("Entre {lo} et {hi}", { lo: fmt(a.bounds[i][0]), hi: fmt(a.bounds[i][1]) })}
            </span>
          </label>
        ))}
      </div>
      <div role="status" className="flex flex-col gap-1">
        {!inside
          ? t("Le point doit rester entre les bornes du plan.")
          : a.responses.map((r, j) => {
              const s = a.surfaces[j];
              return (
                s && (
                  <p key={j} className="tabular">
                    {response(r)} : <strong>{fmt(predict(s, z))}</strong> ± {fmt(s.rmse_cv)} {r.unit}
                    {s.q2 < 0.9 && (
                      <span className="text-warning">
                        {" "}
                        ⚠ {t("estimation peu fiable, Q² inférieur à 0,9")}
                      </span>
                    )}
                  </p>
                )
              );
            })}
      </div>
    </fieldset>
  );
}

const legend = (names: string[], muted: string) => ({
  data: names,
  top: 0,
  left: 0,
  textStyle: { color: muted },
});

function Sensitivity({ a, model }: { a: SensitivityResult; model: ModelCard | null }) {
  const { t, fmt, num, factor, response } = useLabels(model);
  const local = a.method === "local";
  const series = local
    ? [t("À la borne basse"), t("À la borne haute")]
    : [t("Effet direct"), t("Effet total, interactions comprises")];
  return (
    <>
      {a.responses.map((r, j) => {
        // [première barre, seconde barre] par facteur ; en local, écart à la valeur de l'étude.
        const values = a.factors.map((_, i) =>
          local ? [a.low![i][j], a.high![i][j]] : [a.first![j][i], a.total![j][i]],
        );
        const shift = (v: number | null) => (v === null || r.base === null ? null : local ? v - r.base : v);
        const bars = values.map((v) => v.map(shift));
        const size = (i: number) => Math.max(...bars[i].map((v) => Math.abs(v ?? 0)));
        const order = a.factors.map((_, i) => i).sort((p, q) => size(p) - size(q)); // plus fort en haut
        return (
          <Panel key={j} title={response(r)}>
            <div className="flex flex-col gap-6">
              <p className="text-text-muted">
                {local
                  ? t("Écart au résultat de l'étude, {x} {unit}, quand chaque grandeur va seule à ses bornes.", {
                      x: num(r.base),
                      unit: r.unit,
                    })
                  : t("Part de la variance du résultat due à chaque grandeur, sur tout le domaine.")}
              </p>
              <Plot
                title={local ? t("Effet de chaque grandeur") : t("Indices de Sobol")}
                height={120 + 56 * a.factors.length}
                x={{ scale: false, name: local ? `[${r.unit}]` : "" }}
                y={{
                  type: "category",
                  data: order.map((i) => factor(a.factors[i].path)),
                }}
                option={(c) => ({
                  legend: legend(series, c.muted),
                  tooltip: {
                    trigger: "axis",
                    confine: true,
                    axisPointer: { type: "shadow" },
                    valueFormatter: (v: number | null) => (v === null ? "—" : `${fmt(v)} ${local ? r.unit : ""}`),
                  },
                  series: series.map((name, k) => ({
                    name,
                    type: "bar",
                    barMaxWidth: 14,
                    barGap: "15%",
                    itemStyle: { color: k ? c.two : c.one, borderRadius: 3 },
                    data: order.map((i) => bars[i][k]),
                  })),
                })}
              />
              <Table
                caption={local ? t("Résultat aux bornes") : t("Indices de Sobol")}
                head={[
                  t("Grandeur"),
                  t("Domaine"),
                  ...series.map((s) => (local ? `${s} [${r.unit}]` : s)),
                ]}
                rows={[...order].reverse().map((i) => [
                  factor(a.factors[i].path),
                  `${fmt(a.bounds[i][0])} – ${fmt(a.bounds[i][1])} ${a.factors[i].unit}`,
                  ...values[i].map(num),
                ])}
              />
            </div>
          </Panel>
        );
      })}
      <Panel title={t("Calculs")}>
        <Points a={a} model={model} />
      </Panel>
    </>
  );
}

/** Classes de largeur égale ; nombre selon Sturges. */
function histogram(values: number[]) {
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const n = hi > lo ? Math.ceil(Math.log2(values.length)) + 1 : 1;
  const width = (hi - lo) / n || 1;
  const counts = Array<number>(n).fill(0);
  for (const v of values) counts[Math.min(n - 1, Math.floor((v - lo) / width))]++;
  return counts.map((count, i) => ({ lo: lo + i * width, hi: lo + (i + 1) * width, count }));
}

function Uncertainty({ a, model }: { a: UncertaintyResult; model: ModelCard | null }) {
  const { t, fmt, num, factor, response } = useLabels(model);
  const percent = (p: number) => `${fmt(Number((100 * p).toPrecision(3)))} %`;
  return (
    <>
      {a.limits.length > 0 && (
        <Panel title={t("Probabilité de respecter les limites")}>
          <Table
            caption={t("Part des tirages qui respectent chaque limite")}
            head={[t("Résultat"), t("Limite"), t("Probabilité")]}
            rows={a.limits.map((l) => {
              const r = a.responses[l.response];
              return [response(r), `${SIGN[l.kind]} ${fmt(l.limit)} ${r.unit}`, percent(l.probability)];
            })}
          />
        </Panel>
      )}
      {a.responses.map((r, j) => {
        const s = a.stats[j];
        const values = a.y.map((y) => y[j]).filter((v) => v !== null);
        if (s.mean === undefined)
          return (
            <Panel key={j} title={response(r)}>
              <p>{t("Trop peu de calculs aboutis pour une statistique.")}</p>
            </Panel>
          );
        const bins = histogram(values);
        return (
          <Panel key={j} title={response(r)}>
            <div className="flex flex-col gap-6">
              <p className="tabular">
                {t("95 % des tirages sont entre {lo} et {hi} {unit}.", {
                  lo: num(s.p025),
                  hi: num(s.p975),
                  unit: r.unit,
                })}
              </p>
              <Plot
                title={t("Répartition de {n} tirages", { n: values.length })}
                x={{ type: "category", data: bins.map((b) => fmt(Number(((b.lo + b.hi) / 2).toPrecision(4)))), name: `[${r.unit}]` }}
                y={{ scale: false, name: t("Tirages") }}
                option={(c) => ({
                  tooltip: {
                    trigger: "item",
                    confine: true,
                    formatter: (p: { dataIndex: number }) => {
                      const b = bins[p.dataIndex];
                      return `${fmt(b.lo)} – ${fmt(b.hi)} ${r.unit}<br/><b>${b.count}</b>`;
                    },
                  },
                  series: [
                    {
                      type: "bar",
                      barCategoryGap: "4%",
                      itemStyle: { color: c.one, borderRadius: [3, 3, 0, 0] },
                      data: bins.map((b) => b.count),
                    },
                  ],
                })}
              />
              <Table
                caption={t("Statistiques")}
                head={[t("Mesure"), `[${r.unit}]`]}
                rows={[
                  [t("Résultat de l'étude"), num(r.base)],
                  [t("Moyenne"), num(s.mean)],
                  [t("Écart type"), num(s.std)],
                  [t("Quantile 2,5 %"), num(s.p025)],
                  [t("Médiane"), num(s.p50)],
                  [t("Quantile 97,5 %"), num(s.p975)],
                ]}
              />
              <Table
                caption={t("Corrélation de rang avec chaque grandeur, de −1 à 1")}
                head={[t("Grandeur"), t("Corrélation")]}
                rows={a.factors.map((f, i) => [factor(f.path), num(s.rank_correlation?.[i])])}
              />
            </div>
          </Panel>
        );
      })}
      <Panel title={t("Calculs")}>
        <Points a={a} model={model} />
      </Panel>
    </>
  );
}

function Optimization({ a, run }: { a: OptimizationResult; run: RunDetail }) {
  const { t, fmt, num, factor, response } = useLabels(run.model);
  const { fmtDate } = useT();
  const [chosen, setChosen] = useState(a.best);
  const goal = (g: "min" | "max") => (g === "min" ? t("Minimiser") : t("Maximiser"));
  const [first, second] = a.objectives.map((o) => a.responses[o.response]);
  return (
    <>
      <Panel title={a.feasible ? t("Meilleures conditions trouvées") : t("Aucune solution trouvée")}>
        <div className="flex flex-col gap-6">
          <p className="max-w-prose text-text-muted">
            {a.feasible
              ? t("Meilleur point parmi {n} calculs du solveur. Une recherche plus longue peut encore l'améliorer.", { n: a.runs })
              : t("Aucun des {n} calculs ne respecte toutes les contraintes. Voici le plus proche.", { n: a.runs })}
          </p>
          {a.front.length > 1 && (
            <Select
              label={t("Compromis affiché")}
              value={Math.max(0, a.front.indexOf(chosen))}
              onChange={(i) => setChosen(a.front[i])}
              names={a.front.map((i) =>
                [first, second]
                  .map((r, k) => `${fmt(a.y[i][a.objectives[k].response] ?? NaN)} ${r.unit}`)
                  .join(" ; "),
              )}
            />
          )}
          <Table
            caption={t("Conditions")}
            head={[t("Grandeur"), t("Étude"), t("Proposé"), t("Unité")]}
            rows={a.factors.map((f, i) => [
              factor(f.path),
              fmt(f.value),
              <strong key="v">{fmt(a.x[chosen][i])}</strong>,
              f.unit,
            ])}
          />
          <Table
            caption={t("Résultats")}
            head={[t("Résultat"), t("Objectif ou limite"), t("Étude"), t("Proposé"), t("Unité")]}
            rows={a.responses.map((r, j) => [
              response(r),
              [
                ...a.objectives.filter((o) => o.response === j).map((o) => goal(o.goal)),
                ...a.limits
                  .filter((l) => l.response === j)
                  .map((l) => `${SIGN[l.kind]} ${fmt(l.limit)}${l.active && chosen === a.best ? ` (${t("atteinte")})` : ""}`),
              ].join(", "),
              num(r.base),
              <strong key="v">{num(a.y[chosen][j])}</strong>,
              r.unit,
            ])}
          />
          {a.feasible && (
            <SaveVersion
              run={run}
              values={a.factors.map((f, i) => ({ path: f.path, value: a.x[chosen][i] }))}
              source={{
                source: "user",
                reference: t("Optimum calculé le {date}", { date: fmtDate(run.queued_at) }),
              }}
            />
          )}
        </div>
      </Panel>
      <Panel title={second ? t("Compromis entre les deux objectifs") : t("Progression de la recherche")}>
        <div className="flex flex-col gap-6">
          {second ? (
            <Plot
              title={t("Chaque point est un calcul")}
              x={{ name: `${response(first)} [${first.unit}]` }}
              y={{ name: `${response(second)} [${second.unit}]` }}
              option={(c) => {
                const at = (i: number) => a.objectives.map((o) => a.y[i][o.response]);
                const names = [t("Autres calculs"), t("Meilleurs compromis")];
                const others = a.y.map((_, i) => i).filter((i) => !a.front.includes(i));
                return {
                  legend: legend(names, c.muted),
                  tooltip: {
                    trigger: "item",
                    confine: true,
                    formatter: (p: { value: number[] }) =>
                      `<b>${fmt(p.value[0])} ${first.unit}</b><br/><b>${fmt(p.value[1])} ${second.unit}</b>`,
                  },
                  series: [
                    { name: names[0], type: "scatter", symbolSize: 6, itemStyle: { color: c.muted, opacity: 0.45 }, data: others.map(at) },
                    { name: names[1], type: "scatter", symbol: "diamond", symbolSize: 11, itemStyle: { color: c.two, borderColor: c.surface, borderWidth: 1 }, data: a.front.map(at) },
                  ],
                };
              }}
            />
          ) : (
            <Plot
              title={response(first)}
              x={{ name: t("Calcul") }}
              y={{ name: `[${first.unit}]` }}
              option={(c) => ({
                tooltip: {
                  trigger: "item",
                  confine: true,
                  formatter: (p: { value: number[] }) =>
                    `${t("Calcul")} ${p.value[0]}<br/><b>${fmt(p.value[1])} ${first.unit}</b>`,
                },
                series: [
                  {
                    type: "scatter",
                    symbolSize: 8,
                    itemStyle: { color: c.one, borderColor: c.surface, borderWidth: 1 },
                    data: a.y.map((y, i) => [i + 1, y[a.objectives[0].response]]).filter((p) => p[1] !== null),
                    markPoint: {
                      symbol: "circle",
                      symbolSize: 14,
                      itemStyle: { color: c.two },
                      label: { show: true, position: "top", color: c.text, formatter: t("Retenu") },
                      data: [{ coord: [a.best + 1, a.y[a.best][a.objectives[0].response]] }],
                    },
                  },
                ],
              })}
            />
          )}
          <Points a={a} model={run.model} />
        </div>
      </Panel>
    </>
  );
}

function Convergence({ a, model }: { a: ConvergenceResult; model: ModelCard | null }) {
  const { t, fmt, num, response } = useLabels(model);
  const r = a.responses[0];
  const variable = a.variable === "mesh" ? t("maillage") : t("pas de temps");
  return (
    <Panel title={t("Erreur numérique ({variable})", { variable })}>
      <div className="flex flex-col gap-6">
        <p className={`font-semibold ${a.verified ? "text-success" : "text-warning"}`}>
          <span aria-hidden="true">{a.verified ? "✓ " : "⚠ "}</span>
          {a.verified
            ? t("Erreur estimée à {x} {unit}, sous la tolérance de {tol} {unit}.", { x: fmt(a.error), tol: fmt(a.tolerance), unit: r.unit })
            : t("Erreur estimée à {x} {unit}, au-dessus de la tolérance de {tol} {unit}.", { x: fmt(a.error), tol: fmt(a.tolerance), unit: r.unit })}
        </p>
        <Plot
          title={response(r)}
          x={{ name: t("Raffinement (1 = réglage de l'étude)") }}
          y={{ name: `[${r.unit}]` }}
          option={(c) => ({
            tooltip: {
              trigger: "item",
              confine: true,
              formatter: (p: { value: number[] }) => `× ${fmt(p.value[0])}<br/><b>${fmt(p.value[1])} ${r.unit}</b>`,
            },
            series: [
              {
                type: "line",
                symbol: "circle",
                symbolSize: 9,
                lineStyle: { width: 2 },
                itemStyle: { color: c.one },
                data: a.levels.map((l) => [l.factor, l.value]),
                ...(a.extrapolated !== null && {
                  markLine: {
                    symbol: "none",
                    lineStyle: { color: c.two, type: "dashed" },
                    label: { color: c.text, position: "insideStartTop", formatter: t("Valeur extrapolée") },
                    data: [{ yAxis: a.extrapolated }],
                  },
                }),
              },
            ],
          })}
        />
        <Table
          caption={t("Niveaux calculés")}
          head={[t("Raffinement"), `${response(r)} [${r.unit}]`]}
          rows={a.levels.map((l) => [`× ${fmt(l.factor)}`, fmt(l.value)])}
        />
        <Table
          caption={t("Extrapolation de Richardson")}
          head={[t("Mesure"), t("Valeur")]}
          rows={[
            [t("Ordre observé"), num(a.order)],
            [t("Ordre théorique"), num(a.expected_order)],
            [t("Valeur extrapolée"), a.extrapolated === null ? "—" : `${fmt(a.extrapolated)} ${r.unit}`],
          ]}
        />
        {a.extrapolated === null && (
          <p className="max-w-prose text-text-muted">
            {t("Le résultat ne décroît pas régulièrement avec le raffinement : l'erreur affichée est trois fois l'écart entre les niveaux, une estimation prudente.")}
          </p>
        )}
      </div>
    </Panel>
  );
}

function Calibration({ a, run }: { a: CalibrationResult; run: RunDetail }) {
  const { t, fmt, num, factor } = useLabels(run.model);
  return (
    <>
      <Panel title={t("Valeurs calées")}>
        <div className="flex flex-col gap-6">
          <Table
            caption={t("Sur {n} mesures de « {dataset} »", { n: a.points, dataset: a.dataset })}
            head={[t("Grandeur"), t("Départ"), t("Valeur calée"), t("Écart type"), t("Intervalle à 95 %"), t("Unité")]}
            rows={a.values.map((v) => [
              factor(v.path),
              fmt(v.start),
              <strong key="v">{fmt(v.value)}</strong>,
              num(v.std),
              `${num(v.low)} – ${num(v.high)}`,
              v.unit,
            ])}
          />
          {a.values.length > 1 && (
            <Table
              caption={t("Corrélation entre les valeurs calées")}
              head={[t("Grandeur"), ...a.values.map((v) => factor(v.path))]}
              rows={a.values.map((v, i) => [factor(v.path), ...a.correlation[i].map(num)])}
            />
          )}
          <p className="max-w-prose text-text-muted">
            {t("Une corrélation proche de ±1 signale deux grandeurs que ces mesures ne séparent pas. Validez le modèle calé sur un autre essai.")}
          </p>
          {a.success && (
            <SaveVersion
              run={run}
              values={a.values}
              source={{ source: "dataset", reference: a.reference }}
            />
          )}
        </div>
      </Panel>
      <Panel title={t("Modèle et mesures")}>
        <div className="flex flex-col gap-8">
          {a.fit.map((f) => (
            <div key={f.series} className="flex flex-col gap-3">
              <Plot
                title={f.series}
                x={{ name: "t [s]" }}
                y={{ name: `[${f.unit}]` }}
                option={(c) => {
                  const names = [t("Modèle calé"), t("Mesures")];
                  return {
                    legend: legend(names, c.muted),
                    tooltip: {
                      trigger: "axis",
                      confine: true,
                      valueFormatter: (v: number) => `${fmt(v)} ${f.unit}`,
                    },
                    series: [
                      { name: names[0], type: "line", showSymbol: false, lineStyle: { width: 2 }, itemStyle: { color: c.one }, data: f.model_time_s.map((x, i) => [x, f.model[i]]) },
                      { name: names[1], type: "scatter", symbolSize: 8, itemStyle: { color: c.two, borderColor: c.surface, borderWidth: 1 }, data: f.time_s.map((x, i) => [x, f.measured[i]]).filter((p) => p[1] !== null) },
                    ],
                  };
                }}
              />
              <details>
                <summary className="cursor-pointer">{t("Tableau des mesures")}</summary>
                <Table
                  caption={f.series}
                  head={["t [s]", `${t("Mesures")} [${f.unit}]`]}
                  rows={f.time_s.map((x, i) => [fmt(x), num(f.measured[i])])}
                />
              </details>
            </div>
          ))}
        </div>
      </Panel>
    </>
  );
}

/** Enregistre des valeurs trouvées dans une nouvelle version de l'étude, avec leur source. */
function SaveVersion({
  run,
  values,
  source,
}: {
  run: RunDetail;
  values: { path: string; value: number }[];
  source: ValueSource;
}) {
  const { t } = useT();
  const router = useRouter();
  const { pending, error, run: submit } = useSubmit();
  const save = async () => {
    const comment = source.reference.slice(0, 500);
    if (run.model) {
      const found = Object.fromEntries(values.map((v) => [v.path.split(".")[1], v.value]));
      const merged = (old: Record<string, number>) =>
        Object.fromEntries(Object.entries(old).map(([k, x]) => [k, found[k] ?? x]));
      await api(`/studies/${run.study_id}/versions`, {
        method: "POST",
        body: {
          parameters: merged(run.inputs.parameters),
          initial_state: merged(run.inputs.initial_state),
          sources: Object.fromEntries(Object.keys(found).map((k) => [k, source])),
          comment,
        },
      });
    } else {
      let spec = run.inputs.spec as Spec;
      for (const v of values) {
        const path = v.path.split(".").map((k) => (/^\d+$/.test(k) ? Number(k) : k));
        for (const [k, x] of Object.entries({ value: v.value, ...source }))
          spec = setIn(spec, [...path, k], x) as Spec;
      }
      await api(`/studies/${run.study_id}/spec-versions`, { method: "POST", body: { spec, comment } });
    }
    router.push(`/etudes/${run.study_id}`);
  };
  return (
    <div className="flex flex-col items-start gap-2">
      <ErrorAlert error={error} />
      <Button type="button" variant="secondary" disabled={pending} onClick={() => void submit(save)}>
        {t("Créer une version avec ces valeurs")}
      </Button>
    </div>
  );
}
