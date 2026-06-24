import { useEffect, useState } from "react";
import { api, type ProfileData, type SearchesData } from "../api";
import { asList, isBaseResumeEnabled, splitComma } from "../utils/helpers";
import { useToast } from "../components/Toast";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Field,
  Input,
  PageHeader,
  Tabs,
  Textarea,
  Toggle,
} from "../components/ui";
import { formatLocationLine, formatQueryLine, asLines } from "../utils/searchFormat";
import { RoleSwitcher } from "../components/RoleSwitcher";
import { RoleConfigCard } from "../components/RoleConfigCard";
import { DashboardSkeleton } from "../components/Shell";

const SETTING_KEYS: [string, string][] = [
  ["LLM_PROVIDER", "LLM Provider (local | gemini | openai)"],
  ["LLM_URL", "Ollama URL (e.g. http://localhost:11434/v1)"],
  ["APPLY_ENGINE", "Auto-apply engine: browser_use or mcp"],
  ["LLM_MODEL", "Model name (e.g. qwen2.5:7b)"],
  ["LLM_TIMEOUT", "LLM timeout per request (seconds)"],
  ["LLM_DELAY_SECONDS", "Buffer between AI scores (seconds)"],
  ["GEMINI_API_KEY", "Gemini API Key (optional)"],
  ["OPENAI_API_KEY", "OpenAI API Key (optional)"],
  ["USE_BASE_RESUME", "Use preset CV only (0 = AI tailor per job)"],
  ["EMAIL_REPORT_ENABLED", "Email ranked list after pipeline (1 = on)"],
  ["SMTP_HOST", "SMTP host (Gmail: smtp.gmail.com)"],
  ["SMTP_PORT", "SMTP port (587)"],
  ["SMTP_USER", "SMTP login email"],
  ["SMTP_PASSWORD", "SMTP password (Gmail app password)"],
  ["AUTOPILOT_ENABLED", "Full loop: pipeline + apply (1 = on)"],
  ["AUTOPILOT_RESTART_WHEN_DONE", "After apply, clear DB and fetch new jobs"],
  ["AUTOPILOT_COOLDOWN_SECONDS", "Seconds between autopilot cycles"],
  ["SCHEDULE_CLEAR_BEFORE_RUN", "Clear job DB at start of each cycle"],
  ["SCHEDULE_RUN_ON_STARTUP", "Run pipeline when server starts"],
  ["SCHEDULE_PIPELINE_STAGES", "Stages: discover,enrich,score,tailor,pdf,report"],
  ["CAPSOLVER_API_KEY", "CapSolver API Key (auto-apply CAPTCHAs)"],
];

