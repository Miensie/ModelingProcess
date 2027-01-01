"use client";

// Champ éléments finis (2D : triangles, 3D : faces extérieures des tétraèdres), coloré par une
// grandeur aux nœuds ou par élément, avec déformée amplifiée pour le déplacement.

import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useId, useMemo, useState } from "react";
import * as THREE from "three";
import { colorAt, Controls } from "@/components/Exchanger3D";
import { prettyUnit } from "@/components/analysis";
import { useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import { VIRIDIS_CSS } from "@/lib/viridis";

export type Field = {
  points: number[][];
  cells: number[][];
  point_data: Record<string, number[] | number[][]>;
  cell_data: Record<string, number[]>;
  units: Record<string, string>;
  frames?: { name: string; time_s: number[]; values: number[][] }; // champ transitoire
};

// Affichage dans les unités du métier ; le résultat stocké reste en SI.
const DISPLAY: Record<string, { label: string; unit: string; conv: (v: number) => number }> = {
  T: { label: msg("Température"), unit: "°C", conv: (v) => v - 273.15 },
  C: { label: msg("Concentration"), unit: "", conv: (v) => v }, // unité de l'étude
  u: { label: msg("Déplacement (norme)"), unit: "mm", conv: (v) => v * 1e3 },
  von_mises: { label: msg("Contrainte de von Mises"), unit: "MPa", conv: (v) => v / 1e6 },
};

const norm = (v: number[]) => Math.hypot(...v);

/** Faces vues : triangles en 2D ; en 3D, faces des tétraèdres qui n'appartiennent qu'à un seul. */
function visibleFaces(cells: number[][], dim: number): { face: number[]; cell: number }[] {
  if (dim === 2) return cells.map((c, i) => ({ face: c, cell: i }));
  const seen = new Map<string, { face: number[]; cell: number } | null>();
  cells.forEach(([a, b, c, d], i) => {
    for (const face of [[a, b, c], [a, b, d], [a, c, d], [b, c, d]]) {
      const key = [...face].sort((x, y) => x - y).join(",");
      seen.set(key, seen.has(key) ? null : { face, cell: i });
    }
  });
  return [...seen.values()].filter((f) => f !== null);
}

function Surface({
  field,
  name,
  deformation,
  scale,
}: {
  field: Field;
  name: string;
  deformation: number;
  scale: { lo: number; hi: number };
}) {
  const dim = field.points[0].length;
  const faces = useMemo(() => visibleFaces(field.cells, dim), [field.cells, dim]);
  const geometry = useMemo(() => {
    const u = field.point_data.u as number[][] | undefined;
    const pts = field.points.map((p, i) => {
      const q = [p[0], p[1], dim === 3 ? p[2] : 0];
      if (u && deformation) for (let k = 0; k < dim; k++) q[k] += deformation * u[i][k];
      return q;
    });
    // Centré et ramené à une taille unité pour la caméra.
    const lo = [0, 1, 2].map((k) => Math.min(...pts.map((p) => p[k])));
    const hi = [0, 1, 2].map((k) => Math.max(...pts.map((p) => p[k])));
    const size = Math.max(...hi.map((h, k) => h - lo[k])) || 1;
    const centre = lo.map((l, k) => (l + hi[k]) / 2);
    const perPoint = field.point_data[name];
    const value = (node: number, cell: number) => {
      if (perPoint) {
        const v = perPoint[node];
        return DISPLAY[name]?.conv(Array.isArray(v) ? norm(v) : v) ?? (v as number);
      }
      return DISPLAY[name]?.conv(field.cell_data[name][cell]) ?? field.cell_data[name][cell];
    };
    const positions = new Float32Array(faces.length * 9);
    const colors = new Float32Array(faces.length * 9);
    faces.forEach(({ face, cell }, f) =>
      face.forEach((node, j) => {
        for (let k = 0; k < 3; k++)
          positions[f * 9 + j * 3 + k] = (pts[node][k] - centre[k]) / size;
        const v = value(node, cell);
        const c = colorAt(scale.hi === scale.lo ? 0.5 : (v - scale.lo) / (scale.hi - scale.lo));
        colors.set([c.r, c.g, c.b], f * 9 + j * 3);
      }),
    );
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    return g;
  }, [field, faces, name, deformation, scale, dim]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  // En 2D, la pièce remplit le cadre, quelle que soit sa forme.
  const { viewport } = useThree();
  const fit = useMemo(() => {
    if (dim === 3) return 1;
    geometry.computeBoundingBox();
    const size = geometry.boundingBox!.getSize(new THREE.Vector3());
    return 0.9 * Math.min(viewport.width / (size.x || 1), viewport.height / (size.y || 1));
  }, [geometry, dim, viewport.width, viewport.height]);
  return (
    <mesh geometry={geometry} scale={fit}>
      {/* Non éclairé : la couleur affichée est exactement celle de la légende. */}
      <meshBasicMaterial vertexColors side={THREE.DoubleSide} />
    </mesh>
  );
}

export default function FieldView({ field: stored, at }: { field: Field; at?: number }) {
  const id = useId();
  const { t, fmt } = useT();
  const { frames } = stored;
  const last = (frames?.time_s.length ?? 1) - 1;
  const [step, setStep] = useState(last);
  // Dernier instant : la carte finale, enregistrée avec toute sa précision.
  const field = useMemo(
    () =>
      frames && step < last
        ? { ...stored, point_data: { ...stored.point_data, [frames.name]: frames.values[step] } }
        : stored,
    [stored, frames, step, last],
  );
  const dim = field.points[0].length;
  const names = [...Object.keys(field.point_data), ...Object.keys(field.cell_data)];
  const [name, setName] = useState(names[0]);
  const [deformed, setDeformed] = useState(false);
  const known = DISPLAY[name] ?? { label: name, unit: "" };
  const d = { label: known.label, unit: known.unit || prettyUnit(field.units[name] ?? "") };
  const moving = frames !== undefined && frames.name === name;
  const values = useMemo(() => {
    const conv = DISPLAY[name]?.conv ?? ((v: number) => v);
    const raw = field.point_data[name] ?? field.cell_data[name];
    return raw.map((v) => conv(Array.isArray(v) ? norm(v) : v));
  }, [field, name]);
  // Même échelle à tous les instants : une couleur garde la même valeur quand le temps change.
  const scale = useMemo(() => {
    const conv = DISPLAY[name]?.conv ?? ((v: number) => v);
    let [lo, hi] = [Infinity, -Infinity];
    const widen = (v: number) => {
      lo = Math.min(lo, v);
      hi = Math.max(hi, v);
    };
    if (moving) {
      for (const row of frames.values) for (const v of row) widen(conv(v));
    } else for (const v of values) widen(v);
    return { lo, hi };
  }, [frames, moving, name, values]);
  const time = moving ? frames.time_s[step] : at;
  // Déformée lisible : le plus grand déplacement vaut 10 % de la taille de la pièce.
  const u = field.point_data.u as number[][] | undefined;
  const size = Math.max(
    ...[0, 1, 2].slice(0, dim).map((k) => {
      const xs = field.points.map((p) => p[k]);
      return Math.max(...xs) - Math.min(...xs);
    }),
  );
  const uMax = u ? Math.max(...u.map(norm)) : 0;
  const factor = deformed && uMax > 0 ? (0.1 * size) / uMax : 0;
  const vars = {
    label: t(d.label),
    n: field.cells.length,
    lo: fmt(scale.lo),
    hi: fmt(scale.hi),
    unit: d.unit,
  };
  const summary =
    dim === 2
      ? t("Champ « {label} » sur {n} éléments triangulaires, de {lo} à {hi} {unit}.", vars)
      : t("Champ « {label} » sur {n} éléments tétraédriques, de {lo} à {hi} {unit}.", vars);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-4">
        <div className="flex flex-col text-sm">
          <label htmlFor={`${id}-f`}>{t("Grandeur affichée")}</label>
          <select
            id={`${id}-f`}
            className="min-h-9 rounded-md border border-border-input bg-surface px-3 py-2 text-sm"
            value={name}
            onChange={(e) => setName(e.target.value)}
          >
            {names.map((n) => (
              <option key={n} value={n}>
                {DISPLAY[n] ? t(DISPLAY[n].label) : n}
              </option>
            ))}
          </select>
        </div>
        {moving && (
          <div className="flex min-w-56 flex-col text-sm">
            <label htmlFor={`${id}-t`}>{t("Instant : t = {t} s", { t: fmt(frames.time_s[step]) })}</label>
            <input
              id={`${id}-t`}
              type="range"
              className="min-h-9"
              min={0}
              max={last}
              value={step}
              aria-valuetext={`${fmt(frames.time_s[step])} s`}
              onChange={(e) => setStep(Number(e.target.value))}
            />
          </div>
        )}
        {u && (
          <label className="flex min-h-9 items-center gap-2 text-sm">
            <input type="checkbox" checked={deformed} onChange={(e) => setDeformed(e.target.checked)} />
            {t("Déformée amplifiée")}
            {factor > 0 && <span className="text-text-muted">(× {fmt(factor)})</span>}
          </label>
        )}
      </div>
      <div
        role="img"
        aria-label={summary}
        className="h-64 w-full sm:h-96 overflow-hidden rounded-md border border-border-subtle bg-bg"
      >
        <Canvas
          flat // sans correction de tons, sinon les couleurs s'écartent de la légende
          frameloop="demand"
          camera={{ position: dim === 2 ? [0, 0, 1.6] : [0.6, -0.8, 0.6], fov: 40, up: [0, 0, 1] }}
          fallback={
            <p className="p-4">
              {t("La vue du champ n'est pas disponible dans ce navigateur (WebGL désactivé).")}{" "}
              {summary}
            </p>
          }
        >
          <Controls rotate={dim === 3} />
          <Surface field={field} name={name} deformation={factor} scale={scale} />
        </Canvas>
      </div>
      <div>
        <p className="mb-1 text-sm">
          {t(d.label)} ({d.unit})
          {time !== undefined &&
            (step === last || !moving
              ? t(" à la fin du calcul, t = {t} s", { t: fmt(time) })
              : t(" à t = {t} s, même échelle à tous les instants", { t: fmt(time) }))}
          {dim === 3 && t(" · faites glisser la vue pour la tourner")}
        </p>
        <div
          aria-hidden="true"
          className="h-3 w-full max-w-md rounded-sm"
          style={{ background: VIRIDIS_CSS }}
        />
        <p className="tabular flex max-w-md justify-between text-sm">
          <span>
            {t("{v} {unit} (violet)", { v: fmt(scale.lo), unit: d.unit })}
          </span>
          <span>
            {t("{v} {unit} (jaune)", { v: fmt(scale.hi), unit: d.unit })}
          </span>
        </p>
      </div>
    </div>
  );
}
