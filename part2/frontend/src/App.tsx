import { useEffect, useRef, useState } from "react";
import { ask, getDashboard, getEvidence } from "./api";
import { coverageLabel, dateLabel, delta, integer, percent, scopeSummary } from "./format";
import type {
  AskResponse,
  Dashboard,
  Filters,
  QueryPage,
  QueryRef,
  Scope,
  Stock,
} from "./types";

const emptyFilters: Filters = { depth: "first_screen", stores: [], keywords: [] };

function ratioTone(value: number | null): "positive" | "warning" | "neutral" {
  if (value === null) return "neutral";
  return value >= 0 ? "positive" : "warning";
}

function Metric({ label, ratio, note, eligibleCells, basis }: { label: string; ratio: Dashboard["visibility"]["organic"]["slot_share"]; note: string; eligibleCells: number; basis: "weighted slots" | "eligible search volume" }) {
  return (
    <div className="metric">
      <span className="metric-label">{label}</span>
      <strong className="metric-value">{percent(ratio, eligibleCells)}</strong>
      <span className="metric-note">{integer(ratio.numerator)} / {integer(ratio.denominator)} {basis} · {note}</span>
    </div>
  );
}

function ScopeControls({ dashboard, filters, onChange }: { dashboard: Dashboard; filters: Filters; onChange: (filters: Filters) => void }) {
  const stores = dashboard.catalogs.stores.filter((store) => !filters.city || store.city === filters.city);
  const set = (key: keyof Filters, value: string | string[] | undefined) => onChange({ ...filters, [key]: value });
  return (
    <section className="scope-bar" aria-label="Report scope">
      <div className="scope-intro"><span className="section-kicker">Scope</span><strong>Morning read</strong><span>{scopeSummary(dashboard.scope)}</span></div>
      <div className="scope-fields">
        <label htmlFor="scope-city">City<select id="scope-city" name="city" value={filters.city ?? ""} onChange={(event) => { const city = event.target.value || undefined; const compatibleStores = city ? new Set(dashboard.catalogs.stores.filter((store) => store.city === city).map((store) => store.store_id)) : null; onChange({ ...filters, city, stores: compatibleStores ? (filters.stores ?? []).filter((store) => compatibleStores.has(store)) : filters.stores }); }}><option value="">All cities</option>{dashboard.catalogs.cities.map((city) => <option key={city}>{city}</option>)}</select></label>
        <label htmlFor="scope-start">From<input id="scope-start" name="start" type="date" min={dashboard.catalogs.dataset_start} max={dashboard.catalogs.dataset_end} value={filters.start ?? ""} onChange={(event) => set("start", event.target.value || undefined)} /></label>
        <label htmlFor="scope-end">To<input id="scope-end" name="end" type="date" min={dashboard.catalogs.dataset_start} max={dashboard.catalogs.dataset_end} value={filters.end ?? ""} onChange={(event) => set("end", event.target.value || undefined)} /></label>
        <label htmlFor="scope-depth">Depth<select id="scope-depth" name="depth" value={filters.depth ?? "first_screen"} onChange={(event) => set("depth", event.target.value as Filters["depth"])}><option value="first_screen">First screen</option><option value="full_search">Full search</option></select></label>
        <label htmlFor="scope-stores">Stores<select id="scope-stores" name="stores" multiple value={filters.stores ?? []} onChange={(event) => set("stores", Array.from(event.target.selectedOptions, (option) => option.value))}>{stores.map((store) => <option key={store.store_id} value={store.store_id}>{store.name}</option>)}</select></label>
        <label htmlFor="scope-keywords">Keywords<select id="scope-keywords" name="keywords" multiple value={filters.keywords ?? []} onChange={(event) => set("keywords", Array.from(event.target.selectedOptions, (option) => option.value))}>{dashboard.catalogs.keywords.map((keyword) => <option key={keyword.keyword}>{keyword.keyword}</option>)}</select></label>
      </div>
    </section>
  );
}

function EvidenceButton({ reference, onOpen }: { reference: QueryRef; onOpen: (reference: QueryRef) => void }) {
  return <button className="text-button" type="button" onClick={() => onOpen(reference)}>Inspect {reference.id} query <span aria-hidden="true">↗</span></button>;
}

