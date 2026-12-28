"""Phase 5: booking, capacity, cancellation, history and access control."""
import threading
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.db.models import Sum
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from events import services as event_services
from events.factories import PASSWORD, make_event, make_organizer, make_public_event
from events.models import Event, EventStatus, ReviewStatus

from . import services
from .models import BookingStatus, Registration


def make_visitor(name="vi") -> User:
    return User.objects.create_user(name, f"{name}@example.com", PASSWORD)


def book(visitor, event, quantity=1):
    return services.book(visitor, event.pk, quantity, event.ticket_price * quantity)


class BookingRuleTests(TestCase):
    def setUp(self):
        self.organizer = make_organizer()
        self.event = make_public_event(self.organizer, capacity=5)
        self.visitor = make_visitor()

    def test_paid_booking_is_reserved_and_unpaid(self):
        booking = book(self.visitor, self.event, 2)
        self.assertEqual(booking.booking_status, BookingStatus.RESERVED)
        self.assertEqual(booking.total_amount, Decimal("500.00"))
        self.assertRegex(booking.registration_number, r"^EE-[2-9A-HJKMNP-Z]{8}$")
        self.assertEqual(self.event.seats_left, 3)

    def test_free_booking_is_confirmed(self):
        free = make_public_event(self.organizer, ticket_price=Decimal("0"))
        self.assertEqual(book(self.visitor, free).booking_status, BookingStatus.CONFIRMED)

    def test_cannot_exceed_capacity(self):
        book(make_visitor("first"), self.event, 4)
        with self.assertRaisesMessage(services.BookingError, "Only 1 place left"):
            book(self.visitor, self.event, 2)
        book(self.visitor, self.event, 1)
        with self.assertRaisesMessage(services.BookingError, "sold out"):
            book(make_visitor("late"), self.event)
        self.assertEqual(self.event.seats_booked, 5)

    def test_quantity_limits(self):
        big = make_public_event(self.organizer, capacity=100)
        for quantity in (0, -1, 11):
            with self.subTest(quantity=quantity), self.assertRaises(services.BookingError):
                book(self.visitor, big, quantity)
        self.assertFalse(Registration.objects.exists())

    def test_one_active_booking_per_visitor_and_rebooking_after_cancel(self):
        first = book(self.visitor, self.event)
        with self.assertRaises(services.AlreadyBooked):
            book(self.visitor, self.event)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Registration.objects.create(
                event=self.event, visitor=self.visitor, number_of_tickets=1,
                booking_status=BookingStatus.CONFIRMED,
            )
        services.cancel_booking(first.pk, self.visitor)
        self.assertEqual(self.event.seats_left, 5)
        book(self.visitor, self.event, 2)
        self.assertEqual(Registration.objects.count(), 2)

    def test_refused_when_window_closed_event_hidden_or_wrong_role(self):
        now = timezone.now()
        closed = make_public_event(
            self.organizer, registration_start=now - timedelta(days=3),
            registration_end=now - timedelta(days=1),
        )
        early = make_public_event(self.organizer, registration_start=now + timedelta(days=1))
        draft = make_event(self.organizer)
        for event in (closed, early, draft):
            with self.assertRaises(services.BookingError):
                book(self.visitor, event)
        with self.assertRaisesMessage(services.BookingError, "Only visitor accounts"):
            book(self.organizer.user, self.event)
        self.assertFalse(Registration.objects.exists())

    def test_price_change_between_review_and_confirm_is_refused(self):
        with self.assertRaises(services.PriceChanged):
            services.book(self.visitor, self.event.pk, 1, Decimal("100"))

    def test_cannot_cancel_after_start_or_twice(self):
        booking = book(self.visitor, self.event)
        services.cancel_booking(booking.pk, self.visitor)
        with self.assertRaises(services.BookingError):
            services.cancel_booking(booking.pk, self.visitor)
        second = book(self.visitor, self.event)
        now = timezone.now()
        Event.objects.filter(pk=self.event.pk).update(
            start_date=now - timedelta(hours=1), end_date=now + timedelta(hours=1)
        )
        with self.assertRaises(services.BookingError):
            services.cancel_booking(second.pk, self.visitor)

    def test_cancelling_the_event_cancels_its_bookings(self):
        booking = book(self.visitor, self.event, 2)
        event_services.cancel(self.event)
        booking.refresh_from_db()
        self.assertEqual(booking.booking_status, BookingStatus.CANCELLED)
        self.assertIsNotNone(booking.cancelled_at)
        self.assertEqual(booking.state[0], "Event cancelled")

    def test_event_with_bookings_cannot_shrink_below_them_or_be_deleted(self):
        booking = book(self.visitor, self.event, 3)
        self.event.capacity = 2
        with self.assertRaisesMessage(Exception, "3 places are already booked"):
            self.event.full_clean()
        self.event.refresh_from_db()
        event_services.cancel(self.event)
        self.event.refresh_from_db()
        self.assertFalse(self.event.can_delete)
        self.client.force_login(self.organizer.user)
        self.client.post(reverse("events:delete", args=[self.event.pk]))
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.assertTrue(Registration.objects.filter(pk=booking.pk).exists())

    def test_rejected_event_with_bookings_can_still_be_cancelled(self):
        book(self.visitor, self.event)
        event_services.reject_events(Event.objects.all())
        self.event.refresh_from_db()
        self.assertEqual(
            (self.event.status, self.event.approval_status),
            (EventStatus.DRAFT, ReviewStatus.REJECTED),
        )
        self.assertTrue(self.event.can_cancel)


