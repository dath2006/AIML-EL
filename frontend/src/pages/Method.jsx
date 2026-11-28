// How it works: pipeline, the numbers behind a flag, validation results and honest limits.
import { Link } from "react-router-dom";
import { month, num } from "../api.js";

const STEPS = [
  ["Public data", "IHMCL VC-wise monthly FASTag reports (plaza × month × vehicle class), IHMCL Annual Pass trips, NHAI rates and GPS, OpenStreetMap."],
  ["Parse and clean", "1,346 name spellings merged into stable plaza IDs; Annual Pass trips removed from car counts; parser fails loudly on missing columns."],
  ["Features", "Own history (lags 1/2/3/12), neighbours' same-month change, class, month of year, months since Annual Pass, contract type, MLFF."],
  ["Forecast", "LightGBM quantile models (p10, p50, p90) predict paid vehicles per class, trained walk-forward on earlier months only."],
  ["Score and label", "z = (recorded − expected) ÷ band. z < −3 is a flag; outages, pass-file errors and regional clusters are labelled separately."],
  ["Rank", "Rupee gap = shortfall × the series' usual fee (12-month median). Audit priority adds anomaly strength, recurrence and evidence quality."],
  ["Auditor decision", "Every case ends with a human outcome; confirmed losses exist only here, and they feed back into evaluation."],
];

export default function Method({ stats }) {
  return (
    <>
      <h1>How TollGuard works</h1>
      <p className="lede">
        An anomaly is a reason to investigate, not proof of fraud. TollGuard separates what was measured, what is
        still unexplained and what an auditor has confirmed.
      </p>

      <section aria-labelledby="pipe-h">
        <h2 id="pipe-h">From public data to a case file</h2>
        <ol className="steps">{STEPS.map(([h, t]) => <li key={h}><b>{h}.</b> {t}</li>)}</ol>
        {stats && (
          <p className="muted">
            Current data: {num(stats.plazas)} plazas, {num(stats.panel_rows)} plaza × month × class rows,
            {" "}{month(stats.panel_from)} – {month(stats.panel_to)}. Scored months: {month(stats.scored_from)} – {month(stats.latest_month)}.
          </p>
        )}
      </section>

      <section aria-labelledby="num-h">
        <h2 id="num-h">The numbers on a case file</h2>
        <div className="fact-group">
          <dl>
            <div><dt>Expected vehicles</dt><dd>Median (p50) forecast. The base is last month × the median change at the plaza's established neighbours, so festivals like the Maha Kumbh pass through instead of raising false alarms.</dd></div>
            <div><dt>z-score</dt><dd>(log recorded − log expected) ÷ ((p90 − p10) ÷ 2.563). Below −3 means far fewer vehicles than expected.</dd></div>
            <div><dt>Observed gap</dt><dd>(expected − recorded) × usual fee per paid vehicle, summed over flagged classes. Never computed from the reported total being audited.</dd></div>
            <div><dt>Unexplained gap</dt><dd>Observed gap minus amounts explained by rules (outage, Annual Pass file errors) and by the auditor.</dd></div>
            <div><dt>Confirmed loss</dt><dd>Only what an auditor records after investigation.</dd></div>
            <div><dt>Audit priority</dt><dd>50% exposure percentile + 25% anomaly strength + 15% recurrence (last 6 months) + 10% evidence quality. Regional clusters × 0.6.</dd></div>
          </dl>
        </div>
      </section>

      <section aria-labelledby="val-h">
        <h2 id="val-h">Validation</h2>
        <p>Four walk-forward windows (Jul 2024 – Sep 2026), each predicted by a model trained only on earlier months.</p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Model</th><th className="num">Median error</th><th className="num">False alarms, all</th><th className="num">False alarms, Kumbh</th></tr></thead>
            <tbody>
              <tr><td>Naive seasonal baseline</td><td className="num">7.0%</td><td className="num">4.3%</td><td className="num">37.5%</td></tr>
              <tr><td><b>TollGuard v4</b> (last month × established neighbours)</td><td className="num"><b>4.5%</b></td><td className="num"><b>3.5%</b></td><td className="num"><b>7.5%</b></td></tr>
            </tbody>
          </table>
        </div>
        <h3>Injected leakage (1,169 plaza-class-months lose d% of vehicles for one month)</h3>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Leak size</th><th className="num">Model caught</th><th className="num">Naive caught</th><th className="num">In that month's top 50</th></tr></thead>
            <tbody>
              <tr><td>10%</td><td className="num">22%</td><td className="num">7%</td><td className="num">8%</td></tr>
              <tr><td>20%</td><td className="num">62%</td><td className="num">30%</td><td className="num">35%</td></tr>
              <tr><td>30%</td><td className="num">83%</td><td className="num">56%</td><td className="num">55%</td></tr>
            </tbody>
          </table>
        </div>
        <p className="muted" style={{ marginTop: ".5rem" }}>Source: <code>docs/data_findings.md</code> in the project repository.</p>
      </section>

      <section aria-labelledby="lim-h">
        <h2 id="lim-h">What it cannot see</h2>
        <ul className="steps">
          <li>FASTag data excludes cash and exempt traffic. Cash-lane fraud (as at Atraila, Mirzapur) shows only indirectly, through gaps against neighbours.</li>
          <li>The forecast follows last month, so a leak that starts and stays is flagged in its first month only.</li>
          <li>p10–p90 bands cover 76% of outcomes (target 80%): slightly narrow, so some flags are borderline.</li>
          <li>About 150 plazas are located only to their PIU town; their neighbour comparisons are weaker (shown as lower evidence quality).</li>
          <li>Official rates are a FY 2026-27 snapshot; fee-rate checks start from April 2026.</li>
        </ul>
        <p className="note">Never act on a score alone. Use the <Link to="/queue">audit queue</Link> to decide where to look, then verify on the ground.</p>
      </section>
    </>
  );
}
