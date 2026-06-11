/** Shared helpers for ApplyPilot web UI (Tailwind only) */

function toast(message, type = "success") {
  const colors =
    type === "error"
      ? "bg-red-600 text-white"
      : "bg-emerald-600 text-white";
  const el = document.createElement("div");
  el.className = `fixed bottom-20 md:bottom-4 right-4 z-[100] px-4 py-3 rounded-lg shadow-lg text-sm font-medium ${colors}`;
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

function spinnerHtml(className = "w-4 h-4 animate-spin shrink-0 inline-block") {
  return iconSpinner(className);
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
