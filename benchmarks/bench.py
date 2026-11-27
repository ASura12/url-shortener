"""Load-test the redirect endpoint and report throughput and latency percentiles.

Usage (server must already be running):
    python benchmarks/bench.py --email you@example.com --password secret123 -n 5000 -c 20

The script registers (or logs in) a user, creates one short link, then hammers
GET /{code} without following the redirect.

To compare cache vs no cache, run the API twice and record both results:
    CACHE_ENABLED=true  docker compose up -d --build    # run the benchmark
    CACHE_ENABLED=false docker compose up -d --build    # run it again

Note: every redirect also records a click in the background, so the DB-write
cost is present in both runs; the difference you measure is the lookup path.
"""
import argparse
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import httpx


def get_token(client: httpx.Client, email: str, password: str) -> str:
    resp = client.post("/auth/register", json={"email": email, "password": password})
    if resp.status_code == 409:
        resp = client.post("/auth/login", json={"email": email, "password": password})
    resp.raise_for_status()
    return resp.json()["access_token"]


def percentile(sorted_values: list[float], pct: float) -> float:
    index = min(len(sorted_values) - 1, int(len(sorted_values) * pct / 100))
    return sorted_values[index]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--email", default="bench@example.com")
    parser.add_argument("--password", default="benchmark-pass-123")
    parser.add_argument("-n", "--requests", type=int, default=5000)
    parser.add_argument("-c", "--concurrency", type=int, default=20)
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url, timeout=10) as setup:
        token = get_token(setup, args.email, args.password)
        resp = setup.post(
            "/links",
            json={"url": "https://example.com/benchmark-target"},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        code = resp.json()["code"]

    # Warm-up so connection setup and (if enabled) the first cache fill aren't measured.
    with httpx.Client(base_url=args.base_url) as warm:
        for _ in range(50):
            warm.get(f"/{code}", follow_redirects=False)

    def worker(count: int) -> list[float]:
        latencies = []
        with httpx.Client(base_url=args.base_url, timeout=10) as client:
            for _ in range(count):
                start = time.perf_counter()
                resp = client.get(f"/{code}", follow_redirects=False)
                latencies.append((time.perf_counter() - start) * 1000)
                if resp.status_code != 302:
                    raise RuntimeError(f"unexpected status {resp.status_code}")
        return latencies

    per_worker = args.requests // args.concurrency
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(worker, [per_worker] * args.concurrency))
    elapsed = time.perf_counter() - started

    latencies = sorted(x for chunk in results for x in chunk)
    total = len(latencies)
    print(f"requests:    {total}")
    print(f"concurrency: {args.concurrency}")
    print(f"duration:    {elapsed:.2f}s")
    print(f"throughput:  {total / elapsed:.0f} req/s")
    print(f"mean:        {statistics.mean(latencies):.2f} ms")
    print(f"p50:         {percentile(latencies, 50):.2f} ms")
    print(f"p95:         {percentile(latencies, 95):.2f} ms")
    print(f"p99:         {percentile(latencies, 99):.2f} ms")


if __name__ == "__main__":
    main()
