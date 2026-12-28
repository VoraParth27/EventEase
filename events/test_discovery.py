"""Phase 4: search, filters, sorting, pagination and event detail pages."""
from datetime import datetime, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from venues.models import Venue

from .factories import make_category, make_event, make_organizer, make_public_event, make_venue
from .models import EventStatus, EventType, ReviewStatus

URL = "events:explore"


def moment(days: int, hour: int = 18):
    """A local time on a day counted from today."""
    day = timezone.localdate() + timedelta(days=days)
    return timezone.make_aware(datetime(day.year, day.month, day.day, hour))


def timed(start_days: int, end_days: int | None = None) -> dict:
    end = moment(start_days if end_days is None else end_days, 21)
    return {
        "start_date": moment(start_days),
        "end_date": end,
        "registration_start": moment(min(start_days, 0) - 1),
        "registration_end": moment(start_days, 12),
    }


class ExploreTests(TestCase):
    def setUp(self):
        self.organizer = make_organizer()
        self.music = make_category("Music")
        self.tech = make_category("Technology")
        self.hall = make_venue("Hall")
        self.lab = Venue.objects.create(
            name="Lab", address="2 Road", city="Surat", state="Gujarat",
            postal_code="1", capacity=500,
        )
        self.jazz = make_public_event(
            self.organizer, title="Jazz Night", category=self.music, venue=self.hall,
            **timed(10),
        )
        self.summit = make_public_event(
            self.organizer, title="Cloud Summit", category=self.tech, venue=self.lab,
            event_type=EventType.HYBRID, **timed(5, 7),
        )
        self.webinar = make_public_event(
            self.organizer, title="Jazz Theory Online", category=self.music,
            event_type=EventType.ONLINE, **timed(20),
        )

    def titles(self, **params):
        response = self.client.get(reverse(URL), params)
        self.assertEqual(response.status_code, 200)
        return [event.title for event in response.context["page"]]

    def test_default_order_is_soonest_first_and_newest_is_optional(self):
        self.assertEqual(self.titles(), ["Cloud Summit", "Jazz Night", "Jazz Theory Online"])
        self.assertEqual(
            self.titles(sort="newest"), ["Jazz Theory Online", "Cloud Summit", "Jazz Night"]
        )

    def test_each_filter(self):
        day = lambda days: (timezone.localdate() + timedelta(days=days)).isoformat()
        cases = [
            ({"q": "jAzZ"}, ["Jazz Night", "Jazz Theory Online"]),
            ({"category": self.tech.slug}, ["Cloud Summit"]),
            ({"city": "Surat"}, ["Cloud Summit"]),
            ({"type": "online"}, ["Jazz Theory Online"]),
            ({"date": day(10)}, ["Jazz Night"]),
            ({"date": day(6)}, ["Cloud Summit"]),  # middle day of a three-day event
            ({"date": day(8)}, []),
            ({"q": "jazz", "type": "in_person"}, ["Jazz Night"]),
        ]
        for params, expected in cases:
            with self.subTest(params=params):
                self.assertEqual(self.titles(**params), expected)

    def test_city_filter_leaves_out_online_events(self):
        # The test factory gives the online event a venue, as old data could.
        self.assertNotIn("Jazz Theory Online", self.titles(city=self.hall.city))

    def test_city_is_listed_once_whatever_its_capitals(self):
        Venue.objects.create(
            name="Annex", address="3 Road", city="SURAT", state="Gujarat",
            postal_code="1", capacity=10,
        )
        form = self.client.get(reverse(URL)).context["form"]
        cities = [value.casefold() for value, _label in form.fields["city"].choices if value]
        self.assertEqual(cities.count("surat"), 1)

    def test_invalid_values_show_an_error_and_never_crash(self):
        cases = [
            {"date": "not-a-date"},
            {"date": "9999-12-31"},
            {"date": "0001-01-01"},
            {"category": "no-such-category"},
            {"city": "Atlantis"},
            {"type": "space"},
            {"sort": "drop table"},
            {"q": "x" * 101},
            {"q": "a\x00b"},
        ]
        for params in cases:
            with self.subTest(params=params):
                response = self.client.get(reverse(URL), params)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
        self.assertEqual(len(self.titles(page="abc")), 3)
        self.assertEqual(len(self.titles(page="999")), 3)

    def test_valid_filters_still_apply_next_to_an_invalid_one(self):
        self.assertEqual(self.titles(q="summit", date="nonsense"), ["Cloud Summit"])

    def test_pagination_keeps_the_filters(self):
        for number in range(12):
            make_public_event(
                self.organizer, title=f"Gig {number:02}", category=self.music, **timed(30 + number)
            )
        response = self.client.get(reverse(URL), {"q": "gig"})
        self.assertEqual(len(response.context["page"]), 9)
        self.assertContains(response, 'href="?q=gig&amp;page=2"')
        self.assertEqual(len(self.titles(q="gig", page=2)), 3)

    def test_hidden_and_finished_events_are_never_listed(self):
        make_event(self.organizer, title="Secret draft")
        make_public_event(self.organizer, title="Secret pending",
                          approval_status=ReviewStatus.PENDING)
        make_public_event(self.organizer, title="Secret cancelled", status=EventStatus.CANCELLED)
        make_public_event(self.organizer, title="Secret past", **timed(-5))
        self.assertEqual(self.titles(q="secret"), [])

    def test_result_count_wording(self):
        one = self.client.get(reverse(URL), {"q": "summit"}).content.decode()
        two = self.client.get(reverse(URL), {"q": "jazz"}).content.decode()
        self.assertIn("event matches your search", one)
        self.assertIn("events match your search", two)

    def test_empty_messages(self):
        self.assertContains(self.client.get(reverse(URL), {"q": "zzz"}), "No events match")

    def test_only_get_is_allowed(self):
        self.assertEqual(self.client.post(reverse(URL)).status_code, 405)


