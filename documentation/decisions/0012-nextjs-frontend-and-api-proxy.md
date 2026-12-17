# ADR 0012: Next.js Frontend and API Proxy

## Status

Accepted (milestone 8).

## Context

Milestone 8 starts the dashboard. The backend API uses Django sessions and
CSRF protection (ADR 0009 and ADR 0011), so browser requests must carry the
session cookie and the `X-CSRFToken` header. A page on `localhost:3000`
calling `http://127.0.0.1:8000` directly would need CORS, cookie domain
changes and a CSRF trusted origin. The first page needs to sign in, list
strategies and versions, create a version and run a version.

## Decision

1. **Next.js App Router with TypeScript in `frontend/`.**
   - Routes live in `app/`, feature code in `features/`, shared helpers in
     `lib/`. No UI library is added yet; plain CSS keeps the first page
     small.
   - `frontend/app/page.tsx` renders `features/strategies/StrategiesPage.tsx`.

2. **Same-origin API proxy.**
   - `frontend/next.config.ts` rewrites `/api/v1/:path*` to the Django server.
     The target defaults to `http://127.0.0.1:8000` and can be changed with
     `AEGIS_API_URL`.
   - The browser calls `/api/v1/...` on the Next.js origin, so the session
     cookie and CSRF cookie are same-origin. No backend CORS change is needed.
   - Next.js drops trailing slashes in rewrite captures, so the destination
     adds one back (`/api/v1/:path*/`) and the config sets
     `skipTrailingSlashRedirect: true`. Django routes keep their slash.
   - The browser sends an `Origin` header with the Next.js origin. Django
     checks it against `CSRF_TRUSTED_ORIGINS`. With `DEBUG` true and no
     `DJANGO_CSRF_TRUSTED_ORIGINS` env value, settings trust
     `http://127.0.0.1:3000` and `http://localhost:3000`. Production must set
     `DJANGO_CSRF_TRUSTED_ORIGINS` to the real frontend origins.

3. **API client and CSRF.**
   - `lib/api.ts` wraps `fetch`, parses JSON errors and adds `X-CSRFToken`
     from the `csrftoken` cookie on requests that are not `GET`, `HEAD` or
     `OPTIONS`.
   - `features/strategies/api.ts` holds the typed calls: `/auth/me/`,
     `/auth/login/`, `/auth/logout/`, workspaces, strategies, versions, create
     version and run version.

4. **What the first page does.**
   - Checks the session with `/auth/me/` and shows a sign-in form when there
     is no user.
   - Loads the caller's workspaces and lists strategies for the selected
     workspace.
   - Lists versions of the selected strategy, newest first, with code and
     parameters.
   - Creates a new version with code and a JSON parameters object.
   - Runs the selected version with comma-separated prices and optional
     parameters, then shows the signals. Backend errors (400 input errors,
     502 sandbox failures) appear as messages above the form.
   - The page does not create workspaces or strategies. It shows a hint when
     the workspace list is empty.

5. **Tests and checks.**
   - `bun run build` type-checks and builds the app. `bun run dev` starts it on
     `127.0.0.1:3000`.
   - Frontend unit tests come later. API behaviour stays covered by backend
     tests.

## Consequences

- The frontend needs the Django server on port 8000 (or `AEGIS_API_URL`) for
  data. With no server, sign-in fails with a clear error.
- Running a version needs the strategy sandbox image (ADR 0007). Without
  Docker, the run form shows "The strategy sandbox failed."
- The project uses Bun locally because Node is not installed on the
  development machine. Next.js works the same with `npm` or `bun`.
