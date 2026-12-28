"""Read queries shared by the public pages."""
from django.db.models import Count, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce

from categories.models import Category
from registrations.models import Registration
from venues.models import Venue

from .models import Event, EventType


def public_cards():
    """Visible, unfinished events with everything an event card needs."""
    # Counted in the same query, so a page of cards does not ask once per card.
    taken = (
        Registration.objects.active()
        .filter(event=OuterRef("pk"))
        .order_by()
        .values("event")
        .annotate(total=Sum("number_of_tickets"))
        .values("total")
    )
    return (
        Event.objects.public()
        .upcoming()
        .select_related("category", "venue", "organizer")
        .annotate(seats_taken=Coalesce(Subquery(taken), 0))
    )


def venue_events(venue):
    """Visible, unfinished events people attend at this venue."""
    return public_cards().filter(venue=venue).exclude(event_type=EventType.ONLINE)


def listed_venues():
    """Every venue, with its number of visible events."""
    visible = Event.objects.public().upcoming().exclude(event_type=EventType.ONLINE)
    return Venue.objects.annotate(
        event_count=Count("events", filter=Q(events__in=visible))
    ).order_by("city", "name", "pk")


def active_categories():
    """Active categories, busiest first, with their number of visible events."""
    visible = Event.objects.public().upcoming()
    return (
        Category.objects.filter(is_active=True)
        .annotate(event_count=Count("events", filter=Q(events__in=visible)))
        .order_by("-event_count", "name")
    )
