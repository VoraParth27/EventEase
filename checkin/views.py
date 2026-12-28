from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import BooleanField, Case, Count, Exists, OuterRef, Q, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.models import Role
from accounts.permissions import role_required
from events.models import EventStatus
from registrations.models import Registration
from tickets.models import Ticket, TicketStatus

from . import services
from .models import CheckIn

door_staff = role_required(Role.ORGANIZER, Role.ADMIN)


def _event(request, pk):
    # Another organizer's event gives 404.
    return get_object_or_404(services.events_for(request.user).select_related("venue"), pk=pk)


def _counts(event_ids) -> dict:
    """Tickets admitted and tickets that are not cancelled, for each event."""
    rows = (
        Ticket.objects.filter(registration__event_id__in=event_ids)
        .exclude(ticket_status=TicketStatus.CANCELLED)
        .values("registration__event_id")
        .annotate(total=Count("pk"), admitted=Count("checkin"))
    )
    return {row["registration__event_id"]: row for row in rows}


@door_staff
def home(request):
    now = timezone.now()
    has_bookings = Exists(Registration.objects.filter(event=OuterRef("pk")))
    events = (
        services.events_for(request.user)
        .filter(Q(status=EventStatus.PUBLISHED) | has_bookings)
        .annotate(
            ended=Case(
                When(end_date__lt=now, then=Value(True)),
                default=Value(False),
                output_field=BooleanField(),
            )
        )
        # Events still to come first, soonest at the top.
        .order_by("ended", "start_date", "pk")
    )
    page = Paginator(events, 10).get_page(request.GET.get("page"))
    counts = _counts([event.pk for event in page])
    rows = [
        {
            "event": event,
            "problem": services.door_problem(event),
            "admitted": counts.get(event.pk, {}).get("admitted", 0),
            "total": counts.get(event.pk, {}).get("total", 0),
        }
        for event in page
    ]
    return render(request, "checkin/home.html", {"page": page, "rows": rows})


@door_staff
def door(request, pk):
    event = _event(request, pk)
    entries = CheckIn.objects.filter(event=event).select_related(
        "ticket", "ticket__registration__visitor", "checked_in_by"
    )
    counts = _counts([event.pk]).get(event.pk, {})
    context = {
        "event": event,
        "problem": services.door_problem(event),
        "admitted": counts.get("admitted", 0),
        "total": counts.get("total", 0),
        "page": Paginator(entries, 10).get_page(request.GET.get("page")),
    }
    return render(request, "checkin/door.html", context)


@door_staff
@require_POST
def lookup(request, pk):
    # POST, so a scanned code never appears in an address bar or a server log.
    event = _event(request, pk)
    query = request.POST.get("q", "")[:100]
    try:
        tickets = services.find_tickets(event, query, request.user)
    except services.CheckInRefused as error:
        messages.error(request, str(error))
        return redirect("checkin:door", pk=pk)
    if len(tickets) == 1:
        return redirect("checkin:ticket", pk=pk, number=tickets[0].ticket_number)
    context = {"event": event, "tickets": tickets, "query": query}
    return render(request, "checkin/results.html", context)


@door_staff
@require_http_methods(["GET", "POST"])
def ticket(request, pk, number):
    event = _event(request, pk)
    found = get_object_or_404(
        Ticket.objects.select_related("registration", "registration__visitor", "registration__event"),
        ticket_number=number,
        registration__event=event,
    )
    if request.method == "POST":
        try:
            entry = services.admit(
                found.pk, event.pk, request.user, bool(request.POST.get("unpaid_confirmed"))
            )
        except services.CheckInRefused as error:
            messages.error(request, str(error))
            return redirect("checkin:ticket", pk=pk, number=number)
        visitor = found.registration.visitor
        messages.success(
            request,
            f"{entry.get_status_display()}: {visitor.get_full_name() or visitor.username}, {number}.",
        )
        return redirect("checkin:door", pk=pk)
    context = {
        "event": event,
        "ticket": found,
        "problem": services.refusal(found, event),
        # Others on the same booking, so a group can be let in one after another.
        "others": found.registration.tickets.exclude(pk=found.pk).filter(
            ticket_status=TicketStatus.VALID
        ),
    }
    return render(request, "checkin/ticket.html", context)
