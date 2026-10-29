import { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { api } from "../api.js";
import { TAGLINE } from "../constants.js";

const Icon = ({ d }) => (
  <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
       stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    {d.map((p) => <path key={p} d={p} />)}
  </svg>
);

export default function Sidebar() {
  const [waiting, setWaiting] = useState(0);
  const { pathname } = useLocation();
  const inWorkspaces = pathname === "/" || pathname.startsWith("/workspaces");

  useEffect(() => {
    const load = () => Promise.all([api.runs("pending_review"), api.runs("save_failed")])
      .then(([a, b]) => setWaiting(a.length + b.length)).catch(() => {});
    load();
    const id = setInterval(load, 10000);
    return () => clearInterval(id);
  }, []);

  return (
    <nav className="sidebar" aria-label="Main">
      <div className="brand">
        <div className="brand-name">QA APIPilot</div>
        <div className="brand-tagline">{TAGLINE}</div>
      </div>

      <div className="nav-links">
        <NavLink to="/" className={() => `nav-link ${inWorkspaces ? "active" : ""}`}
                 aria-current={inWorkspaces ? "page" : undefined}>
          <Icon d={["M3 7h18M3 12h18M3 17h18"]} />
          Workspaces
        </NavLink>
        <NavLink to="/review" className="nav-link">
          <Icon d={["M9 11l3 3 8-8", "M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9"]} />
          Review
          {waiting > 0 && <span className="nav-badge" aria-label={`${waiting} waiting`}>{waiting}</span>}
        </NavLink>
        <NavLink to="/history" className="nav-link">
          <Icon d={["M3 12a9 9 0 1 0 3-6.7", "M3 4v5h5", "M12 7v5l3 2"]} />
          History
        </NavLink>
      </div>

      <div className="sidebar-foot">
        <div className="conn"><span className="conn-dot" />Postman connected</div>
        <div>Model: openai/gpt-oss-120b on Groq</div>
      </div>
    </nav>
  );
}
