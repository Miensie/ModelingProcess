"use client";

import { useEffect, useId, useRef, useState } from "react";
import { MOTION_OK, loadGsap } from "@/lib/gsap";
import { useT } from "@/lib/i18n/client";
import { pelletTemperature, T_MAX_S, T_START, T_WATER } from "@/lib/pellet";
import { Legend, Readout, Stage } from "./Stage";

const REST_S = 1.6; // instant affiché au repos : le gradient y est le plus lisible

/** Le granulé refroidit une fois (moins de 5 s), puis le temps se règle au curseur. */
export function PelletLab({ compact = false }: { compact?: boolean }) {
  const { t, fmt } = useT();
  const id = useId();
  const [time, setTime] = useState(REST_S);
  const clock = useRef({ s: REST_S });

  const tween = useRef<gsap.core.Tween>(null);

  const play = async (to: number, duration: number) => {
    const { gsap } = await loadGsap();
    tween.current?.kill();
    tween.current = gsap.fromTo(
      clock.current,
      { s: 0 },
      { s: to, duration, ease: "power1.inOut", onUpdate: () => setTime(clock.current.s) },
    );
  };
  useEffect(() => () => void tween.current?.kill(), []);

  const deg = (T: number) => `${fmt(Math.round(T))} °C`;
  const core = pelletTemperature(0, time);
  const skin = pelletTemperature(1, time);
  const seconds = `${fmt(Math.round(time * 10) / 10)} s`;
  return (
    <div className="flex w-full flex-col gap-4">
      <Stage
        className={compact ? "h-[44vh] w-full" : "h-[46svh] min-h-72 w-full lg:h-[62svh]"}
        label={t("Coupe d'un granulé de polyéthylène qui refroidit dans l'eau, colorée par la température.")}
        onReady={() => window.matchMedia(MOTION_OK).matches && void play(REST_S, 2.8)}
        scene={{ kind: "pellet", t: time, yaw: 0.35 - 0.5 * (1 - time / T_MAX_S) }}
      />
      <div className="mx-auto flex w-full max-w-lg flex-col gap-4">
        <dl className="grid grid-cols-3 gap-3">
          <Readout label={t("Temps")} value={seconds} />
          <Readout label={t("Cœur")} value={deg(core)} />
          <Readout label={t("Surface")} value={deg(skin)} />
        </dl>
        {!compact && (
          <div className="flex items-end gap-4">
            <div className="flex-1">
              <label htmlFor={id} className="text-sm font-medium">
                {t("Temps depuis l'immersion")}
              </label>
              <input
                id={id}
                type="range"
                min={0}
                max={T_MAX_S}
                step={0.1}
                value={Math.round(time * 10) / 10}
                aria-valuetext={`${seconds}, ${t("Cœur")} ${deg(core)}`}
                className="mt-1 block h-6 w-full accent-primary-bg"
                onChange={(e) => {
                  tween.current?.kill();
                  clock.current.s = Number(e.target.value);
                  setTime(clock.current.s);
                }}
              />
            </div>
            <button
              type="button"
              className="min-h-9 rounded-md border border-border-input px-3 text-sm font-medium hover:bg-surface"
              onClick={() => void play(T_MAX_S, 4.5)}
            >
              {t("Rejouer")}
            </button>
          </div>
        )}
        <Legend from={`${T_WATER} °C`} to={`${T_START} °C`} />
        <p className="text-xs text-text-muted">
          {t("Granulé de 3 mm, eau à 20 °C : solution exacte, une ligne tous les 30 °C.")}
        </p>
      </div>
    </div>
  );
}
