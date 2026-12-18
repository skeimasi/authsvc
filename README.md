# Auth & User Management Backend

Production-minded foundation for phone-number + OTP authentication and user management, built on
Django and PostgreSQL. Session-cookie based (no JWT), designed to become the central identity
service for several future applications.

## Overview

* **Passwordless login/registration** with a one-time code sent by SMS. Verifying a code either logs
  an existing user in or registers a new one.
* **Django session authentication**: HttpOnly cookie, rotated on login (no fixation), CSRF enforced
  on *every* unsafe request, including the anonymous OTP endpoints.
* **Custom user model from day one**: UUID primary key, E.164 phone number as identifier, separate
  `UserProfile`, `is_active` / `is_staff` / `is_superuser`, Django groups & permissions for later roles.
* **Versioned REST API** (`/api/v1/`) with OpenAPI docs, pagination, one consistent error format.
* **Pluggable SMS gateway** (`SMSBackend` interface) with a console backend for development.
* **Deployable**: Docker, Compose (dev + prod), Gunicorn, Nginx, health checks, safe migrations.

## Architecture

Modular monolith, three apps:

```
config/                     settings (base | local | production | test | build), urls, wsgi/asgi
apps/
  common/                   request IDs, logging, error format, health checks, CSRF-enforcing auth,
                            migrate_safe command
  accounts/                 User + UserProfile, phone normalisation, user/profile APIs, admin
  authentication/           OTPChallenge model, OTP service, SMS abstraction, auth endpoints
```

```
 Browser / mobile / backend client
              │ HTTPS
        ┌─────▼─────┐   TLS, HSTS, request-rate limits, X-Forwarded-*, X-Request-ID
        │   Nginx   │
        └─────┬─────┘
        ┌─────▼──────┐  views → serializers → services → models
        │ Gunicorn / │
        │   Django   │──── SMS gateway (HTTPS, via SMSBackend)
        └──┬──────┬──┘
   ┌───────▼──┐  ┌▼────────────┐
   │PostgreSQL│  │    Redis    │  shared rate-limit counters (production)
   └──────────┘  └─────────────┘
```

Key design decisions:

| Decision | Why |
|---|---|
| OTP hashed with HMAC-SHA256 (keyed with `SECRET_KEY`, bound to challenge + phone) | A database leak alone reveals no codes and allows no offline guessing of the 10⁶ space. |
| Cooldown, hourly cap and attempt limits stored **in PostgreSQL**, serialised per phone with `pg_advisory_xact_lock` | Correct across workers/restarts and under concurrent requests (covered by tests). Redis outages cannot weaken the OTP rules. |
| Redis only for per-IP DRF throttles in production | Counters must be shared between Gunicorn workers. Not used for anything that must be durable. |
| No Celery | SMS is one short HTTP call with a timeout; a queue adds failure modes without current benefit. Easy to add behind `SMSBackend` later. |
| Generic OTP errors, identical `202` for known/unknown numbers | No user enumeration. |
| Deactivate instead of delete | Keeps referential integrity for future apps; Django refuses sessions of inactive users immediately. |
| Phone number cannot be changed via the API | It is the identity; changing it needs its own verified flow (future work). |

## Stack and versions

| Component | Version |
|---|---|
| Python | 3.12 (tested on 3.12.3; Django 6.1 needs ≥ 3.12) |
| Django | 6.1.4 |
| Django REST Framework | 3.18.3 |
| drf-spectacular (+ sidecar, self-hosted Swagger UI) | 0.30.0 / 2026.10.1 |
| django-cors-headers | 4.9.0 |
| psycopg (v3, binary) | 3.3.10 |
| Gunicorn / WhiteNoise | 27.0.1 / 6.12.0 |
| redis-py, django-environ, python-json-logger, phonenumbers | 8.2.0, 0.14.0, 4.2.0, 9.0.45 |
| PostgreSQL | 16 (any currently supported version) |
| Redis (production only) | 7 |

All pinned in `requirements/base.txt` (`requirements/dev.txt` adds pytest tooling). `pip check` is clean.

## API

