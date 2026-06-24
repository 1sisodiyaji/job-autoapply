import { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { api, type SearchesData } from "../api";
import { formatLocationLine, formatQueryLine, asLines } from "../utils/searchFormat";
import { parseLocations, parseQueries, splitComma } from "../utils/helpers";
import { useToast } from "../components/Toast";
import { DashboardSkeleton } from "../components/Shell";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Field,
  Input,
  PageHeader,
  Select,
  Textarea,
} from "../components/ui";

const BOARDS = [
  { id: "indeed", label: "Indeed" },
  { id: "linkedin", label: "LinkedIn" },
  { id: "glassdoor", label: "Glassdoor" },
  { id: "zip_recruiter", label: "ZipRecruiter" },
  { id: "google", label: "Google Jobs" },
];

const JOB_TYPES = ["fulltime", "parttime", "internship", "contract", "temporary"];

export function JobSpyPage() {
  const { toast } = useToast();
  const [loading, setLoading] = useState(true);
  const [searches, setSearches] = useState<SearchesData>({});
  const [queriesText, setQueriesText] = useState("");
  const [locationsText, setLocationsText] = useState("");
  const [discoverMsg, setDiscoverMsg] = useState("");
  const [showRef, setShowRef] = useState(false);
  const [refRows, setRefRows] = useState<{ key: string; source: string; desc: string }[]>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const loadAll = async () => {
      try {
        const [s, schema] = await Promise.all([api.searches(), api.jobspySchema()]);
        const data = s.searches;
        setSearches(data);
        setQueriesText((data.queries || []).map(formatQueryLine).join("\n"));
        setLocationsText((data.locations || []).map(formatLocationLine).join("\n"));
        setRefRows(schema.scrape_params);
      } catch (e) {
        toast(e instanceof Error ? e.message : "Failed to load", "error");
      } finally {
        setLoading(false);
      }
    };
    loadAll();
    const onRole = () => loadAll();
    window.addEventListener("ap:role-changed", onRole);
    return () => window.removeEventListener("ap:role-changed", onRole);
  }, [toast]);

  const boards: string[] = searches.boards || ["indeed", "linkedin"];
  const d = searches.defaults || {};
  const js = searches.jobspy || {};
  const f = searches.filters || {};
  const loc = searches.location || {};
  const disc = searches.discovery || {};

  const toggleBoard = (id: string) => {
    const next = boards.includes(id) ? boards.filter((b) => b !== id) : [...boards, id];
    setSearches({ ...searches, boards: next });
  };

  const setDefault = (key: string, value: unknown) => {
    setSearches({ ...searches, defaults: { ...d, [key]: value } });
  };

  const setJobspy = (key: string, value: unknown) => {
    setSearches({ ...searches, jobspy: { ...js, [key]: value } });
  };

  const setFilter = (key: string, value: unknown) => {
    setSearches({ ...searches, filters: { ...f, [key]: value } });
  };

  const collectForm = (): SearchesData => {
    const liIds = splitComma(String(js.linkedin_company_ids?.join?.(",") ?? js.linkedin_company_ids ?? ""))
      .map(Number)
      .filter((n) => !isNaN(n));
    const existingSources = disc.sources || [];
    const otherSources = existingSources.filter((s: string) => s !== "jobspy");
    const jobspyOn = (disc.sources || ["jobspy"]).includes("jobspy");
    const sources = jobspyOn ? ["jobspy", ...otherSources] : otherSources;

    return {
      ...searches,
      country: searches.country || d.country_indeed || "India",
      discovery: { ...disc, sources, max_jobs: disc.max_jobs ?? 50 },
      boards,
      defaults: {
        ...d,
        country_indeed: String(d.country_indeed || "usa").toLowerCase(),
      },
      jobspy: {
        ...js,
        linkedin_company_ids: liIds.length ? liIds : js.linkedin_company_ids,
      },
      queries: parseQueries(queriesText),
      locations: parseLocations(locationsText),
      location: {
        accept_patterns: asLines(loc.accept_patterns).split("\n").filter(Boolean),
        reject_patterns: asLines(loc.reject_patterns).split("\n").filter(Boolean),
      },
      filters: {
        ...f,
        title_must_contain: asLines(f.title_must_contain).split("\n").filter(Boolean),
        exclude_titles: asLines(f.exclude_titles).split("\n").filter(Boolean),
      },
    };
  };

  const saveConfig = async () => {
    const payload = collectForm();
    if (!payload.boards?.length) {
      toast("Select at least one job board", "error");
      return;
    }
    if (!payload.queries?.length) {
      toast("Add at least one query", "error");
      return;
    }
    if (!payload.locations?.length) {
      toast("Add at least one location", "error");
      return;
    }
    setSaving(true);
    try {
      await api.saveSearches(payload);
      setSearches(payload);
      toast("JobSpy config saved");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Save failed", "error");
    } finally {
      setSaving(false);
    }
  };

  const runDiscover = async () => {
    try {
      await saveConfig();
      await api.runPipeline(["discover"]);
      setDiscoverMsg("Discover running — check Dashboard for progress.");
      toast("Discover started");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Failed", "error");
    }
  };

  if (loading) return <DashboardSkeleton />;

  return (
    <div>
      <PageHeader
        title="JobSpy Provider"
        description="Configure python-jobspy parameters — boards, search defaults, LinkedIn options, and filters. Saved to ~/.applypilot/searches.yaml."
        action={
          <div className="flex flex-wrap gap-2">
            <Button variant="yellow" onClick={runDiscover}>
              <Play className="h-4 w-4" />
              Run Discover
            </Button>
            <Button onClick={saveConfig} disabled={saving}>
              {saving ? "Saving…" : "Save Config"}
            </Button>
          </div>
        }
      />

      {discoverMsg && (
        <div className="mb-6 rounded-4xl border border-crextio-yellow/30 bg-crextio-yellow/10 px-5 py-3 text-sm">
          {discoverMsg}
        </div>
      )}

      <div className="space-y-6 pb-8">
        <Card>
          <CardHeader title="Job Boards" subtitle="site_name — which sites JobSpy scrapes" />
          <CardBody>
            <div className="flex flex-wrap gap-2">
              {BOARDS.map((b) => (
                <label
                  key={b.id}
                  className={`cursor-pointer rounded-full px-4 py-2 text-sm font-medium transition ${
                    boards.includes(b.id)
                      ? "bg-crextio-dark text-white"
                      : "bg-black/5 text-crextio-muted hover:bg-black/10"
                  }`}
                >
                  <input type="checkbox" className="sr-only" checked={boards.includes(b.id)} onChange={() => toggleBoard(b.id)} />
                  {b.label}
                </label>
              ))}
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Search Defaults" />
          <CardBody className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <NumField label="Results per site" value={d.results_per_site ?? 50} onChange={(v) => setDefault("results_per_site", v)} />
            <NumField label="Hours old" value={d.hours_old ?? 72} onChange={(v) => setDefault("hours_old", v)} />
            <NumField label="Distance (miles)" value={d.distance ?? 0} onChange={(v) => setDefault("distance", v)} />
            <Field label="Job type">
              <Select value={d.job_type || "fulltime"} onChange={(e) => setDefault("job_type", e.target.value)}>
                {JOB_TYPES.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </Select>
            </Field>
            <Field label="Country">
              <Input value={searches.country || "India"} onChange={(e) => setSearches({ ...searches, country: e.target.value })} />
            </Field>
            <Field label="Indeed country code">
              <Input value={d.country_indeed || "usa"} onChange={(e) => setDefault("country_indeed", e.target.value)} />
            </Field>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Queries & Locations" />
          <CardBody className="grid gap-5 lg:grid-cols-2">
            <Field label="Queries" hint="One per line: query | tier">
              <Textarea rows={8} className="font-mono" value={queriesText} onChange={(e) => setQueriesText(e.target.value)} />
            </Field>
            <Field label="Locations" hint="One per line: location | remote true/false">
              <Textarea rows={8} className="font-mono" value={locationsText} onChange={(e) => setLocationsText(e.target.value)} />
            </Field>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Board-Specific Options" />
          <CardBody className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Check label="LinkedIn Easy Apply only" checked={!!d.easy_apply} onChange={(v) => setDefault("easy_apply", v)} />
              <Check label="Fetch LinkedIn descriptions" checked={js.linkedin_fetch_description !== false} onChange={(v) => setJobspy("linkedin_fetch_description", v)} />
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="LinkedIn company IDs" hint="Comma-separated">
                <Input value={(js.linkedin_company_ids || []).join(", ")} onChange={(e) => setJobspy("linkedin_company_ids", splitComma(e.target.value).map(Number))} />
              </Field>
              <Field label="Google search term override">
                <Input value={js.google_search_term || ""} onChange={(e) => setJobspy("google_search_term", e.target.value)} />
              </Field>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Post-Fetch Filters" />
          <CardBody className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <NumField label="Your experience (years)" value={f.experience_years ?? 2} onChange={(v) => setFilter("experience_years", v)} />
              <NumField label="Experience slack" value={f.experience_slack_years ?? 1} onChange={(v) => setFilter("experience_slack_years", v)} />
              <NumField label="Max years required" value={f.max_years_required ?? ""} onChange={(v) => setFilter("max_years_required", v || undefined)} />
              <Check label="Skip senior titles" checked={f.skip_senior_titles !== false} onChange={(v) => setFilter("skip_senior_titles", v)} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Field label="Accept location patterns">
                <Textarea rows={3} className="font-mono" value={asLines(loc.accept_patterns)} onChange={(e) => setSearches({ ...searches, location: { ...loc, accept_patterns: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) } })} />
              </Field>
              <Field label="Reject location patterns">
                <Textarea rows={3} className="font-mono" value={asLines(loc.reject_patterns)} onChange={(e) => setSearches({ ...searches, location: { ...loc, reject_patterns: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) } })} />
              </Field>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Advanced & Network" />
          <CardBody className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Description format">
                <Select value={js.description_format || "markdown"} onChange={(e) => setJobspy("description_format", e.target.value)}>
                  <option value="markdown">Markdown</option>
                  <option value="html">HTML</option>
                </Select>
              </Field>
              <NumField label="Offset" value={js.offset ?? 0} onChange={(v) => setJobspy("offset", v)} />
              <NumField label="Verbose (0–2)" value={js.verbose ?? 0} onChange={(v) => setJobspy("verbose", v)} />
              <NumField label="Max retries" value={js.max_retries ?? 2} onChange={(v) => setJobspy("max_retries", v)} />
              <NumField label="Backoff (seconds)" value={js.backoff_seconds ?? 5} onChange={(v) => setJobspy("backoff_seconds", v)} />
              <Check label="Enforce annual salary" checked={!!js.enforce_annual_salary} onChange={(v) => setJobspy("enforce_annual_salary", v)} />
            </div>
            <Field label="Proxy" hint="host:port or host:port:user:pass">
              <Input value={js.proxy || searches.proxy || ""} onChange={(e) => setJobspy("proxy", e.target.value)} className="font-mono" />
            </Field>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Discovery Limits" />
          <CardBody className="grid gap-4 sm:grid-cols-2">
            <NumField label="Max jobs in database" value={disc.max_jobs ?? 50} onChange={(v) => setSearches({ ...searches, discovery: { ...disc, max_jobs: v } })} />
            <Check
              label="JobSpy enabled in pipeline"
              checked={(disc.sources || ["jobspy"]).includes("jobspy")}
              onChange={(on) => {
                const src = disc.sources || ["jobspy"];
                const other = src.filter((s: string) => s !== "jobspy");
                setSearches({ ...searches, discovery: { ...disc, sources: on ? ["jobspy", ...other] : other } });
              }}
            />
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Parameter Reference"
            action={
              <Button variant="secondary" className="text-xs py-2" onClick={() => setShowRef(!showRef)}>
                {showRef ? "Hide" : "Show"}
              </Button>
            }
          />
          {showRef && (
            <CardBody className="overflow-x-auto p-0">
              <table className="w-full text-sm">
                <thead className="border-b border-black/5 text-left text-xs uppercase text-crextio-muted">
                  <tr>
                    <th className="px-4 py-3">Parameter</th>
                    <th className="px-4 py-3">UI Field</th>
                    <th className="px-4 py-3">Description</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-black/5">
                  {refRows.map((p) => (
                    <tr key={p.key}>
                      <td className="px-4 py-2 font-mono text-xs">{p.key}</td>
                      <td className="px-4 py-2 text-xs text-crextio-muted">{p.source}</td>
                      <td className="px-4 py-2 text-xs">{p.desc}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardBody>
          )}
        </Card>

        <div className="flex justify-end">
          <Button onClick={saveConfig} disabled={saving}>
            Save JobSpy Config
          </Button>
        </div>
      </div>
    </div>
  );
}

function NumField({ label, value, onChange }: { label: string; value: number | string; onChange: (v: number) => void }) {
  return (
    <Field label={label}>
      <Input type="number" value={value} onChange={(e) => onChange(parseFloat(e.target.value) || 0)} />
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
