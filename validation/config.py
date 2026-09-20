"""Configuration parameters for validation and human-in-the-loop workflows.

Documented Assumptions:
- DEFAULT_CONFIDENCE_THRESHOLD = 0.80: Any extracted field with confidence < 0.80 is flagged for review.
- DEFAULT_QUANTITY_TOLERANCE_PERCENT = 0.0: Strict quantity match (0% allowed variance) unless configured otherwise.
- DEFAULT_WEIGHT_TOLERANCE_PERCENT = 0.0: Strict weight match (0% allowed variance) unless configured otherwise.
"""

from dataclasses import dataclass


@dataclass
class ValidationConfig:
    """Configurable parameters for validation checks."""
    confidence_threshold: float = 0.80
    quantity_tolerance_percent: float = 0.0
    weight_tolerance_percent: float = 0.0

    def __post_init__(self):
        if not (0.0 <= self.confidence_threshold <= 1.0):
            raise ValueError("confidence_threshold must be between 0.0 and 1.0")
        if self.quantity_tolerance_percent < 0.0:
            raise ValueError("quantity_tolerance_percent must be non-negative")
        if self.weight_tolerance_percent < 0.0:
            raise ValueError("weight_tolerance_percent must be non-negative")
