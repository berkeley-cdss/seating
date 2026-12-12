"""
Dates are stored as strings like 2026-12-14T19:00:00Z, and the trailing Z does not always mean UTC.

- Offering.start_at comes from Canvas and really is UTC.
- Room.start_at is the wall-clock time staff typed into the form (Pacific time), with a Z
  added. It is never converted: it is shown exactly as typed, which is correct today.

Before treating a room's time as UTC (converting it to another zone, comparing it with
now, or sending it to a calendar), store real UTC first, or the time will be off by 7-8 hours.
"""
from datetime import datetime


def parse_ISO8601(s: str) -> datetime:
    """
    Parse an ISO8601 date string and return a datetime.datetime object.

    The result is naive (no tzinfo). datetime.fromisoformat would return a UTC-aware
    datetime for the trailing Z, which cannot be compared with the naive ones used elsewhere.
    """
    # remove trailing ! if present
    # this should only come from seeding data fixtures
    # flask-fixture will parse out date string if there is no trailing !
    # but we never really want to store datetime object to db; we only store str
    # so, we force the trailing ! to be there to avoid parsing by flask-fixture
    if s.endswith('!'):
        s = s[:-1]
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ')


def to_ISO8601(d: datetime) -> str:
    """
    Convert a datetime.datetime object to an ISO8601 date string.

    Always writes the trailing Z and whole seconds, the format parse_ISO8601 reads;
    datetime.isoformat would leave out the Z and could add microseconds.
    """
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')
