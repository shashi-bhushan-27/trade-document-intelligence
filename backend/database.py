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

# Second router trigger: route to the vision fallback when more than this
# share of the OCR'd text came from low-confidence lines. The page average
# above can't see handwriting under a crisp printed letterhead (a handwritten
# bill measured 0.88 average but 32% low-confidence text; a printed invoice
# measured 0%).
OCR_LOW_CONFIDENCE_TEXT_RATIO = float(
    os.getenv("OCR_LOW_CONFIDENCE_TEXT_RATIO", "0.20")
)

# Document types that are normally filled in by hand (GRNs are written up by
# the store keeper) go straight to the vision path. OCR can read neat
# handwriting *confidently* yet still garble the table - on a real GRN it
# merged "31180 @ 27.15" (weight @ rate) into one number - so confidence
# alone can't catch these. Comma-separated; empty disables.
VISION_FIRST_DOCUMENT_TYPES = frozenset(
    document_type.strip().lower()
    for document_type in os.getenv("VISION_FIRST_DOCUMENT_TYPES", "grn").split(",")
    if document_type.strip()
)

# Browser origins allowed to call this API (CORS). The defaults are the Vite
# dev server; set CORS_ALLOWED_ORIGINS to the real frontend origin(s) in
# production, comma-separated, exactly as the browser shows them
# (scheme + host + port, no trailing slash).
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]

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