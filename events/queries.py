"""Read queries shared by the public pages."""
from django.db.models import Count, Q

from categories.models import Category

from .models import Event


def public_cards():
    """Visible, unfinished events with everything an event card needs."""
    return Event.objects.public().upcoming().select_related("category", "venue", "organizer")


def active_categories():
    """Active categories, busiest first, with their number of visible events."""
    visible = Event.objects.public().upcoming()
    return (
        Category.objects.filter(is_active=True)
        .annotate(event_count=Count("events", filter=Q(events__in=visible)))
        .order_by("-event_count", "name")
    )
