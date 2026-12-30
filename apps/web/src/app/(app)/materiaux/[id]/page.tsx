"use client";

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Conditions } from "@/components/Conditions";
import { MaterialForm } from "@/components/MaterialForm";
import { CATEGORIES, conditions, range, readConditions } from "@/components/materials";
import { Plot } from "@/components/Plot";
import { Breadcrumb, Button, ErrorAlert, Loading, Panel, useSubmit } from "@/components/ui";
import { api, useResource } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import type { Material, MaterialProperty, MaterialValue } from "@/lib/types";

export default function MaterialPage() {
  const { id } = useParams<{ id: string }>();
  const { t } = useT();
  const { data: m, error, reload } = useResource<Material>(`/materials/${id}`);
  const [editing, setEditing] = useState(false);
  if (!m) return error ? <ErrorAlert error={error} /> : <Loading />;
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <div>
        <Breadcrumb items={[{ label: t("Matériaux"), href: "/materiaux" }, { label: m.name }]} />
        <h1 className="text-3xl font-semibold text-balance">{m.name}</h1>
        <p className="text-text-muted">
          {t(CATEGORIES[m.category])} · {t("version {n}", { n: m.version })}
          {m.composition && ` · ${m.composition}`}
        </p>
        {m.description && <p className="mt-1 max-w-prose">{m.description}</p>}
      </div>
      {m.own && <OwnActions id={m.id} editing={editing} setEditing={setEditing} />}
      {editing ? (
        <MaterialForm
          key={m.version}
          sheet={m.sheet}
          onSave={async (sheet) => {
            await api(`/materials/${m.id}/versions`, { method: "POST", body: { sheet } });
            setEditing(false);
            await reload();
          }}
        />
      ) : (
        <>
          <Calculator material={m} />
          {m.details.map((p) => (
            <Property key={`${p.key}/${p.variant}`} p={p} />
          ))}
        </>
      )}
    </div>
  );
}

function OwnActions({ id, editing, setEditing }: { id: string; editing: boolean; setEditing: (v: boolean) => void }) {
  const { t } = useT();
  const router = useRouter();
  const [asked, setAsked] = useState(false);
  const { pending, error, run } = useSubmit();
  return (
    <div className="flex flex-col gap-2">
      <ErrorAlert error={error} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" variant="secondary" onClick={() => setEditing(!editing)}>
          {editing ? t("Annuler") : t("Modifier (nouvelle version)")}
        </Button>
        {!editing && (
          <Button
            type="button"
            variant="secondary"
            disabled={pending}
            onClick={() =>
              asked
                ? void run(async () => {
                    await api(`/materials/${id}`, { method: "DELETE" });
                    router.push("/materiaux");
                  })
                : setAsked(true)
            }
          >
            {asked ? t("Confirmer le retrait") : t("Retirer la fiche")}
          </Button>
        )}
        {asked && !editing && (
          <p role="status" className="text-sm">
            {t("La fiche disparaîtra de la liste ; les études qui la citent restent valables.")}
          </p>
        )}
      </div>
    </div>
  );
}

