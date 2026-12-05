# URL Shortener with Analytics

A read-heavy backend service built with **FastAPI, PostgreSQL, Redis and Docker**. Users register, create short links (random or custom alias, optional expiry), and see click analytics by country, device and day.

## Features

- JWT authentication (register / login), PBKDF2-hashed passwords
- Short links with random 7-char base62 codes or custom aliases, optional expiry (1-365 days)
- Redirects served from a **Redis cache** with automatic fallback to PostgreSQL if Redis is down
- **Click analytics** recorded in a background task, so tracking never slows the redirect
- **Per-user rate limiting** on link creation (Redis fixed window, `429` + `Retry-After`)
- Paginated link listing, soft delete with cache invalidation, `/health` endpoint with degraded state
- 53 tests, ~92% coverage, GitHub Actions CI on Python 3.11 and 3.12

## Quick start

```bash
docker compose up --build
```

Open http://localhost:8000/docs for the interactive API docs.

```bash
# 1. register
TOKEN=$(curl -s -X POST localhost:8000/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"password123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# 2. create a link
curl -s -X POST localhost:8000/links \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com/a/very/long/path","alias":"demo","expires_in_days":30}'

# 3. follow it, then look at the stats
curl -i localhost:8000/demo
curl -s localhost:8000/links/demo/stats -H "Authorization: Bearer $TOKEN"
```

### Run without Docker

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # point DATABASE_URL / REDIS_URL at your local services
uvicorn app.main:app --reload
```

## API

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/register` | no | Create account, returns JWT |
| POST | `/auth/login` | no | Returns JWT |
| POST | `/links` | yes | Create link (`url`, optional `alias`, `expires_in_days`) |
| GET | `/links?page=&page_size=` | yes | Your links with click counts |
| GET | `/links/{code}/stats` | yes | Total clicks, by country, by device, last 7 days |
| DELETE | `/links/{code}` | yes | Deactivate link and drop it from cache |
| GET | `/{code}` | no | 302 redirect (`404` unknown, `410` expired) |
| GET | `/health` | no | `ok`, `degraded` (cache down) or `down` (DB down) |

## Design decisions

**Redirect path.** `GET /{code}` checks Redis first. A hit needs no database query at all. On a miss it does one lookup on the unique index `links.code`, then fills the cache with a TTL capped at the link's remaining lifetime, so an expired link can never be served from cache.

**Cache failure is not an outage.** All Redis calls are wrapped; on error the app logs a warning and uses PostgreSQL. `/health` reports `degraded` instead of failing. There is a test that kills Redis mid-request and checks redirects still work.

**Rate limiter fails open.** If Redis is unreachable, link creation is allowed (and a warning is logged) rather than blocking all users. This is a deliberate availability-over-strictness trade-off for this endpoint; for something like login attempts you would fail closed.

**Analytics off the hot path.** Clicks are written in a FastAPI background task with its own DB session, after the response is sent. The cost is that a crash between response and write can lose a click; a queue (Redis Streams, Celery) would make it durable.

**302, not 301.** A 301 is cached by browsers, so repeat visits would never reach the server and would not be counted. Responses carry `Cache-Control: no-store`.

**Indexes.** `links.code` (unique, redirect lookup), `clicks (link_id, clicked_at)` (stats queries), `links.owner_id` (listing).

**Soft delete.** Deleting sets `is_active = false`, which keeps click history and stops the alias being reused to hijack an old link.

## Benchmarking the cache

```bash
docker compose up -d --build                  # cache on
python benchmarks/bench.py -n 5000 -c 20      # record the output

requests:    5000
concurrency: 20
duration:    25.22s
throughput:  198 req/s
mean:        85.10 ms
p50:         74.91 ms
p95:         164.84 ms
p99:         264.89 ms

CACHE_ENABLED=false docker compose up -d --build
python benchmarks/bench.py -n 5000 -c 20      # record again

requests:    5000
concurrency: 20
duration:    24.78s
throughput:  202 req/s
mean:        81.50 ms
p50:         78.00 ms
p95:         129.91 ms
p99:         217.39 ms

```

The script reports throughput and p50/p95/p99 latency. Run both modes on your own machine and put your measured numbers in this section; results depend heavily on hardware and on whether the database and Redis share the host. Both runs still do a background click insert, so the difference you see is the lookup path.

| Mode | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|
| Redis cache on | 198 req/s | 74.91 ms | 164.84 ms | 264.89 ms |
| Cache off (PostgreSQL only) | 202 req/s | 78.00 ms | 129.91 ms | 217.39 ms |

## Tests

```bash
pytest --cov=app
```

Tests run against in-memory SQLite and `fakeredis`, so they need no services. They cover auth, validation, aliases, expiry, caching behaviour (including serving from cache after the DB row is gone), Redis-outage fallback, rate limiting, ownership checks and analytics. CI also builds the Docker image and smoke-tests the full stack with real PostgreSQL and Redis.

## Known limitations and next steps

- **Country** comes from a CDN header (`CF-IPCountry` or `X-Country-Code`); unknown is `XX`. Real GeoIP would need a MaxMind database.
- **Schema** is created with `create_all` on startup. Production use would add Alembic migrations.
- **Rate limit** is a fixed window, so bursts at window edges can briefly exceed the limit; a sliding window or token bucket is stricter.
- **Click writes** are not durable if the process dies mid-request (see above).
- Set a real `SECRET_KEY`; the default is for local development only.

## Project layout

```
app/
  main.py          app factory, /health
  config.py        env-based settings
  database.py      engine and sessions
  models.py        User, Link, Click
  schemas.py       request/response models
  security.py      password hashing, JWT, current-user dependency
  cache.py         Redis cache with graceful degradation
  ratelimit.py     per-user limiter
  utils.py         code generation, device/country detection
  routers/         auth, links (CRUD + stats), redirect
tests/             pytest suite
benchmarks/        load-test script
```
