"""Phase 9: administrator pages, audit log, settings, charts, reports and organizer analytics."""
import csv
import io
from datetime import timedelta
from decimal import Decimal

from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import get_resolver, reverse
from django.utils import timezone

from accounts.models import Role, User
from categories.models import Category
from checkin import services as door
from events.factories import (
    PASSWORD, make_category, make_event, make_organizer, make_public_event, make_venue,
)
from events.models import Event, EventStatus, ReviewStatus
from notifications.models import Notification, NotificationType
from organizers.models import ApprovalStatus, OrganizerProfile
from registrations import services as bookings
from registrations.models import BookingStatus, Registration
from venues.models import Venue

from . import charts
from .models import AuditLog, PlatformSettings
from .views.reports import csv_safe


def make_visitor(name="vi", **extra) -> User:
    return User.objects.create_user(name, f"{name}@example.com", PASSWORD, **extra)


def book(visitor, event, quantity=1):
    return bookings.book(visitor, event.pk, quantity, event.ticket_price * quantity)


class Base(TestCase):
    def setUp(self):
        self.boss = User.objects.create_user("boss", "boss@example.com", PASSWORD, role=Role.ADMIN)
        self.organizer = make_organizer()
        self.venue = make_venue()
        self.category = make_category("Music")
        self.event = make_public_event(
            self.organizer, title="Gala", venue=self.venue, category=self.category
        )
        self.visitor = make_visitor()
        self.client.force_login(self.boss)

    def url(self, name, *args):
        return reverse(f"administration:{name}", args=args)

    def logged(self, action):
        return AuditLog.objects.filter(action=action)


class AccessTests(Base):
    """Every route under /manage/, found from the URL configuration so none is forgotten."""

    def routes(self):
        _, resolver = get_resolver().namespace_dict["administration"]
        sample = {"pk": 1, "decision": "approve", "name": "approve"}
        for pattern in resolver.url_patterns:
            names = pattern.pattern.converters
            yield reverse(
                f"administration:{pattern.name}", kwargs={key: sample[key] for key in names}
            )

    def test_only_administrators_get_in(self):
        urls = list(self.routes())
        self.assertGreater(len(urls), 25)
        self.client.logout()
        for url in urls:
            for method in (self.client.get, self.client.post):
                response = method(url)
                self.assertEqual(response.status_code, 302, url)
                self.assertIn(reverse("accounts:login"), response["Location"], url)
        for user in (self.visitor, self.organizer.user):
            self.client.force_login(user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 403, f"{user} {url}")
                self.assertEqual(self.client.post(url).status_code, 403, f"{user} {url}")
        self.assertFalse(AuditLog.objects.exists())

    def test_actions_refuse_a_request_without_a_csrf_token(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.boss)
        response = client.post(self.url("user_active", self.visitor.pk))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(User.objects.get(pk=self.visitor.pk).is_active)

    def test_pages_render(self):
        booking = book(self.visitor, self.event, 2)
        with override_settings(CHECKIN_OPENS_HOURS_BEFORE=480):
            ticket = booking.tickets.first()
            door.admit(ticket.pk, self.event.pk, self.boss, unpaid_confirmed=True)
        pages = [
            ("dashboard", [], "Platform overview"),
            ("users", [], "vi@example.com"),
            ("organizers", [], "org events"),
            ("organizer_detail", [self.organizer.pk], "org@example.com"),
            ("events", [], "Gala"),
            ("event_detail", [self.event.pk], "2 of 100"),
            ("categories", [], "Music"),
            ("category_add", [], "Save category"),
            ("category_edit", [self.category.pk], "Save category"),
            ("venues", [], "Town Hall"),
            ("venue_add", [], "Save venue"),
            ("venue_edit", [self.venue.pk], "Save venue"),
            ("registrations", [], booking.registration_number),
            ("tickets", [], ticket.ticket_number),
            ("checkins", [], ticket.ticket_number),
            ("announce", [], "Send notification"),
            ("reports", [], booking.registration_number),
            ("settings", [], "Save settings"),
            ("audit", [], "Audit log"),
        ]
        for name, args, expected in pages:
            with self.subTest(name):
                response = self.client.get(self.url(name, *args))
                self.assertContains(response, expected)
        self.assertNotContains(self.client.get(self.url("tickets")), ticket.qr_code)
        self.assertNotContains(self.client.get(self.url("checkins")), ticket.qr_code)

    def test_lists_survive_unknown_filter_values(self):
        book(self.visitor, self.event)
        for name in ("users", "organizers", "events", "registrations", "tickets", "checkins",
                     "audit"):
            response = self.client.get(self.url(name), {
                "role": "x", "state": "x", "status": "x", "review": "x", "event": "999999999999",
                "page": "zz", "q": "' OR 1=1 --",
            })
            self.assertEqual(response.status_code, 200, name)


