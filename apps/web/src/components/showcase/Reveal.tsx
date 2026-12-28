"use client";

import { useRef, type ReactNode } from "react";
import { useMotion } from "@/lib/gsap";

/** Les enfants directs de la liste apparaissent l'un après l'autre quand elle arrive à l'écran. */
export function RevealList({ children, className }: { children: ReactNode; className?: string }) {
  const root = useRef<HTMLDListElement>(null);
  useMotion(({ gsap }) => {
    gsap.from(root.current!.children, {
      y: 24,
      autoAlpha: 0,
      duration: 0.6,
      ease: "power3.out",
      stagger: 0.1,
      scrollTrigger: { trigger: root.current, start: "top 80%" },
    });
  }, []);
  return (
    <dl ref={root} className={className}>
      {children}
    </dl>
  );
}
