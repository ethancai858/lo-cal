"""events.berkeley.edu (LiveWhale). Asked one day at a time; busy days run past the API's
100-per-page cap, so we follow its pages."""

import re
from datetime import date, timedelta

from ..http import get_json
from ..models import Event, clean_text, parse_dt
from ..state import Context

BASE = "https://events.berkeley.edu/live/json/v2/events"
FIELDS = "location,tags,summary,image,event_types,group_title,cost"
# Rec Sports publishes gym hours, lap swim and PE class sections as "events".
REC_KEEP = re.compile(r"tournament|clinic|workshop|festival|\b5k\b|race|fair|night", re.IGNORECASE)
# Athletics lists away games too; their location is the other school's city.
HOME_VENUE = re.compile(r"berkeley|haas pavilion|memorial stadium|edwards|evans diamond|spieker|"
                        r"hearst|witter|levine-fricke|goldman|hellman|kleeberger|underhill",
                        re.IGNORECASE)


def parse_item(it: dict) -> Event | None:
    types = it.get("event_types") or []
    # Long-running exhibits repeat every single day and would bury everything else.
    if it.get("is_canceled") or (it.get("is_all_day") and "Exhibits" in types):
        return None
    if it.get("group_title") == "Recreational Sports" and not REC_KEEP.search(it["title"]):
        return None
    if (it.get("group_title") == "Cal Bears Intercollegiate Sports"
            and not HOME_VENUE.search(it.get("location_title") or it.get("location") or "")):
        return None
    start = parse_dt(it["date_iso"])
    raw_cost = clean_text(str(it.get("cost") or ""), 160)
    cost = raw_cost.lower()
    return Event(
        title=clean_text(it["title"], 200),
        start=start,
        end=parse_dt(it["date2_iso"]) if it.get("date2_iso") else None,
        all_day=bool(it.get("is_all_day")),
        url=it["url"],
        source="berkeley_calendar",
        host=clean_text(it.get("group_title")) or None,
        venue=clean_text(it.get("location_title") or it.get("location")) or None,
        address=clean_text(it.get("location")) or None,
        city="Berkeley" if not it.get("is_online") else None,
        lat=it.get("location_latitude"),
        lng=it.get("location_longitude"),
        online=bool(it.get("is_online")) and not it.get("location_latitude"),
        image=(it.get("thumbnail") or "").replace("/width/80/height/80/",
                                                  "/width/640/height/360/") or None,
        description=clean_text(it.get("summary")),
        free=True if "free" in cost else (False if "$" in cost else None),
        access=([f"${raw_cost} ticket"] if re.fullmatch(r"\d+(\.\d\d)?", raw_cost)
                else [raw_cost] if "$" in raw_cost else []),
        tags=[*types, *(it.get("tags") or [])],
    )


def fetch(cfg: dict, ctx: Context) -> list[Event]:
    events, seen = [], set()
    today = date.today()
    for i in range(cfg.get("days_ahead", 21)):
        d = today + timedelta(days=i)
        url = (f"{BASE}/start_date/{d.isoformat()}/end_date/{(d + timedelta(days=1)).isoformat()}"
               f"/response_fields/{FIELDS}/")
        page, pages = 1, 1
        while page <= pages:
            data = get_json(url, page=page)
            pages = data.get("meta", {}).get("total_pages") or 1
            for it in data.get("data", []):
                # A timed event spanning days comes back on each later day under the same id,
                # starting at midnight; all-day events repeat the same way but belong on each day.
                if it.get("id") in seen and not it.get("is_all_day"):
                    continue
                seen.add(it.get("id"))
                if (e := parse_item(it)) and e.start.date() == d:
                    events.append(e)
            page += 1
    return events