class UserTests(Base):
    def test_search_and_filters(self):
        make_visitor("other", first_name="Meera", last_name="Shah")
        url = self.url("users")

        def names(**query):
            return [row["cells"][0]["sub"] for row in self.client.get(url, query).context["rows"]]

        self.assertEqual(names(q="meera shah"), ["other"])
        self.assertEqual(names(role="organizer"), ["org"])
        self.assertEqual(names(state="inactive"), [])

    def test_deactivate_asks_first_then_signs_the_person_out(self):
        other = self.client_class()
        other.force_login(self.visitor)
        url = self.url("user_active", self.visitor.pk)
        self.assertContains(self.client.get(url), "Deactivate account")
        self.assertTrue(User.objects.get(pk=self.visitor.pk).is_active)

        self.client.post(url)
        self.assertFalse(User.objects.get(pk=self.visitor.pk).is_active)
        self.assertEqual(other.get(reverse("registrations:list")).status_code, 302)
        self.assertEqual(self.logged("Deactivated account").get().target, "vi")

        self.client.post(url)
        self.assertTrue(User.objects.get(pk=self.visitor.pk).is_active)
        self.assertEqual(self.logged("Activated account").count(), 1)

    def test_deactivated_organizer_is_hidden_from_visitors(self):
        self.client.post(self.url("user_active", self.organizer.user.pk))
        self.assertFalse(Event.objects.public().filter(pk=self.event.pk).exists())

    def test_who_may_not_be_switched_off(self):
        second = User.objects.create_user("two", "two@example.com", PASSWORD, role=Role.ADMIN)
        root = User.objects.create_superuser("root", "root@example.com", PASSWORD)
        for target in (self.boss, second, root):
            response = self.client.post(self.url("user_active", target.pk), follow=True)
            self.assertTrue(User.objects.get(pk=target.pk).is_active, target.username)
            self.assertContains(response, "alert")
        self.client.force_login(root)
        self.client.post(self.url("user_active", second.pk))
        self.assertFalse(User.objects.get(pk=second.pk).is_active)


class OrganizerTests(Base):
    def setUp(self):
        super().setUp()
        self.waiting = make_organizer("fresh", approval=ApprovalStatus.PENDING)

    def status(self):
        return OrganizerProfile.objects.get(pk=self.waiting.pk).approval_status

    def test_approve(self):
        url = self.url("organizer_decide", self.waiting.pk, "approve")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.status(), ApprovalStatus.PENDING)  # a link alone changes nothing
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(self.status(), ApprovalStatus.APPROVED)
        self.assertEqual(Notification.objects.filter(recipient=self.waiting.user).count(), 1)
        self.assertEqual(self.logged("Approved organizer").count(), 1)

    def test_reject_asks_first(self):
        url = self.url("organizer_decide", self.waiting.pk, "reject")
        self.assertContains(self.client.get(url), "Reject organizer")
        self.assertEqual(self.status(), ApprovalStatus.PENDING)
        self.client.post(url)
        self.assertEqual(self.status(), ApprovalStatus.REJECTED)

    def test_unknown_decision(self):
        url = self.url("organizer_decide", self.waiting.pk, "delete")
        self.assertEqual(self.client.post(url).status_code, 404)


