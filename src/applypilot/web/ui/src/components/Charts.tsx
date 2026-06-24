import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Stats } from "../api";

const YELLOW = "#F9D462";
const DARK = "#1A1A1A";
const MUTED = "#D4CFC6";

export function ScoreBarChart({ buckets }: { buckets: Record<string, number> }) {
  const order = ["0-3", "3-5", "5-7", "7-8", "8-10"];
  const data = order.map((key) => ({
    name: key,
    count: buckets[key] ?? 0,
  }));
  const max = Math.max(...data.map((d) => d.count), 1);
  const highlight = data.findIndex((d) => d.name === "7-8" || d.name === "8-10");

  return (
    <div className="h-52 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
          <XAxis
            dataKey="name"
            axisLine={false}
            tickLine={false}
            tick={{ fill: "#8A8A8A", fontSize: 12 }}
          />
          <YAxis hide domain={[0, max]} />
          <Tooltip
            cursor={{ fill: "rgba(0,0,0,0.04)" }}
            contentStyle={{
              borderRadius: 16,
              border: "none",
              boxShadow: "0 4px 24px rgba(0,0,0,0.08)",
            }}
          />
          <Bar dataKey="count" radius={[12, 12, 12, 12]} maxBarSize={36}>
            {data.map((_, i) => (
              <Cell key={i} fill={i === highlight ? YELLOW : i % 2 ? MUTED : DARK} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function SitePieChart({ bySite }: { bySite: Record<string, number> }) {
  const colors = [YELLOW, DARK, MUTED, "#B8B0A4", "#E8E2D8"];
  const data = Object.entries(bySite).map(([name, value]) => ({ name, value }));

  if (!data.length) {
    return (
      <div className="flex h-40 items-center justify-center text-sm text-crextio-muted">
        No site data yet
      </div>
    );
  }

  return (
    <div className="h-40 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={data}
            cx="50%"
            cy="50%"
            innerRadius={42}
            outerRadius={64}
            paddingAngle={3}
            dataKey="value"
          >
            {data.map((_, i) => (
              <Cell key={i} fill={colors[i % colors.length]} />
            ))}
          </Pie>
          <Tooltip
            contentStyle={{
              borderRadius: 16,
              border: "none",
              boxShadow: "0 4px 24px rgba(0,0,0,0.08)",
            }}
          />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

export function WeeklyActivityChart({ stats }: { stats: Stats }) {
  const applied = stats.applied ?? 0;
  const skipped = stats.skipped ?? 0;
  const pending = stats.pending_action ?? Math.max(0, stats.total - applied - skipped);
  const tailored = stats.tailored ?? 0;
  const data = [
    { name: "Applied", count: applied, fill: "#10b981" },
    { name: "Skipped", count: skipped, fill: "#9CA3AF" },
    { name: "Pending", count: pending, fill: DARK },
    { name: "Tailored CV", count: tailored, fill: YELLOW },
  ];
  const max = Math.max(...data.map((d) => d.count), 1);

  return (
    <div>
      <div className="mb-4 flex items-baseline justify-between">
        <div>
          <p className="text-sm text-crextio-muted">Application tracking</p>
          <p className="text-2xl font-bold text-crextio-dark">
            {applied}{" "}
            <span className="text-base font-medium text-crextio-muted">applied</span>
            <span className="mx-2 text-crextio-muted">·</span>
            {skipped}{" "}
            <span className="text-base font-medium text-crextio-muted">skipped</span>
          </p>
        </div>
        <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-800">
          {stats.total} jobs saved
        </span>
      </div>
      <div className="h-52 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
            <XAxis
              dataKey="name"
              axisLine={false}
              tickLine={false}
              tick={{ fill: "#8A8A8A", fontSize: 12 }}
            />
            <YAxis hide domain={[0, max]} />
            <Tooltip
              cursor={{ fill: "rgba(0,0,0,0.04)" }}
              contentStyle={{
                borderRadius: 16,
                border: "none",
                boxShadow: "0 4px 24px rgba(0,0,0,0.08)",
              }}
            />
            <Bar dataKey="count" radius={[12, 12, 12, 12]} maxBarSize={48}>
              {data.map((d, i) => (
                <Cell key={i} fill={d.fill} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-2 text-xs text-crextio-muted">
        Jobs stay in the database after you apply or skip — use Jobs → All saved to review history.
      </p>
    </div>
  );
}

export function PipelineRing({
  percent,
  label,
  sublabel,
}: {
  percent: number;
  label: string;
  sublabel: string;
}) {
  const r = 54;
  const c = 2 * Math.PI * r;
  const offset = c - (percent / 100) * c;

  return (
    <div className="relative mx-auto flex h-44 w-44 items-center justify-center">
      <svg className="-rotate-90" width="176" height="176" viewBox="0 0 176 176">
        <circle cx="88" cy="88" r={r} fill="none" stroke="#E8E2D8" strokeWidth="14" />
        <circle
          cx="88"
          cy="88"
          r={r}
          fill="none"
          stroke="#F9D462"
          strokeWidth="14"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={offset}
          className="transition-all duration-700"
        />
      </svg>
      <div className="absolute text-center">
        <p className="text-3xl font-bold text-crextio-dark">{label}</p>
        <p className="text-xs text-crextio-muted">{sublabel}</p>
      </div>
    </div>
  );
}

export function StageProgressBars({ stats }: { stats: Stats }) {
  const total = stats.total || 1;
  const stages = [
    { label: "Discovered", value: stats.total, color: DARK },
    { label: "Scored", value: stats.scored, color: YELLOW },
    { label: "Tailored", value: stats.tailored, color: MUTED },
    { label: "Applied", value: stats.applied ?? 0, color: "#10b981" },
    { label: "Skipped", value: stats.skipped ?? 0, color: "#9CA3AF" },
  ];

  return (
    <div className="flex flex-wrap gap-6 md:gap-10">
      {stages.map((s) => {
        const pct = Math.round((s.value / total) * 100);
        return (
          <div key={s.label} className="min-w-[120px] flex-1">
            <div className="mb-2 flex items-center justify-between text-sm">
              <span className="font-medium text-crextio-dark">{s.label}</span>
              <span className="text-crextio-muted">{pct}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-black/5">
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{ width: `${pct}%`, backgroundColor: s.color }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
