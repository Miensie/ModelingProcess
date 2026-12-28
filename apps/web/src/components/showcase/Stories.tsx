"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useMotion } from "@/lib/gsap";
import { useT } from "@/lib/i18n/client";
import type { Bracket, Mould } from "./scenes";
import { Legend, Readout, Stage } from "./Stage";

function useSimulation<T>(name: string): T | null {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    let alive = true;
    fetch(`/simulations/${name}.json`)
      .then((r) => (r.ok ? (r.json() as Promise<T>) : null))
      .then((d) => alive && setData(d))
      .catch(() => undefined); // la page reste lisible sans la vue 3D
    return () => {
      alive = false;
    };
  }, [name]);
  return data;
}

/** Section dont le défilement fait avancer la simulation ; sans animation, l'état final. */
function Story({
  title,
  text,
  flip = false,
  children,
}: {
  title: string;
  text: string;
  flip?: boolean;
  children: (progress: number) => { stage: ReactNode; values: ReactNode };
}) {
  const root = useRef<HTMLElement>(null);
  const [progress, setProgress] = useState(1);
  useMotion(({ ScrollTrigger }) => {
    const trigger = ScrollTrigger.create({
      trigger: root.current,
      start: "top top",
      end: "bottom bottom",
      onUpdate: (self) => setProgress(self.progress),
    });
    setProgress(trigger.progress);
    return () => setProgress(1);
  }, []);
  const { stage, values } = children(progress);
  return (
    <section ref={root} className="border-t border-border-subtle motion-safe:h-[240vh]">
      <div className="mx-auto grid min-h-svh max-w-7xl content-center gap-6 px-5 py-16 lg:grid-cols-12 lg:items-center lg:gap-10 motion-safe:sticky motion-safe:top-0">
        <div className={`lg:col-span-8 ${flip ? "lg:order-2" : ""}`}>{stage}</div>
        <div className="flex flex-col gap-5 lg:col-span-4">
          <h2 className="text-2xl leading-tight font-semibold text-balance sm:text-4xl">{title}</h2>
          <p className="max-w-prose text-base text-text-muted">{text}</p>
          {values}
        </div>
      </div>
    </section>
  );
}

const STAGE = "h-[38svh] w-full lg:h-[70svh]";

/** Valeur calculée la plus proche de l'instant t. */
const at = (times: number[], values: number[], t: number) =>
  values[Math.max(0, times.findIndex((x) => x >= t))];

export function MouldStory() {
  const { t, fmt } = useT();
  const data = useSimulation<Mould>("moule");
  return (
    <Story
      title={t("Quand peut-on ouvrir le moule ?")}
      text={t("Une pièce injectée à 230 °C refroidit entre deux rangées de canaux d'eau. Le calcul par éléments finis donne l'instant où son cœur passe sous 80 °C.")}
    >
      {(p) => {
        const time = 60 ** p; // 1 s à 60 s : le début, le plus rapide, prend plus de place
        const limit = data?.outputs.t_threshold ?? null;
        return {
          stage: (
            <Stage
              className={STAGE}
              label={t("Coupe d'un moule en acier et de la pièce en plastique, colorée par la température.")}
              scene={data && { kind: "mould", data, t: time, tilt: -0.85 + 0.6 * p }}
            />
          ),
          values: data && (
            <>
              <dl className="grid grid-cols-3 gap-3">
                <Readout label={t("Temps")} value={`${fmt(Math.round(time * 10) / 10)} s`} />
                <Readout
                  label={t("Cœur")}
                  value={`${fmt(Math.round(at(data.centre.t, data.centre.T, time)))} °C`}
                />
                <Readout label={t("Sous 80 °C à")} value={`${fmt(limit!)} s`} />
              </dl>
              <Legend from="20 °C" to="230 °C" />
              <p className="text-xs text-text-muted">
                {t("Champs calculés par Matprocess à {n} instants, interpolés entre eux. Matériaux donnés en exemple.", { n: data.times.length })}
              </p>
            </>
          ),
        };
      }}
    </Story>
  );
}

const AMPLIFICATION = 60;

export function BracketStory() {
  const { t, fmt } = useT();
  const data = useSimulation<Bracket>("patte");
  return (
    <Story
      flip
      title={t("Où sont les contraintes ?")}
      text={t("Une patte en aluminium, fixée d'un côté, est chauffée à 120 °C par son axe. Elle se dilate, se déforme et concentre ses contraintes près de la fixation et du trou.")}
    >
      {(p) => ({
        stage: (
          <Stage
            className={STAGE}
            label={t("Patte en aluminium percée, déformée par la chaleur et colorée par la contrainte.")}
            scene={
              data && {
                kind: "bracket",
                data,
                amplification: AMPLIFICATION * p,
                yaw: -0.7 + 1 * p,
              }
            }
          />
        ),
        values: data && (
          <>
            <dl className="grid grid-cols-3 gap-3">
              <Readout
                label={t("Contrainte max.")}
                value={`${fmt(Math.round(data.outputs.von_mises_max / 1e5) / 10)} MPa`}
              />
              <Readout
                label={t("Déplacement max.")}
                value={`${fmt(Math.round(data.outputs.displacement_max * 1e5) / 100)} mm`}
              />
              <Readout label={t("Déformée")} value={`× ${Math.round(AMPLIFICATION * p)}`} />
            </dl>
            <Legend
              from="0"
              to={`${fmt(Math.round(data.outputs.von_mises_max / 1e5) / 10)} MPa`}
            />
            <p className="text-xs text-text-muted">
              {t("Contrainte de von Mises calculée par Matprocess, déformation amplifiée pour être visible. Au bord fixé, le maximum dépend du maillage.")}
            </p>
          </>
        ),
      })}
    </Story>
  );
}
