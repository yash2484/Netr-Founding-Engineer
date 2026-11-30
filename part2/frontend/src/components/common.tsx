import type { ReactNode } from "react";
import { stateLabel } from "../format";
import type { QueryRef } from "../types";
import { Icon } from "./Icon";

export function EvidenceButton({ reference, onOpen, full = false }: { reference: QueryRef; onOpen: (reference: QueryRef) => void; full?: boolean }) {
  const name = reference.id.replaceAll("_", " ");
  return (
    <button className={full ? "evidence-button full" : "evidence-button"} type="button" aria-label={`Evidence: inspect ${reference.id} query`} title={`Inspect the exact ${name} SQL and rows`} onClick={() => onOpen(reference)}>
      <Icon name="evidence" className="icon icon-small" />
      <span>{full ? `${name} query` : "Evidence"}</span>
    </button>
  );
}

export function StateBadge({ state }: { state: string }) {
  return <span className={`state state-${state}`}>{stateLabel(state)}</span>;
}

export function PageHeader({ title, lede, aside, headingId }: { title: string; lede: ReactNode; aside?: ReactNode; headingId: string }) {
  return (
    <header className="page-head">
      <div>
        <h1 id={headingId} tabIndex={-1}>{title}</h1>
        <p className="page-lede">{lede}</p>
      </div>
      {aside && <div className="page-head-aside">{aside}</div>}
    </header>
  );
}

export function ShowMore({ total, shown, noun, expanded, onToggle }: { total: number; shown: number; noun: string; expanded: boolean; onToggle: () => void }) {
  if (total <= shown && !expanded) return null;
  return (
    <button className="text-button expand-button" type="button" onClick={onToggle}>
      {expanded ? `Show fewer ${noun}` : `Show all ${total} ${noun}`}
    </button>
  );
}
