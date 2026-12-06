from datetime import UTC, datetime, timedelta

import pytest

from scraper.links import event_urls
from scraper.models import Event
from scraper.run import build

NOW = datetime(2026, 10, 27, 18, tzinfo=UTC)


def ev(title="Intro to Rust", start=NOW + timedelta(days=1), **kw):
    kw.setdefault("city", "Berkeley")
    return Event(title=title, start=start, url=kw.pop("url", f"https://x.test/{title}"),
                 source=kw.pop("source", "luma"), **kw)


def test_regions_follow_distance_from_campus():
    events = build([
        ev("Soda Hall talk", lat=37.8756, lng=-122.2588),
        ev("Downtown Berkeley mixer", lat=37.8700, lng=-122.2970, city="Berkeley"),
        ev("SF demo night", lat=37.7813, lng=-122.4124, city="San Francisco"),
        ev("Palo Alto dinner", city="Palo Alto"),
        ev("Global hackathon", online=True),
    ], 30, NOW)

    assert {e.title: e.region for e in events} == {
        "Soda Hall talk": "Campus", "Downtown Berkeley mixer": "Berkeley",
        "SF demo night": "San Francisco", "Palo Alto dinner": "Peninsula & South Bay",
        "Global hackathon": "Online"}


def test_listings_far_away_or_unplaceable_are_dropped():
    events = build([
        ev("Toronto hackathon", city="Toronto", source="cerebral_valley"),
        ev("NYC party", lat=40.75, lng=-73.99),
        ev("Club meeting", source="feeds", city=None),  # club feeds without a city are local
    ], 30, NOW)

    assert [e.title for e in events] == ["Club meeting"]


def test_past_far_future_and_month_long_events_are_dropped():
    events = build([
        ev("Yesterday", start=NOW - timedelta(days=1)),
        ev("Next spring", start=NOW + timedelta(days=120)),
        ev("Semester program", end=NOW + timedelta(days=60)),
        ev("Happening now", start=NOW - timedelta(hours=1), end=NOW + timedelta(hours=1)),
    ], 30, NOW)

    assert [e.title for e in events] == ["Happening now"]


def test_events_that_ended_earlier_today_stay_for_the_earlier_today_section():
    # NOW is 11 AM Pacific: a breakfast that ended at 10 is still today's.
    events = build([ev("Breakfast talk", start=NOW - timedelta(hours=3), end=NOW - timedelta(hours=1)),
                    ev("Last night's party", start=NOW - timedelta(hours=16), end=NOW - timedelta(hours=13))],
                   30, NOW)

    assert [e.title for e in events] == ["Breakfast talk"]


def test_merged_event_keeps_a_link_to_every_listing():
    luma = ev("Hike to the Big C", url="https://luma.com/bigc", image="img.png")
    club = ev("Hike to the Big C", url="https://calhiking.test/bigc", source="feeds",
              host="Cal Hiking Club")
    email = ev("Hike to the Big C!", url="", source="email")

    [merged] = build([email, club, luma], 30, NOW)

    assert merged.listings == [
        {"source": "luma", "url": "https://luma.com/bigc"},
        {"source": "feeds", "url": "https://calhiking.test/bigc", "name": "Cal Hiking Club"},
    ]
    assert merged.also_on == ["feeds", "email"]


def test_same_event_from_listserv_merges_into_platform_record():
    luma = ev("AI Safety Reading Group", url="https://luma.com/abc", image="img.png",
              lat=37.8756, lng=-122.2588)
    email = ev("AI Safety Reading Group!", url="", source="email",
               description="Pizza will be provided.")

    [merged] = build([email, luma], 30, NOW)

    assert merged.source == "luma"
    assert merged.also_on == ["email"]
    assert merged.image == "img.png"
    assert merged.description == "Pizza will be provided."
    assert "Free food" in merged.tags and "AI & Tech" in merged.tags


def test_event_links_are_pulled_out_of_messages():
    text = ("RSVP here: https://lu.ma/abc123. Also <https://partiful.com/e/XyZ|our party> and "
            "the form https://forms.gle/zzz and https://www.eventbrite.com/e/foo-123?aff=x")

    assert event_urls(text) == ["https://lu.ma/abc123", "https://partiful.com/e/XyZ",
                                "https://www.eventbrite.com/e/foo-123"]


SIX_PM = NOW + timedelta(days=1)


