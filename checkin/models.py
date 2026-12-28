from django.conf import settings
from django.db import models


class CheckInStatus(models.TextChoices):
    ADMITTED = "admitted", "Admitted"
    ADMITTED_UNPAID = "admitted_unpaid", "Admitted, unpaid"


class CheckIn(models.Model):
    """One entry at the door. A ticket can have only one."""

    ticket = models.OneToOneField(
        "tickets.Ticket", on_delete=models.PROTECT, related_name="checkin"
    )
    event = models.ForeignKey("events.Event", on_delete=models.PROTECT, related_name="checkins")
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="checkins_made"
    )
    checkin_time = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=15, choices=CheckInStatus.choices)

    class Meta:
        ordering = ["-checkin_time", "-pk"]
        verbose_name = "check-in"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=CheckInStatus.values),
                name="checkin_status_valid",
            ),
        ]
        indexes = [models.Index(fields=["event", "checkin_time"], name="checkin_event_idx")]

    def __str__(self) -> str:
        return f"{self.ticket} at {self.checkin_time:%Y-%m-%d %H:%M}"
