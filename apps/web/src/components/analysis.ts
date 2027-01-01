// Libellés communs au formulaire et aux résultats des analyses.
import { LABELS } from "@/components/SpecEditor";
import type { Translator } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import type { AnalysisKind, ModelCard, Stat } from "@/lib/types";

export const KINDS: Record<AnalysisKind, { title: string; description: string }> = {
  design: {
    title: msg("Balayage et plan d'expériences"),
    description: msg("Fait varier une ou plusieurs grandeurs entre deux bornes et ajuste une surface de réponse."),
  },
  sensitivity: {
    title: msg("Sensibilité"),
    description: msg("Classe les grandeurs selon leur effet sur le résultat."),
  },
  optimization: {
    title: msg("Optimisation"),
    description: msg("Cherche les valeurs qui minimisent ou maximisent un résultat sous contraintes."),
  },
  uncertainty: {
    title: msg("Incertitudes"),
    description: msg("Propage l'incertitude des données par tirages et donne la probabilité de respecter une limite."),
  },
  convergence: {
    title: msg("Convergence numérique"),
    description: msg("Refait le calcul sur trois niveaux de raffinement et estime l'erreur numérique."),
  },
  calibration: {
    title: msg("Calage sur des mesures"),
    description: msg("Ajuste des grandeurs pour que le modèle suive vos mesures."),
  },
};

export const STATS: Record<Exclude<Stat, "value">, string> = {
  final: msg("valeur finale"),
  min: msg("minimum"),
  max: msg("maximum"),
  mean: msg("moyenne"),
};

const RESPONSES: Record<string, string> = {
  T_min: msg("Température minimale"),
  T_max: msg("Température maximale"),
  C_min: msg("Concentration minimale"),
  C_max: msg("Concentration maximale"),
  C_mean: msg("Concentration moyenne"),
  t_threshold: msg("Temps de franchissement du seuil"),
  displacement_max: msg("Déplacement maximal"),
  von_mises_max: msg("Contrainte de von Mises maximale"),
};

const SUPERSCRIPT = "⁰¹²³⁴⁵⁶⁷⁸⁹";

/** Unité pint lisible : « mol/m**3 » devient « mol/m³ », « degC » devient « °C ». */
export const prettyUnit = (unit: string) =>
  unit
    .replace(/\*\*(\d)/g, (_, d: string) => SUPERSCRIPT[Number(d)])
    .replace(/\*/g, "·")
    .replace(/degC/g, "°C");

/** « model.reactions.0.rate.parameters.k » devient « Réactions › 1 › Vitesse › Paramètres › k ». */
export function pathLabel(path: string, model: ModelCard | null, t: Translator["t"]): string {
  const keys = path.split(".");
  if (model) {
    const name = keys[keys.length - 1];
    const v = [...model.parameters, ...model.states].find((x) => x.name === name);
    if (v) return `${v.description} (${name})`;
  }
  return keys
    .filter((k, i) => i > 0 || k !== "model")
    .map((k) => (/^\d+$/.test(k) ? String(Number(k) + 1) : LABELS[k] ? t(LABELS[k]) : k))
    .join(" › ");
}

export function responseLabel(
  r: { name: string; stat?: Stat },
  model: ModelCard | null,
  t: Translator["t"],
): string {
  const v = model && [...model.outputs, ...model.states].find((x) => x.name === r.name);
  const name = v ? v.description : RESPONSES[r.name] ? t(RESPONSES[r.name]) : r.name;
  return r.stat && r.stat !== "value" ? `${name}, ${t(STATS[r.stat])}` : name;
}
