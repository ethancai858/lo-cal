"""Parsers against trimmed copies of real responses captured 2026-10-27."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from scraper import links
from scraper.models import Event
from scraper.schema_org import events_from_html
from scraper.sources import aisafety, berkeley_calendar, feeds, luma, partiful

FIX = Path(__file__).parent / "fixtures"
PT = ZoneInfo("America/Los_Angeles")


def test_luma_entry_keeps_location_price_and_link():
    entries = json.loads((FIX / "luma_discover.json").read_text())["entries"]
    fung, unprompted = (luma.parse_entry(e) for e in entries)

    assert fung.title.startswith("Fung Fellowship x Berkeley Career Engagement Center")
    assert fung.start == datetime(2026, 10, 28, 17, tzinfo=UTC)
    assert fung.city == "Berkeley"
    assert fung.free is True
    assert unprompted.url == "https://luma.com/pywdcwal"
    assert unprompted.free is False
    assert unprompted.lat is not None and unprompted.lng is not None


def test_cerebral_valley_json_ld_marks_online_and_free():
    events = events_from_html((FIX / "cerebral_valley.html").read_text(), "cerebral_valley")
    by_title = {e.title: e for e in events}

    assert by_title["Meta Global AI Developer Hackathon"].online is True
    aie = by_title["AIE Code Summit 2026 Hackathon"]
    assert (aie.city, aie.free, aie.online) == ("San Francisco", True, False)
    assert by_title["Agents in Context Toronto: a MongoDB Hackathon"].city == "Toronto"


@pytest.mark.parametrize(("availability", "ticket", "expected"), [
    ("open", {"is_free": True, "require_approval": False}, ["RSVP on Luma"]),
    ("open", {"is_free": True, "require_approval": True}, ["Request to join on Luma, host approves"]),
    ("waitlist", {"is_free": True, "require_approval": True}, ["Full, join the waitlist on Luma"]),
    ("sold-out", {"is_free": True, "require_approval": False}, ["Sold out"]),
    ("open", {"is_free": False, "require_approval": False,
              "price": {"cents": 3500, "currency": "usd", "is_flexible": False}},
     ["RSVP on Luma", "$35 ticket"]),
    ("open", {"is_free": False, "require_approval": False,
              "price": {"cents": 1500, "currency": "usd", "min_cents": 0, "is_flexible": True}},
     ["RSVP on Luma", "Pay what you want, $15 suggested"]),
])
def test_luma_entry_says_how_to_get_in(availability, ticket, expected):
    entry = json.loads((FIX / "luma_discover.json").read_text())["entries"][0]
    entry = {**entry, "registration_availability": availability, "ticket_info": ticket}

    assert luma.parse_entry(entry).access == expected


def test_partiful_explore_takes_only_bay_area_section():
    events = partiful.parse_explore((FIX / "partiful_explore.html").read_text())

    assert [e.title for e in events] == ["Madrone Trivia Night", "NO BASIC"]
    assert events[0].city == "San Francisco"
    assert events[0].url.startswith("https://partiful.com/e/")


def _livewhale(**over):
    item = {"title": "Berkeley Book Chat", "url": "https://events.berkeley.edu/x/1",
            "date_iso": "2026-10-28T12:00:00-07:00", "date2_iso": "2026-10-28T13:00:00-07:00",
            "group_title": "Townsend Center for the Humanities", "location_title": "Geballe Room",
            "location_latitude": 37.8722, "location_longitude": -122.2595, "cost": "Free",
            "event_types": ["Lecture"], "thumbnail": None, "summary": "<p>A talk &amp; Q&A</p>"}
    return {**item, **over}


def test_campus_calendar_item_becomes_free_campus_event():
    e = berkeley_calendar.parse_item(_livewhale())

    assert e.start == datetime(2026, 10, 28, 12, tzinfo=PT)
    assert (e.free, e.venue, e.description) == (True, "Geballe Room", "A talk & Q&A")


def test_campus_calendar_cost_says_what_a_ticket_costs():
    assert berkeley_calendar.parse_item(_livewhale(cost="100")).access == ["$100 ticket"]
    assert berkeley_calendar.parse_item(_livewhale(cost="$10 general, free for students")).access \
        == ["$10 general, free for students"]
    assert berkeley_calendar.parse_item(_livewhale()).access == []


def test_campus_calendar_drops_gym_hours_and_daily_exhibits():
    gym = _livewhale(title="Building Hours - RSF", group_title="Recreational Sports")
    exhibit = _livewhale(is_all_day=1, event_types=["Exhibits"])
    tournament = _livewhale(title="Pickleball Tournament", group_title="Recreational Sports")

    assert berkeley_calendar.parse_item(gym) is None
    assert berkeley_calendar.parse_item(exhibit) is None
    assert berkeley_calendar.parse_item(tournament) is not None


def test_campus_calendar_drops_away_games_but_keeps_home_games():
    sports = "Cal Bears Intercollegiate Sports"
    away = _livewhale(title="California Men’s Tennis vs Jack Kramer Invitational",
                      group_title=sports, location_title="Palos Verdes, Calif.")
    home = _livewhale(title="California Men's Basketball vs Adams State",
                      group_title=sports, location_title="Haas Pavilion")

    assert berkeley_calendar.parse_item(away) is None
    assert berkeley_calendar.parse_item(home) is not None


def test_campus_calendar_lists_a_multi_day_event_once_not_again_at_midnight(monkeypatch):
    # Captured 2026-12-05: the API repeats a timed two-day event on its second day, starting
    # at midnight under the same id. All-day events repeat daily under one id too, and stay.
    day1, day2 = date.today(), date.today() + timedelta(days=1)
    showcase = _livewhale(id=337532, title="Jacobs Winter Design Showcase 2026",
                          date_iso=f"{day1}T12:00:00-08:00", date2_iso=f"{day2}T17:30:00-08:00")
    rrr = _livewhale(id=338944, title="Reading/Review/Recitation Week", is_all_day=1,
                     date2_iso=None)
    by_day = {
        day1: [showcase, {**rrr, "date_iso": f"{day1}T00:00:00-08:00"}],
        day2: [{**showcase, "date_iso": f"{day2}T00:00:00-08:00", "is_all_day": False},
               {**rrr, "date_iso": f"{day2}T00:00:00-08:00"}],
    }
    monkeypatch.setattr(berkeley_calendar, "get_json", lambda url, page: {
        "data": by_day.get(date.fromisoformat(url.split("/start_date/")[1][:10]), [])})

    events = berkeley_calendar.fetch({"days_ahead": 2}, None)

    assert sorted((e.title, e.start.day) for e in events) == sorted([
        ("Jacobs Winter Design Showcase 2026", day1.day),
        ("Reading/Review/Recitation Week", day1.day),
        ("Reading/Review/Recitation Week", day2.day)])


def test_ics_feed_expands_weekly_club_meeting():
    feed = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:1
DTSTART;TZID=America/Los_Angeles:20261027T190000
DTEND;TZID=America/Los_Angeles:20261027T200000
RRULE:FREQ=WEEKLY;COUNT=10
SUMMARY:General Meeting
LOCATION:Soda 306
END:VEVENT
END:VCALENDAR
"""
    now = datetime(2026, 10, 27, 12, tzinfo=PT)

    events = feeds.parse_ics(feed, "Cal Hiking", days_ahead=15, now=now)

    assert [e.start.day for e in events] == [27, 3, 10]
    assert events[0].venue == "Soda 306" and events[0].host == "Cal Hiking"


