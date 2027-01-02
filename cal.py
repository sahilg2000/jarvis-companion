import glob
import os
import re
import sqlite3
from datetime import datetime, date, timedelta
from calendar import monthrange
import icalendar
import recurring_ical_events

EDS_ICS_PATHS = [
    os.path.expanduser("~/.local/share/evolution/calendar/*/calendar.ics"),
]
EDS_DB_PATHS = [
    os.path.expanduser("~/.cache/evolution/calendar/*/cache.db"),
]

CAL_TRIGGERS = (
    "calendar", "schedule", "agenda", "events",
    "what's next", "whats next", "next event", "next meeting", "coming up",
    "do i have today", "do i have tomorrow", "plans today", "plans tomorrow",
)

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

DATE_RE = re.compile(
    r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)


def _iter_calendars():
    """Yield parsed icalendar.Calendar objects from local .ics and EDS cache.db files."""
    for pattern in EDS_ICS_PATHS:
        for path in glob.glob(pattern):
            try:
                with open(path, "rb") as f:
                    yield icalendar.Calendar.from_ical(f.read())
            except Exception:
                continue

    for pattern in EDS_DB_PATHS:
        for path in glob.glob(pattern):
            try:
                conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2.0)
                try:
                    rows = conn.execute("SELECT ECacheOBJ FROM ECacheObjects").fetchall()
                finally:
                    conn.close()
            except Exception:
                continue

            for (blob,) in rows:
                if not blob:
                    continue
                raw = blob.decode("utf-8", errors="ignore") if isinstance(blob, bytes) else str(blob)
                if "BEGIN:VEVENT" not in raw:
                    continue
                if "BEGIN:VCALENDAR" not in raw:
                    raw = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{raw}\r\nEND:VCALENDAR"
                try:
                    yield icalendar.Calendar.from_ical(raw)
                except Exception:
                    continue


def _load_events(start_dt: datetime, end_dt: datetime) -> list[tuple[datetime, str, bool]]:
    """Return sorted, deduplicated list of (start_dt, summary, is_all_day)."""
    local_tz = datetime.now().astimezone().tzinfo
    seen = set()
    results = []

    for cal in _iter_calendars():
        try:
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


def _resolve_target_date(lower: str, now: datetime) -> tuple[datetime, str] | None:
    m = DATE_RE.search(lower)
    if not m:
        return None
    month = MONTHS[m.group(1).lower()]
    day = int(m.group(2))
    year = now.year
    if (month, day) < (now.month, now.day) and "last " not in lower:
        year += 1
    max_day = monthrange(year, month)[1]
    day = min(day, max_day)
    target = now.replace(year=year, month=month, day=day, hour=0, minute=0, second=0, microsecond=0)
    label = target.strftime("%B %-d")
    return target, label


def handle_calendar(lower: str) -> str | None:
    if not any(t in lower for t in CAL_TRIGGERS):
        return None

    now = datetime.now().astimezone()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    target = _resolve_target_date(lower, now)
    if target:
        day_start, label = target
        events = _load_events(day_start, day_start + timedelta(days=1) - timedelta(seconds=1))
        return _format_day(events, label)


    if any(w in lower for w in ("what's next", "whats next", "next event", "next meeting", "coming up")):
        events = _load_events(now, now + timedelta(days=7))
        upcoming = [(dt, s, ad) for dt, s, ad in events if not ad and dt >= now]
        if not upcoming:
            return "You have no upcoming timed events in the next 7 days."
        dt, summary, _ = upcoming[0]
        day_str = (
            "today" if dt.date() == now.date()
            else ("tomorrow" if dt.date() == (now.date() + timedelta(days=1)) else dt.strftime("on %A"))
        )
        return f"Next up is {summary} {day_str} at {_fmt_time(dt)}."

    if "tomorrow" in lower:
        tom_start = today_start + timedelta(days=1)
        events = _load_events(tom_start, tom_start + timedelta(days=1) - timedelta(seconds=1))
        return _format_day(events, "tomorrow")

    events = _load_events(today_start, today_start + timedelta(days=1) - timedelta(seconds=1))
    return _format_day(events, "today")
