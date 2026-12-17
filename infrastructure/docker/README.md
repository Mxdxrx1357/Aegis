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
`65534:65534`. The runner adds `--network none`, a read-only root filesystem,
a 16 MB `/tmp` tmpfs, memory/CPU/process limits and a wall-clock timeout.
Strategy code must define:

```python
def generate_signals(prices, parameters):
    return [0] * len(prices)  # -1 short, 0 flat, 1 long
```

If Docker is not available, run and backtest requests fail with a clear
server error. There is no host fallback.

## Later service images

- `backend.Dockerfile` — Django web and Celery worker image.
- `frontend.Dockerfile` — Next.js production image.
