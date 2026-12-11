# Public Load Testing

A deliberately naive product-search API, load-tested and fixed in public.

The point isn't the final architecture — it's the measurements. Every fix in this
repo was chosen because a load test said it was the bottleneck, not because it's
a best practice. One of the "best practices" (the index) did nothing.

## The series

| Stage | Throughput | p95 | Errors | Notes |
|---|---|---|---|---|
| Baseline | 97 req/s | 4.68s | 0% | No index, no pool, no cache |
| + Trigram index | 97 req/s | 5.00s | 0% | Planner skipped it — no change |
| + Connection pool | 171 req/s | 2.70s | 0% | The real fix |
| + Redis cache | 357 req/s | 1.34s | 0% | Best-case warm-cache numbers |
| Cache outage (before fix) | 4.2 req/s | 60s | 34.1% | Pool exhaustion |
| Cache outage (after fix) | 164 req/s | 2.55s | 0% | Circuit breaker + pool sizing + fast-fail |

Raw k6 output for every run is in `loadtest-*.txt`.

### Caveats (read these)

- The load test picks from **6 distinct queries**, so the warm-cache hit rate is
  near 100%. That is a best-case number, not a representative one.
- The gradual ramp (10 → 500 VUs over 30s) means a cold cache re-warms before
  load peaks. The real cold-start test is flushing Redis mid-run.
- The cache was load-bearing, not just a speedup. Stopping Redis took the API
  from 357 req/s to 4.2 req/s until the circuit breaker was added.
- The degraded-mode run peaked at 12.87s max latency. Requests didn't fail, but
  a sustained outage still pressures the pool. Next step: read replica or a
  separate pool for cache-miss traffic.

## Stack

- Python 3.12 / FastAPI
- Postgres 16 (no index on `name` at baseline, on purpose)
- Redis 7 (cache, with circuit breaker)
- k6 for load testing
- Docker Compose

## Run it

    docker compose up -d --build
    docker compose exec app python seed.py

API at http://localhost:8000

## Load test

    k6 run loadtest.js

The test ramps 10 → 100 → 300 → 500 VUs over 6 minutes. It prints a summary
with p95 latency, error rate, and requests/sec.

`loadtest-degraded.js` is the same test with relaxed thresholds (accepts 503s,
allows 15% errors) for measuring resilience under dependency failure.

## Reproducing the series

    # Baseline (already the default state)
    k6 run loadtest.js 2>&1 | tee loadtest-baseline.txt

    # Add the trigram index
    docker compose exec db psql -U demo -d catalog -c "CREATE EXTENSION IF NOT EXISTS pg_trgm;"
    docker compose exec db psql -U demo -d catalog -c "CREATE INDEX idx_products_name_trgm ON products USING gin (name gin_trgm_ops);"
    k6 run loadtest.js 2>&1 | tee loadtest-with-index.txt

    # Add the pool (edit main.py, requirements.txt), rebuild, re-run
    docker compose up -d --build
    k6 run loadtest.js 2>&1 | tee loadtest-with-pool.txt

    # Add the cache (edit main.py, docker-compose.yml, requirements.txt), rebuild, re-run
    docker compose up -d --build
    k6 run loadtest.js 2>&1 | tee loadtest-with-cache.txt

    # The collapse: stop Redis
    docker compose stop cache
    k6 run loadtest.js 2>&1 | tee loadtest-redis-down.txt

    # The fix: circuit breaker + pool sizing + fast-fail, then re-run degraded
    docker compose start cache
    docker compose up -d --build
    docker compose stop cache
    k6 run loadtest-degraded.js 2>&1 | tee loadtest-fix-redis-down.txt

## What's deliberately missing

- No read replicas (next series)
- No multi-worker uvicorn
- No cache key sharding (single Redis instance)
- No rate limiting

Each of these is a future post.
