"""Every change of an event's status goes through here."""
from django.db import transaction
from django.utils import timezone

from administration.audit import record
from notifications import services as notices
from registrations.services import cancel_all

from .models import Event, EventStatus, ReviewStatus


class TransitionError(Exception):
    """The requested change is not allowed. The message is safe to show."""


def _fresh(event: Event) -> Event:
    # Re-read inside the transaction so a stale page cannot force a change.
    return Event.objects.select_related("organizer").get(pk=event.pk)


def _require_approved_organizer(event: Event) -> None:
    if not event.organizer.is_approved:
        raise TransitionError("Your organizer account must be approved first.")


def _save(event: Event, *fields: str) -> None:
    event.save(update_fields=[*fields, "updated_at"])


@transaction.atomic
def submit_for_review(event: Event, actor=None) -> None:
    event = _fresh(event)
    _require_approved_organizer(event)
    if not event.can_submit:
        raise TransitionError("Only a draft that has not started can be submitted.")
    event.approval_status = ReviewStatus.PENDING
    _save(event, "approval_status")
    notices.event_submitted(event)
    record(actor, "Submitted event for review", event.title)


@transaction.atomic
def publish(event: Event, actor=None) -> None:
    event = _fresh(event)
    _require_approved_organizer(event)
    if not event.can_publish:
        raise TransitionError("Only an approved event that has not ended can be published.")
    event.status = EventStatus.PUBLISHED
    _save(event, "status")
    record(actor, "Published event", event.title)


@transaction.atomic
def cancel(event: Event, actor=None) -> None:
    event = _fresh(event)
    if not event.can_cancel:
        raise TransitionError("This event cannot be cancelled.")
    event.status = EventStatus.CANCELLED
    _save(event, "status")
    cancel_all(event.registrations.all())
    record(actor, "Cancelled event", event.title)


@transaction.atomic
def cancel_by_admin(event: Event, actor) -> None:
    cancel(event, actor)
    notices.event_cancelled_by_admin(event)


@transaction.atomic
def set_featured(queryset, featured: bool, actor=None) -> int:
    events = list(queryset.exclude(is_featured=featured))
    Event.objects.filter(pk__in=[event.pk for event in events]).update(
        is_featured=featured, updated_at=timezone.now()
    )
    for event in events:
        record(actor, "Featured event" if featured else "Removed from featured", event.title)
    return len(events)


# --- Administrator decisions -------------------------------------------------
def _decide(events, actor, **changes) -> int:
    """Apply an administrator's decision, record it and tell each organizer."""
    events = list(events.select_related("organizer"))
    Event.objects.filter(pk__in=[event.pk for event in events]).update(
        **changes, updated_at=timezone.now()
    )
    approved = changes["approval_status"] == ReviewStatus.APPROVED
    notices.events_reviewed(events, approved=approved)
    for event in events:
        record(actor, f"{'Approved' if approved else 'Rejected'} event", event.title)
    return len(events)


@transaction.atomic
def approve_events(queryset, actor=None) -> int:
    """Approve events that are waiting for review. Others are left alone."""
    waiting = queryset.filter(approval_status=ReviewStatus.PENDING).exclude(
        status=EventStatus.CANCELLED
    )
    return _decide(waiting, actor, approval_status=ReviewStatus.APPROVED)


@transaction.atomic
def reject_events(queryset, actor=None) -> int:
    """Reject waiting or approved events. They go back to draft."""
    reviewed = queryset.filter(
        approval_status__in=[ReviewStatus.PENDING, ReviewStatus.APPROVED]
    ).exclude(status=EventStatus.CANCELLED)
    return _decide(
        reviewed, actor, approval_status=ReviewStatus.REJECTED, status=EventStatus.DRAFT
    )
