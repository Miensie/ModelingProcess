"use client";

// Remplit les propriétés d'un élément du modèle depuis une fiche de la base de matériaux.

import Link from "next/link";
import { useState } from "react";
import { Conditions } from "@/components/Conditions";
import { conditions, readConditions } from "@/components/materials";
import { Button, ErrorAlert, Field, Loading, inputClass, useSubmit } from "@/components/ui";
import { api, useResource } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import type { Material, MaterialProperty, MaterialSummary, MaterialValue } from "@/lib/types";

/** Propriétés qu'une étude sait recevoir d'une fiche. */
export const MATERIAL_KEYS = [
  "conductivity",
  "density",
  "heat_capacity",
  "diffusivity",
  "young",
  "poisson",
  "expansion",
];

type Fill = (values: Record<string, unknown>) => void;

/** keys : propriétés de l'élément ; laws : le moteur accepte une loi en température. */
export function MaterialPicker({ keys, laws, onFill }: { keys: string[]; laws: boolean; onFill: Fill }) {
  const { t } = useT();
  const [open, setOpen] = useState(false);
  const [id, setId] = useState("");
  const [done, setDone] = useState("");
  const { data: list, error } = useResource<MaterialSummary[]>(open ? "/materials" : null);
  const group = (own: boolean) =>
    list
      ?.filter((m) => m.own === own)
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((m) => (
        <option key={m.id} value={m.id}>
          {m.name}
        </option>
      ));
  return (
    <div className="flex flex-col gap-3 rounded-md border border-border-subtle p-3">
      <div>
        <Button type="button" variant="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
          {t("Remplir depuis la base de matériaux")}
        </Button>
      </div>
      <p role="status" className="text-sm empty:hidden">
        {done}
      </p>
      {open && (
        <>
          <ErrorAlert error={error} />
          {!list && !error && <Loading />}
          {list && (
            <Field label={t("Matériau")}>
              {(p) => (
                <select {...p} className={inputClass} value={id} onChange={(e) => setId(e.target.value)}>
                  <option value="">{t("Choisir…")}</option>
                  {list.some((m) => m.own) && <optgroup label={t("Fiches de l'organisation")}>{group(true)}</optgroup>}
                  <optgroup label={t("Catalogue public")}>{group(false)}</optgroup>
                </select>
              )}
            </Field>
          )}
          {id && (
            <Choice
              key={id}
              id={id}
              keys={keys}
              laws={laws}
              onFill={(values, name) => {
                onFill(values);
                setDone(t("Propriétés remplies depuis « {name} ».", { name }));
              }}
            />
          )}
        </>
      )}
    </div>
  );
}

function Choice({
  id,
  keys,
  laws,
  onFill,
}: {
  id: string;
  keys: string[];
  laws: boolean;
  onFill: (values: Record<string, unknown>, name: string) => void;
}) {
  const { t } = useT();
  const { data: material, error } = useResource<Material>(`/materials/${id}`);
  const [variants, setVariants] = useState<Record<string, string>>({}); // clé → indice, "" : garder
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [law, setLaw] = useState(false);
  const [problems, setProblems] = useState<MaterialValue[]>([]);
  const { pending, error: failed, run } = useSubmit();
  if (!material) return error ? <ErrorAlert error={error} /> : <Loading />;
  const offered = keys
    .map((key) => ({ key, options: material.details.filter((p) => p.key === key) }))
    .filter((x) => x.options.length > 0);
  if (offered.length === 0)
    return <p className="text-sm">{t("Cette fiche ne contient aucune des propriétés de cet élément.")}</p>;
  const chosen = offered.flatMap(({ key, options }): MaterialProperty[] => {
    const v = variants[key] ?? "0";
    return v === "" ? [] : [options[Number(v)]];
  });
  const varies = chosen.some((p) => p.form !== "value" && p.axes.some((a) => a.name === "T"));
  const axes = conditions(chosen, law);
  const at = readConditions(axes, draft);
  const missing = keys.filter((k) => !offered.some((o) => o.key === k));
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 sm:grid-cols-2">
        {offered.map(({ key, options }) => (
          <Field key={key} label={options[0].variant ? options[0].label.replace(/ \(.*\)$/, "") : options[0].label}>
            {(p) => (
              <select
                {...p}
                className={inputClass}
                value={variants[key] ?? "0"}
                onChange={(e) => setVariants({ ...variants, [key]: e.target.value })}
              >
                {options.map((o, i) => (
                  <option key={i} value={i}>
                    {o.variant ? o.label : t("Valeur de la fiche")}
                  </option>
                ))}
                <option value="">{t("Ne pas changer")}</option>
              </select>
            )}
          </Field>
        ))}
        <Conditions axes={axes} draft={draft} onChange={setDraft} hints />
      </div>
      {laws && varies && (
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={law} onChange={(e) => setLaw(e.target.checked)} />
          {t("Garder la variation avec la température (loi)")}
        </label>
      )}
      {missing.length > 0 && (
        <p className="text-sm text-text-muted">
          {t("Cette fiche ne donne pas toutes les propriétés de cet élément : les autres gardent leur valeur.")}
        </p>
      )}
      <ErrorAlert error={failed} />
      {problems.length > 0 && (
        <ErrorAlert
          error={{ message: t("Propriétés non remplies :"), problems: problems.map((p) => p.problem ?? "") }}
        />
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          disabled={pending || chosen.length === 0 || at === null}
          onClick={() =>
            void run(async () => {
              const values = await api<MaterialValue[]>(`/materials/${id}/values`, {
                method: "POST",
                body: {
                  version: material.version,
                  at,
                  law,
                  properties: chosen.map((p) => ({ key: p.key, variant: p.variant })),
                },
              });
              setProblems(values.filter((v) => v.problem));
              const good = values.filter((v) => v.value);
              if (good.length) onFill(Object.fromEntries(good.map((v) => [v.key, v.value])), material.name);
            })
          }
        >
          {t("Remplir")}
        </Button>
        <Link href={`/materiaux/${id}`} target="_blank" className="text-sm text-primary underline underline-offset-2">
          {t("Voir la fiche et ses sources")}
        </Link>
      </div>
    </div>
  );
}
