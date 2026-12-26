"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ChevronDown, LogOut, Menu, X } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { apiFetch } from "@/lib/api";
import { cn } from "@/lib/utils";

const GOVERNANCE_LINKS = [
  { href: "/security", label: "Security Center", desc: "Threats, PII & policy toggles" },
  { href: "/evaluations", label: "Evaluations & Benchmark", desc: "50-case suite & baseline compare" },
  { href: "/redteam", label: "Red Team Sandbox", desc: "Adversarial prompt probes" },
  { href: "/observability", label: "Observability & Traces", desc: "Latency, cost & trace viewer" },
];

const MANAGE_LINKS = [
  { href: "/agents", label: "Agent Registry", desc: "Models, limits & tool gates" },
  { href: "/settings", label: "System & Sandbox", desc: "Gemini status, cache & data" },
];

function NavDropdown({
  label,
  items,
  pathname,
}: {
  label: string;
  items: Array<{ href: string; label: string; desc: string }>;
  pathname: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const isChildActive = items.some((i) => i.href === pathname);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className={cn(
          "flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer",
          isChildActive
            ? "bg-[#1c2425]/10 text-[#1c2425]"
            : "text-[#354244] hover:bg-[#1c2425]/5 hover:text-[#1c2425]"
        )}
      >
        {label}
        <ChevronDown
          className={cn("h-3.5 w-3.5 transition-transform duration-200", open && "rotate-180")}
        />
      </button>
      {open && (
        <div className="absolute left-0 top-full z-50 mt-2 w-64 rounded-2xl border border-[#1c2425]/10 bg-[#faf7f0] p-1.5 shadow-xl animate-enter">
          {items.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setOpen(false)}
              className={cn(
                "block rounded-xl px-3 py-2.5 transition-colors",
                pathname === item.href ? "bg-[#e3ecea] text-[#1c2425]" : "hover:bg-[#f0ebe0]"
              )}
            >
              <span className="block text-xs font-medium text-[#1c2425]">{item.label}</span>
              <span className="block text-[11px] text-[#647274]">{item.desc}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [pendingCount, setPendingCount] = useState(0);
  const [runtimeMode, setRuntimeMode] = useState<string>("live_gemini");
  const userMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!loading && !user && pathname !== "/login") {
      router.replace("/login");
    }
  }, [loading, user, pathname, router]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  useEffect(() => {
    if (!user) return;
    let active = true;
    const loadMeta = async () => {
      try {
        const [ov, sys] = await Promise.all([
          apiFetch<{ pending_approvals: number }>("/api/analytics/overview"),
          apiFetch<{ runtime_mode: string }>("/api/settings"),
        ]);
        if (active) {
          setPendingCount(ov.pending_approvals || 0);
          setRuntimeMode(sys.runtime_mode || "mock_simulation");
        }
      } catch {
        // ignore transient poll errors
      }
    };
    loadMeta();
    const timer = setInterval(loadMeta, 12000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [user, pathname]);

  if (pathname === "/login") {
    return <>{children}</>;
  }

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#faf7f0] text-sm text-[#536062]">
        Initializing AgentShield...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#faf7f0] text-[#1c2425]">
      {/* Sticky Minimal Top Navigation inspired by reference */}
      <header className="sticky top-0 z-40 border-b border-[#1c2425]/8 bg-[#faf7f0]/80 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
          {/* Left nav */}
          <div className="flex items-center gap-1">
            <button
              onClick={() => setMobileOpen(!mobileOpen)}
              className="rounded-lg p-1.5 text-[#354244] hover:bg-[#1c2425]/5 md:hidden"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            <nav className="hidden items-center gap-1 md:flex">
              <Link
                href="/"
                className={cn(
                  "rounded-full px-3 py-1.5 text-xs font-medium transition-colors",
                  pathname === "/"
                    ? "bg-[#1c2425]/10 text-[#1c2425]"
                    : "text-[#354244] hover:bg-[#1c2425]/5"
                )}
              >
                Overview
              </Link>
              <Link
                href="/playground"
                className={cn(
                  "rounded-full px-3 py-1.5 text-xs font-medium transition-colors",
                  pathname === "/playground"
                    ? "bg-[#1c2425]/10 text-[#1c2425]"
                    : "text-[#354244] hover:bg-[#1c2425]/5"
                )}
              >
                Playground
              </Link>
              <NavDropdown label="Governance" items={GOVERNANCE_LINKS} pathname={pathname} />
              <NavDropdown label="Manage" items={MANAGE_LINKS} pathname={pathname} />
            </nav>
          </div>

          {/* Centered Brand Wordmark */}
          <Link
            href="/"
            className="font-editorial text-2xl font-normal tracking-tight text-[#1c2425]"
          >
            AgentShield
          </Link>

          {/* Right status & user menu */}
          <div className="flex items-center gap-2">
            <Link
              href="/approvals"
              className={cn(
                "hidden sm:inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-colors",
                pathname === "/approvals"
                  ? "bg-[#1c2425]/10 text-[#1c2425]"
                  : "text-[#354244] hover:bg-[#1c2425]/5"
              )}
            >
              Approvals
              {pendingCount > 0 && (
                <span className="rounded-full bg-amber-500/20 px-1.5 py-0.5 font-mono text-[10px] text-amber-900">
                  {pendingCount}
                </span>
              )}
            </Link>

            <span
              className={cn(
                "hidden sm:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[10px] uppercase",
                runtimeMode === "live_gemini"
                  ? "border-[#73989e]/40 bg-[#d9e4e2]/70 text-[#23454a]"
                  : "border-amber-600/30 bg-amber-500/10 text-amber-900"
              )}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  runtimeMode === "live_gemini" ? "bg-emerald-600" : "bg-amber-600"
                )}
              />
              {runtimeMode === "live_gemini" ? "Live Gemini" : "Mock Mode"}
            </span>

            <div ref={userMenuRef} className="relative">
              <button
                type="button"
                onClick={() => setUserMenuOpen(!userMenuOpen)}
                className="flex items-center gap-1.5 rounded-full border border-[#1c2425]/12 bg-white/80 px-3 py-1.5 text-xs font-medium text-[#1c2425] hover:bg-white cursor-pointer"
              >
                <span className="capitalize">{user.role}</span>
                <ChevronDown className="h-3.5 w-3.5 text-[#647274]" />
              </button>
              {userMenuOpen && (
                <div className="absolute right-0 top-full z-50 mt-2 w-56 rounded-2xl border border-[#1c2425]/10 bg-[#faf7f0] p-2 shadow-xl animate-enter">
                  <div className="border-b border-[#1c2425]/8 px-3 py-2">
                    <p className="text-xs font-medium text-[#1c2425] truncate">{user.full_name}</p>
                    <p className="text-[11px] text-[#647274] truncate">{user.email}</p>
                  </div>
                  <button
                    onClick={() => {
                      logout();
                      router.push("/login");
                    }}
                    className="mt-1 flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs font-medium text-rose-700 hover:bg-rose-50 cursor-pointer"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Mobile menu */}
        {mobileOpen && (
          <div className="border-t border-[#1c2425]/8 bg-[#faf7f0] px-4 py-3 md:hidden">
            <div className="grid grid-cols-2 gap-1.5 text-xs">
              {[
                { href: "/", label: "Overview" },
                { href: "/playground", label: "Playground" },
                { href: "/approvals", label: `Approvals (${pendingCount})` },
                ...GOVERNANCE_LINKS,
                ...MANAGE_LINKS,
              ].map((l) => (
                <Link
                  key={l.href}
                  href={l.href}
                  onClick={() => setMobileOpen(false)}
                  className={cn(
                    "rounded-xl px-3 py-2 font-medium",
                    pathname === l.href ? "bg-[#d9e4e2] text-[#1c2425]" : "text-[#455254] hover:bg-[#f0ebe0]"
                  )}
                >
                  {l.label}
                </Link>
              ))}
            </div>
          </div>
        )}
      </header>

      <main className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-8">
        <div key={pathname} className="animate-enter">
          {children}
        </div>
      </main>
    </div>
  );
}
