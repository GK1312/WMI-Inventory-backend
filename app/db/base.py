# SQLAlchemy declarative base and naming convention shared by every ORM
# model in the app. No models exist yet - auth/scanning/results tables
# (postgress.txt) are separate, later tasks; this is just the foundation
# they'll all inherit from.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/db; no forward-referenced hints actually needed here
)

from sqlalchemy import (
    MetaData,  # holds the naming convention and, once models exist, the full table registry
)
from sqlalchemy.orm import DeclarativeBase  # base class every ORM model will subclass

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",  # index names, e.g. ix_hosts_ip_address
    "uq": "uq_%(table_name)s_%(column_0_name)s",  # unique constraint names, e.g. uq_hosts_ip_address
    "ck": "ck_%(table_name)s_%(constraint_name)s",  # check constraint names
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",  # foreign key names, e.g. fk_scan_jobs_target_id_targets
    "pk": "pk_%(table_name)s",  # primary key names, e.g. pk_hosts
}  # deterministic, predictable constraint names - required so Alembic autogenerate produces stable, diffable migrations instead of DB-assigned random names


class Base(DeclarativeBase):
    """Declarative base for every ORM model. No models are defined yet -
    the auth/scanning/results tables (postgress.txt) belong to their own
    modules, which are separate follow-up tasks. Alembic autogenerate
    against this empty metadata will produce an empty first migration,
    which is expected."""

    metadata = MetaData(
        naming_convention=NAMING_CONVENTION
    )  # every future model's table gets registered onto this one MetaData instance, using the naming convention above
