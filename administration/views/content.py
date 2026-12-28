"""Events, categories and venues."""
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import formats, timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.uploads import delete_file_on_commit, delete_replaced_file
from categories.models import Category
from events import services as events
from events.models import Event, EventStatus, ReviewStatus
from events.templatetags.event_extras import price
from registrations.models import BookingStatus
from venues.models import Venue

from ..audit import record
from ..forms import CategoryForm, VenueForm
from ..listing import action, admin_only, cell, confirm, render_list, search_text, select


def _when(value) -> str:
    return formats.date_format(timezone.localtime(value), "j M Y, g:i A")


# --- Events ------------------------------------------------------------------
@admin_only
def event_list(request):
    queryset = (
        Event.objects.select_related("organizer", "category")
        .annotate(
            booked=Sum(
                "registrations__number_of_tickets",
                filter=~Q(registrations__booking_status=BookingStatus.CANCELLED),
                default=0,
            )
        )
        .order_by("-created_at", "-pk")
    )
    review = select("review", "Review", ReviewStatus.choices, request)
    status = select("status", "Status", EventStatus.choices, request)
    if review["value"]:
        queryset = queryset.filter(approval_status=review["value"])
        if review["value"] == ReviewStatus.PENDING:
            queryset = queryset.exclude(status=EventStatus.CANCELLED)
    if status["value"]:
        queryset = queryset.filter(status=status["value"])
    query = search_text(request)
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query) | Q(organizer__organization_name__icontains=query)
        )

    def row(event):
        url = reverse("administration:event_detail", args=[event.pk])
        label, style = event.state
        return {
            "cells": [
                cell("Event", event.title, url=url,
                     sub="Featured" if event.is_featured else ""),
                cell("By", event.organizer.organization_name),
                cell("Starts", formats.date_format(timezone.localtime(event.start_date), "j M Y")),
                cell("Status", label, badge=style),
                cell("Booked", f"{event.booked} of {event.capacity}"),
            ],
            "actions": [action("View", url, about=event.title)],
        }

    return render_list(
        request, queryset, row,
        title="Events", headers=["Event", "Organizer", "Starts", "Status", "Booked"],
        filters=[review, status], search_label="Title or organizer",
        empty=("bi-calendar-x", "No events found", "Try another search or filter."),
    )


@admin_only
def event_detail(request, pk):
    event = get_object_or_404(
        Event.objects.select_related("organizer", "category", "venue"), pk=pk
    )

    def url(name):
        return reverse("administration:event_action", args=[event.pk, name])

    cancelled = event.status == EventStatus.CANCELLED
    actions = []
    if not cancelled and event.approval_status == ReviewStatus.PENDING:
        actions.append(action("Approve", url("approve"), post=True, style="success"))
    if not cancelled and event.approval_status in (ReviewStatus.PENDING, ReviewStatus.APPROVED):
        actions.append(action("Reject", url("reject"), style="outline-danger"))
    if event.is_featured:
        actions.append(action("Remove from featured", url("unfeature"), post=True))
    elif not cancelled and not event.is_over:
        actions.append(action("Feature on homepage", url("feature"), post=True, style="success"))
    if event.can_cancel:
        actions.append(action("Cancel event", url("cancel"), style="outline-danger"))
    if Event.objects.public().filter(pk=event.pk).exists():
        actions.append(action("View public page", reverse("events:detail", args=[event.slug])))

    return render(request, "administration/detail.html", {
        "title": event.title,
        "badge": event.state,
        "image": event.banner,
        "facts": [
            ("Organizer", event.organizer.organization_name,
             reverse("administration:organizer_detail", args=[event.organizer_id])),
            ("Organizer approval", event.organizer.get_approval_status_display()),
            ("Review", event.get_approval_status_display()),
            ("Category", event.category.name),
            ("Format", event.get_event_type_display()),
            ("Venue", event.venue or "Online"),
            ("Starts", _when(event.start_date)),
            ("Ends", _when(event.end_date)),
            ("Registration", f"{_when(event.registration_start)} to {_when(event.registration_end)}"),
            ("Ticket price", price(event.ticket_price)),
            ("Places booked", f"{event.seats_booked} of {event.capacity}"),
        ],
        "text": event.description,
        "actions": actions,
        "back": reverse("administration:events"),
        "back_label": "All events",
    })


CONFIRMED_ACTIONS = {
    "reject": ("Reject event", "It goes back to draft and is hidden from visitors."),
    "cancel": (
        "Cancel event",
        "Every booking and ticket for it is cancelled and visitors are told. "
        "This cannot be undone.",
    ),
}


@admin_only
@require_http_methods(["GET", "POST"])
def event_action(request, pk, name):
    if name not in ("approve", "reject", "cancel", "feature", "unfeature"):
        raise Http404
    event = get_object_or_404(Event, pk=pk)
    back = reverse("administration:event_detail", args=[event.pk])
    if request.method == "GET":
        if name not in CONFIRMED_ACTIONS:
            return redirect(back)
        button, warning = CONFIRMED_ACTIONS[name]
        return confirm(request, heading=button, subject=event.title, warning=warning,
                       button=button, back=back)

    one = Event.objects.filter(pk=event.pk)
    done = ""
    if name == "approve" and events.approve_events(one, request.user):
        done = "The event was approved."
    elif name == "reject" and events.reject_events(one, request.user):
        done = "The event was rejected."
    elif name in ("feature", "unfeature"):
        featured = name == "feature"
        if events.set_featured(one, featured, request.user):
            done = "The event is now featured." if featured else "Removed from featured."
    elif name == "cancel":
        try:
            events.cancel_by_admin(event, request.user)
            done = "The event and its bookings were cancelled."
        except events.TransitionError as error:
            messages.error(request, str(error))
            return redirect(back)
    if done:
        messages.success(request, done)
    else:
        messages.info(request, "Nothing changed. The event may have been updated already.")
    return redirect(back)


