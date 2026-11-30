import { useEffect, useRef, useState } from "react";
import { ask } from "../api";
import { coverageLabel, dateLabel, dateRangeLabel, delta, depthLabel, integer, percent, scopeSummary } from "../format";
import type { AnswerResult, AskResponse, QueryPage, Ratio, Scope } from "../types";
import { Icon } from "./Icon";

const suggestions = [
  "Where did organic presence fall?",
  "Which competitors gained sponsored slots?",
  "Which Peakfuel products are out of stock?",
];

function ratioDetail(value: Ratio, eligibleCells: number): string {
  return `${percent(value, eligibleCells)} (${integer(value.numerator)} / ${integer(value.denominator)})`;
}

function AskResultDetails({ result }: { result: AnswerResult }) {
  const comparisonEligibleCells = result.comparison?.matched_cells ?? 0;
  const visibility = result.visibility;
  const comparison = result.comparison;
  return (
    <div className="ask-result-details">
      {visibility && (
        <details open><summary>Visibility records</summary><div className="table-scroll compact"><table className="ask-data-table">
          <thead><tr><th scope="col">Channel</th><th scope="col">Slot share</th><th scope="col">Presence</th><th scope="col">Eligible cells</th></tr></thead>
          <tbody>{(["organic", "sponsored"] as const).map((channel) => <tr key={channel}><th scope="row">{channel}</th><td>{ratioDetail(visibility[channel].slot_share, visibility[channel].eligible_cells)}</td><td>{ratioDetail(visibility[channel].presence, visibility[channel].eligible_cells)}</td><td>{visibility[channel].eligible_cells}</td></tr>)}</tbody>
        </table></div></details>
      )}
      {comparison && (
        <details open><summary>Comparison deltas</summary><div className="table-scroll compact"><table className="ask-data-table">
          <thead><tr><th scope="col">Channel</th><th scope="col">Previous slot share</th><th scope="col">Current slot share</th><th scope="col">Slot delta</th><th scope="col">Presence delta</th></tr></thead>
          <tbody>{(["organic", "sponsored"] as const).map((channel) => <tr key={channel}><th scope="row">{channel}</th><td>{ratioDetail(comparison.previous[channel].slot_share, comparison.previous[channel].eligible_cells)}</td><td>{ratioDetail(comparison.current[channel].slot_share, comparison.current[channel].eligible_cells)}</td><td>{delta(comparison[channel].slot_share_delta)}</td><td>{delta(comparison[channel].presence_delta)}</td></tr>)}</tbody>
        </table></div></details>
      )}
      {result.losses && (
        <details open><summary>Loss records ({result.losses.length}{result.truncated ? "+" : ""})</summary><div className="table-scroll compact"><table className="ask-data-table">
          <thead><tr><th scope="col">Store</th><th scope="col">Keyword</th><th scope="col">Channel</th><th scope="col">Previous</th><th scope="col">Current</th><th scope="col">Count delta</th><th scope="col">Presence delta</th><th scope="col">Weighted loss</th></tr></thead>
          <tbody>{result.losses.map((loss) => <tr key={`${loss.store_id}-${loss.keyword}-${loss.channel}`}><th scope="row">{loss.store_id}</th><td>{loss.keyword}</td><td>{loss.channel}</td><td>{ratioDetail(loss.previous, comparisonEligibleCells)}</td><td>{ratioDetail(loss.current, comparisonEligibleCells)}</td><td>{loss.count_delta}</td><td>{loss.presence_delta}</td><td>{integer(loss.weighted_slot_loss)}</td></tr>)}</tbody>
        </table></div></details>
      )}
      {result.stock && (
        <details open><summary>Stock records ({result.stock.length}{result.truncated ? "+" : ""})</summary><div className="table-scroll compact"><table className="ask-data-table">
          <thead><tr><th scope="col">Product</th><th scope="col">Store</th><th scope="col">Day</th><th scope="col">State</th><th scope="col">Accepted observations</th></tr></thead>
          <tbody>{result.stock.map((stock) => <tr key={`${stock.store_id}-${stock.day}-${stock.product_id}`}><th scope="row">{stock.title}<span className="subline">{stock.product_id}</span></th><td>{stock.store_id}</td><td>{dateLabel(stock.day)}</td><td>{stock.state}</td><td>{stock.observations.length}</td></tr>)}</tbody>
        </table></div></details>
      )}
      {result.competitor_movement && (
        <details open><summary>Competitor records ({result.competitor_movement.length}{result.truncated ? "+" : ""})</summary><div className="table-scroll compact"><table className="ask-data-table">
          <thead><tr><th scope="col">Brand</th><th scope="col">Channel</th><th scope="col">Previous</th><th scope="col">Current</th><th scope="col">Share delta</th><th scope="col">Weighted slot gain</th><th scope="col">Slot changes</th></tr></thead>
          <tbody>{result.competitor_movement.map((competitor) => <tr key={`${competitor.brand}-${competitor.channel}`}><th scope="row">{competitor.brand}</th><td>{competitor.channel}</td><td>{ratioDetail(competitor.previous, comparisonEligibleCells)}</td><td>{ratioDetail(competitor.current, comparisonEligibleCells)}</td><td>{delta(competitor.slot_share_delta)}</td><td>{integer(competitor.weighted_slot_gain)}</td><td>{competitor.slot_changes.length}</td></tr>)}</tbody>
        </table></div></details>
      )}
    </div>
  );
}

