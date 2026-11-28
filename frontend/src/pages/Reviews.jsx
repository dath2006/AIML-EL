// Auditor decisions: outcome tabs with counts, table of reviewed cases.
import { useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { money, month, num, REVIEW_INFO, useApi } from "../api.js";
import { Empty, ErrorNote, LabelPill, Loading, ReviewPill } from "../components.jsx";

const TABS = ["", "confirmed_discrepancy", "legitimate_exception", "data_quality", "inconclusive", "in_review"];
const NAME = (t) => (t ? REVIEW_INFO[t].name : "All decisions");

export default function Reviews() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.includes(params.get("outcome") || "") ? params.get("outcome") || "" : "";
  const res = useApi(`/reviews${tab ? `?outcome=${tab}` : ""}`);
  const all = useApi("/reviews");
  const counts = all.data?.counts;
  const total = all.data?.rows.length;

  const tabRefs = useRef([]);
  const go = (t) => setParams(t ? { outcome: t } : {});
  const onTabKey = (e, i) => {
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!d) return;
    const j = (i + d + TABS.length) % TABS.length;
    go(TABS[j]);
    tabRefs.current[j]?.focus();
  };

  return (
    <>
      <h1>Auditor decisions</h1>
      <p className="lede">
        Outcomes recorded on case files. These are the only place a loss becomes “confirmed”, and they are the labels
        used to evaluate and improve the model.
      </p>
      <div className="tabs" role="tablist" aria-label="Outcome">
        {TABS.map((t, i) => (
          <button key={t || "all"} role="tab" type="button" ref={(el) => (tabRefs.current[i] = el)}
                  aria-selected={t === tab} aria-controls="rev-panel" tabIndex={t === tab ? 0 : -1}
                  onClick={() => go(t)} onKeyDown={(e) => onTabKey(e, i)}>
            {NAME(t)}{counts && <span className="tab-count">{num(t ? counts[t] : total)}</span>}
          </button>
        ))}
      </div>
      <div id="rev-panel" role="tabpanel" style={{ marginTop: "1rem" }}>
        {res.loading && <Loading what="Loading decisions" />}
        {res.error && <ErrorNote error={res.error} retry={res.reload} />}
        {res.data && !res.data.rows.length && (
          <Empty>No decisions here yet. Open a case from the <Link to="/queue">audit queue</Link> and record an outcome at the bottom of the page.</Empty>
        )}
        {res.data?.rows.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Case</th><th>Flag</th><th>Outcome</th><th className="num">Gap flagged</th><th className="num">Confirmed loss</th><th>Notes</th></tr></thead>
              <tbody>
                {res.data.rows.map((r) => (
                  <tr key={`${r.plaza_id}-${r.month}`}>
                    <td><Link to={`/plazas/${r.plaza_id}/${r.month}`}>{r.name}</Link><span className="cell-sub">{month(r.month)} · {r.piu}</span></td>
                    <td><LabelPill label={r.label} /></td>
                    <td><ReviewPill outcome={r.outcome} /><span className="cell-sub">{r.reviewer || "—"} · {new Date(r.updated_at).toLocaleDateString("en-IN")}</span></td>
                    <td className="num">{money(r.exposure_rs)}</td>
                    <td className="num">{r.confirmed_loss_rs != null ? money(r.confirmed_loss_rs) : "—"}</td>
                    <td>{r.note ? (r.note.length > 120 ? `${r.note.slice(0, 120)}…` : r.note) : <span className="muted">—</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
