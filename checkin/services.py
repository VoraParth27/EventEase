"""Door rules. Admitting someone happens only here, inside one write transaction.

SQLite starts the transaction with BEGIN IMMEDIATE (see settings), so two doors
cannot both admit the same ticket.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import formats, timezone

from administration.models import PlatformSettings
from events.models import Event, EventStatus
from tickets.models import QR_PREFIX, Ticket, TicketStatus

from .models import CheckIn, CheckInStatus


class CheckInRefused(Exception):
    """The person must not be admitted. The message is safe to show."""


class UnpaidNotConfirmed(CheckInRefused):
    pass


def events_for(user):
    """Events whose door this person may work: their own, or all for an administrator."""
    if user.is_platform_admin:
        return Event.objects.all()
    return Event.objects.filter(organizer__user=user)


def _when(value) -> str:
    return formats.date_format(timezone.localtime(value), "j M Y, g:i A")


def opens_at(event):
    return event.start_date - timedelta(hours=PlatformSettings.load().opens_hours)


def door_problem(event) -> str:
    """Why nobody can be admitted to this event right now, or an empty string."""
    if event.status == EventStatus.CANCELLED:
        return "This event was cancelled."
    if event.status != EventStatus.PUBLISHED:
        return "This event is not published, so check-in is closed."
    if event.is_over:
        return "This event has ended."
    if timezone.now() < opens_at(event):
        return f"Check-in opens on {_when(opens_at(event))}."
    return ""


def refusal(ticket: Ticket, event) -> str:
    """Why this ticket cannot be admitted to this event, or an empty string."""
    if ticket.registration.event_id != event.pk:
        return "This ticket is not for this event."
    if ticket.ticket_status == TicketStatus.CANCELLED:
        return "This ticket was cancelled."
    entry = CheckIn.objects.filter(ticket=ticket).select_related("checked_in_by").first()
    if entry:
        staff = entry.checked_in_by.get_full_name() or entry.checked_in_by.username
        return f"Already checked in on {_when(entry.checkin_time)} by {staff}."
    return door_problem(event)


@transaction.atomic
def admit(ticket_pk: int, event_pk: int, staff, unpaid_confirmed: bool = False) -> CheckIn:
    if not (staff.is_active and (staff.is_organizer or staff.is_platform_admin)):
        raise CheckInRefused("You cannot check people in.")
    event = events_for(staff).filter(pk=event_pk).first()
    ticket = Ticket.objects.select_related("registration__event").filter(pk=ticket_pk).first()
    if event is None or ticket is None:
        raise CheckInRefused("That ticket or event was not found.")
    problem = refusal(ticket, event)
    if problem:
        raise CheckInRefused(problem)
    unpaid = ticket.is_unpaid
    if unpaid and not unpaid_confirmed:
        raise UnpaidNotConfirmed("This ticket is UNPAID. Tick the box to admit it anyway.")
    entry = CheckIn.objects.create(
        ticket=ticket,
        event=event,
        checked_in_by=staff,
        status=CheckInStatus.ADMITTED_UNPAID if unpaid else CheckInStatus.ADMITTED,
    )
    ticket.ticket_status = TicketStatus.USED
    ticket.save(update_fields=["ticket_status"])
    return entry


def find_tickets(event, text: str, user) -> list[Ticket]:
    """Tickets matching a scanned code, a number, a booking reference or a name.

    Raises CheckInRefused with a reason when there is nothing to show.
    """
    text = text.strip()
    everything = Ticket.objects.select_related(
        "registration", "registration__visitor", "registration__event", "checkin"
    )
    scanned = text.upper().startswith(QR_PREFIX)
    number = text.upper()

    if scanned or number.startswith("TKT-"):
        if scanned:
            # The code itself is case-sensitive.
            ticket = everything.filter(qr_code=text[len(QR_PREFIX):]).first()
            unknown = "Not a valid EventEase ticket."
        else:
            ticket = everything.filter(ticket_number=number).first()
            unknown = "No ticket has that number."
        if ticket is None:
            raise CheckInRefused(unknown)
        if ticket.registration.event_id != event.pk:
            other = ticket.registration.event
            # Name the other event only to someone allowed to see it.
            if events_for(user).filter(pk=other.pk).exists():
                raise CheckInRefused(f"This ticket is for “{other.title}”, not this event.")
            if scanned:
                raise CheckInRefused("This ticket is not for this event.")
            raise CheckInRefused(unknown)
        return [ticket]

    tickets = everything.filter(registration__event=event)
    if number.startswith("EE-"):
        tickets = tickets.filter(registration__registration_number=number)
    else:
        if len(text) < 2:
            raise CheckInRefused("Type at least two characters.")
        for word in text.split():
            tickets = tickets.filter(
                Q(registration__visitor__first_name__icontains=word)
                | Q(registration__visitor__last_name__icontains=word)
                | Q(registration__visitor__username__icontains=word)
                | Q(registration__visitor__email__icontains=word)
            )
    found = list(tickets.order_by("registration__visitor__first_name", "pk")[:50])
    if not found:
        raise CheckInRefused("No ticket for this event matches that.")
    return found
