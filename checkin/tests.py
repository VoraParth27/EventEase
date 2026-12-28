"""Phase 7: door rules, lookups, duplicate entry, permissions."""
import threading
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role, User
from events import services as event_services
from events.factories import PASSWORD, make_organizer, make_public_event
from events.models import Event, EventStatus, ReviewStatus
from registrations import services as booking_services
from tickets.models import Ticket, TicketStatus

from . import services
from .models import CheckIn, CheckInStatus


def make_visitor(name, **extra) -> User:
    return User.objects.create_user(name, f"{name}@example.com", PASSWORD, **extra)


def book(visitor, event, quantity=1):
    return booking_services.book(visitor, event.pk, quantity, event.ticket_price * quantity)


def event_starting_in(organizer, hours, **extra):
    now = timezone.now()
    return make_public_event(
        organizer,
        start_date=now + timedelta(hours=hours),
        end_date=now + timedelta(hours=hours + 3),
        registration_start=now - timedelta(days=2),
        registration_end=now + timedelta(hours=hours),
        **extra,
    )


class DoorBase(TestCase):
    def setUp(self):
        self.organizer = make_organizer()
        self.staff = self.organizer.user
        self.event = event_starting_in(self.organizer, 2, ticket_price=Decimal("0"))
        self.visitor = make_visitor("asha", first_name="Asha", last_name="Patel")
        self.booking = book(self.visitor, self.event, 2)
        self.ticket, self.second = self.booking.tickets.all()

    def admit(self, ticket=None, event=None, staff=None, confirmed=False):
        ticket = ticket or self.ticket
        return services.admit(ticket.pk, (event or self.event).pk, staff or self.staff, confirmed)


class AdmitRuleTests(DoorBase):
    def test_admitting_records_who_and_when(self):
        before = timezone.now()
        entry = self.admit()
        self.ticket.refresh_from_db()
        self.assertEqual(entry.checked_in_by, self.staff)
        self.assertEqual(entry.event, self.event)
        self.assertEqual(entry.status, CheckInStatus.ADMITTED)
        self.assertGreaterEqual(entry.checkin_time, before)
        self.assertEqual(self.ticket.ticket_status, TicketStatus.USED)
        self.assertEqual(self.ticket.state[0], "Checked in")

    def test_a_ticket_gets_in_only_once(self):
        self.admit()
        with self.assertRaisesMessage(services.CheckInRefused, "Already checked in"):
            self.admit()
        self.assertEqual(CheckIn.objects.count(), 1)
        self.admit(self.second)  # the other place on the booking is still good

    def test_the_database_also_refuses_a_second_entry(self):
        self.admit()
        with self.assertRaises(IntegrityError), transaction.atomic():
            CheckIn.objects.create(
                ticket=self.ticket, event=self.event, checked_in_by=self.staff,
                status=CheckInStatus.ADMITTED,
            )

    def test_unpaid_needs_confirmation(self):
        paid = event_starting_in(self.organizer, 3, title="Paid")
        ticket = book(make_visitor("ben"), paid).tickets.get()
        with self.assertRaises(services.UnpaidNotConfirmed):
            self.admit(ticket, paid)
        self.assertFalse(CheckIn.objects.exists())
        self.assertEqual(self.admit(ticket, paid, confirmed=True).status, CheckInStatus.ADMITTED_UNPAID)

    def test_wrong_event(self):
        other = event_starting_in(self.organizer, 3, title="Other")
        with self.assertRaisesMessage(services.CheckInRefused, "not for this event"):
            self.admit(event=other)

    def test_cancelled_ticket(self):
        booking_services.cancel_booking(self.booking.pk, self.visitor)
        with self.assertRaisesMessage(services.CheckInRefused, "cancelled"):
            self.admit()

    def test_cancelled_event(self):
        event_services.cancel(self.event)
        with self.assertRaisesMessage(services.CheckInRefused, "cancelled"):
            self.admit()

    def test_rejected_event_is_closed_but_re_review_is_not(self):
        Event.objects.filter(pk=self.event.pk).update(approval_status=ReviewStatus.PENDING)
        self.admit()
        event_services.reject_events(Event.objects.filter(pk=self.event.pk))
        with self.assertRaisesMessage(services.CheckInRefused, "not published"):
            self.admit(self.second)

    def test_door_opens_a_set_time_before_the_start(self):
        later = event_starting_in(self.organizer, 30, title="Later", ticket_price=Decimal("0"))
        ticket = book(make_visitor("cy"), later).tickets.get()
        with self.assertRaisesMessage(services.CheckInRefused, "Check-in opens on"):
            self.admit(ticket, later)
        with override_settings(CHECKIN_OPENS_HOURS_BEFORE=48):
            self.admit(ticket, later)

    def test_door_closes_when_the_event_ends(self):
        past = timezone.now() - timedelta(days=1)
        Event.objects.filter(pk=self.event.pk).update(
            registration_start=past - timedelta(days=2), registration_end=past - timedelta(hours=1),
            start_date=past, end_date=past + timedelta(hours=2),
        )
        with self.assertRaisesMessage(services.CheckInRefused, "has ended"):
            self.admit()

    def test_only_this_events_organizer_or_an_administrator(self):
        rival = make_organizer("rival").user
        for person in (rival, self.visitor):
            with self.subTest(person=person), self.assertRaises(services.CheckInRefused):
                self.admit(staff=person)
        self.assertFalse(CheckIn.objects.exists())
        boss = User.objects.create_user("boss", "boss@example.com", PASSWORD, role=Role.ADMIN)
        self.assertEqual(self.admit(staff=boss).checked_in_by, boss)

    def test_no_cancelling_after_someone_has_entered(self):
        # The door is open before the start, when cancelling was still allowed.
        self.assertTrue(self.booking.can_cancel)
        self.admit()
        with self.assertRaisesMessage(booking_services.BookingError, "no longer be cancelled"):
            booking_services.cancel_booking(self.booking.pk, self.visitor)


