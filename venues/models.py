from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from accounts.uploads import venue_image_path
from accounts.validators import image_extension_validator, validate_image_size


class Venue(models.Model):
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=80)
    country = models.CharField(max_length=80, default="India")
    postal_code = models.CharField(max_length=12)
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    description = models.TextField(blank=True, max_length=1000)
    image = models.ImageField(
        upload_to=venue_image_path,
        blank=True,
        validators=[image_extension_validator, validate_image_size],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["city", "name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                Lower("city"),
                name="venues_name_city_ci_unique",
                violation_error_message="This venue is already listed in that city.",
            ),
            models.CheckConstraint(
                condition=models.Q(capacity__gte=1), name="venues_capacity_positive"
            ),
        ]
        indexes = [models.Index(fields=["city"], name="venues_city_idx")]

    def __str__(self) -> str:
        return f"{self.name}, {self.city}"
