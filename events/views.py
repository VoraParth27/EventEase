"""Organizer event management. Every lookup is limited to the signed-in organizer."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from accounts.models import Role
from accounts.permissions import role_required
from accounts.uploads import delete_file_on_commit, delete_replaced_file
from administration.audit import record
from categories.models import Category
from notifications import services as notices
from organizers.models import OrganizerProfile

from . import services
from .forms import EventForm
from .models import Event, ReviewStatus


def _own_event(request, pk: int) -> Event:
    # Someone else's event gives 404, which does not reveal that it exists.
    return get_object_or_404(
        Event.objects.select_related("organizer", "category", "venue"),
        pk=pk,
        organizer__user=request.user,
    )


def _form_page(request, form, heading: str):
    context = {
        "form": form,
        "heading": heading,
        "no_categories": not Category.objects.filter(is_active=True).exists(),
    }
    return render(request, "events/form.html", context)


@role_required(Role.ORGANIZER)
def event_list(request):
    events = Event.objects.filter(organizer__user=request.user).select_related("venue")
    page = Paginator(events, 10).get_page(request.GET.get("page"))
    return render(request, "events/list.html", {"page": page})


@role_required(Role.ORGANIZER)
@require_http_methods(["GET", "POST"])
def event_create(request):
    organizer = OrganizerProfile.objects.filter(user=request.user).first()
    if organizer is None:
        messages.warning(request, "Add your organization details before creating an event.")
        return redirect("organizers:organization")
    form = EventForm(
        request.POST or None, request.FILES or None, instance=Event(organizer=organizer)
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            event = form.save()
        messages.success(request, "Draft saved. Submit it for review when it is ready.")
        return redirect("events:manage", pk=event.pk)
    return _form_page(request, form, "Create event")


@role_required(Role.ORGANIZER)
def event_manage(request, pk):
    event = _own_event(request, pk)
    is_public = Event.objects.public().filter(pk=event.pk).exists()
    context = {"event": event, "is_public": is_public, "booked": event.seats_booked}
    return render(request, "events/manage.html", context)


@role_required(Role.ORGANIZER)
@require_http_methods(["GET", "POST"])
@transaction.atomic
def event_edit(request, pk):
    event = _own_event(request, pk)
    if not event.is_editable:
        messages.warning(request, "Cancelled and finished events cannot be edited.")
        return redirect("events:manage", pk=pk)
    heading = f"Edit: {event.title}"
    old_banner = event.banner.name
    # Read before validation, which writes the new values onto the event.
    before = notices.event_details(event)
    form = EventForm(request.POST or None, request.FILES or None, instance=event)
    if request.method == "POST" and form.is_valid():
        needs_review = form.content_changed and event.approval_status == ReviewStatus.APPROVED
        if needs_review:
            event.approval_status = ReviewStatus.PENDING
        form.save()
        delete_replaced_file(old_banner, event.banner)
        notices.event_changed(event, before)
        if needs_review:
            notices.event_submitted(event)
            messages.warning(
                request,
                "Saved. The title, description or banner changed, so the event is hidden "
                "until an administrator approves it again.",
            )
        else:
            messages.success(request, "Event updated.")
        return redirect("events:manage", pk=pk)
    return _form_page(request, form, heading)


def _transition(request, pk, action, success: str):
    event = _own_event(request, pk)
    try:
        action(event, request.user)
    except services.TransitionError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return redirect("events:manage", pk=pk)


@role_required(Role.ORGANIZER)
@require_POST
def event_submit(request, pk):
    return _transition(request, pk, services.submit_for_review, "Submitted for review.")


@role_required(Role.ORGANIZER)
@require_POST
def event_publish(request, pk):
    return _transition(request, pk, services.publish, "Your event is now public.")


@role_required(Role.ORGANIZER)
@require_http_methods(["GET", "POST"])
def event_cancel(request, pk):
    if request.method == "POST":
        return _transition(request, pk, services.cancel, "Event cancelled.")
    event = _own_event(request, pk)
    if not event.can_cancel:
        return redirect("events:manage", pk=pk)
    context = {
        "event": event,
        "heading": "Cancel this event?",
        "warning": "It will be removed from public pages"
        + (
            f" and {event.registrations.active().count()} booking(s) will be cancelled"
            if event.registrations.active().exists()
            else ""
        )
        + ". This cannot be undone.",
        "button": "Yes, cancel event",
    }
    return render(request, "events/confirm.html", context)


@role_required(Role.ORGANIZER)
@require_http_methods(["GET", "POST"])
@transaction.atomic
def event_delete(request, pk):
    event = _own_event(request, pk)
    if not event.can_delete:
        messages.error(
            request,
            "An event with bookings is kept for the record."
            if event.has_bookings
            else "Cancel a published event before deleting it.",
        )
        return redirect("events:manage", pk=pk)
    if request.method == "POST":
        record(request.user, "Deleted event", event.title)
        event.delete()
        delete_file_on_commit(event.banner)
        messages.success(request, "Event deleted.")
        return redirect("events:list")
    context = {
        "event": event,
        "heading": "Delete this event?",
        "warning": "The event and its banner will be permanently removed.",
        "button": "Yes, delete event",
    }
    return render(request, "events/confirm.html", context)
