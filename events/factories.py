"""Small helpers that build records for tests."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from accounts.models import Role, User
from categories.models import Category
from organizers.models import ApprovalStatus, OrganizerProfile
from venues.models import Venue

from .models import Event, EventStatus, ReviewStatus

PASSWORD = "A-long-test-passphrase-42"


def make_organizer(username="org", approval=ApprovalStatus.APPROVED) -> OrganizerProfile:
    user = User.objects.create_user(
        username, f"{username}@example.com", PASSWORD, role=Role.ORGANIZER
    )
    return OrganizerProfile.objects.create(
        user=user,
        organization_name=f"{username} events",
        contact_email=f"{username}@example.com",
        contact_phone="+910000000000",
        approval_status=approval,
    )


def make_category(name="Music", **extra) -> Category:
    return Category.objects.create(name=name, **extra)


def make_venue(name="Town Hall", capacity=200) -> Venue:
    return Venue.objects.create(
        name=name,
        address="1 Sample Road",
        city="Sample City",
        state="Sample State",
        postal_code="000000",
        capacity=capacity,
    )


def make_event(organizer, category=None, venue=None, **extra) -> Event:
    now = timezone.now()
    values = {
        "title": "Sample Night",
        "description": "An evening of sample things.",
        "start_date": now + timedelta(days=10),
        "end_date": now + timedelta(days=10, hours=3),
        "registration_start": now,
        "registration_end": now + timedelta(days=9),
        "capacity": 100,
        "ticket_price": Decimal("250.00"),
    }
    values.update(extra)
    return Event.objects.create(
        organizer=organizer,
        category=category or Category.objects.first() or make_category(),
        venue=venue or Venue.objects.first() or make_venue(),
        **values,
    )


def make_public_event(organizer, **extra) -> Event:
    extra.setdefault("status", EventStatus.PUBLISHED)
    extra.setdefault("approval_status", ReviewStatus.APPROVED)
    return make_event(organizer, **extra)