Base path `/api/v1/`. Interactive docs: **`/api/v1/docs/`** (Swagger UI), `/api/v1/redoc/`, raw schema
`/api/v1/schema/`. In local development they are open; in production they require a logged-in
staff user (set `API_DOCS_PUBLIC=true` to open them).

| Method & path | Auth | Purpose |
|---|---|---|
| `GET /auth/csrf/` | – | Sets the CSRF cookie, returns `csrf_token` |
| `POST /auth/otp/request/` | – | Send a code to `phone_number` (always `202`; `429` on cooldown/limits) |
| `POST /auth/otp/verify/` | – | `phone_number` + `code` → session cookie; `201` if registered, `200` if existing |
| `POST /auth/logout/` | session | Destroy the session (`204`) |
| `GET /auth/me/` | session | Current user |
| `DELETE /auth/me/` | session | Deactivate own account and log out |
| `GET/PATCH /profile/` | session | Own profile (name, email, locale, timezone) |
| `GET/POST /users/`, `GET/PATCH/DELETE /users/{id}/` | staff | User management; `DELETE` deactivates |
| `GET /health/live/`, `GET /health/ready/` | – | Liveness / readiness (DB + cache), outside `/api` |

Client contract (browser SPA / any HTTP client with a cookie jar):

1. `GET /api/v1/auth/csrf/` → keep the cookie jar, read `csrf_token`.
2. Send `X-CSRFToken: <token>` on every `POST/PATCH/DELETE` (and `Origin`/`Referer` from an allowed origin in production).
3. After `otp/verify` the CSRF token **rotates**; use the `csrf_token` in that response from then on.
4. Errors always look like `{"error": {"code", "message", "details?", "request_id"}}`; quote `request_id` to support.

Cross-site browser apps need the API and the app on the same *site* (e.g. `app.example.com` and `api.example.com`)
because cookies are `SameSite=Lax`. Set `SESSION_COOKIE_DOMAIN`/`CSRF_COOKIE_DOMAIN` accordingly.

## Prerequisites

* Python 3.12+, PostgreSQL 14+ reachable from your machine (or Docker + Docker Compose v2).
* A database role that may create databases (tests create `test_<name>`).

## Local development (without Docker)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements/dev.txt
cp .env.example .env                     # then edit DATABASE_URL
# create the role/database once, e.g.:
#   createuser --createdb authsvc --pwprompt && createdb -O authsvc authsvc
scripts/migrate.sh                       # checks the DB, applies migrations
python manage.py createsuperuser         # phone in E.164, e.g. +31612345678, plus a password for /admin/
python manage.py runserver
```

## Local development (Docker)

```bash
cp .env.example .env                     # set POSTGRES_PASSWORD (URL-safe characters)
docker compose up --build                # db + web (migrations run automatically)
docker compose exec web python manage.py createsuperuser
docker compose exec web pytest           # run the tests inside the container
```

## Trying the OTP flow locally

With `SMS_BACKEND=…ConsoleSMSBackend` (the local default, refused unless `DEBUG=True`) the code is printed to
the server console, never to the log system:

```
[DEV SMS] to=+31612345678  Your verification code is 482913. It expires in 5 minutes.
```

```bash
J=$(mktemp)
T=$(curl -s -c $J -b $J localhost:8000/api/v1/auth/csrf/ | python -c "import sys,json;print(json.load(sys.stdin)['csrf_token'])")
curl -s -c $J -b $J -H "X-CSRFToken: $T" -H 'Content-Type: application/json' \
     -d '{"phone_number":"+31612345678"}' localhost:8000/api/v1/auth/otp/request/
curl -s -c $J -b $J -H "X-CSRFToken: $T" -H 'Content-Type: application/json' \
     -d '{"phone_number":"+31612345678","code":"482913"}' localhost:8000/api/v1/auth/otp/verify/