# --- Categories and venues ---------------------------------------------------
@admin_only
def category_list(request):
    queryset = Category.objects.annotate(event_total=Count("events")).order_by("name")
    query = search_text(request)
    if query:
        queryset = queryset.filter(name__icontains=query)

    def row(category):
        args = [category.pk]
        actions = [
            action("Edit", reverse("administration:category_edit", args=args),
                   about=category.name),
            action("Deactivate" if category.is_active else "Activate",
                   reverse("administration:category_toggle", args=args),
                   post=True, about=category.name),
        ]
        if not category.event_total:
            actions.append(action("Delete", reverse("administration:category_delete", args=args),
                                  style="outline-danger", about=category.name))
        return {
            "cells": [
                cell("Name", category.name, sub=category.description[:80]),
                cell("Status", "Active" if category.is_active else "Hidden",
                     badge="success" if category.is_active else "neutral"),
                cell("Events", category.event_total),
            ],
            "actions": actions,
        }

    return render_list(
        request, queryset, row,
        title="Categories", headers=["Category", "Status", "Events"],
        search_label="Name", add=("Add category", reverse("administration:category_add")),
        intro="A category that has events cannot be deleted. Deactivate it instead.",
        empty=("bi-tags", "No categories", "Add the first category."),
    )


@admin_only
def venue_list(request):
    queryset = Venue.objects.annotate(event_total=Count("events")).order_by("city", "name")
    query = search_text(request)
    if query:
        queryset = queryset.filter(Q(name__icontains=query) | Q(city__icontains=query))

    def row(venue):
        actions = [action("Edit", reverse("administration:venue_edit", args=[venue.pk]),
                          about=venue.name)]
        if not venue.event_total:
            actions.append(action("Delete", reverse("administration:venue_delete", args=[venue.pk]),
                                  style="outline-danger", about=venue.name))
        return {
            "cells": [
                cell("Name", venue.name, sub=venue.address),
                cell("City", venue.city, sub=venue.state),
                cell("Holds", venue.capacity),
                cell("Events", venue.event_total),
            ],
            "actions": actions,
        }

    return render_list(
        request, queryset, row,
        title="Venues", headers=["Venue", "City", "Capacity", "Events"],
        search_label="Name or city", add=("Add venue", reverse("administration:venue_add")),
        intro="A venue that has events cannot be deleted.",
        empty=("bi-geo-alt", "No venues", "Add the first venue."),
    )


def _edit(request, model, form_class, pk, noun, list_route):
    item = get_object_or_404(model, pk=pk) if pk else model()
    old_image = item.image.name
    form = form_class(request.POST or None, request.FILES or None, instance=item)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            item = form.save()
            record(request.user, f"{'Updated' if pk else 'Added'} {noun}", item)
            delete_replaced_file(old_image, item.image)
        messages.success(request, f"{item.name} was saved.")
        return redirect(list_route)
    return render(request, "administration/form.html", {
        "title": f"{'Edit' if pk else 'Add'} {noun}",
        "form": form,
        "button": f"Save {noun}",
        "back": reverse(list_route),
    })


def _delete(request, model, pk, noun, list_route):
    item = get_object_or_404(model, pk=pk)
    back = reverse(list_route)
    if item.events.exists():
        messages.error(request, f"{item.name} has events, so it cannot be deleted.")
        return redirect(back)
    if request.method == "POST":
        with transaction.atomic():
            record(request.user, f"Deleted {noun}", item)
            delete_file_on_commit(item.image)
            item.delete()
        messages.success(request, f"{item.name} was deleted.")
        return redirect(back)
    return confirm(request, heading=f"Delete {noun}", subject=str(item),
                   warning="This cannot be undone.", button=f"Delete {noun}", back=back)


@admin_only
@require_http_methods(["GET", "POST"])
def category_edit(request, pk=None):
    return _edit(request, Category, CategoryForm, pk, "category", "administration:categories")


@admin_only
@require_POST
def category_toggle(request, pk):
    category = get_object_or_404(Category, pk=pk)
    with transaction.atomic():
        category.is_active = not category.is_active
        category.save(update_fields=["is_active"])
        record(request.user,
               "Activated category" if category.is_active else "Deactivated category", category)
    state = "active" if category.is_active else "hidden"
    messages.success(request, f"{category.name} is now {state}.")
    return redirect("administration:categories")


@admin_only
@require_http_methods(["GET", "POST"])
def category_delete(request, pk):
    return _delete(request, Category, pk, "category", "administration:categories")


@admin_only
@require_http_methods(["GET", "POST"])
def venue_edit(request, pk=None):
    return _edit(request, Venue, VenueForm, pk, "venue", "administration:venues")


@admin_only
@require_http_methods(["GET", "POST"])
def venue_delete(request, pk):
    return _delete(request, Venue, pk, "venue", "administration:venues")
