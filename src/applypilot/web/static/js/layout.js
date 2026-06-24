/** Shared app shell — top navbar + mobile hamburger menu */

const NAV_ITEMS = [
  { id: "dashboard", href: "/", label: "Dashboard", icon: "dashboard" },
  { id: "jobs", href: "/jobs", label: "Jobs", icon: "jobs" },
  { id: "jobspy", href: "/jobspy", label: "JobSpy", icon: "radar" },
  { id: "setup", href: "/setup", label: "Setup", icon: "setup" },
];

function navLinkHtml(item, activePage, variant) {
  const active = activePage === item.id;
  if (variant === "mobile") {
    return `
    <a href="${item.href}" data-nav-mobile
       class="ap-mobile-nav-link ${active ? "active" : ""}">
      ${icon(item.icon, "w-5 h-5 shrink-0")}
      ${item.label}
    </a>`;
  }
  return `
    <a href="${item.href}" data-nav-desktop
       class="ap-topnav-link ${active ? "active" : ""}">
      ${icon(item.icon, "w-4 h-4 shrink-0")}
      ${item.label}
    </a>`;
}

function appShell(activePage) {
  const desktopLinks = NAV_ITEMS.map((item) => navLinkHtml(item, activePage, "desktop")).join("");
  const mobileLinks = NAV_ITEMS.map((item) => navLinkHtml(item, activePage, "mobile")).join("");

  return `
  <div id="mobile-menu-backdrop" class="ap-mobile-backdrop hidden" aria-hidden="true"></div>

  <header id="app-navbar" class="ap-navbar">
    <div class="ap-navbar-inner max-w-6xl mx-auto">
      <div class="ap-navbar-left">
        <button type="button" id="mobile-menu-open" class="ap-icon-btn md:hidden" aria-label="Open menu">
          ${icon("menu", "w-6 h-6")}
        </button>
        <a href="/" class="ap-navbar-brand">
          <span class="ap-brand-mark">AP</span>
          <span class="ap-brand-text hidden sm:inline">Apply<span class="ap-brand-accent">Pilot</span></span>
        </a>
        <nav class="ap-topnav hidden md:flex" aria-label="Main">
          ${desktopLinks}
        </nav>
      </div>

      <div class="ap-navbar-actions">
              <button type="button" data-theme-toggle class="ap-icon-btn" aria-label="Toggle dark mode">
          <span data-theme-icon>${icon("moon", "w-5 h-5")}</span>
        </button>
        <button type="button" id="btn-nav-email" class="ap-btn ap-btn-success ap-navbar-cta shrink-0">
          ${icon("check", "w-4 h-4 shrink-0")}
          <span class="hidden sm:inline">Email Report</span>
        </button>
        <button type="button" id="btn-nav-run" class="ap-btn ap-btn-secondary ap-navbar-cta shrink-0 hidden sm:inline-flex">
          ${icon("bolt", "w-4 h-4 shrink-0")}
          <span>Run &amp; Email</span>
        </button>
      </div>
    </div>

    <div id="mobile-menu" class="ap-mobile-menu hidden md:hidden" aria-hidden="true">
      <nav class="ap-mobile-menu-nav" aria-label="Mobile">
        ${mobileLinks}
      </nav>
    </div>
  </header>
  `;
}

function setMobileMenuOpen(open) {
  const menu = document.getElementById("mobile-menu");
  const backdrop = document.getElementById("mobile-menu-backdrop");
  const btn = document.getElementById("mobile-menu-open");
  if (!menu) return;

  menu.classList.toggle("hidden", !open);
  menu.setAttribute("aria-hidden", open ? "false" : "true");
  backdrop?.classList.toggle("hidden", !open);
  btn?.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) {
    btn.innerHTML = icon("close", "w-6 h-6");
    btn.setAttribute("aria-label", "Close menu");
  } else {
    btn.innerHTML = icon("menu", "w-6 h-6");
    btn.setAttribute("aria-label", "Open menu");
  }
}

function initMobileMenu() {
  const openBtn = document.getElementById("mobile-menu-open");
  openBtn?.addEventListener("click", () => {
    const menu = document.getElementById("mobile-menu");
    setMobileMenuOpen(menu?.classList.contains("hidden"));
  });
  document.getElementById("mobile-menu-backdrop")?.addEventListener("click", () => setMobileMenuOpen(false));
  document.querySelectorAll("[data-nav-mobile]").forEach((link) => {
    link.addEventListener("click", () => setMobileMenuOpen(false));
  });
  window.addEventListener("resize", () => {
    if (window.innerWidth >= 768) setMobileMenuOpen(false);
  });
}

function initNavbarActions() {
  document.getElementById("btn-nav-email")?.addEventListener("click", async () => {
    const btn = document.getElementById("btn-nav-email");
    if (btn?.disabled) return;
    if (!confirm("Send ranked job list to your email now?")) return;
    btn.disabled = true;
    try {
      await sendEmailReport(7);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      btn.disabled = false;
    }
  });
  document.getElementById("btn-nav-run")?.addEventListener("click", async () => {
    const btn = document.getElementById("btn-nav-run");
    if (btn?.disabled) return;
    btn.disabled = true;
    try {
      await triggerFullPipeline(7);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      btn.disabled = false;
    }
  });
}

function mountShell(activePage) {
  const mount = document.getElementById("app-shell");
  if (mount) mount.innerHTML = appShell(activePage);
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.addEventListener("click", toggleTheme);
  });
  updateThemeIcons();
  initMobileMenu();
  initNavbarActions();
}
