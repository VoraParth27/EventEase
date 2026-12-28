from django.conf import settings
from django.db import models

from accounts.uploads import organizer_logo_path
from accounts.validators import image_extension_validator, phone_validator, validate_image_size


class ApprovalStatus(models.TextChoices):
    PENDING = "pending", "Pending approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class OrganizerProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="organizer_profile"
    )
    organization_name = models.CharField(max_length=150)
    description = models.TextField(blank=True, max_length=2000)
    website = models.URLField(blank=True)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=16, validators=[phone_validator])
    logo = models.ImageField(
        upload_to=organizer_logo_path,
        blank=True,
        validators=[image_extension_validator, validate_image_size],
    )
    approval_status = models.CharField(
        max_length=10, choices=ApprovalStatus.choices, default=ApprovalStatus.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["organization_name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(approval_status__in=ApprovalStatus.values),
                name="organizers_profile_status_valid",
            )
        ]
        indexes = [models.Index(fields=["approval_status"], name="organizers_status_idx")]

    def __str__(self) -> str:
        return self.organization_name

    @property
    def is_approved(self) -> bool:
        return self.approval_status == ApprovalStatus.APPROVED
