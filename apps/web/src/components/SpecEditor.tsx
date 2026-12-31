"use client";

// Éditeur d'une spécification d'étude avancée : arbre du modèle à gauche, propriétés de
// l'élément choisi à droite. Générique sur le JSON : le serveur reste l'arbitre de la validité.

import { useState } from "react";
import { MATERIAL_KEYS, MaterialPicker } from "@/components/MaterialPicker";
import { parse } from "@/components/QuantityFields";
import { Button, inputClass } from "@/components/ui";
import { type Translator, useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";

type Json = null | boolean | number | string | Json[] | { [k: string]: Json };
type Obj = { [k: string]: Json };
type Path = (string | number)[];
export type Spec = Obj;

export const LABELS: Record<string, string> = {
  model: msg("Modèle"),
  study: msg("Étude"),
  geometry: msg("Géométrie"),
  shapes: msg("Formes"),
  operations: msg("Opérations"),
  selections: msg("Sélections"),
  mesh: msg("Maillage"),
  refinements: msg("Raffinements"),
  materials: msg("Matériaux"),
  heat: msg("Chaleur"),
  mechanics: msg("Mécanique"),
  diffusion: msg("Diffusion"),
  sources: msg("Sources internes"),
  boundaries: msg("Conditions aux frontières"),
  supports: msg("Appuis"),
  tractions: msg("Tractions"),
  initial: msg("État initial"),
  probes: msg("Sondes"),
  threshold: msg("Seuil"),
  species: msg("Espèces"),
  reactions: msg("Réactions"),
  rate: msg("Vitesse"),
  parameters: msg("Paramètres"),
  layers: msg("Couches"),
  inner: msg("Frontière intérieure"),
  outer: msg("Frontière extérieure"),
  temperature: msg("Température"),
  horizon: msg("Horizon"),
  step: msg("Pas de temps"),
  conductivity: msg("Conductivité"),
  density: msg("Masse volumique"),
  heat_capacity: msg("Capacité thermique"),
  young: msg("Module d'Young"),
  poisson: msg("Coefficient de Poisson"),
  expansion: msg("Dilatation thermique"),
  diffusivity: msg("Diffusivité"),
  solubility: msg("Solubilité"),
  thickness: msg("Épaisseur"),
  value: msg("Valeur"),
  h: msg("Coefficient d'échange h"),
  kind: msg("Type"),
  element_order: msg("Ordre des éléments"),
};

export const SOURCES: Record<string, string> = {
  user: msg("Saisie par l'utilisateur"),
  material_db: msg("Base de matériaux"),
  dataset: msg("Jeu de données"),
  assumption: msg("Hypothèse"),
  illustrative: msg("Illustrative (à remplacer)"),
};

const isObj = (v: Json): v is Obj =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const isQuantity = (v: Json): v is Obj =>
  isObj(v) && "value" in v && "unit" in v && "source" in v;
const isNumbers = (v: Json): v is number[] =>
  Array.isArray(v) && v.length > 0 && v.every((x) => typeof x === "number");

function getIn(v: Json, path: Path): Json {
  return path.reduce<Json>(
    (node, k) => (node as Record<string | number, Json>)[k],
    v,
  );
}

export function setIn(v: Json, path: Path, value: Json): Json {
  if (path.length === 0) return value;
  const [k, ...rest] = path;
  if (Array.isArray(v)) {
    const copy = [...v];
    copy[k as number] = setIn(copy[k as number], rest, value);
    return copy;
  }
  const o = v as Obj;
  return { ...o, [k]: setIn(o[k as string], rest, value) };
}

/** Nom affiché d'un nœud : libellé connu, sinon nom ou identifiant de l'élément de liste. */
function label(key: string | number, node: Json, t: Translator["t"]): string {
  if (typeof key === "number") {
    if (isObj(node)) {
      const name = node.name ?? node.id ?? node.boundary ?? node.domains ?? node.equation;
      const kind = typeof node.kind === "string" ? ` (${node.kind})` : "";
      if (typeof name === "string") return `${name}${kind}`;
    }
    return t("n° {n}", { n: key + 1 });
  }
  return LABELS[key] ? t(LABELS[key]) : key;
}

/** Enfants affichés dans l'arbre : objets et listes d'objets, pas les grandeurs ni scalaires. */
function branches(node: Json): [string | number, Json][] {
  const entries: [string | number, Json][] = Array.isArray(node)
    ? node.map((v, i) => [i, v])
    : isObj(node)
      ? (Object.entries(node) as [string, Json][])
      : [];
  return entries.filter(
    ([k, v]) =>
      k !== "valid" && // domaine de validité d'une loi de fiche : recopié tel quel, pas saisi
      ((isObj(v) && !isQuantity(v)) ||
        (Array.isArray(v) && !isNumbers(v) && v.length > 0)),
  );
}

export function SpecEditor({
  spec,
  onChange,
}: {
  spec: Obj;
  onChange: (spec: Obj) => void;
}) {
  const [selected, setSelected] = useState<Path>([]);
  const [filled, setFilled] = useState(0);
  const { t } = useT();
  // Une suppression peut rendre le chemin choisi invalide : on remonte alors à la racine.
  const node = (() => {
    try {
      return getIn(spec, selected) ?? spec;
    } catch {
      return spec;
    }
  })();
  const update = (path: Path, value: Json) => onChange(setIn(spec, path, value) as Obj);
  return (
    <div className="grid gap-4 md:grid-cols-[minmax(14rem,1fr)_2fr]">
      <nav aria-label={t("Arbre du modèle")} className="overflow-auto rounded-md border border-border-subtle p-2 text-sm">
        <Tree node={spec} path={[]} name={t("Étude")} selected={selected} onSelect={setSelected} />
      </nav>
      <section aria-label={t("Propriétés")} className="flex flex-col gap-3">
        <h3 className="font-semibold">
          {selected.length === 0 ? t("Étude") : label(selected[selected.length - 1], node, t)}
        </h3>
        {isObj(node) && MATERIAL_KEYS.some((k) => k in node) && (
          <MaterialPicker
            key={selected.join("/")}
            keys={MATERIAL_KEYS.filter((k) => k in node)}
            laws
            onFill={(values) => {
              update(selected, { ...node, ...(values as Obj) });
              setFilled(filled + 1);
            }}
          />
        )}
        <Extras spec={spec} node={node} path={selected} update={update} onSelect={setSelected} />
        {/* key : les saisies repartent des valeurs de l'élément choisi, ou de la fiche. */}
        <Properties key={`${selected.join("/")}#${filled}`} node={node} path={selected} update={update} onSelect={setSelected} />
      </section>
    </div>
  );
}

function Tree({
  node,
  path,
  name,
  selected,
  onSelect,
}: {
  node: Json;
  path: Path;
  name: string;
  selected: Path;
  onSelect: (p: Path) => void;
}) {
  const { t } = useT();
  const children = branches(node);
  const current = selected.join("/") === path.join("/");
  return (
    <div>
      <button
        type="button"
        onClick={() => onSelect(path)}
        aria-current={current ? "true" : undefined}
        className={`min-h-6 w-full rounded px-1 py-0.5 text-left hover:bg-surface ${current ? "bg-primary/10 font-semibold text-primary" : ""}`}
      >
        {name}
        {Array.isArray(node) && <span className="text-text-muted"> ({node.length})</span>}
      </button>
      {children.length > 0 && (
        <ul className="ml-3 border-l border-border-subtle pl-2">
          {children.map(([k, v]) => (
            <li key={k}>
              <Tree
                node={v}
                path={[...path, k]}
                name={label(k, v, t)}
                selected={selected}
                onSelect={onSelect}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Physiques 2D/3D : première source d'une physique, loi à la place d'une constante, paramètres. */
function Extras({ spec, node, path, update, onSelect }: {
  spec: Obj; node: Json; path: Path; update: (path: Path, value: Json) => void; onSelect: (p: Path) => void;
}) {
  const { t } = useT();
  const [name, setName] = useState("");
  const last = path[path.length - 1];
  if (!isObj(node)) return null;
  if (last === "parameters" && "expression" in (getIn(spec, path.slice(0, -1)) as Obj)) {
    const valid = /^[A-Za-z]\w*$/.test(name) && !(name in node);
    return (
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!valid) return;
          update(path, { ...node, [name]: { value: 1, unit: "dimensionless", source: "user", reference: "" } });
          setName("");
        }}
      >
        <label className="flex flex-col text-xs">
          {t("Nom du paramètre")}
          <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <Button type="submit" variant="secondary" disabled={!valid}>{t("Ajouter un paramètre")}</Button>
        {Object.keys(node).map((k) => (
          <Button key={k} type="button" variant="secondary"
            onClick={() => update(path, Object.fromEntries(Object.entries(node).filter(([n]) => n !== k)))}>
            {t("Supprimer {name}", { name: k })}
          </Button>
        ))}
      </form>
    );
  }
  if (spec.kind !== "fem" || path.length === 0) return null;
  if ((path.length === 1 && last === "heat") || (path.length === 1 && last === "diffusion")) {
    if (Array.isArray(node.sources) && node.sources.length > 0) return null;
    const selections = ((spec.geometry as Obj).selections ?? []) as Obj[];
    const domains = selections.find((s) => s.kind === "domains")?.name ?? "";
    const unit = last === "heat" ? "W/m**3" : `(${node.unit})/s`;
    return (
      <div>
        <Button type="button" variant="secondary" onClick={() => {
          update([...path, "sources"], [{ domains, value: { value: 0, unit, source: "user", reference: "" } }]);
          onSelect([...path, "sources", 0]);
        }}>
          {t("Ajouter une source interne")}
        </Button>
      </div>
    );
  }
  if ("expression" in node && last !== undefined)
    return (
      <div className="flex flex-col gap-1">
        <p className="text-sm text-text-muted">
          {path[0] === "materials"
            ? t("Variables : T en K ; C aussi pour la diffusivité. Les paramètres se règlent dans l'arbre.")
            : t("Variables : T en K, t en s, x, y et z en m ; C aussi pour la diffusion. Les paramètres se règlent dans l'arbre.")}
        </p>
        <div>
          <Button type="button" variant="secondary" onClick={() => {
            const first = Object.values(node.parameters as Obj).find((p) => isObj(p) && p.unit === node.unit);
            update(path, first ?? { value: 0, unit: node.unit, source: "user", reference: "" });
            onSelect(path.slice(0, -1));
          }}>
            {t("Remplacer par une constante")}
          </Button>
        </div>
      </div>
    );
  const keys = path[0] === "materials"
    ? ["conductivity", "density", "heat_capacity", "diffusivity"]
    : path[path.length - 2] === "sources" ? ["value"] : [];
  return (
    <div className="flex flex-wrap gap-2">
      {keys.filter((k) => isQuantity(node[k])).map((k) => (
        <Button key={k} type="button" variant="secondary" onClick={() => {
          const q = node[k] as Obj;
          const sheet = q.source === "material_db"; // la loi écrite ici n'est pas celle de la fiche
          update([...path, k], {
            expression: "a", unit: q.unit, parameters: { a: q },
            source: sheet ? "user" : q.source, reference: sheet ? "" : (q.reference ?? ""),
          });
          onSelect([...path, k]);
        }}>
          {t("Remplacer « {name} » par une loi", { name: t(LABELS[k]) })}
        </Button>
      ))}
    </div>
  );
}

function Properties({
  node,
  path,
  update,
  onSelect,
}: {
  node: Json;
  path: Path;
  update: (path: Path, value: Json) => void;
  onSelect: (p: Path) => void;
}) {
  const { t } = useT();
  if (Array.isArray(node)) {
    return (
      <div className="flex flex-col gap-2">
        <ul className="divide-y divide-border-subtle">
          {node.map((item, i) => (
            <li key={i} className="flex items-center justify-between gap-2 py-1">
              <button type="button" className="text-left text-primary underline-offset-2 hover:underline"
                onClick={() => onSelect([...path, i])}>
                {label(i, item, t)}
              </button>
              <Button type="button" variant="secondary" onClick={() => update(path, node.filter((_, j) => j !== i))}>
                {t("Supprimer")}
              </Button>
            </li>
          ))}
        </ul>
        {node.length > 0 && (
          <div>
            <Button type="button" variant="secondary" onClick={() => update(path, [...node, duplicate(node[node.length - 1])])}>
              {t("Ajouter (copie du dernier élément)")}
            </Button>
          </div>
        )}
      </div>
    );
  }
  if (!isObj(node)) return <p className="text-text-muted">{t("Rien à modifier ici.")}</p>;
  if (isQuantity(node)) return <QuantityEditor q={node} path={path} update={update} />;
  const fields = (Object.entries(node) as [string, Json][]).filter(
    ([k, v]) => k !== "valid" && (!branches({ x: v }).length || isQuantity(v)),
  );
  if (fields.length === 0)
    return <p className="text-text-muted">{t("Choisissez un élément dans l'arbre.")}</p>;
  return (
    <div className="flex flex-col gap-4">
      {fields.map(([k, v]) => (
        <fieldset key={k} className="flex flex-col gap-1">
          <legend className="text-sm font-medium">{label(k, v, t)}</legend>
          {isQuantity(v) ? (
            <QuantityEditor q={v} path={[...path, k]} update={update} />
          ) : (
            <Scalar value={v} name={label(k, v, t)} onChange={(x) => update([...path, k], x)} />
          )}
        </fieldset>
      ))}
    </div>
  );
}

/** Copie d'un élément de liste ; identifiants et noms suffixés pour rester uniques. */
function duplicate(item: Json): Json {
  if (!isObj(item)) return item;
  const copy: Obj = structuredClone(item);
  for (const key of ["id", "name"])
    if (typeof copy[key] === "string") copy[key] = `${copy[key]}_2`;
  return copy;
}

function QuantityEditor({ q, path, update }: { q: Obj; path: Path; update: (p: Path, v: Json) => void }) {
  // Une valeur de fiche modifiée à la main n'est plus celle de la fiche : elle devient une saisie.
  const set = (k: string, v: Json) =>
    update(path, {
      ...q,
      ...(q.source === "material_db" && k !== "reference" && k !== "source" && { source: "user", reference: "" }),
      [k]: v,
    });
  const { t } = useT();
  return (
    <div className="grid gap-2 sm:grid-cols-[1fr_8rem]">
      <NumberInput label={t("Valeur")} value={q.value as number} onChange={(v) => set("value", v)} />
      <label className="flex flex-col text-xs">
        {t("Unité")}
        <input className={inputClass} value={String(q.unit)} onChange={(e) => set("unit", e.target.value)} />
      </label>
      <label className="flex flex-col text-xs">
        {t("Source")}
        <select className={inputClass} value={String(q.source)} onChange={(e) => set("source", e.target.value)}>
          {Object.entries(SOURCES).map(([k, l]) => (
            <option key={k} value={k}>{t(l)}</option>
          ))}
        </select>
      </label>
      <label className="flex flex-col text-xs">
        {t("Référence")}
        <input className={inputClass} value={String(q.reference ?? "")} maxLength={500}
          placeholder={q.source === "user" || q.source === "illustrative" ? t("facultative") : t("obligatoire")}
          onChange={(e) => set("reference", e.target.value)} />
      </label>
    </div>
  );
}

function Scalar({ value, name, onChange }: { value: Json; name: string; onChange: (v: Json) => void }) {
  const { t } = useT();
  if (value === null) return <p className="text-sm text-text-muted">{t("Non défini")}</p>;
  if (typeof value === "number")
    return <NumberInput label={name} hideLabel value={value} onChange={onChange} />;
  if (typeof value === "boolean")
    return <input type="checkbox" aria-label={name} checked={value} onChange={(e) => onChange(e.target.checked)} />;
  if (isNumbers(value))
    return <NumbersInput label={name} value={value} onChange={onChange} />;
  if (typeof value === "string")
    return <input aria-label={name} className={inputClass} value={value} onChange={(e) => onChange(e.target.value)} />;
  return <p className="text-sm text-text-muted">{t("Liste vide")}</p>;
}

/** Saisie numérique tolérante (virgule décimale) : la spec n'est mise à jour qu'avec un nombre. */
function NumberInput({ label, value, onChange, hideLabel = false }: {
  label: string; value: number; onChange: (v: number) => void; hideLabel?: boolean;
}) {
  const [text, setText] = useState(String(value));
  const invalid = !Number.isFinite(parse(text));
  return (
    <label className="flex flex-col text-xs">
      <span className={hideLabel ? "sr-only" : undefined}>{label}</span>
      <input
        inputMode="decimal"
        className={inputClass}
        value={text}
        aria-invalid={invalid || undefined}
        onChange={(e) => {
          setText(e.target.value);
          const v = parse(e.target.value);
          if (Number.isFinite(v)) onChange(v);
        }}
      />
    </label>
  );
}

function NumbersInput({ label, value, onChange }: { label: string; value: number[]; onChange: (v: number[]) => void }) {
  const { t } = useT();
  const [text, setText] = useState(value.join(" ; "));
  const parts = text.split(";").map(parse);
  const invalid = parts.length !== value.length || parts.some((x) => !Number.isFinite(x));
  return (
    <label className="flex flex-col text-xs">
      <span className="sr-only">{label}</span>
      <input
        className={inputClass}
        value={text}
        aria-invalid={invalid || undefined}
        aria-describedby={undefined}
        onChange={(e) => {
          setText(e.target.value);
          const next = e.target.value.split(";").map(parse);
          if (next.length === value.length && next.every(Number.isFinite)) onChange(next);
        }}
      />
      <span className="text-text-muted">{t("{n} nombres séparés par « ; »", { n: value.length })}</span>
    </label>
  );
}
