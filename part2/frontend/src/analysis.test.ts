import { describe, expect, it } from "vitest";
import { chartDomain, datePresets, outOfStockByStore, shiftDay, stockMatrix, trendSeries } from "./analysis";
import type { Catalogs, DayMetrics, Stock } from "./types";

const ratio = (value: number | null, numerator = 0, denominator = 0) => ({ value, numerator, denominator });
const ref = { id: "cells" as const, sql: "", params: [] };

describe("chartDomain", () => {
  it("returns null when nothing is measured instead of inventing a zero axis", () => {
    expect(chartDomain([null, null])).toBeNull();
  });

  it("fits a narrow high band so a two-point move is visible", () => {
    const domain = chartDomain([0.979, 0.949, null, 0.96]);
    expect(domain).not.toBeNull();
    expect(domain!.min).toBeGreaterThan(0.8);
    expect(domain!.max).toBeLessThanOrEqual(1);
    expect(domain!.min).toBeLessThanOrEqual(0.949);
    expect(domain!.max).toBeGreaterThanOrEqual(0.979);
  });

  it("keeps a measured zero on the axis", () => {
    const domain = chartDomain([0, 0]);
    expect(domain!.min).toBe(0);
    expect(domain!.ticks[0]).toBe(0);
  });
});

describe("trendSeries", () => {
  it("preserves null days and their eligibility", () => {
    const channel = (value: number | null, eligible: number) => ({ slot_share: ratio(value), presence: ratio(value, 1, 2), eligible_cells: eligible, evidence: ref });
    const coverage = { expected: 1, states: {}, first_screen_cells: 0, full_search_cells: 0, first_screen_weight: ratio(null), full_search_weight: ratio(null) };
    const days: DayMetrics[] = [
      { day: "2026-11-01", visibility: { organic: channel(null, 0), sponsored: channel(null, 0) }, coverage },
      { day: "2026-11-02", visibility: { organic: channel(0, 3), sponsored: channel(0.5, 3) }, coverage },
    ];
    expect(trendSeries(days, "organic", "presence")).toEqual([
      { day: "2026-11-01", value: null, numerator: 1, denominator: 2, eligibleCells: 0 },
      { day: "2026-11-02", value: 0, numerator: 1, denominator: 2, eligibleCells: 3 },
    ]);
  });
});

describe("datePresets", () => {
  it("anchors presets to the last collected day", () => {
    const catalogs: Catalogs = { dataset_start: "2026-11-01", dataset_end: "2026-11-14", cities: [], stores: [], keywords: [] };
    expect(datePresets(catalogs).map((preset) => [preset.label, preset.start, preset.end])).toEqual([
      ["Last 2 days", "2026-11-13", "2026-11-14"],
      ["Last 7 days", "2026-11-08", "2026-11-14"],
      ["All 14 days", "2026-11-01", "2026-11-14"],
    ]);
  });

  it("shifts days across a month boundary", () => {
    expect(shiftDay("2026-12-01", -1)).toBe("2026-11-30");
  });
});

describe("stock summaries", () => {
  const row = (store_id: string, day: string, state: Stock["state"]): Stock => ({ store_id, day, product_id: `${store_id}-${day}-${state}`, title: "Peakfuel bar", state, observations: [] });
  const stock = [row("S04", "2026-11-14", "out_of_stock"), row("S04", "2026-11-14", "unknown"), row("S05", "2026-11-14", "out_of_stock"), row("S05", "2026-11-14", "out_of_stock"), row("S05", "2026-11-13", "conflict")];

  it("counts each state separately per store-day", () => {
    const matrix = stockMatrix(stock);
    expect(matrix.get("S04|2026-11-14")).toEqual({ out_of_stock: 1, conflict: 0, unknown: 1, in_stock: 0 });
    expect(matrix.get("S05|2026-11-13")).toEqual({ out_of_stock: 0, conflict: 1, unknown: 0, in_stock: 0 });
    expect(matrix.has("S04|2026-11-13")).toBe(false);
  });

  it("ranks stores by out-of-stock count on a day and ignores unknown and conflict", () => {
    expect(outOfStockByStore(stock, "2026-11-14")).toEqual([{ storeId: "S05", count: 2 }, { storeId: "S04", count: 1 }]);
    expect(outOfStockByStore(stock, "2026-11-13")).toEqual([]);
  });
});