function TrendRail({ dashboard }: { dashboard: Dashboard }) {
  const width = 760;
  const height = 190;
  const points = dashboard.daily_trend.map((day, index) => ({ day, x: dashboard.daily_trend.length === 1 ? width / 2 : 34 + index * ((width - 68) / (dashboard.daily_trend.length - 1)), y: day.visibility.organic.presence.value === null ? null : height - 30 - day.visibility.organic.presence.value * 120 }));
  const line = points.reduce<string[]>((segments, point, index) => {
    if (point.y === null) return segments;
    const prior = points[index - 1];
    segments.push(`${prior?.y === null || prior?.y === undefined ? "M" : "L"}${point.x.toFixed(1)},${point.y.toFixed(1)}`);
    return segments;
  }, []).join(" ");
  return (
    <div className="trend-wrap">
      <div className="trend-copy"><span className="section-kicker">Signal / organic presence</span><p>Measured days stay connected. A gap means the API returned no eligible denominator, not a zero.</p></div>
      <svg className="trend-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Organic presence by day">
        {[0, 0.5, 1].map((value) => <line key={value} x1="34" x2={width - 34} y1={height - 30 - value * 120} y2={height - 30 - value * 120} className="chart-grid" />)}
        <path d={line} className="chart-line" />
        {points.map(({ day, x, y }) => <g key={day.day}>{y === null ? <text x={x} y={height - 42} textAnchor="middle" className="chart-gap-label">no eligible data</text> : <circle cx={x} cy={y} r="5" className="chart-dot" />}<text x={x} y={height - 5} textAnchor="middle" className="chart-label">{dateLabel(day.day)}</text></g>)}
        <text x="8" y="45" className="chart-axis">100%</text><text x="8" y={height - 28} className="chart-axis">0%</text>
      </svg>
    </div>
  );
}

function CoverageReport({ dashboard, onEvidence }: { dashboard: Dashboard; onEvidence: (reference: QueryRef) => void }) {
  const states = Object.entries(dashboard.coverage.states);
  return (
    <section className="band coverage-band" aria-labelledby="coverage-title">
      <div className="section-heading"><div><span className="section-kicker">Trust ledger</span><h2 id="coverage-title">What the read can support</h2></div><span className="coverage-total">{dashboard.coverage.expected} expected cells</span></div>
      <div className="coverage-grid"><div><strong>{percent(dashboard.scope.depth === "first_screen" ? dashboard.coverage.first_screen_weight : dashboard.coverage.full_search_weight, dashboard.scope.depth === "first_screen" ? dashboard.coverage.first_screen_cells : dashboard.coverage.full_search_cells)}</strong><span>{dashboard.scope.depth === "first_screen" ? "first-screen weight measured" : "full-search weight measured"}</span></div><div><strong>{dashboard.coverage.first_screen_cells}</strong><span>first-screen eligible</span></div><div><strong>{dashboard.coverage.full_search_cells}</strong><span>full-search eligible</span></div></div>
      <div className="state-list">{states.length ? states.map(([state, count]) => <span className={`state state-${state}`} key={state}><b>{count}</b> {state.replaceAll("_", " ")}</span>) : <span className="state state-missing"><b>0</b> observed states</span>}</div>
      <p className="fine-print">{coverageLabel(dashboard.coverage)}. Missing cells remain unmeasured; partial searches retain first-screen evidence only.</p>
      <div className="evidence-row">{dashboard.evidence.map((reference) => <EvidenceButton key={reference.id} reference={reference} onOpen={onEvidence} />)}</div>
    </section>
  );
}

function StockTable({ stock }: { stock: Stock[] }) {
  const [showAll, setShowAll] = useState(false);
  const ordered = [...stock].sort((a, b) => ({ out_of_stock: 0, conflict: 1, unknown: 2, in_stock: 3 }[a.state] - { out_of_stock: 0, conflict: 1, unknown: 2, in_stock: 3 }[b.state]));
  const visible = showAll ? ordered : ordered.slice(0, 12);
  return <><div className="table-scroll"><table><thead><tr><th scope="col">Product</th><th scope="col">Store</th><th scope="col">Day</th><th scope="col">State</th><th scope="col">Observations</th></tr></thead><tbody>{visible.map((row) => <tr key={`${row.store_id}-${row.day}-${row.product_id}`}><th scope="row">{row.title}<span className="subline">{row.product_id}</span></th><td>{row.store_id}</td><td>{dateLabel(row.day)}</td><td><span className={`state state-${row.state}`}>{row.state.replaceAll("_", " ")}</span></td><td>{row.observations.length ? `${row.observations.length} accepted` : "No accepted observation"}</td></tr>)}</tbody></table></div>{stock.length > 12 && <button className="text-button expand-button" type="button" onClick={() => setShowAll((current) => !current)}>{showAll ? "Show fewer stock states" : `Show all ${stock.length} stock states`}</button>}</>;
}

