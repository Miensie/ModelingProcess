"use client";

// Fiche de matériau d'une organisation : création et nouvelle version. Les listes (table,
// paramètres, variables) se saisissent une ligne par élément, ce qui permet de les coller depuis
// un tableur ; le serveur contrôle unités, domaine et formule.

import { useState } from "react";
import { CATEGORIES } from "@/components/materials";
import { parse } from "@/components/QuantityFields";
import { Button, ErrorAlert, Field, Panel, inputClass, useSubmit } from "@/components/ui";
import { useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import type { MaterialCategory, MaterialSheet } from "@/lib/types";

const KEYS: [string, string, string][] = [
  ["density", msg("Masse volumique"), "kg/m**3"],
  ["heat_capacity", msg("Capacité thermique"), "J/(kg*K)"],
  ["conductivity", msg("Conductivité"), "W/(m*K)"],
  ["diffusivity", msg("Diffusivité"), "m**2/s"],
  ["young", msg("Module d'Young"), "GPa"],
  ["poisson", msg("Coefficient de Poisson"), "dimensionless"],
  ["expansion", msg("Dilatation thermique"), "1/K"],
  ["viscosity", msg("Viscosité dynamique"), "Pa*s"],
  ["activation_energy", msg("Énergie d'activation"), "kJ/mol"],
  ["rate_constant", msg("Constante de vitesse"), "1/s"],
];

type Form = "value" | "points" | "expression";
type Row = {
  key: string;
  variant: string;
  unit: string;
  form: Form;
  value: string;
  points: string;
  expression: string;
  parameters: string;
  variables: string;
  uncertainty: string;
  citation: string;
  url: string;
  note: string;
};

const EMPTY: Row = {
  key: "density", variant: "", unit: "kg/m**3", form: "value", value: "", points: "", expression: "",
  parameters: "", variables: "", uncertainty: "", citation: "", url: "", note: "",
};

const join = (cells: (string | number | null)[]) => cells.map((c) => c ?? "").join(" ; ");

function toRow(p: MaterialSheet["properties"][number]): Row {
  return {
    ...EMPTY,
    key: p.key,
    variant: p.variant,
    unit: p.unit,
    form: p.points.length ? "points" : p.expression ? "expression" : "value",
    value: p.value === null ? "" : String(p.value),
    points: p.points.map(join).join("\n"),
    expression: p.expression,
    parameters: Object.entries(p.parameters).map(([n, c]) => join([n, c.value, c.unit])).join("\n"),
    variables: p.variables.map((a) => join([a.name, a.unit, a.low, a.high, a.default])).join("\n"),
    uncertainty: p.uncertainty === null ? "" : String(p.uncertainty),
    citation: p.citation,
    url: p.url,
    note: p.note,
  };
}

/** Lignes « a ; b ; c » (tabulation d'un tableur acceptée). */
const cells = (text: string) =>
  text.split("\n").filter((l) => l.trim()).map((l) => l.split(/[;\t]/).map((c) => c.trim()));
/** Nombre, ou le texte tel quel : le serveur dit alors quel champ est faux. */
const number = (s: string | undefined) => {
  const x = parse(s ?? "");
  return Number.isFinite(x) ? x : (s ?? "");
};
const optional = (s: string | undefined) => (s?.trim() ? number(s) : null);

function toProperty(r: Row) {
  const points = r.form === "points" ? cells(r.points).map((c) => c.map(number)) : [];
  const temperatures = points.map((p) => p[0]);
  return {
    key: r.key,
    variant: r.variant.trim(),
    unit: r.unit.trim(),
    value: r.form === "value" ? number(r.value) : null,
    expression: r.form === "expression" ? r.expression.trim() : "",
    points,
    parameters: Object.fromEntries(
      (r.form === "expression" ? cells(r.parameters) : []).map(([n, v, u]) => [n, { value: number(v), unit: u ?? "" }]),
    ),
    variables:
      r.form === "points"
        ? [{ name: "T", unit: "K", low: temperatures[0], high: temperatures.at(-1) }]
        : cells(r.variables).map(([name, unit, low, high, usual]) => ({
            name, unit: unit ?? "", low: optional(low), high: optional(high), default: optional(usual),
          })),
    uncertainty: optional(r.uncertainty),
    citation: r.citation,
    url: r.url.trim(),
    note: r.note,
  };
}

export function MaterialForm({ sheet, onSave }: { sheet?: MaterialSheet; onSave: (sheet: unknown) => Promise<void> }) {
  const { t } = useT();
  const [head, setHead] = useState({
    name: sheet?.name ?? "",
    category: sheet?.category ?? ("other" as MaterialCategory),
    composition: sheet?.composition ?? "",
    description: sheet?.description ?? "",
  });
  const [rows, setRows] = useState<Row[]>(sheet?.properties.map(toRow) ?? [EMPTY]);
  const { pending, error, run } = useSubmit();
  const set = (i: number, change: Partial<Row>) =>
    setRows(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <form
      className="flex flex-col gap-6"
      onSubmit={(e) => {
        e.preventDefault();
        void run(() => onSave({ ...head, properties: rows.map(toProperty) }));
      }}
    >
      <Panel title={t("Matériau")}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("Nom du matériau")}>
            {(p) => (
              <input {...p} required maxLength={120} className={inputClass} value={head.name}
                onChange={(e) => setHead({ ...head, name: e.target.value })} />
            )}
          </Field>
          <Field label={t("Catégorie")}>
            {(p) => (
              <select {...p} className={inputClass} value={head.category}
                onChange={(e) => setHead({ ...head, category: e.target.value as MaterialCategory })}>
                {(Object.keys(CATEGORIES) as MaterialCategory[]).map((c) => (
                  <option key={c} value={c}>{t(CATEGORIES[c])}</option>
                ))}
              </select>
            )}
          </Field>
          <Field label={t("Composition")}>
            {(p) => (
              <input {...p} maxLength={1000} className={inputClass} value={head.composition}
                onChange={(e) => setHead({ ...head, composition: e.target.value })} />
            )}
          </Field>
          <Field label={t("Description")}>
            {(p) => (
              <input {...p} maxLength={1000} className={inputClass} value={head.description}
                onChange={(e) => setHead({ ...head, description: e.target.value })} />
            )}
          </Field>
        </div>
      </Panel>
      {rows.map((r, i) => (
        <PropertyFields
          key={i}
          row={r}
          title={t("Propriété {n}", { n: i + 1 })}
          set={(change) => set(i, change)}
          remove={rows.length > 1 ? () => setRows(rows.filter((_, j) => j !== i)) : undefined}
        />
      ))}
      <div>
        <Button type="button" variant="secondary" onClick={() => setRows([...rows, EMPTY])}>
          {t("Ajouter une propriété")}
        </Button>
      </div>
      <ErrorAlert error={error} />
      <div>
        <Button type="submit" disabled={pending}>
          {sheet ? t("Enregistrer une nouvelle version") : t("Créer la fiche")}
        </Button>
      </div>
    </form>
  );
}

