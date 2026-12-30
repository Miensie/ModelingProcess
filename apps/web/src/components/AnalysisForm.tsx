"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { CreditsNote } from "@/components/Credits";
import { KINDS, STATS, pathLabel, prettyUnit, responseLabel } from "@/components/analysis";
import { parse } from "@/components/QuantityFields";
import { Button, ErrorAlert, Field, Loading, inputClass, useSubmit } from "@/components/ui";
import { api, useResource } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import type {
  AnalysisKind,
  AnalysisOptions,
  ModelCard,
  RunSummary,
  Scenario,
  Stat,
} from "@/lib/types";

type FactorRow = { path: string; low: string; high: string; spread: string; distribution: string };
type ResponseRow = { name: string; stat: Stat };
type LimitRow = ResponseRow & { kind: "at_most" | "at_least"; limit: string; unit: string };
type Method = "grid" | "latin_hypercube" | "central_composite" | "local" | "sobol";

const SAMPLES = [32, 64, 128, 256, 512];

/** Nombre de calculs demandés, comme planned_runs dans sim-core. */
function planned(kind: AnalysisKind, method: Method, k: number, n: number): number {
  if (kind === "design")
    return method === "grid" ? n ** k : method === "latin_hypercube" ? n : 2 ** k + 2 * k + 1;
  if (kind === "sensitivity") return method === "sobol" ? n * (k + 2) : 2 * k;
  if (kind === "convergence") return 3;
  if (kind === "calibration") return 20 * (k + 1);
  return n;
}

/** Prépare une analyse de la version, crée son scénario et lance le calcul. */
export function AnalysisForm({ versionId, model }: { versionId: string; model: ModelCard | null }) {
  const options = useResource<AnalysisOptions>(`/study-versions/${versionId}/analysis-options`);
  if (options.error) return <ErrorAlert error={options.error} />;
  if (!options.data) return <Loading />;
  return <Form key={versionId} versionId={versionId} model={model} options={options.data} />;
}

