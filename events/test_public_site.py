"""Week 2: the public website and event discovery."""
import tempfile
from datetime import timedelta
from pathlib import Path

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from registrations.services import book, cancel_booking
from venues.models import Venue

from .factories import (
    PASSWORD,
    make_category,
    make_event,
    make_organizer,
    make_public_event,
    make_venue,
)
from .models import Event, EventStatus, EventType, ReviewStatus


class PublicSiteCase(TestCase):
    def setUp(self):
        self.organizer = make_organizer()
        self.category = make_category("Music")
        self.venue = make_venue("Town Hall")

    def event_pages(self):
        """Every page that lists events."""
        return [
            reverse("core:home"),
            reverse("events:explore"),
            reverse("categories:detail", args=[self.category.slug]),
            reverse("venues:detail", args=[self.venue.pk]),
            reverse("organizers:public", args=[self.organizer.pk]),
        ]


class PageTests(PublicSiteCase):
    def test_every_public_page_opens_with_its_own_title(self):
        event = make_public_event(self.organizer)
        pages = {
            reverse("core:home"): "EventEase | Discover and manage events",
            reverse("core:about"): "About us | EventEase",
            reverse("core:contact"): "Contact us | EventEase",
            reverse("events:explore"): "Explore events | EventEase",
            reverse("events:detail", args=[event.slug]): "Sample Night | EventEase",
            reverse("categories:list"): "Event categories | EventEase",
            reverse("categories:detail", args=["music"]): "Music events | EventEase",
            reverse("venues:list"): "Venues | EventEase",
            reverse("venues:detail", args=[self.venue.pk]): "Town Hall, Sample City | EventEase",
            reverse("organizers:list"): "Organizers | EventEase",
            reverse("organizers:public", args=[self.organizer.pk]): "org events | EventEase",
        }
        for url, title in pages.items():
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), f"<title>{title}</title>", html=True)

    def test_navigation_links_to_each_section(self):
        home = self.client.get(reverse("core:home"))
        for name in ("core:about", "events:explore", "categories:list", "venues:list",
                     "organizers:list", "core:contact"):
            self.assertContains(home, f'href="{reverse(name)}"')

    def test_unknown_and_unavailable_addresses_are_not_found(self):
        closed = make_category("Closed", is_active=False)
        waiting = make_organizer("waiting", approval="pending")
        for url in (
            reverse("events:detail", args=["no-such-event"]),
            reverse("categories:detail", args=["no-such-category"]),
            reverse("categories:detail", args=[closed.slug]),
            reverse("venues:detail", args=[999999]),
            reverse("organizers:public", args=[999999]),
            reverse("organizers:public", args=[waiting.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_pages_without_data_say_so(self):
        for url, message in (
            (reverse("core:home"), "No upcoming events yet"),
            (reverse("categories:detail", args=["music"]), "Nothing is scheduled in this category"),
            (reverse("venues:detail", args=[self.venue.pk]), "Nothing is scheduled at this venue"),
            (reverse("organizers:public", args=[self.organizer.pk]), "No upcoming events"),
        ):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), message)
        Venue.objects.all().delete()
        self.assertContains(self.client.get(reverse("venues:list")), "No venues yet")
        self.organizer.delete()
        self.assertContains(self.client.get(reverse("organizers:list")), "No organizers yet")


class PublishedOnlyTests(PublicSiteCase):
    def test_only_approved_and_published_events_are_listed_or_opened(self):
        shown = make_public_event(self.organizer, title="Shown to all")
        hidden = [
            make_event(self.organizer, title="Hidden draft"),
            make_event(self.organizer, title="Hidden pending",
                       approval_status=ReviewStatus.PENDING),
            make_event(self.organizer, title="Hidden rejected",
                       approval_status=ReviewStatus.REJECTED),
            make_event(self.organizer, title="Hidden unpublished",
                       approval_status=ReviewStatus.APPROVED),
            make_event(self.organizer, title="Hidden cancelled", status=EventStatus.CANCELLED,
                       approval_status=ReviewStatus.APPROVED),
            make_public_event(make_organizer("waiting", approval="pending"),
                              title="Hidden organizer"),
        ]
        for url in self.event_pages():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, shown.title)
                for event in hidden:
                    self.assertNotContains(response, event.title)
        for event in hidden:
            url = reverse("events:detail", args=[event.slug])
            self.assertEqual(self.client.get(url).status_code, 404, event.title)

    def test_counts_on_cards_include_only_visible_events(self):
        make_public_event(self.organizer)
        make_event(self.organizer, title="Draft")
        venues = self.client.get(reverse("venues:list")).context["page"]
        organizers = self.client.get(reverse("organizers:list")).context["page"]
        self.assertEqual([venue.event_count for venue in venues], [1])
        self.assertEqual([organizer.event_count for organizer in organizers], [1])

    def test_an_online_event_is_not_listed_at_a_venue(self):
        make_public_event(self.organizer, title="Stream only", event_type=EventType.ONLINE)
        response = self.client.get(reverse("venues:detail", args=[self.venue.pk]))
        self.assertNotContains(response, "Stream only")


