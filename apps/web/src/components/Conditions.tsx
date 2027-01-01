"use client";

import { initial, range } from "@/components/materials";
import { Field, inputClass } from "@/components/ui";
import { useT } from "@/lib/i18n/client";
import type { MaterialAxis } from "@/lib/types";

/** Conditions auxquelles lire une fiche : température en °C, autres dans l'unité de la fiche. */
export function Conditions({
  axes,
  draft,
  onChange,
  hints = false,
}: {
  axes: MaterialAxis[];
  draft: Record<string, string>;
  onChange: (draft: Record<string, string>) => void;
  hints?: boolean;
}) {
  const tr = useT();
  return axes.map((a) => (
    <Field
      key={a.name}
      label={a.name === "T" ? tr.t("Température [°C]") : `${a.label || a.name} [${a.unit}]`}
      hint={hints ? range(a, tr) : undefined}
    >
      {(p) => (
        <input
          {...p}
          inputMode="decimal"
          autoComplete="off"
          className={`${inputClass} tabular`}
          value={draft[a.name] ?? initial(a)}
          onChange={(e) => onChange({ ...draft, [a.name]: e.target.value })}
        />
      )}
    </Field>
  ));
}
