from alembic import context

from app import models  # noqa: F401  (registers the tables on Base.metadata)
from app.db import Base, engine


def migrate(connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:  # called by the app on startup
    migrate(connection)
else:  # called by the `alembic` command
    with engine.connect() as connection:
        migrate(connection)
