// Granulé de polyéthylène plongé dans l'eau : solution exacte (série de Fourier, sphère avec
// convection), avec les valeurs de l'étude de départ « granule » (D1). Sert à la page d'accueil.
const R = 1.5e-3; // m
const K = 0.4; // W/(m·K)
const RHO_CP = 950 * 2000; // J/(m³·K)
const H = 500; // W/(m²·K)
export const T_START = 230; // °C
export const T_WATER = 20; // °C
export const T_MAX_S = 12;

const BI = (H * R) / K;
const TERMS = 40;

/** Racines de 1 − ζ·cot ζ = Bi, une par intervalle ]nπ, (n+1)π[. */
const ROOTS = Array.from({ length: TERMS }, (_, n) => {
  const f = (z: number) => (1 - BI) * Math.sin(z) - z * Math.cos(z);
  let lo = n * Math.PI + 1e-6;
  let hi = (n + 1) * Math.PI;
  const start = Math.sign(f(lo));
  for (let i = 0; i < 60; i++) {
    const mid = (lo + hi) / 2;
    if (Math.sign(f(mid)) === start) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
});

/** Température [°C] au rayon réduit x = r/R et à l'instant t [s]. */
export function pelletTemperature(x: number, t: number): number {
  if (t <= 0) return T_START;
  const fo = (K / RHO_CP) * (t / R ** 2);
  let theta = 0;
  for (const z of ROOTS) {
    const c = (4 * (Math.sin(z) - z * Math.cos(z))) / (2 * z - Math.sin(2 * z));
    theta += c * Math.exp(-z * z * fo) * (x < 1e-6 ? 1 : Math.sin(z * x) / (z * x));
  }
  return T_WATER + (T_START - T_WATER) * Math.min(1, theta);
}
