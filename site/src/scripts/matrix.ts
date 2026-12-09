// Interactive score matrix (browser side of src/pages/matrix.astro).
//
// Global context: public/data/matrix.json is columnar and dictionary-encoded (src/llmbench/export_site.py,
// matrix_payload): models and benchmarks are index lists and each cell is one position across the parallel arrays
// cells.m / .b / .v / .p / .f / .s / .e. This script decodes it into one Tabulator row per model.
//
// Tabulator 6 docs used: columns & formatters https://tabulator.info/docs/6.3/format, tooltips
// https://tabulator.info/docs/6.3/menu#tooltips-cell, events https://tabulator.info/docs/6.3/events,
// virtual horizontal rendering https://tabulator.info/docs/6.3/layout#virtualdom-horizontal, filters
// https://tabulator.info/docs/6.3/filter#func.

import { TabulatorFull as Tabulator } from 'tabulator-tables';
import type { CellComponent, ColumnComponent, ColumnDefinition } from 'tabulator-tables';
import 'tabulator-tables/dist/css/tabulator_simple.min.css';
import { fmt, pctClass, setting } from '../lib/format';

type ModelT = [id: string, name: string, org: string | null, released: string | null, open: boolean | null, n: number];
type BenchT = [id: string, name: string, category: string, unit: string | null, higherIsBetter: boolean, n: number];
interface MatrixJson {
  models: ModelT[];
  benchmarks: BenchT[];
  sources: string[];
  efforts: string[];
  categories: Record<string, string>;
  flags: { not_independent: number; conflict: number; multi: number; tie_broken: number };
  cells: { m: number[]; b: number[]; v: number[]; p: number[]; f: number[]; s: number[]; e: (number | null)[] };
  as_of: string | null;
}
interface Row {
  id: string;
  name: string;
  org: string;
  rel: string;
  open: boolean | null; // null = the source does not state the model's accessibility.
  n: number;
  _c: Record<number, number>; // benchmark index -> cell index (cells hidden by toggles are absent).
  [field: string]: unknown; // b<j>: number shown in column j (score or percentile), null when empty.
}

const el = (tag: string, text?: string, cls?: string): HTMLElement => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text; // textContent: upstream strings are never parsed as HTML.
  if (cls) e.className = cls;
  return e;
};

/** Header tooltip rendered as a text node. Tabulator 6.7.1 uses a returned HTMLElement as is (modules/Tooltip:
 * `if(tooltip instanceof HTMLElement)`), while @types/tabulator-tables 6.3 still declares string-only returns. */
const textTip = (text: string) => (() => el('div', text)) as unknown as (column: ColumnComponent) => string;

