import type { Catalogs, CellState, Channel, Coverage, Dashboard, DayMetrics, Competitor, Stock } from "./types";

export type Measure = "presence" | "slot_share";
export type StockState = Stock["state"];

export const stockStates: StockState[] = ["out_of_stock", "conflict", "unknown", "in_stock"];
export const cellStateOrder: CellState[] = ["complete", "soft_fail_resolved", "genuine_empty", "partial", "missing"];

export function storeNames(catalogs: Catalogs): Map<string, string> {
  return new Map(catalogs.stores.map((store) => [store.store_id, store.name]));
}

export function shiftDay(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function daySpan(start: string, end: string): number {
  return Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86_400_000) + 1;
}

export interface DatePreset {
  id: string;
  label: string;
  start: string;
  end: string;
}

/** Presets are anchored to the last collected day, not the wall clock, so "latest" always means latest data. */
export function datePresets(catalogs: Catalogs): DatePreset[] {
  const end = catalogs.dataset_end;
  const clamp = (day: string) => (day < catalogs.dataset_start ? catalogs.dataset_start : day);
  const presets: DatePreset[] = [
    { id: "2d", label: "Last 2 days", start: clamp(shiftDay(end, -1)), end },
    { id: "7d", label: "Last 7 days", start: clamp(shiftDay(end, -6)), end },
    { id: "all", label: `All ${daySpan(catalogs.dataset_start, end)} days`, start: catalogs.dataset_start, end },
  ];
  // A short dataset makes several presets cover the same range; keep only the first of each.
  return presets.filter((preset, index) => presets.findIndex((other) => other.start === preset.start) === index);
}

export function readStatus(coverage: Coverage): "Qualified" | "Measured" {
  return coverage.states.missing || coverage.states.partial ? "Qualified" : "Measured";
}

export function headline(dashboard: Dashboard): string {
  const deltaValue = dashboard.comparison.organic.presence_delta;
  if (deltaValue === null) return "The morning read is unmeasured at the comparison edge.";
  if (deltaValue < 0) return `Organic presence softened ${(Math.abs(deltaValue) * 100).toFixed(1)} points.`;
  if (deltaValue > 0) return `Organic presence gained ${(deltaValue * 100).toFixed(1)} points.`;
  return "Organic presence held steady across the matched shelf.";
}

export interface SeriesPoint {
  day: string;
  value: number | null;
  numerator: number;
  denominator: number;
  eligibleCells: number;
}

/** Null values stay null so charts can draw gaps instead of zeros. */
export function trendSeries(days: DayMetrics[], channel: Channel, measure: Measure): SeriesPoint[] {
  return days.map((day) => {
    const metrics = day.visibility[channel];
    const ratio = metrics[measure];
    return { day: day.day, value: ratio.value, numerator: ratio.numerator, denominator: ratio.denominator, eligibleCells: metrics.eligible_cells };
  });
}

const steps = [0.005, 0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25];

function round(value: number): number {
  return Math.round(value * 10_000) / 10_000;
}

export interface Domain {
  min: number;
  max: number;
  ticks: number[];
}

/** Fits the y-axis to the measured values (clamped to 0–100%) so a two-point move is visible. Null when nothing is measured. */
export function chartDomain(values: Array<number | null>): Domain | null {
  const measured = values.filter((value): value is number => value !== null);
  if (!measured.length) return null;
  const low = Math.min(...measured);
  const high = Math.max(...measured);
  const span = Math.max(high - low, 0.02);
  const pad = span * 0.25;
  const step = steps.find((candidate) => candidate >= (span + 2 * pad) / 4) ?? 0.25;
  const min = round(Math.max(0, Math.floor((low - pad) / step) * step));
  let max = round(Math.min(1, Math.ceil((high + pad) / step) * step));
  if (max <= min) max = round(Math.min(1, min + step));
  const ticks: number[] = [];
  for (let tick = min; tick <= max + step / 2; tick = round(tick + step)) ticks.push(tick);
  return { min, max, ticks };
}

export type StockCounts = Record<StockState, number>;

export function emptyStockCounts(): StockCounts {
  return { out_of_stock: 0, conflict: 0, unknown: 0, in_stock: 0 };
}

export function stockCounts(stock: Stock[]): StockCounts {
  const counts = emptyStockCounts();
  for (const row of stock) counts[row.state] += 1;
  return counts;
}

/** Store × day stock-state counts. Store-days with no rows stay absent, which the UI renders as "no observation". */
export function stockMatrix(stock: Stock[]): Map<string, StockCounts> {
  const matrix = new Map<string, StockCounts>();
  for (const row of stock) {
    const key = `${row.store_id}|${row.day}`;
    const counts = matrix.get(key) ?? emptyStockCounts();
    counts[row.state] += 1;
    matrix.set(key, counts);
  }
  return matrix;
}

export function outOfStockByStore(stock: Stock[], day?: string): Array<{ storeId: string; count: number }> {
  const counts = new Map<string, number>();
  for (const row of stock) {
    if (row.state !== "out_of_stock" || (day && row.day !== day)) continue;
    counts.set(row.store_id, (counts.get(row.store_id) ?? 0) + 1);
  }
  return [...counts.entries()].map(([storeId, count]) => ({ storeId, count })).sort((a, b) => b.count - a.count || a.storeId.localeCompare(b.storeId));
}

export function competitorGains(movement: Competitor[]): Competitor[] {
  return movement
    .filter((competitor) => competitor.slot_share_delta !== null && competitor.slot_share_delta > 0)
    .sort((a, b) => (b.slot_share_delta ?? 0) - (a.slot_share_delta ?? 0));
}
