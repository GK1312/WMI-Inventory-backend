# Running the project

Step-by-step instructions to run the backend in every environment. For what
the project *is*, see `README.md`; for the architecture, see `../CLAUDE.md`.

Only the starting scaffold exists so far (config, security, secrets,
DB/Redis/Vault wiring, logging/metrics/tracing, health checks) - no business
routes beyond `/health/*` yet, so "running it" today means confirming the
skeleton boots and can reach its dependencies, not exercising real features.

---

## 0. Prerequisites (all environments)

- **Python 3.14** and **Poetry 2.x**. Verify:
  ```bash
  python --version
  poetry --version
  ```
  If `poetry` fails with `WinError 3` on Windows: your `python`/`poetry`
  resolves to a broken Windows launcher stub before the real interpreter.
  Fix once, per project:
  ```powershell
  poetry env use "C:\Users\<you>\AppData\Local\Python\pythoncore-3.14-64\python.exe"
  ```
- **PostgreSQL, Memurai (Redis-compatible), and HashiCorp Vault installed
  natively** - see [`third_party_services_setup.md`](third_party_services_setup.md)
  for the step-by-step install/config for each. (Docker-based versions of
  these three still exist under `docker/` if you ever want them instead.)
- From `backend/`, install dependencies once:
  ```bash
  poetry install
  ```
  `poetry.lock` is committed - this reproduces the exact verified dependency
  set rather than re-resolving. Run `poetry lock` yourself only if you
  deliberately change a version in `pyproject.toml`.

---

## 1. Development (single machine)

The default, fastest path - PostgreSQL/Memurai/Vault run natively on this
laptop (`third_party_services_setup.md`, Option A), the api runs via
Poetry.

Make sure the three services are up (Postgres and Memurai are Windows
services that start automatically on boot; Vault dev mode needs starting
manually each session - see `third_party_services_setup.md` if any of
these aren't running yet), then:

```bash
cp .env.development.example .env.development
# fill in the passwords/token you chose during service setup
poetry run uvicorn app.main:app --reload
```

Verify:
- API: http://localhost:8000
- Docs: http://localhost:8000/api/v1/docs
- Liveness: http://localhost:8000/api/v1/health/live
- Readiness: http://localhost:8000/api/v1/health/ready (should report all
  dependencies reachable)
- Metrics: http://localhost:8000/metrics

(A Docker-based all-in-one alternative still exists -
`docker compose -f docker/docker-compose.yml up --build` - if you ever
want it instead of the native services.)

---

## 2. UAT (interim two-laptop stand-in)

There's no real UAT infrastructure yet, so this repo's `.env.uat.example`
targets a second laptop (`192.168.1.102` in our setup) running
Postgres/Memurai/Vault natively as a stand-in shared environment. Vault
still runs in dev mode here - this is *not* equivalent to a hardened UAT,
just a shared always-on dependency set.

**Setting up and verifying the services themselves (on the services
laptop, and confirming reachability from this one) is covered in**
**[`third_party_services_setup.md`](third_party_services_setup.md), Option B**
**- do that first.** Once `Test-NetConnection 192.168.1.102 -Port 5432`
(and 6379, 8200) succeed from this laptop, come back here to run the app:

```bash
cp .env.uat.example .env.uat
```

Fill in `.env.uat` as shown in `third_party_services_setup.md`'s "Wire the
app to point at it" section, then:

```powershell
$env:ENVIRONMENT = "uat"
poetry run uvicorn app.main:app --reload
```

Verify: http://localhost:8000/api/v1/health/ready reports all four
dependencies reachable.

---

## 3. Production

Not automated yet - there's no CI/CD pipeline, Kubernetes manifests, or real
Vault/HA Postgres/Redis Sentinel in this repo (those are described in
`../deployement.txt`, `../postgress.txt`, `../redis.txt` but not yet built;
they're future tasks). What *is* ready today is the application and image
itself. To run it against real production-grade infrastructure once that
infrastructure exists:

1. Provision real, HA Postgres (primary + replica), Redis (Sentinel), and a
   properly initialized/unsealed Vault with AppRole auth - never dev mode.
2. Fill in `.env.production` (copy from `.env.production.example`) with real
   values - in a real rollout these come from your deploy pipeline / K8s
   Secrets, never a committed file. Notably: `JWT_ALGORITHM=RS256` needs an
   actual RSA keypair - `JWT_PRIVATE_KEY` (signs tokens) and `JWT_PUBLIC_KEY`
   (verifies them) as PEM strings, not the single `JWT_SECRET` that HS256
   uses in dev/UAT; `VAULT_ROLE_ID`/`VAULT_SECRET_ID` (not a static token);
   real `CORS_ALLOW_ORIGINS`.
3. Build the image:
   ```bash
   docker build -f docker/Dockerfile.api -t wmi-inventory-api:<git-sha> .
   ```
4. Run migrations once, before the app starts serving (see `../deployement.txt`,
   section 12, for why this must run as a one-off Job, never per-pod):
   ```bash
   docker run --rm --env-file .env.production wmi-inventory-api:<git-sha> \
     alembic upgrade head
   ```
5. Run the container itself (env vars as above; the image's own `CMD`
   already runs `uvicorn ... --workers 4 --proxy-headers`):
   ```bash
   docker run -p 8000:8000 --env-file .env.production wmi-inventory-api:<git-sha>
   ```
6. Point your load balancer's liveness probe at `/api/v1/health/live` (no
   dependency checks - never fails the whole fleet on a blip) and readiness
   at `/api/v1/health/ready`.

---

## Common commands (any environment, run from `backend/`)

```bash
poetry run pytest                  # tests
poetry run ruff check .            # lint
poetry run black --check .         # format check
poetry run mypy app                # strict type check
poetry run pre-commit install      # enable git hooks (once)
```

Migrations (no models exist yet, so the first `autogenerate` produces an
empty migration - expected until a business module adds tables):

```bash
poetry run alembic revision --autogenerate -m "..."
poetry run alembic upgrade head
```

## Troubleshooting

- **`poetry` commands fail with `WinError 3`**: see the Poetry fix in
  Prerequisites above.
- **`/health/ready` reports a dependency down**: confirm the service is
  actually running - `Get-Service postgresql-x64-18, Memurai` for local
  dev, or `Test-NetConnection <ip> -Port <port>` for the two-laptop UAT
  setup - before suspecting the app.
- **Vault errors on startup**: dev-mode Vault resets every time its
  terminal window is closed and restarted - if that happened, the token in
  `.env.development`/`.env.uat` no longer matches what dev mode generated
  this time; update it to whatever `-dev-root-token-id` you passed.
