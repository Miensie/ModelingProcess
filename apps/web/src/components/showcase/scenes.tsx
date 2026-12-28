"use client";

// Scènes Three.js de la page d'accueil. Elles ne montrent que des champs calculés : la solution
// exacte du granulé (lib/pellet.ts) et deux études d'engine-fem (scripts/build-showcase.py).

import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { colorAt } from "@/components/Exchanger3D";
import { pelletTemperature, T_START, T_WATER } from "@/lib/pellet";

export type Mould = {
  points: number[][];
  cells: number[][];
  times: number[];
  frames: number[][];
  centre: { t: number[]; T: number[] };
  outputs: { t_threshold: number };
};

export type Bracket = {
  points: number[][];
  faces: number[][];
  u: number[][];
  von_mises: number[];
  outputs: { von_mises_max: number; displacement_max: number };
};

const fraction = (T: number) => (T - T_WATER) / (T_START - T_WATER);

const TEXELS = 256;
const ISOTHERM_STEP = 30; // °C entre deux lignes
const LINE = 2; // épaisseur d'une ligne, en texels

/** Coupe du granulé : couleur selon le rayon, avec les isothermes tracées. */
function PelletMesh({ t, yaw }: { t: number; yaw: number }) {
  const { invalidate } = useThree();
  const shell = useRef<THREE.MeshStandardMaterial>(null);
  const faces = useRef<(THREE.MeshBasicMaterial | null)[]>([]);
  const texture = useMemo(() => {
    const map = new THREE.DataTexture(new Uint8Array(TEXELS * 4), TEXELS, 1);
    map.colorSpace = THREE.SRGBColorSpace;
    map.magFilter = map.minFilter = THREE.LinearFilter;
    return map;
  }, []);
  useEffect(() => () => texture.dispose(), [texture]);
  const disc = useMemo(() => {
    const g = new THREE.CircleGeometry(1.5, 96, -Math.PI / 2, Math.PI);
    const { count } = g.attributes.position;
    // Abscisse de texture = rayon réduit : 0 au centre (premier sommet), 1 au bord.
    const uv = new Float32Array(count * 2).fill(1);
    uv[0] = 0;
    g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
    return g;
  }, []);
  useEffect(() => () => disc.dispose(), [disc]);
  useEffect(() => {
    const map = faces.current[0]?.map as THREE.DataTexture | null | undefined;
    if (!map?.image.data) return;
    const data = map.image.data;
    for (let i = 0; i < TEXELS; i++) {
      const T = pelletTemperature(i / (TEXELS - 1), t);
      const line =
        i >= LINE &&
        Math.floor(T / ISOTHERM_STEP) !==
          Math.floor(pelletTemperature((i - LINE) / (TEXELS - 1), t) / ISOTHERM_STEP);
      const c = colorAt(fraction(T)).convertLinearToSRGB().multiplyScalar(line ? 0.45 : 1);
      data.set([c.r * 255, c.g * 255, c.b * 255, 255], i * 4);
    }
    map.needsUpdate = true;
    shell.current?.color.copy(colorAt(fraction(pelletTemperature(1, t))));
    invalidate();
  }, [t, invalidate]);
  return (
    <group rotation={[0.32, (3 * Math.PI) / 4 + yaw, 0]}>
      <mesh>
        <sphereGeometry args={[1.5, 96, 64, 0, 1.5 * Math.PI]} />
        <meshStandardMaterial ref={shell} roughness={0.55} side={THREE.DoubleSide} />
      </mesh>
      {[Math.PI, Math.PI / 2].map((turn, i) => (
        <mesh key={turn} geometry={disc} rotation={[0, turn, 0]}>
          {/* Non éclairé : la couleur lue est celle de la légende. */}
          <meshBasicMaterial
            ref={(m) => {
              faces.current[i] = m;
            }}
            map={texture}
            side={THREE.DoubleSide}
          />
        </mesh>
      ))}
    </group>
  );
}

const lerp = (a: number, b: number, f: number) => a + (b - a) * f;

const WALL_SHADE = 0.35;

