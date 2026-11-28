// Plaza profile: key facts, revenue trend, flag history (links to case files), neighbours, notified rates.
import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { CLASS_NAMES, COORD_INFO, money, month, num, useApi, ym } from "../api.js";
import { ChartBox, COLORS, Empty, ErrorNote, LabelPill, Loading, ReviewPill } from "../components.jsx";

export default function Plaza() {
  const { id } = useParams();
  const res = useApi(`/plazas/${id}`);
  const series = useApi(`/plazas/${id}/series?cls=ALL`);

  const chart = useMemo(() => series.data && {
    labels: series.data.rows.map((r) => month(r.month)),
    datasets: [{ label: "FASTag revenue (₹ lakh)", data: series.data.rows.map((r) => r.amount / 1e5),
                 borderColor: COLORS.ink(), backgroundColor: COLORS.ink(), pointRadius: 1.5, tension: .2 }],
  }, [series.data]);
  const opts = useMemo(() => ({ scales: { y: { title: { display: true, text: "₹ lakh per month" } } } }), []);

  if (res.loading) return <Loading what="Loading plaza" />;
  if (res.error) return (<><p><Link to="/plazas">← All plazas</Link></p><ErrorNote error={res.error} retry={res.reload} /></>);
  const d = res.data;
  const flagged = d.history.filter((h) => h.label !== "normal");

  return (
    <>
      <p><Link to="/plazas">← All plazas</Link></p>
      <h1>{d.name}</h1>
      <ul className="meta-line">
        <li>{d.plaza_id}</li><li>{d.piu} PIU · {d.ro}</li>{d.nh_no && <li>NH {d.nh_no}</li>}
      </ul>

      <div className="cols">
        <section aria-labelledby="facts-h">
          <h2 id="facts-h">Key facts</h2>
          <div className="fact-group">
            <dl>
              <div><dt>In FASTag data</dt><dd>{month(d.first_month)} – {month(d.last_month)} ({num(d.n_months)} months)</dd></div>
              <div><dt>Contract type</dt><dd>{d.project_type || "—"}</dd></div>
              <div><dt>Location</dt><dd>{COORD_INFO[d.coord_quality]}{d.lat != null && <span className="cell-sub">{num(d.lat, 4)}, {num(d.lon, 4)}</span>}</dd></div>
              <div><dt>Neighbours to compare</dt><dd>{num(d.n_neighbours)}</dd></div>
              <div><dt>Months flagged</dt><dd>{num(flagged.length)} of {num(d.history.length)} scored</dd></div>
              {d.mlff_from && <div><dt>Barrier-less (MLFF) from</dt><dd>{month(d.mlff_from)} — structural break</dd></div>}
              {d.aliases && d.aliases !== d.name && <div><dt>Other spellings</dt><dd>{d.aliases}</dd></div>}
            </dl>
          </div>
        </section>
        <section aria-labelledby="rev-h">
          <h2 id="rev-h">Revenue trend</h2>
          {series.loading && <Loading />}
          {series.error && <ErrorNote error={series.error} retry={series.reload} />}
          {chart && <ChartBox type="line" data={chart} options={opts} height={260} label="Monthly FASTag revenue for this plaza" />}
        </section>
      </div>

      <section aria-labelledby="hist-h">
        <h2 id="hist-h">Flag history</h2>
        <p className="muted">Every scored month where this plaza was flagged. Open a month for its case file.</p>
        {!flagged.length ? <Empty>No flags in any scored month ({num(d.history.length)} months checked).</Empty> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Month</th><th>Flag</th><th>Classes</th><th className="num">Gap</th><th className="num">Priority</th><th>Decision</th></tr></thead>
              <tbody>
                {flagged.map((h) => (
                  <tr key={h.month}>
                    <td><Link to={`/plazas/${d.plaza_id}/${ym(h.month)}`}>{month(h.month)}</Link></td>
                    <td><LabelPill label={h.label} /></td>
                    <td>{h.flagged.map((c) => CLASS_NAMES[c]).join(", ") || "—"}</td>
                    <td className="num">{money(h.exposure_rs)}</td>
                    <td className="num">{num(h.priority)}</td>
                    <td><ReviewPill outcome={h.review} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="cols">
        <section aria-labelledby="nb-h">
          <h2 id="nb-h">Neighbours</h2>
          {!d.neighbours.length ? <Empty>No plazas within 120 km.</Empty> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Plaza</th><th className="num">Distance</th></tr></thead>
                <tbody>{d.neighbours.map((n) => (
                  <tr key={n.neighbour_id}><td><Link to={`/plazas/${n.neighbour_id}`}>{n.name}</Link><span className="cell-sub">{n.piu}</span></td>
                    <td className="num">{num(n.km)} km</td></tr>))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <section aria-labelledby="rate-h">
          <h2 id="rate-h">Notified single-journey rates</h2>
          {!d.rates.length ? <Empty>No official rate matched for this plaza.</Empty> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Class</th><th className="num">Rate</th></tr></thead>
                <tbody>{d.rates.map((r) => (
                  <tr key={r.vehicle_class}><td>{CLASS_NAMES[r.vehicle_class]}</td><td className="num">₹{num(r.rate_single)}</td></tr>))}
                </tbody>
              </table>
            </div>
          )}
          <p className="muted" style={{ marginTop: ".5rem" }}>FY 2026-27 snapshot from NHAI RajMargyatra (community mirror).</p>
        </section>
      </div>
    </>
  );
}
