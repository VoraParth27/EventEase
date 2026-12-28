"""Phase 8: in-app notifications, unread counts and reminders."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib import admin
from django.core.management import CommandError, call_command
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role, User
from events import services as event_services
from events.factories import (
    PASSWORD, make_event, make_organizer, make_public_event, make_venue,
)
from events.models import Event, EventStatus, ReviewStatus
from organizers import services as organizer_services
from organizers.models import ApprovalStatus, OrganizerProfile
from registrations import services as booking_services
from registrations.models import Registration

from . import services
from .models import Notification, NotificationType as Kind


def make_visitor(name="vi") -> User:
    return User.objects.create_user(name, f"{name}@example.com", PASSWORD)


def book(visitor, event, quantity=1):
    return booking_services.book(visitor, event.pk, quantity, event.ticket_price * quantity)


def for_user(user, kind=None):
    notes = Notification.objects.filter(recipient=user)
    return notes.filter(notification_type=kind) if kind else notes


def titles(user):
    return list(for_user(user).values_list("title", flat=True))


class Base(TestCase):
    def setUp(self):
        self.boss = User.objects.create_user("boss", "boss@example.com", PASSWORD, role=Role.ADMIN)
        self.organizer = make_organizer()
        self.venue = make_venue()
        self.event = make_public_event(self.organizer, title="Gala", venue=self.venue)
        self.visitor = make_visitor()


class BookingNoticeTests(Base):
    def test_booking_tells_the_visitor_and_the_organizer(self):
        booking = book(self.visitor, self.event, 2)
        self.assertEqual(for_user(self.visitor, Kind.BOOKING).count(), 1)
        self.assertEqual(for_user(self.visitor, Kind.TICKET).get().title, "Your 2 tickets for Gala")
        saved = for_user(self.visitor, Kind.BOOKING).get()
        self.assertIn("not paid", saved.message)
        self.assertEqual(
            saved.link, reverse("registrations:detail", args=[booking.registration_number])
        )
        self.assertIn("booked 2 tickets", for_user(self.organizer.user).get().message)

    def test_a_failed_booking_leaves_no_notice(self):
        with mock.patch.object(services, "_save", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                book(self.visitor, self.event)
        self.assertFalse(Registration.objects.exists())
        with self.assertRaises(booking_services.BookingError):
            book(self.visitor, self.event, 11)
        self.assertFalse(Notification.objects.exists())

    def test_visitor_cancelling(self):
        booking = book(self.visitor, self.event)
        booking_services.cancel_booking(booking.pk, self.visitor)
        self.assertEqual(for_user(self.visitor, Kind.CANCELLATION).get().title, "Booking cancelled: Gala")
        self.assertIn("cancelled 1 ticket", for_user(self.organizer.user, Kind.CANCELLATION).get().message)

    def test_organizer_cancelling_the_event_tells_each_booked_visitor_once(self):
        other = make_visitor("other")
        book(self.visitor, self.event)
        gone = book(other, self.event)
        booking_services.cancel_booking(gone.pk, other)
        Notification.objects.all().delete()
        event_services.cancel(self.event)
        self.assertEqual(titles(self.visitor), ["Event cancelled: Gala"])
        self.assertEqual(titles(other), [])
        self.assertEqual(titles(self.organizer.user), [])


class ReviewNoticeTests(Base):
    def draft(self, **extra):
        return make_event(self.organizer, title="Draft show", venue=self.venue, **extra)

    def test_submit_approve_reject(self):
        event = self.draft()
        event_services.submit_for_review(event)
        self.assertEqual(titles(self.boss), ["Event to review: Draft show"])
        queryset = Event.objects.filter(pk=event.pk)
        self.assertEqual(event_services.approve_events(queryset), 1)
        self.assertEqual(event_services.approve_events(queryset), 0)
        self.assertEqual(titles(self.organizer.user), ["Event approved: Draft show"])
        self.assertEqual(event_services.reject_events(queryset), 1)
        self.assertEqual(titles(self.organizer.user)[0], "Event not approved: Draft show")

    def save_in_admin(self, event):
        request = RequestFactory().post("/")
        admin.site._registry[Event].save_model(request, event, form=None, change=True)

    def test_decisions_made_on_the_django_admin_form(self):
        event = self.draft(approval_status=ReviewStatus.PENDING)
        event.approval_status = ReviewStatus.APPROVED
        self.save_in_admin(event)
        self.save_in_admin(event)  # saving again is not a new decision
        self.assertEqual(titles(self.organizer.user), ["Event approved: Draft show"])

    def test_admin_cancelling_tells_organizer_and_visitors(self):
        book(self.visitor, self.event)
        Notification.objects.all().delete()
        self.event.status = EventStatus.CANCELLED
        self.save_in_admin(self.event)
        self.assertEqual(titles(self.visitor), ["Event cancelled: Gala"])
        self.assertEqual(titles(self.organizer.user), ["Event cancelled: Gala"])

    def test_admin_moving_the_event_tells_visitors(self):
        book(self.visitor, self.event)
        Notification.objects.all().delete()
        self.event.venue = make_venue(name="Other Hall")
        self.save_in_admin(self.event)
        note = for_user(self.visitor, Kind.EVENT_UPDATE).get()
        self.assertIn("Changed: venue.", note.message)
        self.assertIn("Other Hall", note.message)

    def test_organizer_sign_up_and_decision(self):
        response = self.client.post(reverse("accounts:register_organizer"), {
            "username": "newco", "email": "newco@example.com", "first_name": "N",
            "last_name": "C", "password1": PASSWORD, "password2": PASSWORD,
            "organization_name": "New Co", "contact_email": "hi@example.com",
            "contact_phone": "+919999999999",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(titles(self.boss), ["Organizer to approve: New Co"])
        profile = OrganizerProfile.objects.get(organization_name="New Co")
        queryset = OrganizerProfile.objects.filter(pk=profile.pk)
        organizer_services.decide(queryset, ApprovalStatus.APPROVED)
        organizer_services.decide(queryset, ApprovalStatus.APPROVED)
        self.assertEqual(titles(profile.user), ["Your organizer account is approved"])
        organizer_services.decide(queryset, ApprovalStatus.REJECTED)
        self.assertEqual(titles(profile.user)[0], "Your organizer account was not approved")


class EventEditNoticeTests(Base):
    def setUp(self):
        super().setUp()
        book(self.visitor, self.event)
        Notification.objects.all().delete()
        self.client.force_login(self.organizer.user)
        self.url = reverse("events:edit", args=[self.event.pk])

    def form_data(self, **changes):
        event = Event.objects.get(pk=self.event.pk)
        local = lambda value: timezone.localtime(value).strftime("%Y-%m-%dT%H:%M")
        data = {
            "title": event.title, "category": event.category_id, "event_type": event.event_type,
            "venue": event.venue_id, "description": event.description,
            "start_date": local(event.start_date), "end_date": local(event.end_date),
            "registration_start": local(event.registration_start),
            "registration_end": local(event.registration_end),
            "capacity": event.capacity, "ticket_price": event.ticket_price,
        }
        data.update(changes)
        return data

    def save(self, **changes):
        response = self.client.post(self.url, self.form_data(**changes))
        self.assertEqual(response.status_code, 302, response.context and response.context["form"].errors)

    def test_saving_without_changes_says_nothing(self):
        self.save()
        self.save(capacity=150)
        self.assertEqual(titles(self.visitor), [])

    def test_new_time_is_announced(self):
        later = timezone.localtime(self.event.start_date) + timedelta(hours=1)
        self.save(start_date=later.strftime("%Y-%m-%dT%H:%M"))
        self.assertIn("Changed: start time.", for_user(self.visitor).get().message)
        self.assertEqual(titles(self.boss), [])

    def test_new_title_also_goes_back_for_review(self):
        self.save(title="Grand Gala")
        self.assertEqual(titles(self.visitor), ["Event updated: Grand Gala"])
        self.assertEqual(titles(self.boss), ["Event to review: Grand Gala"])


class ReminderTests(Base):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.soon = make_public_event(
            self.organizer, title="Tonight", venue=self.venue,
            start_date=now + timedelta(hours=20), end_date=now + timedelta(hours=23),
            registration_start=now - timedelta(days=1), registration_end=now + timedelta(hours=19),
        )
        book(self.visitor, self.soon, 2)
        book(self.visitor, self.event)  # ten days away

    def reminders(self):
        return for_user(self.visitor, Kind.REMINDER)

    def test_one_reminder_however_often_it_runs(self):
        output = StringIO()
        call_command("send_reminders", stdout=output)
        call_command("send_reminders", stdout=output)
        self.assertEqual(output.getvalue().split(), "Reminders created: 1 Reminders created: 0".split())
        note = self.reminders().get()
        self.assertEqual(note.title, "Reminder: Tonight")
        self.assertIn("2 tickets", note.message)
        self.assertIn("not paid", note.message)

    def test_window_and_new_start_time(self):
        self.assertEqual(services.send_reminders(hours=10), 0)
        self.assertEqual(services.send_reminders(), 1)
        Event.objects.filter(pk=self.soon.pk).update(start_date=self.soon.start_date + timedelta(hours=1))
        self.assertEqual(services.send_reminders(), 1)

    def test_nothing_for_cancelled_or_unpublished(self):
        Event.objects.filter(pk=self.soon.pk).update(status=EventStatus.DRAFT)
        self.assertEqual(services.send_reminders(), 0)
        Event.objects.filter(pk=self.soon.pk).update(status=EventStatus.PUBLISHED)
        booking = Registration.objects.get(event=self.soon)
        booking_services.cancel_booking(booking.pk, self.visitor)
        self.assertEqual(services.send_reminders(), 0)

    def test_hours_must_be_positive(self):
        with self.assertRaises(CommandError):
            call_command("send_reminders", hours=0)


class PageTests(Base):
    def setUp(self):
        super().setUp()
        book(self.visitor, self.event)
        self.booked, self.tickets = for_user(self.visitor).order_by("pk")
        self.url = reverse("notifications:list")
        self.client.force_login(self.visitor)

    def unread(self):
        return for_user(self.visitor).filter(is_read=False).count()

    def test_list_count_and_read_actions(self):
        response = self.client.get(self.url)
        self.assertContains(response, self.booked.title)
        self.assertContains(response, "Notifications, 2 unread")
        self.assertEqual(self.unread(), 2)  # looking does not mark anything

        response = self.client.post(reverse("notifications:read", args=[self.booked.pk]))
        self.assertRedirects(response, self.url)
        self.assertEqual(self.unread(), 1)
        response = self.client.get(self.url, {"show": "unread"})
        self.assertEqual(list(response.context["page"]), [self.tickets])

        response = self.client.post(reverse("notifications:read_all"), {"show": "unread"})
        self.assertRedirects(response, f"{self.url}?show=unread")
        self.assertEqual(self.unread(), 0)
        self.assertContains(self.client.get(self.url, {"show": "unread"}), "All caught up")

    def test_open_marks_read_and_follows_the_link(self):
        response = self.client.post(reverse("notifications:open", args=[self.booked.pk]))
        self.assertRedirects(response, self.booked.link)
        self.assertEqual(self.unread(), 1)

    def test_open_never_leaves_the_site(self):
        Notification.objects.filter(pk=self.booked.pk).update(link="https://evil.example/")
        response = self.client.post(reverse("notifications:open", args=[self.booked.pk]))
        self.assertRedirects(response, self.url)

    def test_nobody_else_can_see_or_change_them(self):
        stranger = make_visitor("stranger")
        self.client.force_login(stranger)
        self.assertNotContains(self.client.get(self.url), self.booked.title)
        for name in ("open", "read"):
            url = reverse(f"notifications:{name}", args=[self.booked.pk])
            self.assertEqual(self.client.post(url).status_code, 404)
        self.client.post(reverse("notifications:read_all"))
        self.assertEqual(self.unread(), 2)

    def test_changes_need_post_and_csrf(self):
        url = reverse("notifications:read", args=[self.booked.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.visitor)
        self.assertEqual(strict.post(url).status_code, 403)

    def test_guests_are_sent_to_log_in(self):
        self.client.logout()
        self.assertRedirects(
            self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}"
        )
        self.assertNotContains(self.client.get(reverse("core:home")), "ee-bell")

    def test_every_role_has_the_page(self):
        for user in (self.organizer.user, self.boss):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 200)