class DetailTests(TestCase):
    def setUp(self):
        self.organizer = make_organizer()

    def open(self, event):
        return self.client.get(reverse("events:detail", args=[event.slug]))

    def test_shows_event_venue_and_organizer(self):
        event = make_public_event(self.organizer)
        response = self.open(event)
        for text in ("Sample Night", "An evening of sample things.", "Town Hall", "1 Sample Road",
                     "org events", "₹250.00", "100 of 100 places left", "Open until"):
            self.assertContains(response, text)

    def test_hidden_events_and_unknown_addresses_give_404(self):
        for extra in (
            {},
            {"status": EventStatus.PUBLISHED, "approval_status": ReviewStatus.PENDING},
            {"status": EventStatus.CANCELLED, "approval_status": ReviewStatus.APPROVED},
        ):
            with self.subTest(extra=extra):
                self.assertEqual(self.open(make_event(self.organizer, **extra)).status_code, 404)
        self.assertEqual(self.client.get("/events/details/nothing-here/").status_code, 404)

    def test_registration_window_wording(self):
        later = make_public_event(self.organizer, registration_start=moment(2),
                                  registration_end=moment(3))
        self.assertContains(self.open(later), "Opens ")
        closed = make_public_event(self.organizer, registration_start=moment(-9),
                                   registration_end=moment(-2))
        self.assertContains(self.open(closed), "Closed")
        self.assertNotContains(self.open(closed), "Log in to book")

    def test_finished_event_stays_readable(self):
        event = make_public_event(
            self.organizer, start_date=moment(-3), end_date=moment(-2),
            registration_start=moment(-9), registration_end=moment(-4),
        )
        self.assertContains(self.open(event), "This event has ended.")

    def test_online_event_shows_no_venue_address(self):
        event = make_public_event(self.organizer, event_type=EventType.ONLINE)
        response = self.open(event)
        self.assertContains(response, "This is an online event.")
        self.assertNotContains(response, "1 Sample Road")

    def test_gujarati_title_keeps_its_vowel_signs_in_the_address(self):
        event = make_public_event(self.organizer, title="નવરાત્રિ મહોત્સવ")
        self.assertEqual(event.slug, "નવરાત્રિ-મહોત્સવ")
        self.assertEqual(self.open(event).status_code, 200)

    def test_titles_that_look_like_other_routes_or_are_only_symbols(self):
        self.assertEqual(self.open(make_public_event(self.organizer, title="manage")).status_code, 200)
        self.assertEqual(make_public_event(self.organizer, title="❤️ !!!").slug, "event")

    def test_owner_gets_a_link_to_the_public_page_only_when_public(self):
        self.client.force_login(self.organizer.user)
        draft = make_event(self.organizer, title="Draft one")
        live = make_public_event(self.organizer)
        for event, shown in ((draft, False), (live, True)):
            response = self.client.get(reverse("events:manage", args=[event.pk]))
            self.assertEqual("View public page" in response.content.decode(), shown)

    def test_cards_and_homepage_link_to_the_new_pages(self):
        event = make_public_event(self.organizer)
        home = self.client.get(reverse("core:home"))
        self.assertContains(home, reverse("events:detail", args=[event.slug]))
        self.assertContains(home, f'action="{reverse(URL)}"')
        self.assertContains(home, reverse("categories:detail", args=["music"]))