function AskResult({ result }: { result: AnswerResult }) {
  return (
    <div className="ask-result-row">
      <div className="ask-result-title">
        <strong>{result.group}</strong>
        <span>{result.scope.start} to {result.scope.end}, {result.scope.depth}, {coverageLabel(result.coverage)}</span>
      </div>
      <div className="ask-result-values">
        {result.visibility && <><span>Organic {percent(result.visibility.organic.presence, result.visibility.organic.eligible_cells)}</span><span>Sponsored {percent(result.visibility.sponsored.presence, result.visibility.sponsored.eligible_cells)}</span></>}
        {result.comparison && <span>{delta(result.comparison.organic.presence_delta)} organic presence</span>}
        {result.losses && <span>{result.losses.length} losses{result.truncated ? ", more available" : ""}</span>}
        {result.stock && <span>{result.stock.length} stock states{result.truncated ? ", more available" : ""}</span>}
        {result.competitor_movement && <span>{result.competitor_movement.length} competitor movements{result.truncated ? ", more available" : ""}</span>}
        {result.total_rows !== null && <span>{integer(result.total_rows)} source rows</span>}
      </div>
      <AskResultDetails result={result} />
    </div>
  );
}

/** Non-modal side panel. It stays mounted while hidden so the last answer survives page changes. */
export function AskPanel({ open, scope, disabled, onClose, onEvidence }: { open: boolean; scope: Scope; disabled: boolean; onClose: () => void; onEvidence: (page: QueryPage, scope: Scope) => void }) {
  const [question, setQuestion] = useState("");
  const [response, setResponse] = useState<AskResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const panelRef = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!open) return;
    const active = document.activeElement;
    returnFocus.current = active instanceof HTMLElement && !panelRef.current?.contains(active) && active !== document.body ? active : null;
    inputRef.current?.focus();
  }, [open]);
  function close() {
    if (panelRef.current?.contains(document.activeElement)) {
      (returnFocus.current ?? document.querySelector<HTMLElement>("[aria-controls='ask-panel']"))?.focus();
    }
    onClose();
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!question.trim() || disabled || loading) return;
    setLoading(true); setError(null);
    try { setResponse(await ask(question.trim(), scope)); }
    catch (caught) { setResponse(null); setError(caught instanceof Error ? caught.message : "Ask-box unavailable."); }
    finally { setLoading(false); }
  }
  const status = disabled ? "Ask is paused until the displayed report scope is ready." : loading ? "Reading the approved analytical operations…" : response ? (response.status === "answered" ? "Answer ready with source numbers." : "Clarification required before an answer can be computed.") : "";
  return (
    <aside id="ask-panel" ref={panelRef} className="ask-panel" aria-labelledby="ask-title" hidden={!open} onKeyDown={(event) => { if (event.key === "Escape") { event.stopPropagation(); close(); } }}>
      <div className="ask-head">
        <h2 id="ask-title">Ask about this scope</h2>
        <button type="button" className="icon-button" aria-label="Close ask panel" onClick={close}><Icon name="close" /></button>
      </div>
      <p className="ask-scope">Uses the scope on screen: {dateRangeLabel(scope.start, scope.end)}, {scopeSummary(scope)}, {depthLabel(scope.depth).toLowerCase()}. Numbers come from approved queries, with the SQL attached.</p>
      <form ref={formRef} className="ask-form" onSubmit={submit}>
        <label htmlFor="ask-question">Your question</label>
        <textarea ref={inputRef} id="ask-question" name="question" rows={3} value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); formRef.current?.requestSubmit(); } }} placeholder="How did we do on protein bar this week?" />
        <div className="ask-actions">
          <span className="ask-hint">Enter to ask, Shift+Enter for a new line</span>
          <button className="primary-button" type="submit" disabled={disabled || loading || !question.trim()}>{loading ? "Reading…" : "Ask"}</button>
        </div>
      </form>
      {!response && !error && !loading && (
        <div className="suggestions" role="group" aria-label="Example questions">
          {suggestions.map((suggestion) => <button key={suggestion} type="button" className="chip" onClick={() => { setQuestion(suggestion); inputRef.current?.focus(); }}>{suggestion}</button>)}
        </div>
      )}
      <p className="ask-status" role="status" aria-live="polite">{status}</p>
      {error && <p className="error-message" role="alert">{error}</p>}
      {response && (
        <div className={`ask-result ask-${response.status}`}>
          <strong className="ask-answer">{response.status === "answered" ? response.answer : "Clarification needed"}</strong>
          {response.status === "clarification" && <p>{response.answer}</p>}
          {response.status === "answered" && (
            <>
              <p className="fine-print">Scope: {response.scope.start} to {response.scope.end}, {response.scope.depth}, {scopeSummary(response.scope)}</p>
              {response.results.map((result) => <AskResult key={`${result.group}-${result.scope.start}-${result.scope.end}`} result={result} />)}
              <p className="fine-print">Source attempts: {response.source_attempt_ids.length} included of {response.source_attempts_total}. {response.results.some((result) => result.truncated) ? "Some result lists are truncated; narrow the scope for the full list." : "Result lists are complete for this response."}</p>
            </>
          )}
          {response.warnings.map((warning) => <p className="warning-line" key={warning}>{warning}</p>)}
          {response.intent && <p className="fine-print">Read as: {response.intent.intent}, {response.intent.metric}, grouped by {response.intent.grouping}</p>}
          <div className="evidence-list">{response.evidence.map((page) => <button type="button" className="evidence-button full" key={`${page.id}-${page.offset}`} onClick={() => onEvidence(page, response.scope)}><Icon name="evidence" className="icon icon-small" /><span>Inspect {page.id} rows</span></button>)}</div>
        </div>
      )}
    </aside>
  );
}
