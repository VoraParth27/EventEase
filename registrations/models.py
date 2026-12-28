import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

MAX_TICKETS_PER_BOOKING = 10

# No 0/O or 1/I/L, so a reference can be read out without confusion.
REFERENCE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def new_registration_number() -> str:
    return "EE-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(8))


class BookingStatus(models.TextChoices):
    CONFIRMED = "confirmed", "Confirmed"  # free events
    RESERVED = "reserved", "Reserved, unpaid"  # paid events: no payment is taken
    CANCELLED = "cancelled", "Cancelled"


class RegistrationQuerySet(models.QuerySet):
    def active(self):
        """Bookings that hold seats."""
        return self.exclude(booking_status=BookingStatus.CANCELLED)


class Registration(models.Model):
    # PROTECT: booking history must not vanish with an event or an account.
    event = models.ForeignKey(
        "events.Event", on_delete=models.PROTECT, related_name="registrations"
    )
    visitor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="registrations"
    )
    registration_number = models.CharField(
        max_length=16, unique=True, default=new_registration_number, editable=False
    )
    number_of_tickets = models.PositiveSmallIntegerField()
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    booking_status = models.CharField(max_length=10, choices=BookingStatus.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(blank=True, null=True)

    objects = RegistrationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "visitor"],
                condition=~models.Q(booking_status=BookingStatus.CANCELLED),
                name="registrations_one_active_per_visitor",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    number_of_tickets__gte=1, number_of_tickets__lte=MAX_TICKETS_PER_BOOKING
                ),
                name="registrations_ticket_count_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0), name="registrations_total_not_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(booking_status__in=BookingStatus.values),
                name="registrations_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["event", "booking_status"], name="registrations_event_idx"),
            models.Index(fields=["visitor", "created_at"], name="registrations_visitor_idx"),
        ]

    def __str__(self) -> str:
        return self.registration_number

    @property
    def can_cancel(self) -> bool:
        return (
            self.booking_status != BookingStatus.CANCELLED
            and self.event.status != "cancelled"
            and self.event.start_date > timezone.now()
            # Doors can open before the start time.
            and not self.has_check_ins
        )

    @property
    def has_check_ins(self) -> bool:
        return self.tickets.filter(checkin__isnull=False).exists()

    @property
    def state(self) -> tuple[str, str]:
        """Label and colour shown to people."""
        if self.event.status == "cancelled":
            return "Event cancelled", "danger"
        if self.booking_status == BookingStatus.CANCELLED:
            return "Cancelled", "danger"
        if self.event.is_over:
            return "Completed", "neutral"
        if self.booking_status == BookingStatus.RESERVED:
            return "Reserved, unpaid", "warning"
        return "Confirmed", "success"
