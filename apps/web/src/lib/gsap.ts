"use client";

import { useEffect, type DependencyList } from "react";

/** Condition de toute animation : l'utilisateur n'a pas demandé moins de mouvement. */
export const MOTION_OK = "(prefers-reduced-motion: no-preference)";

/** Jamais importé côté serveur : GSAP y lance une minuterie, ce que Cloudflare Workers refuse. */
export async function loadGsap() {
  const [{ gsap }, { ScrollTrigger }] = await Promise.all([
    import("gsap"),
    import("gsap/ScrollTrigger"),
  ]);
  gsap.registerPlugin(ScrollTrigger);
  return { gsap, ScrollTrigger };
}

type Motion = Awaited<ReturnType<typeof loadGsap>>;

/** Animation annulée au démontage, au changement de `deps` et si le réglage de mouvement change. */
export function useMotion(setup: (m: Motion) => void | (() => void), deps: DependencyList) {
  useEffect(() => {
    let media: gsap.MatchMedia | undefined;
    let gone = false;
    void loadGsap().then((m) => {
      if (gone) return;
      media = m.gsap.matchMedia();
      media.add(MOTION_OK, () => setup(m));
    });
    return () => {
      gone = true;
      media?.revert();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}
