from __future__ import annotations

import datetime

from app.usecases import history

NOW = datetime.datetime(2026, 12, 21, 18, 0, tzinfo=datetime.timezone.utc)


def days_ago(*days: float) -> list[dict[str, datetime.datetime]]:
    return [{"captured_at": NOW - datetime.timedelta(days=day)} for day in days]


def test_one_per_week_keeps_the_newest_and_then_one_a_week_older() -> None:
    daily = days_ago(*range(30))
    assert history.one_per_week(daily) == days_ago(0, 7, 14, 21, 28)


def test_a_record_after_missing_days_starts_the_next_week() -> None:
    assert history.one_per_week(days_ago(0, 1, 9, 10, 16, 17)) == days_ago(0, 9, 16)


def test_nothing_stays_nothing() -> None:
    assert history.one_per_week([]) == []


def test_up_to_90_days_every_record_is_sent() -> None:
    daily = days_ago(*range(90))
    assert history.of_days(daily, 90) == daily


def test_over_90_days_one_a_week_is_sent() -> None:
    daily = days_ago(*range(365))
    weekly = history.of_days(daily, 365)
    assert len(weekly) == 53
    assert weekly[0] == daily[0]