class EventCardTests(PublicSiteCase):
    def label(self):
        response = self.client.get(reverse("events:explore"))
        return response.context["page"][0].availability[0]

    def test_card_shows_its_details_and_a_button(self):
        event = make_public_event(self.organizer)
        response = self.client.get(reverse("events:explore"))
        local = timezone.localtime(event.start_date)
        for text in ("Sample Night", "Music", "Town Hall, Sample City", f"{local.day} ",
                     "100 places left", "View details"):
            self.assertContains(response, text)
        self.assertContains(response, reverse("events:detail", args=[event.slug]), count=2)

    def test_availability_follows_bookings_and_the_registration_window(self):
        event = make_public_event(self.organizer, capacity=12)
        visitor = User.objects.create_user("vi", "vi@example.com", PASSWORD)
        other = User.objects.create_user("other", "other@example.com", PASSWORD)
        self.assertEqual(self.label(), "12 places left")

        booking = book(visitor, event.pk, 10, event.ticket_price * 10)
        self.assertEqual(self.label(), "Only 2 places left")
        book(other, event.pk, 2, event.ticket_price * 2)
        self.assertEqual(self.label(), "Sold out")
        cancel_booking(booking.pk, visitor)  # cancelled places are free again
        self.assertEqual(self.label(), "Only 10 places left")

        now = timezone.now()
        Event.objects.filter(pk=event.pk).update(registration_start=now + timedelta(days=1))
        self.assertTrue(self.label().startswith("Registration opens "))
        Event.objects.filter(pk=event.pk).update(
            registration_start=now - timedelta(days=2), registration_end=now - timedelta(days=1)
        )
        self.assertEqual(self.label(), "Registration closed")

    def test_listing_more_events_does_not_cost_more_queries(self):
        def counts():
            result = []
            for url in [*self.event_pages(), reverse("venues:list"), reverse("organizers:list")]:
                with CaptureQueriesContext(connection) as queries:
                    self.client.get(url)
                result.append(len(queries))
            return result

        make_public_event(self.organizer, is_featured=True)
        one = counts()
        for number in range(5):
            make_public_event(self.organizer, title=f"Extra {number}", is_featured=True)
        self.assertEqual(counts(), one)


class PictureTests(PublicSiteCase):
    """A missing file must not leave a broken image on the page."""

    def test_missing_files_fall_back_to_the_placeholder(self):
        event = make_public_event(self.organizer)
        Event.objects.filter(pk=event.pk).update(banner="events/gone-banner.jpg")
        Venue.objects.filter(pk=self.venue.pk).update(image="venues/gone-venue.jpg")
        type(self.category).objects.filter(pk=self.category.pk).update(
            image="categories/gone-category.jpg"
        )
        type(self.organizer).objects.filter(pk=self.organizer.pk).update(
            logo="profiles/gone-logo.jpg"
        )
        urls = [
            *self.event_pages(),
            reverse("events:detail", args=[event.slug]),
            reverse("categories:list"),
            reverse("venues:list"),
            reverse("organizers:list"),
        ]
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            for url in urls:
                with self.subTest(url=url):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 200)
                    self.assertNotContains(response, "gone-")

    def test_a_picture_that_exists_is_shown(self):
        event = make_public_event(self.organizer)
        Event.objects.filter(pk=event.pk).update(banner="events/here.jpg")
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            (Path(folder) / "events").mkdir()
            (Path(folder) / "events" / "here.jpg").write_bytes(b"picture")
            response = self.client.get(reverse("events:explore"))
        self.assertContains(response, 'src="/media/events/here.jpg"')


class ContactValidationTests(TestCase):
    def test_an_incomplete_message_is_explained_and_not_saved(self):
        response = self.client.post(reverse("core:contact"), {"email": "not-an-address"})
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors
        self.assertIn("email", errors)
        self.assertIn("name", errors)
        self.assertIn("message", errors)