class EventActionTests(Base):
    def act(self, event, name):
        return self.client.post(self.url("event_action", event.pk, name), follow=True)

    def test_approve_and_reject(self):
        event = make_event(self.organizer, title="New", approval_status=ReviewStatus.PENDING)
        self.act(event, "approve")
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.APPROVED)
        self.assertEqual(self.logged("Approved event").get().target, "New")
        self.assertContains(
            self.client.get(self.url("event_action", event.pk, "reject")), "back to draft"
        )
        self.act(event, "reject")
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.REJECTED)
        self.assertEqual(self.logged("Rejected event").count(), 1)

    def test_approving_twice_changes_nothing(self):
        response = self.act(self.event, "approve")
        self.assertContains(response, "Nothing changed")
        self.assertFalse(self.logged("Approved event").exists())

    def test_feature(self):
        self.act(self.event, "feature")
        self.assertTrue(Event.objects.get(pk=self.event.pk).is_featured)
        self.act(self.event, "unfeature")
        self.assertFalse(Event.objects.get(pk=self.event.pk).is_featured)
        self.assertEqual(AuditLog.objects.count(), 2)

    def test_cancel_cancels_bookings_and_tells_people(self):
        booking = book(self.visitor, self.event)
        url = self.url("event_action", self.event.pk, "cancel")
        self.assertContains(self.client.get(url), "cannot be undone")
        self.assertEqual(Event.objects.get(pk=self.event.pk).status, EventStatus.PUBLISHED)
        self.client.post(url)
        self.assertEqual(Event.objects.get(pk=self.event.pk).status, EventStatus.CANCELLED)
        booking.refresh_from_db()
        self.assertEqual(booking.booking_status, BookingStatus.CANCELLED)
        for user in (self.visitor, self.organizer.user):
            self.assertTrue(Notification.objects.filter(
                recipient=user, notification_type=NotificationType.CANCELLATION
            ).exists())
        self.assertEqual(self.logged("Cancelled event").count(), 1)
        self.assertContains(self.act(self.event, "cancel"), "alert")
        self.assertEqual(self.logged("Cancelled event").count(), 1)

    def test_booked_column_ignores_cancelled_bookings(self):
        book(self.visitor, self.event, 2)
        gone = book(make_visitor("two"), self.event, 3)
        bookings.cancel_booking(gone.pk, gone.visitor)
        rows = self.client.get(self.url("events")).context["rows"]
        self.assertEqual(rows[0]["cells"][4]["text"], "2 of 100")


class CategoryVenueTests(Base):
    def venue_data(self, **changes):
        data = {
            "name": "Big Hall", "address": "2 Road", "city": "Pune", "state": "MH",
            "country": "India", "postal_code": "411001", "capacity": 50, "description": "",
        }
        data.update(changes)
        return data

    def test_add_edit_and_delete_a_category(self):
        self.client.post(self.url("category_add"), {"name": "Food", "is_active": "on"})
        food = Category.objects.get(name="Food")
        response = self.client.post(self.url("category_add"), {"name": "food"})
        self.assertContains(response, "already exists")
        self.client.post(self.url("category_edit", food.pk), {"name": "Food fairs"})
        food.refresh_from_db()
        self.assertEqual((food.name, food.is_active), ("Food fairs", False))
        self.client.post(self.url("category_toggle", food.pk))
        self.assertTrue(Category.objects.get(pk=food.pk).is_active)
        self.assertContains(self.client.get(self.url("category_delete", food.pk)), "cannot be undone")
        self.client.post(self.url("category_delete", food.pk))
        self.assertFalse(Category.objects.filter(pk=food.pk).exists())
        self.assertEqual(
            list(AuditLog.objects.order_by("pk").values_list("action", flat=True)),
            ["Added category", "Updated category", "Activated category", "Deleted category"],
        )

    def test_used_category_and_venue_cannot_be_deleted(self):
        for name, item in (("category_delete", self.category), ("venue_delete", self.venue)):
            response = self.client.post(self.url(name, item.pk), follow=True)
            self.assertContains(response, "cannot be deleted")
            self.assertTrue(type(item).objects.filter(pk=item.pk).exists())

    def test_add_and_delete_a_venue(self):
        self.client.post(self.url("venue_add"), self.venue_data())
        hall = Venue.objects.get(name="Big Hall")
        self.client.post(self.url("venue_delete", hall.pk))
        self.assertFalse(Venue.objects.filter(pk=hall.pk).exists())

    def test_venue_cannot_shrink_below_a_planned_event(self):
        response = self.client.post(
            self.url("venue_edit", self.venue.pk), self.venue_data(capacity=50)
        )
        self.assertContains(response, "is planned here for 100 people")
        self.venue.refresh_from_db()
        self.assertEqual(self.venue.capacity, 200)


