// Observable Plot charts for benchmark and model pages (browser side).
//
// Global context: pages embed their chart data as <script type="application/json"> (prerendered from the build
// JSON), so charts need no extra request. Colours are read from the CSS custom properties in global.css because SVG
// presentation attributes do not resolve var(); that keeps light/dark mode in one place.
// Plot docs: https://observablehq.com/plot/marks/dot, /marks/line (curve "step-after"), /marks/rule,
// /marks/tip with the pointer transform https://observablehq.com/plot/interactions/pointer.

import * as Plot from '@observablehq/plot';
import { fmt } from '../lib/format';

const css = (name: string): string => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const readJson = <T>(id: string): T | null => {
  const node = document.getElementById(id);
  return node?.textContent ? (JSON.parse(node.textContent) as T) : null;
};

interface Point {
  d: string; // Model release date (ISO).
  v: number;
  m: string;
  ni: boolean; // Not independently run: drawn hollow.
}
interface FrontierData {
  points: Point[];
  frontier: Point[];
  frontierLine: Point[]; // Frontier plus a final point at the newest model's date (line only, no dot).
  ceiling: number | null;
  chance: number | null;
  unit: string | null;
  hib: boolean;
}

/** Every model's score against its release date, with the best-so-far frontier highlighted (emphasis chart). */
export function drawFrontier(): void {
  const host = document.getElementById('frontier');
  const data = readJson<FrontierData>('frontier-data');
  if (!host || !data || data.points.length < 2) return;
  const asDate = (p: Point) => ({ ...p, date: new Date(p.d) });
  const pts = data.points.map(asDate);
  const fr = data.frontier.map(asDate);
  const frLine = data.frontierLine.map(asDate);
  const unitLabel = data.unit === 'percent' ? 'Score (%)' : `Score (${data.unit ?? 'value'})`;
  const refs: { y: number; label: string }[] = [];
  if (data.ceiling !== null) refs.push({ y: data.ceiling, label: 'ceiling' });
  if (data.chance !== null && data.chance > 0) refs.push({ y: data.chance, label: 'chance' });
  // METR time horizons span seconds to days: a log axis keeps the early models visible (all values > 0).
  const logY = data.unit === 'minutes' && pts.every((p) => p.v > 0);
  // Hollow marks = not independently run (same encoding as italics in tables), so colour is never the only cue.
  const fillOf = (colour: string) => (p: Point) => (p.ni ? css('--surface-1') : colour);
  const chart = Plot.plot({
    width: Math.max(320, host.clientWidth),
    height: 360,
    marginLeft: 52,
    marginBottom: 50, // Room below two-line date ticks ("Apr / 2023") for the axis title, which Plot puts at the margin's edge.
    style: { background: 'transparent', color: css('--text-secondary'), fontSize: '12px' },
    x: { type: 'utc', label: 'Model release date' },
    y: { label: `${unitLabel} · ${data.hib ? 'higher' : 'lower'} is better${logY ? ' (log scale)' : ''}`, grid: true, type: logY ? 'log' : 'linear',
      tickFormat: logY ? '~g' : undefined }, // '~g': 0.2 not SI "200m", which would read as 200 minutes.
    marks: [
      Plot.ruleY(refs, { y: 'y', stroke: css('--axis') }),
      Plot.text(refs, { y: 'y', text: 'label', frameAnchor: 'right', dy: -7, fill: css('--text-secondary') }),
      Plot.dot(pts, { x: 'date', y: 'v', r: 3.5, fill: fillOf(css('--muted-mark')), stroke: css('--muted-mark'), strokeWidth: 1.5 }),
      Plot.line(frLine, { x: 'date', y: 'v', stroke: css('--series-1'), strokeWidth: 2, curve: 'step-after' }),
      Plot.dot(fr, { x: 'date', y: 'v', r: 4.5, fill: fillOf(css('--series-1')), stroke: css('--series-1'), strokeWidth: 2 }),
      Plot.tip(
        pts,
        Plot.pointer({
          x: 'date',
          y: 'v',
          title: (p: Point & { date: Date }) =>
            `${p.m}\n${fmt(p.v, data.unit)}${data.unit === 'percent' ? '%' : ''}\nreleased ${p.d}${p.ni ? '\nnot independently run' : ''}`,
        }),
      ),
    ],
  });
  host.replaceChildren(chart);
}

