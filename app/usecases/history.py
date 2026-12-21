from __future__ import annotations

import datetime
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any
from typing import TypeVar

# Up to this many days, every record is sent. Over it, one a week, so that a year or all of them stay small.
DAILY_UP_TO_DAYS = 90

# How far back history can be asked for. It's more than Akatsuki is old, so that it means all of it.
MAX_DAYS = 36_500

# The crawler records each player once a day, so this many records are more than there can be in some days.
RECORDS_PER_DAY_AT_MOST = 2

WEEK = datetime.timedelta(days=7)

Capture = TypeVar("Capture", bound=Mapping[str, Any])


def one_per_week(captures: Sequence[Capture]) -> list[Capture]:
    """Returns the newest capture, then the next that's at least a week older, and so on, newest first, as given."""
    kept: list[Capture] = []
    for capture in captures:
        if not kept or capture["captured_at"] <= kept[-1]["captured_at"] - WEEK:
            kept.append(capture)
    return kept


def of_days(captures: Sequence[Capture], days: int) -> list[Capture]:
    """Returns the captures that are sent for some days, newest first: all of them, or one a week for more days."""
    return list(captures) if days <= DAILY_UP_TO_DAYS else one_per_week(captures)
