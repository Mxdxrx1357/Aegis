"use client";

import { useEffect, useRef, type ReactNode } from "react";

import { useIsMobile } from "@/hooks/useIsMobile";

function labelTable(table: HTMLTableElement) {
  const headerRow = table.tHead?.rows[0];
  if (!headerRow) return;
  const headers = Array.from(headerRow.cells).map((cell) =>
    (cell.textContent || "").trim(),
  );
  if (headers.length === 0) return;

  table.querySelectorAll("tbody tr").forEach((row) => {
    const tr = row as HTMLTableRowElement;
    let column = 0;
    Array.from(tr.cells).forEach((cell) => {
      const td = cell as HTMLTableCellElement;
      const span = td.colSpan || 1;
      if (span === 1) {
        const label = headers[column];
        if (label) td.setAttribute("data-label", label);
      }
      column += span;
    });
  });
}

function labelTables(root: HTMLElement) {
  root.querySelectorAll("table").forEach((table) => {
    labelTable(table as HTMLTableElement);
  });
}

export default function Page({ children }: { children: ReactNode }) {
  const isMobile = useIsMobile();
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const root = mainRef.current;
    if (!isMobile || !root) return;
    labelTables(root);
    const observer = new MutationObserver((mutations) => {
      if (mutations.some((mutation) => mutation.addedNodes.length > 0)) {
        labelTables(root);
      }
    });
    observer.observe(root, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [isMobile]);

  return (
    <>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <main
        id="main-content"
        ref={mainRef}
        className="page"
        data-mobile={isMobile ? "true" : undefined}
        style={isMobile ? { padding: "16px 12px 48px" } : undefined}
        tabIndex={-1}
      >
        {children}
      </main>
    </>
  );
}