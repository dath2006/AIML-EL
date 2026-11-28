// Command centre: goal-first h1, plaza search, key facts, map + top leads, trend.
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { money, month, num, useApi, ym } from "../api.js";
import { ChartBox, COLORS, Empty, ErrorNote, LabelPill, Loading, PlazaMap } from "../components.jsx";

export default function Home({ stats }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const s = stats.data;
  const latest = s ? ym(s.latest_month) : null;
  const top = useApi(latest ? `/queue?label=lead&sort=priority&limit=8&month=${latest}` : null);
  const pts = useApi(latest ? `/map?month=${latest}` : null);
  const months = useApi("/months");

  const trend = useMemo(() => months.data && {
    labels: months.data.map((m) => month(m.month)),
    datasets: [
      { label: "Leads", data: months.data.map((m) => m.lead), backgroundColor: COLORS.high(), stack: "a" },
      { label: "Regional", data: months.data.map((m) => m.regional), backgroundColor: COLORS.moderate(), stack: "a" },
      { label: "Outages", data: months.data.map((m) => m.outage), backgroundColor: COLORS.muted(), stack: "a" },
    ],
  }, [months.data]);
  const trendOpts = useMemo(() => ({ scales: { x: { stacked: true }, y: { stacked: true, title: { display: true, text: "Plazas flagged" } } } }), []);

  return (
    <>
      <section className="hero">
        <h1>Which toll plazas should auditors check first?</h1>
        <p className="lede">
          TollGuard compares every plaza's FASTag traffic with what a model expected from its own history and its
          neighbours, then ranks the gaps by rupees at stake. Each flag comes with the evidence behind it.
        </p>
        <form className="search-big" role="search" onSubmit={(e) => { e.preventDefault(); nav(`/plazas?q=${encodeURIComponent(q.trim())}`); }}>
          <label style={{ flex: 1, display: "flex" }}>
            <span className="skip">Find a toll plaza</span>
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Plaza name, PIU or ID (e.g. Nawabganj, Varanasi, P0896)" />
          </label>
          <button className="btn">Find plaza</button>
        </form>
        {stats.loading && <Loading what="Loading summary" />}
        {stats.error && <ErrorNote error={stats.error} retry={stats.reload} />}
        {s && (
          <ul className="facts">
            <li><b>{num(s.plazas)}</b><span>toll plazas tracked</span></li>
            <li><b>{num(s.panel_months)}</b><span>months of data ({month(s.panel_from)} – {month(s.panel_to)})</span></li>
            <li><b>{num(s.leads_latest)}</b><span>leads in {month(s.latest_month)}</span></li>
            <li><b>{money(s.exposure_latest_rs)}</b><span>gap behind those leads</span></li>
          </ul>
        )}
      </section>

      {s && (
        <div className="cols">
          <section aria-labelledby="top-h">
            <h2 id="top-h">Check these first — {month(s.latest_month)}</h2>
            <p className="muted">Highest audit priority among this month's leads. <Link to="/queue">Full queue →</Link></p>
            {top.loading && <Loading />}
            {top.error && <ErrorNote error={top.error} retry={top.reload} />}
            {top.data && !top.data.rows.length && <Empty>No leads this month.</Empty>}
            {top.data?.rows.length > 0 && (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Plaza</th><th className="num">Gap</th><th className="num">Priority</th></tr></thead>
                  <tbody>
                    {top.data.rows.map((r) => (
                      <tr key={r.plaza_id}>
                        <td><Link to={`/plazas/${r.plaza_id}/${ym(r.month)}`}>{r.name}</Link><span className="cell-sub">{r.piu}</span></td>
                        <td className="num">{money(r.exposure_rs)}</td>
                        <td className="num">{num(r.priority)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          <section aria-labelledby="map-h">
            <h2 id="map-h">Where the flags are</h2>
            <p className="muted">Each dot is a plaza; click a coloured dot to open its case file.</p>
            {pts.loading && <Loading what="Loading map" />}
            {pts.error && <ErrorNote error={pts.error} retry={pts.reload} />}
            {pts.data && <PlazaMap points={pts.data} onPick={(p) => p.label !== "normal" && nav(`/plazas/${p.plaza_id}/${latest}`)} />}
          </section>
        </div>
      )}

      <section aria-labelledby="trend-h">
        <h2 id="trend-h">Flags per month</h2>
        <p className="muted">
          Months are scored walk-forward: each month is predicted by a model trained only on earlier months. About
          1,050 plazas are scored each month. <LabelPill label="lead" /> <LabelPill label="regional" /> <LabelPill label="outage" />
        </p>
        {months.loading && <Loading />}
        {months.error && <ErrorNote error={months.error} retry={months.reload} />}
        {trend && <ChartBox type="bar" data={trend} options={trendOpts} height={260} label="Stacked bar chart of flagged plazas per month by label" />}
      </section>
    </>
  );
}
