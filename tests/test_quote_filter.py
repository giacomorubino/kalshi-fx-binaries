#!/usr/bin/env python3
"""Checks for the volatility quote filter in src/fx_pricer.py."""
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from fx_pricer import market_hours, quote_ok

UTC, ET = ZoneInfo("UTC"), ZoneInfo("America/New_York")

# an ordinary overnight quote, half an hour old
assert quote_ok(6.6, 8.8, 0.5)
# the quote that caused the rule: 0.17 bid, 3.2 offered. Its gap is nearly twice its midpoint
assert not quote_ok(0.165, 3.215, 0.4)
# exactly as wide as its midpoint is the limit
assert quote_ok(1.0, 3.0, 0.0) and not quote_ok(1.0, 3.01, 0.0)
# too old, one-sided, crossed or non-positive quotes are refused
assert not quote_ok(6.6, 8.8, 12.5) and quote_ok(6.6, 8.8, 12.0)
assert not quote_ok(None, 8.8, 0) and not quote_ok(6.6, None, 0)
assert not quote_ok(8.8, 6.6, 0) and not quote_ok(0.0, 1.0, 0)

# the weekend does not age a quote: Friday 16:30 to Sunday 17:30 New York is one hour of market
fri = datetime(2026, 12, 18, 16, 30, tzinfo=ET)
sun = datetime(2026, 12, 20, 17, 30, tzinfo=ET)
assert abs(market_hours(fri, sun) - 1.0) < 1e-9
# so a Friday-afternoon quote is still inside the age limit at the Sunday reopen, and only its width can fail it
assert quote_ok(6.6, 8.8, market_hours(fri, sun))
# a weekday is counted in full, across midnight and time zones
assert abs(market_hours(datetime(2026, 12, 15, 9, 0, tzinfo=UTC), datetime(2026, 12, 16, 9, 0, tzinfo=UTC)) - 24.0) < 1e-9
# and nothing is counted backwards
assert market_hours(sun, fri) == 0.0

print("all quote filter checks passed")
