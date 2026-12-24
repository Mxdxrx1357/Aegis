#!/usr/bin/env python3
"""Run a read-only load smoke test against a running Aegis server.

Example:
  python scripts/load_smoke.py --base-url http://127.0.0.1:8000 \
    --email demo@aegis.test --password 'Vault-9-River-2026!' \
    --requests 100 --concurrency 10

The script signs in once, then sends read requests with a fixed session cookie.
It exits with status 1 when a request fails or returns a non-success status.
"""

import argparse
import concurrent.futures
import http.cookiejar
import json
import os
import time
import urllib.error
import urllib.request


def build_opener(jar):
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def request(opener, base_url, method, path, payload=None, timeout=10.0, cookie=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(
        f"{base_url}{path}", data=data, method=method, headers=headers
    )
    started = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as response:
            response.read()
            return response.status, time.perf_counter() - started, None
    except urllib.error.HTTPError as exc:
        exc.read()
        return exc.code, time.perf_counter() - started, None
    except Exception as exc:  # noqa: BLE001 - report network failure in the summary.
        return 0, time.perf_counter() - started, str(exc)


def run_worker(base_url, cookie, paths, count, timeout):
    opener = build_opener(http.cookiejar.CookieJar())
    results = []
    for index in range(count):
        path = paths[index % len(paths)]
        status, latency, error = request(
            opener, base_url, "GET", path, timeout=timeout, cookie=cookie
        )
        results.append((status, latency, error))
    return results


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("AEGIS_SMOKE_BASE_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument(
        "--email", default=os.environ.get("AEGIS_SMOKE_EMAIL", "demo@aegis.test")
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("AEGIS_SMOKE_PASSWORD", "Vault-9-River-2026!"),
    )
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=10.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.requests <= 0:
        raise SystemExit("--requests must be greater than zero.")
    if args.concurrency <= 0:
        raise SystemExit("--concurrency must be greater than zero.")
    base_url = args.base_url.rstrip("/")
    jar = http.cookiejar.CookieJar()
    opener = build_opener(jar)
    status, _, error = request(
        opener,
        base_url,
        "POST",
        "/api/v1/auth/login/",
        {"email": args.email, "password": args.password},
        timeout=args.timeout,
    )
    if status != 200:
        print(f"Login failed: status={status} error={error}")
        return 1
    status, _, error = request(
        opener, base_url, "GET", "/api/v1/workspaces/", timeout=args.timeout
    )
    if status != 200:
        print(f"Workspace list failed: status={status} error={error}")
        return 1
    cookie = "; ".join(f"{item.name}={item.value}" for item in jar)
    paths = ["/healthz/", "/api/v1/workspaces/"]
    with opener.open(
        urllib.request.Request(
            f"{base_url}/api/v1/workspaces/",
            headers={"Accept": "application/json", "Cookie": cookie},
        ),
        timeout=args.timeout,
    ) as response:
        workspaces = json.loads(response.read().decode("utf-8"))
    if workspaces:
        workspace_id = workspaces[0]["id"]
        paths.extend(
            [
                f"/api/v1/workspaces/{workspace_id}/strategies/",
                f"/api/v1/workspaces/{workspace_id}/audit/?limit=20",
            ]
        )

    workers = min(args.concurrency, args.requests)
    base_count, remainder = divmod(args.requests, workers)
    started = time.perf_counter()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = []
        for index in range(workers):
            count = base_count + (1 if index < remainder else 0)
            futures.append(
                pool.submit(
                    run_worker,
                    base_url,
                    cookie,
                    paths,
                    count,
                    args.timeout,
                )
            )
        for future in futures:
            results.extend(future.result())
    elapsed = time.perf_counter() - started
    failures = [
        item for item in results if item[0] < 200 or item[0] >= 400 or item[2]
    ]
    latencies = sorted(item[1] for item in results)

    def percentile(fraction):
        if not latencies:
            return 0.0
        index = min(len(latencies) - 1, int(len(latencies) * fraction))
        return latencies[index]

    print(f"Requests: {len(results)}")
    print(f"Failures: {len(failures)}")
    print(f"Elapsed seconds: {elapsed:.3f}")
    print(f"Requests per second: {len(results) / elapsed:.1f}")
    print(f"Latency p50 seconds: {percentile(0.50):.4f}")
    print(f"Latency p95 seconds: {percentile(0.95):.4f}")
    print(f"Latency max seconds: {latencies[-1] if latencies else 0.0:.4f}")
    if failures:
        status, _, error = failures[0]
        print(f"First failure: status={status} error={error}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
