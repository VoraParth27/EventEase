"""Date-range reports with a CSV download."""
import csv

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import formats, timezone
from django.views.decorators.http import require_safe

from checkin.models import CheckIn
from events.models import Event
from registrations.models import BookingStatus, Registration

from ..audit import record
from ..charts import money
from ..forms import ReportForm
from ..listing import admin_only, cell

PREVIEW_ROWS = 20


def _when(value) -> str:
    return formats.date_format(timezone.localtime(value), "Y-m-d H:i")


def csv_safe(value) -> str:
    """Spreadsheets run a cell that starts like a formula, so make it plain text."""
    text = str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + text
    return text


def _registrations(start, end):
    found = Registration.objects.filter(created_at__date__range=(start, end))
    totals = found.aggregate(
        all=Count("pk"),
        cancelled=Count("pk", filter=Q(booking_status=BookingStatus.CANCELLED)),
        tickets=Sum("number_of_tickets",
                    filter=~Q(booking_status=BookingStatus.CANCELLED), default=0),
        unpaid=Sum("total_amount", filter=Q(booking_status=BookingStatus.RESERVED), default=0),
    )
    summary = [
        ("Bookings made", totals["all"]),
        ("Of those, cancelled", totals["cancelled"]),
        ("Tickets held", totals["tickets"]),
        ("Value reserved, unpaid", money(totals["unpaid"])),
    ]
    headers = ["Reference", "Booked on", "Event", "Visitor", "Email", "Tickets", "Amount", "Status"]
    rows = found.select_related("event", "visitor").order_by("created_at", "pk")

    def row(booking):
        visitor = booking.visitor
        return [
            booking.registration_number, _when(booking.created_at), booking.event.title,
            visitor.get_full_name() or visitor.username, visitor.email,
            booking.number_of_tickets, f"{booking.total_amount:.2f}",
            booking.get_booking_status_display(),
        ]

    return summary, headers, rows, row


def _events(start, end):
    found = Event.objects.filter(start_date__date__range=(start, end))
    booked = Sum(
        "registrations__number_of_tickets",
        filter=~Q(registrations__booking_status=BookingStatus.CANCELLED),
        default=0,
    )
    rows = (
        found.select_related("organizer", "category")
        .annotate(booked=booked)
        .order_by("start_date", "pk")
    )
    summary = [
        ("Events", found.count()),
        ("Places offered", found.aggregate(total=Sum("capacity", default=0))["total"]),
        ("Places booked", rows.aggregate(total=Sum("booked", default=0))["total"]),
    ]
    headers = ["Event", "Organizer", "Category", "Starts", "Status", "Capacity", "Booked"]

    def row(event):
        return [
            event.title, event.organizer.organization_name, event.category.name,
            _when(event.start_date), event.state[0], event.capacity, event.booked,
        ]

    return summary, headers, rows, row


def _checkins(start, end):
    found = CheckIn.objects.filter(checkin_time__date__range=(start, end))
    summary = [
        ("People admitted", found.count()),
        ("Admitted unpaid", found.filter(status="admitted_unpaid").count()),
    ]
    headers = ["Time", "Ticket", "Holder", "Event", "Checked in by", "Status"]
    rows = found.select_related(
        "ticket__registration__visitor", "event", "checked_in_by"
    ).order_by("checkin_time", "pk")

    def row(entry):
        visitor = entry.ticket.registration.visitor
        return [
            _when(entry.checkin_time), entry.ticket.ticket_number,
            visitor.get_full_name() or visitor.username, entry.event.title,
            entry.checked_in_by.username, entry.get_status_display(),
        ]

    return summary, headers, rows, row


BUILDERS = {"registrations": _registrations, "events": _events, "checkins": _checkins}


@admin_only
@require_safe
def reports(request):
    data = request.GET if "kind" in request.GET else ReportForm.defaults()
    form = ReportForm(data)
    context = {"form": form}
    if not form.is_valid():
        return render(request, "administration/reports.html", context)

    kind, start, end = (form.cleaned_data[name] for name in ("kind", "start", "end"))
    summary, headers, queryset, make_row = BUILDERS[kind](start, end)

    if request.GET.get("download"):
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="eventease-{kind}-{start}-to-{end}.csv"'
        )
        # The marker lets Excel read ₹ and Indian-language names correctly.
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(headers)
        count = 0
        for item in queryset.iterator(chunk_size=500):
            writer.writerow([csv_safe(value) for value in make_row(item)])
            count += 1
        record(request.user, "Downloaded report", f"{kind} {start} to {end}", f"{count} row(s)")
        return response

    total = queryset.count()
    context.update(
        summary=summary,
        headers=headers,
        total=total,
        preview_limit=PREVIEW_ROWS,
        rows=[
            {"cells": [cell(label, value) for label, value in zip(headers, make_row(item))]}
            for item in queryset[:PREVIEW_ROWS]
        ],
    )
    return render(request, "administration/reports.html", context)
