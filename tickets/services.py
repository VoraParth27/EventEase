"""Creating and cancelling tickets. Call these inside the booking's transaction."""
from .models import Ticket, TicketStatus


def issue(registration) -> list[Ticket]:
    """Create whatever tickets the booking is still missing."""
    missing = registration.number_of_tickets - registration.tickets.count()
    return Ticket.objects.bulk_create(
        [Ticket(registration=registration) for _ in range(max(missing, 0))]
    )


def cancel_for(registrations) -> int:
    """Cancel the tickets of every booking in the queryset."""
    return Ticket.objects.filter(registration__in=registrations).update(
        ticket_status=TicketStatus.CANCELLED
    )
