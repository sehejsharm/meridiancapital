"""Black-Scholes IV and Greeks for the lab: the repository's own engine.greeks (years to 15:30 IST on expiry day)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "backend"))
from engine.greeks import greeks, years_to_expiry  # noqa: E402,F401
