import type { Coverage, Ratio } from "./types";

export function percent(ratio: Ratio | null | undefined, eligibleCells?: number): string {
  if (!ratio || ratio.value === null) {
    return eligibleCells && eligibleCells > 0 ? "undefined" : "unmeasured";
  }
  return `${(ratio.value * 100).toFixed(1)}%`;
}

export function delta(value: number | null): string {
  if (value === null) return "unmeasured";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${(value * 100).toFixed(1)} pts`;
}

export function integer(value: number): string {
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(value);
}

export function dateLabel(value: string): string {
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(
    new Date(`${value}T12:00:00`),
  );
}

export function coverageLabel(coverage: Coverage): string {
  const complete = coverage.states.complete ?? 0;
  const partial = coverage.states.partial ?? 0;
  const missing = coverage.states.missing ?? 0;
  return `${complete} complete${partial ? ` · ${partial} partial` : ""}${missing ? ` · ${missing} missing` : ""}`;
}

export function ratioLabel(ratio: Ratio, eligibleCells: number): string {
  return percent(ratio, eligibleCells);
}

export function scopeSummary(scope: { city: string | null; stores: string[]; keywords: string[] }): string {
  const city = scope.city ?? "All cities";
  const stores = scope.stores.length ? `${scope.stores.length} stores` : "All stores";
  const keywords = scope.keywords.length ? `${scope.keywords.length} keywords` : "All keywords";
  return `${city} · ${stores} · ${keywords}`;
}
