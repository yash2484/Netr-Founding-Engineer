import { useEffect, useRef, useState } from "react";
import { outOfStockByStore } from "./analysis";
import { getDashboard, getEvidence } from "./api";
import { AskPanel } from "./components/AskPanel";
import { EvidenceDrawer, type EvidenceSelection } from "./components/EvidenceDrawer";
import { ScopeBar } from "./components/ScopeBar";
import { Sidebar, type NavBadge } from "./components/Sidebar";
import { dateLabel, scopeSummary } from "./format";
import { MovesPage } from "./pages/MovesPage";
import { StockPage } from "./pages/StockPage";
import { TodayPage } from "./pages/TodayPage";
import { TrustPage } from "./pages/TrustPage";
import { VisibilityPage } from "./pages/VisibilityPage";
import { useHashPage, type PageId } from "./routes";
import type { Dashboard, Filters, QueryPage, QueryRef, Scope } from "./types";

const emptyFilters: Filters = { depth: "first_screen", stores: [], keywords: [] };
const COLLAPSE_KEY = "peakfuel.sidebar.collapsed";

function readCollapsed(): boolean {
  try { return window.localStorage.getItem(COLLAPSE_KEY) === "1"; } catch { return false; }
}

const nonTextInputs = new Set(["checkbox", "radio", "button", "submit", "reset"]);

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target instanceof HTMLInputElement) return !nonTextInputs.has(target.type);
  return target.isContentEditable || target.tagName === "TEXTAREA" || target.tagName === "SELECT";
}

function navBadges(dashboard: Dashboard): Partial<Record<PageId, NavBadge>> {
  const badges: Partial<Record<PageId, NavBadge>> = {};
  if (dashboard.losses.length) badges.moves = { text: String(dashboard.losses.length), tone: "caution", label: `${dashboard.losses.length} shelf losses` };
  const outOfStock = outOfStockByStore(dashboard.stock, dashboard.scope.end).reduce((sum, row) => sum + row.count, 0);
  if (outOfStock) badges.stock = { text: String(outOfStock), tone: "alert", label: `${outOfStock} out of stock on ${dateLabel(dashboard.scope.end)}` };
  const qualified = (dashboard.coverage.states.partial ?? 0) + (dashboard.coverage.states.missing ?? 0);
  if (qualified) badges.trust = { text: String(qualified), tone: "caution", label: `${qualified} partial or missing cells` };
  return badges;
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
  const [page, navigate] = useHashPage();
  const [askOpen, setAskOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const mainRef = useRef<HTMLElement>(null);
  const firstPage = useRef(true);

  useEffect(() => {
    const controller = new AbortController();
    getDashboard(filters, controller.signal)
      .then((next) => { setDashboard(next); })
      .catch((caught) => { if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : "Dashboard unavailable."); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [filters]);

  useEffect(() => {
    try { window.localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0"); } catch { /* storage unavailable: keep the in-memory choice */ }
  }, [collapsed]);

  useEffect(() => {
    if (firstPage.current) { firstPage.current = false; return; }
    window.scrollTo?.({ top: 0 });
    document.getElementById("page-title")?.focus({ preventScroll: true });
  }, [page]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (drawerSelection || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === "Escape" && askOpen) { setAskOpen(false); return; }
      if (event.key !== "/" || isTyping(event.target)) return;
      event.preventDefault();
      setAskOpen(true);
      document.getElementById("ask-question")?.focus();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerSelection, askOpen]);

  function goTo(next: PageId) {
    // On a phone the Ask panel covers the page, so choosing a page means the user wants to see it.
    if (window.matchMedia?.("(max-width: 860px)").matches) setAskOpen(false);
    navigate(next);
  }

  function handleFiltersChange(next: Filters) { setLoading(true); setError(null); setFilters(next); }
  function openEvidence(reference: QueryRef | QueryPage, scope: Scope = dashboard?.scope ?? { start: "", end: "", city: null, stores: [], keywords: [], depth: "first_screen" }) {
    setDrawerSelection({ reference, scope });
    setDrawerPage("rows" in reference ? reference : null);
    setDrawerError(null);
  }
  async function loadEvidence() {
    if (!drawerSelection) return;
    setDrawerLoading(true); setDrawerError(null);
    try { const response = await getEvidence(drawerSelection.scope, drawerSelection.reference.id, drawerPage?.next_offset ?? 0); setDrawerPage(response.query); }
    catch (caught) { setDrawerError(caught instanceof Error ? caught.message : "Evidence unavailable."); }
    finally { setDrawerLoading(false); }
  }

  if (loading && !dashboard) return <main className="loading-screen"><span className="loading-mark" aria-hidden="true">PF</span><p>Reading the latest saved shelf data…</p></main>;
  if (error && !dashboard) return <main className="loading-screen error-screen"><span className="loading-mark" aria-hidden="true">!</span><h1>Peakfuel data is not ready</h1><p>{error}</p><p className="fine-print">Start the API with an initialized PEAKFUEL_DB, then refresh.</p></main>;
  if (!dashboard) return null;

  const content = {
    today: <TodayPage dashboard={dashboard} onEvidence={openEvidence} onNavigate={goTo} />,
    visibility: <VisibilityPage dashboard={dashboard} onEvidence={openEvidence} />,
    moves: <MovesPage dashboard={dashboard} onEvidence={openEvidence} />,
    stock: <StockPage dashboard={dashboard} />,
    trust: <TrustPage dashboard={dashboard} onEvidence={openEvidence} />,
  }[page];

  return (
    <div className={`app-shell${collapsed ? " nav-collapsed" : ""}${askOpen ? " ask-open" : ""}`}>
      <a className="skip-link" href="#main" onClick={(event) => { event.preventDefault(); mainRef.current?.focus(); }}>Skip to report</a>
      <Sidebar page={page} collapsed={collapsed} askOpen={askOpen} badges={navBadges(dashboard)} onNavigate={goTo} onToggleCollapsed={() => setCollapsed((current) => !current)} onToggleAsk={() => setAskOpen((current) => !current)} />
      <div className="workspace">
        <ScopeBar dashboard={dashboard} filters={filters} onChange={handleFiltersChange} />
        {(loading || error || dashboard.warnings.length > 0) && (
          <div className="read-status" role="status" aria-label="Report status" aria-live="polite">
            {loading && <span className="status-pending">Updating report for the selected scope…</span>}
            {error && <span className="error-message">{error} Showing saved scope: {scopeSummary(dashboard.scope)}.</span>}
            {dashboard.warnings.map((warning) => <span className="warning-line" key={warning}>{warning}</span>)}
          </div>
        )}
        <main id="main" ref={mainRef} tabIndex={-1} className="page" key={page}>{content}</main>
        <footer className="site-footer">Numbers are observations on matched cohorts. A change does not prove its cause.</footer>
      </div>
      <AskPanel open={askOpen} scope={dashboard.scope} disabled={loading || Boolean(error)} onClose={() => setAskOpen(false)} onEvidence={openEvidence} />
      <EvidenceDrawer selection={drawerSelection} page={drawerPage} loading={drawerLoading} error={drawerError} onClose={() => setDrawerSelection(null)} onLoad={loadEvidence} />
    </div>
  );
}
