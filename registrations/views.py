from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from accounts.models import Role
from accounts.permissions import role_required
from events.models import Event

from . import services
from .forms import ConfirmForm, QuantityForm
from .models import Registration


def _own_booking(request, number: str) -> Registration:
    # Someone else's reference gives 404.
    return get_object_or_404(
        Registration.objects.select_related("event", "event__venue", "event__organizer"),
        registration_number=number,
        visitor=request.user,
    )


@role_required(Role.VISITOR)
@require_http_methods(["GET", "POST"])
def book(request, pk):
    event = get_object_or_404(Event.objects.public().select_related("venue"), pk=pk)
    event_page = redirect("events:detail", slug=event.slug)

    if request.method == "POST":
        form = ConfirmForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Choose your tickets again.")
            return redirect("registrations:book", pk=pk)
        try:
            registration = services.book(request.user, pk, **form.cleaned_data)
        except services.AlreadyBooked as error:
            messages.info(request, str(error))
            return redirect("registrations:detail", number=error.registration.registration_number)
        except services.PriceChanged as error:
            messages.warning(request, str(error))
            quantity = form.cleaned_data["quantity"]
            return redirect(f"{reverse('registrations:book', args=[pk])}?quantity={quantity}")
        except services.BookingError as error:
            messages.error(request, str(error))
            return event_page
        messages.success(request, f"Booking {registration.registration_number} saved.")
        return redirect("registrations:detail", number=registration.registration_number)

    existing = Registration.objects.active().filter(event=event, visitor=request.user).first()
    if existing:
        return redirect("registrations:detail", number=existing.registration_number)
    seats_left = event.seats_left
    if event.registration_state != "open" or not seats_left:
        messages.info(request, "Booking is not open for this event.")
        return event_page

    form = QuantityForm(request.GET if "quantity" in request.GET else None, seats_left=seats_left)
    context = {"event": event, "form": form, "seats_left": seats_left}
    if form.is_bound and form.is_valid():
        context["quantity"] = form.cleaned_data["quantity"]
        context["total"] = event.ticket_price * form.cleaned_data["quantity"]
        return render(request, "registrations/review.html", context)
    return render(request, "registrations/book.html", context)


@role_required(Role.VISITOR)
def my_bookings(request):
    bookings = Registration.objects.filter(visitor=request.user).select_related("event")
    page = Paginator(bookings, 10).get_page(request.GET.get("page"))
    return render(request, "registrations/list.html", {"page": page})


@role_required(Role.VISITOR)
def booking_detail(request, number):
    registration = _own_booking(request, number)
    is_public = Event.objects.public().filter(pk=registration.event_id).exists()
    tickets = list(registration.tickets.select_related("registration__event"))
    context = {
        "registration": registration,
        "is_public": is_public,
        "tickets": tickets,
        "can_download": any(ticket.is_usable for ticket in tickets),
    }
    return render(request, "registrations/detail.html", context)


@role_required(Role.VISITOR)
@require_http_methods(["GET", "POST"])
def booking_cancel(request, number):
    registration = _own_booking(request, number)
    if request.method == "POST":
        try:
            services.cancel_booking(registration.pk, request.user)
        except services.BookingError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Booking cancelled.")
        return redirect("registrations:detail", number=number)
    if not registration.can_cancel:
        return redirect("registrations:detail", number=number)
    return render(request, "registrations/cancel.html", {"registration": registration})


@role_required(Role.ORGANIZER)
def organizer_list(request):
    """Bookings for the signed-in organizer's own events only."""
    events = Event.objects.filter(organizer__user=request.user).order_by("title", "pk")
    bookings = Registration.objects.filter(event__organizer__user=request.user)
    chosen = request.GET.get("event", "")
    selected = next((event for event in events if str(event.pk) == chosen), None)
    if selected:
        bookings = bookings.filter(event=selected)
    context = {
        "events": events,
        "selected": selected,
        "totals": services.booking_totals(bookings),
        "page": Paginator(bookings.select_related("event", "visitor"), 20).get_page(
            request.GET.get("page")
        ),
    }
    return render(request, "registrations/organizer_list.html", context)