export function SetupPage() {
  const { toast } = useToast();
  const [tab, setTab] = useState("profile");
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<ProfileData>({});
  const [searches, setSearches] = useState<SearchesData>({});
  const [settings, setSettings] = useState<Record<string, string>>({});
  const [baseResume, setBaseResume] = useState(false);
  const [resumeText, setResumeText] = useState("");
  const [resumeStatus, setResumeStatus] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [p, s, st, r] = await Promise.all([
          api.profile(),
          api.searches(),
          api.settings(),
          api.resumeStatus(),
        ]);
        setProfile(p.profile);
        setSearches(s.searches);
        setSettings(st.values);
        setBaseResume(isBaseResumeEnabled(st.values.USE_BASE_RESUME));
        setResumeStatus(
          `TXT: ${r.resume_txt ? "yes" : "no"} | PDF: ${r.resume_pdf ? "yes" : "no"} | ${r.txt_path || ""}`
        );
        if (r.resume_txt) {
          const full = await api.resumeContent();
          setResumeText(full.content);
        }
      } catch (e) {
        toast(e instanceof Error ? e.message : "Failed to load setup", "error");
      } finally {
        setLoading(false);
      }
    })();
    const onRole = async () => {
      try {
        const s = await api.searches();
        setSearches(s.searches);
        const p = await api.profile();
        setProfile(p.profile);
      } catch {
        /* ignore */
      }
    };
    window.addEventListener("ap:role-changed", onRole);
    return () => window.removeEventListener("ap:role-changed", onRole);
  }, [toast]);

  const setP = (path: string, value: unknown) => {
    const parts = path.split(".");
    setProfile((prev) => {
      const next = { ...prev };
      let cur: Record<string, unknown> = next;
      for (let i = 0; i < parts.length - 1; i++) {
        cur[parts[i]] = { ...(cur[parts[i]] as Record<string, unknown>) };
        cur = cur[parts[i]] as Record<string, unknown>;
      }
      cur[parts[parts.length - 1]] = value;
      return next;
    });
  };

  const saveProfile = async () => {
    try {
      await api.saveProfile(profile);
      toast("Profile saved");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Save failed", "error");
    }
  };

  const saveSearches = async () => {
    try {
      await api.saveSearches(searches);
      toast("Search config saved");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Save failed", "error");
    }
  };

  const saveSettings = async () => {
    try {
      const values = { ...settings, USE_BASE_RESUME: baseResume ? "1" : "0" };
      const res = await api.saveSettings(values);
      setSettings(res.values);
      toast(res.llm_reset_deferred ? "Saved — LLM reloads after pipeline finishes" : "Settings saved");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Save failed", "error");
    }
  };

  const toggleBaseResume = async (enabled: boolean) => {
    try {
      const values = { ...settings, USE_BASE_RESUME: enabled ? "1" : "0" };
      const res = await api.saveSettings(values);
      setSettings(res.values);
      setBaseResume(enabled);
      toast(enabled ? "Use My CV is ON" : "AI tailoring is ON");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Failed", "error");
    }
  };

  const uploadResume = async () => {
    if (!uploadFile) {
      toast("Select a file first", "error");
      return;
    }
    try {
      await api.uploadResume(uploadFile);
      toast("Resume uploaded");
      if (uploadFile.name.endsWith(".txt")) setResumeText(await uploadFile.text());
      const r = await api.resumeStatus();
      setResumeStatus(`TXT: ${r.resume_txt ? "yes" : "no"} | PDF: ${r.resume_pdf ? "yes" : "no"}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Upload failed", "error");
    }
  };

  if (loading) return <DashboardSkeleton />;

  const per = profile.personal || {};
  const wa = profile.work_authorization || {};
  const comp = profile.compensation || {};
  const exp = profile.experience || {};
  const sk = profile.skills_boundary || {};
  const rf = profile.resume_facts || {};
  const avail = profile.availability || {};
  const d = searches.defaults || {};
  const f = searches.filters || {};
  const disc = searches.discovery || {};
  const loc = searches.location || {};
  const sources: string[] = disc.sources || ["jobspy"];

  return (
    <div>
      <PageHeader
        title="Setup"
        description="Profile, resume, search config, and API keys — saved to ~/.applypilot/"
      />

      <div className="mb-6 rounded-4xl border border-crextio-yellow/40 bg-crextio-yellow/10 p-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="font-bold text-crextio-dark">Active role</h2>
            <p className="mt-1 text-sm text-crextio-muted">
              Switches resume from <code className="text-xs">data/backend</code> or{" "}
              <code className="text-xs">data/frontend</code> and updates job search queries.
            </p>
          </div>
          <RoleSwitcher />
        </div>
      </div>

      <RoleConfigCard />

      <div
        className={`mb-6 rounded-4xl border p-5 ${
          baseResume
            ? "border-emerald-200 bg-emerald-50/80"
            : "border-black/10 bg-white/60"
        }`}
      >
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="font-bold text-crextio-dark">Use My CV for all jobs</h2>
            <p className="mt-1 text-sm text-crextio-muted">
              Skip AI tailoring — same resume for every application.
            </p>
          </div>
          <Toggle checked={baseResume} onChange={toggleBaseResume} label={baseResume ? "ON" : "OFF"} />
        </div>
      </div>

      <Tabs
        active={tab}
        onChange={setTab}
        tabs={[
          { id: "profile", label: "Profile" },
          { id: "resume", label: "Resume" },
          { id: "searches", label: "Job Search" },
          { id: "settings", label: "LLM & Settings" },
        ]}
      />

      {tab === "profile" && (
        <div className="space-y-6">
          <FormCard title="Personal Information">
            <div className="grid gap-4 sm:grid-cols-2">
              <F label="Full Name" value={per.full_name} onChange={(v) => setP("personal.full_name", v)} />
              <F label="Email" value={per.email} onChange={(v) => setP("personal.email", v)} />
              <F label="Phone" value={per.phone} onChange={(v) => setP("personal.phone", v)} />
              <F label="City" value={per.city} onChange={(v) => setP("personal.city", v)} />
              <F label="State/Province" value={per.province_state} onChange={(v) => setP("personal.province_state", v)} />
              <F label="Country" value={per.country} onChange={(v) => setP("personal.country", v)} />
              <F label="Postal Code" value={per.postal_code} onChange={(v) => setP("personal.postal_code", v)} />
              <F label="LinkedIn URL" value={per.linkedin_url} onChange={(v) => setP("personal.linkedin_url", v)} />
              <F label="GitHub URL" value={per.github_url} onChange={(v) => setP("personal.github_url", v)} />
              <F label="Portfolio URL" value={per.portfolio_url} onChange={(v) => setP("personal.portfolio_url", v)} />
            </div>
          </FormCard>
          <FormCard title="Work & Compensation">
            <div className="grid gap-4 sm:grid-cols-2">
              <Check label="Legally authorized to work" checked={!!wa.legally_authorized_to_work} onChange={(v) => setP("work_authorization.legally_authorized_to_work", v)} />
              <Check label="Requires sponsorship" checked={!!wa.require_sponsorship} onChange={(v) => setP("work_authorization.require_sponsorship", v)} />
              <F label="Target Role" value={exp.target_role} onChange={(v) => setP("experience.target_role", v)} />
              <F label="Years of Experience" value={exp.years_of_experience_total} onChange={(v) => setP("experience.years_of_experience_total", v)} />
              <F label="Education Level" value={exp.education_level} onChange={(v) => setP("experience.education_level", v)} />
              <F label="Expected Salary" value={comp.salary_expectation} onChange={(v) => setP("compensation.salary_expectation", v)} />
              <F label="Currency" value={comp.salary_currency} onChange={(v) => setP("compensation.salary_currency", v)} />
              <F label="Earliest Start" value={avail.earliest_start_date} onChange={(v) => setP("availability.earliest_start_date", v)} />
            </div>
          </FormCard>
          <FormCard title="Skills (comma-separated)">
            <div className="grid gap-4">
              <F label="Programming Languages" value={asList(sk.programming_languages).join(", ")} onChange={(v) => setP("skills_boundary.programming_languages", splitComma(v))} />
              <F label="Frameworks" value={asList(sk.frameworks).join(", ")} onChange={(v) => setP("skills_boundary.frameworks", splitComma(v))} />
              <F label="Tools" value={asList(sk.tools).join(", ")} onChange={(v) => setP("skills_boundary.tools", splitComma(v))} />
            </div>
          </FormCard>
          <FormCard title="Resume Facts">
            <div className="grid gap-4 sm:grid-cols-2">
              <F label="Preserved Companies" value={asList(rf.preserved_companies).join(", ")} onChange={(v) => setP("resume_facts.preserved_companies", splitComma(v))} />
              <F label="Preserved Projects" value={asList(rf.preserved_projects).join(", ")} onChange={(v) => setP("resume_facts.preserved_projects", splitComma(v))} />
              <F label="School" value={rf.preserved_school} onChange={(v) => setP("resume_facts.preserved_school", v)} />
              <F label="Real Metrics" value={asList(rf.real_metrics).join(", ")} onChange={(v) => setP("resume_facts.real_metrics", splitComma(v))} />
            </div>
          </FormCard>
          <Button onClick={saveProfile}>Save Profile</Button>
        </div>
      )}

      {tab === "resume" && (
        <div className="space-y-6">
          <FormCard title="Resume File" subtitle="Upload .txt or .pdf → ~/.applypilot/resume.txt">
            <input type="file" accept=".txt,.pdf,.text" onChange={(e) => setUploadFile(e.target.files?.[0] || null)} className="text-sm" />
            <Button className="mt-3" variant="secondary" onClick={uploadResume}>
              Upload File
            </Button>
            <p className="mt-3 text-xs text-crextio-muted">{resumeStatus}</p>
          </FormCard>
          <FormCard title="Edit Resume Text">
            <Textarea rows={16} value={resumeText} onChange={(e) => setResumeText(e.target.value)} className="font-mono" />
            <Button
              className="mt-3"
              onClick={async () => {
                try {
                  await api.saveResumeText(resumeText);
                  toast("Resume saved");
                } catch (e) {
                  toast(e instanceof Error ? e.message : "Save failed", "error");
                }
              }}
            >
              Save Resume Text
            </Button>
          </FormCard>
        </div>
      )}

      {tab === "searches" && (
        <div className="space-y-6">
          <FormCard title="Discovery Sources">
            <div className="flex flex-wrap gap-4">
              {(["jobspy", "workday", "smartextract"] as const).map((src) => (
                <Check
                  key={src}
                  label={src === "jobspy" ? "JobSpy" : src === "workday" ? "Workday portals" : "Smart extract"}
                  checked={sources.includes(src)}
                  onChange={(on) => {
                    const next = on ? [...new Set([...sources, src])] : sources.filter((s) => s !== src);
                    setSearches({ ...searches, discovery: { ...disc, sources: next } });
                  }}
                />
              ))}
            </div>
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <F
                label="Max jobs to keep (0 = unlimited)"
                value={disc.max_jobs ?? ""}
                onChange={(v) => setSearches({ ...searches, discovery: { ...disc, max_jobs: parseInt(v, 10) || 0 } })}
              />
            </div>
          </FormCard>
          <FormCard title="Search Defaults">
            <div className="grid gap-4 sm:grid-cols-2">
              <F label="Default Location" value={d.location} onChange={(v) => setSearches({ ...searches, defaults: { ...d, location: v } })} />
              <F label="Distance (miles)" value={d.distance} onChange={(v) => setSearches({ ...searches, defaults: { ...d, distance: parseInt(v, 10) || 0 } })} />
              <F label="Hours Old" value={d.hours_old} onChange={(v) => setSearches({ ...searches, defaults: { ...d, hours_old: parseInt(v, 10) || 72 } })} />
              <F label="Results Per Site" value={d.results_per_site} onChange={(v) => setSearches({ ...searches, defaults: { ...d, results_per_site: parseInt(v, 10) || 50 } })} />
            </div>
          </FormCard>
          <FormCard title="Job Queries" subtitle="One per line: query | tier">
            <Textarea
              rows={8}
              className="font-mono"
              value={(searches.queries || []).map(formatQueryLine).join("\n")}
              onChange={(e) => {
                const queries = e.target.value.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => {
                  const [q, t] = line.split("|").map((x) => x.trim());
                  return { query: q, tier: parseInt(t, 10) || 1 };
                });
                setSearches({ ...searches, queries });
              }}
            />
          </FormCard>
          <FormCard title="Locations" subtitle="One per line: location | remote true/false">
            <Textarea
              rows={4}
              className="font-mono"
              value={(searches.locations || []).map(formatLocationLine).join("\n")}
              onChange={(e) => {
                const locations = e.target.value.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => {
                  const [loc, rem] = line.split("|").map((x) => x.trim());
                  return { location: loc, remote: rem === "true" };
                });
                setSearches({ ...searches, locations });
              }}
            />
          </FormCard>
          <FormCard title="Filters">
            <div className="grid gap-4 sm:grid-cols-2">
              <F label="Boards (comma-separated)" value={(searches.boards || []).join(", ")} onChange={(v) => setSearches({ ...searches, boards: splitComma(v) })} />
              <F label="Country (Indeed)" value={searches.country || d.country_indeed} onChange={(v) => setSearches({ ...searches, country: v, defaults: { ...d, country_indeed: v } })} />
              <Check label="LinkedIn Easy Apply only" checked={!!d.easy_apply} onChange={(v) => setSearches({ ...searches, defaults: { ...d, easy_apply: v } })} />
              <F label="Your Experience (years)" value={f.experience_years ?? ""} onChange={(v) => setSearches({ ...searches, filters: { ...f, experience_years: parseInt(v, 10) || null } })} />
            </div>
            <div className="mt-4 grid gap-4">
              <Field label="Exclude titles" hint="One per line">
                <Textarea rows={4} className="font-mono" value={asLines(f.exclude_titles)} onChange={(e) => setSearches({ ...searches, filters: { ...f, exclude_titles: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) } })} />
              </Field>
              <Field label="Title must contain" hint="One per line (role-specific)">
                <Textarea rows={3} className="font-mono" value={asLines(f.title_must_contain)} onChange={(e) => setSearches({ ...searches, filters: { ...f, title_must_contain: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) } })} />
              </Field>
              <Field label="Accept locations" hint="One per line">
                <Textarea rows={3} className="font-mono" value={asLines(loc.accept_patterns)} onChange={(e) => setSearches({ ...searches, location: { ...loc, accept_patterns: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) } })} />
              </Field>
            </div>
          </FormCard>
          <Button onClick={saveSearches}>Save Search Config</Button>
        </div>
      )}

      {tab === "settings" && (
        <div className="space-y-6">
          <FormCard title="Email reports" subtitle="Job list emails go to all addresses below">
            <div className="grid gap-4">
              <F
                label="Primary email (REPORT_EMAIL_TO)"
                value={settings.REPORT_EMAIL_TO || ""}
                onChange={(v) => setSettings({ ...settings, REPORT_EMAIL_TO: v })}
              />
              <Field
                label="Additional emails"
                hint="Comma-separated — e.g. colleague@company.com, personal@gmail.com"
              >
                <Textarea
                  rows={2}
                  value={settings.REPORT_EMAIL_EXTRA || ""}
                  onChange={(e) => setSettings({ ...settings, REPORT_EMAIL_EXTRA: e.target.value })}
                  placeholder="golukumar.singh@visnet.in"
                />
              </Field>
            </div>
          </FormCard>

          <FormCard title="LLM & API Keys" subtitle="Saved to ~/.applypilot/.env">
            <div className="grid gap-4">
              {SETTING_KEYS.map(([key, label]) => (
                <F
                  key={key}
                  label={label}
                  value={settings[key] || ""}
                  onChange={(v) => setSettings({ ...settings, [key]: v })}
                />
              ))}
            </div>
            <Button className="mt-4" onClick={saveSettings}>
              Save Settings
            </Button>
          </FormCard>
        </div>
      )}
    </div>
  );
}

function FormCard({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader title={title} subtitle={subtitle} />
      <CardBody>{children}</CardBody>
    </Card>
  );
}

function F({ label, value, onChange }: { label: string; value: unknown; onChange: (v: string) => void }) {
  return (
    <Field label={label}>
      <Input value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

function Check({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="rounded accent-crextio-yellow" />
      {label}
    </label>
  );
}
