import { useEffect, useState } from "react";
import { api, type RoleInfo, type RoleState } from "../api";
import { asList } from "../utils/helpers";
import { formatQueryLine } from "../utils/searchFormat";

export function RoleConfigCard() {
  const [state, setState] = useState<RoleState | null>(null);

  useEffect(() => {
    const load = () => api.roleState().then(setState).catch(() => {});
    load();
    window.addEventListener("ap:role-changed", load);
    return () => window.removeEventListener("ap:role-changed", load);
  }, []);

  const cfg = state?.active_config;
  if (!cfg) return null;

  const titleFilters = asList(cfg.title_must_contain);
  const excludeFilters = asList(cfg.exclude_titles);

  return (
    <div className="mb-6 space-y-4">
      <div className="rounded-4xl border border-black/10 bg-white/70 p-5 text-sm shadow-soft">
        <h3 className="mb-1 font-bold text-crextio-dark">
          Pipeline config — {cfg.role} ({cfg.target_role})
        </h3>
        <p className="mb-4 text-xs text-crextio-muted">
          Queries and filters below are what discover/score uses now (from{" "}
          <code className="text-[11px]">~/.applypilot/searches.yaml</code>, seeded from{" "}
          <code className="text-[11px]">data/roles.yaml</code>).
        </p>
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <p className="mb-1 text-xs font-semibold uppercase text-crextio-muted">Search queries</p>
            <ul className="list-inside list-disc font-mono text-xs text-crextio-dark">
              {(cfg.queries || []).map((q, i) => (
                <li key={i}>{formatQueryLine(q)}</li>
              ))}
            </ul>
          </div>
          <div>
            <p className="mb-1 text-xs font-semibold uppercase text-crextio-muted">Locations</p>
            <ul className="list-inside list-disc text-crextio-dark">
              {(cfg.locations || []).map((l, i) => (
                <li key={i}>
                  {typeof l === "object" && l && "location" in l
                    ? `${l.location} (${l.remote ? "remote" : "onsite"})`
                    : String(l)}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <p className="mb-1 text-xs font-semibold uppercase text-crextio-muted">Resume in use</p>
            <p className="text-crextio-dark">
              {cfg.resume_txt ? "✓ resume.txt" : "✗ no resume.txt"}{" "}
              {cfg.resume_pdf ? "· ✓ resume.pdf" : "· ✗ no pdf"}
            </p>
            <p className="mt-1 break-all text-xs text-crextio-muted">
              {cfg.resume_pdf_path || cfg.resume_txt_path || "—"}
            </p>
          </div>
          <div>
            <p className="mb-1 text-xs font-semibold uppercase text-crextio-muted">Title filters</p>
            <p className="text-crextio-dark">
              {titleFilters.length ? `Must contain: ${titleFilters.join(", ")}` : "No title filter"}
            </p>
            {excludeFilters.length > 0 && (
              <p className="mt-1 text-crextio-muted">Exclude: {excludeFilters.join(", ")}</p>
            )}
            <p className="mt-1 text-crextio-muted">Boards: {asList(cfg.boards).join(", ") || "—"}</p>
          </div>
        </div>
      </div>

      {state?.roles && state.roles.length > 1 && (
        <div className="rounded-4xl border border-crextio-yellow/30 bg-crextio-yellow/5 p-5 text-sm">
          <h4 className="mb-3 font-semibold text-crextio-dark">Per-role sources (data/)</h4>
          <div className="grid gap-3 sm:grid-cols-2">
            {state.roles.map((r) => (
              <RoleSourceCard key={r.id} role={r} active={r.id === state.active} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function RoleSourceCard({ role, active }: { role: RoleInfo; active: boolean }) {
  return (
    <div
      className={`rounded-2xl border p-4 ${
        active ? "border-crextio-yellow bg-white" : "border-black/10 bg-white/60"
      }`}
    >
      <p className="font-semibold text-crextio-dark">
        {role.label}
        {active && (
          <span className="ml-2 rounded-full bg-crextio-yellow px-2 py-0.5 text-[10px] font-bold uppercase">
            active
          </span>
        )}
      </p>
      <p className="text-xs text-crextio-muted">{role.target_role}</p>
      <p className="mt-2 text-xs">
        Resume:{" "}
        {role.resume_pdf ? "PDF ✓" : "PDF ✗"}
        {role.resume_txt ? " · TXT ✓" : " · TXT ✗"}
      </p>
      <p className="mt-1 text-xs text-crextio-muted">
        {(role.queries_preview || []).join(" · ") || "No queries in roles.yaml"}
      </p>
    </div>
  );
}
