"""Fill a development database with made-up people, events and bookings.

Safe to run again: accounts, categories, venues and events that already exist are
left as they are, and only new events get bookings. No password is written in
this file; one is generated and printed, or given with --password.
"""
import random
import secrets
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Role
from administration.models import PlatformSettings
from categories.models import Category
from checkin.models import CheckIn, CheckInStatus
from events import services as event_services
from events.models import Event, EventStatus, EventType, ReviewStatus
from notifications import services as notices
from notifications.models import Notification
from organizers import services as organizer_services
from organizers.models import ApprovalStatus, OrganizerProfile
from registrations import services as booking_services
from registrations.models import BookingStatus, Registration
from tickets import services as ticket_services
from tickets.models import Ticket, TicketStatus
from venues.models import Venue

ADMIN = "demo_admin"

# (organization, about, approved)
ORGANIZERS = [
    ("Demo Rangmanch Arts", "Music, theatre and dance evenings.", True),
    ("Sample Tech Circle", "Meetups and workshops for people who build software.", True),
    ("Example Food Collective", "Food festivals and cooking classes.", True),
    ("Demo Sports Club", "Runs, matches and fitness mornings.", True),
    ("Sample Learning Studio", "Short courses, waiting to be approved.", False),
]

FIRST_NAMES = [
    "Aarav", "Diya", "Kabir", "Isha", "Vivaan", "Anaya", "Rohan", "Meera",
    "Arjun", "Saanvi", "Dev", "Tara", "Neel", "Riya", "Yash",
]

CATEGORIES = [
    ("Music", "Concerts, recitals and open mics."),
    ("Technology", "Meetups, hackathons and talks."),
    ("Food and Drink", "Festivals, tastings and cooking."),
    ("Sports and Fitness", "Races, matches and training."),
    ("Arts and Culture", "Exhibitions, theatre and dance."),
    ("Business", "Networking and founder events."),
    ("Education", "Classes, seminars and courses."),
    ("Health and Wellness", "Yoga, meditation and health talks."),
    ("Community", "Neighbourhood gatherings and volunteering."),
    ("Film and Photography", "Screenings and photo walks."),
]

# (name, city, state, capacity)
VENUES = [
    ("Demo Convention Hall", "Ahmedabad", "Gujarat", 500),
    ("Sample Riverside Grounds", "Ahmedabad", "Gujarat", 2000),
    ("Example Auditorium", "Vadodara", "Gujarat", 350),
    ("Demo Community Centre", "Surat", "Gujarat", 150),
    ("Sample Innovation Loft", "Rajkot", "Gujarat", 80),
    ("Example Art Gallery", "Mumbai", "Maharashtra", 120),
    ("Demo Open Air Theatre", "Pune", "Maharashtra", 600),
    ("Sample Tech Park Hall", "Bengaluru", "Karnataka", 250),
    ("Example Sports Arena", "Delhi", "Delhi", 1000),
    ("Demo Studio Rooms", "Jaipur", "Rajasthan", 40),
]

# (title, organizer, category, venue or None for online, state, days from today,
#  capacity, price)
EVENTS = [
    ("Evening Ragas Live", 0, "Music", 2, "soon", 0, 120, 350),
    ("Winter Music Night", 0, "Music", 6, "featured", 12, 400, 499),
    ("City Theatre Festival", 0, "Arts and Culture", 2, "open", 26, 300, 250),
    ("Open Mic Sunday", 0, "Community", 3, "open", 8, 100, 0),
    ("Build With Python Meetup", 1, "Technology", 4, "featured", 6, 70, 0),
    ("Web Development Bootcamp", 1, "Education", 7, "open", 18, 60, 1499),
    ("Online Product Talk", 1, "Business", None, "open", 4, 200, 0),
    ("Street Food Carnival", 2, "Food and Drink", 1, "featured", 33, 1500, 150),
    ("Millet Cooking Class", 2, "Food and Drink", 9, "open", 15, 25, 800),
    ("Sunrise Yoga in the Park", 3, "Health and Wellness", 1, "open", 3, 100, 0),
    ("Charity Fun Run", 3, "Sports and Fitness", 8, "past", -20, 800, 200),
    ("Monsoon Photo Walk", 0, "Film and Photography", 5, "past", -150, 40, 100),
    ("Summer Dance Showcase", 0, "Arts and Culture", 6, "past", -240, 350, 300),
    ("Founder Coffee Morning", 1, "Business", 7, "past", -75, 60, 0),
    ("Mango Tasting Festival", 2, "Food and Drink", 0, "past", -205, 300, 120),
    ("Community Clean Up Drive", 3, "Community", 3, "pending", 21, 80, 0),
    ("Short Film Screening", 0, "Film and Photography", 5, "pending", 40, 90, 180),
    ("Badminton Weekend League", 3, "Sports and Fitness", 8, "cancelled", 29, 64, 400),
    ("Data Skills Evening", 1, "Technology", 4, "rejected", 45, 50, 0),
    ("Beginner Calligraphy", 4, "Education", 9, "draft", 30, 20, 600),
]