@pytest.mark.parametrize("a, b", [
    ("Matrix on Point: The State of U.S. Immigration Enforcement",
     "The State of U.S. Immigration Enforcement"),
    ("Film Screening: The Human Condition I: No Greater Love", "The Human Condition I: No Greater Love"),
    ("[SF] AI Dev Night with Microsoft and Elastic", "AI Dev Night with Microsoft and Elastic"),
    ("Neuro Night", "NeuroNight SF"),
    ("Defending Our Rights, Fighting For Our Future",
     "Defending Our Rights, Fighting For Our Future: The ACLU’s Cecillia Wang"),
    ("California Men’s Basketball vs Adams State - HOME OPENER",
     "California Men's Basketball vs Adams State - HOME OPENER"),
    ("Haas Tech & AI Summit 2026 · Where Intelligence Goes Next",
     "Tech and AI Summit 2026 - Where Intelligence Goes Next"),
    ("Own Your AI: Build an Agentic AI Model Factory - Hack Night",
     "Own Your AI: Build an Agentic AI Model Factory - in person"),
    ("Change Not Charity: The Americans with Disabilities Act at 36",
     "‘Change Not Charity: Americans With Disabilities Act at 36’"),
])
def test_same_event_listed_under_two_titles_is_merged(a, b):
    events = build([ev(a, SIX_PM, source="berkeley_calendar"), ev(b, SIX_PM, source="feeds")],
                   30, NOW)

    assert len(events) == 1 and events[0].also_on == ["feeds"]


def test_one_source_listing_an_event_from_two_platforms_is_merged():
    luma = ev("AWS Agentic Partner Showcase Extended - Temporal, Arize, Databricks", SIX_PM,
              source="cerebral_valley", url="https://luma.com/1xkwh68x")
    meetup = ev("AWS Partner Showcase - Temporal, Arize, Databricks", SIX_PM,
                source="cerebral_valley", url="https://www.meetup.com/svsiaa/events/316967081")

    assert len(build([luma, meetup], 30, NOW)) == 1


def test_events_whose_links_differ_only_by_query_id_stay_separate():
    # CampusGroups links every event as /rsvp?id=N: the id is the event.
    summit = ev("Haas Entrepreneurship Summit", NOW + timedelta(hours=1), source="feeds",
                url="https://haas.campusgroups.com/rsvp?id=2251478")
    pilates = ev("Sweat & Sip: Pilates + Matcha Social", NOW + timedelta(hours=4), source="feeds",
                 url="https://haas.campusgroups.com/rsvp?id=2251480")

    titles = {e.title for e in build([summit, pilates], 30, NOW)}

    assert titles == {"Haas Entrepreneurship Summit", "Sweat & Sip: Pilates + Matcha Social"}


def test_tracking_parameters_do_not_keep_one_listing_apart():
    plain = ev("Founder Dinner", url="https://luma.com/abc123")
    tracked = ev("SF founders dinner, RSVP inside", url="https://luma.com/abc123?utm_source=newsletter", source="email")

    assert len(build([plain, tracked], 30, NOW)) == 1


@pytest.mark.parametrize("a, b", [
    ("California Men’s Swimming & Diving vs CSL Wild Card",
     "California Women’s Swimming & Diving vs CSL Wild Card"),
    ("PG&E Monitoring Center Tour #1", "PG&E Monitoring Center Tour #2"),
    ("California Men’s Tennis vs Stanford", "California Women’s Tennis vs Stanford"),
    ("Advanced Program in Software Development Online Information Session",
     "Program in Software Development Online Information Session"),
])
def test_different_events_at_the_same_time_stay_separate(a, b):
    assert len(build([ev(a, SIX_PM), ev(b, SIX_PM)], 30, NOW)) == 2


def test_mens_and_womens_meets_from_two_sources_stay_separate():
    mens = ev("California Men’s Swimming & Diving vs CSL Wild Card", SIX_PM,
              source="berkeley_calendar")
    womens = ev("California Women’s Swimming & Diving vs CSL Wild Card", SIX_PM, source="feeds")

    assert len(build([mens, womens], 30, NOW)) == 2


def test_full_postponed_and_busy_placeholders_are_dropped():
    events = build([ev("FULL | Fall Bird Walk"), ev("POSTPONED Women’s Golf vs Hawaii"),
                    ev("Busy", source="feeds"), ev("Fall Bird Walk")], 30, NOW)

    assert [e.title for e in events] == ["Fall Bird Walk"]


def test_midnight_start_with_no_time_is_shown_as_all_day():
    midnight = datetime(2026, 10, 29, 7, tzinfo=UTC)  # 00:00 Pacific

    [e] = build([ev("Art + Comic Expo", midnight)], 30, NOW)

    assert e.all_day is True


