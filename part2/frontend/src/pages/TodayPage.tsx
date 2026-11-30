import type { ReactNode } from "react";
import { competitorGains, headline, outOfStockByStore, readStatus, stockCounts, storeNames, trendSeries, type Measure } from "../analysis";
import { Sparkline } from "../components/charts";
import { EvidenceButton, PageHeader } from "../components/common";
import { coverageLabel, dateLabel, dateRangeLabel, delta, depthLabel, integer, percent, scopeSummary } from "../format";
import type { PageId } from "../routes";
import type { Channel, Dashboard, QueryRef, Ratio } from "../types";

function deltaTone(value: number | null): string {
  if (value === null) return "delta-unmeasured";
  if (value < 0) return "delta-down";
  if (value > 0) return "delta-up";
  return "delta-flat";
}

function Kpi({ label, ratio, eligibleCells, change, basis, series }: { label: string; ratio: Ratio; eligibleCells: number; change: number | null; basis: string; series: Array<number | null> }) {
  return (
    <div className="kpi">
      <span className="kpi-label">{label}</span>
      <div className="kpi-main">
        <strong className="kpi-value">{percent(ratio, eligibleCells)}</strong>
        <Sparkline values={series} />
      </div>
      <span className={`kpi-delta ${deltaTone(change)}`}>{delta(change)}</span>
      <span className="kpi-basis">{integer(ratio.numerator)} of {integer(ratio.denominator)} {basis}</span>
    </div>
  );
}

function AttentionCard({ title, children, action, onAction }: { title: string; children: ReactNode; action: string; onAction: () => void }) {
  return (
    <article className="attention-card">
      <h3>{title}</h3>
      <div className="attention-body">{children}</div>
      <button type="button" className="text-button" onClick={onAction}>{action}</button>
    </article>
  );
}

const channels: Array<{ id: Channel; label: string }> = [{ id: "organic", label: "Organic" }, { id: "sponsored", label: "Sponsored" }];
const measures: Array<{ id: Measure; label: string; basis: string }> = [{ id: "slot_share", label: "Slot share", basis: "weighted slots" }, { id: "presence", label: "Presence", basis: "eligible search volume" }];

