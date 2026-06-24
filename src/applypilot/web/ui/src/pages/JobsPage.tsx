import { useCallback, useEffect, useState } from "react";
import { Ban, Check, ExternalLink, Mail, RefreshCw } from "lucide-react";
import { api } from "../api";
import { scoreClass, tailorLabel } from "../utils/helpers";
import { useToast } from "../components/Toast";
import { Button, Card, PageHeader, Select, TableSkeleton } from "../components/ui";

function statusBadge(status?: string | null) {
  if (status === "applied") return { text: "Applied", cls: "bg-emerald-100 text-emerald-800" };
  if (status === "skipped") return { text: "Skipped", cls: "bg-gray-200 text-gray-700" };
  if (status === "failed") return { text: "Failed", cls: "bg-red-100 text-red-800" };
  return null;
}

export function JobsPage() {
  const { toast } = useToast();
  const [stage, setStage] = useState("scored");
  const [minScore, setMinScore] = useState("7");
  const [loading, setLoading] = useState(true);
  const [jobs, setJobs] = useState<Awaited<ReturnType<typeof api.jobs>>["jobs"]>([]);
  const [count, setCount] = useState(0);
  const [emailBusy, setEmailBusy] = useState(false);
  const [actionUrl, setActionUrl] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.jobs(stage, minScore ? parseInt(minScore, 10) : undefined);
      setJobs(data.jobs);
      setCount(data.count);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Failed to load jobs", "error");
    } finally {
      setLoading(false);
    }
  }, [stage, minScore, toast]);

  useEffect(() => {
    load();
    const onRole = () => load();
    window.addEventListener("ap:role-changed", onRole);
    return () => window.removeEventListener("ap:role-changed", onRole);
  }, [load]);

  const sendEmail = async () => {
    const ms = parseInt(minScore || "7", 10);
    if (!confirm(`Send ranked job list (score ${ms}+) to your email?`)) return;
    setEmailBusy(true);
    try {
      const r = await api.sendReport(ms);
      toast(`Email sent to ${r.to}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Failed to send", "error");
    } finally {
      setEmailBusy(false);
    }
  };

  const markApplied = async (url: string) => {
    setActionUrl(url);
    try {
      await api.markApplied(url);
      toast("Marked as applied");
      load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Failed", "error");
    } finally {
      setActionUrl(null);
    }
  };

  const markSkipped = async (url: string) => {
    setActionUrl(url);
    try {
      await api.markSkipped(url);
      toast("Marked as not applying");
      load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Failed", "error");
    } finally {
      setActionUrl(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="Ranked Jobs"
        description="Track manual applications — mark applied or skip roles you won't pursue."
        action={
          <Button variant="yellow" onClick={sendEmail} disabled={emailBusy} className="w-full sm:w-auto">
            <Mail className="h-4 w-4" />
            {emailBusy ? "Sending…" : "Email Report"}
          </Button>
        }
      />

      <div className="mb-6 grid gap-3 sm:flex sm:flex-wrap sm:items-end">
        <FieldSelect label="Stage" value={stage} onChange={setStage} options={[
          { value: "scored", label: "Scored (ranked)" },
          { value: "tailored", label: "Tailored CV ready" },
          { value: "pending_tailor", label: "Needs tailoring" },
          { value: "applied", label: "Applied" },
          { value: "skipped", label: "Skipped" },
          { value: "discovered", label: "All fetched" },
          { value: "all", label: "All saved (history)" },
        ]} />
        <FieldSelect label="Min Score" value={minScore} onChange={setMinScore} options={[
          { value: "", label: "Any" },
          { value: "7", label: "7+" },
          { value: "8", label: "8+" },
          { value: "9", label: "9+" },
        ]} />
        <Button variant="secondary" onClick={load} className="w-full sm:w-auto">
          <RefreshCw className="h-4 w-4" />
          Refresh
        </Button>
        <span className="text-sm text-crextio-muted sm:self-center">{count} jobs</span>
      </div>

      {loading ? (
        <Card>
          <TableSkeleton rows={6} />
        </Card>
      ) : jobs.length === 0 ? (
        <Card className="px-4 py-12 text-center text-crextio-muted">No jobs found.</Card>
      ) : (
        <>
          {/* Mobile cards */}
          <div className="space-y-3 md:hidden">
            {jobs.map((j) => (
              <JobCard
                key={j.url}
                job={j}
                busy={actionUrl === j.url}
                onApplied={() => markApplied(j.url)}
                onSkipped={() => markSkipped(j.url)}
              />
            ))}
          </div>

          {/* Desktop table */}
          <Card className="hidden md:block">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-black/5 text-left text-xs uppercase text-crextio-muted">
                  <tr>
                    <th className="px-4 py-3">Score</th>
                    <th className="px-4 py-3">Title</th>
                    <th className="px-4 py-3">Site</th>
                    <th className="px-4 py-3">CV</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-black/5">
                  {jobs.map((j) => (
                    <JobRowDesktop
                      key={j.url}
                      job={j}
                      busy={actionUrl === j.url}
                      onApplied={() => markApplied(j.url)}
                      onSkipped={() => markSkipped(j.url)}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}

function JobRowDesktop({
  job: j,
  busy,
  onApplied,
  onSkipped,
}: {
  job: Awaited<ReturnType<typeof api.jobs>>["jobs"][0];
  busy: boolean;
  onApplied: () => void;
  onSkipped: () => void;
}) {
  const t = tailorLabel(j);
  const st = statusBadge(j.apply_status);
  const pdfUrl = j.tailored_resume_pdf ? `/api/jobs/resume-pdf?url=${encodeURIComponent(j.url)}` : null;
  const appUrl = j.application_url || j.url;
  const done = j.apply_status === "applied" || j.apply_status === "skipped";

  return (
    <tr className="hover:bg-black/[0.02]">
      <td className="px-4 py-3">
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${scoreClass(j.fit_score)}`}>
          {j.fit_score ?? "—"}
        </span>
      </td>
      <td className="max-w-[200px] truncate px-4 py-3 font-medium">{j.title || "Untitled"}</td>
      <td className="px-4 py-3 text-crextio-muted">{j.site || "—"}</td>
      <td className={`px-4 py-3 text-xs ${t.cls}`}>
        {pdfUrl ? (
          <a href={pdfUrl} target="_blank" rel="noreferrer" className="text-violet-700 underline">
            {t.text} PDF
          </a>
        ) : (
          t.text
        )}
      </td>
      <td className="px-4 py-3">
        {st ? <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${st.cls}`}>{st.text}</span> : "—"}
      </td>
      <td className="px-4 py-3">
        <div className="flex flex-wrap gap-1.5">
          <a href={appUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-full bg-crextio-dark px-2.5 py-1 text-xs font-medium text-white">
            <ExternalLink className="h-3 w-3" /> Open
          </a>
          {!done && (
            <>
              <button type="button" disabled={busy} onClick={onApplied} className="inline-flex items-center gap-1 rounded-full bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50">
                <Check className="h-3 w-3" /> Applied
              </button>
              <button type="button" disabled={busy} onClick={onSkipped} className="inline-flex items-center gap-1 rounded-full bg-gray-500 px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50">
                <Ban className="h-3 w-3" /> Skip
              </button>
            </>
          )}
        </div>
      </td>
    </tr>
  );
}

function JobCard({
  job: j,
  busy,
  onApplied,
  onSkipped,
}: {
  job: Awaited<ReturnType<typeof api.jobs>>["jobs"][0];
  busy: boolean;
  onApplied: () => void;
  onSkipped: () => void;
}) {
  const t = tailorLabel(j);
  const st = statusBadge(j.apply_status);
  const pdfUrl = j.tailored_resume_pdf ? `/api/jobs/resume-pdf?url=${encodeURIComponent(j.url)}` : null;
  const appUrl = j.application_url || j.url;
  const done = j.apply_status === "applied" || j.apply_status === "skipped";

  return (
    <Card className="p-4">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold text-crextio-dark">{j.title || "Untitled"}</p>
          <p className="text-xs text-crextio-muted">{j.site} · score {j.fit_score ?? "—"}</p>
        </div>
        {st && <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${st.cls}`}>{st.text}</span>}
      </div>
      <p className={`mb-3 text-xs ${t.cls}`}>Tailored: {t.text}</p>
      <div className="flex flex-wrap gap-2">
        <a href={appUrl} target="_blank" rel="noreferrer" className="flex-1 rounded-full bg-crextio-dark py-2 text-center text-xs font-semibold text-white">
          Open job
        </a>
        {pdfUrl && (
          <a href={pdfUrl} target="_blank" rel="noreferrer" className="rounded-full bg-violet-600 px-3 py-2 text-xs font-semibold text-white">
            PDF
          </a>
        )}
        {!done && (
          <>
            <button type="button" disabled={busy} onClick={onApplied} className="rounded-full bg-emerald-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">
              Applied
            </button>
            <button type="button" disabled={busy} onClick={onSkipped} className="rounded-full bg-gray-500 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">
              Skip
            </button>
          </>
        )}
      </div>
    </Card>
  );
}

function FieldSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <div className="w-full sm:w-auto">
      <label className="mb-1 block text-xs font-medium text-crextio-muted">{label}</label>
      <Select value={value} onChange={(e) => onChange(e.target.value)} className="w-full min-w-0 sm:min-w-[140px]">
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </Select>
    </div>
  );
}