def test_a_title_repeating_all_month_is_listed_once_with_its_count():
    daily = [ev("Technology Help", NOW + timedelta(days=d, hours=2), source="feeds",
                url="https://lib.test/help") for d in range(1, 6)]

    [e] = build(daily, 30, NOW)

    assert e.start == NOW + timedelta(days=1, hours=2) and e.repeats == 5


def test_cancelled_anywhere_in_title_is_dropped_and_venue_placeholders_cleared():
    events = build([ev("Sorry, canceled again... pls pencil in 11/12"),
                    ev("Careers Panel", venue="Sign in to download the location")], 30, NOW)

    assert [(e.title, e.venue) for e in events] == [("Careers Panel", None)]


def test_links_that_are_not_web_pages_never_reach_the_site():
    events = build([
        ev("Script link", url="javascript:alert(1)"),
        ev("Odd image", image="data:image/svg+xml,<svg onload=alert(1)>",
           listings=[{"source": "feeds", "url": "javascript:x"}, {"source": "luma", "url": "https://lu.ma/a"}]),
    ], 30, NOW)

    assert [e.title for e in events] == ["Odd image"]
    assert events[0].image is None
    assert "javascript:x" not in [x["url"] for x in events[0].listings]


@pytest.mark.parametrize(("description", "expected"), [
    ("Doors at 9. 21+ with valid ID.", ["21+"]),
    ("Open to the public, no RSVP needed.", ["Open to everyone", "No RSVP needed"]),
    ("Bring your Cal ID to get in.", ["Bring your Cal ID"]),
    ("For Cal students only. Registration is required: sign up at the link.",
     ["Registration required", "Berkeley students only"]),
    ("Members only. Seating is first come, first served.", ["Members only", "First come, first served"]),
    ("A talk about rust.", []),
])
def test_description_wording_says_how_to_get_in(description, expected):
    [e] = build([ev(source="feeds", description=description)], 30, NOW)

    assert e.access == expected


def test_platform_rsvp_is_not_contradicted_by_drop_in_wording():
    [e] = build([ev(access=["RSVP on Luma"], description="Drop in anytime!")], 30, NOW)

    assert e.access == ["RSVP on Luma"]


def test_merged_event_keeps_entry_details_from_every_listing():
    luma = ev("Hike to the Big C", url="https://luma.com/bigc", access=["RSVP on Luma"])
    club = ev("Hike to the Big C", url="https://calhiking.test/bigc", source="feeds",
              description="Members only.")

    [merged] = build([club, luma], 30, NOW)

    assert merged.access == ["RSVP on Luma", "Members only"]


@pytest.mark.parametrize("title, is_arts", [
    ("Off the Record: Operators Breakfast", False),
    ("Self-Improving Software Workshop", False),
    ("Self-improvement workshop: habits that stick", False),
    ("Self-Improv Club weekly check-in", False),
    ("Improve your public speaking", False),
    ("Founder dinner, attendance capped at 40", False),
    ("Orchestrating agents in production", False),
    ("Exhibitor booths open at the career fair", False),
    ("Orchestra concert and photo exhibition", True),
    ("Opera night at Hertz Hall", True),
    ("Improv show: Jericho!", True),
    ("Salsa dancing for beginners", True),
])
def test_arts_and_music_matches_whole_words_only(title, is_arts):
    [e] = build([ev(title)], 30, NOW)

    assert ("Arts & Music" in e.tags) is is_arts


@pytest.mark.parametrize("raw, clean", [
    ("Authentic Leadership in the Age of AI | San Francisco, CA | Nov 17th, 2026",
     "Authentic Leadership in the Age of AI"),
    ("Founders Dinner | Nov 20", "Founders Dinner"),
    ("Rust | Go | Zig night", "Rust | Go | Zig night"),
])
def test_city_and_date_tails_are_cut_from_titles(raw, clean):
    [e] = build([ev(raw)], 30, NOW)
    assert e.title == clean


def test_a_description_that_is_only_a_link_is_dropped():
    [e] = build([ev("Run club", description="Member Login: www.members.marinarunclub.com")], 30, NOW)
    assert e.description == ""


# Listings from 2026-12 that one source titled its own way: the organizer, the venue and the
# time agree, and so do enough words, or one listing's text names the other.
JACOBS_LUMA = {"title": "Jacobs Institute 2026 Winter Design Showcase", "source": "luma",
                   "host": "Jacobs Institute for Design Innovation",
                   "venue": "Jacobs Institute for Design Innovation", "url": "https://luma.com/vgqsjfib",
                   "end": SIX_PM + timedelta(hours=29, minutes=30)}
JACOBS_POST = {"title": "Jacobs Showcase", "source": "instagram", "host": "Jacobs Institute",
                   "url": "https://www.instagram.com/p/DgizwRykrza/"}
