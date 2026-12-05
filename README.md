# URL Shortener with Analytics

A read-heavy backend service built with **FastAPI, PostgreSQL, Redis and Docker**. Users register, create short links (random or custom alias, optional expiry), and see click analytics by country, device and day.

**Live demo:** https://url-shortener-2dai.onrender.com  
**Interactive API docs:** https://url-shortener-2dai.onrender.com/docs

> Hosted on a free tier, so the first request after a period of inactivity can take up to a minute while the service wakes up.

## Features

- JWT authentication (register / login), PBKDF2-hashed passwords
- Short links with random 7-char base62 codes or custom aliases, optional expiry (1-365 days)
- Redirects served from a **Redis cache** with automatic fallback to PostgreSQL if Redis is down
- **Click analytics** recorded in a background task, so tracking never slows the redirect
- **Per-user rate limiting** on link creation (Redis fixed window, `429` + `Retry-After`)
- Paginated link listing, soft delete with cache invalidation, `/health` endpoint with degraded state
- 54 tests, ~92% coverage, GitHub Actions CI on Python 3.11 and 3.12, plus a Docker smoke test against real PostgreSQL and Redis

## Try it

The quickest way is the [interactive docs](https://url-shortener-2dai.onrender.com/docs): register, click **Authorize**, paste the token, then create a link and open it.

Or from a terminal:

```bash
BASE=https://url-shortener-2dai.onrender.com

# 1. register
TOKEN=$(curl -s -X POST $BASE/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"password123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# 2. create a link
curl -s -X POST $BASE/links \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com/a/very/long/path","alias":"demo","expires_in_days":30}'

# 3. follow it, then look at the stats
curl -i $BASE/demo
curl -s $BASE/links/demo/stats -H "Authorization: Bearer $TOKEN"
```

## Run locally

With Docker (starts the API, PostgreSQL and Redis):

```bash
docker compose up --build
```

Then open http://localhost:8000/docs.

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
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

**Cache failure is not an outage.** All Redis calls are wrapped; on error the app logs a warning and uses PostgreSQL. `/health` reports `degraded` instead of failing. A test simulates a Redis outage and checks that redirects still work.

**Rate limiter fails open.** If Redis is unreachable, link creation is allowed (and a warning is logged) rather than blocking all users. This is a deliberate availability-over-strictness trade-off for this endpoint; for something like login attempts you would fail closed.

**Analytics off the hot path.** Clicks are written in a FastAPI background task with its own DB session, after the response is sent. The cost is that a crash between response and write can lose a click; a queue (Redis Streams, Celery) would make it durable.

**Database connections are held briefly.** The redirect opens a session only for the lookup and releases it immediately. Holding a request-scoped session until the background click write finished made each redirect occupy two pool connections; with the cache disabled and 20 concurrent clients the pool ran dry and requests timed out. Fixing that (and enlarging the pool) removed the timeouts under load.

**Safe startup with multiple workers.** Every uvicorn worker runs table creation at boot. A PostgreSQL advisory lock makes them take turns; without it, parallel `CREATE TABLE` calls raced and one worker crashed.

**302, not 301.** A 301 is cached by browsers, so repeat visits would never reach the server and would not be counted. Responses carry `Cache-Control: no-store`.

**Indexes.** `links.code` (unique, redirect lookup), `clicks (link_id, clicked_at)` (stats queries), `links.owner_id` (listing).

**Soft delete.** Deleting sets `is_active = false`, which keeps click history and stops the alias being reused to hijack an old link.

## Benchmark: Redis cache on vs off

Setup: `benchmarks/bench.py`, 5,000 requests, 20 concurrent clients, everything on one Windows laptop under Docker Desktop (API with 2 workers, PostgreSQL 16, Redis 7).

| Mode | Throughput | Mean | p50 | p95 | p99 |
|---|---|---|---|---|---|
| Redis cache on | 198 req/s | 85.1 ms | 74.9 ms | 164.8 ms | 264.9 ms |
| Cache off (PostgreSQL only) | 202 req/s | 81.5 ms | 78.0 ms | 129.9 ms | 217.4 ms |

**Reading the result honestly:** there is no measurable end-to-end difference in this setup. Likely reasons:

- Each redirect also inserts and commits a click row in both modes, and that write dominates the cost of a single indexed lookup on a local database.
- Docker Desktop networking and the Python load generator running on the same machine cap throughput at around 200 req/s regardless of what the server does.

The cache is therefore best understood as a way to take read load off PostgreSQL (and to keep redirects fast if the database is slow or remote), not as a local speed-up. Reproduce with:

```bash
docker compose up -d --build
python benchmarks/bench.py -n 5000 -c 20

# PowerShell; on Linux/macOS use: CACHE_ENABLED=false docker compose up -d --build
$env:CACHE_ENABLED="false"; docker compose up -d --build
python benchmarks/bench.py -n 5000 -c 20
```

## Tests

```bash
pytest --cov=app
```

Tests run against in-memory SQLite and `fakeredis`, so they need no services. They cover auth, validation, aliases, expiry, caching behaviour (including serving from cache after the DB row is gone), Redis-outage fallback, rate limiting, ownership checks and analytics. CI also builds the Docker image and smoke-tests the full stack with real PostgreSQL and Redis, using a container health check so the test waits until the API is actually ready.

## Deployment

Deployed on Render as a Docker web service with managed PostgreSQL and Redis (Key Value). Configuration is by environment variables:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg2://...` connection string |
| `REDIS_URL` | `redis://...` connection string |
| `SECRET_KEY` | long random string used to sign JWTs |
| `BASE_URL` | public URL, used to build `short_url` in responses |
| `CACHE_ENABLED` | `true` (default) or `false` to bypass Redis caching |
| `PORT` | port the container listens on (`8000`) |

## Known limitations and next steps

- **Country** comes from a CDN header (`CF-IPCountry` or `X-Country-Code`); unknown is `XX`. Real GeoIP would need a MaxMind database.
- **Schema** is created with `create_all` on startup. Production use would add Alembic migrations.
- **Rate limit** is a fixed window, so bursts at window edges can briefly exceed the limit; a sliding window or token bucket is stricter.
- **Click writes** are not durable if the process dies mid-request (see above).
- **Auth** uses a single access token; refresh tokens and revocation are not implemented.

## Project layout

```
app/
  main.py          app factory, /health
  config.py        env-based settings
  database.py      engine, sessions, startup schema creation with advisory lock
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
