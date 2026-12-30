"use client";

import * as echarts from "echarts";
import { useEffect, useRef } from "react";
import { useT } from "@/lib/i18n/client";

export type Colors = { one: string; two: string; muted: string; text: string; surface: string };
type Axis = Record<string, unknown>;

/** Graphique ECharts aux couleurs du site. Les valeurs exactes sont dans un tableau voisin. */
export function Plot({
  title,
  option,
  x,
  y,
  height = 320,
}: {
  title: string;
  option: (c: Colors) => Record<string, unknown>;
  x: Axis;
  y: Axis;
  height?: number;
}) {
  const container = useRef<HTMLDivElement>(null);
  const { t, fmt } = useT();
  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const css = getComputedStyle(document.documentElement);
    const color = (name: string) => css.getPropertyValue(name).trim();
    const muted = color("--text-muted");
    const text = color("--text");
    const axis = (a: Axis) => ({
      type: "value",
      scale: true,
      nameLocation: "middle",
      nameTextStyle: { color: muted },
      axisLabel: {
        color: muted,
        hideOverlap: true,
        formatter: (v: number | string) => (typeof v === "number" ? fmt(v) : v),
        // Noms longs sur plusieurs lignes, pour laisser la place aux barres sur téléphone.
        ...(a.type === "category" && { width: 110, overflow: "break" }),
      },
      axisLine: { lineStyle: { color: color("--border-subtle") } },
      splitLine: { lineStyle: { color: color("--border-subtle") } },
      ...a,
    });
    const chart = echarts.init(el, undefined, { renderer: "svg" });
    chart.setOption({
      aria: { enabled: true, label: { description: t("Graphique : {title}", { title }) } },
      animation: false,
      textStyle: { color: text, fontFamily: "inherit" },
      grid: { left: 16, right: 24, top: 64, bottom: 36, containLabel: true },
      toolbox: { feature: { saveAsImage: { title: "PNG", name: title } } },
      tooltip: { trigger: "item", confine: true },
      ...option({
        one: color("--chart-1"),
        two: color("--chart-2"),
        surface: color("--surface"),
        muted,
        text,
      }),
      xAxis: axis({ nameGap: 28, ...x }),
      // Unité en haut de l'axe, à gauche : elle ne dépend pas de la largeur des nombres.
      yAxis: axis({
        nameLocation: "end",
        nameGap: 12,
        nameTextStyle: { color: muted, align: "left" },
        ...y,
      }),
    });
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(el);
    return () => {
      resize.disconnect();
      chart.dispose();
    };
  });
  return (
    <figure>
      <figcaption className="font-semibold">{title}</figcaption>
      <div
        ref={container}
        role="img"
        aria-label={t("Graphique : {title}", { title })}
        // La largeur du dessin ne doit pas élargir la page quand l'écran rétrécit.
        className="contain-inline-size w-full"
        style={{ height }}
      />
    </figure>
  );
}
