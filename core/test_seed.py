"""The seed_data command."""
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from accounts.models import Role, User
from categories.models import Category
from checkin import services as door
from checkin.models import CheckIn
from events.models import Event, ReviewStatus
from notifications.models import Notification
from organizers.models import OrganizerProfile
from registrations.models import Registration
from tickets.models import Ticket
from venues.models import Venue

PASSWORD = "A-long-test-passphrase-42"


def seed(**options) -> str:
    out = StringIO()
    call_command("seed_data", stdout=out, **options)
    return out.getvalue()


def counts() -> dict:
    models = (User, OrganizerProfile, Category, Venue, Event, Registration, Ticket, CheckIn,
              Notification)
    return {model.__name__: model.objects.count() for model in models}


@override_settings(DEBUG=True)
class SeedTests(TestCase):
    def test_amounts_asked_for_in_the_brief(self):
        seed(password=PASSWORD)
        self.assertEqual(User.objects.filter(role=Role.ADMIN).count(), 1)
        self.assertEqual(User.objects.filter(role=Role.ORGANIZER).count(), 5)
        self.assertEqual(User.objects.filter(role=Role.VISITOR).count(), 15)
        self.assertEqual(Category.objects.count(), 10)
        self.assertEqual(Venue.objects.count(), 10)
        self.assertEqual(Event.objects.count(), 20)
        for model in (Registration, Ticket, CheckIn, Notification):
            self.assertTrue(model.objects.exists(), model.__name__)

    def test_records_obey_the_rules(self):
        seed(password=PASSWORD)
        for event in Event.objects.all():
            event.full_clean()
            self.assertLessEqual(event.seats_booked, event.capacity, event.title)
        for booking in Registration.objects.all():
            self.assertEqual(booking.tickets.count(), booking.number_of_tickets)
        self.assertGreater(Event.objects.public().upcoming().count(), 8)
        self.assertEqual(Event.objects.filter(approval_status=ReviewStatus.PENDING).count(), 2)
        self.assertFalse(User.objects.filter(is_staff=True).exists())
        self.assertFalse(User.objects.exclude(email__endswith="@example.com").exists())

    def test_check_in_can_be_tried_at_once(self):
        seed(password=PASSWORD)
        event = Event.objects.get(title="Evening Ragas Live")
        self.assertEqual(door.door_problem(event), "")

    def test_running_again_adds_nothing(self):
        seed(password=PASSWORD)
        before = counts()
        output = seed(password="Another-long-passphrase-7")
        self.assertEqual(counts(), before)
        self.assertIn("unchanged", output)
        self.assertTrue(User.objects.get(username="demo_admin").check_password(PASSWORD))

    def test_passwords(self):
        output = seed()
        generated = output.split("Their password: ")[1].split()[0]
        self.assertTrue(User.objects.get(username="demo_visitor07").check_password(generated))
        seed(password="Another-long-passphrase-7", reset_password=True)
        self.assertTrue(
            User.objects.get(username="demo_admin").check_password("Another-long-passphrase-7")
        )
        with self.assertRaisesMessage(CommandError, "not accepted"):
            seed(password="123")

    def test_real_account_with_a_sample_name_is_left_alone(self):
        User.objects.create_user("demo_admin", "me@example.org", PASSWORD)
        with self.assertRaisesMessage(CommandError, "taken by a different account"):
            seed(password=PASSWORD)
        self.assertEqual(User.objects.count(), 1)
        self.assertFalse(Category.objects.exists())

    def test_existing_records_are_reused(self):
        Category.objects.create(name="music")
        seed(password=PASSWORD)
        self.assertEqual(Category.objects.count(), 10)


class SeedGuardTests(TestCase):
    def test_refuses_without_debug(self):
        with self.assertRaisesMessage(CommandError, "DJANGO_DEBUG"):
            seed(password=PASSWORD)
        self.assertFalse(User.objects.exists())
