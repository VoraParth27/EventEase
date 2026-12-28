"""Accounts and organizer approval."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from accounts import services as accounts
from accounts.models import Role
from organizers import services as organizers
from organizers.models import ApprovalStatus, OrganizerProfile

from ..listing import action, admin_only, cell, confirm, render_list, search_text, select

ACTIVE = [("active", "Active"), ("inactive", "Deactivated")]
APPROVAL_STYLE = {"approved": "success", "rejected": "danger", "pending": "warning"}


@admin_only
def users(request):
    queryset = get_user_model().objects.order_by("-date_joined", "-pk")
    role = select("role", "Role", Role.choices, request)
    state = select("state", "Status", ACTIVE, request)
    if role["value"]:
        queryset = queryset.filter(role=role["value"])
    if state["value"]:
        queryset = queryset.filter(is_active=state["value"] == "active")
    query = search_text(request)
    for word in query.split():
        queryset = queryset.filter(
            Q(username__icontains=word) | Q(email__icontains=word)
            | Q(first_name__icontains=word) | Q(last_name__icontains=word)
        )

    def row(user):
        actions = []
        if not accounts.can_change(request.user, user):
            url = reverse("administration:user_active", args=[user.pk])
            if user.is_active:
                actions.append(action("Deactivate", url, style="outline-danger", about=user.username))
            else:
                actions.append(action("Activate", url, post=True, style="success", about=user.username))
        return {
            "cells": [
                cell("Name", user.get_full_name() or user.username, sub=user.username),
                cell("Email", user.email),
                cell("Role", user.get_role_display()),
                cell("Status", "Active" if user.is_active else "Deactivated",
                     badge="success" if user.is_active else "danger"),
                cell("Joined", user.date_joined.strftime("%d %b %Y")),
            ],
            "actions": actions,
        }

    return render_list(
        request, queryset, row,
        title="Users", headers=["Name", "Email", "Role", "Status", "Joined"],
        filters=[role, state], search_label="Name, username or email",
        empty=("bi-people", "No users found", "Try another search or filter."),
    )


@admin_only
@require_http_methods(["GET", "POST"])
def user_active(request, pk):
    """Switch an account off (after a confirmation page) or back on."""
    user = get_object_or_404(get_user_model(), pk=pk)
    back = reverse("administration:users")
    problem = accounts.can_change(request.user, user)
    if problem:
        messages.error(request, problem)
        return redirect(back)
    if request.method == "POST":
        active = not user.is_active
        accounts.set_active(user.pk, active, request.user)
        messages.success(
            request, f"{user.username} was {'activated' if active else 'deactivated'}."
        )
        return redirect(back)
    if not user.is_active:
        return redirect(back)
    warning = "They are signed out and cannot sign in. Their bookings and events stay saved."
    if user.is_organizer:
        warning += " Their events are hidden from visitors while the account is off."
    return confirm(request, heading="Deactivate account", subject=user.username,
                   warning=warning, button="Deactivate account", back=back)


@admin_only
def organizer_list(request):
    queryset = (
        OrganizerProfile.objects.select_related("user")
        .annotate(event_total=Count("events"))
        .order_by("-created_at", "-pk")
    )
    status = select("status", "Approval", ApprovalStatus.choices, request)
    if status["value"]:
        queryset = queryset.filter(approval_status=status["value"])
    query = search_text(request)
    if query:
        queryset = queryset.filter(
            Q(organization_name__icontains=query) | Q(contact_email__icontains=query)
            | Q(user__username__icontains=query)
        )

    def row(profile):
        url = reverse("administration:organizer_detail", args=[profile.pk])
        return {
            "cells": [
                cell("Name", profile.organization_name, url=url, sub=profile.user.username),
                cell("Contact", profile.contact_email),
                cell("Status", profile.get_approval_status_display(),
                     badge=APPROVAL_STYLE[profile.approval_status]),
                cell("Events", profile.event_total),
                cell("Added", profile.created_at.strftime("%d %b %Y")),
            ],
            "actions": [action("View", url, about=profile.organization_name)],
        }

    return render_list(
        request, queryset, row,
        title="Organizers", headers=["Organization", "Contact", "Status", "Events", "Added"],
        filters=[status], search_label="Organization, email or username",
        empty=("bi-building", "No organizers found", "Try another search or filter."),
    )


@admin_only
def organizer_detail(request, pk):
    profile = get_object_or_404(OrganizerProfile.objects.select_related("user"), pk=pk)
    decide = lambda decision: reverse(  # noqa: E731
        "administration:organizer_decide", args=[profile.pk, decision]
    )
    actions = []
    if profile.approval_status != ApprovalStatus.APPROVED:
        actions.append(action("Approve", decide("approve"), post=True, style="success"))
    if profile.approval_status != ApprovalStatus.REJECTED:
        actions.append(action("Reject", decide("reject"), style="outline-danger"))
    return render(request, "administration/detail.html", {
        "title": profile.organization_name,
        "badge": (profile.get_approval_status_display(), APPROVAL_STYLE[profile.approval_status]),
        "facts": [
            ("Account", f"{profile.user.username} ({profile.user.email})"),
            ("Account status", "Active" if profile.user.is_active else "Deactivated"),
            ("Contact email", profile.contact_email),
            ("Contact phone", profile.contact_phone),
            ("Website", profile.website or "Not added"),
            ("Events", profile.events.count()),
            ("Added", profile.created_at.strftime("%d %b %Y")),
        ],
        "text": profile.description,
        "actions": actions,
        "back": reverse("administration:organizers"),
        "back_label": "All organizers",
    })


@admin_only
@require_http_methods(["GET", "POST"])
def organizer_decide(request, pk, decision):
    statuses = {"approve": ApprovalStatus.APPROVED, "reject": ApprovalStatus.REJECTED}
    if decision not in statuses:
        raise Http404
    profile = get_object_or_404(OrganizerProfile, pk=pk)
    back = reverse("administration:organizer_detail", args=[profile.pk])
    if request.method == "GET":
        if decision == "approve":
            return redirect(back)
        return confirm(
            request, heading="Reject organizer", subject=profile.organization_name,
            warning="Their events are hidden from visitors and they cannot submit new ones.",
            button="Reject organizer", back=back,
        )
    changed = organizers.decide(
        OrganizerProfile.objects.filter(pk=profile.pk), statuses[decision], request.user
    )
    if changed:
        messages.success(request, f"{profile.organization_name} was {statuses[decision]}.")
    return redirect(back)
