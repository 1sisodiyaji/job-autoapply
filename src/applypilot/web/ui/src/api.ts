// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type ProfileData = Record<string, any>;
export type SearchesData = Record<string, any>;

export interface Stats {
  total: number;
  scored: number;
  tailored: number;
  pdf_ready: number;
  ready_to_apply: number;
  applied: number;
  skipped: number;
  pending_action: number;
  by_site: [string, number][];
  score_distribution: [number, number][];
  use_base_resume?: boolean;
}

export interface Features {
  auto_apply_enabled: boolean;
  email_report_enabled: boolean;
  smtp_configured: boolean;
  report_email_to?: string;
  report_email_recipients?: string[];
  schedule: {
    configured_enabled: boolean;
    stages: string[];
    interval_hours?: number;
  };
}

export interface ProfileResponse {
  profile: ProfileData;
  path?: string;
}

export interface JobRow {
  url: string;
  title?: string;
  site?: string;
  fit_score?: number | null;
  tailored_resume_path?: string | null;
  tailor_attempts?: number | null;
  tailored_resume_pdf?: string | null;
  application_url?: string | null;
  apply_status?: string | null;
  applied_at?: string | null;
}

export interface ReportJob {
  title: string;
  site: string;
  fit_score: number;
  tailored: string;
  url?: string;
  has_pdf: boolean;
}

export interface ReportPreview {
  jobs: ReportJob[];
  count: number;
  min_score: number;
}

export interface PipelineStatus {
  running: boolean;
  current_stage?: string | null;
  stages: string[];
  error?: string | null;
  elapsed?: number | null;
  any_pipeline_active?: boolean;
}

export interface RoleInfo {
  id: string;
  label: string;
  target_role?: string;
  resume_txt: boolean;
  resume_pdf: boolean;
  data_dir?: string;
  queries_preview?: string[];
  locations_preview?: string[];
  active_config?: ActiveRoleConfig;
}

export interface ActiveRoleConfig {
  role: string;
  target_role: string;
  queries: { query: string; tier: number }[];
  locations: { location: string; remote: boolean }[];
  boards: string[];
  title_must_contain: string[];
  exclude_titles?: string[];
  resume_txt: boolean;
  resume_pdf: boolean;
  resume_txt_path?: string | null;
  resume_pdf_path?: string | null;
}

export interface RoleState {
  active: string;
  data_dir: string;
  roles: RoleInfo[];
  active_config?: ActiveRoleConfig;
}

export interface ResumeStatus {
  resume_txt: boolean;
  resume_pdf: boolean;
  txt_path?: string;
}

export interface SettingsResponse {
  values: Record<string, string>;
  llm_reset_deferred?: boolean;
}

export interface JobSpySchema {
  scrape_params: { key: string; source: string; desc: string }[];
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const err = await res.json();
      detail = err.detail || JSON.stringify(err);
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json();
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const text = await res.text();
    try {
      const j = JSON.parse(text);
      throw new Error(j.detail || j.error || text);
    } catch (e) {
      if (e instanceof Error && e.message !== text) throw e;
      throw new Error(text);
    }
  }
  return res.json();
}

export function scoreBuckets(dist: [number, number][]): Record<string, number> {
  const buckets: Record<string, number> = {
    "0-3": 0,
    "3-5": 0,
    "5-7": 0,
    "7-8": 0,
    "8-10": 0,
  };
  for (const [score, count] of dist) {
    if (score < 3) buckets["0-3"] += count;
    else if (score < 5) buckets["3-5"] += count;
    else if (score < 7) buckets["5-7"] += count;
    else if (score < 8) buckets["7-8"] += count;
    else buckets["8-10"] += count;
  }
  return buckets;
}

export function siteMap(bySite: [string, number][]): Record<string, number> {
  return Object.fromEntries(bySite);
}

export const api = {
  stats: () => get<Stats>("/api/stats"),
  features: () => get<Features>("/api/features"),
  profile: () => get<ProfileResponse>("/api/profile"),
  saveProfile: (profile: ProfileData) => post<{ status: string }>("/api/profile", { profile }),
  reportPreview: () => get<ReportPreview>("/api/report/preview"),
  pipelineStatus: () => get<PipelineStatus>("/api/pipeline/status"),
  sendReport: (minScore = 7) =>
    post<{ status: string; to: string; jobs: number; tailored_yes: number }>(
      `/api/report/send?min_score=${minScore}`
    ),
  runPipeline: (stages?: string[], minScore = 7) =>
    post<{ status: string }>("/api/pipeline/run", {
      stages: stages ?? ["discover", "enrich", "score", "tailor", "pdf", "report"],
      min_score: minScore,
      workers: 1,
      validation: "lenient",
    }),
  runDiscover: (minScore = 7) =>
    post<{ status: string }>("/api/pipeline/run", {
      stages: ["discover", "enrich"],
      min_score: minScore,
      workers: 1,
      validation: "lenient",
    }),
  runScore: (minScore = 7) =>
    post<{ status: string }>("/api/pipeline/run", {
      stages: ["score"],
      min_score: minScore,
      workers: 1,
      validation: "lenient",
    }),
  runTailor: (minScore = 7) =>
    post<{ status: string }>("/api/pipeline/run", {
      stages: ["tailor", "pdf"],
      min_score: minScore,
      workers: 1,
      validation: "lenient",
    }),
  jobs: (stage: string, minScore?: number, limit = 200) => {
    let url = `/api/jobs?stage=${stage}&limit=${limit}`;
    if (minScore != null) url += `&min_score=${minScore}`;
    return get<{ jobs: JobRow[]; count: number }>(url);
  },
  resumeStatus: () => get<ResumeStatus>("/api/resume"),
  resumeContent: () => get<{ content: string }>("/api/resume/content"),
  saveResumeText: (content: string) => post<{ status: string }>("/api/resume/text", { content }),
  uploadResume: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch("/api/resume/upload", { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Upload failed");
    }
    return res.json();
  },
  searches: () => get<{ searches: SearchesData }>("/api/searches"),
  saveSearches: (searches: SearchesData) =>
    post<{ status: string }>("/api/searches", { searches }),
  settings: () => get<SettingsResponse>("/api/settings"),
  saveSettings: (values: Record<string, string>) =>
    post<SettingsResponse>("/api/settings", { values }),
  jobspySchema: () => get<JobSpySchema>("/api/jobspy/schema"),
  logs: (limit = 120) => get<{ logs: { ts: string; level: string; message: string }[]; count: number }>(
    `/api/logs?limit=${limit}`
  ),
  clearLogs: () => post<{ status: string }>("/api/logs/clear"),
  roleState: () => get<RoleState>("/api/role"),
  setRole: (role: string) =>
    post<RoleInfo & { status: string; active: string; active_config?: ActiveRoleConfig }>(
      "/api/role",
      { role }
    ),
  markApplied: (url: string) => post<{ status: string }>(`/api/jobs/mark-applied?url=${encodeURIComponent(url)}`),
  markSkipped: (url: string) =>
    post<{ status: string }>(`/api/jobs/mark-skipped?url=${encodeURIComponent(url)}`),
};
