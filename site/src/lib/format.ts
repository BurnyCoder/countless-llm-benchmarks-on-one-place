// Number formatting shared by prerendered pages and browser scripts. Kept free of JSON imports so client bundles
// (src/scripts/*.ts) stay small.

/** Score with a precision that suits its unit (percent: 1 decimal; Elo/index: integer when large). */
export function fmt(v: number | null | undefined, unit?: string | null): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '';
  if (unit === 'percent') return v.toFixed(1);
  const a = Math.abs(v);
  return a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toPrecision(3);
}

/** Run configuration in one line: scaffold, tool setting, shots ("OpenHands · tools: search · 5-shot"). */
export function setting(r: { scaffold?: unknown; tools?: unknown; shots?: unknown }): string {
  const shots = r.shots ? (/^\d+$/.test(String(r.shots)) ? `${r.shots}-shot` : `${r.shots} shots`) : null;
  return [r.scaffold, r.tools ? `tools: ${r.tools}` : null, shots].filter(Boolean).join(' · ');
}

/** Colour class for a within-benchmark percentile in (0, 100]: 7 equal bins q0..q6 (see global.css). */
export const pctClass = (p: number): string => `q${Math.min(6, Math.floor((p / 100) * 7))}`;
