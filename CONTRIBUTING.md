# Contributing to Project Aegis

Thank you for your interest. Aegis is a small, focused project. Keep changes
small, tested and documented.

## Before you start

1. Open an issue or start a discussion for large changes. Describe the problem
   and the proposed behavior first.
2. Read [the architecture](documentation/architecture.md) and
   [the conventions](documentation/conventions.md).
3. Check the [decision records](documentation/decisions/). If your change
   reverses a decision, add a new ADR instead of editing an old one.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

cd backend
python manage.py migrate
python manage.py test

cd ../frontend
bun install
bun run typecheck
bun run build
```

Start a demo workspace at any time:

```bash
cd backend
python manage.py seed_demo
```

## Pull requests

- Keep one concern per pull request.
- Add or update tests for behavior and database constraints.
- Update the README when you add a command, setting or endpoint.
- Add an ADR for a design decision that is hard to undo.
- Run the same checks as CI before you push:

```bash
cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test

cd ../frontend
bun run typecheck
bun run build
```

## Style

- Python: format with Ruff, line length 100, type hints on public functions.
- Use `Decimal` for money, prices and quantities. Use UTC timestamps.
- Never run strategy code on the host. Use the sandbox or `FakeStrategyRunner`.
- No secrets in code, logs or tests.
- Commit messages use the imperative mood, for example `Add candle gap check`.

## Reporting a security issue

Do not open a public issue for a security problem. Contact the maintainers
privately first.