interface EvidenceSelection {
  reference: QueryRef;
  scope: Scope;
}

function EvidenceDrawer({ selection, page, loading, error, onClose, onLoad }: { selection: EvidenceSelection | null; page: QueryPage | null; loading: boolean; error: string | null; onClose: () => void; onLoad: () => void }) {
  const dialogRef = useRef<HTMLElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!selection) return;
    previousFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeRef.current?.focus();
    return () => previousFocus.current?.focus();
  }, [selection]);
  function handleKeyDown(event: React.KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape") { event.preventDefault(); onClose(); return; }
    if (event.key !== "Tab" || !dialogRef.current) return;
    const focusable = Array.from(dialogRef.current.querySelectorAll<HTMLElement>("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])"));
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
  if (!selection) return null;
  const { reference } = selection;
  return <div className="drawer-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><aside ref={dialogRef} className="evidence-drawer" role="dialog" aria-modal="true" aria-labelledby="evidence-title" tabIndex={-1} onKeyDown={handleKeyDown}><div className="drawer-head"><div><span className="section-kicker">Shared evidence</span><h2 id="evidence-title">{reference.id} query</h2><p className="fine-print">Frozen source scope: {selection.scope.start} to {selection.scope.end} · {selection.scope.depth}</p></div><button ref={closeRef} className="icon-button" type="button" aria-label="Close evidence" onClick={onClose}>×</button></div><dl className="query-meta"><dt>Parameters</dt><dd><code>{JSON.stringify(reference.params)}</code></dd><dt>SQL</dt><dd><code>{reference.sql}</code></dd></dl>{loading && <p role="status" className="drawer-status">Loading exact rows…</p>}{error && <p role="alert" className="error-message">{error}</p>}{page && <><div className="drawer-result-head"><span>{page.total_rows} rows in this snapshot</span><span>{page.offset + 1}–{page.offset + page.rows.length}</span></div><div className="table-scroll compact"><table><thead><tr>{Object.keys(page.rows[0] ?? { result: "" }).map((key) => <th scope="col" key={key}>{key}</th>)}</tr></thead><tbody>{page.rows.map((row, index) => <tr key={index}>{Object.values(row).map((value, valueIndex) => <td key={valueIndex}>{String(value ?? "null")}</td>)}</tr>)}</tbody></table></div>{page.next_offset !== null && <button className="text-button" type="button" onClick={onLoad}>Load next page</button>}</>}{!loading && !page && !error && <div className="drawer-status"><p>The exact query reference is available above.</p><button className="text-button" type="button" onClick={onLoad}>Load rows <span aria-hidden="true">↗</span></button></div>}</aside></div>;
}

function ratioDetail(value: { value: number | null; numerator: number; denominator: number }, eligibleCells: number): string {
  return `${percent(value, eligibleCells)} (${integer(value.numerator)} / ${integer(value.denominator)})`;
}

