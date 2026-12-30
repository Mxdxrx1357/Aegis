import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import "./globals.css";

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f4f2ed" },
    { media: "(prefers-color-scheme: dark)", color: "#0c0f12" },
  ],
};

export const metadata: Metadata = {
  title: "Aegis",
  description: "Strategies, backtests and paper trading dashboard.",
};

// Runs before first paint so the saved theme never flashes the wrong palette.
const THEME_INIT = [
  "(function(){",
  "var t='light';",
  "try{",
  "var s=window.localStorage.getItem('aegis-theme');",
  "if(s==='dark'||s==='light'){t=s;}",
  "else if(window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches){t='dark';}",
  "}catch(e){}",
  "document.documentElement.dataset.theme=t;",
  "})();",
].join("");

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
