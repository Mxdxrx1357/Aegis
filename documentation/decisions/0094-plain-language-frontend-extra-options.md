# 0094 - Plain-language frontend with a shared Extra options drawer

## Status

Accepted (frontend simplification follow-up to ADR 0093).

## Context

After `/paper` moved to a terminal layout, the other signed-in pages still
showed every panel at once: `/` stacked strategy lists, version editors and
run output; `/backtests` showed setup, runs, results, costs, sweeps,
experiments, comparison, corporate actions and verification on one screen;
`/brokers` and `/operations` had the same problem with more sections. New
users could not tell what to do first, and the pages used technical labels
where plain wording would do. The backend already exposed every capability the
pages needed, so this was a presentation problem.

## Decision

- **Essentials first on every page.** Each page opens with the task most people
  come to do, using numbered steps and plain-language labels:
  - `/` - "1. Pick a strategy", "2. Choose a version", "3. Try Version N" with
    sample prices and Buy/Sell/Hold signals.
  - `/backtests` - "1. Set up a backtest" then "2. Backtest runs", and the
    selected run's metrics, equity curve and trades.
  - `/brokers` - the active account with its order ticket and orders, or a
    one-step "Connect a broker" card when none is connected.
  - `/operations` - open alerts and system status.
  - `/paper` keeps the ADR 0093 layout.
- **One shared searchable drawer.**
  `frontend/components/ExtraOptions.tsx` renders a dialog titled "Extra
  options" with a search box, a list of sections (title and one-line summary)
  and a back button to the list. It exposes `open`, `onClose`, `sections`,
  `renderSection(id)`, optional `subtitle`, `placeholder`, `emptyHint` and
  `initialSection`. Search matches title, summary and keywords; one match opens
  the section directly, several matches are listed as results. Each page passes
  its own section list and render function; content is only mounted while the
  drawer is open. The same component backs the `/paper` drawer.
- **Every capability stays reachable.** Sections that used to be on the page
  are rendered inside the drawer unchanged in behaviour. `+ New strategy` and
  `+ New version` on `/` open the drawer directly on the matching form, and
  creating a strategy or version keeps the drawer open and selects the new
  item so the main page updates when it closes.
- **Simpler auth screens.** The single sign-on form on the sign-in card is
  collapsed behind "Sign in with single sign-on (for teams)", and the manual
  TOTP setup link is collapsed under "Manual setup link (advanced)" with the
  setup key kept visible. Existing form fields, labels and test ids are kept.
- **Local dev proxy timeout.** `frontend/next.config.ts` raises
  `experimental.proxyTimeout` to 180 seconds. Next's dev proxy defaults to 30
  seconds, so a slow inline walk-forward study (Celery eager mode) was reported
  as a 500 "socket hang up" even though the backend finished the work; this is
  a development-server setting only and does not affect production.
- **Paper account stream freshness fix.** Checking the drawer's account pause
  button showed that the paper account server-sent event stream built every
  snapshot from the account object loaded when the connection opened, so a
  pause or resume made while the page was open was pushed back to the browser
  as the previous state. `paper_account_stream_events` now reloads the account
  for each snapshot, covered by `backend/tests/test_paper_stream.py`. No API
  shape, model, setting or environment key changed, and paper-only defaults
  (`AEGIS_ALLOW_LIVE_TRADING=false`) are untouched.

## Consequences

- The browser flow tests (`frontend/e2e/flows.spec.ts`) and the mobile audit
  (`frontend/e2e/mobile.spec.ts`) reach moved sections through the drawer and
  were updated accordingly.
- Drawer sections are unmounted when the drawer closes or another section is
  chosen, which resets their local messages and results; this matches the
  paper page behaviour.
- Adding a new advanced panel means adding a section entry to that page's
  section list and its render function; the drawer itself does not change.