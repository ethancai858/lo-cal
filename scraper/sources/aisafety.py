"""AI Safety Events (aisafety.com/events): a worldwide directory of AI safety talks, workshops,
hackathons and conferences. Berkeley is one of its busiest cities, and some events listed there
are on no other platform (llmgenealogy.com, a hackathon at Constellation with its own site).

The page is Next.js; every listing is a record in the flight data the page ships with
(`self.__next_f.push([1, "..."])` scripts). Records give dates but no times (startTime was null
on every record, checked 2026-12-02), so a listing whose link is a Luma, Partiful or other
platform page is read from that page instead, and the rest are all-day events."""

import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .. import links
from ..enrich import EAST_BAY, PENINSULA
from ..http import get_text
from ..models import Event, clean_text
from ..state import Context

URL = "https://aisafety.com/events"
PT = ZoneInfo("America/Los_Angeles")
BAY_CITIES = {"berkeley", "san francisco"} | EAST_BAY | PENINSULA

_PUSH = re.compile(r"self\.__next_f\.push\((\[.*?\])\)</script>", re.DOTALL)
_RECORD = re.compile(r'\{"id":"rec\w+","dateAdded"')


def _records(page: str) -> list[dict]:
    flight = "".join(c[1] for m in _PUSH.finditer(page) if len(c := json.loads(m.group(1))) > 1)
    decoder = json.JSONDecoder()
    found = {}
    for m in _RECORD.finditer(flight):
        record = decoder.raw_decode(flight, m.start())[0]
        found[record["id"]] = record
    return list(found.values())


def _day(iso: str) -> datetime:
    return datetime.fromisoformat(iso).replace(tzinfo=PT)


def parse_page(page: str) -> list[Event]:
    """The page's in-person and hybrid listings in a Bay Area city, as all-day events."""
    events = []
    for r in _records(page):
        city, _, country = (r.get("location") or "").rpartition(", ")
        if r.get("mode") == "Online" or country != "USA" or city.lower() not in BAY_CITIES:
            continue
        cost = " ".join(r.get("cost") or [])
        events.append(Event(
            title=clean_text(r["name"], 200),
            start=_day(r["startDate"]),
            # Exclusive, like an all-day DTEND in a calendar feed.
            end=_day(r.get("endDate") or r["startDate"]) + timedelta(days=1),
            all_day=True,
            url=r["url"],
            source="aisafety",
            host=r.get("host"),
            city=city,
            description=clean_text(r.get("description")),
            free=True if cost.startswith("Free") else False if cost else None,
            tags=list(r.get("type") or []),
        ))
    return events


def fetch(cfg: dict, ctx: Context) -> list[Event]:
    events = []
    for e in parse_page(get_text(URL)):
        resolved = links.resolve(e.url, "aisafety") if links.event_urls(e.url) else []
        events += resolved or [e]
    return events
