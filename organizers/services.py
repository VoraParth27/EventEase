"""Administrator decisions about organizer accounts."""
from django.db import transaction

from administration.audit import record
from notifications import services as notices

from .models import ApprovalStatus, OrganizerProfile


@transaction.atomic
def decide(queryset, status: str, actor=None) -> int:
    """Approve or reject. Profiles already in that state are left alone."""
    approved = status == ApprovalStatus.APPROVED
    profiles = list(queryset.exclude(approval_status=status))
    OrganizerProfile.objects.filter(pk__in=[profile.pk for profile in profiles]).update(
        approval_status=status
    )
    notices.organizers_reviewed(profiles, approved)
    for profile in profiles:
        record(actor, f"{'Approved' if approved else 'Rejected'} organizer",
               profile.organization_name)
    return len(profiles)
