from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Lower

from .uploads import profile_image_path
from .validators import image_extension_validator, phone_validator, validate_image_size


class Role(models.TextChoices):
    VISITOR = "visitor", "Visitor"
    ORGANIZER = "organizer", "Organizer"
    ADMIN = "admin", "Administrator"


class EventEaseUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Custom user. Password hashing and is_active come from AbstractUser."""

    email = models.EmailField("email address")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.VISITOR)
    phone = models.CharField(max_length=16, blank=True, validators=[phone_validator])
    profile_image = models.ImageField(
        upload_to=profile_image_path,
        blank=True,
        validators=[image_extension_validator, validate_image_size],
    )
    # Organizers may switch off the notices about each new or cancelled booking.
    notify_bookings = models.BooleanField(
        "tell me about new and cancelled bookings", default=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = EventEaseUserManager()

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="accounts_user_email_ci_unique",
                violation_error_message="An account with this email already exists.",
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values),
                name="accounts_user_role_valid",
            ),
        ]
        indexes = [models.Index(fields=["role"], name="accounts_user_role_idx")]

    def save(self, *args, **kwargs):
        # A superuser is always an administrator.
        if self.is_superuser:
            self.role = Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_visitor(self) -> bool:
        return self.role == Role.VISITOR

    @property
    def is_organizer(self) -> bool:
        return self.role == Role.ORGANIZER

    @property
    def is_platform_admin(self) -> bool:
        return self.role == Role.ADMIN
