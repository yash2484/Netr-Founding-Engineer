import { useState } from "react";
import { trendSeries, type Measure } from "../analysis";
import { LineChart } from "../components/charts";
import { EvidenceButton, PageHeader } from "../components/common";
import { dateLabel, dateRangeLabel, delta, integer, percent } from "../format";
import type { Channel, Dashboard, QueryRef, Ratio } from "../types";

const channels: Array<{ id: Channel; label: string }> = [{ id: "organic", label: "Organic" }, { id: "sponsored", label: "Sponsored" }];

function RatioCell({ ratio, eligibleCells }: { ratio: Ratio; eligibleCells: number }) {
  return <td><span className="num">{percent(ratio, eligibleCells)}</span><span className="subline">{integer(ratio.numerator)} / {integer(ratio.denominator)}</span></td>;
}

export function VisibilityPage({ dashboard, onEvidence }: { dashboard: Dashboard; onEvidence: (reference: QueryRef) => void }) {
  const [measure, setMeasure] = useState<Measure>("presence");
  const { scope, comparison, visibility } = dashboard;
  const deltaKey = measure === "presence" ? "presence_delta" : "slot_share_delta";
  const basis = measure === "presence" ? "eligible search volume" : "weighted slots";
  return (
    <>
      <PageHeader headingId="page-title" title="Visibility over time" lede={<>Daily Peakfuel visibility from {dateRangeLabel(scope.start, scope.end)}. Organic and sponsored are measured separately and never added together.</>} />
      <fieldset className="measure-switch segmented">
        <legend className="field-label">Measure</legend>
        <div className="segments">
          {([["presence", "Presence"], ["slot_share", "Slot share"]] as const).map(([value, label]) => (
            <label key={value} className={measure === value ? "segment-option selected" : "segment-option"}>
              <input type="radio" name="measure" value={value} checked={measure === value} onChange={() => setMeasure(value)} />
              <span>{label}</span>
            </label>
          ))}
        </div>
        <p className="field-help">{measure === "presence" ? "Presence: share of eligible search volume where Peakfuel appears at all." : "Slot share: share of observed result slots that are Peakfuel, weighted by search volume."}</p>
      </fieldset>
      <div className="chart-grid">
        {channels.map((channel) => (
          <section key={channel.id} className={`panel chart-card tone-${channel.id}`} aria-labelledby={`chart-${channel.id}`}>
            <div className="chart-card-head">
              <h2 id={`chart-${channel.id}`}><span className="series-dot" aria-hidden="true" />{channel.label} {measure === "presence" ? "presence" : "slot share"}</h2>
              <EvidenceButton reference={visibility[channel.id].evidence} onOpen={onEvidence} />
            </div>
            <p className="chart-card-stat"><b>{percent(visibility[channel.id][measure], visibility[channel.id].eligible_cells)}</b> across the window, <span>{delta(comparison[channel.id][deltaKey])}</span> from {dateLabel(comparison.start)} to {dateLabel(comparison.end)}</p>
            <LineChart title={`${channel.label} ${measure === "presence" ? "presence" : "slot share"} by day`} points={trendSeries(dashboard.daily_trend, channel.id, measure)} tone={channel.id} basis={basis} />
          </section>
        ))}
      </div>
      <p className="fine-print chart-footnote">A shaded gap means no eligible measurement that day. It is never drawn as zero. The vertical axis fits the measured range so small moves stay visible.</p>
      <section className="panel" aria-labelledby="comparison-title">
        <h2 id="comparison-title">Endpoint comparison</h2>
        <p className="section-lede">{comparison.matched_cells > 0 ? `${dateLabel(comparison.start)} against ${dateLabel(comparison.end)}, using the ${comparison.matched_cells} store-keyword cells measured on both days.` : "No store-keyword cell was measured on both endpoint days, so the comparison is unmeasured."}</p>
        <div className="table-scroll">
          <table>
            <thead><tr><th scope="col">Channel</th><th scope="col">Slot share on {dateLabel(comparison.start)}</th><th scope="col">Slot share on {dateLabel(comparison.end)}</th><th scope="col">Slot share change</th><th scope="col">Presence change</th></tr></thead>
            <tbody>
              {channels.map((channel) => (
                <tr key={channel.id}>
                  <th scope="row">{channel.label}</th>
                  <RatioCell ratio={comparison.previous[channel.id].slot_share} eligibleCells={comparison.previous[channel.id].eligible_cells} />
                  <RatioCell ratio={comparison.current[channel.id].slot_share} eligibleCells={comparison.current[channel.id].eligible_cells} />
                  <td className="num">{delta(comparison[channel.id].slot_share_delta)}</td>
                  <td className="num">{delta(comparison[channel.id].presence_delta)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel" aria-labelledby="daily-title">
        <h2 id="daily-title">Day by day</h2>
        <div className="table-scroll">
          <table>
            <thead><tr><th scope="col">Day</th><th scope="col">Organic slot share</th><th scope="col">Organic presence</th><th scope="col">Sponsored slot share</th><th scope="col">Sponsored presence</th><th scope="col">Eligible cells</th></tr></thead>
            <tbody>
              {dashboard.daily_trend.map((day) => (
                <tr key={day.day}>
                  <th scope="row">{dateLabel(day.day)}</th>
                  <RatioCell ratio={day.visibility.organic.slot_share} eligibleCells={day.visibility.organic.eligible_cells} />
                  <RatioCell ratio={day.visibility.organic.presence} eligibleCells={day.visibility.organic.eligible_cells} />
                  <RatioCell ratio={day.visibility.sponsored.slot_share} eligibleCells={day.visibility.sponsored.eligible_cells} />
                  <RatioCell ratio={day.visibility.sponsored.presence} eligibleCells={day.visibility.sponsored.eligible_cells} />
                  <td className="num">{day.visibility.organic.eligible_cells} of {day.coverage.expected}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
