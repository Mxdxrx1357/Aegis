"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";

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
];

// Broker and operations pages live behind "More" so the main bar stays short.
const MORE_LINKS = [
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
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);
  const initial = user
    ? (user.full_name || "").trim().charAt(0) || user.email.charAt(0)
    : "";

  // Close the menu after navigating to another page.
  useEffect(() => {
    setMoreOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!moreOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      if (moreRef.current && !moreRef.current.contains(event.target as Node)) {
        setMoreOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMoreOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [moreOpen]);

  const moreActive = MORE_LINKS.some((link) => isActive(pathname, link.href));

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
          <div className="appbar-more" ref={moreRef}>
            <button
              type="button"
              className={`appbar-more-button${moreActive ? " active" : ""}`}
              aria-expanded={moreOpen}
              aria-haspopup="menu"
              onClick={() => setMoreOpen((open) => !open)}
            >
              More <span aria-hidden="true">▾</span>
            </button>
            {moreOpen ? (
              <div className="appbar-menu" role="menu" aria-label="More pages">
                {MORE_LINKS.map((link) => (
                  <Link
                    key={link.href}
                    href={link.href}
                    role="menuitem"
                    aria-current={isActive(pathname, link.href) ? "page" : undefined}
                    onClick={() => setMoreOpen(false)}
                  >
                    {link.label}
                  </Link>
                ))}
              </div>
            ) : null}
          </div>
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