function MouldMesh({ data, t, tilt }: { data: Mould; t: number; tilt: number }) {
  const { invalidate } = useThree();
  const mesh = useRef<THREE.Mesh>(null);
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    // Calcul 2D : la coupe est prolongée vers l'arrière. Les parois sont assombries pour rester
    // distinctes de la face, seule à suivre la légende. Sommets : face, bord avant, bord arrière.
    const n = data.points.length;
    const layer = (z: number) => data.points.flatMap(([x, y]) => [(x - 50) / 24, (y - 30) / 24, z]);
    const xyz = [...layer(0.2), ...layer(0.2), ...layer(-0.4)];
    const edges = new Map<string, number[] | null>();
    for (const [a, b, c] of data.cells)
      for (const [i, j] of [[a, b], [b, c], [c, a]]) {
        const key = i < j ? `${i}-${j}` : `${j}-${i}`;
        edges.set(key, edges.has(key) ? null : [i, j]);
      }
    const walls = [...edges.values()].flatMap((e) =>
      e ? [e[0] + n, e[1] + n, e[1] + 2 * n, e[0] + n, e[1] + 2 * n, e[0] + 2 * n] : [],
    );
    g.setAttribute("position", new THREE.Float32BufferAttribute(xyz, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(new Float32Array(xyz.length), 3));
    g.setIndex([...data.cells.flat(), ...walls]);
    return g;
  }, [data]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  useEffect(() => {
    const color = mesh.current?.geometry.getAttribute("color");
    if (!color) return;
    const { times, frames } = data;
    const next = Math.max(1, times.findIndex((x) => x >= t));
    const f = (t - times[next - 1]) / (times[next] - times[next - 1]);
    frames[next].forEach((T, i) => {
      const c = colorAt(fraction(lerp(frames[next - 1][i], T, f)));
      color.setXYZ(i, c.r, c.g, c.b);
      c.multiplyScalar(WALL_SHADE);
      color.setXYZ(i + frames[next].length, c.r, c.g, c.b);
      color.setXYZ(i + 2 * frames[next].length, c.r, c.g, c.b);
    });
    color.needsUpdate = true;
    invalidate();
  }, [data, t, invalidate]);
  return (
    <mesh ref={mesh} geometry={geometry} rotation={[tilt, tilt / 2, 0]}>
      <meshBasicMaterial vertexColors side={THREE.DoubleSide} />
    </mesh>
  );
}

function BracketMesh({
  data,
  amplification,
  yaw,
}: {
  data: Bracket;
  amplification: number;
  yaw: number;
}) {
  const { invalidate } = useThree();
  const mesh = useRef<THREE.Mesh>(null);
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const max = data.outputs.von_mises_max / 1e6;
    const colors = data.von_mises.flatMap((v) => {
      const c = colorAt(v / max);
      return [c.r, c.g, c.b, c.r, c.g, c.b, c.r, c.g, c.b];
    });
    g.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(new Float32Array(data.faces.length * 9), 3),
    );
    g.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
    return g;
  }, [data]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  useEffect(() => {
    const position = mesh.current?.geometry.getAttribute("position");
    if (!position) return;
    data.faces.flat().forEach((node, i) => {
      const [x, y, z] = data.points[node].map(
        (p, k) => p + (amplification * data.u[node][k]) / 1000, // µm → mm
      );
      position.setXYZ(i, (x - 54) / 29, (z - 5) / 29, -(y - 20) / 29);
    });
    position.needsUpdate = true;
    invalidate();
  }, [data, amplification, invalidate]);
  return (
    <mesh ref={mesh} geometry={geometry} rotation={[0.85, yaw, 0]} frustumCulled={false}>
      <meshBasicMaterial vertexColors side={THREE.DoubleSide} />
    </mesh>
  );
}

export type SceneProps =
  | { kind: "pellet"; t: number; yaw: number }
  | { kind: "mould"; data: Mould; t: number; tilt: number }
  | { kind: "bracket"; data: Bracket; amplification: number; yaw: number };

export default function Scene({ onReady, ...props }: SceneProps & { onReady?: () => void }) {
  // Au montage seulement : la scène vient d'être chargée.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => onReady?.(), []);
  return (
    // flat : sans correction de tons, les couleurs restent celles de la légende.
    <Canvas flat frameloop="demand" dpr={[1, 2]} camera={{ position: [0, 0, 6.4], fov: 36 }}>
      <ambientLight intensity={1.6} />
      <directionalLight position={[3, 5, 6]} intensity={2.2} />
      {props.kind === "pellet" && <PelletMesh t={props.t} yaw={props.yaw} />}
      {props.kind === "mould" && <MouldMesh data={props.data} t={props.t} tilt={props.tilt} />}
      {props.kind === "bracket" && (
        <BracketMesh data={props.data} amplification={props.amplification} yaw={props.yaw} />
      )}
    </Canvas>
  );
}
