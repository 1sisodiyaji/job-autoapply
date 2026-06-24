import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  Circle,
  Mail,
  Play,
  RefreshCw,
  Sparkles,
  User,
} from "lucide-react";
import {
  api,
  scoreBuckets,
  siteMap,
  type Features,
  type PipelineStatus,
  type ProfileResponse,
  type ReportPreview,
  type Stats,
} from "../api";
import {
  PipelineRing,
  ScoreBarChart,
  SitePieChart,
  StageProgressBars,
  WeeklyActivityChart,
} from "./Charts";
import { DashboardSkeleton } from "./Shell";
import { LogPanel } from "./LogPanel";

export function Dashboard() {
  const [loading, setLoading] = useState(true);
  const [stats, setStats] = useState<Stats | null>(null);
  const [features, setFeatures] = useState<Features | null>(null);
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [report, setReport] = useState<ReportPreview | null>(null);
  const [pipeline, setPipeline] = useState<PipelineStatus | null>(null);
  const [emailBusy, setEmailBusy] = useState(false);
  const [pipelineBusy, setPipelineBusy] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, f, p, r, pl] = await Promise.all([
        api.stats(),
        api.features(),
        api.profile(),
        api.reportPreview(),
        api.pipelineStatus(),
      ]);
      setStats(s);
      setFeatures(f);
      setProfile(p);
      setReport(r);
      setPipeline(pl);
    } catch (e) {
      setToast(e instanceof Error ? e.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const onRole = () => load();
    window.addEventListener("ap:role-changed", onRole);
    const id = setInterval(async () => {
      try {
        const [s, pl] = await Promise.all([api.stats(), api.pipelineStatus()]);
        setStats(s);
        setPipeline(pl);
        if (!pl.running && pipeline?.running) {
          const r = await api.reportPreview();
          setReport(r);
        }
      } catch {
        /* ignore poll errors */
      }
    }, 4000);
    return () => {
      clearInterval(id);
      window.removeEventListener("ap:role-changed", onRole);
    };
  }, [load, pipeline?.running]);

  const sendEmail = async () => {
    setEmailBusy(true);
    setToast(null);
    try {
      await api.sendReport();
      setToast("Email report sent successfully.");
    } catch (e) {
      setToast(e instanceof Error ? e.message : "Failed to send email");
    } finally {
      setEmailBusy(false);
    }
  };

  const runPipeline = async () => {
    setPipelineBusy("all");
    setToast(null);
    try {
      const stages = features?.schedule?.stages ?? [
        "discover",
        "enrich",
        "score",
        "tailor",
        "pdf",
        "report",
      ];
      await api.runPipeline(stages);
      setToast("Pipeline started — refresh stats in a moment.");
      setPipeline((p) => ({ ...p!, running: true, current_stage: "starting" }));
    } catch (e) {
      setToast(e instanceof Error ? e.message : "Failed to start pipeline");
    } finally {
      setPipelineBusy(null);
    }
  };

  const runStep = async (
    step: "discover" | "score" | "tailor",
    label: string,
    fn: () => Promise<{ status: string }>
  ) => {
    setPipelineBusy(step);
    setToast(null);
    try {
      await fn();
      setToast(`${label} started — refresh stats in a moment.`);
      setPipeline((p) => ({ ...p!, running: true, current_stage: step }));
    } catch (e) {
      setToast(e instanceof Error ? e.message : `Failed to start ${label.toLowerCase()}`);
    } finally {
      setPipelineBusy(null);
    }
  };

  if (loading) return <DashboardSkeleton />;

  const name =
    profile?.profile?.personal?.full_name?.split(" ")[0] ?? "there";
  const role =
    profile?.profile?.experience?.target_role ?? "Job search";
  const recipients = features?.report_email_recipients?.length
    ? features.report_email_recipients
    : features?.report_email_to
      ? [features.report_email_to]
      : profile?.profile?.personal?.email
        ? [profile.profile.personal.email]
        : [];
  const emailLabel = recipients.join(", ");

  const total = stats?.total ?? 0;
  const pdfPct = total ? Math.round(((stats?.pdf_ready ?? 0) / total) * 100) : 0;
  const buckets = scoreBuckets(stats?.score_distribution ?? []);
  const sites = siteMap(stats?.by_site ?? []);

  const topJobs = (report?.jobs ?? []).slice(0, 8);
  const tailoredYes = topJobs.filter((j) => j.tailored === "Yes").length;
  const onboardPct = topJobs.length
    ? Math.round((tailoredYes / topJobs.length) * 100)
    : 0;

  return (
    <div className="space-y-8">
      {/* Hero */}
      <section className="flex flex-wrap items-start justify-between gap-6">
        <div className="flex-1 min-w-[280px]">
          <h1 className="text-3xl font-extrabold tracking-tight text-crextio-dark md:text-4xl">
            Welcome in, {name}
          </h1>
          <p className="mt-1 text-crextio-muted">{role}</p>
          {stats && <div className="mt-6"><StageProgressBars stats={stats} /></div>}
        </div>
        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
          {[
            { label: "Jobs", value: stats?.total ?? 0 },
            { label: "Scored", value: stats?.scored ?? 0 },
            { label: "Tailored", value: stats?.tailored ?? 0 },
            { label: "Applied", value: stats?.applied ?? 0 },
            { label: "Skipped", value: stats?.skipped ?? 0 },
          ].map((m) => (
            <div
              key={m.label}
              className="rounded-3xl bg-white/80 px-5 py-4 text-center shadow-soft"
            >
              <p className="text-2xl font-bold text-crextio-dark">{m.value}</p>
              <p className="text-xs font-medium text-crextio-muted">{m.label}</p>
            </div>
          ))}
        </div>
      </section>

      {toast && (
        <div
          className={`rounded-2xl px-4 py-3 text-sm font-medium ${
            toast.includes("success") || toast.includes("started")
              ? "bg-emerald-50 text-emerald-800"
              : "bg-red-50 text-red-800"
          }`}
        >
          {toast}
        </div>
      )}

      {/* 3-column grid */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left */}
        <div className="space-y-6 lg:col-span-3">
          <div className="overflow-hidden rounded-4xl bg-gradient-to-b from-white to-cream-dark p-6 shadow-soft">
            <div className="mb-4 flex h-20 w-20 items-center justify-center rounded-3xl bg-crextio-yellow/40">
              <User className="h-10 w-10 text-crextio-dark" />
            </div>
            <h2 className="text-xl font-bold text-crextio-dark">
              {profile?.profile?.personal?.full_name ?? "Your profile"}
            </h2>
            <p className="text-sm text-crextio-muted">{role}</p>
            {emailLabel && (
              <span className="mt-3 inline-block max-w-full rounded-full bg-crextio-dark px-3 py-1 text-xs font-semibold text-white">
                {emailLabel}
              </span>
            )}
          </div>

          <div className="rounded-4xl bg-white/80 p-5 shadow-soft">
            <h3 className="mb-4 text-sm font-semibold text-crextio-dark">Quick actions</h3>
            <ul className="space-y-2 text-sm">
              <li>
                <Link to="/setup" className="flex items-center justify-between rounded-2xl bg-black/5 px-4 py-3 font-medium text-crextio-dark hover:bg-black/10">
                  Profile & SMTP
                  <span className="text-crextio-muted">→</span>
                </Link>
              </li>
              <li>
                <Link to="/jobs" className="flex items-center justify-between rounded-2xl px-4 py-3 text-crextio-muted hover:bg-black/5">
                  Browse all jobs
                  <span>→</span>
                </Link>
              </li>
              <li>
                <Link to="/jobspy" className="flex items-center justify-between rounded-2xl px-4 py-3 text-crextio-muted hover:bg-black/5">
                  JobSpy settings
                  <span>→</span>
                </Link>
              </li>
            </ul>
          </div>

          <div className="rounded-4xl bg-white/80 p-5 shadow-soft">
            <h3 className="mb-3 text-sm font-semibold text-crextio-dark">By board</h3>
            <SitePieChart bySite={sites} />
            <div className="mt-2 flex flex-wrap gap-2">
              {Object.entries(sites).map(([site, n]) => (
                <span
                  key={site}
                  className="rounded-full bg-black/5 px-2.5 py-1 text-xs font-medium text-crextio-dark"
                >
                  {site} {n}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* Middle */}
        <div className="space-y-6 lg:col-span-6">
          <div className="rounded-4xl bg-white/80 p-6 shadow-soft">
            <WeeklyActivityChart stats={stats!} />
          </div>

          <div className="rounded-4xl bg-white/80 p-6 shadow-soft">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <p className="text-sm text-crextio-muted">Score distribution</p>
                <p className="text-lg font-bold text-crextio-dark">CV match quality</p>
              </div>
              <span className="rounded-full bg-crextio-yellow/30 px-3 py-1 text-xs font-semibold">
                min score 7 for email
              </span>
            </div>
            <ScoreBarChart buckets={buckets} />
          </div>

          <div className="rounded-4xl bg-white/80 p-6 shadow-soft">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-sm text-crextio-muted">Pipeline steps</p>
                <p className="text-lg font-bold text-crextio-dark">
                  {pipeline?.running
                    ? `Running: ${pipeline.current_stage ?? "…"}`
                    : "Run one step at a time"}
                </p>
              </div>
              <button
                type="button"
                onClick={runPipeline}
                disabled={!!pipelineBusy || pipeline?.running}
                className="flex items-center gap-2 rounded-full border border-crextio-dark/20 px-4 py-2 text-sm font-semibold text-crextio-dark transition hover:bg-black/5 disabled:opacity-50"
              >
                {pipeline?.running ? (
                  <RefreshCw className="h-4 w-4 animate-spin" />
                ) : (
                  <Play className="h-4 w-4" />
                )}
                Run all
              </button>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {[
                {
                  id: "discover" as const,
                  label: "Discover",
                  hint: "Fetch & enrich new jobs",
                  run: () => api.runDiscover(),
                },
                {
                  id: "score" as const,
                  label: "Score",
                  hint: "Rank jobs vs your CV",
                  run: () => api.runScore(),
                },
                {
                  id: "tailor" as const,
                  label: "Tailor resume",
                  hint: "AI CV per job + PDF",
                  run: () => api.runTailor(),
                },
              ].map((step) => (
                <button
                  key={step.id}
                  type="button"
                  onClick={() => runStep(step.id, step.label, step.run)}
                  disabled={!!pipelineBusy || pipeline?.running}
                  className="flex flex-col items-start rounded-2xl bg-crextio-dark px-4 py-3 text-left text-white transition hover:opacity-90 disabled:opacity-50"
                >
                  <span className="flex w-full items-center justify-between gap-2 font-semibold">
                    {step.label}
                    {pipelineBusy === step.id ? (
                      <RefreshCw className="h-4 w-4 animate-spin" />
                    ) : (
                      <Play className="h-4 w-4 opacity-70" />
                    )}
                  </span>
                  <span className="mt-1 text-xs text-white/60">{step.hint}</span>
                </button>
              ))}
              <button
                type="button"
                onClick={sendEmail}
                disabled={emailBusy || !features?.smtp_configured || !!pipelineBusy}
                className="flex flex-col items-start rounded-2xl bg-crextio-yellow px-4 py-3 text-left text-crextio-dark transition hover:brightness-105 disabled:opacity-50"
              >
                <span className="flex w-full items-center justify-between gap-2 font-semibold">
                  Email report
                  {emailBusy ? (
                    <RefreshCw className="h-4 w-4 animate-spin" />
                  ) : (
                    <Mail className="h-4 w-4 opacity-70" />
                  )}
                </span>
                <span className="mt-1 text-xs text-crextio-dark/60">
                  Send ranked jobs + tailored CVs
                </span>
              </button>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {(features?.schedule?.stages ?? []).map((s) => (
                <span
                  key={s}
                  className={`rounded-full px-3 py-1 text-xs font-medium ${
                    pipeline?.stages?.includes(s)
                      ? "bg-crextio-yellow text-crextio-dark"
                      : "bg-black/5 text-crextio-muted"
                  }`}
                >
                  {s}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* Right */}
        <div className="space-y-6 lg:col-span-3">
          <div className="rounded-4xl bg-white/80 p-6 shadow-soft text-center">
            <PipelineRing
              percent={pdfPct}
              label={`${stats?.pdf_ready ?? 0}`}
              sublabel="PDFs ready"
            />
            <button
              type="button"
              onClick={sendEmail}
              disabled={emailBusy || !features?.smtp_configured}
              className="mt-4 flex w-full items-center justify-center gap-2 rounded-full bg-crextio-yellow px-5 py-3 text-sm font-bold text-crextio-dark transition hover:brightness-105 disabled:opacity-50"
            >
              <Mail className="h-4 w-4" />
              {emailBusy ? "Sending…" : "Send email report"}
            </button>
            {!features?.smtp_configured && (
              <p className="mt-2 text-xs text-crextio-muted">
                Configure SMTP in Setup
              </p>
            )}
          </div>

          <div className="rounded-4xl bg-white/80 p-5 shadow-soft">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-sm font-semibold text-crextio-dark">Tailored CVs</span>
              <span className="text-sm font-bold text-crextio-dark">{onboardPct}%</span>
            </div>
            <div className="flex h-2 overflow-hidden rounded-full bg-black/5">
              <div
                className="bg-crextio-yellow transition-all"
                style={{ width: `${onboardPct}%` }}
              />
              <div className="flex-1 bg-crextio-dark/80" />
            </div>
            <p className="mt-2 text-xs text-crextio-muted">
              {tailoredYes} of {topJobs.length} top jobs have tailored PDFs
            </p>
          </div>

          <div className="rounded-4xl bg-crextio-dark p-5 text-white shadow-card">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="font-semibold">
                Ranked jobs {report?.count ? `· ${report.count}` : ""}
              </h3>
              <Sparkles className="h-4 w-4 text-crextio-yellow" />
            </div>
            <ul className="space-y-3">
              {topJobs.length === 0 && (
                <li className="text-sm text-white/60">Run pipeline to discover jobs</li>
              )}
              {topJobs.map((job, i) => {
                const done = job.tailored === "Yes" && job.has_pdf;
                return (
                  <li key={i} className="flex items-start gap-3 text-sm">
                    {done ? (
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-crextio-yellow" />
                    ) : (
                      <Circle className="mt-0.5 h-4 w-4 shrink-0 text-white/30" />
                    )}
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium">{job.title}</p>
                      <p className="text-xs text-white/50">
                        {job.site} · score {job.fit_score}
                        {job.has_pdf ? " · PDF" : ""}
                      </p>
                    </div>
                  </li>
                );
              })}
            </ul>
            <Link
              to="/jobs"
              className="mt-4 block text-center text-xs font-medium text-crextio-yellow hover:underline"
            >
              View all jobs →
            </Link>
          </div>
        </div>
      </div>

      <LogPanel />
    </div>
  );
}
