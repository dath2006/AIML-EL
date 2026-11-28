import { useCallback, useEffect, useState } from "react";

/** fetch wrapper: JSON in/out, throws Error with the backend's `detail` message. */
export async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    const msg = Array.isArray(d) ? d.map((x) => x.msg?.replace(/^Value error, /, "")).join(" ") : d;
    throw new Error(msg ? String(msg) : `Request failed (${res.status})`);
  }
  return data;
}

/** GET with loading/error state; re-fetches when `path` changes. path=null skips. */
export function useApi(path) {
  const [state, setState] = useState({ data: null, error: null, loading: !!path });
  const load = useCallback(() => {
    if (!path) return;
    setState((s) => ({ ...s, loading: true, error: null }));
    api(path)
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((error) => setState({ data: null, error, loading: false }));
  }, [path]);
  useEffect(() => { load(); }, [load]);
  return { ...state, reload: load };
}

/** Query string from an object, dropping empty values. */
export const qs = (o) =>
  new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null && v !== false)).toString();

// ---------- formatting: Indian locale, lakh / crore ----------
const LOCALE = "en-IN";

export function money(n) {
  if (n == null || n === "" || Number.isNaN(Number(n))) return "—";
  const v = Number(n);
  if (Math.abs(v) >= 1e7) return `₹${(v / 1e7).toLocaleString(LOCALE, { maximumFractionDigits: 2 })} Cr`;
  if (Math.abs(v) >= 1e5) return `₹${(v / 1e5).toLocaleString(LOCALE, { maximumFractionDigits: 2 })} L`;
  return `₹${Math.round(v).toLocaleString(LOCALE)}`;
}

/** "2026-09-01" -> "Sep 2026" */
export function month(d) {
  if (!d) return "—";
  return new Date(d.slice(0, 7) + "-01T00:00:00").toLocaleDateString(LOCALE, { month: "short", year: "numeric" });
}
export const ym = (d) => (d ? d.slice(0, 7) : "");

export function date(d) {
  if (!d) return "—";
  return new Date(d).toLocaleDateString(LOCALE, { day: "numeric", month: "short", year: "numeric" });
}

export const pct = (p, digits = 0) => (p == null ? "—" : `${(Number(p) * 100).toFixed(digits)}%`);
export const num = (n, digits = 0) => (n == null ? "—" : Number(n).toLocaleString(LOCALE, { maximumFractionDigits: digits }));
/** month-on-month ratio 0.84 -> "−16%" */
export const change = (r) => {
  if (r == null) return "—";
  const v = Math.round((r - 1) * 100);
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}%`;
};

// ---------- codes -> plain words ----------
export const CLASS_NAMES = {
  CAR_JEEP: "Car / jeep / van",
  LCV: "Light commercial",
  BUS_TRUCK: "Bus / 2-axle truck",
  "3_AXLE": "3-axle commercial",
  "4_6_AXLE": "4–6 axle truck",
  OSV: "Oversized (7+ axle)",
  ALL: "All classes",
};

export const LABEL_INFO = {
  lead: { name: "Lead", tone: "high", note: "At least one vehicle class came in well below what the model expected (z below −3), with no shared regional cause. Ranked by audit priority." },
  regional: { name: "Regional", tone: "moderate", note: "A lead, but three or more plazas in the same PIU dropped the same month — likely a shared event (diversion, flood, festival). Lower priority." },
  outage: { name: "Outage", tone: "neutral", note: "Every vehicle class fell by more than 80% in one month — closure, suspended collection or a data gap. An operations question, not a leakage lead." },
  normal: { name: "Normal", tone: "low", note: "Recorded traffic was within the expected range for every class." },
};

export const REVIEW_INFO = {
  open: { name: "Not reviewed", tone: "neutral" },
  in_review: { name: "Being reviewed", tone: "moderate" },
  confirmed_discrepancy: { name: "Confirmed discrepancy", tone: "high" },
  legitimate_exception: { name: "Legitimate exception", tone: "low" },
  data_quality: { name: "Data-quality issue", tone: "neutral" },
  inconclusive: { name: "Inconclusive", tone: "neutral" },
};

export const COORD_INFO = {
  nhai: "NHAI GPS (exact)", osm: "OpenStreetMap toll booth", village: "Village geocode (approx.)",
  piu: "PIU town only (rough)", none: "Unknown",
};

export const LABELS = { ...Object.fromEntries(Object.entries(CLASS_NAMES)) };
export const label = (code) => LABELS[code] || String(code).replaceAll("_", " ").toLowerCase();
