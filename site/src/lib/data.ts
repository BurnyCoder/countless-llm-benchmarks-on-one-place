// Typed access to the build-time JSON written by `llmbench build` (src/llmbench/export_site.py), plus formatting
// helpers shared by every page.
//
// Global context: the site never contains literal numbers; every count, score and setting shown comes from these
// generated files (site/src/data/gen/, gitignored), so `llmbench build && npm run build` reproduces the site.

import benchmarksJson from '../data/gen/benchmarks.json';
import modelsJson from '../data/gen/models.json';
import sourcesJson from '../data/gen/sources.json';
import summaryJson from '../data/gen/summary.json';

export { fmt, pctClass, setting } from './format';

export type RunBy = 'developer' | 'maintainer' | 'third_party' | 'community' | 'unknown';

/** One headline cell on a benchmark page (one row per model). */
export interface LeaderRow {
  model_id: string;
  model_name: string | null;
  org_name: string | null;
  release_date: string | null;
  value: number;
  stderr: number | null;
  ci_low: number | null;
  ci_high: number | null;
  run_by: RunBy;
  source_id: string;
  reasoning_effort: string | null;
  scaffold: string | null;
  tools: string | null;
  shots: string | null;
  eval_date: string | null;
  n_reports: number;
  not_independent: boolean;
  conflict: boolean;
  tie_broken: boolean;
  pct_within: number;
  headroom_frac: number | null;
}

export interface Benchmark {
  id: string;
  name: string;
  category: string;
  curated: boolean;
  description: string | null;
  page_url: string | null;
  homepage: string | null;
  paper: string | null;
  creator: string | null;
  domains: string | null;
  unit: string | null;
  higher_is_better: boolean;
  chance: number | null;
  ceiling: number | null;
  release_date: string | null;
  superseded_by: string | null;
  in_composite: boolean | null;
  frozen: boolean;
  notes: string | null;
  sources: string | null;
  n_models: number;
  n_scores: number;
  frontier_value: number | null;
  frontier_model: string | null;
  last_eval_date: string | null;
  leaderboard: LeaderRow[];
  attributions: AttributionLine[];
}

/** One distinct citation line among the score rows a page shows (export_site._attributions). */
export interface AttributionLine {
  source_id: string;
  attribution: string;
  license: string | null;
}

/** OpenRouter token usage of one model over the published window: popularity on one router, not quality. */
export interface UsageSeries {
  variant: string; // OpenRouter permaslug; a ":free" variant is its own series (never summed: see merge.model_usage).
  days: [string, number | null][]; // null = outside OpenRouter's published top list that day (unknown, not 0).
}

export interface Usage {
  as_of: string;
  citation: string;
  total_tokens: number; // Sum over published days only: a lower bound on the window's usage.
  start: string;
  end: string;
  n_days: number;
  days_reported: number; // Days on which at least one variant was in the top list.
  series: UsageSeries[];
}

/** One headline cell on a model page (one row per benchmark). */
export interface ModelCell {
  benchmark_id: string;
  benchmark_name: string | null;
  category: string | null;
  value: number;
  unit: string | null;
  stderr: number | null;
  run_by: RunBy;
  source_id: string;
  reasoning_effort: string | null;
  scaffold: string | null;
  tools: string | null;
  shots: string | null;
  eval_date: string | null;
  n_reports: number;
  not_independent: boolean;
  conflict: boolean;
  tie_broken: boolean;
  pct_within: number;
}

export interface Model {
  model_id: string;
  name: string;
  org: string;
  org_name: string | null;
  org_slug: string;
  slug: string;
  release_date: string | null;
  open_weights: boolean | null;
  known_names: string | null;
  n_benchmarks: number;
  n_independent: number;
  sources: string | null;
  cells: ModelCell[];
  attributions: AttributionLine[];
  usage: Usage | null;
}

export interface Source {
  id: string;
  name: string;
  homepage: string;
  data_url: string;
  terms_url: string;
  license: string;
  tier: string;
  cadence: string;
  redistribute: boolean;
  status: string;
  last_success: string | null;
  last_attempt: string | null;
  as_of: string | null;
  rows: number | null;
  n_models: number | null;
  n_benchmarks: number | null;
  error: string | null;
  attribution: string;
}

export interface Summary {
  as_of: string | null;
  n_scores: number;
  n_cells: number;
  n_models: number;
  n_benchmarks: number;
  n_sources: number;
  n_not_independent_cells: number;
  n_conflict_cells: number;
  n_tie_broken_cells: number;
  n_unresolved_names: number;
  resolution_methods: Record<string, number>;
  categories: Record<string, number>;
  category_labels: Record<string, string>;
  method: {
    conflict_pp: number;
    stale_days: number;
    min_cell_ratio: number;
    effort_rank: Record<string, number>;
    unstated_rank: number;
    independent_run_by: string[];
  };
}

// The JSON imports are typed structurally by TypeScript; the casts pin them to the documented export schema.
export const benchmarks = benchmarksJson as unknown as Benchmark[];
export const models = modelsJson as unknown as Model[];
export const sources = sourcesJson as unknown as Source[];
export const summary = summaryJson as unknown as Summary;

export const benchmarkById = new Map(benchmarks.map((b) => [b.id, b]));
export const modelById = new Map(models.map((m) => [m.model_id, m]));
export const sourceById = new Map(sources.map((s) => [s.id, s]));

// BASE_URL is the configured `base`; trailing slash stripped so url('/x') never yields '//x'.
const BASE = import.meta.env.BASE_URL.replace(/\/$/, '');

/** Site-internal link that works under the GitHub Pages repository path. */
export const url = (path: string): string => `${BASE}/${path.replace(/^\//, '')}`;
export const benchmarkUrl = (id: string): string => url(`/benchmarks/${id}/`);
export const modelUrl = (modelId: string): string => url(`/models/${modelId}/`);

/** An upstream link only if it is http(s); anything else (javascript:, data:, relative) is dropped. */
export const safeHref = (href: string | null | undefined): string | null =>
  href && /^https?:\/\//i.test(href) ? href : null;

/** Hostname of an http(s) link, for labels ("artificialanalysis.ai"). */
export const hostOf = (href: string): string => new URL(href).hostname.replace(/^www\./, '');

export const categoryLabel = (slug: string | null | undefined): string =>
  (slug && summary.category_labels[slug]) || slug || 'Other';

/** Who ran an evaluation, in words; 'independent' = run_by in the method's independent set. */
export const RUN_BY_LABEL: Record<string, string> = {
  developer: 'Model developer (self-reported)',
  maintainer: 'Benchmark maintainer',
  third_party: 'Third party (e.g. Epoch AI)',
  community: 'Community submission',
  unknown: 'Evaluator unknown',
};

export const isIndependent = (runBy: string): boolean => summary.method.independent_run_by.includes(runBy);

/** Sources that contributed to a set of rows, for the page's attribution block. */
export const sourcesFor = (ids: Iterable<string>): Source[] =>
  [...new Set(ids)].sort().flatMap((id) => (sourceById.has(id) ? [sourceById.get(id)!] : []));
