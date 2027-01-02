import glob
import os
from datetime import datetime, date, timedelta
import icalendar
import recurring_ical_events

EDS_PATHS = [
    os.path.expanduser("~/.cache/evolution/calendar/*/cache.ics"),
    os.path.expanduser("~/.local/share/evolution/calendar/*/calendar.ics"),
]

CAL_TRIGGERS = (
    "calendar", "schedule", "agenda", "events",
    "what's next", "whats next", "next event", "next meeting", "coming up",
    "do i have today", "do i have tomorrow", "plans today", "plans tomorrow",
)


def _load_events(start_dt: datetime, end_dt: datetime) -> list[tuple[datetime, str, bool]]:
    """Return sorted, deduplicated list of (start_dt, summary, is_all_day)."""
    local_tz = datetime.now().astimezone().tzinfo
    seen = set()
    results = []

    files = []
    for pattern in EDS_PATHS:
        files.extend(glob.glob(pattern))

    for path in files:
        try:
            with open(path, "rb") as f:
                cal = icalendar.Calendar.from_ical(f.read())
            events = recurring_ical_events.of(cal).between(start_dt, end_dt)
        except Exception:
            continue

        for ev in events:
            summary = str(ev.get("SUMMARY", "Untitled event")).strip()
            dtstart = ev.get("DTSTART")
            if not dtstart:
                continue
            val = dtstart.dt
            if isinstance(val, datetime):
                ev_dt = val.astimezone(local_tz) if val.tzinfo else val.replace(tzinfo=local_tz)
                is_all_day = False
            elif isinstance(val, date):
                ev_dt = datetime.combine(val, datetime.min.time(), tzinfo=local_tz)
                is_all_day = True
            else:
                continue

            key = (summary.lower(), ev_dt.date(), None if is_all_day else ev_dt.strftime("%H:%M"))
            if key in seen:
                continue
            seen.add(key)
            results.append((ev_dt, summary, is_all_day))

    results.sort(key=lambda x: (x[0], not x[2]))
    return results


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%-I:%M %p").replace(":00 ", " ")


def _format_day(events: list[tuple[datetime, str, bool]], label: str) -> str:
    if not events:
        return f"Nothing scheduled for {label}."
    parts = []
    for dt, summary, is_all_day in events[:6]:
        if is_all_day:
            parts.append(f"{summary}, all day")
        else:
            parts.append(f"{summary} at {_fmt_time(dt)}")
    return f"For {label}, you have: " + "; ".join(parts) + "."


def handle_calendar(lower: str) -> str | None:
    if not any(t in lower for t in CAL_TRIGGERS):
        return None

    now = datetime.now().astimezone()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    if any(w in lower for w in ("what's next", "whats next", "next event", "next meeting", "coming up")):
        events = _load_events(now, now + timedelta(days=7))
        upcoming = [(dt, s, ad) for dt, s, ad in events if not ad and dt >= now]
        if not upcoming:
            return "You have no upcoming timed events in the next 7 days."
        dt, summary, _ = upcoming[0]
        day_str = "today" if dt.date() == now.date() else ("tomorrow" if dt.date() == (now.date() + timedelta(days=1)) else dt.strftime("on %A"))
        return f"Next up is {summary} {day_str} at {_fmt_time(dt)}."

    if "tomorrow" in lower:
        tom_start = today_start + timedelta(days=1)
        events = _load_events(tom_start, tom_start + timedelta(days=1) - timedelta(seconds=1))
        return _format_day(events, "tomorrow")

    events = _load_events(today_start, today_start + timedelta(days=1) - timedelta(seconds=1))
    return _format_day(events, "today")
