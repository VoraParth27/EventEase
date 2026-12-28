"""Figures for the server-drawn charts. No chart library: the page is plain HTML."""
from datetime import datetime

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.urls import reverse
from django.utils import formats, timezone

from checkin.models import CheckIn
from registrations.models import BookingStatus

MONTHS = 12
TOP_EVENTS = 8


def month_starts(count: int = MONTHS) -> list[datetime]:
    """The first moment of each of the last `count` months, oldest first, local time."""
    today = timezone.localdate()
    year, month = today.year, today.month
    starts = []
    for _ in range(count):
        starts.append(timezone.make_aware(datetime(year, month, 1)))
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    return starts[::-1]


def money(value) -> str:
    return f"{settings.CURRENCY_SYMBOL}{value:,.2f}"


def _compact(value: float) -> str:
    for size, suffix in ((1_000_000, "M"), (1_000, "K")):
        if value >= size:
            return f"{value / size:.1f}".removesuffix(".0") + suffix
    return f"{value:.0f}"


def _axis_top(highest: float) -> float:
    """A round number at or above the highest value, whose half is round too."""
    scale = 1
    while True:
        for step in (2, 4, 6, 8, 10):
            if step * scale >= highest:
                return step * scale
        scale *= 10


def column_chart(key: str, title: str, note: str, starts, values, is_money=False) -> dict:
    numbers = [float(value) for value in values]
    highest = max(numbers, default=0)
    top = _axis_top(highest)
    symbol = settings.CURRENCY_SYMBOL if is_money else ""
    # Label only the peak, and the current month when there is room beside it.
    peak = max((i for i, n in enumerate(numbers) if n == highest), default=0)
    last = len(numbers) - 1
    labelled = {peak} | ({last} if last - peak > 1 else set())
    columns = []
    for index, (start, value, number) in enumerate(zip(starts, values, numbers)):
        columns.append({
            "short": formats.date_format(start, "M"),
            "full": formats.date_format(start, "F Y"),
            "text": money(value) if is_money else str(value),
            "height": f"{number / top * 100:.2f}",
            "label": symbol + _compact(number) if number and index in labelled else "",
        })
    return {
        "id": key,
        "title": title,
        "note": note,
        "columns": columns,
        "ticks": [symbol + _compact(top), symbol + _compact(top / 2), "0"],
        "total": money(sum(values)) if is_money else str(sum(values)),
        "has_data": highest > 0,
    }


def monthly_charts(registrations) -> list[dict]:
    """Active bookings by the month they were made. Cancelled ones are left out."""
    starts = month_starts()
    rows = (
        registrations.active()
        .filter(created_at__gte=starts[0])
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(bookings=Count("pk"), tickets=Sum("number_of_tickets"),
                  value=Sum("total_amount"))
        .order_by("month")
    )
    found = {(row["month"].year, row["month"].month): row for row in rows}

    def series(field):
        return [found.get((start.year, start.month), {}).get(field) or 0 for start in starts]

    return [
        column_chart("bookings", "Monthly registrations",
                     "Bookings made, last 12 months.", starts, series("bookings")),
        column_chart("tickets", "Ticket sales",
                     "Tickets booked, last 12 months.", starts, series("tickets")),
        column_chart("value", "Revenue overview",
                     "Value of bookings. Nothing has been paid: no payments are taken.",
                     starts, series("value"), is_money=True),
    ]


def event_performance(events, url_name: str) -> list[dict]:
    """The events with the most places booked."""
    top = list(
        events.annotate(
            booked=Sum(
                "registrations__number_of_tickets",
                filter=~Q(registrations__booking_status=BookingStatus.CANCELLED),
                default=0,
            )
        )
        .filter(booked__gt=0)
        .order_by("-booked", "title", "pk")[:TOP_EVENTS]
    )
    entered = dict(
        CheckIn.objects.filter(event__in=[event.pk for event in top])
        .values_list("event_id")
        .annotate(total=Count("pk"))
        .order_by()
    )
    return [
        {
            "title": event.title,
            "url": reverse(url_name, args=[event.pk]),
            "booked": event.booked,
            "capacity": event.capacity,
            "percent": min(round(event.booked * 100 / event.capacity), 100),
            "checked_in": entered.get(event.pk, 0),
        }
        for event in top
    ]