def test_fullcalendar_reads_utc_start_and_naive_pacific_end():
    # Simons sends start in UTC but end as naive local time.
    [e] = feeds.parse_fullcalendar([{"start": "2026-10-29T20:30:00Z", "end": "2026-10-29T15:30:00",
                                     "title": " Depth-Optimal Quantum Compilation",
                                     "url": "/events/depth", "location": "Calvin Lab 116\n"}],
                                   "https://simons.berkeley.edu/api/events", "Simons Institute")
    assert e.title == "Depth-Optimal Quantum Compilation"
    assert e.end - e.start == timedelta(hours=2)
    assert e.url == "https://simons.berkeley.edu/events/depth"


def test_page_feed_reads_dated_sections_of_a_program_page(monkeypatch):
    # Captured 2026-12-05: the At Large Bid is only in the page's prose; the Cup itself links
    # to Luma, whose record stands in for the page's own copy and its schedule's 1 pm line.
    cup = Event(title="UC Berkeley SCET Collider Cup XIX + SCET Expo", source="luma",
                start=datetime(2026, 12, 11, 13, tzinfo=PT), url="https://luma.com/up9km2vj")
    monkeypatch.setattr(links, "resolve", lambda url, source: [cup] if "up9km2vj" in url else [])

    events = feeds.parse_page((FIX / "page_scet_collider_cup.html").read_text(),
                              "https://scet.berkeley.edu/students/collider-cup", "SCET",
                              now=datetime(2026, 12, 5, 12, tzinfo=PT))

    assert [(e.title, e.start) for e in events] == [
        ("UC Berkeley SCET Collider Cup XIX + SCET Expo", datetime(2026, 12, 11, 13, tzinfo=PT)),
        ("Collider Cup XIX: At Large Bid", datetime(2026, 12, 9, 15, tzinfo=PT))]
    bid = events[1]
    assert (bid.end, bid.venue, bid.city) == (datetime(2026, 12, 9, 16, tzinfo=PT),
                                              "Grimes 304", "Berkeley")
    assert bid.url == "https://scet.berkeley.edu/students/collider-cup"


def test_aisafety_keeps_bay_area_in_person_listings_as_all_day_events():
    # Captured 2026-12-02; the event list is split across two flight scripts, as on the page.
    events = aisafety.parse_page((FIX / "aisafety_events.html").read_text())
    by_title = {e.title: e for e in events}

    # The online webinar and the London symposium are left out.
    assert sorted(by_title) == ["AI Safety Career Fair & Founders Summit 2.0",
                                "EA Global: San Francisco 2027", "Model Genealogy Hackathon",
                                "The Commons Problem – Playtest 4"]
    hackathon = by_title["Model Genealogy Hackathon"]
    assert hackathon.all_day and hackathon.start == datetime(2026, 12, 5, tzinfo=PT)
    assert hackathon.end == datetime(2026, 12, 6, tzinfo=PT)
    assert (hackathon.city, hackathon.host, hackathon.free) == ("Berkeley", "Constellation", True)
    assert hackathon.url == "https://llmgenealogy.com/" and hackathon.tags == ["Hackathon"]
    eag = by_title["EA Global: San Francisco 2027"]
    assert eag.free is False and eag.end == datetime(2027, 3, 22, tzinfo=PT)
