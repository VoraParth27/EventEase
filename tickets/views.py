from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_safe

from accounts.models import Role
from accounts.permissions import role_required
from events.models import Event, EventStatus
from registrations.models import Registration

from . import pdf
from .models import Ticket, TicketStatus
from .qr import qr_data_uri

TICKET_RELATIONS = (
    "registration",
    "registration__visitor",
    "registration__event",
    "registration__event__venue",
    "registration__event__organizer",
)


def _own_ticket(request, number: str) -> Ticket:
    # Someone else's ticket number gives 404.
    return get_object_or_404(
        Ticket.objects.select_related(*TICKET_RELATIONS),
        ticket_number=number,
        registration__visitor=request.user,
    )


def _download(tickets, name: str) -> HttpResponse:
    response = HttpResponse(pdf.render(tickets), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="eventease-{name}.pdf"'
    return response


@role_required(Role.VISITOR)
def ticket_detail(request, number):
    ticket = _own_ticket(request, number)
    context = {
        "ticket": ticket,
        "registration": ticket.registration,
        # A ticket that cannot be used gets no code at all.
        "qr": qr_data_uri(ticket.qr_payload) if ticket.is_usable else "",
    }
    return render(request, "tickets/detail.html", context)


@role_required(Role.VISITOR)
@require_safe
def ticket_pdf(request, number):
    ticket = _own_ticket(request, number)
    if not ticket.is_usable:
        messages.info(request, "This ticket can no longer be used, so it cannot be downloaded.")
        return redirect("tickets:detail", number=number)
    return _download([ticket], ticket.ticket_number)


@role_required(Role.VISITOR)
@require_safe
def booking_pdf(request, number):
    registration = get_object_or_404(Registration, registration_number=number, visitor=request.user)
    tickets = [
        ticket
        for ticket in registration.tickets.select_related(*TICKET_RELATIONS)
        if ticket.is_usable
    ]
    if not tickets:
        messages.info(request, "This booking has no tickets to download.")
        return redirect("registrations:detail", number=number)
    return _download(tickets, registration.registration_number)


def filter_by_state(tickets, state: str):
    """The same states that Ticket.state shows."""
    cancelled = Q(ticket_status=TicketStatus.CANCELLED) | Q(
        registration__event__status=EventStatus.CANCELLED
    )
    if state == "cancelled":
        return tickets.filter(cancelled)
    if state == "used":
        return tickets.exclude(cancelled).filter(ticket_status=TicketStatus.USED)
    unused = tickets.exclude(cancelled).filter(ticket_status=TicketStatus.VALID)
    ended = Q(registration__event__end_date__lt=timezone.now())
    if state == "expired":
        return unused.filter(ended)
    return unused.exclude(ended)


@role_required(Role.ORGANIZER)
def organizer_list(request):
    """Tickets for the signed-in organizer's own events only. QR codes are never shown."""
    events = Event.objects.filter(organizer__user=request.user).order_by("title", "pk")
    tickets = Ticket.objects.filter(registration__event__organizer__user=request.user)

    query = request.GET.get("q", "").strip()[:100]
    if query:
        tickets = tickets.filter(
            Q(ticket_number__icontains=query)
            | Q(registration__registration_number__icontains=query)
            | Q(registration__visitor__email__icontains=query)
            | Q(registration__visitor__username__icontains=query)
            | Q(registration__visitor__first_name__icontains=query)
            | Q(registration__visitor__last_name__icontains=query)
        )
    chosen = request.GET.get("event", "")
    selected = next((event for event in events if str(event.pk) == chosen), None)
    if selected:
        tickets = tickets.filter(registration__event=selected)
    state = request.GET.get("status", "")
    if state in ("valid", "used", "expired", "cancelled"):
        tickets = filter_by_state(tickets, state)
    else:
        state = ""

    page = Paginator(
        tickets.select_related(*TICKET_RELATIONS).order_by("-pk"), 20
    ).get_page(request.GET.get("page"))
    context = {
        "events": events,
        "selected": selected,
        "query": query,
        "status": state,
        "filtered": bool(query or selected or state),
        "page": page,
    }
    return render(request, "tickets/organizer_list.html", context)
