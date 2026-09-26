from sqlalchemy import inspect, text

from backend.database import Base, engine
from backend import models

# Columns added to tables after they were first created. create_all() only
# creates missing tables - it never alters an existing one - so without this
# an existing database would be missing these and every query would fail.
# There is no migration tool in this project; for purely additive, nullable
# columns this is enough. Anything more involved should move to Alembic.
ADDITIVE_COLUMNS = [
    ("documents", "source_engine", "VARCHAR(50)"),
]


def add_missing_columns():
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as connection:
        for table, column, column_type in ADDITIVE_COLUMNS:
            if table not in existing_tables:
                continue

            existing_columns = {c["name"] for c in inspector.get_columns(table)}

            if column not in existing_columns:
                print(f"Adding column {table}.{column}...")
                connection.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")
                )


print("Creating database tables...")

Base.metadata.create_all(bind=engine)
add_missing_columns()

print("Database tables created successfully!")
