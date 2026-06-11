/** Shared app shell — collapsible sidebar + mobile bottom nav */

const SIDEBAR_KEY = "ap-sidebar-open";

function appShell(activePage) {
  const pages = [
    { id: "dashboard", href: "/", label: "Dashboard", icon: "dashboard" },
    { id: "setup", href: "/setup", label: "Setup", icon: "setup" },
    { id: "jobs", href: "/jobs", label: "Jobs", icon: "jobs" },
  ];

  const sideLinks = pages
    .map((p) => {
      const active = activePage === p.id;
      return `
    <a data-nav data-nav-side href="${p.href}"
       class="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors
              ${active
                ? "bg-blue-600 text-white hover:bg-blue-700"
                : "text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800"}">
      ${icon(p.icon)}
      <span class="sidebar-label truncate">${p.label}</span>
    </a>`;
    })
    .join("");

  const bottomLinks = pages
    .map((p) => {
      const active = activePage === p.id;
      return `
    <a data-nav data-nav-bottom href="${p.href}"
       class="flex flex-1 flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-medium transition-colors
              ${active ? "text-blue-600 dark:text-blue-400" : "text-gray-500 dark:text-gray-400"}">
      ${icon(p.icon, "w-6 h-6")}
      ${p.label}
    </a>`;
    })
    .join("");

  return `
  <div id="sidebar-backdrop" class="fixed inset-0 z-40 bg-black/40 hidden md:hidden" aria-hidden="true"></div>

  <aside id="app-sidebar"
    class="fixed top-0 left-0 z-50 flex h-full w-56 flex-col border-r border-gray-200 bg-white shadow-lg transition-transform duration-200 ease-in-out dark:border-gray-800 dark:bg-gray-900 -translate-x-full md:translate-x-0">
    <div class="flex h-14 shrink-0 items-center justify-between border-b border-gray-200 px-4 dark:border-gray-800">
      <div class="font-bold text-lg sidebar-label">
        Apply<span class="text-blue-600 dark:text-blue-400">Pilot</span>
      </div>
      <button type="button" id="sidebar-close" class="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800" aria-label="Close sidebar">
        ${icon("close", "w-5 h-5")}
      </button>
    </div>
    <nav class="flex-1 space-y-1 overflow-y-auto p-3">${sideLinks}</nav>
    <div class="shrink-0 border-t border-gray-200 p-3 dark:border-gray-800">
      <button type="button" data-theme-toggle
        class="flex w-full items-center justify-center gap-2 rounded-lg bg-gray-100 px-3 py-2 text-sm font-medium hover:bg-gray-200 dark:bg-gray-800 dark:hover:bg-gray-700">
        <span data-theme-icon>${icon("moon", "w-5 h-5")}</span>
        <span class="sidebar-label">Theme</span>
      </button>
    </div>
  </aside>

  <button type="button" id="sidebar-open-desktop"
    class="fixed top-4 left-4 z-30 hidden rounded-lg border border-gray-200 bg-white p-2.5 text-gray-600 shadow-md hover:bg-gray-50 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-300 dark:hover:bg-gray-800 md:inline-flex"
    aria-label="Open sidebar">
    ${icon("panelLeft", "w-5 h-5")}
  </button>

  <header id="app-topbar" class="fixed top-0 left-0 right-0 z-30 flex h-14 items-center justify-between border-b border-gray-200 bg-white/95 px-4 backdrop-blur dark:border-gray-800 dark:bg-gray-900/95 md:hidden">
    <button type="button" id="sidebar-open" class="rounded-lg p-2 text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800" aria-label="Open menu">
      ${icon("menu", "w-6 h-6")}
    </button>
    <div class="font-bold text-lg">Apply<span class="text-blue-600 dark:text-blue-400">Pilot</span></div>
    <button type="button" data-theme-toggle class="rounded-lg p-2 text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800" aria-label="Toggle theme">
      <span data-theme-icon>${icon("moon", "w-5 h-5")}</span>
    </button>
  </header>

  <nav id="app-bottom-nav"
    class="fixed bottom-0 left-0 right-0 z-50 flex border-t border-gray-200 bg-white pb-[env(safe-area-inset-bottom)] dark:border-gray-800 dark:bg-gray-900 md:hidden">
    ${bottomLinks}
  </nav>
  `;
}

function isSidebarOpen() {
  const stored = localStorage.getItem(SIDEBAR_KEY);
  if (stored === null) return window.innerWidth >= 768;
  return stored === "true";
}

function setSidebarOpen(open) {
  localStorage.setItem(SIDEBAR_KEY, open ? "true" : "false");
  applySidebarLayout();
}

function applySidebarLayout() {
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const content = document.getElementById("app-content");
  const openDesktop = document.getElementById("sidebar-open-desktop");
  if (!sidebar || !content) return;

  const open = isSidebarOpen();
  const desktop = window.innerWidth >= 768;

  if (desktop) {
    backdrop?.classList.add("hidden");
    if (open) {
      sidebar.classList.remove("-translate-x-full");
      content.classList.remove("md:ml-0");
      content.classList.add("md:ml-56");
      openDesktop?.classList.add("hidden");
      openDesktop?.classList.remove("md:inline-flex");
    } else {
      sidebar.classList.add("-translate-x-full");
      content.classList.remove("md:ml-56");
      content.classList.add("md:ml-0");
      openDesktop?.classList.remove("hidden");
      openDesktop?.classList.add("md:inline-flex");
    }
  } else {
    openDesktop?.classList.add("hidden");
    openDesktop?.classList.remove("md:inline-flex");
    content.classList.remove("md:ml-56");
    content.classList.add("md:ml-0");
    if (open) {
      sidebar.classList.remove("-translate-x-full");
      backdrop?.classList.remove("hidden");
    } else {
      sidebar.classList.add("-translate-x-full");
      backdrop?.classList.add("hidden");
    }
  }
}

function initSidebar() {
  document.getElementById("sidebar-close")?.addEventListener("click", () => setSidebarOpen(false));
  document.getElementById("sidebar-open")?.addEventListener("click", () => setSidebarOpen(true));
  document.getElementById("sidebar-open-desktop")?.addEventListener("click", () => setSidebarOpen(true));
  document.getElementById("sidebar-backdrop")?.addEventListener("click", () => setSidebarOpen(false));
  window.addEventListener("resize", applySidebarLayout);
  applySidebarLayout();
}

function mountShell(activePage) {
  const mount = document.getElementById("app-shell");
  if (mount) mount.innerHTML = appShell(activePage);
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.addEventListener("click", toggleTheme);
  });
  updateThemeIcons();
  initSidebar();
}
