import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const ref = { id: "cells" as const, sql: "SELECT * FROM cells WHERE day BETWEEN ? AND ?", params: ["2026-11-09", "2026-11-10"] };
const ratio = (value: number | null, numerator: number, denominator: number) => ({ value, numerator, denominator });
const channel = (value: number | null, evidence = ref) => ({ slot_share: ratio(value, value === null ? 0 : 8, value === null ? 0 : 8), presence: ratio(value, value === null ? 0 : 1, value === null ? 0 : 1), eligible_cells: value === null ? 0 : 1, evidence });
const eligibleEmptyOrganic = { ...channel(null), eligible_cells: 1 };
const coverage = { expected: 2, states: { partial: 1, genuine_empty: 1 }, first_screen_cells: 1, full_search_cells: 0, first_screen_weight: ratio(.5, 100, 200), full_search_weight: ratio(null, 0, 0) };
const dashboard = {
  scope: { start: "2026-11-09", end: "2026-11-10", city: "Bengaluru", stores: ["S01"], keywords: ["protein bar"], depth: "first_screen" as const },
  catalogs: { dataset_start: "2026-11-09", dataset_end: "2026-11-10", cities: ["Bengaluru", "Pune"], stores: [{ store_id: "S01", canonical_id: "S01", name: "Indiranagar", city: "Bengaluru" }], keywords: [{ keyword: "protein bar", monthly_searches: 100 }] },
  coverage, visibility: { organic: eligibleEmptyOrganic, sponsored: channel(.5) },
  daily_trend: [
    { day: "2026-11-09", visibility: { organic: channel(null), sponsored: channel(null) }, coverage },
    { day: "2026-11-10", visibility: { organic: channel(0), sponsored: channel(0) }, coverage: { ...coverage, states: { genuine_empty: 1 }, first_screen_cells: 1 } },
  ],
  comparison: { start: "2026-11-09", end: "2026-11-10", matched_cells: 0, previous: { organic: channel(null), sponsored: channel(null) }, current: { organic: channel(0), sponsored: channel(0) }, organic: { slot_share_delta: null, presence_delta: null }, sponsored: { slot_share_delta: null, presence_delta: null } },
  losses: [], stock: [{ store_id: "S01", day: "2026-11-10", product_id: "P1", title: "Peakfuel bar", state: "unknown" as const, observations: [] }], competitor_movement: [], evidence: [ref], formulas: { slot_share: "exact formula" }, warnings: ["Partial searches retain first-screen evidence; excluded from full-search."],
};
const askLoss = { store_id: "S01", keyword: "protein bar", channel: "organic" as const, previous: ratio(.5, 1, 2), current: ratio(0, 0, 2), previous_count: 1, current_count: 0, count_delta: -1, previous_presence: 1, current_presence: 0, presence_delta: -1, weighted_slot_loss: 3200, evidence: ref };
const askCompetitor = { brand: "Brawn", channel: "sponsored" as const, previous: ratio(0, 0, 2), current: ratio(.5, 1, 2), weighted_slot_gain: 3200, slot_changes: [{ store_id: "S01", keyword: "protein bar", position: 1, from_day: "2026-11-09", to_day: "2026-11-10", previous_brand: "Peakfuel", current_brand: "Brawn", previous_attempt_id: 10, current_attempt_id: 11 }], slot_share_delta: .5, evidence: ref };

function mockFetch() {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (init?.method === "POST") return new Response(JSON.stringify({ status: "answered", answer: "Organic presence is 0.0%.", scope: dashboard.scope, intent: { intent: "presence", period: "selected", start: null, end: null, city_mode: "inherit", stores_mode: "inherit", keywords_mode: "inherit", city: null, stores: [], keywords: [], depth: "first_screen", channel: "organic", grouping: "overall", metric: "presence", clarification: null }, results: [{ group: "overall", scope: dashboard.scope, coverage, visibility: { organic: channel(0), sponsored: channel(.5) }, comparison: { ...dashboard.comparison, organic: { slot_share_delta: -.2, presence_delta: -.1 } }, losses: [askLoss], stock: dashboard.stock, competitor_movement: [askCompetitor], total_rows: 2, truncated: true }], evidence: [], source_attempt_ids: [11], source_attempts_total: 3, formulas: {}, warnings: [] }), { status: 200, headers: { "content-type": "application/json" } });
    if (url.includes("/api/evidence")) { const offset = Number(new URL(url, "http://localhost").searchParams.get("offset") ?? 0); return new Response(JSON.stringify({ scope: dashboard.scope, query: { ...ref, rows: [{ status: offset ? "complete" : "partial", offset }], total_rows: 101, offset, limit: 100, next_offset: offset ? null : 100 }, warnings: [] }), { status: 200, headers: { "content-type": "application/json" } }); }
    if (url.includes("city=Pune")) return new Response(JSON.stringify({ error: { message: "Dates are unavailable for Pune." } }), { status: 422, headers: { "content-type": "application/json" } });
    return new Response(JSON.stringify(dashboard), { status: 200, headers: { "content-type": "application/json" } });
  });
}

