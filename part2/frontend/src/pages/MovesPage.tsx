import { useState } from "react";
import { storeNames } from "../analysis";
import { DivergingBars } from "../components/charts";
import { EvidenceButton, PageHeader, ShowMore } from "../components/common";
import { dateLabel, delta, integer, percent } from "../format";
import type { Channel, Dashboard, QueryRef } from "../types";

type ChannelFilter = "all" | Channel;

const channelLabels: Record<Channel, string> = { organic: "Organic", sponsored: "Sponsored" };

export function MovesPage({ dashboard, onEvidence }: { dashboard: Dashboard; onEvidence: (reference: QueryRef) => void }) {
  const [channel, setChannel] = useState<ChannelFilter>("all");
  const [showAllLosses, setShowAllLosses] = useState(false);
  const [showAllCompetitors, setShowAllCompetitors] = useState(false);
  const { comparison } = dashboard;
  const names = storeNames(dashboard.catalogs);
  const matched = comparison.matched_cells > 0;
  const cohort = comparison.matched_cells;
  const losses = dashboard.losses.filter((loss) => channel === "all" || loss.channel === channel);
  const visibleLosses = showAllLosses ? losses : losses.slice(0, 12);
  const competitors = [...dashboard.competitor_movement].sort((a, b) => (b.slot_share_delta ?? -Infinity) - (a.slot_share_delta ?? -Infinity));
  const visibleCompetitors = showAllCompetitors ? competitors : competitors.slice(0, 8);
  const count = (value: ChannelFilter) => dashboard.losses.filter((loss) => value === "all" || loss.channel === value).length;
  return (
    <>
      <PageHeader headingId="page-title" title="Shelf moves" lede={matched ? <>What changed between {dateLabel(comparison.start)} and {dateLabel(comparison.end)} on the {cohort} store-keyword cells measured on both days. A change is evidence to check, not proof of cause.</> : <>No store-keyword cell was measured on both {dateLabel(comparison.start)} and {dateLabel(comparison.end)}, so shelf moves are unmeasured for this scope.</>} />
      <section className="panel" aria-labelledby="losses-title">
        <div className="panel-head">
          <div>
            <h2 id="losses-title">Where Peakfuel lost slots</h2>
            <p className="section-lede">Sorted by slots lost, weighted by monthly searches.</p>
          </div>
          <fieldset className="segmented compact">
            <legend className="sr-only">Channel</legend>
            <div className="segments">
              {(["all", "organic", "sponsored"] as const).map((value) => (
                <label key={value} className={channel === value ? "segment-option selected" : "segment-option"}>
                  <input type="radio" name="loss-channel" value={value} checked={channel === value} onChange={() => { setChannel(value); setShowAllLosses(false); }} />
                  <span>{value === "all" ? "All" : channelLabels[value]} ({count(value)})</span>
                </label>
              ))}
            </div>
          </fieldset>
        </div>
        {losses.length ? (
          <>
            <div className="table-scroll">
              <table>
                <thead><tr><th scope="col">Search</th><th scope="col">Channel</th><th scope="col">Peakfuel slots</th><th scope="col">Slot share</th><th scope="col">Change</th><th scope="col">Presence</th><th scope="col">Weighted loss</th><th scope="col"><span className="sr-only">Evidence</span></th></tr></thead>
                <tbody>
                  {visibleLosses.map((loss) => (
                    <tr key={`${loss.store_id}-${loss.keyword}-${loss.channel}`}>
                      <th scope="row">{loss.keyword}<span className="subline">{names.get(loss.store_id) ?? loss.store_id} ({loss.store_id})</span></th>
                      <td>{channelLabels[loss.channel]}</td>
                      <td className="num">{integer(loss.previous_count)} → {integer(loss.current_count)}</td>
                      <td className="num">{percent(loss.previous, cohort)} → {percent(loss.current, cohort)}</td>
                      <td className="num delta-down">{delta(loss.current.value !== null && loss.previous.value !== null ? loss.current.value - loss.previous.value : null)}</td>
                      <td>{loss.previous_presence ? "present" : "absent"} → {loss.current_presence ? "present" : "absent"}</td>
                      <td className="num">{integer(loss.weighted_slot_loss)}</td>
                      <td><EvidenceButton reference={loss.evidence} onOpen={onEvidence} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ShowMore total={losses.length} shown={12} noun="losses" expanded={showAllLosses} onToggle={() => setShowAllLosses((current) => !current)} />
          </>
        ) : <p className="empty-note">{!matched ? "No comparable endpoint cohort in this scope, so losses are unmeasured." : dashboard.losses.length ? "No losses in this channel for the matched cells." : "No matched losses in this scope. That is an observed zero."}</p>}
      </section>
      <section className="panel" aria-labelledby="competitors-title">
        <h2 id="competitors-title">Who took the slots</h2>
        <p className="section-lede">Change in each brand's slot share across the same matched cells. Bars to the right are gains.</p>
        {competitors.length ? (
          <>
            <div className="diverging-grid">
              {(["organic", "sponsored"] as const).map((value) => {
                const rows = competitors.filter((competitor) => competitor.channel === value);
                return (
                  <div key={value} className={`tone-${value}`}>
                    <h3><span className="series-dot" aria-hidden="true" />{channelLabels[value]}</h3>
                    {rows.length ? <DivergingBars label={`${channelLabels[value]} slot share change by brand`} rows={rows.map((competitor) => ({ key: competitor.brand, name: competitor.brand, value: competitor.slot_share_delta, detail: `${percent(competitor.previous, cohort)} → ${percent(competitor.current, cohort)}` }))} /> : <p className="empty-note">No {value} movement measured.</p>}
                  </div>
                );
              })}
            </div>
            <div className="table-scroll">
              <table>
                <thead><tr><th scope="col">Brand</th><th scope="col">Channel</th><th scope="col">Slot share</th><th scope="col">Change</th><th scope="col">Weighted slot gain</th><th scope="col">Slot changes</th><th scope="col"><span className="sr-only">Evidence</span></th></tr></thead>
                <tbody>
                  {visibleCompetitors.map((competitor) => (
                    <tr key={`${competitor.brand}-${competitor.channel}`}>
                      <th scope="row">{competitor.brand}</th>
                      <td>{channelLabels[competitor.channel]}</td>
                      <td className="num">{percent(competitor.previous, cohort)} → {percent(competitor.current, cohort)}</td>
                      <td className="num">{delta(competitor.slot_share_delta)}</td>
                      <td className="num">{integer(competitor.weighted_slot_gain)}</td>
                      <td className="num">{competitor.slot_changes.length}</td>
                      <td><EvidenceButton reference={competitor.evidence} onOpen={onEvidence} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ShowMore total={competitors.length} shown={8} noun="competitors" expanded={showAllCompetitors} onToggle={() => setShowAllCompetitors((current) => !current)} />
          </>
        ) : <p className="empty-note">No competitor movement is measurable across the matched cohort.</p>}
      </section>
    </>
  );
}
