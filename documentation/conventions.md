# Project Aegis — Development Conventions

## Code layout

- Django apps live in `backend/apps/<name>/`. Always import them as
  `apps.<name>`; the `apps` package is on the path from `backend/`.
- Each app has `models.py`, `services.py` (business logic), `selectors.py`
  (read queries) when needed, `serializers.py`, `views.py`, `urls.py` and
  `tests/`. Keep views thin. Put business rules in services and test them
  directly.
- The quantitative engine lives in `apps/analytics/` as plain Python. It must
  not import Django models.

## Python style

- Python 3.12+, Django 5.2+ (currently tested on Django 6.1), DRF 3.15+.
- Format with Ruff (formatter + linter). Line length 100.
- Type hints on public functions and service boundaries.
- Use `Decimal` for stored prices, money and quantities. Convert to NumPy
  `float64` only inside calculations, and say so in the docstring.
- No mutable default arguments, no bare `except`, no silent error handling.
- Timezone-aware `datetime` only. Use `django.utils.timezone.now()`.
  Never `datetime.now()` or `datetime.utcnow()`.

## Models and migrations

- Explicit `related_name` and explicit constraint names.
- Constraints in the database, validation in `clean()` for user-facing errors.
  Do not rely on `clean()` alone for integrity.
- Add a migration with every model change. Run `makemigrations --check` in CI.
- Write tests for each constraint: valid rows insert, invalid rows raise
  `IntegrityError`.

## API conventions (from milestone 3)

- REST under `/api/<version>/`, for example `/api/v1/instruments/`.
- `snake_case` JSON fields. UUIDs serialised as strings.
- Datetimes in ISO 8601 with `Z`/`+00:00`.
- Every endpoint requires authentication unless it explicitly opts out.
- Every user-owned object is filtered by the caller's workspace. Never trust
  a workspace id sent by the client.
- Errors follow DRF's default structure; add a stable `code` field when the
  client must branch on a specific error.
- Rate limits on authentication endpoints and on expensive endpoints (backtest
  submission, candle export).

## Security

- Secrets come from environment variables: `DJANGO_SECRET_KEY`,
  `POSTGRES_PASSWORD`, and later broker/API credentials encrypted at rest.
- No secrets in commits, logs or error responses.
- Untrusted strategy code runs only in the sandbox worker, never in Django,
  Celery's main process or tests that touch the database.

## Testing

- pytest with pytest-django for new tests (config in `backend/pytest.ini`).
  `python manage.py test` also runs the suite.
- Test behaviour and constraints, not implementation details.
- Each backtest or paper-trading rule needs a test with a small hand-checked
  data set and a known expected result.
- Name tests by behaviour: `test_candle_rejects_high_below_close`.

## Git

- Small commits, one concern each. Message in the imperative mood, for
  example `Add candle OHLCV check constraints`.
- Never commit `.env`, database files or credentials.

## Documentation

- Architecture decisions go in `documentation/decisions/NNNN-title.md` with
  context, decision, consequences. Change a decision with a new ADR.
- Update `README.md` and the milestone table when a milestone completes.
