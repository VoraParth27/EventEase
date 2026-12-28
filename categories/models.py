from django.db import models
from django.db.models.functions import Lower

from accounts.uploads import category_image_path
from accounts.validators import image_extension_validator, validate_image_size
from core.slugs import unique_slug


class Category(models.Model):
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=100, unique=True, blank=True, allow_unicode=True)
    description = models.TextField(blank=True, max_length=500)
    image = models.ImageField(
        upload_to=category_image_path,
        blank=True,
        validators=[image_extension_validator, validate_image_size],
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="categories_name_ci_unique",
                violation_error_message="A category with this name already exists.",
            )
        ]
        indexes = [models.Index(fields=["is_active"], name="categories_active_idx")]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name, fallback="category")
        super().save(*args, **kwargs)