class LookupTests(DoorBase):
    def find(self, text, user=None):
        return services.find_tickets(self.event, text, user or self.staff)

    def test_scanned_code_number_reference_and_name(self):
        for text in (self.ticket.qr_payload, self.ticket.ticket_number.lower(), f"  {self.ticket.ticket_number} "):
            with self.subTest(text=text):
                self.assertEqual(self.find(text), [self.ticket])
        for text in (self.booking.registration_number, "asha patel", "PATEL", "asha@example.com"):
            with self.subTest(text=text):
                self.assertEqual(set(self.find(text)), {self.ticket, self.second})

    def test_forged_and_unknown_codes(self):
        for text, message in (
            ("EVENTEASE:made-up", "Not a valid EventEase ticket"),
            (f"EVENTEASE:{self.ticket.qr_code.swapcase()}", "Not a valid EventEase ticket"),
            ("TKT-2222222222", "No ticket has that number"),
            ("nobody here", "No ticket for this event"),
            ("a", "at least two"),
        ):
            with self.subTest(text=text), self.assertRaisesMessage(services.CheckInRefused, message):
                self.find(text)

    def test_another_organizers_tickets_reveal_nothing(self):
        rival = make_organizer("rival")
        secret = event_starting_in(rival, 3, title="Secret Show", ticket_price=Decimal("0"))
        theirs = book(make_visitor("zed"), secret).tickets.get()
        for text in (theirs.qr_payload, theirs.ticket_number, "zed", theirs.registration.registration_number):
            with self.subTest(text=text), self.assertRaises(services.CheckInRefused) as caught:
                self.find(text)
            self.assertNotIn("Secret", str(caught.exception))

    def test_own_other_event_is_named(self):
        other = event_starting_in(self.organizer, 3, title="Workshop", ticket_price=Decimal("0"))
        ticket = book(make_visitor("dee"), other).tickets.get()
        with self.assertRaisesMessage(services.CheckInRefused, "Workshop"):
            self.find(ticket.qr_payload)