class BookingPageTests(TestCase):
    def setUp(self):
        self.organizer = make_organizer()
        self.event = make_public_event(self.organizer, capacity=20)
        self.visitor = make_visitor()
        self.url = reverse("registrations:book", args=[self.event.pk])
        self.client.force_login(self.visitor)

    def confirm(self, quantity=2, total="500.00", **extra):
        return self.client.post(self.url, {"quantity": quantity, "expected_total": total, **extra})

    def test_review_then_confirm(self):
        first = self.client.get(self.url)
        self.assertEqual(len(first.context["form"].fields["quantity"].choices), 10)
        review = self.client.get(self.url, {"quantity": 2})
        self.assertEqual(review.context["total"], Decimal("500.00"))
        self.assertContains(review, "reserved and unpaid")
        self.assertFalse(Registration.objects.exists())  # reviewing books nothing
        response = self.confirm()
        booking = Registration.objects.get()
        self.assertRedirects(
            response, reverse("registrations:detail", args=[booking.registration_number])
        )

    def test_double_submit_makes_one_booking(self):
        self.confirm()
        self.confirm()
        self.assertEqual(Registration.objects.count(), 1)

    def test_tampered_values_are_refused(self):
        self.confirm(total="1.00")
        self.confirm(quantity=50, total="12500.00")
        self.client.post(self.url, {"quantity": "abc"})
        self.assertFalse(Registration.objects.exists())
        self.confirm(visitor=999, booking_status="confirmed", total_amount="0")
        booking = Registration.objects.get()
        self.assertEqual(
            (booking.visitor, booking.booking_status), (self.visitor, BookingStatus.RESERVED)
        )

    def test_invalid_quantity_on_review_shows_the_form_again(self):
        response = self.client.get(self.url, {"quantity": 99})
        self.assertTemplateUsed(response, "registrations/book.html")

    def test_who_can_reach_the_booking_page(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")
        self.client.force_login(self.organizer.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        hidden = make_event(self.organizer)
        self.client.force_login(self.visitor)
        response = self.client.get(reverse("registrations:book", args=[hidden.pk]))
        self.assertEqual(response.status_code, 404)

    def test_post_needs_csrf(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.visitor)
        self.assertEqual(strict.post(self.url, {"quantity": 1}).status_code, 403)

    def test_event_page_reflects_availability_and_own_booking(self):
        page = reverse("events:detail", args=[self.event.slug])
        self.assertContains(self.client.get(page), "Book tickets")
        booking = book(self.visitor, self.event, 2)
        response = self.client.get(page)
        self.assertContains(response, "18 of 20 places left")
        self.assertContains(response, "View your booking")
        Event.objects.filter(pk=self.event.pk).update(capacity=2)
        self.client.logout()
        self.assertContains(self.client.get(page), "Sold out")
        self.assertEqual(booking.number_of_tickets, 2)

    def test_history_dashboard_and_cancel(self):
        booking = book(self.visitor, self.event)
        number = booking.registration_number
        for url in (reverse("registrations:list"), reverse("accounts:visitor_dashboard")):
            self.assertContains(self.client.get(url), "Sample Night")
        cancel = reverse("registrations:cancel", args=[number])
        self.client.get(cancel)  # only asks
        self.assertEqual(Registration.objects.active().count(), 1)
        self.client.post(cancel)
        self.assertEqual(Registration.objects.active().count(), 0)
        self.assertContains(self.client.get(reverse("registrations:list")), "Cancelled")

    def test_another_visitors_booking_is_not_found(self):
        booking = book(make_visitor("other"), self.event)
        for name in ("detail", "cancel"):
            url = reverse(f"registrations:{name}", args=[booking.registration_number])
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url).status_code, 404)
        self.assertEqual(Registration.objects.active().count(), 1)