function AskResultDetails({ result }: { result: AskResponse["results"][number] }) {
  const comparisonEligibleCells = result.comparison?.matched_cells ?? 0;
  return <div className="ask-result-details">
    {result.visibility && <table className="ask-data-table"><caption>Visibility records</caption><thead><tr><th scope="col">Channel</th><th scope="col">Slot share</th><th scope="col">Presence</th><th scope="col">Eligible cells</th></tr></thead><tbody>{(["organic", "sponsored"] as const).map((channel) => <tr key={channel}><th scope="row">{channel}</th><td>{ratioDetail(result.visibility![channel].slot_share, result.visibility![channel].eligible_cells)}</td><td>{ratioDetail(result.visibility![channel].presence, result.visibility![channel].eligible_cells)}</td><td>{result.visibility![channel].eligible_cells}</td></tr>)}</tbody></table>}
    {result.comparison && <table className="ask-data-table"><caption>Comparison deltas</caption><thead><tr><th scope="col">Channel</th><th scope="col">Previous slot share</th><th scope="col">Current slot share</th><th scope="col">Slot delta</th><th scope="col">Presence delta</th></tr></thead><tbody>{(["organic", "sponsored"] as const).map((channel) => <tr key={channel}><th scope="row">{channel}</th><td>{ratioDetail(result.comparison!.previous[channel].slot_share, result.comparison!.previous[channel].eligible_cells)}</td><td>{ratioDetail(result.comparison!.current[channel].slot_share, result.comparison!.current[channel].eligible_cells)}</td><td>{delta(result.comparison![channel].slot_share_delta)}</td><td>{delta(result.comparison![channel].presence_delta)}</td></tr>)}</tbody></table>}
    {result.losses && <details open><summary>Loss records ({result.losses.length}{result.truncated ? "+" : ""})</summary><div className="table-scroll compact"><table className="ask-data-table"><thead><tr><th scope="col">Store</th><th scope="col">Keyword</th><th scope="col">Channel</th><th scope="col">Previous</th><th scope="col">Current</th><th scope="col">Count delta</th><th scope="col">Presence delta</th><th scope="col">Weighted loss</th></tr></thead><tbody>{result.losses.map((loss) => <tr key={`${loss.store_id}-${loss.keyword}-${loss.channel}`}><th scope="row">{loss.store_id}</th><td>{loss.keyword}</td><td>{loss.channel}</td><td>{ratioDetail(loss.previous, comparisonEligibleCells)}</td><td>{ratioDetail(loss.current, comparisonEligibleCells)}</td><td>{loss.count_delta}</td><td>{loss.presence_delta}</td><td>{integer(loss.weighted_slot_loss)}</td></tr>)}</tbody></table></div></details>}
    {result.stock && <details open><summary>Stock records ({result.stock.length}{result.truncated ? "+" : ""})</summary><div className="table-scroll compact"><table className="ask-data-table"><thead><tr><th scope="col">Product</th><th scope="col">Store</th><th scope="col">Day</th><th scope="col">State</th><th scope="col">Accepted observations</th></tr></thead><tbody>{result.stock.map((stock) => <tr key={`${stock.store_id}-${stock.day}-${stock.product_id}`}><th scope="row">{stock.title}<span className="subline">{stock.product_id}</span></th><td>{stock.store_id}</td><td>{dateLabel(stock.day)}</td><td>{stock.state}</td><td>{stock.observations.length}</td></tr>)}</tbody></table></div></details>}
    {result.competitor_movement && <details open><summary>Competitor records ({result.competitor_movement.length}{result.truncated ? "+" : ""})</summary><div className="table-scroll compact"><table className="ask-data-table"><thead><tr><th scope="col">Brand</th><th scope="col">Channel</th><th scope="col">Previous</th><th scope="col">Current</th><th scope="col">Share delta</th><th scope="col">Weighted slot gain</th><th scope="col">Slot changes</th></tr></thead><tbody>{result.competitor_movement.map((competitor) => <tr key={`${competitor.brand}-${competitor.channel}`}><th scope="row">{competitor.brand}</th><td>{competitor.channel}</td><td>{ratioDetail(competitor.previous, comparisonEligibleCells)}</td><td>{ratioDetail(competitor.current, comparisonEligibleCells)}</td><td>{delta(competitor.slot_share_delta)}</td><td>{integer(competitor.weighted_slot_gain)}</td><td>{competitor.slot_changes.length}</td></tr>)}</tbody></table></div></details>}
  </div>;
}

function AskResult({ result }: { result: AskResponse["results"][number] }) {
  return <div className="ask-result-row"><div><strong>{result.group}</strong><span>{result.scope.start} to {result.scope.end} · {result.scope.depth} · {coverageLabel(result.coverage)}</span></div><div className="ask-result-values">{result.visibility && <><span>Organic {percent(result.visibility.organic.presence, result.visibility.organic.eligible_cells)}</span><span>Sponsored {percent(result.visibility.sponsored.presence, result.visibility.sponsored.eligible_cells)}</span></>}{result.comparison && <span>{delta(result.comparison.organic.presence_delta)} organic presence</span>}{result.losses && <span>{result.losses.length} losses{result.truncated ? " · more available" : ""}</span>}{result.stock && <span>{result.stock.length} stock states{result.truncated ? " · more available" : ""}</span>}{result.competitor_movement && <span>{result.competitor_movement.length} competitor movements{result.truncated ? " · more available" : ""}</span>}{result.total_rows !== null && <span>{integer(result.total_rows)} source rows</span>}</div><AskResultDetails result={result} /></div>;
}

