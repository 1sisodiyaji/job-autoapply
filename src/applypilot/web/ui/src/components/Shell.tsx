import { NavLink, Outlet } from "react-router-dom";
import type { ReactNode } from "react";
import { RoleSwitcher } from "./RoleSwitcher";

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}

export function CardSkeleton({ tall = false }: { tall?: boolean }) {
  return (
    <div className="rounded-4xl bg-white/70 p-6 shadow-soft">
      <Skeleton className="mb-4 h-4 w-32" />
      <Skeleton className={`w-full ${tall ? "h-48" : "h-24"}`} />
    </div>
  );
}

export function DashboardSkeleton() {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <Skeleton className="h-10 w-64" />
        <div className="flex gap-3">
          <Skeleton className="h-10 w-24 rounded-full" />
          <Skeleton className="h-10 w-24 rounded-full" />
        </div>
      </div>
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-3">
          <CardSkeleton tall />
          <CardSkeleton />
        </div>
        <div className="space-y-6 lg:col-span-6">
          <CardSkeleton tall />
          <CardSkeleton tall />
        </div>
        <div className="space-y-6 lg:col-span-3">
          <Skeleton className="mx-auto h-40 w-40 rounded-full" />
          <CardSkeleton />
          <CardSkeleton tall />
        </div>
      </div>
    </div>
  );
}

const NAV = [
  { label: "Dashboard", to: "/" },
  { label: "Jobs", to: "/jobs" },
  { label: "Setup", to: "/setup" },
  { label: "JobSpy", to: "/jobspy" },
];

export function Shell({ children }: { children?: ReactNode }) {
  return (
    <div className="min-h-screen p-2 sm:p-4 md:p-6">
      <div className="mx-auto max-w-[1400px] rounded-5xl bg-white/40 p-3 shadow-card backdrop-blur-sm sm:p-4 md:p-6">
        <header className="mb-6 flex flex-col gap-4 md:mb-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <NavLink
              to="/"
              className="rounded-full bg-white px-4 py-2 text-base font-bold tracking-tight text-crextio-dark shadow-soft sm:px-5 sm:py-2.5 sm:text-lg"
            >
              ApplyPilot
            </NavLink>
            <RoleSwitcher compact />
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
            <nav className="flex max-w-full items-center gap-1 overflow-x-auto rounded-full bg-white/80 p-1.5 shadow-soft [-ms-overflow-style:none] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
              {NAV.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    `shrink-0 rounded-full px-3 py-2 text-xs font-medium transition sm:px-4 sm:text-sm ${
                      isActive
                        ? "bg-crextio-dark text-white"
                        : "text-crextio-muted hover:text-crextio-dark"
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
            <NavLink
              to="/setup"
              className="shrink-0 rounded-full bg-white px-4 py-2 text-center text-sm font-medium text-crextio-dark shadow-soft"
            >
              Settings
            </NavLink>
          </div>
        </header>
        {children ?? <Outlet />}
      </div>
    </div>
  );
}