describe("Peakfuel morning page", () => {
  beforeEach(() => { vi.restoreAllMocks(); mockFetch(); });

  it("renders a meaningful loading state before the database response", async () => {
    let resolve: ((value: Response) => void) | undefined;
    vi.restoreAllMocks();
    vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise((done) => { resolve = done; }));
    render(<App />);
    expect(screen.getByText(/reading the latest saved shelf data/i)).toBeInTheDocument();
    resolve?.(new Response(JSON.stringify(dashboard), { status: 200 }));
  });

  it("keeps null ratios unmeasured and shows partial coverage text", async () => {
    render(<App />);
    expect(await screen.findByText(/morning read is unmeasured/i)).toBeInTheDocument();
    expect(screen.getAllByText(/unmeasured/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("undefined").length).toBeGreaterThan(0);
    expect(screen.getByRole("status", { name: "Report status" })).toHaveTextContent(/partial searches retain first-screen evidence/i);
    expect(screen.getByText("unknown")).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Report status" })).toHaveTextContent(/partial searches retain first-screen evidence/i);
    expect(screen.getByText("no eligible data")).toBeInTheDocument();
  });

  it("opens exact evidence rows from the shared drawer", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: /inspect cells query/i }));
    expect(await screen.findByRole("dialog")).toHaveTextContent(/SELECT \* FROM cells/i);
    await user.click(screen.getByRole("button", { name: /load rows/i }));
    expect(within(screen.getByRole("dialog")).getByText("partial")).toBeInTheDocument();
  });

  it("paginates evidence with the returned offset and keeps the selected query", async () => {
    const user = userEvent.setup();
    render(<App />);
    const trigger = await screen.findByRole("button", { name: /inspect cells query/i });
    await user.click(trigger);
    await user.click(screen.getByRole("button", { name: /load rows/i }));
    await user.click(await screen.findByRole("button", { name: /load next page/i }));
    const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
    expect(calls.some((call) => call.includes("query_id=cells") && call.includes("offset=100"))).toBe(true);
  });

  it("freezes evidence to the source scope and restores focus on Escape", async () => {
    const user = userEvent.setup();
    render(<App />);
    const trigger = await screen.findByRole("button", { name: /inspect cells query/i });
    await user.click(trigger);
    expect(screen.getByRole("button", { name: /close evidence/i })).toHaveFocus();
    await user.selectOptions(screen.getByRole("combobox", { name: "City" }), "Pune");
    await user.click(screen.getByRole("button", { name: /load rows/i }));
    const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
    expect(calls.some((call) => call.includes("/api/evidence") && call.includes("start=2026-11-09") && !call.includes("city=Pune"))).toBe(true);
    await user.click(screen.getByRole("button", { name: /close evidence/i }));
    await user.click(trigger);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("posts the ask-box question and renders the deterministic answer", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.type(await screen.findByLabelText("Question"), "What was organic presence?");
    await user.click(screen.getByRole("button", { name: /^ask/i }));
    expect(await screen.findByText(/organic presence is 0.0%/i)).toBeInTheDocument();
    expect(screen.getByText(/source attempts: 1 included of 3/i)).toBeInTheDocument();
    expect(screen.getByText(/2 source rows/i)).toBeInTheDocument();
    expect(screen.getByText(/some result lists are truncated/i)).toBeInTheDocument();
    expect(screen.getByText("Brawn")).toBeInTheDocument();
    expect(screen.getAllByText("3,200").length).toBeGreaterThan(0);
    expect(screen.getByText(/-10.0 pts organic presence/i)).toBeInTheDocument();
    expect(screen.getByText(/Loss records \(1\+?\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Stock records \(1\+?\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Competitor records \(1\+?\)/i)).toBeInTheDocument();
    expect(screen.getByText("Answer ready with source numbers.")).toBeInTheDocument();
    expect(globalThis.fetch).toHaveBeenCalledWith("/api/ask", expect.objectContaining({ method: "POST" }));
  });

  it("does not invent eligibility for comparison records without a matched cohort", async () => {
    const user = userEvent.setup();
    const nullLoss = { ...askLoss, previous: ratio(null, 0, 0), current: ratio(null, 0, 0) };
    const nullCompetitor = { ...askCompetitor, previous: ratio(null, 0, 0), current: ratio(null, 0, 0) };
    vi.restoreAllMocks();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (init?.method === "POST") return new Response(JSON.stringify({ status: "answered", answer: "Comparison records", scope: dashboard.scope, intent: null, results: [
        { group: "unmatched", scope: dashboard.scope, coverage, visibility: null, comparison: null, losses: [nullLoss], stock: null, competitor_movement: [nullCompetitor], total_rows: 1, truncated: false },
        { group: "matched", scope: dashboard.scope, coverage, visibility: null, comparison: { ...dashboard.comparison, matched_cells: 2 }, losses: [nullLoss], stock: null, competitor_movement: [nullCompetitor], total_rows: 1, truncated: false },
      ], evidence: [], source_attempt_ids: [], source_attempts_total: 0, formulas: {}, warnings: [] }), { status: 200, headers: { "content-type": "application/json" } });
      return new Response(JSON.stringify(dashboard), { status: 200, headers: { "content-type": "application/json" } });
    });
    render(<App />);
    await user.type(await screen.findByRole("textbox", { name: "Question" }), "Show comparison records");
    await user.click(screen.getByRole("button", { name: /^ask/i }));
    expect(await screen.findByText("unmatched")).toBeInTheDocument();
    expect(screen.getAllByText(/unmeasured \(0 \/ 0\)/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/undefined \(0 \/ 0\)/i).length).toBeGreaterThan(0);
  });

  it("clears incompatible stores and reports a failed refresh without hiding the saved scope", async () => {
    const user = userEvent.setup();
    render(<App />);
    const stores = await screen.findByRole("listbox", { name: "Stores" });
    await user.selectOptions(stores, "S01");
    await user.selectOptions(screen.getByRole("combobox", { name: "City" }), "Pune");
    await waitFor(() => expect(screen.getByRole("status", { name: "Report status" })).toHaveTextContent(/showing saved scope/i));
    await user.type(screen.getByRole("textbox", { name: "Question" }), "What changed?");
    expect(screen.getByRole("button", { name: /^ask/i })).toBeDisabled();
    const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
    expect(calls.some((call) => call.includes("city=Pune") && !call.includes("stores=S01"))).toBe(true);
  });

  it("pauses Ask during a pending refresh so it cannot submit mixed filters", async () => {
    const user = userEvent.setup();
    let releaseRefresh: ((response: Response) => void) | undefined;
    vi.restoreAllMocks();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (init?.method === "POST") throw new Error("Ask must remain disabled during refresh");
      if (String(input).includes("depth=full_search")) return new Promise((resolve) => { releaseRefresh = resolve; });
      return new Response(JSON.stringify(dashboard), { status: 200, headers: { "content-type": "application/json" } });
    });
    render(<App />);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Depth" }), "full_search");
    await user.type(screen.getByRole("textbox", { name: "Question" }), "What changed?");
    expect(screen.getByRole("button", { name: /^ask/i })).toBeDisabled();
    expect(vi.mocked(globalThis.fetch).mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
    releaseRefresh?.(new Response(JSON.stringify(dashboard), { status: 200, headers: { "content-type": "application/json" } }));
  });

  it("shows a meaningful API error instead of inventing a fallback", async () => {
    vi.restoreAllMocks();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ error: { message: "Set PEAKFUEL_DB to an initialized database." } }), { status: 503 }));
    render(<App />);
    await waitFor(() => expect(screen.getByRole("heading", { name: /peakfuel data is not ready/i })).toBeInTheDocument());
    expect(screen.getByText(/set peakfuel_db/i)).toBeInTheDocument();
  });
});
