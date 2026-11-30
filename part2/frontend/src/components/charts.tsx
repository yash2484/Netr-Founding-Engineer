import { useId, useRef, useState } from "react";
import { cellStateOrder, chartDomain, type SeriesPoint } from "../analysis";
import { dateLabel, integer, percent, stateLabel } from "../format";
import type { CellState } from "../types";

const W = 640;
const H = 232;
const M = { top: 14, right: 18, bottom: 34, left: 50 };

function pointLabel(point: SeriesPoint): string {
  return point.value === null ? (point.eligibleCells > 0 ? "undefined" : "no eligible data") : percent(point, point.eligibleCells);
}

/** Line chart that never bridges a missing day: null values break the line and are marked as gaps. */
export function LineChart({ title, points, tone, basis }: { title: string; points: SeriesPoint[]; tone: "organic" | "sponsored"; basis: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const domain = chartDomain(points.map((point) => point.value));
  if (!domain) return <p className="chart-empty">No eligible measurements in this scope, so there is nothing to plot. Missing is not zero.</p>;
  const innerW = W - M.left - M.right;
  const innerH = H - M.top - M.bottom;
  const step = points.length > 1 ? innerW / (points.length - 1) : 0;
  const x = (index: number) => (points.length === 1 ? M.left + innerW / 2 : M.left + index * step);
  const y = (value: number) => M.top + (1 - (value - domain.min) / (domain.max - domain.min)) * innerH;
  const path = points.map((point, index) => {
    if (point.value === null) return "";
    const previous = points[index - 1];
    return `${previous && previous.value !== null ? "L" : "M"}${x(index).toFixed(1)},${y(point.value).toFixed(1)}`;
  }).join(" ");
  const measured = points.filter((point) => point.value !== null).length;
  const latest = [...points].reverse().find((point) => point.value !== null);
  function track(event: React.MouseEvent<SVGRectElement>) {
    const box = svgRef.current?.getBoundingClientRect();
    if (!box || box.width === 0) return;
    const viewX = ((event.clientX - box.left) / box.width) * W;
    const index = points.length === 1 ? 0 : Math.round((viewX - M.left) / step);
    setHover(Math.max(0, Math.min(points.length - 1, index)));
  }
  const hovered = hover === null ? null : points[hover];
  return (
    <div className={`line-chart tone-${tone}`}>
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: measured on ${measured} of ${points.length} days${latest ? `, latest ${pointLabel(latest)} on ${dateLabel(latest.day)}` : ""}.`}>
        {domain.ticks.map((tick) => (
          <g key={tick}>
            <line x1={M.left} x2={W - M.right} y1={y(tick)} y2={y(tick)} className="chart-gridline" />
            <text x={M.left - 8} y={y(tick) + 4} textAnchor="end" className="chart-axis">{`${Math.round(tick * 1000) / 10}%`}</text>
          </g>
        ))}
        {points.map((point, index) => point.value === null && (
          <g key={`gap-${point.day}`} className="chart-gap">
            <rect x={x(index) - Math.min(18, step / 3 || 18)} width={Math.min(36, (step / 3 || 18) * 2)} y={M.top} height={innerH} />
            <text x={x(index)} y={M.top + innerH - 8} textAnchor="middle" className="chart-gap-label">{pointLabel(point)}</text>
          </g>
        ))}
        <path d={path} className="chart-line" />
        {points.map((point, index) => point.value !== null && <circle key={point.day} cx={x(index)} cy={y(point.value)} r={hover === index ? 6 : 4} className="chart-dot" />)}
        {points.map((point, index) => <text key={`label-${point.day}`} x={x(index)} y={H - 10} textAnchor="middle" className="chart-label">{dateLabel(point.day)}</text>)}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={M.top} y2={M.top + innerH} className="chart-crosshair" />}
        <rect x={M.left - 20} y={M.top} width={innerW + 40} height={innerH} fill="transparent" onMouseMove={track} onMouseLeave={() => setHover(null)} />
      </svg>
      {hovered && hover !== null && (
        <div className="chart-tooltip" style={{ left: `${(x(hover) / W) * 100}%` }} role="presentation">
          <strong>{dateLabel(hovered.day)}</strong>
          <span>{pointLabel(hovered)}</span>
          <small>{integer(hovered.numerator)} of {integer(hovered.denominator)} {basis}</small>
        </div>
      )}
    </div>
  );
}

/** Tiny trend glyph for a KPI tile. Decorative: the tile states the value, and the Visibility page has the full table. */
export function Sparkline({ values }: { values: Array<number | null> }) {
  const domain = chartDomain(values);
  if (!domain || values.length < 2) return null;
  const width = 120;
  const height = 34;
  const x = (index: number) => 3 + index * ((width - 6) / (values.length - 1));
  const y = (value: number) => 3 + (1 - (value - domain.min) / (domain.max - domain.min)) * (height - 6);
  const path = values.map((value, index) => {
    if (value === null) return "";
    const previous = values[index - 1];
    return `${previous !== null && previous !== undefined ? "L" : "M"}${x(index).toFixed(1)},${y(value).toFixed(1)}`;
  }).join(" ");
  const lastIndex = values.length - 1 - [...values].reverse().findIndex((value) => value !== null);
  const last = values[lastIndex];
  return (
    <svg className="sparkline" viewBox={`0 0 ${width} ${height}`} aria-hidden="true" focusable="false">
      <path d={path} />
      {last !== null && last !== undefined && <circle cx={x(lastIndex)} cy={y(last)} r="3" />}
    </svg>
  );
}

/** Per-day stacked columns of cell states. Every segment is also listed in the legend and the table view. */
export function StateColumns({ days }: { days: Array<{ day: string; states: Partial<Record<CellState, number>>; expected: number }> }) {
  const [hover, setHover] = useState<number | null>(null);
  const titleId = useId();
  const height = 180;
  const max = Math.max(1, ...days.map((day) => day.expected));
  return (
    <div className="state-columns" aria-labelledby={titleId}>
      <span id={titleId} className="sr-only">Cell states by day</span>
      <ul className="legend" aria-label="Legend">
        {cellStateOrder.map((state) => <li key={state}><span className={`swatch fill-${state}`} aria-hidden="true" />{stateLabel(state)}</li>)}
      </ul>
      <div className="columns" style={{ height }} onMouseLeave={() => setHover(null)}>
        {days.map((day, index) => (
          <div className="column" key={day.day} onMouseEnter={() => setHover(index)}>
            <div className="column-stack" style={{ height: `${(day.expected / max) * 100}%` }}>
              {cellStateOrder.map((state) => {
                const count = day.states[state] ?? 0;
                return count > 0 ? <span key={state} className={`segment fill-${state}`} style={{ flexGrow: count }} /> : null;
              })}
            </div>
            <span className="column-label">{dateLabel(day.day)}</span>
            {hover === index && (
              <div className="chart-tooltip column-tooltip" role="presentation">
                <strong>{dateLabel(day.day)}</strong>
                {cellStateOrder.filter((state) => day.states[state]).map((state) => <span key={state}>{day.states[state]} {stateLabel(state)}</span>)}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

/** Horizontal bars around a zero line. Values are signed slot-share changes; null stays an explicit "unmeasured". */
export function DivergingBars({ rows, label }: { rows: Array<{ key: string; name: string; value: number | null; detail: string }>; label: string }) {
  const max = Math.max(0.0001, ...rows.map((row) => Math.abs(row.value ?? 0)));
  return (
    <ul className="diverging" aria-label={label}>
      {rows.map((row) => {
        const width = row.value === null ? 0 : (Math.abs(row.value) / max) * 50;
        const positive = (row.value ?? 0) >= 0;
        return (
          <li key={row.key} title={row.detail}>
            <span className="diverging-name">{row.name}</span>
            <span className="diverging-track" aria-hidden="true">
              <span className="diverging-axis" />
              {row.value !== null && <span className={positive ? "diverging-bar gain" : "diverging-bar drop"} style={positive ? { left: "50%", width: `${width}%` } : { right: "50%", width: `${width}%` }} />}
            </span>
            <span className="diverging-value">{row.value === null ? "unmeasured" : `${row.value > 0 ? "+" : ""}${(row.value * 100).toFixed(1)} pts`}</span>
          </li>
        );
      })}
    </ul>
  );
}
