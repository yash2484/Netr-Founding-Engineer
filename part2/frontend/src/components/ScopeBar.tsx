import { useEffect, useId, useRef, useState } from "react";
import { datePresets } from "../analysis";
import { dateRangeLabel, integer } from "../format";
import type { Dashboard, Depth, Filters } from "../types";
import { Icon } from "./Icon";

interface Option {
  value: string;
  label: string;
  hint?: string;
  group?: string;
}

function MultiSelect({ label, allLabel, options, selected, onChange }: { label: string; allLabel: string; options: Option[]; selected: string[]; onChange: (values: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => { if (!rootRef.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const summary = selected.length === 0 ? allLabel : selected.length === 1 ? options.find((option) => option.value === selected[0])?.label ?? selected[0] : `${selected.length} selected`;
  const groups = [...new Set(options.map((option) => option.group ?? ""))];
  const toggle = (value: string) => onChange(selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value]);
  return (
    <div className="field multi" ref={rootRef} onKeyDown={(event) => { if (event.key === "Escape" && open) { event.stopPropagation(); setOpen(false); buttonRef.current?.focus(); } }}>
      <span className="field-label" id={`${id}-label`}>{label}</span>
      <button ref={buttonRef} type="button" className="control multi-button" aria-haspopup="true" aria-expanded={open} aria-controls={`${id}-panel`} aria-labelledby={`${id}-label ${id}-value`} onClick={() => setOpen((current) => !current)}>
        <span id={`${id}-value`}>{summary}</span>
        <Icon name="chevron" className="icon icon-small" />
      </button>
      {open && (
        <div className="multi-panel" id={`${id}-panel`} role="group" aria-labelledby={`${id}-label`}>
          <label className="check check-all">
            <input type="checkbox" checked={selected.length === 0} onChange={() => onChange([])} />
            <span>{allLabel}</span>
          </label>
          {groups.map((group) => (
            <fieldset key={group || "options"}>
              {group && <legend>{group}</legend>}
              {options.filter((option) => (option.group ?? "") === group).map((option) => (
                <label className="check" key={option.value}>
                  <input type="checkbox" checked={selected.includes(option.value)} onChange={() => toggle(option.value)} />
                  <span>{option.label}</span>
                  {option.hint && <small>{option.hint}</small>}
                </label>
              ))}
            </fieldset>
          ))}
        </div>
      )}
    </div>
  );
}

function Segmented<T extends string>({ legend, name, value, options, onChange }: { legend: string; name: string; value: T; options: Array<{ value: T; label: string }>; onChange: (value: T) => void }) {
  return (
    <fieldset className="field segmented">
      <legend className="field-label">{legend}</legend>
      <div className="segments">
        {options.map((option) => (
          <label key={option.value} className={option.value === value ? "segment-option selected" : "segment-option"}>
            <input type="radio" name={name} value={option.value} checked={option.value === value} onChange={() => onChange(option.value)} />
            <span>{option.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function ScopeBar({ dashboard, filters, onChange }: { dashboard: Dashboard; filters: Filters; onChange: (filters: Filters) => void }) {
  const [expanded, setExpanded] = useState(false);
  const { catalogs } = dashboard;
  const start = filters.start ?? dashboard.scope.start;
  const end = filters.end ?? dashboard.scope.end;
  const presets = datePresets(catalogs);
  const activePreset = presets.find((preset) => preset.start === start && preset.end === end)?.id;
  const city = filters.city ?? "";
  const storeOptions: Option[] = catalogs.stores
    .filter((store) => !filters.city || store.city === filters.city)
    .map((store) => ({ value: store.store_id, label: store.name, group: store.city, hint: store.canonical_id !== store.store_id ? `alias of ${store.canonical_id}` : store.store_id }));
  const keywordOptions: Option[] = [...catalogs.keywords]
    .sort((a, b) => b.monthly_searches - a.monthly_searches)
    .map((keyword) => ({ value: keyword.keyword, label: keyword.keyword, hint: `${integer(keyword.monthly_searches)}/mo` }));
  const isDefault = !filters.start && !filters.end && !filters.city && !(filters.stores?.length) && !(filters.keywords?.length) && (filters.depth ?? "first_screen") === "first_screen";
  function changeCity(next: string) {
    const nextCity = next || undefined;
    const compatible = nextCity ? new Set(catalogs.stores.filter((store) => store.city === nextCity).map((store) => store.store_id)) : null;
    onChange({ ...filters, city: nextCity, stores: compatible ? (filters.stores ?? []).filter((store) => compatible.has(store)) : filters.stores });
  }
  return (
    <section className={expanded ? "scope-bar expanded" : "scope-bar"} aria-label="Report scope">
      <button type="button" className="scope-toggle" aria-expanded={expanded} onClick={() => setExpanded((current) => !current)}>
        <span>{dateRangeLabel(start, end)}, {filters.city ?? "all cities"}, {(filters.depth ?? "first_screen") === "first_screen" ? "first screen" : "full search"}</span>
        <span className="scope-toggle-action">{expanded ? "Done" : "Change"}</span>
      </button>
      <div className="scope-fields">
        <div className="field dates">
          <span className="field-label">Dates</span>
          <div className="date-row">
            <div className="segments" role="group" aria-label="Date presets">
              {presets.map((preset) => (
                <button key={preset.id} type="button" className={preset.id === activePreset ? "segment-option selected" : "segment-option"} aria-pressed={preset.id === activePreset} onClick={() => onChange({ ...filters, start: preset.start, end: preset.end })}>{preset.label}</button>
              ))}
            </div>
            <label className="date-input">From<input name="start" type="date" min={catalogs.dataset_start} max={catalogs.dataset_end} value={start} onChange={(event) => onChange({ ...filters, start: event.target.value || undefined })} /></label>
            <label className="date-input">To<input name="end" type="date" min={catalogs.dataset_start} max={catalogs.dataset_end} value={end} onChange={(event) => onChange({ ...filters, end: event.target.value || undefined })} /></label>
          </div>
        </div>
        <Segmented legend="City" name="city" value={city} options={[{ value: "", label: "All" }, ...catalogs.cities.map((name) => ({ value: name, label: name }))]} onChange={changeCity} />
        <MultiSelect label="Stores" allLabel="All stores" options={storeOptions} selected={filters.stores ?? []} onChange={(stores) => onChange({ ...filters, stores })} />
        <MultiSelect label="Keywords" allLabel="All keywords" options={keywordOptions} selected={filters.keywords ?? []} onChange={(keywords) => onChange({ ...filters, keywords })} />
        <Segmented<Depth> legend="Depth" name="depth" value={filters.depth ?? "first_screen"} options={[{ value: "first_screen", label: "First screen" }, { value: "full_search", label: "Full search" }]} onChange={(depth) => onChange({ ...filters, depth })} />
        {!isDefault && <button type="button" className="text-button reset-button" onClick={() => onChange({ depth: "first_screen", stores: [], keywords: [] })}>Reset scope</button>}
      </div>
    </section>
  );
}
