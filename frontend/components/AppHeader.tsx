"use client";

import Link from "next/link";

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

export default function AppHeader({ title, user, onSignOut, signingOut }: Props) {
  return (
    <header className="header">
      <div>
        <h1>Aegis — {title}</h1>
        <nav className="nav" aria-label="Main navigation">
          {LINKS.map((link) => (
            <Link key={link.href} href={link.href}>
              {link.label}
            </Link>
          ))}
        </nav>
      </div>
      {user ? (
        <div className="header-user">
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
