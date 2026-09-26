from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv
import os

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
CONFIDENCE_THRESHOLD = float(
    os.getenv("CONFIDENCE_THRESHOLD", "0.90")
)

# The brief doesn't specify how close a quantity/weight match needs
# to be to count as a match rather than a mismatch. Assumption: 2%
# variance is normal handling/measurement noise, not a real
# discrepancy. Configurable via env var rather than hardcoded.
QUANTITY_TOLERANCE_PERCENT = float(
    os.getenv("QUANTITY_TOLERANCE_PERCENT", "2.0")
)
WEIGHT_TOLERANCE_PERCENT = float(
    os.getenv("WEIGHT_TOLERANCE_PERCENT", "2.0")
)

# Router threshold for the OCR -> Gemini vision fallback (see main.py's
# route_extraction()). Distinct from CONFIDENCE_THRESHOLD above, which gates
# whether an already-extracted field needs human review - this one decides
# which extraction path runs in the first place, before any field exists.
OCR_FALLBACK_CONFIDENCE_THRESHOLD = float(
    os.getenv("OCR_FALLBACK_CONFIDENCE_THRESHOLD", "0.55")
)

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is not set in the .env file")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()