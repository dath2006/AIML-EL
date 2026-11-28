// Plaza registry: search by name / PIU / ID / old spelling.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { COORD_INFO, month, num, qs, useApi } from "../api.js";
import { Empty, ErrorNote, Loading, Pager } from "../components.jsx";

const LIMIT = 25;

export default function Plazas() {
  const [params, setParams] = useSearchParams();
  const f = { q: params.get("q") || "", offset: params.get("offset") || "" };
  const [q, setQ] = useState(f.q);
  useEffect(() => { setQ(f.q); }, [f.q]);
  const res = useApi(`/plazas?${qs({ ...f, limit: LIMIT })}`);

  const set = (k, v) => {
    const next = new URLSearchParams(params);
    v ? next.set(k, v) : next.delete(k);
    if (k !== "offset") next.delete("offset");
    setParams(next);
  };

  return (
    <>
      <h1>Toll plazas</h1>
      <p className="lede">Every plaza in the IHMCL FASTag reports, with a stable ID that survives name and PIU changes.</p>
      <form className="filters" role="search" onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }}>
        <label>Search
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, PIU, old spelling or ID" />
        </label>
        <button className="btn">Search</button>
        {f.q && <button type="button" className="btn-quiet" onClick={() => set("q", "")}>Clear</button>}
      </form>

      {res.loading && <Loading what="Loading plazas" />}
      {res.error && <ErrorNote error={res.error} retry={res.reload} />}
      {res.data && !res.data.rows.length && <Empty>No plaza matches “{f.q}”. Try part of the name, or the PIU town.</Empty>}
      {res.data?.rows.length > 0 && (
        <>
          <p className="muted">{num(res.data.total)} plazas{f.q && <> matching “{f.q}”</>}.</p>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Plaza</th><th>Region</th><th>In data</th><th>Location</th><th className="num">Months flagged as lead</th></tr></thead>
              <tbody>
                {res.data.rows.map((r) => (
                  <tr key={r.plaza_id}>
                    <td><Link to={`/plazas/${r.plaza_id}`}>{r.name}</Link><span className="cell-sub">{r.plaza_id}{r.nh_no && ` · NH ${r.nh_no}`}{r.project_type && ` · ${r.project_type}`}</span></td>
                    <td>{r.piu}<span className="cell-sub">{r.ro}</span></td>
                    <td>{month(r.first_month)} – {month(r.last_month)}</td>
                    <td>{COORD_INFO[r.coord_quality]}</td>
                    <td className="num">{num(r.lead_months)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager total={res.data.total} limit={LIMIT} offset={Number(f.offset) || 0} onChange={(o) => set("offset", String(o))} />
        </>
      )}
    </>
  );
}
