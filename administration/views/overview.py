from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.shortcuts import render

from accounts.models import Role
from events.models import Event, EventStatus, ReviewStatus
from organizers.models import ApprovalStatus, OrganizerProfile
from registrations.models import Registration
from registrations.services import booking_totals
from tickets.models import Ticket, TicketStatus

from .. import charts
from ..listing import admin_only


@admin_only
def dashboard(request):
    """Live counts from the database. No payments are taken, so no money was received."""
    stats = get_user_model().objects.aggregate(
        total_users=Count("pk"),
        visitors=Count("pk", filter=Q(role=Role.VISITOR)),
        organizers=Count("pk", filter=Q(role=Role.ORGANIZER)),
    )
    pending = OrganizerProfile.objects.filter(approval_status=ApprovalStatus.PENDING)
    pending_events = Event.objects.filter(approval_status=ReviewStatus.PENDING).exclude(
        status=EventStatus.CANCELLED
    )
    context = {
        "stats": stats,
        "bookings": booking_totals(Registration.objects.all()),
        "ticket_count": Ticket.objects.exclude(ticket_status=TicketStatus.CANCELLED).count(),
        "pending_count": pending.count(),
        "pending_organizers": pending.order_by("created_at")[:5],
        "event_count": Event.objects.count(),
        "pending_event_count": pending_events.count(),
        "pending_events": pending_events.select_related("organizer").order_by("updated_at")[:5],
        "monthly": charts.monthly_charts(Registration.objects.all()),
        "performance": charts.event_performance(
            Event.objects.all(), "administration:event_detail"
        ),
    }
    return render(request, "administration/dashboard.html", context)