function PropertyFields({
  row,
  title,
  set,
  remove,
}: {
  row: Row;
  title: string;
  set: (change: Partial<Row>) => void;
  remove?: () => void;
}) {
  const { t } = useT();
  const text = (k: keyof Row, label: string, hint?: string, required = false, max = 500) => (
    <Field label={label} hint={hint}>
      {(p) => (
        <input {...p} required={required} maxLength={max} className={inputClass} value={row[k]}
          onChange={(e) => set({ [k]: e.target.value })} />
      )}
    </Field>
  );
  const lines = (k: keyof Row, label: string, hint: string, required = false) => (
    <Field label={label} hint={hint}>
      {(p) => (
        <textarea {...p} required={required} rows={4} className={`${inputClass} font-mono`} value={row[k]}
          onChange={(e) => set({ [k]: e.target.value })} />
      )}
    </Field>
  );
  return (
    <Panel
      title={title}
      actions={
        remove && (
          <Button type="button" variant="secondary" onClick={remove}>
            {t("Supprimer")}
          </Button>
        )
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("Grandeur")}>
          {(p) => (
            <select {...p} className={inputClass} value={row.key}
              onChange={(e) => {
                const unit = KEYS.find(([k]) => k === e.target.value)?.[2] ?? "";
                set({ key: e.target.value, unit });
              }}>
              {KEYS.map(([k, label]) => (
                <option key={k} value={k}>{t(label)}</option>
              ))}
            </select>
          )}
        </Field>
        {text("unit", t("Unité"), undefined, true, 64)}
        <Field label={t("Forme")}>
          {(p) => (
            <select {...p} className={inputClass} value={row.form} onChange={(e) => set({ form: e.target.value as Form })}>
              <option value="value">{t("Valeur constante")}</option>
              <option value="points">{t("Table en température")}</option>
              <option value="expression">{t("Formule")}</option>
            </select>
          )}
        </Field>
        {row.form === "value" && text("value", t("Valeur"), undefined, true, 40)}
        {row.form === "points" &&
          lines("points", t("Table"), t("Une ligne par point : température en K ; valeur. Interpolation linéaire entre les points."), true)}
        {row.form === "expression" && (
          <>
            {text("expression", t("Formule"), t("Exemple : k0*(1+a*(T-T0)). Fonctions : exp, log, sqrt… Constante : R."), true)}
            {lines("parameters", t("Paramètres"), t("Une ligne par paramètre : nom ; valeur ; unité."))}
          </>
        )}
        {row.form !== "points" &&
          lines("variables", t("Variables et domaine de validité"), t("Une ligne par variable : nom ; unité ; minimum ; maximum ; valeur courante. La température s'appelle T, en K."))}
        {text("citation", t("Source"), t("Essai, fiche du fournisseur ou publication (obligatoire)"), true)}
        {text("url", t("Lien vers la source"), t("facultatif"))}
        {text("uncertainty", t("Incertitude [± %]"), t("facultative"), false, 40)}
        {text("variant", t("Précision"), t("Sens, nuance, état… si la grandeur a plusieurs valeurs"), false, 60)}
        {text("note", t("Note"), t("facultative"), false, 1000)}
      </div>
    </Panel>
  );
}