class Command(BaseCommand):
    help = "Add development sample data: accounts, events, bookings, tickets, notifications."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            help="Password for new sample accounts. One is generated if you leave this out.",
        )
        parser.add_argument(
            "--reset-password", action="store_true",
            help="Also set this password on sample accounts that already exist.",
        )
        parser.add_argument(
            "--force", action="store_true",
            help="Run even though DEBUG is off. Never do this on a public site.",
        )

    def handle(self, *args, **options):
        if not (settings.DEBUG or options["force"]):
            raise CommandError(
                "This adds sample accounts, so it only runs with DJANGO_DEBUG=True. "
                "Never run it on a public site."
            )
        password = options["password"] or secrets.token_urlsafe(12)
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError("Password not accepted: " + " ".join(error.messages)) from None

        # All or nothing, so a failed run leaves no half-made data.
        with transaction.atomic():
            made = Seeder(password).run(options["reset_password"])

        self.stdout.write(
            f"Added: {made['users']} accounts, {made['categories']} categories, "
            f"{made['venues']} venues, {made['events']} events, {made['bookings']} bookings, "
            f"{made['tickets']} tickets, {made['notifications']} notifications."
        )
        self.stdout.write(
            "Sample accounts: demo_admin, demo_organizer1 to demo_organizer5, "
            "demo_visitor01 to demo_visitor15."
        )
        if made["users"] or options["reset_password"]:
            self.stdout.write(self.style.SUCCESS(f"Their password: {password}"))
            self.stdout.write("Write it down now. It is not saved anywhere readable.")
        else:
            self.stdout.write(
                "They already existed, so their password is unchanged. "
                "Use --reset-password to set a new one."
            )