/** Lecture de toutes les propriétés aux conditions choisies, par le même calcul qu'une étude. */
function Calculator({ material }: { material: Material }) {
  const { t, fmt } = useT();
  const axes = conditions(material.details, false);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [values, setValues] = useState<MaterialValue[]>([]);
  const { pending, error, run } = useSubmit();
  const at = readConditions(axes, draft);
  if (axes.length === 0) return null;
  return (
    <Panel title={t("Valeurs à une condition")}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () =>
            setValues(
              await api<MaterialValue[]>(`/materials/${material.id}/values`, {
                method: "POST",
                body: {
                  version: material.version,
                  at,
                  properties: material.details.map((p) => ({ key: p.key, variant: p.variant })),
                },
              }),
            ),
          );
        }}
      >
        <div className="grid items-end gap-4 sm:grid-cols-3">
          <Conditions axes={axes} draft={draft} onChange={setDraft} />
          <div>
            <Button type="submit" disabled={pending || at === null}>
              {t("Calculer")}
            </Button>
          </div>
        </div>
        <ErrorAlert error={error} />
        {values.length > 0 && (
          <div className="overflow-x-auto" role="status">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border-subtle text-left">
                  <th scope="col" className="py-1 pr-3">{t("Grandeur")}</th>
                  <th scope="col" className="py-1">{t("Valeur")}</th>
                </tr>
              </thead>
              <tbody>
                {values.map((v) => (
                  <tr key={`${v.key}/${v.variant}`} className="border-b border-border-subtle">
                    <th scope="row" className="py-1 pr-3 text-left font-normal">{v.label}</th>
                    <td className="tabular py-1">
                      {v.value ? `${fmt(v.value.value ?? NaN)} ${pretty(v.value.unit)}` : v.problem}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </form>
    </Panel>
  );
}

/** Même notation que l'API (library.pretty_unit). */
const pretty = (unit: string) =>
  unit.replace("dimensionless", "").replace("**2", "²").replace("**3", "³").replaceAll("*", "·");

function Property({ p }: { p: MaterialProperty }) {
  const tr = useT();
  const { t, fmt } = tr;
  return (
    <Panel title={p.label}>
      <div className="flex flex-col gap-3">
        {p.form === "value" && (
          <p className="tabular text-xl font-semibold">
            {fmt(p.value ?? NaN)} {p.unit}
          </p>
        )}
        {p.form === "expression" && (
          <div className="text-sm">
            <p className="font-mono break-words">{p.expression}</p>
            <p className="text-text-muted">
              {[`[${p.unit || "–"}]`, ...Object.entries(p.parameters).map(([n, v]) => `${n} = ${v}`)].join(" ; ")}
            </p>
          </div>
        )}
        {p.curve.length > 0 && (
          <Plot
            title={`${p.label} [${p.curve_unit}]`}
            height={260}
            x={{ name: "T [K]" }}
            y={{ name: `[${p.curve_unit}]` }}
            option={(c) => ({
              tooltip: {
                trigger: "axis",
                confine: true,
                formatter: (s: { value: number[] }[]) =>
                  `${fmt(Number(s[0].value[0].toFixed(2)))} K<br/><b>${fmt(Number(s[0].value[1].toPrecision(5)))} ${p.curve_unit}</b>`,
              },
              series: [
                {
                  type: "line",
                  data: p.curve,
                  showSymbol: false,
                  lineStyle: { width: 2 },
                  itemStyle: { color: c.one },
                },
              ],
            })}
          />
        )}
        {p.curve.length > 0 && <Points p={p} />}
        <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[10rem_1fr]">
          {p.axes.length > 0 && (
            <>
              <dt className="text-text-muted">{t("Domaine de validité")}</dt>
              <dd>{p.axes.map((a) => range(a, tr)).join(" ; ")}</dd>
            </>
          )}
          {p.uncertainty !== null && (
            <>
              <dt className="text-text-muted">{t("Incertitude publiée")}</dt>
              <dd>± {fmt(p.uncertainty)} %</dd>
            </>
          )}
          <dt className="text-text-muted">{t("Source")}</dt>
          <dd>
            {p.url ? (
              <a href={p.url} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-2">
                {p.citation}
              </a>
            ) : (
              p.citation
            )}
          </dd>
          {p.note && (
            <>
              <dt className="text-text-muted">{t("Note")}</dt>
              <dd>{p.note}</dd>
            </>
          )}
        </dl>
      </div>
    </Panel>
  );
}

function Points({ p }: { p: MaterialProperty }) {
  const { t, fmt } = useT();
  const rows = p.form === "points" ? p.points : p.curve.filter((_, i) => i % 4 === 0);
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-primary">
        {p.form === "points" ? t("Points de la table") : t("Valeurs calculées par la formule")}
      </summary>
      <table className="mt-2">
        <thead>
          <tr className="border-b border-border-subtle text-left">
            <th scope="col" className="py-1 pr-6">T [K]</th>
            <th scope="col" className="py-1">[{p.unit}]</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map(([x, y]) => (
            <tr key={x} className="border-b border-border-subtle">
              <td className="py-1 pr-6">{fmt(Number(x.toFixed(2)))}</td>
              <td className="py-1">{fmt(Number(y.toPrecision(5)))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
