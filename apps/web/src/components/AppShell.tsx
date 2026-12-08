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
      <header
        className="sticky top-0 z-40 border-b border-[var(--border-hairline)] bg-[var(--bg-canvas)]"
        style={{ paddingTop: "env(safe-area-inset-top)" }}
      >
        <div className="mx-auto max-w-4xl px-5 h-14 flex items-center justify-between">
          <Link href="/" className="inline-flex items-center gap-1.5">
            <img
              src="/brand-mark.png"
              alt="BottleOS"
              width={38}
              height={38}
              className="w-[38px] h-[38px] object-contain shrink-0"
            />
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

      {/* Mobile 4-Tab Bottom Bar */}
      <nav
        className="sm:hidden fixed bottom-0 inset-x-0 z-40 border-t border-[var(--border-hairline)] bg-[var(--bg-canvas)]"
        style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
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
