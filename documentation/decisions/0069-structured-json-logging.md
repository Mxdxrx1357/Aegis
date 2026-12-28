# 0069 - Optional structured JSON application logs

## Status

Accepted (M7 - Phase 10 analytics and observability).

## Context

Phase 10 asks for application logs and centralized structured logging. Every
Aegis service already writes one line per record to standard output with a
timestamp, level, logger name, request id and message, and request ids are
echoed as `X-Request-ID`. That format is readable in a terminal but a log
collector has to parse an ad-hoc pattern to extract the level, request id or
exception from it.

Changing the default format would break operators and tests that read the
existing lines, and the project has no mandatory log shipping dependency.

## Decision

1. **`AEGIS_LOG_FORMAT` selects the line format.** It accepts `plain` and
   `json`. `plain` is the default and keeps the existing readable line.
   Unknown or empty values fall back to `plain` instead of failing startup.
   `config.logging_utils.log_format_from_env()` reads the variable and the
   `console` handler in `LOGGING` uses it as its formatter.
2. **The JSON formatter emits one object per line.** `JsonFormatter` writes
   `timestamp` (UTC ISO 8601), `level`, `logger`, `message` and
   `request_id` (empty outside a request). When the record carries exception
   info an `exception` field holds the formatted traceback, and
   `stack_info` is included when present. Multiline messages and tracebacks
   are JSON-escaped, so a record is always exactly one line. The formatter
   only serializes what the logger already put in the record; no request
   bodies, headers, passwords or settings are added.
3. **The request id filter is unchanged.** `RequestIdLogFilter` still
   injects the current request id into every record for both formatters.
4. **Templates document the switch.** `AEGIS_LOG_FORMAT=plain` is added to
   `.env.example` and `.env.production.example`, and the deployment guide
   explains where to set `json` when a collector expects one JSON object per
   line.

## Consequences

- A deployment can opt into JSON logs with one environment variable, without
  installing a logging library, and switch back without code changes.
- Fields are deliberately fixed rather than copying arbitrary `extra`
  attributes, so the log schema is stable and cannot leak a secret that a
  caller passed through `extra`.
- Centralized shipping (Loki, Elasticsearch, CloudWatch and similar) is still
  a deployment choice; the repository only guarantees the line format.
- Tests cover format selection, field set, single-line escaping, exception
  and stack info rendering, and the request id filter wiring.
