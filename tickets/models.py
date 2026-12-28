import secrets

from django.db import models

from registrations.models import REFERENCE_ALPHABET, BookingStatus

QR_PREFIX = "EVENTEASE:"


def new_ticket_number() -> str:
    return "TKT-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(10))


def new_verification_code() -> str:
    """Unguessable, so a QR code cannot be made up from a ticket number."""
    return secrets.token_urlsafe(24)


class TicketStatus(models.TextChoices):
    VALID = "valid", "Valid"
    USED = "used", "Used"  # admitted at the door
    CANCELLED = "cancelled", "Cancelled"


class Ticket(models.Model):
    """One entry to one event. A booking for three places has three tickets."""

    registration = models.ForeignKey(
        "registrations.Registration", on_delete=models.PROTECT, related_name="tickets"
    )
    ticket_number = models.CharField(
        max_length=16, unique=True, default=new_ticket_number, editable=False
    )
    # The QR image is drawn from this when needed. No image file is stored, because
    # anyone who had a file's address could open it.
    qr_code = models.CharField(
        "QR verification code",
        max_length=40,
        unique=True,
        default=new_verification_code,
        editable=False,
    )
    ticket_status = models.CharField(
        max_length=10, choices=TicketStatus.choices, default=TicketStatus.VALID
    )
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ticket_status__in=TicketStatus.values),
                name="tickets_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.ticket_number

    @property
    def qr_payload(self) -> str:
        """What the QR code holds: a reference only, nothing about the person."""
        return QR_PREFIX + self.qr_code

    @property
    def state(self) -> tuple[str, str]:
        """Label and colour shown to people."""
        event = self.registration.event
        if event.status == "cancelled":
            return "Event cancelled", "danger"
        if self.ticket_status == TicketStatus.CANCELLED:
            return "Cancelled", "danger"
        if self.ticket_status == TicketStatus.USED:
            return "Checked in", "info"
        if event.is_over:
            return "Expired", "neutral"
        return "Valid", "success"

    @property
    def is_usable(self) -> bool:
        """True while the ticket can still get someone in."""
        return self.state[0] == "Valid"

    @property
    def is_unpaid(self) -> bool:
        return self.registration.booking_status == BookingStatus.RESERVED
