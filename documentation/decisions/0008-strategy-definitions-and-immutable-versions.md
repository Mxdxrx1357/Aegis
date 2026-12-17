# ADR 0008: Strategy Definitions and Immutable Versions

## Status

Accepted (milestone 5).

## Context

Users write trading strategies inside a workspace. A backtest must always be
able to say which exact code and parameters it used. If a strategy's code
could change in place, old backtest results would no longer match the code
that produced them.

The database rules say every user-owned resource is scoped to a workspace and
that strategy versions are immutable once used in a backtest. The
architecture also says strategy code never runs in the Django process
(ADR 0007).

## Decision

1. **Two models in `apps.strategies`.**
   - `Strategy`: metadata for one trading idea. Fields: `workspace` FK
     (`CASCADE`), `name`, `description`, optional `created_by` FK
     (`SET_NULL`), timestamps. Names are unique per workspace.
   - `StrategyVersion`: one immutable snapshot. Fields: `strategy` FK
     (`CASCADE`), `version` number, `code` text, `parameters` JSON object,
     optional `created_by` FK (`SET_NULL`), `created_at`. No `updated_at`.
   - A version is workspace-scoped through its strategy. There is no second
     `workspace` column that could disagree with `strategy.workspace`.

2. **Immutability is enforced in code and in the schema.**
   - `StrategyVersion.save()` raises `ValidationError` for any row that is not
     new.
   - `StrategyVersion.objects.update()` raises `ValidationError`.
   - The database enforces unique `(strategy, version)`, `version >= 1` and
     non-empty `code`.
   - A version row can still be deleted by cascade when its strategy or
     workspace is deleted. Deleting data is not editing history.
   - Admin marks version rows as read-only.

3. **Services own creation.**
   - `create_strategy(workspace=..., name=..., description="", created_by=None)`
     strips the name and rejects empty or duplicate names in the same
     workspace.
   - `add_strategy_version(strategy=..., code=..., parameters=None,
     created_by=None)` rejects empty code and non-object parameters. It sets
     `version` to the current highest number plus one inside one transaction.
     The unique constraint is the final authority if two calls race.
   - Reading and authorization stay with later API code, which filters every
     query by the caller's workspace.

4. **Code is data.**
   - The version stores source text. No milestone 5 code imports or executes
     it. Execution happens only in the sandbox from ADR 0007.

## Consequences

- A backtest or paper trade can pin `(strategy, version)` and stay
  reproducible.
- New code means a new version row. A strategy's version list is append-only.
- Workspace deletion removes its strategies and versions; user deletion keeps
  strategies and versions with `created_by` set to null.
- The strategies API, strategy runner and sandbox are later milestone 5 work.
