"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";

export type ExtraOptionSection = {
  id: string;
  title: string;
  summary: string;
  keywords: string;
};

type ExtraOptionsProps = {
  open: boolean;
  onClose: () => void;
  sections: ExtraOptionSection[];
  renderSection: (sectionId: string) => ReactNode;
  subtitle?: string;
  placeholder?: string;
  emptyHint?: string;
  /** Section to show as soon as the drawer opens (for "New …" shortcut buttons). */
  initialSection?: string | null;
};

/**
 * Right-hand "Extra options" drawer shared by every workspace page.
 *
 * The page itself only shows the essentials; everything technical lives here
 * behind a search box. Matching is case-insensitive and every word typed has
 * to appear in the section's title, summary or keywords.
 */
export default function ExtraOptions({
  open,
  onClose,
  sections,
  renderSection,
  subtitle = "Advanced settings. Search to jump straight to one.",
  placeholder = "Search extra options…",
  emptyHint = "Try another word or browse the list.",
  initialSection = null,
}: ExtraOptionsProps) {
  const [query, setQuery] = useState("");
  const [section, setSection] = useState<string | null>(null);
  // Keep the latest callbacks in refs so parent re-renders (live data, typing
  // in a form inside the drawer) never reset the drawer state.
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const initialSectionRef = useRef(initialSection);
  initialSectionRef.current = initialSection;

  useEffect(() => {
    if (!open) {
      setQuery("");
      setSection(null);
      return;
    }
    setQuery("");
    setSection(initialSectionRef.current ?? null);
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setQuery("");
        setSection(null);
        onCloseRef.current();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  const matches = useMemo(() => {
    const tokens = query.toLowerCase().split(/\s+/).filter(Boolean);
    if (tokens.length === 0) return [];
    return sections.filter((item) => {
      const lower =
        (item.title + " " + item.summary + " " + item.keywords).toLowerCase();
      return tokens.every((token) => lower.includes(token));
    });
  }, [query, sections]);

  if (!open) return null;

  function close() {
    setQuery("");
    setSection(null);
    onCloseRef.current();
  }

  return (
    <div
      className="extra-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <aside
        className="extra-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="extra-title"
      >
        <div className="extra-head">
          <div>
            <h2 id="extra-title">Extra options</h2>
            <p className="muted">{subtitle}</p>
          </div>
          <button
            type="button"
            className="ghost"
            onClick={close}
            aria-label="Close extra options"
          >
            Close
          </button>
        </div>
        <div className="extra-search">
          <input
            id="extra-search"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={placeholder}
            aria-label="Search extra options"
            autoComplete="off"
            autoFocus
          />
        </div>
        <div className="extra-content">
          {query.trim() === "" && !section ? (
            <div className="extra-list">
              {sections.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="extra-item"
                  onClick={() => setSection(item.id)}
                >
                  <span className="extra-item-text">
                    <strong>{item.title}</strong>
                    <span className="muted">{item.summary}</span>
                  </span>
                  <span className="extra-item-arrow" aria-hidden="true">
                    ›
                  </span>
                </button>
              ))}
            </div>
          ) : query.trim() === "" && section ? (
            <>
              <button
                type="button"
                className="ghost extra-back"
                onClick={() => setSection(null)}
              >
                ← All extra options
              </button>
              {renderSection(section)}
            </>
          ) : matches.length === 0 ? (
            <p className="muted">
              No extra option matches “{query.trim()}”. {emptyHint}
            </p>
          ) : matches.length === 1 ? (
            renderSection(matches[0].id)
          ) : (
            matches.map((item) => (
              <div key={item.id} className="extra-result">
                <h3 className="extra-result-title">{item.title}</h3>
                {renderSection(item.id)}
              </div>
            ))
          )}
        </div>
      </aside>
    </div>
  );
}