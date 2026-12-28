"""All changes to bookings happen here, each inside one write transaction.

SQLite is set to start transactions with BEGIN IMMEDIATE (see settings), so only
one booking can check the seats and save at a time.
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from administration.audit import record
from administration.models import PlatformSettings
from events.models import Event
from notifications import services as notices
from tickets import services as ticket_services

from .models import BookingStatus, Registration


class BookingError(Exception):
    """The booking was refused. The message is safe to show."""


class AlreadyBooked(BookingError):
    def __init__(self, registration: Registration):
        super().__init__("You already have a booking for this event.")
        self.registration = registration


class PriceChanged(BookingError):
    pass


@transaction.atomic
def book(visitor, event_pk: int, quantity: int, expected_total: Decimal) -> Registration:
    if not (visitor.is_active and visitor.is_visitor):
        raise BookingError("Only visitor accounts can book events.")
    event = Event.objects.public().filter(pk=event_pk).first()
    if event is None:
        raise BookingError("This event is not available for booking.")
    existing = Registration.objects.active().filter(event=event, visitor=visitor).first()
    if existing:
        raise AlreadyBooked(existing)
    if event.registration_state != "open":
        raise BookingError("Registration is not open for this event.")
    limit = PlatformSettings.load().max_tickets_per_booking
    if not 1 <= quantity <= limit:
        raise BookingError(f"Choose between 1 and {limit} tickets.")
    left = event.seats_left
    if left == 0:
        raise BookingError("This event is sold out.")
    if quantity > left:
        raise BookingError(f"Only {left} place{'s' if left != 1 else ''} left.")
    total = event.ticket_price * quantity
    if total != expected_total:
        raise PriceChanged("The price changed. Check the new total before confirming.")
    registration = Registration.objects.create(
        event=event,
        visitor=visitor,
        number_of_tickets=quantity,
        total_amount=total,
        booking_status=BookingStatus.RESERVED if total else BookingStatus.CONFIRMED,
    )
    # Same transaction: a booking is never saved without its tickets.
    ticket_services.issue(registration)
    notices.booking_made(registration)
    return registration


@transaction.atomic
def cancel_all(queryset) -> int:
    """Cancel every active booking in the queryset, with its tickets."""
    active = queryset.active()
    # Notices and tickets first: afterwards these bookings no longer count as active.
    notices.bookings_cancelled(active)
    ticket_services.cancel_for(active)
    return active.update(
        booking_status=BookingStatus.CANCELLED, cancelled_at=timezone.now()
    )


@transaction.atomic
def cancel_booking(registration_pk: int, visitor) -> None:
    registration = Registration.objects.select_related("event").get(
        pk=registration_pk, visitor=visitor
    )
    if not registration.can_cancel:
        raise BookingError("This booking can no longer be cancelled.")
    cancel_all(Registration.objects.filter(pk=registration.pk))
    notices.visitor_cancelled(registration)


def admin_can_cancel(registration) -> bool:
    return (
        registration.booking_status != BookingStatus.CANCELLED
        and not registration.event.is_over
        and not registration.has_check_ins
    )


@transaction.atomic
def admin_cancel(registration_pk: int, actor) -> None:
    registration = Registration.objects.select_related("event").get(pk=registration_pk)
    if not admin_can_cancel(registration):
        raise BookingError(
            "This booking cannot be cancelled: it is already cancelled, the event has ended, "
            "or one of its tickets has been used."
        )
    cancel_all(Registration.objects.filter(pk=registration.pk))
    record(actor, "Cancelled booking", registration.registration_number)


def booking_totals(queryset) -> dict:
    """Counts for dashboards. Reserved value is money that has NOT been received."""
    active = queryset.active()
    reserved = active.filter(booking_status=BookingStatus.RESERVED)
    return {
        "registrations": active.count(),
        "tickets": active.aggregate(total=Sum("number_of_tickets"))["total"] or 0,
        "reserved_value": reserved.aggregate(total=Sum("total_amount"))["total"] or Decimal("0"),
    }
