import Chart from "chart.js/auto";
import { Component, useEffect, useRef } from "react";
import { LABEL_INFO, REVIEW_INFO, month as fmtMonth } from "./api.js";

/** A crash inside one page shows a message instead of blanking the whole app. */
export class PageBoundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  componentDidUpdate(prev) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="error" role="alert">
        <p>This page hit an error: {this.state.error.message}</p>
        <button className="btn-quiet" onClick={() => this.setState({ error: null })}>Try again</button>
      </div>
    );
  }
}

export function Loading({ what = "Loading" }) {
  return <p className="loading" role="status">{what}…</p>;
}

export function ErrorNote({ error, retry }) {
  return (
    <div className="error" role="alert">
      <p>{error.message}</p>
      {retry && <button className="btn-quiet" onClick={retry}>Try again</button>}
    </div>
  );
}

export function Empty({ children }) {
  return <p className="empty">{children}</p>;
}

/** Risk / verdict pill. tone: "high" | "moderate" | "low" | "neutral". Always shows the word, not only colour. */
export function Pill({ tone = "neutral", children }) {
  return <span className={`pill pill-${tone}`}>{children}</span>;
}

export function Pager({ total, limit, offset, onChange }) {
  if (total <= limit) return null;
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.ceil(total / limit);
  return (
    <nav className="pager" aria-label="Pages">
      <button className="btn-quiet" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</button>
      <span>Page {page} of {pages.toLocaleString()}</span>
      <button className="btn-quiet" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next</button>
    </nav>
  );
}

/**
 * The one bold element: a rubber-stamp verdict. Use it for the headline number only, once per screen.
 * tone matches the pill tones; rim is the text that runs around the edge.
 */
export function Stamp({ value, caption, tone = "neutral", rim = "VERIFIED  ✦  RULE-CHECKED  ✦  OFFICIAL DATA  ✦  ", size = 168, label }) {
  return (
    <svg className={`stamp stamp-${tone}`} width={size} height={size} viewBox="0 0 200 200" role="img" aria-label={label || `${value} ${caption}`}>
      <defs><path id={`rim-${tone}`} d="M100,100 m-78,0 a78,78 0 1,1 156,0 a78,78 0 1,1 -156,0" /></defs>
      <circle cx="100" cy="100" r="96" className="stamp-line" strokeWidth="4" />
      <circle cx="100" cy="100" r="64" className="stamp-line" strokeWidth="2" />
      <text className="stamp-rim" aria-hidden="true"><textPath href={`#rim-${tone}`} textLength="486">{rim}</textPath></text>
      <text x="100" y="110" textAnchor="middle" className="stamp-value" aria-hidden="true">{value}</text>
      <text x="100" y="138" textAnchor="middle" className="stamp-caption" aria-hidden="true">{caption}</text>
    </svg>
  );
}

const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
export const COLORS = {
  ink: () => css("--ink"), blue: () => css("--blue"), blueWash: () => css("--blue-wash"), high: () => css("--high"),
  moderate: () => css("--moderate"), low: () => css("--low"), muted: () => css("--muted"),
};

/** Thin Chart.js wrapper: themed from CSS variables, recreated when config changes. Memoise data/options in callers. */
export function ChartBox({ type, data, options, height = 240, label }) {
  const ref = useRef(null);
  useEffect(() => {
    Chart.defaults.font.family = "'Public Sans', system-ui, sans-serif";
    Chart.defaults.color = css("--muted");
    Chart.defaults.borderColor = css("--rule");
    const chart = new Chart(ref.current, {
      type, data,
      options: { responsive: true, maintainAspectRatio: false, animation: false,
                 plugins: { legend: { display: data.datasets.length > 1, position: "bottom" } }, ...options },
    });
    return () => chart.destroy();
  }, [type, data, options]);
  return (
    <div className="chart" style={{ height }}>
      <canvas ref={ref} role="img" aria-label={label} />
    </div>
  );
}

// ---------- TollGuard pieces ----------

export function LabelPill({ label }) {
  const i = LABEL_INFO[label];
  return i ? <Pill tone={i.tone}>{i.name}</Pill> : <span className="muted">—</span>;
}

export function ReviewPill({ outcome }) {
  const i = REVIEW_INFO[outcome || "open"];
  return <Pill tone={i.tone}>{i.name}</Pill>;
}

/** 0..1 bar next to a number; never the only signal. */
export function Meter({ value }) {
  const v = Math.max(0, Math.min(1, value || 0));
  return <span className="meter" aria-hidden="true"><i style={{ width: `${v * 100}%` }} /></span>;
}

export function MonthSelect({ months, value, onChange }) {
  return (
    <label>Month
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {[...months].reverse().map((m) => <option key={m.month} value={m.month.slice(0, 7)}>{fmtMonth(m.month)}</option>)}
      </select>
    </label>
  );
}

/**
 * Plain SVG dot map of plazas by lat/lon (equirectangular over India's bounding box). No tiles, no library.
 * Flagged plazas are drawn last so they sit on top; each dot links to its case file.
 */
export function PlazaMap({ points, onPick }) {
  const [W, H] = [520, 560];
  const [lon0, lon1, lat0, lat1] = [68, 97.5, 6.5, 35.5];
  const x = (lon) => ((lon - lon0) / (lon1 - lon0)) * W;
  const y = (lat) => H - ((lat - lat0) / (lat1 - lat0)) * H;
  const order = { normal: 0, outage: 1, regional: 2, lead: 3 };
  const pts = [...points].sort((a, b) => order[a.label] - order[b.label]);
  const n = (k) => points.filter((p) => p.label === k).length;
  return (
    <figure style={{ margin: 0 }}>
      <svg className="map" viewBox={`0 0 ${W} ${H}`} role="img"
           aria-label={`Map of ${points.length} toll plazas: ${n("lead")} leads, ${n("regional")} regional, ${n("outage")} outages`}>
        {pts.map((p) => (
          <circle key={p.plaza_id} cx={x(p.lon)} cy={y(p.lat)} r={p.label === "normal" ? 2.2 : 4.2}
                  className={`dot-${p.label}`} onClick={() => onPick?.(p)} style={{ cursor: p.label !== "normal" ? "pointer" : "default" }}>
            <title>{p.name} — {LABEL_INFO[p.label]?.name}</title>
          </circle>
        ))}
      </svg>
      <ul className="legend">
        {["lead", "regional", "outage", "normal"].map((k) => <li key={k}><i className={k} />{LABEL_INFO[k].name} ({n(k)})</li>)}
      </ul>
    </figure>
  );
}
