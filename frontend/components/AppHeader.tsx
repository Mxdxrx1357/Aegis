"use client";

import Link from "next/link";

import type { User } from "@/features/strategies/types";
import { useIsMobile } from "@/hooks/useIsMobile";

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

export default function AppHeader({ title, user, onSignOut, signingOut }: Props) {
  const isMobile = useIsMobile();
  return (
    <header
      className="header"
      style={
        isMobile
          ? { flexDirection: "column", alignItems: "flex-start", gap: 8 }
          : undefined
      }
    >
      <div style={isMobile ? { width: "100%" } : undefined}>
        <h1>Aegis — {title}</h1>
        <nav
          className="nav"
          aria-label="Main navigation"
          style={isMobile ? { gap: 8 } : undefined}
        >
          {LINKS.map((link) => (
            <Link key={link.href} href={link.href}>
              {link.label}
            </Link>
          ))}
        </nav>
      </div>
      {user ? (
        <div
          className="header-user"
          style={isMobile ? { flexWrap: "wrap", width: "100%" } : undefined}
        >
          <span>{user.email}</span>
          <button
            type="button"
            className="secondary"
            onClick={onSignOut}
            disabled={signingOut}
          >
            Sign out
          </button>
        </div>
      ) : null}
    </header>
  );
}