export async function initMatrix(): Promise<void> {
  const app = document.getElementById('matrix-app')!;
  const status = document.getElementById('matrix-status')!;
  const ui = {
    search: document.getElementById('f-search') as HTMLInputElement,
    category: document.getElementById('f-category') as HTMLSelectElement,
    source: document.getElementById('f-source') as HTMLSelectElement,
    min: document.getElementById('f-min') as HTMLInputElement,
    allBench: document.getElementById('f-all-bench') as HTMLInputElement,
    indep: document.getElementById('f-indep') as HTMLInputElement,
    pct: document.getElementById('f-pct') as HTMLInputElement,
    open: document.getElementById('f-open') as HTMLSelectElement,
    from: document.getElementById('f-from') as HTMLInputElement,
  };
  const top = Number(app.dataset.top); // Default column count, set once in matrix.astro.
  const res = await fetch(app.dataset.matrix!);
  if (!res.ok) {
    status.textContent = `Could not load matrix data (${res.status}).`;
    return;
  }
  const M: MatrixJson = await res.json();
  const { cells, flags } = M;
  const byModel = new Map<number, number[]>(); // model index -> its cell indices.
  cells.m.forEach((m, k) => (byModel.get(m) ?? byModel.set(m, []).get(m)!).push(k));
  const benchSources = new Map<number, Set<string>>(); // benchmark index -> sources of its headline cells.
  cells.b.forEach((j, k) => (benchSources.get(j) ?? benchSources.set(j, new Set()).get(j)!).add(M.sources[cells.s[k]]));

  /** Benchmarks shown as columns: category filter, then top-N by coverage unless "all" is ticked. */
  function columnsShown(): number[] {
    const src = ui.source.value; // A source filter drops columns it leaves empty.
    let idx = M.benchmarks
      .map((_, j) => j)
      .filter((j) => !ui.category.value || M.benchmarks[j][2] === ui.category.value)
      .filter((j) => !src || benchSources.get(j)?.has(src));
    if (!ui.allBench.checked && !ui.category.value) {
      idx = [...idx].sort((a, b) => M.benchmarks[b][5] - M.benchmarks[a][5]).slice(0, top);
    }
    // Group columns by category, then most-covered first, so related benchmarks sit together.
    return idx.sort((a, b) => M.benchmarks[a][2].localeCompare(M.benchmarks[b][2]) || M.benchmarks[b][5] - M.benchmarks[a][5]);
  }

  function rowsFor(cols: number[]): Row[] {
    const shown = new Set(cols);
    return M.models.map(([id, name, org, rel, open], i) => {
      const row: Row = { id, name, org: org ?? '', rel: rel ?? '', open, n: 0, _c: {} };
      for (const k of byModel.get(i) ?? []) {
        const j = cells.b[k];
        if (!shown.has(j) || (ui.indep.checked && cells.f[k] & flags.not_independent)) continue;
        if (ui.source.value && M.sources[cells.s[k]] !== ui.source.value) continue;
        row._c[j] = k;
        row[`b${j}`] = ui.pct.checked ? cells.p[k] : cells.v[k];
        row.n += 1;
      }
      return row;
    });
  }

  const cellOf = (cell: CellComponent): number | undefined => {
    const j = Number(cell.getField().slice(1));
    return (cell.getRow().getData() as Row)._c[j];
  };

  function formatCell(cell: CellComponent): string | HTMLElement {
    const k = cellOf(cell);
    if (k === undefined) return ''; // Missing stays blank: never drawn as zero.
    const j = cells.b[k];
    const text = ui.pct.checked ? cells.p[k].toFixed(0) : fmt(cells.v[k], M.benchmarks[j][3]);
    let cls = `mx ${pctClass(cells.p[k])}`;
    if (cells.f[k] & flags.not_independent) cls += ' not-indep';
    if (cells.f[k] & flags.conflict) cls += ' conflict';
    if (cells.f[k] & flags.tie_broken) cls += ' tie';
    return el('span', text, cls);
  }

  function tooltip(_e: MouseEvent, cell: CellComponent): HTMLElement | string {
    const k = cellOf(cell);
    if (k === undefined) return '';
    const [, bname, , unit] = M.benchmarks[cells.b[k]];
    const row = cell.getRow().getData() as Row;
    const f = cells.f[k];
    const box = el('div');
    box.append(el('strong', `${row.name} · ${bname}`));
    const lines = [
      `Score: ${fmt(cells.v[k], unit)}${unit === 'percent' ? '%' : unit ? ` ${unit}` : ''}`,
      `Percentile within benchmark: ${cells.p[k].toFixed(0)}`,
      f & flags.not_independent ? 'Not independently run (self-reported or evaluator unknown)' : 'Independent run',
      `Reasoning effort: ${cells.e[k] === null ? 'not stated' : M.efforts[cells.e[k]!]}`,
      `Source: ${M.sources[cells.s[k]]}`,
    ];
    if (f & flags.conflict) lines.push('Independent reports of this configuration disagree');
    if (f & flags.tie_broken) lines.push('Tied reports with different values: the one shown is picked by a fixed order');
    lines.push(f & flags.multi ? 'Several reports: click to see all' : 'Click for provenance');
    for (const line of lines) box.append(el('div', line));
    return box;
  }

  function columns(cols: number[]): ColumnDefinition[] {
    const fixed: ColumnDefinition[] = [
      {
        title: 'Model',
        field: 'name',
        frozen: true,
        width: 220,
        formatter: (c) => {
          const a = el('a', String(c.getValue())) as HTMLAnchorElement;
          a.href = `${app.dataset.models}${(c.getRow().getData() as Row).id}/`;
          return a;
        },
      },
      { title: 'Org', field: 'org', width: 130 },
      { title: 'Released', field: 'rel', width: 100 },
      { title: 'Shown', field: 'n', width: 84, hozAlign: 'right', headerTooltip: 'Scores shown in this row' }, // Constant text.
    ];
    return fixed.concat(
      cols.map((j) => {
        const [, name, cat, , hib, n] = M.benchmarks[j];
        const tip = `${name} (${M.categories[cat] ?? cat}) · ${n} models · ${hib ? 'higher' : 'lower'} is better`;
        return {
          title: name, // Used for aria attributes only; the visible title comes from titleFormatter.
          // Tabulator inserts string titles and tooltips with innerHTML, so upstream names go in as DOM text nodes.
          titleFormatter: () => el('span', name),
          field: `b${j}`,
          headerVertical: true,
          width: 54,
          hozAlign: 'right',
          cssClass: 'mx-col',
          sorter: 'number',
          sorterParams: { alignEmptyValues: 'bottom' },
          headerSortStartingDir: hib ? 'desc' : 'asc',
          headerTooltip: textTip(tip),
          formatter: formatCell,
          tooltip,
        } as ColumnDefinition;
      }),
    );
  }

  function rowFilter(data: Row): boolean {
    const q = ui.search.value.trim().toLowerCase();
    const min = Math.max(1, Number(ui.min.value) || 1);
    if (ui.open.value === 'open' && data.open !== true) return false;
    if (ui.open.value === 'closed' && data.open !== false) return false; // "Not stated" matches neither.
    if (ui.from.value && !(data.rel && data.rel >= ui.from.value)) return false; // ISO dates compare as strings.
    return data.n >= min && (!q || data.name.toLowerCase().includes(q) || data.org.toLowerCase().includes(q));
  }

  let cols = columnsShown();
  const table = new Tabulator('#matrix', {
    data: rowsFor(cols),
    columns: columns(cols),
    height: '72vh',
    renderHorizontal: 'virtual', // Only on-screen columns are in the DOM (80+ benchmark columns).
    layout: 'fitData',
    index: 'id',
    initialSort: [{ column: 'rel', dir: 'desc' }],
  });

  const updateStatus = () => {
    const shown = table.getDataCount('active');
    status.textContent = `${shown} of ${M.models.length} models · ${cols.length} of ${M.benchmarks.length} benchmarks · data as of ${M.as_of}`;
  };
  table.on('tableBuilt', () => {
    table.setFilter(rowFilter);
    updateStatus();
  });
  table.on('dataFiltered', () => queueMicrotask(updateStatus));

  async function rebuild(): Promise<void> {
    cols = columnsShown();
    table.setColumns(columns(cols));
    await table.replaceData(rowsFor(cols));
    table.setFilter(rowFilter);
    updateStatus();
  }
  ui.category.addEventListener('change', rebuild);
  ui.source.addEventListener('change', rebuild);
  ui.allBench.addEventListener('change', rebuild);
  ui.indep.addEventListener('change', rebuild);
  ui.pct.addEventListener('change', rebuild);
  ui.search.addEventListener('input', () => table.setFilter(rowFilter));
  ui.min.addEventListener('input', () => table.setFilter(rowFilter));
  ui.open.addEventListener('change', () => table.setFilter(rowFilter));
  ui.from.addEventListener('change', () => table.setFilter(rowFilter));

  // Provenance dialog: every report behind the clicked cell, lazy-loaded per benchmark and cached.
  const dialog = document.getElementById('prov') as HTMLDialogElement;
  const provCache = new Map<string, Promise<{ fields: string[]; rows: unknown[][] }>>();
  document.getElementById('prov-close')!.addEventListener('click', () => dialog.close());
  table.on('cellClick', async (_e, cell) => {
    if (!cell.getField().startsWith('b')) return;
    const k = cellOf(cell);
    if (k === undefined) return;
    const [bid, bname, , unit] = M.benchmarks[cells.b[k]];
    const row = cell.getRow().getData() as Row;
    if (!provCache.has(bid)) provCache.set(bid, fetch(`${app.dataset.prov}${bid}.json`).then((r) => r.json()));
    const doc = await provCache.get(bid)!;
    const at = (name: string) => doc.fields.indexOf(name);
    const reports = doc.rows.filter((r) => r[at('model_id')] === row.id);
    document.getElementById('prov-title')!.textContent = `${row.name} · ${bname}`;
    const body = document.getElementById('prov-body')!;
    body.replaceChildren(provenanceTable(reports, at, unit));
    const link = el('a', 'Benchmark page') as HTMLAnchorElement;
    link.href = `${app.dataset.benchmarks}${bid}/`;
    body.append(el('p', '', 'small'), link);
    dialog.showModal();
  });
}