JACOBS_POST_2 = {"title": "Jacobs Design Showcase", "source": "instagram", "host": "Jacobs Institute",
                     "venue": "Jacobs Hall", "url": "https://www.instagram.com/p/DgbZBfyG6Ok/"}
MTM_CAMPUS = {"title": "MTM 2026 Capstone Showcase", "source": "berkeley_calendar",
                  "host": "Master of Translational Medicine", "venue": "Stanley Hall, University Drive",
                  "end": SIX_PM + timedelta(hours=2)}
MTM_BEGIN = {"title": "Master of Translational Medicine Winter Capstone Showcase",
                 "source": "feeds", "host": "BEGIN (Berkeley innovation & entrepreneurship)",
                 "venue": "Stanley Hall", "end": SIX_PM + timedelta(hours=2)}
QARC_FEED = {"title": "QARC QTBIPOC Community Dinner", "source": "feeds",
                 "host": "Queer Alliance & Resource Center", "end": SIX_PM + timedelta(hours=2),
                 "venue": "Queer Alliance Resource Center (QARC), Hearst Field Annex"}
QARC_POST = {"title": "Queer Alliance Resource Center (QARC) event", "source": "instagram",
                 "host": "Queer Alliance Resource Center (QARC)", "venue": "QARC",
                 "end": SIX_PM + timedelta(hours=2)}
MDES_LUMA = {"title": "Berkeley Master of Design 2026 Graduate Exhibition", "source": "luma",
                 "host": "Berkeley Master of Design (MDes)", "url": "https://luma.com/jcpuc3tp",
                 "venue": "Jacobs Institute for Design Innovation"}
MDES_POST = {"title": "50 Designers, 2 Floors, 1 Night", "source": "instagram", "host": "berkeleymdes",
                 "venue": "Jacobs Hall", "url": "https://www.instagram.com/p/DgflgbjBa2a/",
                 "description": "50 Designers, 2 Floors, 1 Night ✨ The 2026 Berkeley Master of "
                             "Design Graduate Exhibition is Friday, December 11th, from 4–7 PM."}


@pytest.mark.parametrize("listings", [
    [JACOBS_LUMA, JACOBS_POST, JACOBS_POST_2],
    [JACOBS_POST, JACOBS_POST_2, JACOBS_LUMA],
    [MTM_CAMPUS, MTM_BEGIN],
    [QARC_FEED, QARC_POST],
    [MDES_POST, MDES_LUMA],
], ids=["jacobs", "jacobs-posts-first", "mtm", "qarc", "mdes"])
def test_one_event_titled_differently_by_each_source_is_merged(listings):
    events = build([ev(start=SIX_PM, **kw) for kw in listings], 30, NOW)

    assert len(events) == 1


def test_same_slot_events_by_different_hosts_or_at_different_venues_stay_separate():
    events = [
        ev("Holiday Party", SIX_PM, source="instagram", host="Berkeley Institute",
           venue="Berkeley Institute, 2134 Allston Way", url="https://www.instagram.com/p/Dgaz"),
        ev("Holiday Party", SIX_PM, source="luma", host="Scenic Routes Events",
           venue="Scenic Routes Community Bicycle Center", url="https://luma.com/tghtrm48"),
        ev("Teen Hangout @Claremont", SIX_PM, source="feeds", host="Berkeley Public Library",
           venue="Claremont Branch"),
        ev("Teen Hangout @North", SIX_PM, source="instagram", host="Berkeley Public Library",
           venue="North Branch"),
    ]

    assert len(build(events, 30, NOW)) == 4


def test_a_source_reached_through_a_link_is_named_once():
    # links.resolve marks a fetched Luma event as also seen on the page that linked to it.
    luma = ev("Model Genealogy Hackathon", SIX_PM, also_on=["aisafety"],
              url="https://luma.com/genealogy")
    listing = ev("Model Genealogy Hackathon", SIX_PM, source="aisafety",
                 url="https://llmgenealogy.com/")

    [merged] = build([luma, listing], 30, NOW)

    assert merged.also_on == ["aisafety"]


def test_an_address_and_a_venue_name_are_not_two_places():
    campus = ev("Gallery Tour | Nancy Lee Katz: A Private Pantheon", SIX_PM,
                source="berkeley_calendar", venue="2121 Allston Way, Berkeley, CA")
    magnes = ev("Gallery Tour | Nancy Lee Katz: A Private Pantheon", SIX_PM, source="feeds",
                venue="Magnes Collection of Jewish Art and Life", url="https://magnes.test/tour")

    assert len(build([campus, magnes], 30, NOW)) == 1