function AskBox({ filters, disabled, onEvidence }: { filters: Filters | Scope; disabled: boolean; onEvidence: (page: QueryPage, scope: Scope) => void }) {
  const [question, setQuestion] = useState("");
  const [response, setResponse] = useState<AskResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!question.trim()) return;
    setLoading(true); setError(null);
    try { setResponse(await ask(question.trim(), filters)); } catch (caught) { setResponse(null); setError(caught instanceof Error ? caught.message : "Ask-box unavailable."); } finally { setLoading(false); }
  }
  return <section className="ask-section" aria-labelledby="ask-title"><div><span className="section-kicker">Ask the ledger</span><h2 id="ask-title">Put a question against this scope.</h2><p>The answer is generated from approved analytical operations. Exact SQL and rows stay attached.</p></div><form className="ask-form" onSubmit={submit}><label htmlFor="ask-question">Question</label><textarea id="ask-question" name="question" rows={3} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Where did organic presence fall yesterday?" /><button className="primary-button" type="submit" disabled={disabled || loading || !question.trim()}>{loading ? "Reading…" : "Ask"}<span aria-hidden="true">↗</span></button></form><p className="ask-status" role="status" aria-live="polite">{disabled ? "Ask is paused until the displayed report scope is ready." : loading ? "Reading the approved analytical operations…" : response ? response.status === "answered" ? "Answer ready with source numbers." : "Clarification required before an answer can be computed." : ""}</p>{error && <p className="error-message" role="alert">{error}</p>}{response && <div className={`ask-result ask-${response.status}`}><strong>{response.status === "answered" ? response.answer : "Clarification needed"}</strong>{response.status === "clarification" && <p>{response.answer}</p>}{response.status === "answered" && <><p className="fine-print">Scope: {response.scope.start} to {response.scope.end} · {response.scope.depth} · {scopeSummary(response.scope)}</p>{response.results.map((result) => <AskResult key={`${result.group}-${result.scope.start}-${result.scope.end}`} result={result} />)}<p className="fine-print">Source attempts: {response.source_attempt_ids.length} included of {response.source_attempts_total}. {response.results.some((result) => result.truncated) ? "Some result lists are truncated; narrow the scope for the full list." : "Result lists are complete for this response."}</p></>}{response.warnings.map((warning) => <p className="warning-line" key={warning}>{warning}</p>)}{response.intent && <p className="fine-print">Intent: {response.intent.intent} · {response.intent.metric} · {response.intent.grouping}</p>}{response.evidence.map((page) => <button type="button" className="text-button" key={`${page.id}-${page.offset}`} onClick={() => onEvidence(page, response.scope)}>Inspect {page.id} rows <span aria-hidden="true">↗</span></button>)}</div>}</section>;
}

function LossesSection({ dashboard, hasComparableCohort, onEvidence }: { dashboard: Dashboard; hasComparableCohort: boolean; onEvidence: (reference: QueryRef) => void }) {
  const [showAll, setShowAll] = useState(false);
  const visible = showAll ? dashboard.losses : dashboard.losses.slice(0, 8);
  return <div><div className="section-heading"><div><span className="section-kicker">Attention list</span><h2>Where the shelf moved</h2></div><span className="muted-count">{dashboard.losses.length} changes</span></div>{dashboard.losses.length ? <><div className="loss-list">{visible.map((loss) => <div className="loss-row" key={`${loss.store_id}-${loss.keyword}-${loss.channel}`}><div><strong>{loss.store_id} · {loss.keyword}</strong><span>{loss.channel} · {integer(loss.previous_count)} → {integer(loss.current_count)} target slots</span></div><div className="loss-value">{delta(loss.current.value !== null && loss.previous.value !== null ? loss.current.value - loss.previous.value : null)}</div><EvidenceButton reference={loss.evidence} onOpen={onEvidence} /></div>)}</div>{dashboard.losses.length > 8 && <button className="text-button expand-button" type="button" onClick={() => setShowAll((current) => !current)}>{showAll ? "Show fewer losses" : `Show all ${dashboard.losses.length} losses`}</button>}</> : <p className="empty-note">{hasComparableCohort ? "No matched losses in this scope. That is an observed zero." : "No comparable endpoint cohort in this scope, so losses are unmeasured."}</p>}</div>;
}

