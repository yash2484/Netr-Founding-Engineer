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
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function mockFetch(data: unknown = dashboard) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (init?.method === "POST") return json({ status: "answered", answer: "Organic presence is 0.0%.", scope: dashboard.scope, intent: { intent: "presence", period: "selected", start: null, end: null, city_mode: "inherit", stores_mode: "inherit", keywords_mode: "inherit", city: null, stores: [], keywords: [], depth: "first_screen", channel: "organic", grouping: "overall", metric: "presence", clarification: null }, results: [{ group: "overall", scope: dashboard.scope, coverage, visibility: { organic: channel(0), sponsored: channel(.5) }, comparison: { ...dashboard.comparison, organic: { slot_share_delta: -.2, presence_delta: -.1 } }, losses: [askLoss], stock: dashboard.stock, competitor_movement: [askCompetitor], total_rows: 2, truncated: true }], evidence: [], source_attempt_ids: [11], source_attempts_total: 3, formulas: {}, warnings: [] });
    if (url.includes("/api/evidence")) { const offset = Number(new URL(url, "http://localhost").searchParams.get("offset") ?? 0); return json({ scope: dashboard.scope, query: { ...ref, rows: [{ status: offset ? "complete" : "partial", offset }], total_rows: 101, offset, limit: 100, next_offset: offset ? null : 100 }, warnings: [] }); }
    if (url.includes("city=Pune")) return json({ error: { message: "Dates are unavailable for Pune." } }, 422);
    return json(data);
  });
}

async function goTo(user: ReturnType<typeof userEvent.setup>, page: string) {
  await user.click(await screen.findByRole("link", { name: new RegExp(`^${page}`, "i") }));
}

async function openAsk(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: /ask a question/i }));
}

