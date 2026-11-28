// Case file for one plaza-month: verdict stamp + how the priority was built, three amounts, evidence by class,
// neighbour comparison, trend, next steps, auditor decision.
import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, change, CLASS_NAMES, COORD_INFO, LABEL_INFO, money, month, num, REVIEW_INFO, useApi } from "../api.js";
import { ChartBox, COLORS, ErrorNote, LabelPill, Loading, Meter, ReviewPill, Stamp } from "../components.jsx";

const STAMP = {
  lead: (d) => ({ value: num(d.priority), caption: "AUDIT PRIORITY", tone: "high" }),
  regional: (d) => ({ value: num(d.priority), caption: "REGIONAL", tone: "moderate" }),
  outage: () => ({ value: "OPS", caption: "OUTAGE", tone: "neutral" }),
  normal: () => ({ value: "OK", caption: "IN RANGE", tone: "low" }),
};

export default function Case() {
  const { id, month: m } = useParams();
  const res = useApi(`/plazas/${id}/case/${m}`);
  if (!res.data && res.loading) return <Loading what="Loading case file" />;
  if (!res.data && res.error) return (<><p><Link to="/queue">← Audit queue</Link></p><ErrorNote error={res.error} retry={res.reload} /></>);
  return <CaseBody d={res.data} reload={res.reload} />;
}

