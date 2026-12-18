# 0021 — Continuous integration

## Context

The project has a growing backend test suite and a typed Next.js frontend.
Checks must run on every push and pull request so broken changes do not reach
`main`. The repository is hosted on GitHub, so GitHub Actions is the simplest
choice and needs no extra service.

## Decision

- Use GitHub Actions with one workflow at `.github/workflows/ci.yml`.
- Trigger on every `push` and `pull_request`.
- Cancel older runs on the same ref with a concurrency group.
- Use read-only repository permissions.
- Run two independent jobs:
  - **Backend** on `ubuntu-latest` with Python 3.12: install
    `requirements.txt`, run `manage.py check`,
    `manage.py makemigrations --check --dry-run` and `manage.py test`.
  - **Frontend** on `ubuntu-latest` with Bun: `bun install --frozen-lockfile`,
    `bun run typecheck` and `bun run build`.
- Tests use SQLite and fake runners. They need no PostgreSQL, Redis or Docker.
  The opt-in Docker sandbox test stays skipped unless `AEGIS_TEST_DOCKER=1`.
- Use a fast password hasher when tests run. PBKDF2 dominated test time. The
  fast hasher is active only when `sys.argv` runs tests or pytest, so normal
  development and production keep the default hasher.

## Consequences

- Every push gets fast feedback on both code bases.
- CI does not prove real Docker sandbox behavior. Run
  `scripts/verify_sandbox_backtest.py` locally or add a Docker job later.
- The workflow pins Python 3.12 even though development can use newer versions.
