from alembic import context
from sqlalchemy import create_engine

from app.core.config import settings

with create_engine(settings().database_url).connect() as conn:
    context.configure(connection=conn, target_metadata=None)  # models arrive in Phase 3
    with context.begin_transaction():
        context.run_migrations()