interface PctCell {
  c: string; // Category label.
  p: number; // Within-benchmark percentile.
  b: string; // Benchmark name.
  s: string; // Formatted score.
  ni: boolean; // Not independently run: drawn hollow.
}

/** A model's within-benchmark percentiles, one dot per benchmark, grouped by category. */
export function drawPercentiles(): void {
  const host = document.getElementById('percentiles');
  const cells = readJson<PctCell[]>('percentile-data');
  if (!host || !cells || cells.length === 0) return;
  const cats = [...new Set(cells.map((c) => c.c))].sort();
  const chart = Plot.plot({
    width: Math.max(320, host.clientWidth),
    height: 64 + 30 * cats.length,
    marginLeft: 190,
    marginBottom: 44, // The long axis title sits below the tick labels instead of on them.
    style: { background: 'transparent', color: css('--text-secondary'), fontSize: '12px' },
    x: { domain: [0, 100], label: 'Percentile among models scored on the benchmark', grid: true },
    y: { domain: cats, label: null },
    marks: [
      Plot.dot(cells, {
        x: 'p',
        y: 'c',
        r: 5,
        fill: (c: PctCell) => (c.ni ? css('--surface-1') : css('--series-1')),
        fillOpacity: 0.75, // Overlapping dots in one category stay countable.
        stroke: css('--series-1'),
        strokeWidth: 1.5,
        channels: { Benchmark: 'b', Score: 's' },
        tip: true,
      }),
    ],
  });
  host.replaceChildren(chart);
}

/** A model's daily OpenRouter tokens; null days (outside the published top list) break the line, never drop to 0. */
export function drawUsage(): void {
  const host = document.getElementById('usage');
  const series = readJson<{ variant: string; days: [string, number | null][] }[]>('usage-data');
  if (!host || !series || series.length === 0) return;
  // One line per OpenRouter variant, in fixed categorical order (slot 1 blue, slot 2 orange); never summed.
  const rows = series.flatMap(({ variant, days }) =>
    days.map(([d, t]) => ({ variant, date: new Date(d), d, b: t === null ? null : t / 1e9 })),
  );
  const known = rows.filter((r) => r.b !== null);
  const color = {
    domain: series.map((s) => s.variant),
    range: [css('--series-1'), css('--series-2')],
    legend: series.length > 1, // A single series is named by the section heading.
  };
  const chart = Plot.plot({
    width: Math.max(320, host.clientWidth),
    height: 240,
    marginLeft: 52,
    marginBottom: 50, // As in drawFrontier: two-line date ticks.
    style: { background: 'transparent', color: css('--text-secondary'), fontSize: '12px' },
    color,
    x: { type: 'utc', label: 'Day (UTC)' },
    y: { label: 'Tokens per day (billions)', grid: true, zero: true },
    marks: [
      // null y = gap (Plot docs, "lineY": missing values break the line); z splits the lines by variant.
      Plot.lineY(rows, { x: 'date', y: 'b', z: 'variant', stroke: 'variant', strokeWidth: 2 }),
      Plot.dot(known, { x: 'date', y: 'b', r: 3, fill: 'variant' }), // Isolated days stay visible.
      Plot.tip(
        known,
        Plot.pointerX({
          x: 'date',
          y: 'b',
          title: (r: { d: string; b: number; variant: string }) => `${r.d}
${r.variant}
${r.b.toFixed(2)} billion tokens`,
        }),
      ),
    ],
  });
  host.replaceChildren(chart);
}

