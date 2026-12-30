"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import ThemeToggle from "@/components/ThemeToggle";
import type { User } from "@/features/strategies/types";

type Props = {
  title: string;
  user: User | null;
  onSignOut: () => void;
  signingOut?: boolean;
};

const LINKS = [
  { href: "/", label: "Strategies" },
  { href: "/backtests", label: "Backtests" },
  { href: "/paper", label: "Paper trading" },
  { href: "/brokers", label: "Brokers" },
  { href: "/operations", label: "Operations" },
];

function isActive(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(href + "/");
}

function ShieldMark() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M12 3 4.5 6v5.4c0 4.6 3.1 8.2 7.5 9.6 4.4-1.4 7.5-5 7.5-9.6V6L12 3Z" />
      <path d="m9 12 2.2 2.2L15.2 10" />
    </svg>
  );
}

export default function AppHeader({ title, user, onSignOut, signingOut }: Props) {
  const pathname = usePathname();
  const initial = user
    ? (user.full_name || "").trim().charAt(0) || user.email.charAt(0)
    : "";

  return (
    <header className="appbar">
      <div className="appbar-inner">
        <Link href="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            <ShieldMark />
          </span>
          <span className="brand-name">Aegis</span>
        </Link>
        <h1 className="sr-only">Aegis — {title}</h1>
        <nav className="appbar-nav" aria-label="Main navigation">
          {LINKS.map((link) => {
            const active = isActive(pathname, link.href);
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={active ? "page" : undefined}
              >
                {link.label}
              </Link>
            );
          })}
        </nav>
        <div className="appbar-actions">
          <ThemeToggle />
          {user ? (
            <>
              <span className="avatar" aria-hidden="true">
                {initial}
              </span>
              <span className="user-email" title={user.email}>
                {user.email}
              </span>
              <button
                type="button"
                className="ghost"
                onClick={onSignOut}
                disabled={signingOut}
              >
                Sign out
              </button>
            </>
          ) : null}
        </div>
      </div>
    </header>
  );
}