function CompetitorSection({ dashboard, onEvidence }: { dashboard: Dashboard; onEvidence: (reference: QueryRef) => void }) {
  const [showAll, setShowAll] = useState(false);
  const visible = showAll ? dashboard.competitor_movement : dashboard.competitor_movement.slice(0, 5);
  return <div><div className="section-heading"><div><span className="section-kicker">Competition</span><h2>Who took the slots</h2></div><span className="muted-count">{dashboard.competitor_movement.length} brands</span></div>{dashboard.competitor_movement.length ? <><div className="competitor-list">{visible.map((competitor) => <div className="competitor-row" key={`${competitor.brand}-${competitor.channel}`}><div><strong>{competitor.brand}</strong><span>{competitor.channel} · {competitor.slot_changes.length} slot changes</span></div><div><b>{delta(competitor.slot_share_delta)}</b><EvidenceButton reference={competitor.evidence} onOpen={onEvidence} /></div></div>)}</div>{dashboard.competitor_movement.length > 5 && <button className="text-button expand-button" type="button" onClick={() => setShowAll((current) => !current)}>{showAll ? "Show fewer competitors" : `Show all ${dashboard.competitor_movement.length} competitors`}</button>}</> : <p className="empty-note">No competitor movement is measurable across the matched cohort.</p>}</div>;
}