function provenanceTable(rows: unknown[][], at: (f: string) => number, unit: string | null): HTMLElement {
  const t = el('table', undefined, 'data');
  const head = ['Headline', 'Score', '± SE', 'Run by', 'Evaluator', 'Effort', 'Setting', 'Eval date', 'Raw name', 'Licence', 'Source'];
  const tr = el('tr');
  head.forEach((h) => tr.append(el('th', h)));
  const thead = el('thead');
  thead.append(tr);
  t.append(thead);
  const tb = el('tbody');
  for (const r of rows) {
    const v = (f: string) => r[at(f)] as string | number | boolean | null;
    const row = el('tr');
    row.append(
      el('td', v('headline') ? 'yes' : ''),
      el('td', fmt(v('value') as number, unit), 'num'),
      el('td', v('stderr') === null ? '' : fmt(v('stderr') as number, unit), 'num'),
      el('td', String(v('run_by') ?? '')),
      el('td', String(v('evaluator') ?? '')),
      el('td', String(v('reasoning_effort') ?? '')),
      el('td', setting({ scaffold: v('scaffold'), tools: v('tools'), shots: v('shots') })),
      el('td', String(v('eval_date') ?? '')),
      el('td', String(v('raw_model') ?? '')),
      el('td', String(v('license') ?? '')),
    );
    const src = el('td');
    const href = v('source_url');
    if (typeof href === 'string' && /^https?:\/\//.test(href)) {
      const a = el('a', new URL(href).hostname) as HTMLAnchorElement;
      a.href = href;
      a.rel = 'noopener';
      src.append(a);
    }
    row.append(src);
    tb.append(row);
  }
  t.append(tb);
  return t;
}
