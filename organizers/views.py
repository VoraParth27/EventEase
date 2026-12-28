from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from accounts.models import Role
from accounts.permissions import role_required
from accounts.uploads import delete_replaced_file
from administration import charts
from checkin.models import CheckIn
from events.models import Event, EventStatus, ReviewStatus
from events.queries import public_cards
from notifications import services as notices
from registrations.models import Registration
from registrations.services import booking_totals

from .forms import NotificationPreferencesForm, OrganizerProfileForm
from .models import ApprovalStatus, OrganizerProfile


def _own_profile(user):
    """Only ever the signed-in user's record; no id is taken from the URL."""
    return OrganizerProfile.objects.filter(user=user).first()


@role_required(Role.ORGANIZER)
def dashboard(request):
    events = Event.objects.filter(organizer__user=request.user)
    published = Q(status=EventStatus.PUBLISHED)
    stats = events.aggregate(
        total=Count("pk"),
        published=Count("pk", filter=published),
        pending=Count(
            "pk",
            filter=Q(approval_status=ReviewStatus.PENDING) & ~Q(status=EventStatus.CANCELLED),
        ),
        upcoming=Count(
            "pk",
            filter=published
            & Q(approval_status=ReviewStatus.APPROVED, start_date__gt=timezone.now()),
        ),
    )
    context = {
        "organizer": _own_profile(request.user),
        "stats": stats,
        "recent_events": events[:5],
        "bookings": booking_totals(
            Registration.objects.filter(event__organizer__user=request.user)
        ),
    }
    return render(request, "organizers/dashboard.html", context)


@role_required(Role.ORGANIZER)
@require_http_methods(["GET", "POST"])
def organization(request):
    # An account switched to "organizer" by an administrator has no profile yet.
    profile = _own_profile(request.user) or OrganizerProfile(user=request.user)
    old_logo = profile.logo.name
    form = OrganizerProfileForm(request.POST or None, request.FILES or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        is_new = profile.pk is None
        with transaction.atomic():
            form.save()
            if is_new:
                notices.organizer_waiting(profile)
        delete_replaced_file(old_logo, profile.logo)
        messages.success(request, "Organization details saved.")
        return redirect("organizers:organization")
    return render(request, "organizers/organization.html", {"form": form, "organizer": profile})


@role_required(Role.ORGANIZER)
def analytics(request):
    """Figures and charts for the signed-in organizer's own events only."""
    events = Event.objects.filter(organizer__user=request.user)
    registrations = Registration.objects.filter(event__organizer__user=request.user)
    totals = booking_totals(registrations)
    context = {
        "bookings": totals,
        "checked_in": CheckIn.objects.filter(event__organizer__user=request.user).count(),
        "monthly": charts.monthly_charts(registrations),
        "performance": charts.event_performance(events, "events:manage"),
    }
    return render(request, "organizers/analytics.html", context)


@role_required(Role.ORGANIZER)
@require_http_methods(["GET", "POST"])
def settings_page(request):
    # A copy, so that an invalid form cannot change the signed-in user object.
    user = get_user_model().objects.get(pk=request.user.pk)
    form = NotificationPreferencesForm(
        request.POST if request.method == "POST" else None, instance=user
    )
    if request.method == "POST" and form.is_valid():
        user.save(update_fields=["notify_bookings", "updated_at"])
        messages.success(request, "Settings saved.")
        return redirect("organizers:settings")
    return render(request, "organizers/settings.html", {"form": form})


def _public_organizers():
    """Only approved, active organizers are shown to the public."""
    return OrganizerProfile.objects.filter(
        approval_status=ApprovalStatus.APPROVED,
        user__is_active=True,
        user__role=Role.ORGANIZER,
    )


@require_GET
def organizer_list(request):
    visible = Event.objects.public().upcoming()
    organizers = (
        _public_organizers()
        .annotate(event_count=Count("events", filter=Q(events__in=visible)))
        .order_by("organization_name", "pk")
    )
    page = Paginator(organizers, 12).get_page(request.GET.get("page"))
    return render(request, "organizers/list.html", {"page": page})


def public_profile(request, pk):
    """Organizer details page."""
    organizer = get_object_or_404(_public_organizers(), pk=pk)
    events = public_cards().filter(organizer=organizer)
    page = Paginator(events, 9).get_page(request.GET.get("page"))
    return render(request, "organizers/public.html", {"organizer": organizer, "page": page})