curl -s -b $J localhost:8000/api/v1/auth/me/
```

In tests the `MemorySMSBackend` collects messages in `MemorySMSBackend.outbox`.

## Configuration

Everything comes from environment variables (`.env` locally, `.env.production` on the server). See
`.env.example` and `.env.production.example`; the important ones:

| Variable | Notes |
|---|---|
| `DATABASE_URL` | `postgres://…` only; any other scheme aborts startup |
| `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`, `REDIS_URL` | Required in production (https origins only) |
| `OTP_TTL_SECONDS`, `OTP_RESEND_COOLDOWN_SECONDS`, `OTP_MAX_VERIFY_ATTEMPTS`, `OTP_MAX_REQUESTS_PER_HOUR`, `OTP_LENGTH` | OTP policy (defaults 300 / 60 / 5 / 5 / 6) |
| `THROTTLE_OTP_REQUEST`, `THROTTLE_OTP_VERIFY` | Per-IP limits on top of the per-phone rules |
| `NUM_PROXIES` | Trusted proxies in front of Django (1 with the bundled Nginx) |
| `SMS_BACKEND`, `SMS_HTTP_URL`, `SMS_HTTP_API_KEY`, `SMS_HTTP_SENDER` | SMS gateway (credentials from the environment only) |
| `DEFAULT_PHONE_REGION` | e.g. `NL` to accept national format; empty = `+` international format required |
| `LOG_LEVEL`, `LOG_FORMAT` | `json` is the production default |

Production start-up **fails with a clear `ImproperlyConfigured` message** when a required variable is
missing, the secret key is short/placeholder, hosts contain `*`, origins are not `https://`, the database
is not PostgreSQL, or a development SMS backend is configured.

### Adding an SMS provider

Subclass `apps.authentication.sms.base.SMSBackend`, implement `send(phone_number, message)` (raise
`SMSDeliveryError` on failure, never include the message in the error), and point `SMS_BACKEND` at it. The
bundled `HTTPGatewaySMSBackend` posts JSON `{"to","message","sender"}` with a Bearer token; subclass it and
override `build_request` for providers with a different payload/auth scheme.

## Database migrations

```bash
scripts/migrate.sh              # = python manage.py migrate_safe --wait 60
scripts/migrate.sh --check      # report pending migrations, exit 1 if any
python manage.py makemigrations # development only
```

`migrate_safe` waits for PostgreSQL, refuses conflicting migration graphs, serialises concurrent runs with an
advisory lock (safe with several replicas), applies migrations and exits non-zero with a clear message on any
error. Nothing in this project ever flushes, resets or drops production data.

## Production deployment (Ubuntu 22.04/24.04, Docker Compose)

```bash
# 1. Host prerequisites
sudo apt update && sudo apt install -y ca-certificates curl git ufw certbot
curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER   # log out/in afterwards
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable

# 2. Code and configuration
git clone <your-repo-url> /opt/authsvc && cd /opt/authsvc
cp .env.production.example .env.production && chmod 600 .env.production
$EDITOR .env.production          # secrets, hostnames, SMS gateway (see comments in the file)

# 3. TLS certificate (DNS A record for SERVER_NAME must already point here; port 80 must be free)
sudo mkdir -p /var/www/certbot
sudo certbot certonly --standalone -d api.example.com
#    renewals through the running Nginx:
echo 'certbot renew --webroot -w /var/www/certbot --deploy-hook "docker compose -f /opt/authsvc/docker-compose.prod.yml --env-file /opt/authsvc/.env.production exec nginx nginx -s reload"' \
  | sudo tee /etc/cron.d/certbot-renew-authsvc >/dev/null   # add schedule/user fields as your cron flavour needs

# 4. Start (builds the image, runs migrate_safe, then web, maintenance and nginx)
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build

# 5. First admin user and smoke tests
docker compose -f docker-compose.prod.yml --env-file .env.production run --rm web python manage.py createsuperuser
curl -fsS https://api.example.com/health/ready/
```

Updating: `git pull && docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build`
(the one-shot `migrate` service runs `migrate_safe` first; `web` only starts after it succeeds).

Backups: `docker compose -f docker-compose.prod.yml --env-file .env.production exec -T db pg_dump -U authsvc authsvc | gzip > backup-$(date +%F).sql.gz`

