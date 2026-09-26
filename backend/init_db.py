from sqlalchemy import inspect, text

from backend.database import Base, SessionLocal, engine
from backend import hsn, models

# Columns added to tables after they were first created. create_all() only
# creates missing tables - it never alters an existing one - so without this
# an existing database would be missing these and every query would fail.
# There is no migration tool in this project; for purely additive, nullable
# columns this is enough. Anything more involved should move to Alembic.
ADDITIVE_COLUMNS = [
    ("documents", "source_engine", "VARCHAR(100)"),
    ("documents", "ocr_char_confidences", "TEXT"),
    ("documents", "ocr_low_confidence_ratio", "FLOAT"),
    ("document_fields", "ocr_confidence", "FLOAT"),
    ("document_fields", "ocr_min_char_confidence", "FLOAT"),
    ("document_fields", "ocr_span_start", "INTEGER"),
    ("document_fields", "ocr_span_end", "INTEGER"),
    ("document_fields", "kind", "VARCHAR(10)"),
    ("document_fields", "section", "TEXT"),
    ("document_fields", "label", "TEXT"),
    ("document_fields", "position", "INTEGER"),
]


def add_missing_columns(bind=engine):
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    with bind.begin() as connection:
        for table, column, column_type in ADDITIVE_COLUMNS:
            if table not in existing_tables:
                continue

            existing_columns = {c["name"] for c in inspector.get_columns(table)}

            if column not in existing_columns:
                print(f"Adding column {table}.{column}...")
                connection.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")
                )


def load_hsn_directory():
    """The GST HSN/SAC directory behind item suggestions; loaded once."""
    db = SessionLocal()
    try:
        imported = hsn.import_directory(db)
        if imported:
            print(f"Loaded {imported} HSN/SAC codes.")
    except ImportError:
        # Not fatal: suggestions fall back to reviewer-confirmed items.
        print("openpyxl is not installed - run pip install -r requirements.txt "
              "to load the HSN directory for item suggestions.")
    finally:
        db.close()


def main():
    print("Creating database tables...")

    Base.metadata.create_all(bind=engine)
    add_missing_columns()
    load_hsn_directory()

    print("Database tables created successfully!")


if __name__ == "__main__":
    main()
