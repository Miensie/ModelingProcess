"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { VIRIDIS_CSS } from "@/lib/viridis";
import { useT } from "@/lib/i18n/client";
import type { SceneProps } from "./scenes";

const Scene = dynamic(() => import("./scenes"), { ssr: false });

const hasWebGL = () => {
  try {
    return document.createElement("canvas").getContext("webgl2") !== null;
  } catch {
    return false;
  }
};

/** Zone 3D chargée à l'approche de l'écran ; sans WebGL, la page garde ses textes et valeurs. */
export function Stage({
  label,
  scene,
  onReady,
  className = "",
}: {
  label: string;
  scene: SceneProps | null;
  onReady?: () => void;
  className?: string;
}) {
  const { t } = useT();
  const box = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"waiting" | "ready" | "none">("waiting");
  useEffect(() => {
    if (!box.current) return;
    const seen = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        seen.disconnect();
        setState(hasWebGL() ? "ready" : "none");
      },
      { rootMargin: "400px" },
    );
    seen.observe(box.current);
    return () => seen.disconnect();
  }, []);
  return (
    <div ref={box} role="img" aria-label={label} className={className}>
      {state === "ready" && scene && <Scene {...scene} onReady={onReady} />}
      {state === "none" && (
        <p className="grid h-full place-items-center p-6 text-center text-text-muted">
          {t("Vue 3D indisponible dans ce navigateur (WebGL désactivé).")}
        </p>
      )}
    </div>
  );
}

export function Legend({ from, to }: { from: string; to: string }) {
  return (
    <div className="flex items-center gap-3 font-mono text-xs text-text-muted">
      <span>{from}</span>
      <span aria-hidden="true" className="h-2 flex-1" style={{ background: VIRIDIS_CSS }} />
      <span>{to}</span>
    </div>
  );
}

export function Readout({ label, value }: { label: string; value: string }) {
  return (
    <div className="border-l border-border-input pl-3">
      <dt className="text-xs text-text-muted">{label}</dt>
      <dd className="tabular font-mono text-lg font-medium">{value}</dd>
    </div>
  );
}
