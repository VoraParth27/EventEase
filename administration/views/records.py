"""Bookings, tickets and door entries across every event."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import formats, timezone
from django.views.decorators.http import require_http_methods

from checkin.models import CheckIn
from events.models import Event
from events.templatetags.event_extras import price
from registrations import services as bookings
from registrations.models import BookingStatus, Registration
from tickets.models import Ticket
from tickets.views import filter_by_state

from ..listing import action, admin_only, cell, confirm, render_list, search_text, select

TICKET_STATES = [
    ("valid", "Valid"), ("used", "Checked in"), ("expired", "Expired"), ("cancelled", "Cancelled"),
]
VISITOR_FIELDS = ("first_name", "last_name", "username", "email")


def _when(value) -> str:
    return formats.date_format(timezone.localtime(value), "j M Y, g:i A")


def _matches(query: str, prefix: str, *extra: str) -> Q:
    """Any of the given fields, or the visitor's name or email, contains the text."""
    found = Q(pk__in=[])
    for name in [f"{prefix}{field}" for field in VISITOR_FIELDS] + list(extra):
        found |= Q(**{f"{name}__icontains": query})
    return found


def _event_filter(request, events):
    choices = [(str(pk), title) for pk, title in events.values_list("pk", "title")]
    return select("event", "Event", choices, request)


@admin_only
def registration_list(request):
    queryset = Registration.objects.select_related("event", "visitor").order_by(
        "-created_at", "-pk"
    )
    status = select("status", "Status", BookingStatus.choices, request)
    event = _event_filter(
        request,
        Event.objects.filter(pk__in=Registration.objects.values("event_id")).order_by("title"),
    )
    if status["value"]:
        queryset = queryset.filter(booking_status=status["value"])
    if event["value"]:
        queryset = queryset.filter(event_id=event["value"])
    query = search_text(request)
    if query:
        queryset = queryset.filter(
            _matches(query, "visitor__", "registration_number", "event__title")
        )

    def row(booking):
        label, style = booking.state
        actions = []
        if bookings.admin_can_cancel(booking):
            actions.append(action(
                "Cancel", reverse("administration:registration_cancel", args=[booking.pk]),
                style="outline-danger", about=booking.registration_number,
            ))
        visitor = booking.visitor
        return {
            "cells": [
                cell("Ref", booking.registration_number, sub=_when(booking.created_at)),
                cell("Visitor", visitor.get_full_name() or visitor.username, sub=visitor.email),
                cell("Event", booking.event.title,
                     url=reverse("administration:event_detail", args=[booking.event_id])),
                cell("Tickets", booking.number_of_tickets),
                cell("Amount", price(booking.total_amount)),
                cell("Status", label, badge=style),
            ],
            "actions": actions,
        }

    return render_list(
        request, queryset, row,
        title="Registrations",
        headers=["Reference", "Visitor", "Event", "Tickets", "Amount", "Status"],
        filters=[status, event], search_label="Reference, visitor or event",
        intro="No payments are taken, so a paid booking stays “Reserved, unpaid”.",
        empty=("bi-people", "No bookings found", "Try another search or filter."),
    )


@admin_only
@require_http_methods(["GET", "POST"])
def registration_cancel(request, pk):
    booking = get_object_or_404(Registration.objects.select_related("event"), pk=pk)
    back = reverse("administration:registrations")
    if request.method == "POST":
        try:
            bookings.admin_cancel(booking.pk, request.user)
        except bookings.BookingError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"Booking {booking.registration_number} was cancelled.")
        return redirect(back)
    if not bookings.admin_can_cancel(booking):
        messages.error(request, "This booking can no longer be cancelled.")
        return redirect(back)
    return confirm(
        request, heading="Cancel booking",
        subject=f"{booking.registration_number}: {booking.event.title}",
        warning="Its tickets stop working and the visitor is told. This cannot be undone.",
        button="Cancel booking", back=back,
    )


@admin_only
def ticket_list(request):
    queryset = Ticket.objects.select_related(
        "registration__event", "registration__visitor"
    ).order_by("-generated_at", "-pk")
    state = select("state", "Status", TICKET_STATES, request)
    event = _event_filter(
        request,
        Event.objects.filter(pk__in=Registration.objects.values("event_id")).order_by("title"),
    )
    if state["value"]:
        queryset = filter_by_state(queryset, state["value"])
    if event["value"]:
        queryset = queryset.filter(registration__event_id=event["value"])
    query = search_text(request)
    if query:
        queryset = queryset.filter(_matches(
            query, "registration__visitor__",
            "ticket_number", "registration__registration_number",
        ))

    def row(ticket):
        label, style = ticket.state
        visitor = ticket.registration.visitor
        return {
            "cells": [
                cell("Ticket", ticket.ticket_number,
                     sub=ticket.registration.registration_number),
                cell("Holder", visitor.get_full_name() or visitor.username, sub=visitor.email),
                cell("Event", ticket.registration.event.title),
                cell("Status", label, badge=style),
            ],
            "actions": [],
        }

    return render_list(
        request, queryset, row,
        title="Tickets", headers=["Ticket", "Holder", "Event", "Status"],
        filters=[state, event], search_label="Ticket, reference or visitor",
        intro="QR codes are shown only to the person holding the ticket.",
        empty=("bi-qr-code", "No tickets found", "Try another search or filter."),
    )


@admin_only
def checkin_list(request):
    queryset = CheckIn.objects.select_related(
        "ticket__registration__visitor", "event", "checked_in_by"
    ).order_by("-checkin_time", "-pk")
    event = _event_filter(
        request, Event.objects.filter(pk__in=CheckIn.objects.values("event_id")).order_by("title")
    )
    if event["value"]:
        queryset = queryset.filter(event_id=event["value"])
    query = search_text(request)
    if query:
        queryset = queryset.filter(
            _matches(query, "ticket__registration__visitor__", "ticket__ticket_number")
        )

    def row(entry):
        visitor = entry.ticket.registration.visitor
        staff = entry.checked_in_by
        return {
            "cells": [
                cell("Time", _when(entry.checkin_time)),
                cell("Ticket", entry.ticket.ticket_number),
                cell("Holder", visitor.get_full_name() or visitor.username),
                cell("Event", entry.event.title),
                cell("By", staff.get_full_name() or staff.username),
                cell("Status", entry.get_status_display(),
                     badge="warning" if entry.status == "admitted_unpaid" else "success"),
            ],
            "actions": [],
        }

    return render_list(
        request, queryset, row,
        title="Check-ins",
        headers=["Time", "Ticket", "Holder", "Event", "Checked in by", "Status"],
        filters=[event], search_label="Ticket or visitor",
        add=("Open check-in", reverse("checkin:home")),
        empty=("bi-qr-code-scan", "No check-ins", "Entries appear here as people are admitted."),
    )