export default function App() {
  const [filters, setFilters] = useState<Filters>(emptyFilters);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [drawerSelection, setDrawerSelection] = useState<EvidenceSelection | null>(null);
  const [drawerPage, setDrawerPage] = useState<QueryPage | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerError, setDrawerError] = useState<string | null>(null);
  const [headline, setHeadline] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    getDashboard(filters, controller.signal).then((next) => { setDashboard(next); setHeadline(makeHeadline(next)); }).catch((caught) => { if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : "Dashboard unavailable."); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [filters]);

  function handleFiltersChange(next: Filters) { setLoading(true); setError(null); setFilters(next); }
  function openEvidence(reference: QueryRef | QueryPage, scope: Scope = dashboard?.scope ?? { start: "", end: "", city: null, stores: [], keywords: [], depth: "first_screen" }) { setDrawerSelection({ reference, scope }); setDrawerPage("rows" in reference ? reference : null); setDrawerError(null); }
  async function loadEvidence() { if (!drawerSelection) return; setDrawerLoading(true); setDrawerError(null); try { const response = await getEvidence(drawerSelection.scope, drawerSelection.reference.id, drawerPage?.next_offset ?? 0); setDrawerPage(response.query); } catch (caught) { setDrawerError(caught instanceof Error ? caught.message : "Evidence unavailable."); } finally { setDrawerLoading(false); } }

  if (loading && !dashboard) return <main className="loading-screen"><span className="loading-mark" aria-hidden="true">PF</span><p>Reading the latest saved shelf data…</p></main>;
  if (error && !dashboard) return <main className="loading-screen error-screen"><span className="loading-mark" aria-hidden="true">!</span><h1>Peakfuel data is not ready</h1><p>{error}</p><p className="fine-print">Start the API with an initialized PEAKFUEL_DB, then refresh.</p></main>;
  if (!dashboard) return null;
  const comparison = dashboard.comparison;
  const organicDelta = comparison.organic.presence_delta;
  const sponsoredDelta = comparison.sponsored.presence_delta;
  const comparisonScope = dashboard.comparison.matched_cells > 0;
  return <>
    <header className="site-header"><a className="wordmark" href="/" aria-label="Peakfuel home"><span>PF</span><strong>Peakfuel</strong></a><div className="header-meta"><span>MARKET PULSE</span><span>as of {dateLabel(dashboard.scope.end)}</span></div><button className="header-evidence" type="button" onClick={() => openEvidence(dashboard.evidence[0])}>Evidence <span aria-hidden="true">↗</span></button></header>
    <main className="page-shell"><ScopeControls dashboard={dashboard} filters={filters} onChange={handleFiltersChange} />
      {(loading || error || dashboard.warnings.length > 0) && <div className="read-status" role="status" aria-label="Report status" aria-live="polite">{loading && <span className="status-pending">Updating report for the selected scope…</span>}{error && <span className="error-message">{error} Showing saved scope: {scopeSummary(dashboard.scope)}.</span>}{dashboard.warnings.map((warning) => <span className="warning-line" key={warning}>{warning}</span>)}</div>}
      <section className="hero"><div><span className="section-kicker">{dateLabel(dashboard.scope.start)} — {dateLabel(dashboard.scope.end)} · {dashboard.scope.depth === "first_screen" ? "first screen" : "full search"}</span><h1>{headline}</h1><p className="hero-subtitle">{scopeSummary(dashboard.scope)}. Weighted by monthly search volume, with eligibility kept visible.</p></div><div className="hero-stamp"><span>Read status</span><strong>{dashboard.coverage.states.missing || dashboard.coverage.states.partial ? "Qualified" : "Measured"}</strong><small>{coverageLabel(dashboard.coverage)}</small></div></section>
      <section className="metric-band" aria-label="Visibility metrics"><div className="channel-title"><span className="section-kicker">Visibility</span><h2>Peakfuel in the shelf</h2><p>Organic and sponsored are separate claims. The denominator is observed shelf inventory for eligible cells.</p></div><div className="channel-block organic"><div className="channel-heading"><span>Organic</span><b>{delta(organicDelta)} presence</b></div><Metric label="Slot share" ratio={dashboard.visibility.organic.slot_share} basis="weighted slots" eligibleCells={dashboard.visibility.organic.eligible_cells} note={percent(dashboard.visibility.organic.presence, dashboard.visibility.organic.eligible_cells) + " presence"} /><Metric label="Presence" ratio={dashboard.visibility.organic.presence} basis="eligible search volume" eligibleCells={dashboard.visibility.organic.eligible_cells} note={`${dashboard.visibility.organic.eligible_cells} eligible cells`} /></div><div className="channel-block sponsored"><div className="channel-heading"><span>Sponsored</span><b>{delta(sponsoredDelta)} presence</b></div><Metric label="Slot share" ratio={dashboard.visibility.sponsored.slot_share} basis="weighted slots" eligibleCells={dashboard.visibility.sponsored.eligible_cells} note={percent(dashboard.visibility.sponsored.presence, dashboard.visibility.sponsored.eligible_cells) + " presence"} /><Metric label="Presence" ratio={dashboard.visibility.sponsored.presence} basis="eligible search volume" eligibleCells={dashboard.visibility.sponsored.eligible_cells} note={`${dashboard.visibility.sponsored.eligible_cells} eligible cells`} /></div></section>
      <section className="band trend-band"><div className="section-heading"><div><span className="section-kicker">Across the window</span><h2>Presence without smoothing</h2></div><span className={`delta-tag tone-${ratioTone(organicDelta)}`}>{delta(organicDelta)} vs start</span></div><TrendRail dashboard={dashboard} /></section>
      <section className="two-column band"><LossesSection dashboard={dashboard} hasComparableCohort={comparisonScope} onEvidence={openEvidence} /><CompetitorSection dashboard={dashboard} onEvidence={openEvidence} /></section>
      <section className="band stock-band"><div className="section-heading"><div><span className="section-kicker">Inventory watch</span><h2>Observed stock, with uncertainty intact</h2></div><span className="muted-count">{dashboard.stock.length} product-day states</span></div><StockTable stock={dashboard.stock} /></section>
      <CoverageReport dashboard={dashboard} onEvidence={openEvidence} />
       <AskBox filters={dashboard.scope} disabled={loading || Boolean(error)} onEvidence={openEvidence} />
    </main><footer className="site-footer"><span>Peakfuel morning read</span><span>Numbers are observations on matched cohorts; changes do not prove cause.</span></footer>
    <EvidenceDrawer selection={drawerSelection} page={drawerPage} loading={drawerLoading} error={drawerError} onClose={() => setDrawerSelection(null)} onLoad={loadEvidence} />
  </>;
}

function makeHeadline(dashboard: Dashboard): string {
  const deltaValue = dashboard.comparison.organic.presence_delta;
  if (deltaValue === null) return "The morning read is unmeasured at the comparison edge.";
  if (deltaValue < 0) return `Organic presence softened ${(Math.abs(deltaValue) * 100).toFixed(1)} points.`;
  if (deltaValue > 0) return `Organic presence gained ${(deltaValue * 100).toFixed(1)} points.`;
  return "Organic presence held steady across the matched shelf.";
}
