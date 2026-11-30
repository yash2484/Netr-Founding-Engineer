import { useState } from "react";
import { stockCounts, stockMatrix, stockStates, type StockState } from "../analysis";
import { PageHeader, StateBadge } from "../components/common";
import { dateLabel, stateLabel } from "../format";
import type { Dashboard } from "../types";

type StateFilter = StockState | "all";
const PAGE_SIZE = 25;

export function StockPage({ dashboard }: { dashboard: Dashboard }) {
  const [state, setState] = useState<StateFilter>(() => (dashboard.stock.some((row) => row.state === "out_of_stock") ? "out_of_stock" : "all"));
  const [store, setStore] = useState("");
  const [day, setDay] = useState("");
  const [search, setSearch] = useState("");
  const [pageIndex, setPageIndex] = useState(0);
  const { scope, catalogs, stock } = dashboard;
  const counts = stockCounts(stock);
  const matrix = stockMatrix(stock);
  const days = dashboard.daily_trend.map((entry) => entry.day);
  const selectedCanonical = new Set(catalogs.stores.filter((item) => scope.stores.includes(item.store_id)).map((item) => item.canonical_id));
  const stores = catalogs.stores.filter((item) => item.store_id === item.canonical_id && (!scope.city || item.city === scope.city) && (!scope.stores.length || selectedCanonical.has(item.store_id)));
  const names = new Map(catalogs.stores.map((item) => [item.store_id, item.name]));
  const maxOutOfStock = Math.max(1, ...[...matrix.values()].map((value) => value.out_of_stock));
  const query = search.trim().toLowerCase();
  const rows = stock
    .filter((row) => (state === "all" || row.state === state) && (!store || row.store_id === store) && (!day || row.day === day) && (!query || row.title.toLowerCase().includes(query) || row.product_id.toLowerCase().includes(query)))
    .sort((a, b) => stockStates.indexOf(a.state) - stockStates.indexOf(b.state) || b.day.localeCompare(a.day) || a.store_id.localeCompare(b.store_id) || a.title.localeCompare(b.title));
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const currentPage = Math.min(pageIndex, pages - 1);
  const visible = rows.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE);
  const reset = () => setPageIndex(0);
  function drill(storeId: string, dayValue: string) {
    setStore(storeId); setDay(dayValue); setState("out_of_stock"); reset();
  }
  const filters: Array<{ value: StateFilter; label: string; count: number }> = [
    ...stockStates.map((value) => ({ value, label: stateLabel(value), count: counts[value] })),
    { value: "all", label: "all states", count: stock.length },
  ];
  return (
    <>
      <PageHeader headingId="page-title" title="Stock" lede="What search results showed for each Peakfuel product, store and day. No observation means unknown, not out of stock. Conflicting observations stay conflicts." />
      <div className="stat-row" role="list" aria-label="Stock states in scope">
        {stockStates.map((value) => (
          <div role="listitem" key={value} className={`stat stat-${value}`}>
            <b>{counts[value]}</b>
            <span>{stateLabel(value)}</span>
          </div>
        ))}
      </div>
      <section className="panel" aria-labelledby="heatmap-title">
        <h2 id="heatmap-title">Out of stock by store and day</h2>
        <p className="section-lede">Each cell counts Peakfuel products seen out of stock. A dash means no product was observed that day. Select a cell to list its products.</p>
        <div className="table-scroll">
          <table className="heatmap">
            <thead><tr><th scope="col">Store</th>{days.map((value) => <th scope="col" key={value}>{dateLabel(value)}</th>)}</tr></thead>
            <tbody>
              {stores.map((item) => (
                <tr key={item.store_id}>
                  <th scope="row">{item.name}<span className="subline">{item.store_id}, {item.city}</span></th>
                  {days.map((value) => {
                    const cell = matrix.get(`${item.store_id}|${value}`);
                    if (!cell) return <td key={value} className="heat-cell heat-none"><span aria-hidden="true">–</span><span className="sr-only">no observation</span></td>;
                    const level = cell.out_of_stock === 0 ? 0 : Math.ceil((cell.out_of_stock / maxOutOfStock) * 4);
                    const detail = `${item.name}, ${dateLabel(value)}: ${cell.out_of_stock} out of stock, ${cell.conflict} conflict, ${cell.unknown} unknown, ${cell.in_stock} in stock`;
                    const selected = store === item.store_id && day === value;
                    return (
                      <td key={value} className="heat-cell">
                        <button type="button" className={`heat heat-${level}${selected ? " selected" : ""}`} title={detail} aria-label={`${detail}. Show these products`} aria-pressed={selected} onClick={() => drill(item.store_id, value)}>
                          {cell.out_of_stock}
                          {(cell.conflict > 0 || cell.unknown > 0) && <span className="heat-flag" aria-hidden="true">{cell.conflict + cell.unknown}?</span>}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="fine-print">A small "?" counts conflict and unknown states in that cell. They are not counted as out of stock.</p>
      </section>
      <section className="panel" aria-labelledby="stock-list-title">
        <h2 id="stock-list-title">Product-day states</h2>
        <div className="filter-row">
          <fieldset className="segmented compact">
            <legend className="sr-only">State</legend>
            <div className="segments">
              {filters.map((option) => (
                <label key={option.value} className={state === option.value ? "segment-option selected" : "segment-option"}>
                  <input type="radio" name="stock-state" value={option.value} checked={state === option.value} onChange={() => { setState(option.value); reset(); }} />
                  <span>{option.label} ({option.count})</span>
                </label>
              ))}
            </div>
          </fieldset>
          <label className="inline-field">Store
            <select className="control" value={store} onChange={(event) => { setStore(event.target.value); reset(); }}>
              <option value="">All stores</option>
              {stores.map((item) => <option key={item.store_id} value={item.store_id}>{item.name}</option>)}
            </select>
          </label>
          <label className="inline-field">Day
            <select className="control" value={day} onChange={(event) => { setDay(event.target.value); reset(); }}>
              <option value="">All days</option>
              {days.map((value) => <option key={value} value={value}>{dateLabel(value)}</option>)}
            </select>
          </label>
          <label className="inline-field">Product
            <input className="control" type="search" value={search} placeholder="Name or ID" onChange={(event) => { setSearch(event.target.value); reset(); }} />
          </label>
        </div>
        <p className="result-count" role="status">{rows.length} matching product-days</p>
        {visible.length ? (
          <div className="table-scroll">
            <table>
              <thead><tr><th scope="col">Product</th><th scope="col">Store</th><th scope="col">Day</th><th scope="col">State</th><th scope="col">Observations</th></tr></thead>
              <tbody>
                {visible.map((row) => (
                  <tr key={`${row.store_id}-${row.day}-${row.product_id}`}>
                    <th scope="row">{row.title}<span className="subline">{row.product_id}</span></th>
                    <td>{names.get(row.store_id) ?? row.store_id}<span className="subline">{row.store_id}</span></td>
                    <td>{dateLabel(row.day)}</td>
                    <td><StateBadge state={row.state} /></td>
                    <td>{row.observations.length ? `${row.observations.length} accepted` : "No accepted observation"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="empty-note">No product-days match these filters.</p>}
        {pages > 1 && (
          <div className="pager">
            <button type="button" className="secondary-button" disabled={currentPage === 0} onClick={() => setPageIndex(currentPage - 1)}>Previous</button>
            <span>Page {currentPage + 1} of {pages}</span>
            <button type="button" className="secondary-button" disabled={currentPage >= pages - 1} onClick={() => setPageIndex(currentPage + 1)}>Next</button>
          </div>
        )}
      </section>
    </>
  );
}
