"""Filtering and sorting for the public explore page."""
from datetime import datetime, time, timedelta

from django.utils import timezone

from venues.models import Venue

from .models import EventType


def city_choices() -> list[tuple[str, str]]:
    """Venue cities, listed once even if they were typed with different capitals."""
    cities: dict[str, str] = {}
    for city in Venue.objects.order_by("city").values_list("city", flat=True):
        cities.setdefault(city.strip().casefold(), city)
    return [(city, city) for city in cities.values()]


def apply_filters(events, filters: dict):
    """Narrow ``events`` using a search form's cleaned_data.

    Fields that failed validation are missing from ``filters`` and are ignored.
    """
    if filters.get("q"):
        events = events.filter(title__icontains=filters["q"])
    if filters.get("category"):
        events = events.filter(category=filters["category"])
    if filters.get("city"):
        # An online event has no city, even if a venue was once attached to it.
        events = events.filter(venue__city__iexact=filters["city"]).exclude(
            event_type=EventType.ONLINE
        )
    if filters.get("type"):
        events = events.filter(event_type=filters["type"])
    if filters.get("date"):
        # Any event running at some point during that local day.
        day_start = timezone.make_aware(datetime.combine(filters["date"], time.min))
        events = events.filter(
            start_date__lt=day_start + timedelta(days=1), end_date__gte=day_start
        )
    if filters.get("sort") == "newest":
        return events.order_by("-created_at", "-pk")
    return events.order_by("start_date", "pk")