function Form({
  versionId,
  model,
  options,
}: {
  versionId: string;
  model: ModelCard | null;
  options: AnalysisOptions;
}) {
  const router = useRouter();
  const { t, fmt } = useT();
  const { pending, error, run } = useSubmit();
  const firstResponse = (): ResponseRow => ({
    name: options.responses[0]?.name ?? "",
    stat: options.responses[0]?.series ? "final" : "value",
  });
  const newFactor = (used: FactorRow[]): FactorRow => ({
    path:
      options.factors.find((f) => !used.some((u) => u.path === f.path))?.path ??
      options.factors[0]?.path ??
      "",
    low: "",
    high: "",
    spread: "",
    distribution: "normal",
  });
  const [kind, setKind] = useState<AnalysisKind>("design");
  const [name, setName] = useState("");
  const [factors, setFactors] = useState<FactorRow[]>([newFactor([])]);
  const [responses, setResponses] = useState<ResponseRow[]>([firstResponse()]);
  const [goals, setGoals] = useState<("min" | "max")[]>(["min", "min"]);
  const [limits, setLimits] = useState<LimitRow[]>([]);
  const [designMethod, setDesignMethod] = useState<Method>("grid");
  const [sensitivityMethod, setSensitivityMethod] = useState<Method>("local");
  const [points, setPoints] = useState("11");
  const [samples, setSamples] = useState("128");
  const [draws, setDraws] = useState("200");
  const [budget, setBudget] = useState("150");
  const [variable, setVariable] = useState(options.convergence[0] ?? "mesh");
  const [tolerance, setTolerance] = useState("");
  const [dataset, setDataset] = useState("");
  const [csv, setCsv] = useState("");

  const kinds = (Object.keys(KINDS) as AnalysisKind[]).filter(
    (k) =>
      (k !== "convergence" || options.convergence.length > 0) &&
      (k !== "calibration" || options.calibration),
  );
  const method = kind === "sensitivity" ? sensitivityMethod : designMethod;
  const count = { design: points, sensitivity: samples, uncertainty: draws, optimization: budget };
  const n = parse(count[kind as keyof typeof count] ?? "0");
  const total = planned(kind, method, factors.length, n);
  const hasFactors = kind !== "convergence";
  const maxResponses = kind === "optimization" ? 2 : kind === "convergence" ? 1 : 10;
  const shown = responses.slice(0, maxResponses);
  const hasLimits = kind === "optimization" || kind === "uncertainty";

  const set = <T,>(rows: T[], i: number, change: Partial<T>) =>
    rows.map((r, j) => (j === i ? { ...r, ...change } : r));

  const bounded = factors.map((f) => ({ path: f.path, low: parse(f.low), high: parse(f.high) }));
  const constraints = limits.map((l) => ({
    response: { name: l.name, stat: l.stat },
    kind: l.kind,
    limit: parse(l.limit),
    unit: l.unit,
  }));
  const body = () => {
    switch (kind) {
      case "design":
        return { kind, method, factors: bounded, points: method === "central_composite" ? 2 : n, responses: shown };
      case "sensitivity":
        return { kind, method, factors: bounded, samples: n, responses: shown };
      case "uncertainty":
        return {
          kind,
          factors: factors.map((f) => ({ path: f.path, distribution: f.distribution, spread: parse(f.spread) })),
          samples: n,
          responses: shown,
          limits: constraints,
        };
      case "optimization":
        return {
          kind,
          factors: bounded,
          objectives: shown.map((response, i) => ({ response, goal: goals[i] })),
          constraints,
          budget: n,
        };
      case "convergence":
        return { kind, variable, response: shown[0], tolerance: parse(tolerance) };
      case "calibration":
        return { kind, factors: bounded, dataset, csv };
    }
  };
  // Le serveur contrôle tout ; ici, seulement ce qui empêcherait d'écrire la demande.
  const numbers = [
    ...(hasFactors
      ? kind === "uncertainty"
        ? factors.map((f) => parse(f.spread))
        : bounded.flatMap((f) => [f.low, f.high])
      : [parse(tolerance)]),
    ...(hasLimits ? constraints.map((c) => c.limit) : []),
    total,
  ];
  const valid =
    numbers.every(Number.isFinite) && (kind !== "calibration" || (dataset.trim() && csv.trim()));

  const responseSelect = (row: ResponseRow, label: string, change: (r: ResponseRow) => void) => {
    const series = options.responses.find((r) => r.name === row.name)?.series;
    return (
      <>
        <select
          aria-label={label}
          className={`${inputClass} sm:flex-1`}
          value={row.name}
          onChange={(e) => {
            const r = options.responses.find((x) => x.name === e.target.value)!;
            change({
              name: r.name,
              stat: !r.series ? "value" : row.stat === "value" ? "final" : row.stat,
            });
          }}
        >
          {options.responses.map((r) => (
            <option key={r.name} value={r.name}>
              {responseLabel({ name: r.name }, model, t)} [{prettyUnit(r.unit)}]
            </option>
          ))}
        </select>
        {series && (
          <select
            aria-label={t("Valeur lue, {label}", { label })}
            className={`${inputClass} sm:w-40`}
            value={row.stat}
            onChange={(e) => change({ ...row, stat: e.target.value as Stat })}
          >
            {Object.entries(STATS).map(([k, l]) => (
              <option key={k} value={k}>
                {t(l)}
              </option>
            ))}
          </select>
        )}
      </>
    );
  };
  const remove = (label: string, onClick: () => void) => (
    <Button type="button" variant="secondary" aria-label={label} onClick={onClick}>
      <span aria-hidden="true">✕</span>
    </Button>
  );
  const numberInput = (label: string, value: string, onChange: (v: string) => void, unit = "") => (
    <label className="flex flex-col gap-1 text-sm">
      <span>
        {label}
        {unit && <span className="font-mono text-xs text-text-muted"> [{prettyUnit(unit)}]</span>}
      </span>
      <input
        inputMode="decimal"
        autoComplete="off"
        className={`${inputClass} tabular sm:w-32`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );

  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const s = await api<Scenario>(`/study-versions/${versionId}/scenarios`, {
            method: "POST",
            body: { name: name.trim() || t(KINDS[kind].title), analysis: body() },
          });
          const r = await api<RunSummary>(`/scenarios/${s.id}/runs`, { method: "POST" });
          router.push(`/runs/${r.id}`);
        });
      }}
    >
      <ErrorAlert error={error} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("Type d'analyse")} hint={t(KINDS[kind].description)}>
          {(p) => (
            <select
              {...p}
              className={inputClass}
              value={kind}
              onChange={(e) => setKind(e.target.value as AnalysisKind)}
            >
              {kinds.map((k) => (
                <option key={k} value={k}>
                  {t(KINDS[k].title)}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label={t("Nom de l'analyse (facultatif)")}>
          {(p) => (
            <input
              {...p}
              maxLength={200}
              className={inputClass}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
      </div>

      {hasFactors && (
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-2 font-semibold">
            {kind === "calibration" ? t("Grandeurs à caler") : t("Grandeurs à faire varier")}
          </legend>
          {factors.map((f, i) => {
            const option = options.factors.find((o) => o.path === f.path);
            const change = (c: Partial<FactorRow>) => setFactors(set(factors, i, c));
            return (
              <div
                key={i}
                role="group"
                aria-label={t("Grandeur {n}", { n: i + 1 })}
                className="flex flex-col gap-3 border-l-2 border-border-subtle pl-3"
              >
                <div className="flex gap-2">
                  <select
                    aria-label={t("Grandeur")}
                    className={inputClass}
                    value={f.path}
                    onChange={(e) => change({ path: e.target.value, low: "", high: "", spread: "" })}
                  >
                    {options.factors.map((o) => (
                      <option key={o.path} value={o.path}>
                        {pathLabel(o.path, model, t)}
                      </option>
                    ))}
                  </select>
                  {factors.length > 1 &&
                    remove(t("Retirer la grandeur {n}", { n: i + 1 }), () =>
                      setFactors(factors.filter((_, j) => j !== i)),
                    )}
                </div>
                <div className="flex flex-wrap items-end gap-3">
                  {kind === "uncertainty" ? (
                    <>
                      <label className="flex flex-col gap-1 text-sm">
                        {t("Loi")}
                        <select
                          className={inputClass}
                          value={f.distribution}
                          onChange={(e) => change({ distribution: e.target.value })}
                        >
                          <option value="normal">{t("normale")}</option>
                          <option value="uniform">{t("uniforme")}</option>
                        </select>
                      </label>
                      {numberInput(
                        f.distribution === "normal" ? t("Écart type") : t("Demi-largeur"),
                        f.spread,
                        (spread) => change({ spread }),
                        option?.unit,
                      )}
                    </>
                  ) : (
                    <>
                      {numberInput(t("De"), f.low, (low) => change({ low }), option?.unit)}
                      {numberInput(t("À"), f.high, (high) => change({ high }), option?.unit)}
                      {option && option.value !== 0 && (
                        <Button
                          type="button"
                          variant="secondary"
                          onClick={() => {
                            const ends = [0.8, 1.2].map((x) => Number((option.value * x).toPrecision(6)));
                            ends.sort((a, b) => a - b);
                            change({ low: String(ends[0]), high: String(ends[1]) });
                          }}
                        >
                          ±20 %
                        </Button>
                      )}
                    </>
                  )}
                  {option && (
                    <p className="tabular pb-2 text-sm text-text-muted">
                      {t("Étude : {x} {unit}", { x: fmt(option.value), unit: prettyUnit(option.unit) })}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
          {factors.length < Math.min(10, options.factors.length) && (
            <div>
              <Button
                type="button"
                variant="secondary"
                onClick={() => setFactors([...factors, newFactor(factors)])}
              >
                {t("Ajouter une grandeur")}
              </Button>
            </div>
          )}
        </fieldset>
      )}

      {kind === "calibration" ? (
        <fieldset className="flex flex-col gap-4">
          <legend className="mb-2 font-semibold">{t("Mesures")}</legend>
          <Field
            label={t("Identification du jeu de mesures")}
            hint={t("Elle devient la source des valeurs calées, par exemple « Essai 12 du 3 mars, réacteur R1 ».")}
          >
            {(p) => (
              <input {...p} maxLength={200} className={inputClass} value={dataset}
                onChange={(e) => setDataset(e.target.value)} />
            )}
          </Field>
          <Field label={t("Fichier CSV")}>
            {(p) => (
              <input {...p} type="file" accept=".csv,text/csv,text/plain" className={inputClass}
                onChange={(e) => void e.target.files?.[0]?.text().then(setCsv)} />
            )}
          </Field>
          <Field
            label={t("Contenu du fichier")}
            hint={t("Première colonne : le temps. En-têtes « nom [unité] », le nom étant celui d'une série du modèle : {names}.", {
              names: options.responses.filter((r) => r.series).map((r) => r.name).join(", "),
            })}
          >
            {(p) => (
              <textarea {...p} rows={6} className={`${inputClass} font-mono`} value={csv}
                placeholder={`t [s],${options.responses.find((r) => r.series)?.name} [${options.responses.find((r) => r.series)?.unit}]`}
                onChange={(e) => setCsv(e.target.value)} />
            )}
          </Field>
        </fieldset>
      ) : (
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-2 font-semibold">
            {kind === "optimization" ? t("Objectifs") : t("Résultats étudiés")}
          </legend>
          {shown.map((r, i) => (
            <div key={i} className="flex flex-col gap-2 sm:flex-row">
              {kind === "optimization" && (
                <select
                  aria-label={t("Sens de l'objectif {n}", { n: i + 1 })}
                  className={`${inputClass} sm:w-36`}
                  value={goals[i]}
                  onChange={(e) =>
                    setGoals(goals.map((g, j) => (j === i ? (e.target.value as "min" | "max") : g)))
                  }
                >
                  <option value="min">{t("Minimiser")}</option>
                  <option value="max">{t("Maximiser")}</option>
                </select>
              )}
              {responseSelect(r, t("Résultat {n}", { n: i + 1 }), (x) => setResponses(set(responses, i, x)))}
              {shown.length > 1 &&
                remove(t("Retirer le résultat {n}", { n: i + 1 }), () =>
                  setResponses(responses.filter((_, j) => j !== i)),
                )}
            </div>
          ))}
          {shown.length < Math.min(maxResponses, options.responses.length * 4) && (
            <div>
              <Button
                type="button"
                variant="secondary"
                onClick={() => {
                  const next = options.responses.find((o) => !shown.some((s) => s.name === o.name));
                  setResponses([
                    ...shown,
                    next ? { name: next.name, stat: next.series ? "final" : "value" } : firstResponse(),
                  ]);
                }}
              >
                {kind === "optimization" ? t("Ajouter un second objectif") : t("Ajouter un résultat")}
              </Button>
            </div>
          )}
        </fieldset>
      )}

      {hasLimits && (
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-2 font-semibold">
            {kind === "optimization" ? t("Contraintes") : t("Limites à vérifier")}
          </legend>
          {limits.map((l, i) => {
            const change = (c: Partial<LimitRow>) => setLimits(set(limits, i, c));
            const unit = options.responses.find((r) => r.name === l.name)?.unit;
            return (
              <div key={i} role="group" aria-label={t("Limite {n}", { n: i + 1 })}
                className="flex flex-col gap-2 border-l-2 border-border-subtle pl-3">
                <div className="flex flex-col gap-2 sm:flex-row">
                  {responseSelect(l, t("Résultat limité"), (x) => change({ ...x, unit: "" }))}
                  {remove(t("Retirer la limite {n}", { n: i + 1 }), () =>
                    setLimits(limits.filter((_, j) => j !== i)),
                  )}
                </div>
                <div className="flex flex-wrap items-end gap-3">
                  <select
                    aria-label={t("Sens de la limite")}
                    className={`${inputClass} sm:w-36`}
                    value={l.kind}
                    onChange={(e) => change({ kind: e.target.value as LimitRow["kind"] })}
                  >
                    <option value="at_most">{t("au plus")}</option>
                    <option value="at_least">{t("au moins")}</option>
                  </select>
                  {numberInput(t("Valeur limite"), l.limit, (limit) => change({ limit }))}
                  <label className="flex flex-col gap-1 text-sm">
                    {t("Unité")}
                    <input className={`${inputClass} font-mono sm:w-32`} value={l.unit} placeholder={unit}
                      onChange={(e) => change({ unit: e.target.value })} />
                  </label>
                </div>
              </div>
            );
          })}
          <div>
            <Button
              type="button"
              variant="secondary"
              onClick={() =>
                setLimits([...limits, { ...firstResponse(), kind: "at_most", limit: "", unit: "" }])
              }
            >
              {kind === "optimization" ? t("Ajouter une contrainte") : t("Ajouter une limite")}
            </Button>
          </div>
        </fieldset>
      )}

      <div className="flex flex-wrap items-end gap-4">
        {kind === "design" && (
          <>
            <label className="flex flex-col gap-1 text-sm">
              {t("Plan")}
              <select className={inputClass} value={designMethod}
                onChange={(e) => setDesignMethod(e.target.value as Method)}>
                <option value="grid">{t("Grille régulière")}</option>
                <option value="latin_hypercube">{t("Hypercube latin")}</option>
                <option value="central_composite">{t("Composite à faces centrées")}</option>
              </select>
            </label>
            {designMethod !== "central_composite" &&
              numberInput(
                designMethod === "grid" ? t("Points par grandeur") : t("Nombre de points"),
                points,
                setPoints,
              )}
          </>
        )}
        {kind === "sensitivity" && (
          <>
            <label className="flex flex-col gap-1 text-sm">
              {t("Méthode")}
              <select className={inputClass} value={sensitivityMethod}
                onChange={(e) => setSensitivityMethod(e.target.value as Method)}>
                <option value="local">{t("Une grandeur à la fois")}</option>
                <option value="sobol">{t("Indices de Sobol (interactions comprises)")}</option>
              </select>
            </label>
            {sensitivityMethod === "sobol" && (
              <label className="flex flex-col gap-1 text-sm">
                {t("Tirages de base")}
                <select className={inputClass} value={samples} onChange={(e) => setSamples(e.target.value)}>
                  {SAMPLES.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </label>
            )}
          </>
        )}
        {kind === "uncertainty" && numberInput(t("Nombre de tirages"), draws, setDraws)}
        {kind === "optimization" && numberInput(t("Nombre maximal de calculs"), budget, setBudget)}
        {kind === "convergence" && (
          <>
            <label className="flex flex-col gap-1 text-sm">
              {t("Grandeur raffinée")}
              <select className={inputClass} value={variable}
                onChange={(e) => setVariable(e.target.value as typeof variable)}>
                {options.convergence.map((v) => (
                  <option key={v} value={v}>
                    {v === "mesh" ? t("Maillage") : t("Pas de temps")}
                  </option>
                ))}
              </select>
            </label>
            {numberInput(
              t("Erreur acceptée"),
              tolerance,
              setTolerance,
              options.responses.find((r) => r.name === shown[0].name)?.unit,
            )}
          </>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={pending || !valid}>
          <span aria-hidden="true">▶</span> {t("Lancer l'analyse")}
        </Button>
        {Number.isFinite(total) && (
          <p className="tabular text-sm text-text-muted">
            {kind === "calibration"
              ? t("Environ {n} calculs", { n: fmt(total) })
              : t("{n} calculs", { n: fmt(total) })}
          </p>
        )}
      </div>
      <CreditsNote queue="heavy" />
    </form>
  );
}
