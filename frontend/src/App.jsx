import { useEffect } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useApi } from "./api.js";
import { PageBoundary } from "./components.jsx";
import Home from "./pages/Home.jsx";
import Queue from "./pages/Queue.jsx";
import Case from "./pages/Case.jsx";
import Plaza from "./pages/Plaza.jsx";
import Plazas from "./pages/Plazas.jsx";
import Reviews from "./pages/Reviews.jsx";
import Method from "./pages/Method.jsx";

export default function App() {
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  const stats = useApi("/stats");
  const leads = stats.data?.leads_latest;

  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <header className="topbar">
        <NavLink to="/" className="brand" aria-label="TollGuard AI home">
          <span className="brand-mark" aria-hidden="true">TG</span>
          <span>TollGuard AI <small>Toll revenue audit</small></span>
        </NavLink>
        <nav className="nav" aria-label="Main">
          <NavLink to="/" end>Overview</NavLink>
          <NavLink to="/queue">
            Audit queue
            {leads > 0 && <span className="count" aria-label={`${leads} leads this month`}>{leads}</span>}
          </NavLink>
          <NavLink to="/plazas">Plazas</NavLink>
          <NavLink to="/reviews">Decisions</NavLink>
          <NavLink to="/method">How it works</NavLink>
        </nav>
      </header>
      <main id="main">
        <PageBoundary resetKey={pathname}>
          <Routes>
            <Route path="/" element={<Home stats={stats} />} />
            <Route path="/queue" element={<Queue />} />
            <Route path="/plazas" element={<Plazas />} />
            <Route path="/plazas/:id" element={<Plaza />} />
            <Route path="/plazas/:id/:month" element={<Case />} />
            <Route path="/reviews" element={<Reviews />} />
            <Route path="/method" element={<Method stats={stats.data} />} />
            <Route path="*" element={<p className="empty">This page does not exist. Use the menu above.</p>} />
          </Routes>
        </PageBoundary>
      </main>
      <footer className="footer">
        <p>
          Traffic and revenue from IHMCL's public VC-wise monthly FASTag reports; plaza locations and rates from NHAI
          RajMargyatra (community mirror) and OpenStreetMap. FASTag data excludes cash and exempt traffic.
        </p>
        <p>
          A flag is a reason to investigate, not proof of fraud or loss. Losses are only "confirmed" after an
          auditor records the outcome. This tool supports auditors; it does not replace them.
        </p>
      </footer>
    </>
  );
}
