import { useEffect, useRef } from "react";
import { dateRangeLabel, depthLabel, scopeSummary } from "../format";
import type { QueryPage, QueryRef, Scope } from "../types";
import { Icon } from "./Icon";

export interface EvidenceSelection {
  reference: QueryRef;
  scope: Scope;
}

/** Modal drawer that shows the exact SQL, parameters and rows. The scope is frozen when it opens. */
export function EvidenceDrawer({ selection, page, loading, error, onClose, onLoad }: { selection: EvidenceSelection | null; page: QueryPage | null; loading: boolean; error: string | null; onClose: () => void; onLoad: () => void }) {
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
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); onClose(); return; }
    if (event.key !== "Tab" || !dialogRef.current) return;
    const focusable = Array.from(dialogRef.current.querySelectorAll<HTMLElement>("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])"));
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
  if (!selection) return null;
  const { reference, scope } = selection;
  const columns = Object.keys(page?.rows[0] ?? { result: "" });
  return (
    <div className="drawer-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <aside ref={dialogRef} className="evidence-drawer" role="dialog" aria-modal="true" aria-labelledby="evidence-title" tabIndex={-1} onKeyDown={handleKeyDown}>
        <div className="drawer-head">
          <div>
            <h2 id="evidence-title">Evidence: {reference.id.replaceAll("_", " ")} query</h2>
            <p className="fine-print">Frozen source scope: {scope.start} to {scope.end}, {scope.depth} ({dateRangeLabel(scope.start, scope.end)}, {scopeSummary(scope)}, {depthLabel(scope.depth).toLowerCase()})</p>
          </div>
          <button ref={closeRef} className="icon-button" type="button" aria-label="Close evidence" onClick={onClose}><Icon name="close" /></button>
        </div>
        <dl className="query-meta">
          <dt>Parameters</dt><dd><code>{JSON.stringify(reference.params)}</code></dd>
          <dt>SQL</dt><dd><code>{reference.sql}</code></dd>
        </dl>
        {loading && <p role="status" className="drawer-status">Loading exact rows…</p>}
        {error && <p role="alert" className="error-message">{error}</p>}
        {page && (
          <>
            <div className="drawer-result-head"><span>{page.total_rows} rows in this snapshot</span><span>{page.rows.length ? `${page.offset + 1}–${page.offset + page.rows.length}` : "no rows"}</span></div>
            <div className="table-scroll compact">
              <table>
                <thead><tr>{columns.map((key) => <th scope="col" key={key}>{key}</th>)}</tr></thead>
                <tbody>{page.rows.map((row, index) => <tr key={index}>{Object.values(row).map((value, valueIndex) => <td key={valueIndex}>{String(value ?? "null")}</td>)}</tr>)}</tbody>
              </table>
            </div>
            {page.next_offset !== null && <button className="text-button" type="button" onClick={onLoad}>Load next page</button>}
          </>
        )}
        {!loading && !page && !error && (
          <div className="drawer-status">
            <p>The exact query is shown above. Load its rows to see what the number was built from.</p>
            <button className="secondary-button" type="button" onClick={onLoad}>Load rows</button>
          </div>
        )}
      </aside>
    </div>
  );
}