function CaseBody({ d, reload }) {
  const p = d.plaza;
  const st = STAMP[d.label](d);
  const a = d.amounts;
  const ym = d.month.slice(0, 7);

  return (
    <>
      <p className="no-print"><Link to={`/queue?month=${ym}&tab=${d.label}`}>← Audit queue, {month(d.month)}</Link></p>
      <h1>{p.name}</h1>
      <ul className="meta-line">
        <li>Case file for <b>{month(d.month)}</b></li>
        <li>{p.piu} PIU · {p.ro}</li>
        {p.nh_no && <li>NH {p.nh_no}</li>}
        {p.project_type && <li>{p.project_type}</li>}
        <li><Link to={`/plazas/${p.plaza_id}`}>{p.plaza_id} — plaza history</Link></li>
        <li className="no-print"><button className="btn-quiet" onClick={() => window.print()}>Print / save as PDF</button></li>
      </ul>

      <section aria-labelledby="verdict-h">
        <h2 id="verdict-h">Verdict</h2>
        <div className="score-panel">
          <p className="panel-kind">Audit priority, rule-based (0–100)</p>
          <div className="panel-head">
            <Stamp value={st.value} caption={st.caption} tone={st.tone}
                   rim={`TOLLGUARD AI  ✦  ${month(d.month).toUpperCase()}  ✦  ${LABEL_INFO[d.label].name.toUpperCase()}  ✦  `}
                   label={`${LABEL_INFO[d.label].name}${d.priority != null ? `, audit priority ${num(d.priority)} of 100` : ""}`} />
            <div>
              <p><LabelPill label={d.label} /> {d.rank ? <>Rank <b>#{num(d.rank)}</b> of this month's leads by rupee gap.</> : null}</p>
              <p style={{ marginTop: ".5rem" }}>{LABEL_INFO[d.label].note}</p>
              {d.flagged.length > 0 && (
                <p style={{ marginTop: ".5rem" }}>
                  Below expected: <b>{d.flagged.map((c) => CLASS_NAMES[c]).join(", ")}</b>. Lowest z-score {num(d.z_min, 1)}
                  {" "}(flag threshold {d.threshold_z}).
                </p>
              )}
            </div>
          </div>
          {d.priority != null && (
            <div className="table-wrap">
              <table>
                <caption className="skip">How the audit priority was built</caption>
                <thead><tr><th>Part</th><th className="num">Score (0–1)</th><th className="num">Weight</th><th className="num">Points</th></tr></thead>
                <tbody>
                  {d.priority_parts.map((x) => (
                    <tr key={x.key}>
                      <td>{x.name}<span className="cell-sub">{x.rule}</span></td>
                      <td className="num">{num(x.value, 2)}<Meter value={x.value} /></td>
                      <td className="num">{num(x.weight * 100)}%</td>
                      <td className="num">{num((x.value || 0) * x.weight * 100, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {d.label === "regional" && <p className="muted" style={{ marginTop: ".75rem" }}>Regional flags are scaled by 0.6: a shared cause is more likely.</p>}
        </div>
      </section>

      <section aria-labelledby="amt-h">
        <h2 id="amt-h">How much is at stake</h2>
        <p className="muted">Three separate amounts. A gap is not a loss: only an auditor's decision can confirm one.</p>
        <ul className="amounts">
          <li><b>{money(a.observed_rs)}</b><span>Observed gap: (expected − recorded vehicles) × usual fee, flagged classes</span></li>
          <li><b>{money(a.explained_rules_rs + a.explained_auditor_rs)}</b><span>Explained: outage or pass-file rules{a.explained_auditor_rs ? ", plus auditor" : ""}</span></li>
          <li className={a.unexplained_rs > 0 ? "is-high" : ""}><b>{money(a.unexplained_rs)}</b><span>Unexplained: still needs an answer</span></li>
          <li className={a.confirmed_rs != null ? "is-high" : ""}><b>{a.confirmed_rs != null ? money(a.confirmed_rs) : "Not yet"}</b><span>Confirmed loss (after audit only)</span></li>
        </ul>
      </section>

      <section aria-labelledby="ev-h">
        <h2 id="ev-h">Evidence by vehicle class</h2>
        <div className="score-panel estimate">
          <p className="panel-kind">Expected traffic, ML estimate (LightGBM quantile forecast, p10–p90)</p>
          <p className="muted">
            Expected vehicles come from a model trained only on earlier months, using the plaza's own history and its
            neighbours' change that month. z = (recorded − expected) ÷ band width, on a log scale. Cars count paid trips only
            (Annual Pass trips removed).
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Class</th><th className="num">Recorded</th><th className="num">Expected (range)</th><th className="num">z</th>
                  <th className="num">Change vs last month</th><th className="num">Fee / notified rate</th><th className="num">Gap</th>
                </tr>
              </thead>
              <tbody>
                {d.classes.map((c) => (
                  <tr key={c.vehicle_class}>
                    <td>{CLASS_NAMES[c.vehicle_class]}{c.flag && <span className="cell-sub neg">Below expected</span>}
                      {c.pass_data && <span className="cell-sub">Excluded: pass-file error</span>}</td>
                    <td className="num">{num(c.actual)}</td>
                    <td className="num">{num(c.expected)}<span className="cell-sub">{num(c.low)} – {num(c.high)}</span></td>
                    <td className={`num ${c.flag ? "neg" : ""}`}>{num(c.z, 1)}</td>
                    <td className="num">{change(c.own_mom)}<span className="cell-sub">neighbours {change(c.neighbour_mom)} (n={c.neighbour_n})</span></td>
                    <td className="num">
                      {c.fee != null ? `₹${num(c.fee)}` : "—"}{c.rate ? ` / ₹${num(c.rate)}` : ""}
                      <span className="cell-sub">{c.fee_ratio != null ? `${num(c.fee_ratio, 2)}× rate` : `usual ₹${num(c.usual_fee)}`}</span>
                    </td>
                    <td className="num">{money(c.gap_rs)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted" style={{ marginTop: ".75rem" }}>
            Fee vs notified rate is shown from April 2026 only (rates are a FY 2026-27 snapshot). Typical ratio is
            0.86–0.94 because return and monthly passes are discounted.
          </p>
        </div>
      </section>

      <section aria-labelledby="nb-h">
        <h2 id="nb-h">Compared with neighbouring plazas</h2>
        <p>
          All classes, month on month: this plaza <b>{change(d.neighbours.own_mom)}</b>, neighbours' median{" "}
          <b>{change(d.neighbours.median_mom)}</b>. A plaza that falls while its neighbours hold steady is the
          strongest sign that something local needs explaining.
        </p>
        {d.neighbours.rows.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Neighbour</th><th className="num">Distance</th><th className="num">Change vs last month</th><th>Flag this month</th></tr></thead>
              <tbody>
                {d.neighbours.rows.map((n) => (
                  <tr key={n.neighbour_id}>
                    <td><Link to={`/plazas/${n.neighbour_id}`}>{n.name}</Link></td>
                    <td className="num">{num(n.km)} km</td>
                    <td className="num">{change(n.mom)}</td>
                    <td>{n.label ? <LabelPill label={n.label} /> : <span className="muted">Not scored</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="empty">No neighbouring plazas within 120 km.</p>}
        <p className="muted" style={{ marginTop: ".5rem" }}>Location: {COORD_INFO[p.coord_quality]}. Neighbours within 120 km, up to 8.</p>
      </section>

      <Trend plazaId={p.plaza_id} focus={d.month} flagged={d.flagged} />

      <section aria-labelledby="next-h">
        <h2 id="next-h">What to verify next</h2>
        <ol className="steps">{d.next_steps.map((s) => <li key={s}>{s}</li>)}</ol>
      </section>

      <Decision d={d} ym={ym} onSaved={reload} />
    </>
  );
}

function Trend({ plazaId, focus, flagged }) {
  const [params, setParams] = useSearchParams();
  const cls = params.get("cls") || flagged[0] || "ALL";
  const s = useApi(`/plazas/${plazaId}/series?cls=${cls}`);
  const chart = useMemo(() => {
    if (!s.data) return null;
    const rows = s.data.rows.filter((r) => r.month >= "2024-01");
    return {
      labels: rows.map((r) => month(r.month)),
      datasets: [
        { label: "Recorded", data: rows.map((r) => r.actual), borderColor: COLORS.ink(), backgroundColor: COLORS.ink(), tension: .2,
          pointRadius: rows.map((r) => (r.month === focus ? 6 : 2)), pointBackgroundColor: rows.map((r) => (r.month === focus ? COLORS.high() : COLORS.ink())) },
        { label: "Expected", data: rows.map((r) => r.expected), borderColor: COLORS.blue(), borderDash: [6, 4], pointRadius: 0, tension: .2 },
        { label: "Expected range (p10–p90)", data: rows.map((r) => r.high), borderColor: "transparent", backgroundColor: COLORS.blueWash(), fill: "+1", pointRadius: 0 },
        { label: "low", data: rows.map((r) => r.low), borderColor: "transparent", pointRadius: 0, fill: false },
      ],
    };
  }, [s.data, focus]);
  const opts = useMemo(() => ({
    plugins: { legend: { display: true, position: "bottom", labels: { filter: (i) => i.text !== "low" } } },
    scales: { y: { title: { display: true, text: "Paid vehicles per month" } } },
  }), []);
  const set = (v) => { const n = new URLSearchParams(params); n.set("cls", v); setParams(n, { replace: true }); };

  return (
    <section aria-labelledby="trend-h">
      <h2 id="trend-h">Recorded vs expected over time</h2>
      <div className="filters no-print">
        <label>Vehicle class
          <select value={cls} onChange={(e) => set(e.target.value)}>
            {Object.entries(CLASS_NAMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
      </div>
      {s.loading && <Loading what="Loading trend" />}
      {s.error && <ErrorNote error={s.error} retry={s.reload} />}
      {chart && <ChartBox type="line" data={chart} options={opts} height={280} label={`Recorded and expected paid vehicles per month, ${CLASS_NAMES[cls]}`} />}
      {s.data?.approx_band && <p className="muted" style={{ marginTop: ".5rem" }}>All-class range is the sum of class ranges, so it is approximate.</p>}
    </section>
  );
}

function Decision({ d, ym, onSaved }) {
  const r = d.review || {};
  const [form, setForm] = useState({});
  useEffect(() => {
    setForm({ outcome: r.outcome || "open", note: r.note || "", reviewer: r.reviewer || "",
              confirmed_loss_rs: r.confirmed_loss_rs ?? "", explained_rs: r.explained_rs ?? "" });
  }, [d.review]); // eslint-disable-line react-hooks/exhaustive-deps
  const [state, setState] = useState({ saving: false, error: null, saved: false });
  const upd = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setState({ ...state, saved: false }); };

  const submit = async (e) => {
    e.preventDefault();
    setState({ saving: true, error: null, saved: false });
    const n = (v) => (v === "" || v == null ? null : Number(v));
    try {
      await api(`/reviews/${d.plaza.plaza_id}/${ym}`, { method: "PUT", body: {
        outcome: form.outcome, note: form.note, reviewer: form.reviewer,
        confirmed_loss_rs: n(form.confirmed_loss_rs), explained_rs: n(form.explained_rs) } });
      setState({ saving: false, error: null, saved: true });
      onSaved();
    } catch (error) {
      setState({ saving: false, error, saved: false });
    }
  };

  return (
    <section aria-labelledby="dec-h" className="no-print">
      <h2 id="dec-h">Auditor decision</h2>
      <p className="muted">
        Current: <ReviewPill outcome={r.outcome} />{r.updated_at && <> · updated {new Date(r.updated_at).toLocaleString("en-IN")}{r.reviewer && ` by ${r.reviewer}`}</>}
      </p>
      <form className="review-form" onSubmit={submit}>
        <label>Outcome
          <select value={form.outcome || "open"} onChange={upd("outcome")}>
            {Object.entries(REVIEW_INFO).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}
          </select>
        </label>
        <div className="row">
          <label>Amount explained (₹)
            <input type="number" min="0" step="1" value={form.explained_rs ?? ""} onChange={upd("explained_rs")} placeholder="e.g. settlement timing" />
          </label>
          {form.outcome === "confirmed_discrepancy" && (
            <label>Confirmed loss (₹)
              <input type="number" min="0" step="1" required value={form.confirmed_loss_rs ?? ""} onChange={upd("confirmed_loss_rs")} />
            </label>
          )}
          <label>Reviewer
            <input type="text" value={form.reviewer || ""} onChange={upd("reviewer")} maxLength={120} />
          </label>
        </div>
        <label>Notes and evidence checked
          <textarea value={form.note || ""} onChange={upd("note")} maxLength={4000}
                    placeholder="What you checked (lane logs, ATCC counts, exemption register) and what you found." />
        </label>
        <div><button className="btn" disabled={state.saving}>{state.saving ? "Saving…" : "Save decision"}</button></div>
        {state.saved && <p className="saved" role="status">Decision saved.</p>}
        {state.error && <ErrorNote error={state.error} />}
      </form>
    </section>
  );
}
