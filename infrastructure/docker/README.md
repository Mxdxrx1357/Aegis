# Docker assets

Local development services (PostgreSQL, Redis) are defined in
`../../docker-compose.yml`.

## Strategy sandbox image

`infrastructure/docker/sandbox/` contains the image for strategy runs
(ADR 0007, ADR 0010). Build it from the repository root:

```powershell
docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox
```

The image runs `harness.py` with only the Python standard library, as user
`65534:65534`. The base image is pinned by SHA-256 digest. The runner adds
`--network none`, a read-only root filesystem, a 16 MB `/tmp` tmpfs,
`--cap-drop ALL`, `--security-opt no-new-privileges`, the seccomp profile in
`sandbox/seccomp.json`, memory/CPU/process limits and a wall-clock timeout.
Sandbox runs are capped per workspace by `SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE`
(default 2). Strategy code must define:

```python
def generate_signals(prices, parameters):
    return [0] * len(prices)  # -1 short, 0 flat, 1 long
```

If Docker is not available, run and backtest requests fail with a clear
server error. There is no host fallback.

To build the image and run one real backtest end to end with one command, run
from the repository root with the backend virtualenv active:

```powershell
python scripts/verify_sandbox_backtest.py
```

The script builds the image, creates a small "Sandbox verification" workspace
with hourly candles and a simple strategy, submits one backtest through the
Docker sandbox and prints the result. It exits with code 1 on any failure.

The opt-in backend test `tests.test_sandbox_docker` builds the image and runs
one backtest through the Docker sandbox. It is skipped unless
`AEGIS_TEST_DOCKER=1` is set.

## Later service images

- `backend.Dockerfile` — Django web and Celery worker image.
- `frontend.Dockerfile` — Next.js production image.
