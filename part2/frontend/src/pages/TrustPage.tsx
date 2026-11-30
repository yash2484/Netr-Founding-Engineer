import { cellStateOrder } from "../analysis";
import { StateColumns } from "../components/charts";
import { EvidenceButton, PageHeader, StateBadge } from "../components/common";
import { dateLabel, percent, stateLabel } from "../format";
import type { CellState, Dashboard, QueryRef } from "../types";

const definitions: Record<CellState, string> = {
  complete: "Every required page was fetched and the totals agree.",
  soft_fail_resolved: "An empty reply without a total came back filled on retry. Counted as valid.",
  genuine_empty: "The search returned a valid empty result (total 0). Presence is zero; slot share is undefined.",
  partial: "Page 1 was accepted but a later page was not. It counts for first-screen metrics and is excluded from full search.",
  missing: "No accepted page 1. The cell is unmeasured, never zero.",
};

export function TrustPage({ dashboard, onEvidence }: { dashboard: Dashboard; onEvidence: (reference: QueryRef) => void }) {
  const { coverage, scope } = dashboard;
  const firstScreen = scope.depth === "first_screen";
  return (
    <>
      <PageHeader headingId="page-title" title="Data trust" lede="What the numbers on the other pages can support for this scope, and where they come from." />
      <div className="stat-row" role="list" aria-label="Coverage summary">
        <div role="listitem" className="stat"><b>{coverage.expected}</b><span>expected store-keyword-day cells</span></div>
        <div role="listitem" className="stat"><b>{coverage.first_screen_cells}</b><span>first-screen eligible</span></div>
        <div role="listitem" className="stat"><b>{coverage.full_search_cells}</b><span>full-search eligible</span></div>
        <div role="listitem" className="stat"><b>{percent(firstScreen ? coverage.first_screen_weight : coverage.full_search_weight, firstScreen ? coverage.first_screen_cells : coverage.full_search_cells)}</b><span>{firstScreen ? "first-screen" : "full-search"} search volume measured</span></div>
      </div>
      <section className="panel" aria-labelledby="states-title">
        <h2 id="states-title">Cell states by day</h2>
        <p className="section-lede">Each column is one day of searches in this scope. Partial and missing cells are the ones to watch.</p>
        <StateColumns days={dashboard.daily_trend.map((day) => ({ day: day.day, states: day.coverage.states, expected: day.coverage.expected }))} />
        <details className="table-toggle">
          <summary>Show as a table</summary>
          <div className="table-scroll">
            <table>
              <thead><tr><th scope="col">Day</th>{cellStateOrder.map((state) => <th scope="col" key={state}>{stateLabel(state)}</th>)}<th scope="col">Expected</th></tr></thead>
              <tbody>{dashboard.daily_trend.map((day) => <tr key={day.day}><th scope="row">{dateLabel(day.day)}</th>{cellStateOrder.map((state) => <td className="num" key={state}>{day.coverage.states[state] ?? 0}</td>)}<td className="num">{day.coverage.expected}</td></tr>)}</tbody>
            </table>
          </div>
        </details>
      </section>
      <section className="panel" aria-labelledby="glossary-title">
        <h2 id="glossary-title">What each state means</h2>
        <dl className="glossary">
          {cellStateOrder.map((state) => (
            <div key={state}>
              <dt><StateBadge state={state} /> <b>{coverage.states[state] ?? 0}</b> in scope</dt>
              <dd>{definitions[state]}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section className="panel" aria-labelledby="sources-title">
        <h2 id="sources-title">Source queries</h2>
        <p className="section-lede">Each query is the exact SQL behind this scope. Open one to see its parameters and rows.</p>
        <div className="evidence-list">{dashboard.evidence.map((reference) => <EvidenceButton key={reference.id} reference={reference} onOpen={onEvidence} full />)}</div>
        {Object.keys(dashboard.formulas).length > 0 && (
          <details className="table-toggle">
            <summary>Show metric formulas</summary>
            <dl className="formulas">{Object.entries(dashboard.formulas).map(([name, formula]) => <div key={name}><dt>{stateLabel(name)}</dt><dd><code>{formula}</code></dd></div>)}</dl>
          </details>
        )}
      </section>
    </>
  );
}
