"""Alembic environment: connects with the app's settings and its models."""

from alembic import context
from sqlalchemy import create_engine

from mova_api.config import get_settings
from mova_api.models import Base

# Tests pass their own database with config.attributes["database_url"].
url = context.config.attributes.get("database_url") or get_settings().database_url

connectable = create_engine(url)
with connectable.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
