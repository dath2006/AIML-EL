// Ranked audit queue: month + search + region filters, label tabs with counts, table, pager. All state in the URL.
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CLASS_NAMES, LABEL_INFO, money, month, num, qs, useApi, ym } from "../api.js";
import { Empty, ErrorNote, LabelPill, Loading, Meter, MonthSelect, Pager, ReviewPill } from "../components.jsx";

const LIMIT = 25;
const TABS = ["lead", "regional", "outage", "normal"];

export default function Queue() {
  const [params, setParams] = useSearchParams();
  const months = useApi("/months");
  const regions = useApi("/regions");
  const latest = months.data ? ym(months.data[months.data.length - 1].month) : "";
  const f = {
    month: params.get("month") || latest, q: params.get("q") || "", ro: params.get("ro") || "",
    sort: params.get("sort") || "priority", offset: params.get("offset") || "",
  };
  const tab = TABS.includes(params.get("tab")) ? params.get("tab") : "lead";

  const [q, setQ] = useState(f.q);
  useEffect(() => { setQ(f.q); }, [f.q]);

  const ready = !!f.month;
  const res = useApi(ready ? `/queue?${qs({ ...f, label: tab, limit: LIMIT })}` : null);
  const counts = useApi(ready ? `/queue/counts?${qs({ month: f.month, q: f.q, ro: f.ro })}` : null);

  const set = (k, v) => {
    const next = new URLSearchParams(params);
    v ? next.set(k, v) : next.delete(k);
    if (k !== "offset") next.delete("offset");
    setParams(next);
  };

  const tabRefs = useRef([]);
  const onTabKey = (e, i) => {
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!d) return;
    const j = (i + d + TABS.length) % TABS.length;
    set("tab", TABS[j]);
    tabRefs.current[j]?.focus();
  };

  return (
    <>
      <h1>Audit queue</h1>
      <p className="lede">
        Plaza-months where recorded FASTag traffic fell below what the model expected. Open a row to see the
        evidence and record a decision.
      </p>

      {months.error && <ErrorNote error={months.error} retry={months.reload} />}
      <form className="filters" role="search" onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }}>
        {months.data && <MonthSelect months={months.data} value={f.month} onChange={(v) => set("month", v)} />}
        <label>Search
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Plaza, PIU or ID" />
        </label>
        <label>Regional office
          <select value={f.ro} onChange={(e) => set("ro", e.target.value)}>
            <option value="">All regions</option>
            {regions.data?.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </label>
        <label>Sort
          <select value={f.sort} onChange={(e) => set("sort", e.target.value)}>
            <option value="priority">Audit priority</option>
            <option value="exposure">Rupee gap</option>
            <option value="z">Strongest anomaly</option>
            <option value="name">Name</option>
          </select>
        </label>
        <button className="btn">Search</button>
      </form>

      <div className="tabs" role="tablist" aria-label="Flag type">
        {TABS.map((t, i) => (
          <button key={t} role="tab" ref={(el) => (tabRefs.current[i] = el)} type="button"
                  aria-selected={t === tab} aria-controls="queue-panel" tabIndex={t === tab ? 0 : -1}
                  onClick={() => set("tab", t)} onKeyDown={(e) => onTabKey(e, i)}>
            {LABEL_INFO[t].name}{counts.data && <span className="tab-count">{num(counts.data[t])}</span>}
          </button>
        ))}
      </div>
      <p className="tab-note muted">{LABEL_INFO[tab].note}</p>

      <div id="queue-panel" role="tabpanel">
        {(res.loading || months.loading) && <Loading what="Loading queue" />}
        {res.error && <ErrorNote error={res.error} retry={res.reload} />}
        {res.data && !res.data.rows.length && (
          <Empty>Nothing here for {month(f.month)}. Try another month, clear the search, or pick another tab.</Empty>
        )}
        {res.data?.rows.length > 0 && (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Plaza</th><th>Classes below expected</th><th className="num">Rupee gap</th>
                    <th className="num">Lowest z</th><th className="num">Priority</th><th>Decision</th>
                  </tr>
                </thead>
                <tbody>
                  {res.data.rows.map((r) => (
                    <tr key={r.plaza_id}>
                      <td>
                        <Link to={`/plazas/${r.plaza_id}/${ym(r.month)}`}>{r.name}</Link>
                        <span className="cell-sub">{r.piu} · {r.ro}{r.project_type ? ` · ${r.project_type}` : ""}</span>
                      </td>
                      <td>
                        {r.flagged.length ? r.flagged.map((c) => CLASS_NAMES[c] || c).join(", ") : <span className="muted">—</span>}
                        {r.pass_data && <span className="cell-sub">Car series excluded (pass-file error)</span>}
                      </td>
                      <td className="num">{money(r.exposure_rs)}</td>
                      <td className="num">{num(r.z_min, 1)}</td>
                      <td className="num">{r.priority != null ? <>{num(r.priority)}<Meter value={r.priority / 100} /></> : "—"}</td>
                      <td>{tab === "normal" ? <LabelPill label="normal" /> : <ReviewPill outcome={r.review} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager total={res.data.total} limit={LIMIT} offset={Number(f.offset) || 0} onChange={(o) => set("offset", String(o))} />
          </>
        )}
      </div>
    </>
  );
}
