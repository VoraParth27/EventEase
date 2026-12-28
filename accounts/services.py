"""Account changes made by administrators."""
from django.db import transaction

from administration.audit import record

from .models import User


class AccountError(Exception):
    """The change is not allowed. The message is safe to show."""


def can_change(actor, user) -> str:
    """Why this administrator may not switch this account on or off, or an empty string."""
    if actor.pk == user.pk:
        return "You cannot deactivate your own account."
    if (user.is_superuser or user.is_platform_admin) and not actor.is_superuser:
        return "Only a superuser can change an administrator's account."
    return ""


@transaction.atomic
def set_active(user_pk: int, active: bool, actor) -> None:
    user = User.objects.get(pk=user_pk)
    problem = can_change(actor, user)
    if problem:
        raise AccountError(problem)
    if user.is_active == active:
        return
    user.is_active = active
    user.save(update_fields=["is_active", "updated_at"])
    record(actor, "Activated account" if active else "Deactivated account", user.username)