class Seeder:
    def __init__(self, password: str):
        self.password = password
        self.User = get_user_model()
        self.now = timezone.now()
        # Fixed seed: every fresh database gets the same bookings.
        self.random = random.Random(2026)
        self.new_users = set()
        self.accounts = []

    def run(self, reset_password: bool) -> dict:
        before = self._counts()
        self.admin = self._user(ADMIN, "Demo", "Admin", Role.ADMIN)
        self.organizers = self._organizers()
        self.visitors = [
            self._user(f"demo_visitor{number:02d}", name, "Sample", Role.VISITOR)
            for number, name in enumerate(FIRST_NAMES, start=1)
        ]
        if reset_password:
            for user in self.accounts:
                user.set_password(self.password)
                user.save(update_fields=["password", "updated_at"])
        categories = self._categories()
        venues = self._venues()
        for row in EVENTS:
            self._event(row, categories, venues)
        if self.admin.username in self.new_users:
            notices.announce(
                [user.pk for user in self.accounts],
                "Welcome to EventEase",
                "This is sample data for trying the platform out.",
            )
            self._mark_some_read()
        after = self._counts()
        return {name: after[name] - before[name] for name in after}

    def _counts(self) -> dict:
        models = {
            "users": self.User, "categories": Category, "venues": Venue, "events": Event,
            "bookings": Registration, "tickets": Ticket, "notifications": Notification,
        }
        return {name: model.objects.count() for name, model in models.items()}

    # --- People ------------------------------------------------------------------
    def _user(self, username: str, first: str, last: str, role: str):
        email = f"{username}@example.com"
        user = self.User.objects.filter(username=username).first()
        if user is None:
            if self.User.objects.filter(email__iexact=email).exists():
                raise CommandError(f"Another account already uses {email}. Nothing was added.")
            user = self.User.objects.create_user(
                username, email, self.password, first_name=first, last_name=last, role=role
            )
            self.new_users.add(username)
        elif user.email != email or user.role != role:
            # Never take over an account somebody really made.
            raise CommandError(
                f"The username {username} is taken by a different account. Nothing was added."
            )
        self.accounts.append(user)
        return user

    def _organizers(self) -> list:
        profiles, waiting = [], []
        for number, (name, about, approved) in enumerate(ORGANIZERS, start=1):
            user = self._user(f"demo_organizer{number}", name.split()[-1], "Team", Role.ORGANIZER)
            profile, created = OrganizerProfile.objects.get_or_create(
                user=user,
                defaults={
                    "organization_name": name,
                    "description": about,
                    "contact_email": user.email,
                    "contact_phone": "+910000000000",
                },
            )
            if created:
                if approved:
                    waiting.append(profile.pk)
                else:
                    notices.organizer_waiting(profile)
            profiles.append(profile)
        organizer_services.decide(
            OrganizerProfile.objects.filter(pk__in=waiting), ApprovalStatus.APPROVED, self.admin
        )
        for profile in profiles:
            profile.refresh_from_db()
        return profiles

    # --- Catalogue ---------------------------------------------------------------
    def _categories(self) -> dict:
        found = {}
        for name, description in CATEGORIES:
            category = Category.objects.filter(name__iexact=name).first()
            found[name] = category or Category.objects.create(name=name, description=description)
        return found

    def _venues(self) -> list:
        found = []
        for number, (name, city, state, capacity) in enumerate(VENUES, start=1):
            venue = Venue.objects.filter(name__iexact=name, city__iexact=city).first()
            found.append(venue or Venue.objects.create(
                name=name, city=city, state=state, capacity=capacity,
                address=f"{number} Sample Road", postal_code="000000",
                description="A made-up venue for sample data.",
            ))
        return found

    # --- Events and bookings -----------------------------------------------------
    def _at(self, days: int, hour: int = 18) -> datetime:
        day = timezone.localdate() + timedelta(days=days)
        return timezone.make_aware(datetime.combine(day, time(hour)))

    def _event(self, row, categories, venues) -> None:
        title, organizer_index, category, venue_index, state, days, capacity, price = row
        organizer = self.organizers[organizer_index]
        if Event.objects.filter(organizer=organizer, title=title).exists():
            return
        # "soon" starts in two to three hours, so check-in can be tried straight away.
        soon = timezone.localtime(self.now + timedelta(hours=3))
        start = soon.replace(minute=0, second=0, microsecond=0) if state == "soon" else self._at(days)
        end = start + timedelta(hours=4)
        venue = None if venue_index is None else venues[venue_index]
        event = Event(
            organizer=organizer,
            category=categories[category],
            venue=venue,
            event_type=EventType.ONLINE if venue is None else EventType.IN_PERSON,
            title=title,
            description=(
                f"{title} is a made-up event from the EventEase sample data. "
                f"It is organized by {organizer.organization_name}.\n\n"
                "Use it to try booking, tickets, check-in and the reports."
            ),
            start_date=start,
            end_date=end,
            registration_start=min(start, self.now) - timedelta(days=45),
            registration_end=start - timedelta(hours=1),
            capacity=min(capacity, venue.capacity) if venue else capacity,
            ticket_price=Decimal(price),
        )
        if state == "past":
            event.status = EventStatus.PUBLISHED
            event.approval_status = ReviewStatus.APPROVED
        event.full_clean()
        event.save()

        if state == "past":
            self._history(event)
            return
        if state == "draft":
            return
        event_services.submit_for_review(event, organizer.user)
        one = Event.objects.filter(pk=event.pk)
        if state == "pending":
            return
        if state == "rejected":
            event_services.reject_events(one, self.admin)
            return
        event_services.approve_events(one, self.admin)
        event_services.publish(event, organizer.user)
        if state == "featured":
            event_services.set_featured(one, True, self.admin)
        self._book(event)
        if state == "cancelled":
            event.refresh_from_db()
            event_services.cancel(event, organizer.user)
        elif title == "Winter Music Night":
            # One cancelled booking, so that state can be seen too.
            latest = Registration.objects.active().filter(event=event).order_by("-pk").first()
            booking_services.cancel_booking(latest.pk, latest.visitor)

    def _guests(self, event) -> list:
        """A few visitors and how many places each wants, within the capacity."""
        limit = min(PlatformSettings.load().max_tickets_per_booking, 3)
        guests, left = [], event.capacity
        for visitor in self.random.sample(self.visitors, self.random.randint(4, 9)):
            quantity = min(self.random.randint(1, limit), left)
            if quantity and visitor.is_active:
                guests.append((visitor, quantity))
                left -= quantity
        return guests

    def _book(self, event) -> None:
        for visitor, quantity in self._guests(event):
            booking = booking_services.book(
                visitor, event.pk, quantity, event.ticket_price * quantity
            )
            # Spread the bookings over the past weeks, for the charts.
            made = self.now - timedelta(days=self.random.randint(0, 40), hours=1)
            Registration.objects.filter(pk=booking.pk).update(created_at=made)
            booking.tickets.update(generated_at=made)

    def _history(self, event) -> None:
        """Bookings and entries of an event that is over. No notices: it is old news."""
        for visitor, quantity in self._guests(event):
            total = event.ticket_price * quantity
            booking = Registration.objects.create(
                event=event, visitor=visitor, number_of_tickets=quantity, total_amount=total,
                booking_status=BookingStatus.RESERVED if total else BookingStatus.CONFIRMED,
            )
            tickets = ticket_services.issue(booking)
            made = event.start_date - timedelta(days=self.random.randint(3, 30))
            Registration.objects.filter(pk=booking.pk).update(created_at=made)
            booking.tickets.update(generated_at=made)
            # Most people turned up.
            for ticket in tickets:
                if self.random.random() > 0.8:
                    continue
                entry = CheckIn.objects.create(
                    ticket=ticket, event=event, checked_in_by=event.organizer.user,
                    status=CheckInStatus.ADMITTED_UNPAID if total else CheckInStatus.ADMITTED,
                )
                arrived = event.start_date - timedelta(minutes=self.random.randint(0, 45))
                CheckIn.objects.filter(pk=entry.pk).update(checkin_time=arrived)
                Ticket.objects.filter(pk=ticket.pk).update(ticket_status=TicketStatus.USED)

    def _mark_some_read(self) -> None:
        notes = Notification.objects.filter(recipient__in=self.accounts)
        read = [pk for index, pk in enumerate(notes.values_list("pk", flat=True)) if index % 2]
        Notification.objects.filter(pk__in=read).update(is_read=True)