class OrganizerAndAdminTests(TestCase):
    def setUp(self):
        self.mine = make_organizer("mine")
        self.theirs = make_organizer("theirs")
        self.my_event = make_public_event(self.mine, title="My show")
        self.their_event = make_public_event(self.theirs, title="Their show")
        self.booking = book(make_visitor("guest"), self.my_event, 2)
        book(make_visitor("stranger"), self.their_event, 3)
        self.url = reverse("registrations:organizer_list")

    def test_organizer_sees_only_own_bookings(self):
        self.client.force_login(self.mine.user)
        for query in ("", f"?event={self.their_event.pk}", "?event=abc"):
            with self.subTest(query=query):
                response = self.client.get(self.url + query)
                self.assertContains(response, "guest@example.com")
                self.assertNotContains(response, "stranger@example.com")
                self.assertEqual(response.context["totals"]["tickets"], 2)
        dashboard = self.client.get(reverse("organizers:dashboard"))
        self.assertEqual(
            dashboard.context["bookings"],
            {"registrations": 1, "tickets": 2, "reserved_value": Decimal("500.00")},
        )

    def test_visitors_cannot_open_the_organizer_list(self):
        self.client.force_login(make_visitor())
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_administrator_totals_and_cancel_action(self):
        self.client.force_login(
            User.objects.create_superuser("root", "root@example.com", PASSWORD)
        )
        overview = self.client.get(reverse("administration:dashboard"))
        self.assertEqual(overview.context["bookings"]["tickets"], 5)
        changelist = reverse("admin:registrations_registration_changelist")
        self.client.post(
            changelist, {"action": "cancel_selected", "_selected_action": [self.booking.pk]}
        )
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.booking_status, BookingStatus.CANCELLED)
        add = reverse("admin:registrations_registration_add")
        self.assertEqual(self.client.get(add).status_code, 403)


class SimultaneousBookingTests(TransactionTestCase):
    """Real threads with their own database connections, all starting together."""

    def run_together(self, visitors, event, quantity=1):
        barrier = threading.Barrier(len(visitors))
        results = []

        def attempt(visitor):
            try:
                barrier.wait()
                book(visitor, event, quantity)
                results.append("booked")
            except services.BookingError:
                results.append("refused")
            except Exception as error:  # a crash or lock error must fail the test
                results.append(repr(error))
            finally:
                connection.close()

        threads = [threading.Thread(target=attempt, args=[visitor]) for visitor in visitors]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return sorted(results)

    def test_many_visitors_cannot_oversell_the_last_places(self):
        event = make_public_event(make_organizer(), capacity=5)
        visitors = [make_visitor(f"v{n}") for n in range(20)]
        results = self.run_together(visitors, event)
        self.assertEqual(results, ["booked"] * 5 + ["refused"] * 15)
        total = Registration.objects.active().aggregate(total=Sum("number_of_tickets"))["total"]
        self.assertEqual(total, 5)

    def test_one_visitor_clicking_many_times_gets_one_booking(self):
        event = make_public_event(make_organizer(), capacity=50)
        visitor = make_visitor()
        results = self.run_together([visitor] * 10, event)
        self.assertEqual(results, ["booked"] + ["refused"] * 9)
