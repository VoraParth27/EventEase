from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.validators import phone_validator


class AuditLog(models.Model):
    """Who changed what. Rows are only ever added."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    # Kept as text too, so the entry still reads if the account is removed.
    actor_name = models.CharField(max_length=150)
    action = models.CharField(max_length=80)
    target = models.CharField(max_length=200, blank=True)
    details = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "audit log entry"
        verbose_name_plural = "audit log entries"
        indexes = [models.Index(fields=["created_at"], name="audit_created_idx")]

    def __str__(self) -> str:
        return f"{self.actor_name}: {self.action} {self.target}".strip()


class PlatformSettings(models.Model):
    """The one row of settings an administrator can change."""

    support_email = models.EmailField(blank=True, help_text="Shown on the contact page.")
    support_phone = models.CharField(
        max_length=16, blank=True, validators=[phone_validator],
        help_text="Shown on the contact page.",
    )
    max_tickets_per_booking = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text="From 1 to 10. Bookings already made are not changed.",
    )
    checkin_opens_hours = models.PositiveSmallIntegerField(
        "check-in opens (hours before start)",
        blank=True, null=True, validators=[MaxValueValidator(720)],
        help_text="Leave empty to use the server's default.",
    )
    reminder_hours = models.PositiveSmallIntegerField(
        "remind visitors (hours before start)",
        default=48, validators=[MinValueValidator(1), MaxValueValidator(336)],
        help_text="Used by the send_reminders command.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "platform settings"

    def __str__(self) -> str:
        return "Platform settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> "PlatformSettings":
        """The saved row, or the defaults. Reading never writes."""
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    @property
    def opens_hours(self) -> int:
        if self.checkin_opens_hours is None:
            return settings.CHECKIN_OPENS_HOURS_BEFORE
        return self.checkin_opens_hours
