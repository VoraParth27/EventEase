"""Validators shared by image upload fields."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator
from django.template.defaultfilters import filesizeformat

image_extension_validator = FileExtensionValidator(["jpg", "jpeg", "png", "webp"])

phone_validator = RegexValidator(
    regex=r"^\+?[0-9]{7,15}$",
    message="Enter 7 to 15 digits, optionally starting with +. No spaces or dashes.",
)


ALLOWED_IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")


def validate_image_size(image) -> None:
    """Size, and for a new upload the real format (a renamed file is refused).

    The name is kept because migrations refer to it.
    """
    upload = getattr(image, "_file", image)
    opened = getattr(upload, "image", None)
    if opened is not None and opened.format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("Upload a JPG, PNG or WEBP picture.")
    limit = settings.MAX_IMAGE_UPLOAD_BYTES
    try:
        size = image.size
    except FileNotFoundError:
        # A previously saved file was removed from disk; let the user carry on.
        return
    if size > limit:
        raise ValidationError(f"Image must be {filesizeformat(limit)} or smaller.")
