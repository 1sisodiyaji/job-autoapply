/** Shared helpers for ApplyPilot web UI (Tailwind only) */

function toast(message, type = "success") {
  const colors =
    type === "error"
      ? "bg-red-600 text-white"
      : "bg-emerald-600 text-white";
  const el = document.createElement("div");
  el.className = `fixed bottom-4 right-4 z-[100] px-4 py-3 rounded-lg shadow-lg text-sm font-medium ${colors}`;
  el.textContent = message;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const err = await res.json();
      detail = err.detail || JSON.stringify(err);
    } catch (_) {}
    throw new Error(detail);
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return res.json();
  return res.text();
}

function scoreClass(score) {
  if (score == null) return "bg-gray-200 text-gray-600 dark:bg-gray-700 dark:text-gray-300";
  if (score >= 7) return "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300";
  if (score >= 5) return "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300";
  return "bg-red-100 text-red-800 dark:bg-red-900/50 dark:text-red-300";
}

function esc(str) {
  const d = document.createElement("div");
  d.textContent = str ?? "";
  return d.innerHTML;
}

function splitComma(s) {
  return String(s || "")
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
}

function isBaseResumeEnabled(value) {
  return ["1", "true", "yes", "on"].includes(String(value || "").trim().toLowerCase());
}

function initPageIcon(iconName, variant = "total") {
  const el = document.getElementById("page-icon");
  if (!el) return;
  el.className = `ap-page-hero-icon ap-stat-icon--${variant}`;
  el.innerHTML = icon(iconName, "w-6 h-6");
}

function spinnerHtml(className = "w-4 h-4 animate-spin shrink-0 inline-block") {
  return iconSpinner(className);
}

/** Resolve LLM model for auto-apply from settings */
async function getApplyModel() {
  try {
    const s = await api("/api/settings");
    const v = s.values || {};
    return v.LLM_MODEL || "ai/smollm2";
  } catch (_) {
    return "ai/smollm2";
  }
}

/** Email ranked job list only (no pipeline). */
async function sendEmailReport(minScore = 7) {
  const r = await api(`/api/report/send?min_score=${minScore}`, { method: "POST" });
  toast(`Email sent to ${r.to} (${r.jobs} jobs, ${r.tailored_yes} tailored)`);
  return r;
}

/** Start full pipeline: discover → score → tailor → pdf → email */
async function triggerFullPipeline(minScore = 7) {
  if (!confirm("Run full pipeline (fetch, rank, tailor CVs, email report)? This may take a while.")) return;
  await api("/api/pipeline/run", {
    method: "POST",
    body: JSON.stringify({
      stages: ["discover", "enrich", "score", "tailor", "pdf", "report"],
      min_score: minScore,
      workers: 1,
      validation: "lenient",
    }),
  });
  toast("Pipeline started — check Dashboard for progress");
  if (location.pathname !== "/") location.href = "/";
}

/** Global auto-apply trigger (legacy — hidden when disabled) */
async function triggerAutoApply(minScore = 7) {
  const q = await api(`/api/apply/queue?min_score=${minScore}`);
  if (!q.count) {
    toast("No jobs ready for auto-apply", "error");
    return;
  }
  if (!confirm(`Apply to ${q.count} job(s) now?`)) return;

  const model = await getApplyModel();
  await api("/api/apply/all", {
    method: "POST",
    body: JSON.stringify({
      min_score: minScore,
      dry_run: false,
      model,
      workers: 1,
    }),
  });
  toast(`Auto-apply started (${q.count} jobs)`);
  window.dispatchEvent(new CustomEvent("ap:apply-started"));
}

const LOG_HEIGHT_KEY = "ap-log-height";
const LOG_MIN_PX = 128;
const LOG_MAX_VH = 0.6;

function initLogResize(viewerId = "log-viewer", handleId = "log-resize-handle") {
  const viewer = document.getElementById(viewerId);
  const handle = document.getElementById(handleId);
  if (!viewer || !handle) return;

  const saved = localStorage.getItem(LOG_HEIGHT_KEY);
  if (saved) {
    const maxH = window.innerHeight * LOG_MAX_VH;
    viewer.style.height = `${Math.min(parseInt(saved, 10) || LOG_MIN_PX, maxH)}px`;
  }

  function clampHeight(px) {
    const maxH = window.innerHeight * LOG_MAX_VH;
    return Math.max(LOG_MIN_PX, Math.min(maxH, px));
  }

  function startDrag(clientY) {
    const startY = clientY;
    const startH = viewer.offsetHeight;
    handle.classList.add("is-dragging");
    document.body.style.cursor = "ns-resize";
    document.body.style.userSelect = "none";

    function onMove(y) {
      viewer.style.height = `${clampHeight(startH + (y - startY))}px`;
    }

    function onMouseMove(e) { onMove(e.clientY); }
    function onTouchMove(e) {
      if (e.touches[0]) onMove(e.touches[0].clientY);
    }
    function endDrag() {
      handle.classList.remove("is-dragging");
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      localStorage.setItem(LOG_HEIGHT_KEY, String(viewer.offsetHeight));
      document.removeEventListener("mousemove", onMouseMove);
      document.removeEventListener("mouseup", endDrag);
      document.removeEventListener("touchmove", onTouchMove);
      document.removeEventListener("touchend", endDrag);
    }

    document.addEventListener("mousemove", onMouseMove);
    document.addEventListener("mouseup", endDrag);
    document.addEventListener("touchmove", onTouchMove, { passive: false });
    document.addEventListener("touchend", endDrag);
  }

  handle.addEventListener("mousedown", (e) => {
    e.preventDefault();
    startDrag(e.clientY);
  });
  handle.addEventListener("touchstart", (e) => {
    if (e.touches[0]) {
      e.preventDefault();
      startDrag(e.touches[0].clientY);
    }
  }, { passive: false });

  window.addEventListener("resize", () => {
    if (viewer.style.height) {
      viewer.style.height = `${clampHeight(viewer.offsetHeight)}px`;
    }
  });
}

/* Theme */
function initTheme() {
  const stored = localStorage.getItem("ap-theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const dark = stored === "dark" || (!stored && prefersDark);
  document.documentElement.classList.toggle("dark", dark);
  updateThemeIcons();
}

function toggleTheme() {
  const dark = !document.documentElement.classList.contains("dark");
  document.documentElement.classList.toggle("dark", dark);
  localStorage.setItem("ap-theme", dark ? "dark" : "light");
  updateThemeIcons();
}

function updateThemeIcons() {
  const dark = document.documentElement.classList.contains("dark");
  document.querySelectorAll("[data-theme-icon]").forEach((el) => {
    el.innerHTML = dark ? icon("sun", "w-5 h-5") : icon("moon", "w-5 h-5");
  });
}

document.addEventListener("DOMContentLoaded", initTheme);
