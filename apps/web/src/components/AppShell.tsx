"use client";

import { BookMarked, Compass, Newspaper, User } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

const TABS = [
  { href: "/", label: "Discover", labelCn: "核查", icon: Compass },
  { href: "/journal", label: "Journal", labelCn: "精选", icon: Newspaper },
  { href: "/archive", label: "Archive", labelCn: "酒簿", icon: BookMarked },
  { href: "/profile", label: "Profile", labelCn: "我的", icon: User },
] as const;

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Desktop / Top Editorial Header */}
      <header className="sticky top-0 z-20 border-b border-[var(--border-hairline)] bg-[var(--bg-canvas)]/95 backdrop-blur-sm">
        <div className="mx-auto max-w-4xl px-5 h-14 flex items-center justify-between">
          <Link href="/" className="inline-flex items-center gap-2.5">
            <svg width="24" height="24" viewBox="0 0 28 28" fill="none" aria-hidden="true">
              <rect x="2" y="2" width="24" height="24" rx="5.5" stroke="#1C1917" strokeWidth="1.35" />
              <path
                d="M12.2 6.5h3.6v2.8c0 1.4 2.2 2.4 2.2 4.9v7.3h-8v-7.3c0-2.5 2.2-3.5 2.2-4.9V6.5Z"
                stroke="#1C1917"
                strokeWidth="1.35"
                strokeLinejoin="round"
              />
              <circle cx="14" cy="17.2" r="1.8" fill="#6E2634" />
            </svg>
            <span className="font-editorial text-2xl font-medium tracking-tight text-[var(--text-primary)]">
              BottleOS
            </span>
          </Link>

          <nav className="hidden sm:flex items-center gap-7" aria-label="Primary navigation">
            {TABS.map((tab) => {
              const active = tab.href === "/" ? pathname === "/" : pathname.startsWith(tab.href);
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={`text-sm transition-colors duration-150 ${
                    active
                      ? "text-[var(--accent-burgundy)] font-medium"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {tab.label}
                </Link>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 mx-auto w-full max-w-4xl px-5 py-8 pb-24 sm:pb-12">
        {children}
      </main>

      {/* Mobile 3-Tab Bottom Bar */}
      <nav
        className="sm:hidden fixed bottom-0 inset-x-0 z-20 border-t border-[var(--border-hairline)] bg-[var(--bg-canvas)]/95 backdrop-blur-sm"
        aria-label="Mobile navigation"
      >
        <div className="grid grid-cols-4 h-16">
          {TABS.map((tab) => {
            const active = tab.href === "/" ? pathname === "/" : pathname.startsWith(tab.href);
            const Icon = tab.icon;
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={`flex flex-col items-center justify-center gap-1 text-[11px] transition-colors ${
                  active ? "text-[var(--accent-burgundy)]" : "text-[var(--text-secondary)]"
                }`}
              >
                <Icon strokeWidth={1.5} className="w-5 h-5" />
                <span>{tab.labelCn}</span>
              </Link>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
