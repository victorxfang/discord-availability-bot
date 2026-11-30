"""Day clock helpers. No Discord, no I/O."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from bot.logic import NEXT_DAY_BEFORE, DayState
from bot.store import Settings


def day_for(now: datetime) -> date:
    """The 'bot day' for now: hours before NEXT_DAY_BEFORE still belong to the previous day."""
    return (now - timedelta(hours=NEXT_DAY_BEFORE.hour, minutes=NEXT_DAY_BEFORE.minute)).date()


def post_due(now: datetime, settings: Settings, posted_day: date | None) -> bool:
    """True when today's board should be posted (uses the local time of `now`)."""
    return (
        now.time() >= NEXT_DAY_BEFORE
        and now.time() >= settings.post_time
        and day_for(now) != posted_day
    )


def new_day_state(day: date, settings: Settings, tz: ZoneInfo) -> DayState:
    """Fresh state for `day`, snapshotting slots and size from settings."""
    return DayState(day=day, slots=list(settings.slots), size=settings.size, tz=tz)


def next_post_at(now: datetime, settings: Settings) -> datetime:
    """When the next daily board posts: today's post time, or tomorrow's if it has passed."""
    at = max(settings.post_time, NEXT_DAY_BEFORE)
    when = datetime.combine(now.date(), at, tzinfo=now.tzinfo)
    if when <= now:
        when = datetime.combine(now.date() + timedelta(days=1), at, tzinfo=now.tzinfo)
    return when