export function TodayPage({ dashboard, onEvidence, onNavigate }: { dashboard: Dashboard; onEvidence: (reference: QueryRef) => void; onNavigate: (page: PageId) => void }) {
  const { scope, visibility, comparison, coverage } = dashboard;
  const names = storeNames(dashboard.catalogs);
  const storeName = (id: string) => names.get(id) ?? id;
  const status = readStatus(coverage);
  const gains = competitorGains(dashboard.competitor_movement).slice(0, 3);
  const latestOutOfStock = outOfStockByStore(dashboard.stock, scope.end);
  const latestTotal = latestOutOfStock.reduce((sum, row) => sum + row.count, 0);
  const counts = stockCounts(dashboard.stock);
  const latestStockRows = dashboard.stock.filter((row) => row.day === scope.end).length;
  const matched = comparison.matched_cells > 0;
  const partial = coverage.states.partial ?? 0;
  const missing = coverage.states.missing ?? 0;
  const resolved = coverage.states.soft_fail_resolved ?? 0;
  return (
    <>
      <PageHeader
        headingId="page-title"
        title={headline(dashboard)}
        lede={<>{dateRangeLabel(scope.start, scope.end)}. {scopeSummary(scope)}. {depthLabel(scope.depth)}. Weighted by monthly search volume.</>}
        aside={(
          <div className={`read-card read-${status.toLowerCase()}`}>
            <span className="read-card-label">Read status</span>
            <strong>{status}</strong>
            <span>{coverageLabel(coverage)}</span>
          </div>
        )}
      />
      <section className="kpi-section" aria-label="Visibility metrics">
        {channels.map((channel) => (
          <div key={channel.id} className={`kpi-group tone-${channel.id}`}>
            <div className="kpi-group-head">
              <h2><span className="series-dot" aria-hidden="true" />{channel.label}</h2>
              <span>{visibility[channel.id].eligible_cells} eligible cells</span>
              <EvidenceButton reference={visibility[channel.id].evidence} onOpen={onEvidence} />
            </div>
            <div className="kpi-pair">
              {measures.map((measure) => (
                <Kpi key={measure.id} label={measure.label} ratio={visibility[channel.id][measure.id]} eligibleCells={visibility[channel.id].eligible_cells} change={comparison[channel.id][measure.id === "slot_share" ? "slot_share_delta" : "presence_delta"]} basis={measure.basis} series={trendSeries(dashboard.daily_trend, channel.id, measure.id).map((point) => point.value)} />
              ))}
            </div>
          </div>
        ))}
      </section>
      <p className="comparison-note">
        {matched
          ? <>Changes compare {dateLabel(comparison.start)} with {dateLabel(comparison.end)} on the {comparison.matched_cells} store-keyword cells measured on both days.</>
          : <>No store-keyword cell was measured on both {dateLabel(comparison.start)} and {dateLabel(comparison.end)}, so changes are unmeasured.</>}
      </p>
      <section className="attention" aria-labelledby="attention-title">
        <h2 id="attention-title">Check this morning</h2>
        <div className="attention-grid">
          <AttentionCard title="Biggest shelf losses" action={`See all ${dashboard.losses.length} shelf losses`} onAction={() => onNavigate("moves")}>
            {dashboard.losses.length ? (
              <ul className="attention-list">
                {dashboard.losses.slice(0, 3).map((loss) => (
                  <li key={`${loss.store_id}-${loss.keyword}-${loss.channel}`}>
                    <span><b>{loss.keyword}</b> in {storeName(loss.store_id)}</span>
                    <span className="attention-meta">{loss.channel}, {integer(loss.previous_count)} → {integer(loss.current_count)} Peakfuel slots</span>
                  </li>
                ))}
              </ul>
            ) : <p className="empty-note">{matched ? "No matched losses in this scope. That is an observed zero." : "No comparable endpoint cohort in this scope, so losses are unmeasured."}</p>}
          </AttentionCard>
          <AttentionCard title="Competitors gaining slots" action="See competitor movement" onAction={() => onNavigate("moves")}>
            {gains.length ? (
              <ul className="attention-list">
                {gains.map((competitor) => (
                  <li key={`${competitor.brand}-${competitor.channel}`}>
                    <span><b>{competitor.brand}</b>, {competitor.channel}</span>
                    <span className="attention-meta">{delta(competitor.slot_share_delta)} slot share</span>
                  </li>
                ))}
              </ul>
            ) : <p className="empty-note">{dashboard.competitor_movement.length ? "No competitor gained slot share across the matched cohort." : "No competitor movement is measurable across the matched cohort."}</p>}
          </AttentionCard>
          <AttentionCard title={`Out of stock on ${dateLabel(scope.end)}`} action="Open stock" onAction={() => onNavigate("stock")}>
            {latestStockRows ? (
              <>
                <p className="attention-figure"><b>{latestTotal}</b> product-store pairs</p>
                {latestOutOfStock.length > 0 && <p className="attention-meta">Most in {latestOutOfStock.slice(0, 3).map((row) => `${storeName(row.storeId)} (${row.count})`).join(", ")}</p>}
              </>
            ) : <p className="empty-note">No stock observations on {dateLabel(scope.end)}. Stock that day is unknown, not zero.</p>}
            <p className="attention-meta">{counts.unknown} product-days in the window have no observation and are not counted as out of stock.</p>
          </AttentionCard>
          <AttentionCard title="Data quality" action="Open data trust" onAction={() => onNavigate("trust")}>
            <p className="attention-figure"><b>{percent(scope.depth === "first_screen" ? coverage.first_screen_weight : coverage.full_search_weight, scope.depth === "first_screen" ? coverage.first_screen_cells : coverage.full_search_cells)}</b> of search volume measured</p>
            <p className="attention-meta">{coverage.expected} expected cells: {partial} partial, {missing} missing, {resolved} recovered after a retry.</p>
          </AttentionCard>
        </div>
      </section>
    </>
  );
}
