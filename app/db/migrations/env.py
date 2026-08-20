# Alembic's environment script - runs whenever `alembic revision
# --autogenerate` or `alembic upgrade`/`downgrade` executes. Wires Alembic
# up to this app's settings and ORM metadata instead of the alembic.ini
# defaults.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/db; no forward-referenced hints actually needed here
)

from logging.config import (
    fileConfig,  # loads the [loggers]/[handlers]/[formatters] sections from alembic.ini
)

from alembic import (
    context,  # Alembic's runtime context - exposes the config object and the migration-running functions
)
from app.core.config import (
    settings,  # DATABASE_URL / ALEMBIC_DATABASE_URL, so migrations use the same connection info as the app
)
from app.db.base import (
    Base,  # supplies target_metadata - what autogenerate diffs the live DB schema against
)
from sqlalchemy import (  # builds a sync engine from the [alembic] config section; NullPool for the migration connection
    engine_from_config,
    pool,
)

config = context.config  # the Config object Alembic constructed from alembic.ini plus -x arguments

if (
    config.config_file_name is not None
):  # alembic.ini is normally always present, but this guards the case where Alembic runs without an ini file
    fileConfig(config.config_file_name)  # applies alembic.ini's logging configuration

target_metadata = (
    Base.metadata
)  # empty today (no ORM models defined yet) - autogenerate's first migration will be a no-op, which is expected

# Alembic runs synchronously and as a dedicated migration role (postgress.txt
# ss18: "migrations run as the wmi_migrate role, not the app role"), so it
# uses a sync psycopg URL even though the app itself talks asyncpg.
_sync_url = str(settings.ALEMBIC_DATABASE_URL or settings.DATABASE_URL).replace(
    "+asyncpg",
    "+psycopg",  # swaps the async driver in the DSN for the sync psycopg driver Alembic needs
)
config.set_main_option(
    "sqlalchemy.url", _sync_url
)  # overrides whatever sqlalchemy.url is (or isn't) in alembic.ini with the computed, environment-correct URL


def run_migrations_offline() -> None:
    context.configure(
        url=_sync_url,  # generates SQL against this URL without actually connecting (offline mode: `alembic upgrade head --sql`)
        target_metadata=target_metadata,
        literal_binds=True,  # inlines parameter values directly into the emitted SQL, since there's no live DB connection to bind parameters against
        dialect_opts={
            "paramstyle": "named"
        },  # matches psycopg's parameter style for the generated SQL text
    )
    with context.begin_transaction():  # wraps the generated migration SQL in a transaction block
        context.run_migrations()  # executes (in offline mode: renders) the migration scripts


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(
            config.config_ini_section, {}
        ),  # reads the [alembic] section (now including our overridden sqlalchemy.url) as engine kwargs
        prefix="sqlalchemy.",  # engine_from_config expects keys prefixed this way, matching alembic.ini's convention
        poolclass=pool.NullPool,  # a single-use connection for running migrations - no pooling needed for a one-shot CLI invocation
    )
    with (
        connectable.connect() as connection
    ):  # opens the actual DB connection migrations will run over
        context.configure(
            connection=connection, target_metadata=target_metadata
        )  # binds Alembic's context to this live connection
        with (
            context.begin_transaction()
        ):  # wraps all migrations in this run in a single transaction
            context.run_migrations()  # actually executes the pending migration script(s) against the database


if (
    context.is_offline_mode()
):  # True when Alembic was invoked with --sql (generate SQL, don't connect)
    run_migrations_offline()
else:  # the normal case: connect to the database and apply migrations directly
    run_migrations_online()