class RecordTests(Base):
    def test_cancel_a_booking(self):
        booking = book(self.visitor, self.event)
        url = self.url("registration_cancel", booking.pk)
        self.assertContains(self.client.get(url), booking.registration_number)
        self.client.post(url)
        booking.refresh_from_db()
        self.assertEqual(booking.booking_status, BookingStatus.CANCELLED)
        self.assertEqual(self.logged("Cancelled booking").get().target, booking.registration_number)
        self.assertContains(self.client.post(url, follow=True), "cannot be cancelled")

    def test_a_used_ticket_blocks_cancelling(self):
        booking = book(self.visitor, self.event)
        with override_settings(CHECKIN_OPENS_HOURS_BEFORE=480):
            door.admit(booking.tickets.get().pk, self.event.pk, self.boss, unpaid_confirmed=True)
        self.client.post(self.url("registration_cancel", booking.pk))
        booking.refresh_from_db()
        self.assertEqual(booking.booking_status, BookingStatus.RESERVED)
        rows = self.client.get(self.url("registrations")).context["rows"]
        self.assertEqual(rows[0]["actions"], [])

    def test_search(self):
        booking = book(self.visitor, self.event)
        book(make_visitor("zed"), self.event)
        for name, query in (
            ("registrations", booking.registration_number),
            ("registrations", "vi@example"),
            ("tickets", booking.tickets.get().ticket_number),
        ):
            rows = self.client.get(self.url(name), {"q": query}).context["rows"]
            self.assertEqual(len(rows), 1, (name, query))


class AnnouncementTests(Base):
    def send(self, step, **data):
        values = {"audience": "everyone", "title": "Notice", "message": "Read this.", "step": step}
        values.update(data)
        return self.client.post(self.url("announce"), values, follow=True)

    def sent_to(self):
        return set(
            Notification.objects.filter(notification_type=NotificationType.ANNOUNCEMENT)
            .values_list("recipient__username", flat=True)
        )

    def test_preview_counts_and_sends_nothing(self):
        response = self.send("preview")
        self.assertEqual(response.context["preview"]["count"], 3)
        self.assertEqual(self.sent_to(), set())

    def test_going_back_keeps_the_text(self):
        response = self.send("edit")
        self.assertContains(response, "Read this.")
        self.assertIsNone(response.context["preview"])
        self.assertEqual(self.sent_to(), set())

    def test_each_audience(self):
        book(self.visitor, self.event)
        make_visitor("off", is_active=False)
        cases = [
            ({"audience": "everyone"}, {"boss", "org", "vi"}),
            ({"audience": "visitors"}, {"vi"}),
            ({"audience": "organizers"}, {"org"}),
            ({"audience": "admins"}, {"boss"}),
            ({"audience": "event", "event": self.event.pk}, {"vi"}),
            ({"audience": "one", "person": "ORG@example.com"}, {"org"}),
        ]
        for data, expected in cases:
            Notification.objects.all().delete()
            self.send("send", **data)
            self.assertEqual(self.sent_to(), expected, data)
        self.assertEqual(self.logged("Sent notification").count(), len(cases))

    def test_mistakes_send_nothing(self):
        for data in (
            {"audience": "event"},
            {"audience": "one", "person": "nobody"},
            {"audience": "one"},
            {"title": ""},
            {"audience": "hackers"},
        ):
            self.send("send", **data)
        self.assertEqual(self.sent_to(), set())
        self.assertFalse(AuditLog.objects.exists())

    def test_message_is_shown_as_text(self):
        self.send("send", message="<script>alert(1)</script>")
        self.client.force_login(self.visitor)
        response = self.client.get(reverse("notifications:list"))
        self.assertNotContains(response, "<script>alert(1)")
        self.assertContains(response, "&lt;script&gt;")


