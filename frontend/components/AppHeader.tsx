"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import type { User } from "@/features/strategies/types";
import { useIsMobile } from "@/hooks/useIsMobile";
import { listWorkspaces } from "@/features/strategies/api";
import { getAlertInbox } from "@/features/operations/api";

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
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    if (!user) {
      setUnread(0);
      return;
    }
    let active = true;
    async function load() {
      try {
        const workspaces = await listWorkspaces();
        const workspaceId = workspaces[0]?.id;
        if (!workspaceId) return;
        const inbox = await getAlertInbox(workspaceId);
        if (active) setUnread(inbox.unread_count);
      } catch {
        // Ignore badge load failures.
      }
    }
    load();
    const timer = window.setInterval(load, 60000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [user]);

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
              {link.href === "/operations" && unread > 0 ? (
                <span
                  style={{
                    marginLeft: 6,
                    background: "#a4262c",
                    color: "#fff",
                    borderRadius: 999,
                    padding: "0 6px",
                    fontSize: 12,
                  }}
                >
                  {unread}
                </span>
              ) : null}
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
