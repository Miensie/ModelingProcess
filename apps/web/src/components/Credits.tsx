"use client";

import { useResource } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import type { Credits, RunDetail } from "@/lib/types";

/** Montant à deux chiffres significatifs : la suite n'aide pas à décider. */
export const rounded = (x: number) => Number(x.toPrecision(2));

/** Solde de l'organisation et réservation du prochain calcul, à côté du bouton de lancement. */
export function CreditsNote({ queue }: { queue: "fast" | "heavy" }) {
  const { t, fmt } = useT();
  const { data } = useResource<Credits>("/credits");
  if (!data) return null;
  const short = data.balance < data.reserve[queue];
  return (
    <p className={`text-sm ${short ? "text-warning" : "text-text-muted"}`}>
      {short && <span aria-hidden="true">⚠ </span>}
      {t(
        "Solde : {balance} crédits. Ce calcul en réserve {max} au plus ; seul le temps utilisé est décompté (1 crédit = 1 heure de processeur).",
        { balance: fmt(Math.floor(data.balance * 1000) / 1000), max: fmt(rounded(data.reserve[queue])) },
      )}
    </p>
  );
}

export function RunCost({ run }: { run: RunDetail }) {
  const { t, fmt } = useT();
  const active = run.status === "queued" || run.status === "running";
  return (
    <span className="tabular text-text-muted">
      {active
        ? t("{x} crédit réservé", { x: fmt(rounded(run.credits)) })
        : t("{x} crédit utilisé", { x: fmt(rounded(run.credits)) })}
    </span>
  );
}