class SettingsTests(Base):
    def save(self, **changes):
        data = {
            "support_email": "", "support_phone": "", "max_tickets_per_booking": 10,
            "checkin_opens_hours": "", "reminder_hours": 48,
        }
        data.update(changes)
        return self.client.post(self.url("settings"), data)

    def test_reading_never_writes(self):
        self.client.get(self.url("settings"))
        self.client.get(reverse("core:contact"))
        self.assertFalse(PlatformSettings.objects.exists())

    def test_contact_details_appear_on_the_contact_page(self):
        self.save(support_email="help@example.com", support_phone="+911234567890")
        self.client.logout()
        response = self.client.get(reverse("core:contact"))
        self.assertContains(response, "mailto:help@example.com")
        self.assertContains(response, "tel:+911234567890")
        self.assertEqual(PlatformSettings.objects.count(), 1)

    def test_ticket_limit_applies_to_booking(self):
        self.save(max_tickets_per_booking=2)
        with self.assertRaisesMessage(bookings.BookingError, "between 1 and 2"):
            book(self.visitor, self.event, 3)
        self.client.force_login(self.visitor)
        response = self.client.get(reverse("registrations:book", args=[self.event.pk]))
        choices = response.context["form"].fields["quantity"].choices
        self.assertEqual([value for value, _ in choices], [1, 2])

    def test_check_in_window(self):
        self.assertIn("Check-in opens", door.door_problem(self.event))
        self.save(checkin_opens_hours=300)
        self.assertEqual(door.door_problem(self.event), "")

    def test_reminder_window(self):
        book(self.visitor, self.event)
        out = io.StringIO()
        call_command("send_reminders", stdout=out)
        self.assertIn("Reminders created: 0", out.getvalue())
        self.save(reminder_hours=300)
        out = io.StringIO()
        call_command("send_reminders", stdout=out)
        self.assertIn("Reminders created: 1", out.getvalue())

    def test_limits_and_audit(self):
        self.save(max_tickets_per_booking=11)
        self.save(reminder_hours=0)
        self.assertFalse(AuditLog.objects.exists())
        self.save(max_tickets_per_booking=4)
        entry = self.logged("Changed platform settings").get()
        self.assertIn("4", entry.details)


