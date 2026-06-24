export function splitComma(s: string): string[] {
  return String(s || "")
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
}

export function isBaseResumeEnabled(value: string | undefined): boolean {
  return ["1", "true", "yes", "on"].includes(String(value || "").trim().toLowerCase());
}

export function scoreClass(score: number | null | undefined): string {
  if (score == null) return "bg-black/10 text-crextio-muted";
  if (score >= 7) return "bg-emerald-100 text-emerald-800";
  if (score >= 5) return "bg-amber-100 text-amber-800";
  return "bg-red-100 text-red-800";
}

export function tailorLabel(j: {
  tailored_resume_path?: string | null;
  tailor_attempts?: number | null;
}): { text: string; cls: string } {
  if (j.tailored_resume_path) return { text: "Yes", cls: "text-emerald-600 font-semibold" };
  if ((j.tailor_attempts || 0) > 0) return { text: "No", cls: "text-red-600 font-semibold" };
  return { text: "—", cls: "text-crextio-muted" };
}

export function parseQueries(text: string) {
  return String(text || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((line) => {
      const [q, tier] = line.split("|").map((s) => s.trim());
      return { query: q, tier: parseInt(tier, 10) || 1 };
    });
}

export function parseLocations(text: string) {
  return String(text || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((line) => {
      const parts = line.split("|").map((s) => s.trim());
      const remote = (parts[1] || "false").toLowerCase() === "true";
      return { location: parts[0], remote };
    });
}

export function linesFromList(value: unknown): string {
  if (value == null) return "";
  if (Array.isArray(value)) return value.map(String).join("\n");
  if (typeof value === "string") return value;
  return String(value);
}

export function asList(v: unknown): string[] {
  if (Array.isArray(v)) return v as string[];
  if (typeof v === "string" && v.trim()) return splitComma(v);
  return [];
}
