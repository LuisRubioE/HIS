"""Alembic environment for HIS / CASTLE (docs/MIGRATIONS.md).

Uses the app's own engine (app.database: DATABASE_URL) and models, so the
command line and the app's start-up see the same database and schema. When
the app runs the upgrade itself it passes its open connection in
``config.attributes["connection"]``.

Logging is left alone on purpose: no fileConfig(), so running migrations at
start-up does not reconfigure the server's logs.
"""
from alembic import context

from app.database import Base, engine
from app import models as _his_models          # noqa: F401 - registers the tables
from app.castle import models as _castle_models  # noqa: F401

target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata,
                      compare_type=True, render_as_batch=connection.dialect.name == "sqlite")
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    with engine.connect() as connection:
        _run(connection)
        connection.commit()


if context.is_offline_mode():
    context.configure(url=str(engine.url), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    run_migrations_online()