class AuditTests(Base):
    def test_organizer_changes_are_recorded(self):
        event = make_event(self.organizer, title="Mine")
        self.client.force_login(self.organizer.user)
        self.client.post(reverse("events:submit", args=[event.pk]))
        self.client.post(reverse("events:cancel", args=[event.pk]))
        self.client.post(reverse("events:delete", args=[event.pk]))
        self.assertEqual(
            list(AuditLog.objects.order_by("pk").values_list("action", "actor_name")),
            [("Submitted event for review", "org"), ("Cancelled event", "org"),
             ("Deleted event", "org")],
        )

    def test_entry_survives_the_account(self):
        extra = User.objects.create_user("temp", "temp@example.com", PASSWORD, role=Role.ADMIN)
        AuditLog.objects.create(actor=extra, actor_name="temp", action="Did a thing")
        extra.delete()
        self.assertEqual(AuditLog.objects.get().actor_name, "temp")
        self.assertContains(self.client.get(self.url("audit")), "Did a thing")

    def test_django_admin_history_has_its_own_tab(self):
        LogEntry.objects.create(
            user=self.boss, content_type=ContentType.objects.get_for_model(Venue),
            object_id=str(self.venue.pk), object_repr="Town Hall", action_flag=ADDITION,
            change_message="",
        )
        self.assertContains(
            self.client.get(self.url("audit"), {"source": "django"}), "Added venue"
        )
        self.assertNotContains(self.client.get(self.url("audit")), "Added venue")


class ReportTests(Base):
    def download(self, kind, **extra):
        data = {"kind": kind, "start": timezone.localdate() - timedelta(days=1),
                "end": timezone.localdate() + timedelta(days=30), "download": "1"}
        data.update(extra)
        response = self.client.get(self.url("reports"), data)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        text = response.content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(text)))

    def test_registrations_csv(self):
        booking = book(self.visitor, self.event, 2)
        header, row = self.download("registrations")
        self.assertEqual(header[0], "Reference")
        self.assertEqual(row[0], booking.registration_number)
        self.assertEqual((row[5], row[6], row[7]), ("2", "500.00", "Reserved, unpaid"))
        self.assertEqual(self.logged("Downloaded report").get().details, "1 row(s)")

    def test_events_and_checkins_csv(self):
        booking = book(self.visitor, self.event, 2)
        with override_settings(CHECKIN_OPENS_HOURS_BEFORE=480):
            door.admit(booking.tickets.first().pk, self.event.pk, self.boss, unpaid_confirmed=True)
        self.assertEqual(self.download("events")[1][-2:], ["100", "2"])
        self.assertEqual(self.download("checkins")[1][4], "boss")

    def test_formulas_are_neutralised(self):
        self.visitor.first_name = "=HYPERLINK(\"http://x\")"
        self.visitor.save()
        book(self.visitor, self.event)
        self.assertTrue(self.download("registrations")[1][3].startswith("'="))
        for text in ("=1", "+1", "-1", "@a", "\t=1", "\r=1"):
            self.assertEqual(csv_safe(text), "'" + text)
        self.assertEqual(csv_safe("Plain"), "Plain")

    def test_summary_and_dates(self):
        book(self.visitor, self.event, 2)
        summary = dict(self.client.get(self.url("reports")).context["summary"])
        self.assertEqual(summary["Tickets held"], 2)
        self.assertEqual(summary["Value reserved, unpaid"], "₹500.00")
        long_ago = {"kind": "registrations", "start": "2001-01-01", "end": "2001-02-01"}
        self.assertContains(self.client.get(self.url("reports"), long_ago), "Nothing in this period")

    def test_bad_dates(self):
        for start, end in (("2026-02-01", "2026-01-01"), ("2020-01-01", "2026-01-01"), ("x", "y")):
            response = self.client.get(
                self.url("reports"),
                {"kind": "events", "start": start, "end": end, "download": "1"},
            )
            self.assertEqual(response["Content-Type"].split(";")[0], "text/html")
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(AuditLog.objects.exists())


