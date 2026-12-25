"use client";

import { useEffect, useRef, type ReactNode } from "react";

import { useIsMobile } from "@/hooks/useIsMobile";

function labelTableCells(root: HTMLElement) {
  const tables = root.querySelectorAll("table");
  tables.forEach((table) => {
    const headers = Array.from(table.querySelectorAll("thead th")).map((th) =>
      (th.textContent || "").trim(),
    );
    if (headers.length === 0) return;
    table.querySelectorAll("tbody tr").forEach((row) => {
      let column = 0;
      Array.from(row.children).forEach((cell) => {
        if (cell.tagName !== "TD") return;
        const span = (cell as HTMLTableCellElement).colSpan || 1;
        if (span === 1 && headers[column]) {
          cell.setAttribute("data-label", headers[column]);
        }
        column += span;
      });
    });
  });
}

export default function Page({ children }: { children: ReactNode }) {
  const isMobile = useIsMobile();
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const root = mainRef.current;
    if (!isMobile || !root) return;
    const run = () => labelTableCells(root);
    run();
    const observer = new MutationObserver(run);
    observer.observe(root, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [isMobile]);

  return (
    <main
      ref={mainRef}
      className="page"
      data-mobile={isMobile ? "true" : undefined}
      style={isMobile ? { padding: "16px 12px 48px" } : undefined}
    >
      {children}
    </main>
  );
}
