// Aides partagées par la page Matériaux et le choix d'un matériau dans une étude.

import { parse } from "@/components/QuantityFields";
import type { Translator } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import type { MaterialAxis, MaterialCategory, MaterialProperty } from "@/lib/types";

export const CATEGORIES: Record<MaterialCategory, string> = {
  metal: msg("Métal"),
  ceramic: msg("Céramique"),
  polymer: msg("Polymère"),
  composite: msg("Composite"),
  liquid: msg("Liquide"),
  gas: msg("Gaz"),
  other: msg("Autre"),
};

const KELVIN = 273.15;

/** Domaine d'une variable ; la température est rappelée en °C. */
export function range(a: MaterialAxis, { t, fmt }: Translator): string {
  const show = (x: number | null) => (x === null ? "…" : fmt(x));
  if (a.name !== "T") return `${a.label || a.name} : ${show(a.low)} – ${show(a.high)} ${a.unit}`;
  const celsius = (x: number | null) => (x === null ? "…" : fmt(Number((x - KELVIN).toFixed(2))));
  return `${t("Température")} : ${show(a.low)} – ${show(a.high)} K (${celsius(a.low)} – ${celsius(a.high)} °C)`;
}

/** Variables à demander pour ces propriétés, une fois chacune ; T n'est pas demandée pour une loi. */
export function conditions(properties: MaterialProperty[], law: boolean): MaterialAxis[] {
  const found = new Map<string, MaterialAxis>();
  for (const p of properties)
    if (p.form !== "value")
      for (const a of p.axes) if (!(law && a.name === "T") && !found.has(a.name)) found.set(a.name, a);
  return [...found.values()];
}

/** Saisies → conditions de l'API : T saisie en °C, envoyée en K. Null si une saisie manque. */
export function readConditions(axes: MaterialAxis[], draft: Record<string, string>): Record<string, number> | null {
  const at: Record<string, number> = {};
  for (const a of axes) {
    const x = parse(draft[a.name] ?? initial(a));
    if (!Number.isFinite(x)) return null;
    at[a.name] = a.name === "T" ? Number((x + KELVIN).toFixed(6)) : x;
  }
  return at;
}

export const initial = (a: MaterialAxis) =>
  a.name === "T" ? "20" : a.default === null ? "" : String(a.default);
