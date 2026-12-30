"use client";

import Link from "next/link";
import { useState } from "react";
import { CATEGORIES } from "@/components/materials";
import { ErrorAlert, Field, Loading, inputClass } from "@/components/ui";
import { useResource } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import type { MaterialCategory, MaterialSummary } from "@/lib/types";

const plain = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export default function MaterialsPage() {
  const { data, error } = useResource<MaterialSummary[]>("/materials");
  const { t } = useT();
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const words = plain(query).split(/\s+/).filter(Boolean);
  const shown = data?.filter((m) => {
    const text = plain(`${m.name} ${m.composition} ${m.properties.join(" ")} ${m.id}`);
    return (!category || m.category === category) && words.every((w) => text.includes(w));
  });
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h1 className="text-3xl font-semibold text-balance">{t("Matériaux")}</h1>
        <Link
          href="/materiaux/nouveau"
          className="inline-flex min-h-9 items-center rounded-md bg-primary-bg px-4 py-2 text-sm font-medium text-on-primary hover:brightness-110"
        >
          {t("Nouvelle fiche")}
        </Link>
      </div>
      <p className="max-w-prose text-text-muted">
        {t("Chaque propriété cite sa source et son domaine de validité. Une valeur de fiche décrit un matériau type : votre lot peut s'en écarter.")}
      </p>
      <div className="grid gap-4 sm:grid-cols-[2fr_1fr]">
        <Field label={t("Rechercher")} hint={t("Nom, composition ou propriété")}>
          {(p) => (
            <input {...p} type="search" className={inputClass} value={query} onChange={(e) => setQuery(e.target.value)} />
          )}
        </Field>
        <Field label={t("Catégorie")}>
          {(p) => (
            <select {...p} className={inputClass} value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">{t("Toutes")}</option>
              {(Object.keys(CATEGORIES) as MaterialCategory[]).map((c) => (
                <option key={c} value={c}>
                  {t(CATEGORIES[c])}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      <ErrorAlert error={error} />
      {!data && !error && <Loading />}
      {shown && (
        <>
          <p role="status" className="text-sm text-text-muted">
            {t("Fiches affichées : {n}", { n: shown.length })}
          </p>
          {shown.length === 0 ? (
            <p>{t("Aucune fiche ne correspond. Vous pouvez créer la vôtre avec « Nouvelle fiche ».")}</p>
          ) : (
            <ul className="divide-y divide-border-subtle rounded-[10px] border border-border-subtle bg-surface">
              {shown.map((m) => (
                <li key={m.id} className="p-4">
                  <Link
                    href={`/materiaux/${m.id}`}
                    className="text-base font-semibold text-primary underline-offset-2 hover:underline"
                  >
                    {m.name}
                  </Link>
                  <p className="text-sm text-text-muted">
                    {t(CATEGORIES[m.category])}
                    {m.own && ` · ${t("Fiche de l'organisation, version {n}", { n: m.version })}`}
                    {m.composition && ` · ${m.composition}`}
                  </p>
                  <p className="mt-1 text-sm">{m.properties.join(", ")}</p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
