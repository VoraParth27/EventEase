from django import template
from django.conf import settings

register = template.Library()


@register.filter
def price(value) -> str:
    if not value:
        return "Free"
    return f"{settings.CURRENCY_SYMBOL}{value:,.2f}"
