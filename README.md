# WMI Inventory v3 - Backend

FastAPI + Celery backend. See `../backend.txt` (and the sibling `postgress.txt`,
`redis.txt`, `deployement.txt`) in the parent folder for the full system
design; `../CLAUDE.md` has the architecture summary.

This is the starting scaffold only: config, security, secrets, DB/Redis/Vault
wiring, logging/metrics/tracing, health checks, and the API skeleton. The
business modules (auth, scanning, results, realtime, workers) are separate,
later tasks.

## Running it

See **[`project_run.md`](project_run.md)** for the full step-by-step guide
(prerequisites, and separate instructions for development, the interim
two-laptop UAT stand-in, and production).

For just the external services (PostgreSQL, Memurai/Redis, Vault) -
installing natively, starting, and verifying each one on its own - see
**[`third_party_services_setup.md`](third_party_services_setup.md)**.
(Docker-based versions of these three still exist under `docker/` if you
ever want them instead - `docker-compose.yml` / `docker-compose.services.yml`.)

## Notes

- Vault runs in **dev mode** everywhere in this project so far (in-memory,
  fixed root token) - fine for local dev / the interim two-laptop UAT
  stand-in, never for real production. Production must point at a real
  Vault with AppRole auth (`VAULT_ROLE_ID` / `VAULT_SECRET_ID`), never a
  static token.
- `docker/Dockerfile.worker` and the `app/workers/` package don't exist yet -
  they belong to the scanning/workers module (backend.txt Module 5/6), a
  separate task.
