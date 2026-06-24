import { useEffect, useState } from "react";
import { api, type RoleState } from "../api";
import { useToast } from "./Toast";

export function RoleSwitcher({ compact = false }: { compact?: boolean }) {
  const { toast } = useToast();
  const [state, setState] = useState<RoleState | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const load = () => api.roleState().then(setState).catch(() => {});
    load();
    window.addEventListener("ap:role-changed", load);
    return () => window.removeEventListener("ap:role-changed", load);
  }, []);

  const switchRole = async (role: string) => {
    if (state?.active === role || busy) return;
    setBusy(true);
    try {
      const res = await api.setRole(role);
      setState((prev) =>
        prev
          ? {
              ...prev,
              active: res.active,
              active_config: res.active_config ?? prev.active_config,
            }
          : prev
      );
      const fresh = await api.roleState();
      setState(fresh);
      toast(`Switched to ${res.label || role} — resume loaded`);
      window.dispatchEvent(new CustomEvent("ap:role-changed"));
    } catch (e) {
      toast(e instanceof Error ? e.message : "Failed to switch role", "error");
    } finally {
      setBusy(false);
    }
  };

  if (!state) {
    return <div className="skeleton h-10 w-40 rounded-full" />;
  }

  const roles = state.roles.length ? state.roles : [
    { id: "backend", label: "Backend", resume_txt: false, resume_pdf: false },
    { id: "frontend", label: "Frontend", resume_txt: false, resume_pdf: false },
  ];

  return (
    <div className={`flex items-center gap-2 ${compact ? "" : "flex-wrap"}`}>
      {!compact && (
        <span className="hidden text-xs font-medium text-crextio-muted sm:inline">Role</span>
      )}
      <div className="flex rounded-full bg-white/90 p-1 shadow-soft">
        {roles.map((r) => (
          <button
            key={r.id}
            type="button"
            disabled={busy}
            onClick={() => switchRole(r.id)}
            title={r.resume_txt || r.resume_pdf ? "Resume found" : `Add resume to data/${r.id}/`}
            className={`rounded-full px-3 py-1.5 text-xs font-semibold transition sm:px-4 sm:text-sm ${
              state.active === r.id
                ? "bg-crextio-yellow text-crextio-dark"
                : "text-crextio-muted hover:text-crextio-dark"
            } ${busy ? "opacity-60" : ""}`}
          >
            {r.label}
          </button>
        ))}
      </div>
    </div>
  );
}
