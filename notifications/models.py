from django.conf import settings
from django.db import models


class NotificationType(models.TextChoices):
    BOOKING = "booking", "Booking"
    TICKET = "ticket", "Tickets"
    APPROVAL = "approval", "Approval"
    EVENT_UPDATE = "event_update", "Event update"
    CANCELLATION = "cancellation", "Cancellation"
    REMINDER = "reminder", "Reminder"
    ANNOUNCEMENT = "announcement", "Announcement"


class Notification(models.Model):
    """A message shown inside EventEase. Nothing is emailed or pushed."""

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(max_length=15, choices=NotificationType.choices)
    # A path inside this site, written by the server.
    link = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    # Set when the same notice must never be created twice, as for reminders.
    dedupe_key = models.CharField(max_length=80, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "dedupe_key"],
                condition=~models.Q(dedupe_key=""),
                name="notifications_unique_key",
            ),
            models.CheckConstraint(
                condition=models.Q(notification_type__in=NotificationType.values),
                name="notifications_type_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient", "is_read"], name="notifications_unread_idx"),
        ]

    def __str__(self) -> str:
        return self.title
