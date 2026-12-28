from django import template
from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation

register = template.Library()


@register.filter
def price(value) -> str:
    if not value:
        return "Free"
    return f"{settings.CURRENCY_SYMBOL}{value:,.2f}"


@register.filter
def image_url(picture) -> str:
    """The picture's address, or "" if there is none or its file has gone missing."""
    try:
        if picture and picture.storage.exists(picture.name):
            return picture.url
    except (OSError, ValueError, SuspiciousFileOperation):
        pass
    return ""
