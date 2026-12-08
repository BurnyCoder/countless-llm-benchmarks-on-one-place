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
  const chart = Plot.plot({
    width: Math.max(320, host.clientWidth),
    height: 340,
    marginLeft: 52,
    style: { background: 'transparent', color: css('--text-secondary'), fontSize: '12px' },
    x: { type: 'utc', label: 'Model release date' },
    y: { label: `${unitLabel} · ${data.hib ? 'higher' : 'lower'} is better`, grid: true },
    marks: [
      Plot.ruleY(refs, { y: 'y', stroke: css('--axis') }),
      Plot.text(refs, { y: 'y', text: 'label', frameAnchor: 'right', dy: -7, fill: css('--text-secondary') }),
      Plot.dot(pts, { x: 'date', y: 'v', r: 3.5, fill: css('--muted-mark'), stroke: css('--surface-1'), strokeWidth: 1 }),
      Plot.line(frLine, { x: 'date', y: 'v', stroke: css('--series-1'), strokeWidth: 2, curve: 'step-after' }),
      Plot.dot(fr, { x: 'date', y: 'v', r: 4.5, fill: css('--series-1'), stroke: css('--surface-1'), strokeWidth: 2 }),
      Plot.tip(
        pts,
        Plot.pointer({
          x: 'date',
          y: 'v',
          title: (p: Point & { date: Date }) => `${p.m}\n${fmt(p.v, data.unit)}${data.unit === 'percent' ? '%' : ''}\nreleased ${p.d}`,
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
}

/** A model's within-benchmark percentiles, one dot per benchmark, grouped by category. */
export function drawPercentiles(): void {
  const host = document.getElementById('percentiles');
  const cells = readJson<PctCell[]>('percentile-data');
  if (!host || !cells || cells.length === 0) return;
  const cats = [...new Set(cells.map((c) => c.c))].sort();
  const chart = Plot.plot({
    width: Math.max(320, host.clientWidth),
    height: 50 + 30 * cats.length,
    marginLeft: 190,
    style: { background: 'transparent', color: css('--text-secondary'), fontSize: '12px' },
    x: { domain: [0, 100], label: 'Percentile among models scored on the benchmark', grid: true },
    y: { domain: cats, label: null },
    marks: [
      Plot.dot(cells, {
        x: 'p',
        y: 'c',
        r: 5,
        fill: css('--series-1'),
        stroke: css('--surface-1'),
        strokeWidth: 2,
        channels: { Benchmark: 'b', Score: 's' },
        tip: true,
      }),
    ],
  });
  host.replaceChildren(chart);
}
