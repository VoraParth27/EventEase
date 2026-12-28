"""Phase 6: ticket creation, cancellation, QR codes, downloads and access control."""
import re
from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.contrib import admin
from fontTools.ttLib import TTFont
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role, User
from events import services as event_services
from events.factories import PASSWORD, make_organizer, make_public_event, make_venue
from events.models import Event, EventStatus
from registrations import services as booking_services
from registrations.models import BookingStatus, Registration

from . import pdf, services
from .models import Ticket, TicketStatus


def make_visitor(name="vi", **extra) -> User:
    return User.objects.create_user(name, f"{name}@example.com", PASSWORD, **extra)


def book(visitor, event, quantity=1):
    return booking_services.book(visitor, event.pk, quantity, event.ticket_price * quantity)


def end_event(event):
    """Move an event into the past without tripping the model's date rules."""
    past = timezone.now() - timedelta(days=30)
    Event.objects.filter(pk=event.pk).update(
        registration_start=past - timedelta(days=5),
        registration_end=past - timedelta(days=1),
        start_date=past,
        end_date=past + timedelta(hours=2),
    )


def page_count(data: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", data))


class TicketBase(TestCase):
    def setUp(self):
        self.organizer = make_organizer()
        self.event = make_public_event(self.organizer, capacity=20, venue=make_venue())
        self.visitor = make_visitor(first_name="Asha", last_name="Patel")


class TicketCreationTests(TicketBase):
    def test_one_ticket_per_place(self):
        booking = book(self.visitor, self.event, 3)
        tickets = list(booking.tickets.all())
        self.assertEqual(len(tickets), 3)
        for ticket in tickets:
            self.assertRegex(ticket.ticket_number, r"^TKT-[2-9A-HJKMNP-Z]{10}$")
            self.assertEqual(ticket.ticket_status, TicketStatus.VALID)
            self.assertIsNotNone(ticket.generated_at)
        self.assertEqual(len({ticket.qr_code for ticket in tickets}), 3)

    def test_booking_is_not_saved_if_tickets_cannot_be_made(self):
        with mock.patch.object(services, "issue", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                book(self.visitor, self.event, 2)
        self.assertFalse(Registration.objects.exists())
        self.assertEqual(self.event.seats_left, 20)

    def test_issuing_twice_adds_nothing(self):
        booking = book(self.visitor, self.event, 2)
        self.assertEqual(services.issue(booking), [])
        self.assertEqual(booking.tickets.count(), 2)

    def test_qr_code_holds_a_reference_and_nothing_personal(self):
        ticket = book(self.visitor, self.event).tickets.get()
        self.assertEqual(ticket.qr_payload, f"EVENTEASE:{ticket.qr_code}")
        self.assertGreaterEqual(len(ticket.qr_code), 32)
        for private in ("Asha", "Patel", "vi@example.com", ticket.ticket_number):
            self.assertNotIn(private, ticket.qr_payload)

    def test_paid_is_marked_unpaid_and_free_is_not(self):
        paid = book(self.visitor, self.event).tickets.get()
        free_event = make_public_event(self.organizer, title="Free", ticket_price=Decimal("0"))
        free = book(self.visitor, free_event).tickets.get()
        self.assertTrue(paid.is_unpaid)
        self.assertFalse(free.is_unpaid)


class TicketCancellationTests(TicketBase):
    def setUp(self):
        super().setUp()
        self.booking = book(self.visitor, self.event, 2)

    def assert_all_cancelled(self):
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.booking_status, BookingStatus.CANCELLED)
        statuses = set(self.booking.tickets.values_list("ticket_status", flat=True))
        self.assertEqual(statuses, {TicketStatus.CANCELLED})

    def test_cancelling_the_booking(self):
        other = book(make_visitor("other"), self.event)
        booking_services.cancel_booking(self.booking.pk, self.visitor)
        self.assert_all_cancelled()
        self.assertEqual(other.tickets.get().ticket_status, TicketStatus.VALID)

    def test_organizer_cancelling_the_event(self):
        event_services.cancel(self.event)
        self.assert_all_cancelled()

    def test_django_admin_cancelling_the_event(self):
        self.event.status = EventStatus.CANCELLED
        request = RequestFactory().post("/")
        admin.site._registry[Event].save_model(request, self.event, form=None, change=True)
        self.assert_all_cancelled()

    def test_admin_bulk_cancel(self):
        booking_services.cancel_all(Registration.objects.filter(pk=self.booking.pk))
        self.assert_all_cancelled()

    def test_booking_again_gives_new_tickets(self):
        booking_services.cancel_booking(self.booking.pk, self.visitor)
        again = book(self.visitor, self.event)
        self.assertEqual(again.tickets.get().ticket_status, TicketStatus.VALID)
        self.assertEqual(Ticket.objects.count(), 3)


class VisitorTicketPageTests(TicketBase):
    def setUp(self):
        super().setUp()
        self.booking = book(self.visitor, self.event, 2)
        self.ticket = self.booking.tickets.first()
        self.page = reverse("tickets:detail", args=[self.ticket.ticket_number])
        self.pdf = reverse("tickets:pdf", args=[self.ticket.ticket_number])
        self.all_pdf = reverse("tickets:booking_pdf", args=[self.booking.registration_number])
        self.client.force_login(self.visitor)

    def test_booking_page_lists_tickets(self):
        response = self.client.get(
            reverse("registrations:detail", args=[self.booking.registration_number])
        )
        for ticket in self.booking.tickets.all():
            self.assertContains(response, reverse("tickets:detail", args=[ticket.ticket_number]))
        self.assertContains(response, self.all_pdf)

    def test_ticket_page_shows_details_and_qr(self):
        response = self.client.get(self.page)
        for text in (
            self.event.title, "Asha Patel", "vi@example.com", self.booking.registration_number,
            self.ticket.ticket_number, "UNPAID", "data:image/png;base64,", self.pdf,
        ):
            self.assertContains(response, text)

    def test_download_one_and_all(self):
        for url, pages, name in (
            (self.pdf, 1, self.ticket.ticket_number),
            (self.all_pdf, 2, self.booking.registration_number),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response["Content-Type"], "application/pdf")
                self.assertEqual(
                    response["Content-Disposition"],
                    f'attachment; filename="eventease-{name}.pdf"',
                )
                self.assertTrue(response.content.startswith(b"%PDF"))
                self.assertEqual(page_count(response.content), pages)
                self.assertIn("no-store", response["Cache-Control"])

    def test_cancelled_ticket_has_no_code_or_download(self):
        booking_services.cancel_booking(self.booking.pk, self.visitor)
        response = self.client.get(self.page)
        self.assertContains(response, "cancelled and cannot be used")
        self.assertNotContains(response, "data:image/png")
        self.assertNotContains(response, self.pdf)
        self.assertRedirects(self.client.get(self.pdf), self.page)
        booking_page = reverse("registrations:detail", args=[self.booking.registration_number])
        self.assertRedirects(self.client.get(self.all_pdf), booking_page)

    def test_cancelled_event_says_so(self):
        event_services.cancel(self.event)
        response = self.client.get(self.page)
        self.assertContains(response, "The event was cancelled")
        self.assertNotContains(response, "data:image/png")

    def test_expired_ticket_has_no_code_or_download(self):
        end_event(self.event)
        response = self.client.get(self.page)
        self.assertContains(response, "Expired")
        self.assertNotContains(response, "data:image/png")
        self.assertRedirects(self.client.get(self.pdf), self.page)

    def test_other_people_cannot_see_or_download(self):
        self.client.force_login(make_visitor("stranger"))
        for url in (self.page, self.pdf, self.all_pdf):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_other_roles_and_guests(self):
        admin_user = User.objects.create_user("boss", "boss@example.com", PASSWORD, role=Role.ADMIN)
        for user in (self.organizer.user, admin_user):
            self.client.force_login(user)
            for url in (self.page, self.pdf, self.all_pdf):
                with self.subTest(user=user, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        for url in (self.page, self.pdf, self.all_pdf):
            self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_pdf_handles_gujarati_hindi_emoji_and_very_long_text(self):
        Event.objects.filter(pk=self.event.pk).update(title="નવરાત્રી · कवि सम्मेलन 🎉 <b>& more</b>")
        self.assertEqual(page_count(self.client.get(self.pdf).content), 1)
        Event.objects.filter(pk=self.event.pk).update(title="W" * 150)
        venue = self.event.venue
        venue.name, venue.address, venue.city = "N" * 120, "A " * 127, "C" * 80
        venue.save()
        self.assertEqual(page_count(self.client.get(self.all_pdf).content), 2)


class FontTests(TestCase):
    def test_hindi_is_never_drawn_with_the_main_font(self):
        """Otherwise Hindi next to English is printed with its vowels out of place."""
        for weight in ("Regular", "Bold"):
            main = TTFont(pdf.FONT_DIR / f"NotoSans-{weight}.ttf").getBestCmap()
            hindi = TTFont(pdf.FONT_DIR / f"NotoSansDevanagari-{weight}.ttf").getBestCmap()
            for letter in "हिन्दी कवि सम्मेलन १२३।".replace(" ", ""):
                with self.subTest(weight=weight, letter=letter):
                    self.assertNotIn(ord(letter), main)
                    self.assertIn(ord(letter), hindi)


class PdfTextTests(TestCase):
    def test_every_piece_of_text_is_drawn_with_a_font(self):
        """A line that starts in English after a Gujarati one once lost its first word."""
        document = pdf._new_document()
        document.set_compression(False)
        document.add_page()
        lines = ["નવરાત્રી and", "Annual हिन्दी 2027", "Hall 2, विज्ञान", "Priya Ἀθήνα", "Gala"]
        for style in ("B", ""):
            for text in lines * 2:
                pdf._line(document, text, size=14, style=style)
        stream = bytes(document.output()).split(b"stream\n", 1)[1].split(b"endstream")[0]
        # Follow the PDF's own rules: q saves the current font and Q restores it.
        font, saved, drawn = None, [], 0
        tokens = re.sub(rb"\((?:\\.|[^\\)])*\)", b"()", stream, flags=re.S).split()
        for token in tokens:
            if token == b"q":
                saved.append(font)
            elif token == b"Q":
                font = saved.pop()
            elif token == b"Tf":
                font = True
            elif token in (b"Tj", b"TJ"):
                drawn += 1
                self.assertTrue(font, f"text {drawn} is drawn before any font is chosen")
        self.assertGreater(drawn, 20)


class OrganizerTicketListTests(TicketBase):
    def setUp(self):
        super().setUp()
        self.url = reverse("tickets:organizer_list")
        self.mine = book(self.visitor, self.event).tickets.get()
        rival = make_organizer("rival")
        rival_event = make_public_event(rival, title="Rival Show")
        self.theirs = book(make_visitor("zed"), rival_event).tickets.get()
        self.client.force_login(self.organizer.user)

    def numbers(self, **query):
        response = self.client.get(self.url, query)
        return [ticket.ticket_number for ticket in response.context["page"]]

    def test_only_own_events_and_no_qr_codes(self):
        response = self.client.get(self.url)
        self.assertContains(response, self.mine.ticket_number)
        self.assertNotContains(response, self.theirs.ticket_number)
        self.assertNotContains(response, "Rival Show")
        self.assertNotContains(response, self.mine.qr_code)
        self.assertNotContains(response, "data:image/png")
        self.assertEqual(self.numbers(event=self.theirs.registration.event_id), [self.mine.ticket_number])

    def test_search(self):
        booking = self.mine.registration
        for term in (self.mine.ticket_number, booking.registration_number, "vi@example", "patel"):
            with self.subTest(term=term):
                self.assertEqual(self.numbers(q=term), [self.mine.ticket_number])
        self.assertEqual(self.numbers(q=self.theirs.ticket_number), [])

    def test_status_filter(self):
        second = book(make_visitor("two"), self.event).tickets.get()
        booking_services.cancel_booking(second.registration_id, second.registration.visitor)
        self.assertEqual(self.numbers(status="valid"), [self.mine.ticket_number])
        self.assertEqual(self.numbers(status="cancelled"), [second.ticket_number])
        self.assertEqual(self.numbers(status="expired"), [])
        end_event(self.event)
        self.assertEqual(self.numbers(status="expired"), [self.mine.ticket_number])
        self.assertEqual(self.numbers(status="valid"), [])

    def test_visitors_cannot_open_it(self):
        self.client.force_login(self.visitor)
        self.assertEqual(self.client.get(self.url).status_code, 403)


class EarlierBookingsMigrationTests(TicketBase):
    def run_migration(self):
        module = import_module("tickets.migrations.0002_tickets_for_earlier_bookings")
        module.issue_missing_tickets(apps, None)

    def old_booking(self, visitor, event, status=BookingStatus.RESERVED, quantity=2):
        """A booking as earlier versions saved it: no tickets."""
        return Registration.objects.create(
            event=event, visitor=visitor, number_of_tickets=quantity,
            total_amount=Decimal("500.00"), booking_status=status,
        )

    def test_active_bookings_get_tickets_once(self):
        active = self.old_booking(self.visitor, self.event)
        cancelled = self.old_booking(make_visitor("gone"), self.event, BookingStatus.CANCELLED)
        self.run_migration()
        self.run_migration()
        self.assertEqual(active.tickets.count(), 2)
        self.assertEqual(len(set(active.tickets.values_list("ticket_number", flat=True))), 2)
        self.assertEqual(cancelled.tickets.count(), 0)

    def test_bookings_left_on_a_cancelled_event_are_cancelled(self):
        stuck = self.old_booking(self.visitor, self.event)
        Event.objects.filter(pk=self.event.pk).update(status=EventStatus.CANCELLED)
        self.run_migration()
        stuck.refresh_from_db()
        self.assertEqual(stuck.booking_status, BookingStatus.CANCELLED)
        self.assertIsNotNone(stuck.cancelled_at)
        self.assertEqual(stuck.tickets.count(), 0)
