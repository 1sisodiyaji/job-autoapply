export function formatQueryLine(q: { query?: string; tier?: number } | string): string {
  if (typeof q === "string") return q;
  return `${q.query ?? ""} | ${q.tier ?? 1}`;
}

export function formatLocationLine(l: { location?: string; remote?: boolean } | string): string {
  if (typeof l === "string") return l;
  return `${l.location ?? ""} | ${l.remote ? "true" : "false"}`;
}

/** Safe join for YAML fields that may be string or string[]. */
export function asLines(value: unknown): string {
  if (value == null) return "";
  if (Array.isArray(value)) return value.map(String).join("\n");
  if (typeof value === "string") return value;
  return String(value);
}