class FigureTests(Base):
    def test_overview_counts(self):
        book(self.visitor, self.event, 3)
        gone = book(make_visitor("two"), self.event, 2)
        bookings.cancel_booking(gone.pk, gone.visitor)
        make_organizer("late", approval=ApprovalStatus.PENDING)
        make_event(self.organizer, title="Wait", approval_status=ReviewStatus.PENDING)
        context = self.client.get(self.url("dashboard")).context
        self.assertEqual(context["stats"],
                         {"total_users": 5, "visitors": 2, "organizers": 2})
        self.assertEqual(context["event_count"], 2)
        self.assertEqual((context["pending_count"], context["pending_event_count"]), (1, 1))
        self.assertEqual(context["bookings"]["registrations"], 1)
        self.assertEqual(context["ticket_count"], 3)
        self.assertEqual(context["bookings"]["reserved_value"], Decimal("750.00"))

    def test_monthly_charts(self):
        book(self.visitor, self.event, 2)
        old = book(make_visitor("old"), self.event, 1)
        first = charts.month_starts()[0]
        Registration.objects.filter(pk=old.pk).update(created_at=first + timedelta(hours=1))
        before = book(make_visitor("older"), self.event, 4)
        Registration.objects.filter(pk=before.pk).update(created_at=first - timedelta(hours=1))
        made, tickets, value = charts.monthly_charts(Registration.objects.all())
        self.assertEqual(len(made["columns"]), 12)
        self.assertEqual([made["columns"][0]["text"], made["columns"][-1]["text"]], ["1", "1"])
        self.assertEqual(made["total"], "2")
        self.assertEqual(tickets["total"], "3")
        self.assertEqual(value["total"], "₹750.00")
        self.assertEqual(tickets["columns"][-1]["height"], "100.00")

    def test_empty_charts(self):
        for chart in charts.monthly_charts(Registration.objects.all()):
            self.assertFalse(chart["has_data"])
        self.assertContains(self.client.get(self.url("dashboard")), "No places have been booked")

    def test_axis_top_is_round_and_covers_the_data(self):
        for highest, top in ((0, 2), (1, 2), (3, 4), (7, 8), (11, 20), (99, 100), (101, 200),
                             (5250, 6000)):
            self.assertEqual(charts._axis_top(highest), top, highest)

    def test_event_performance(self):
        booking = book(self.visitor, self.event, 2)
        with override_settings(CHECKIN_OPENS_HOURS_BEFORE=480):
            for ticket in booking.tickets.all():
                door.admit(ticket.pk, self.event.pk, self.boss, unpaid_confirmed=True)
        make_public_event(self.organizer, title="Quiet")
        [row] = charts.event_performance(Event.objects.all(), "administration:event_detail")
        self.assertEqual(
            (row["title"], row["booked"], row["percent"], row["checked_in"]), ("Gala", 2, 2, 2)
        )


class OrganizerPageTests(Base):
    def setUp(self):
        super().setUp()
        self.rival = make_organizer("rival")
        self.other = make_public_event(self.rival, title="Secret Show")
        book(self.visitor, self.event, 2)
        book(self.visitor, self.other, 5)
        self.client.force_login(self.organizer.user)

    def test_analytics_shows_only_own_figures(self):
        response = self.client.get(reverse("organizers:analytics"))
        self.assertEqual(response.context["bookings"]["tickets"], 2)
        self.assertEqual(response.context["monthly"][1]["total"], "2")
        self.assertContains(response, "Gala")
        self.assertNotContains(response, "Secret Show")

    def test_organizer_pages_are_for_organizers(self):
        for user in (self.visitor, self.boss):
            self.client.force_login(user)
            for name in ("analytics", "settings"):
                self.assertEqual(
                    self.client.get(reverse(f"organizers:{name}")).status_code, 403
                )

    def test_turning_off_booking_notices(self):
        Notification.objects.all().delete()
        self.client.post(reverse("organizers:settings"), {})
        self.assertFalse(User.objects.get(pk=self.organizer.user.pk).notify_bookings)
        visitor = make_visitor("new")
        booking = book(visitor, self.event)
        bookings.cancel_booking(booking.pk, visitor)
        self.assertFalse(Notification.objects.filter(recipient=self.organizer.user).exists())
        self.assertTrue(Notification.objects.filter(recipient=visitor).exists())
        self.client.post(reverse("organizers:settings"), {"notify_bookings": "on"})
        book(make_visitor("next"), self.event)
        self.assertTrue(Notification.objects.filter(recipient=self.organizer.user).exists())
