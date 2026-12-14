"""Today's date in India. Servers (Docker, Cloud Run) usually run on UTC, but "day 30" and "today's call"
should follow the elder's calendar, so every date in the app comes from here."""

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def today() -> date:
    return datetime.now(IST).date()


def now() -> datetime:
    return datetime.now(timezone.utc)