Notes: only Nginx publishes ports (PostgreSQL and Redis stay on the internal network); containers run as a
non-root user; logs go to stdout/stderr (JSON; `ERROR+` on stderr) with Docker `json-file` rotation (10 MB × 5);
the `maintenance` service runs `clearsessions` and `purge_expired_otps` daily. The Nginx template needs
nginx ≥ 1.25.1 (`http2 on;`), satisfied by the `nginx:stable-alpine` image. Change `ADMIN_URL` to a non-default path.

## Testing and quality

```bash
pytest                                   # needs PostgreSQL; creates/destroys test_<db>
python manage.py check
python manage.py check --deploy --settings=config.settings.production   # with the production env set
python manage.py makemigrations --check --dry-run
python manage.py spectacular --validate --fail-on-warn --file /tmp/schema.yml
pip check
```

The suite covers: user creation, phone normalisation and uniqueness, DB constraints, OTP generation / hashing /
expiry / verification / invalid attempts / resend cooldown / hourly cap, concurrency (advisory lock),
login/logout, session cookie flags, session rotation and fixation, CSRF, CORS, throttling, permissions,
profile/user APIs and validation, admin, health checks, error format, request IDs and log hygiene, `migrate_safe`,
and the production-settings fail-fast rules.

## Security summary

* OTP: CSPRNG, keyed hash only, 5-minute TTL, ≤ 5 guesses per code, ≤ 5 codes/hour/number, 60 s resend cooldown,
  per-IP throttles, Nginx request limits; codes never in API responses, logs or errors in production.
* Sessions: HttpOnly, `Secure` + HSTS in production, `SameSite=Lax`, new session id on login, destroyed on logout,
  invalid as soon as the user is deactivated; session ids never appear in bodies or logs.
* CSRF on all unsafe methods (anonymous included), explicit CORS allow-list with credentials, trusted origins
  (https only in production), host header validation, `X-Forwarded-For` overwritten by Nginx.
* Logs carry a request id, mask phone numbers, never log query strings, OTPs, cookies or secrets.
* No secrets in Git (`.gitignore`), no hard-coded credentials, production refuses insecure configuration.

## Known limitations

* **SMS pumping/cost abuse** is mitigated (per-number, per-IP, Nginx limits) but not eliminated: rotating
  numbers and IPs can still trigger paid SMS. Also configure spending caps and destination-country allow-lists at
  your SMS provider; consider CAPTCHA before `otp/request` for public launches.
* Phone-number change, email verification, MFA for staff, account-deletion/GDPR export, audit trail and
  multi-tenancy are intentionally not implemented in this first version.
* `HTTPGatewaySMSBackend` is a generic adapter; a real provider usually needs a small subclass.
* If Redis is down the throttled endpoints fail closed (HTTP 500/readiness 503) rather than skipping limits.

## Troubleshooting

```bash
python manage.py migrate_safe --wait 60                 # DB reachable? what is pending?
python manage.py check --deploy --settings=config.settings.production
docker compose -f docker-compose.prod.yml --env-file .env.production ps
docker compose -f docker-compose.prod.yml --env-file .env.production logs -f web
docker compose -f docker-compose.prod.yml --env-file .env.production logs migrate
docker compose -f docker-compose.prod.yml --env-file .env.production exec nginx nginx -t
curl -i https://api.example.com/health/ready/           # 503 -> see "checks" and the web logs
```

* *"CSRF Failed: CSRF cookie not set"* — the client did not keep cookies or skipped `GET /auth/csrf/`.
* *"Origin checking failed"* — add the exact `https://` origin to `CSRF_TRUSTED_ORIGINS`.
* *HTTP 400 on every request in production* — hostname missing from `DJANGO_ALLOWED_HOSTS`.
* *Throttled behind a proxy (everyone shares one IP)* — set `NUM_PROXIES` to the real proxy count.
* *`sms_unavailable` (503)* — check the gateway URL/credentials and the `web` ERROR logs (request id in the response).
* *Container exits with `ImproperlyConfigured`* — the message names the missing/unsafe variable.