class DoorPageTests(DoorBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)
        self.door = reverse("checkin:door", args=[self.event.pk])
        self.lookup = reverse("checkin:lookup", args=[self.event.pk])
        self.page = reverse("checkin:ticket", args=[self.event.pk, self.ticket.ticket_number])

    def test_scan_then_admit(self):
        response = self.client.post(self.lookup, {"q": self.ticket.qr_payload})
        self.assertRedirects(response, self.page)
        response = self.client.get(self.page)
        self.assertContains(response, "Valid ticket")
        self.assertContains(response, self.second.ticket_number)
        self.assertFalse(CheckIn.objects.exists())  # looking never admits
        response = self.client.post(self.page, follow=True)
        self.assertRedirects(response, self.door)
        self.assertContains(response, "Admitted: Asha Patel")
        self.assertContains(response, "1 / 2")
        response = self.client.get(self.page)
        self.assertContains(response, "Do not admit")
        self.assertContains(response, "Already checked in")
        self.assertNotContains(response, ">Admit</button>")

    def test_unpaid_warning_and_confirmation(self):
        paid = event_starting_in(self.organizer, 3, title="Paid")
        ticket = book(make_visitor("ben"), paid).tickets.get()
        url = reverse("checkin:ticket", args=[paid.pk, ticket.ticket_number])
        response = self.client.get(url)
        self.assertContains(response, "UNPAID")
        self.assertContains(response, 'name="unpaid_confirmed"')
        self.assertContains(self.client.post(url, follow=True), "Tick the box")
        self.assertFalse(CheckIn.objects.exists())
        response = self.client.post(url, {"unpaid_confirmed": "1"}, follow=True)
        self.assertContains(response, "Admitted, unpaid")

    def test_several_matches_and_no_match(self):
        response = self.client.post(self.lookup, {"q": "patel"})
        self.assertContains(response, "2 matching tickets")
        response = self.client.post(self.lookup, {"q": "EVENTEASE:forged"}, follow=True)
        self.assertRedirects(response, self.door)
        self.assertContains(response, "Not a valid EventEase ticket")

    def test_codes_are_only_accepted_by_post(self):
        self.assertEqual(self.client.get(self.lookup, {"q": "x"}).status_code, 405)

    def test_form_needs_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.staff)
        self.assertEqual(strict.post(self.page).status_code, 403)

    def test_who_may_open_the_door_pages(self):
        home = reverse("checkin:home")
        self.assertContains(self.client.get(home), self.event.title)

        rival = make_organizer("rival").user
        self.client.force_login(rival)
        self.assertNotContains(self.client.get(home), self.event.title)
        for url in (self.door, self.page):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(self.page).status_code, 404)
        self.assertEqual(self.client.post(self.lookup, {"q": "patel"}).status_code, 404)

        self.client.force_login(self.visitor)
        for url in (home, self.door, self.page):
            self.assertEqual(self.client.get(url).status_code, 403)

        boss = User.objects.create_user("boss", "boss@example.com", PASSWORD, role=Role.ADMIN)
        self.client.force_login(boss)
        self.assertContains(self.client.get(home), self.event.title)
        self.assertEqual(self.client.get(self.door).status_code, 200)

        self.client.logout()
        self.assertRedirects(self.client.get(home), f"{reverse('accounts:login')}?next={home}")
        self.assertFalse(CheckIn.objects.exists())

    def test_closed_door_has_no_camera(self):
        later = event_starting_in(self.organizer, 72, title="Later")
        response = self.client.get(reverse("checkin:door", args=[later.pk]))
        self.assertContains(response, "Check-in is closed")
        self.assertNotContains(response, "data-scan-start")
        self.assertContains(self.client.get(self.door), "data-scan-start")

    def test_drafts_without_bookings_are_not_listed(self):
        event_starting_in(self.organizer, 3, title="Unfinished", status=EventStatus.DRAFT)
        self.assertNotContains(self.client.get(reverse("checkin:home")), "Unfinished")

    def test_visitor_sees_that_the_ticket_was_used(self):
        self.admit()
        self.client.force_login(self.visitor)
        response = self.client.get(reverse("tickets:detail", args=[self.ticket.ticket_number]))
        self.assertContains(response, "used to enter")
        self.assertNotContains(response, "data:image/png")
        booking = self.client.get(
            reverse("registrations:detail", args=[self.booking.registration_number])
        )
        self.assertContains(booking, "can no longer be cancelled")
        self.assertNotContains(booking, "Cancel booking")

    def test_organizer_can_filter_checked_in_tickets(self):
        self.admit()
        url = reverse("tickets:organizer_list")
        for status, expected in (("used", self.ticket), ("valid", self.second)):
            page = self.client.get(url, {"status": status}).context["page"]
            self.assertEqual(list(page), [expected])


class SimultaneousEntryTests(TransactionTestCase):
    """Real transactions in separate threads, as at two doors at once."""

    def test_two_doors_cannot_admit_the_same_ticket(self):
        organizer = make_organizer()
        event = event_starting_in(organizer, 2, ticket_price=Decimal("0"))
        ticket = book(make_visitor("asha"), event).tickets.get()
        results = []
        start = threading.Barrier(10)

        def scan():
            try:
                start.wait()
                services.admit(ticket.pk, event.pk, organizer.user)
                results.append("admitted")
            except services.CheckInRefused:
                results.append("refused")
            except Exception as error:  # noqa: BLE001 - reported by the assertion below
                results.append(repr(error))
            finally:
                connection.close()

        threads = [threading.Thread(target=scan) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sorted(results), ["admitted"] + ["refused"] * 9)
        self.assertEqual(CheckIn.objects.count(), 1)
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).ticket_status, TicketStatus.USED)
