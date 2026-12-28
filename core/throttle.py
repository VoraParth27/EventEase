"""Small rate limits, kept in the database so every server process shares them."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import Attempt


def client_ip(request) -> str:
    """The visitor's network address.

    Behind a web server, every request seems to come from that server, so the
    address it passes on is used instead. Only do that when there really is one:
    otherwise anyone could send the header and dodge the limits.
    """
    if settings.BEHIND_PROXY:
        forwarded = request.META.get("HTTP_X_REAL_IP", "").strip()
        if forwarded:
            return forwarded
    return request.META.get("REMOTE_ADDR", "")


def _key(parts) -> str:
    return salted_hmac("eventease.throttle", "\n".join(parts), algorithm="sha256").hexdigest()


@transaction.atomic
def take(window: timedelta, *limits):
    """Count one try against each (scope, parts, limit).

    Returns the rows made, or None when any limit is already reached, in which
    case nothing is counted. SQLite locks on entry, so two requests arriving
    together cannot both take the last place.
    """
    since = timezone.now() - window
    wanted = [(scope, _key(parts), limit) for scope, parts, limit in limits]
    for scope, key, limit in wanted:
        Attempt.objects.filter(scope=scope, created_at__lt=since).delete()
        if Attempt.objects.filter(scope=scope, key=key).count() >= limit:
            return None
    return [Attempt.objects.create(scope=scope, key=key) for scope, key, _limit in wanted]


def clear(scope: str, *parts: str) -> None:
    Attempt.objects.filter(scope=scope, key=_key(parts)).delete()