describe("Peakfuel morning dashboard", () => {
  beforeEach(() => { vi.restoreAllMocks(); window.location.hash = ""; window.localStorage.clear(); mockFetch(); });

  it("renders a meaningful loading state before the database response", async () => {
    let resolve: ((value: Response) => void) | undefined;
    vi.restoreAllMocks();
    vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise((done) => { resolve = done; }));
    render(<App />);
    expect(screen.getByText(/reading the latest saved shelf data/i)).toBeInTheDocument();
    resolve?.(new Response(JSON.stringify(dashboard), { status: 200 }));
  });

  it("keeps null ratios unmeasured, gaps unplotted and unknown stock unknown across pages", async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: /morning read is unmeasured/i })).toBeInTheDocument();
    expect(screen.getAllByText(/unmeasured/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("undefined").length).toBeGreaterThan(0);
    expect(screen.getByRole("status", { name: "Report status" })).toHaveTextContent(/partial searches retain first-screen evidence/i);
    expect(screen.getByText(/no comparable endpoint cohort in this scope, so losses are unmeasured/i)).toBeInTheDocument();
    await goTo(user, "Visibility");
    expect(screen.getAllByText("no eligible data").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("img", { name: /measured on 1 of 2 days/i }).length).toBe(2);
    await goTo(user, "Stock");
    expect(screen.getAllByText("unknown").length).toBeGreaterThan(0);
    expect(screen.getByText("No accepted observation")).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Report status" })).toHaveTextContent(/partial searches retain first-screen evidence/i);
  });

  it("navigates pages from the sidebar with bookmarkable hashes", async () => {
    const user = userEvent.setup();
    render(<App />);
    await goTo(user, "Shelf moves");
    expect(screen.getByRole("heading", { level: 1, name: "Shelf moves" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^shelf moves/i })).toHaveAttribute("aria-current", "page");
    expect(window.location.hash).toBe("#/moves");
    expect(screen.getByText(/no comparable endpoint cohort in this scope, so losses are unmeasured/i)).toBeInTheDocument();
    await goTo(user, "Data trust");
    expect(screen.getByRole("heading", { level: 1, name: "Data trust" })).toHaveFocus();
    expect(screen.getByText(/no accepted page 1/i)).toBeInTheDocument();
  });

  it("opens exact evidence rows from the shared drawer", async () => {
    const user = userEvent.setup();
    render(<App />);
    await goTo(user, "Data trust");
    await user.click(screen.getByRole("button", { name: /inspect cells query/i }));
    expect(await screen.findByRole("dialog")).toHaveTextContent(/SELECT \* FROM cells/i);
    await user.click(screen.getByRole("button", { name: /load rows/i }));
    expect(within(screen.getByRole("dialog")).getByText("partial")).toBeInTheDocument();
  });

  it("paginates evidence with the returned offset and keeps the selected query", async () => {
    const user = userEvent.setup();
    render(<App />);
    await goTo(user, "Data trust");
    await user.click(screen.getByRole("button", { name: /inspect cells query/i }));
    await user.click(screen.getByRole("button", { name: /load rows/i }));
    await user.click(await screen.findByRole("button", { name: /load next page/i }));
    const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
    expect(calls.some((call) => call.includes("query_id=cells") && call.includes("offset=100"))).toBe(true);
  });

  it("freezes evidence to the source scope and restores focus on Escape", async () => {
    const user = userEvent.setup();
    render(<App />);
    await goTo(user, "Data trust");
    const trigger = screen.getByRole("button", { name: /inspect cells query/i });
    await user.click(trigger);
    expect(screen.getByRole("button", { name: /close evidence/i })).toHaveFocus();
    await user.click(screen.getByRole("radio", { name: "Pune" }));
    await user.click(screen.getByRole("button", { name: /load rows/i }));
    const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
    expect(calls.some((call) => call.includes("/api/evidence") && call.includes("start=2026-11-09") && !call.includes("city=Pune"))).toBe(true);
    await user.click(screen.getByRole("button", { name: /close evidence/i }));
    await user.click(trigger);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

   it("posts the ask-box question from the side panel and renders the deterministic answer", async () => {
     const user = userEvent.setup();
     render(<App />);
     await openAsk(user);
     expect(screen.getByRole("textbox", { name: "Your question" })).toHaveFocus();
     await user.type(screen.getByRole("textbox", { name: "Your question" }), "What was organic presence?");
     await user.click(screen.getByRole("button", { name: "Ask" }));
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
     await goTo(user, "Stock");
     expect(screen.getByText(/organic presence is 0.0%/i)).toBeInTheDocument();
   });

   it("opens Ask with the slash shortcut and closes it with Escape", async () => {
     const user = userEvent.setup();
     render(<App />);
     await screen.findByRole("heading", { level: 1 });
     await user.keyboard("/");
     expect(screen.getByRole("textbox", { name: "Your question" })).toHaveFocus();
     await user.keyboard("{Escape}");
     expect(screen.queryByRole("textbox", { name: "Your question" })).not.toBeInTheDocument();
     expect(screen.getByRole("button", { name: /ask a question/i })).toHaveAttribute("aria-expanded", "false");
   });

   it("does not invent eligibility for comparison records without a matched cohort", async () => {
     const user = userEvent.setup();
     const nullLoss = { ...askLoss, previous: ratio(null, 0, 0), current: ratio(null, 0, 0) };
     const nullCompetitor = { ...askCompetitor, previous: ratio(null, 0, 0), current: ratio(null, 0, 0) };
     vi.restoreAllMocks();
     vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
       if (init?.method === "POST") return json({ status: "answered", answer: "Comparison records", scope: dashboard.scope, intent: null, results: [
         { group: "unmatched", scope: dashboard.scope, coverage, visibility: null, comparison: null, losses: [nullLoss], stock: null, competitor_movement: [nullCompetitor], total_rows: 1, truncated: false },
         { group: "matched", scope: dashboard.scope, coverage, visibility: null, comparison: { ...dashboard.comparison, matched_cells: 2 }, losses: [nullLoss], stock: null, competitor_movement: [nullCompetitor], total_rows: 1, truncated: false },
       ], evidence: [], source_attempt_ids: [], source_attempts_total: 0, formulas: {}, warnings: [] });
       return json(dashboard);
     });
     render(<App />);
     await openAsk(user);
     await user.type(screen.getByRole("textbox", { name: "Your question" }), "Show comparison records");
     await user.click(screen.getByRole("button", { name: "Ask" }));
     expect(await screen.findByText("unmatched")).toBeInTheDocument();
     expect(screen.getAllByText(/unmeasured \(0 \/ 0\)/i).length).toBeGreaterThan(0);
     expect(screen.getAllByText(/undefined \(0 \/ 0\)/i).length).toBeGreaterThan(0);
   });

   it("clears incompatible stores and reports a failed refresh without hiding the saved scope", async () => {
     const user = userEvent.setup();
     render(<App />);
     await user.click(await screen.findByRole("button", { name: /^stores/i }));
     await user.click(screen.getByRole("checkbox", { name: /indiranagar/i }));
     await user.click(screen.getByRole("radio", { name: "Pune" }));
     await waitFor(() => expect(screen.getByRole("status", { name: "Report status" })).toHaveTextContent(/showing saved scope/i));
     await openAsk(user);
     await user.type(screen.getByRole("textbox", { name: "Your question" }), "What changed?");
     expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
     const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
     expect(calls.some((call) => call.includes("stores=S01") && !call.includes("city=Pune"))).toBe(true);
     expect(calls.some((call) => call.includes("city=Pune") && !call.includes("stores=S01"))).toBe(true);
   });

   it("pauses Ask during a pending refresh so it cannot submit mixed filters", async () => {
     const user = userEvent.setup();
     let releaseRefresh: ((response: Response) => void) | undefined;
     vi.restoreAllMocks();
     vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
       if (init?.method === "POST") throw new Error("Ask must remain disabled during refresh");
       if (String(input).includes("depth=full_search")) return new Promise((resolve) => { releaseRefresh = resolve; });
       return json(dashboard);
     });
     render(<App />);
     await user.click(await screen.findByRole("radio", { name: "Full search" }));
     await openAsk(user);
     await user.type(screen.getByRole("textbox", { name: "Your question" }), "What changed?");
     expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
     expect(screen.getByText(/ask is paused until the displayed report scope is ready/i)).toBeInTheDocument();
     expect(vi.mocked(globalThis.fetch).mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
     releaseRefresh?.(json(dashboard));
   });

  it("applies a date preset anchored to the last collected day", async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("button", { name: "Last 2 days" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "All 2 days" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Last 2 days" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Last 2 days" })).toHaveAttribute("aria-pressed", "true"));
    const calls = vi.mocked(globalThis.fetch).mock.calls.map(([input]) => String(input));
    expect(calls.some((call) => call.includes("start=2026-11-09") && call.includes("end=2026-11-10"))).toBe(true);
  });

  it("collapses the sidebar and remembers the choice", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "Collapse sidebar" }));
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem("peakfuel.sidebar.collapsed")).toBe("1");
    expect(screen.getByRole("link", { name: /^stock/i })).toBeInTheDocument();
  });

  it("drills from a stock heatmap cell into its products without counting unknown as out of stock", async () => {
    const user = userEvent.setup();
    vi.restoreAllMocks();
    mockFetch({ ...dashboard, stock: [
      ...dashboard.stock,
      { store_id: "S01", day: "2026-11-10", product_id: "P2", title: "Peakfuel shake", state: "out_of_stock" as const, observations: [] },
      { store_id: "S01", day: "2026-11-09", product_id: "P3", title: "Peakfuel oats", state: "out_of_stock" as const, observations: [] },
    ] });
    render(<App />);
    await goTo(user, "Stock");
    await user.click(screen.getByRole("button", { name: /indiranagar, 10 nov: 1 out of stock, 0 conflict, 1 unknown/i }));
    expect(screen.getByText("1 matching product-days")).toBeInTheDocument();
    expect(screen.getByText("Peakfuel shake")).toBeInTheDocument();
    expect(screen.queryByText("Peakfuel oats")).not.toBeInTheDocument();
  });

  it("shows a meaningful API error instead of inventing a fallback", async () => {
    vi.restoreAllMocks();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ error: { message: "Set PEAKFUEL_DB to an initialized database." } }), { status: 503 }));
    render(<App />);
    await waitFor(() => expect(screen.getByRole("heading", { name: /peakfuel data is not ready/i })).toBeInTheDocument());
    expect(screen.getByText(/set peakfuel_db/i)).toBeInTheDocument();
  });
});
