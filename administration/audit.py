"""Call record() inside the same transaction as the change it describes."""
from .models import AuditLog


def record(actor, action: str, target="", details: str = "") -> None:
    """Does nothing without a signed-in actor, as when code calls a service directly."""
    if actor is None or not actor.is_authenticated:
        return
    AuditLog.objects.create(
        actor=actor,
        actor_name=actor.get_username(),
        action=action,
        target=str(target)[:200],
        details=details[:500],
    )
