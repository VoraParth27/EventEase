"""Pages anyone can see. They only ever query Event.objects.public()."""
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from registrations.models import Registration

from .forms import EventSearchForm
from .models import Event
from .queries import public_cards
from .search import apply_filters

PAGE_SIZE = 9


@require_GET
def explore(request):
    form = EventSearchForm(request.GET or None)
    filters = {}
    if form.is_bound:
        form.is_valid()  # invalid fields show an error; the valid ones still apply
        filters = form.cleaned_data
    events = apply_filters(public_cards(), filters)
    context = {
        "form": form,
        "page": Paginator(events, PAGE_SIZE).get_page(request.GET.get("page")),
        "filtering": any(filters.get(name) for name in ("q", "category", "city", "type", "date")),
        # Keeps the extra filters open on phones when one of them is in use.
        "extra_open": any(
            request.GET.get(name) for name in ("category", "city", "type", "date", "sort")
        ),
    }
    return render(request, "events/explore.html", context)


@require_GET
def detail(request, slug):
    # Finished events stay readable at their address; hidden ones give 404.
    event = get_object_or_404(
        Event.objects.public().select_related("category", "venue", "organizer"), slug=slug
    )
    booking = None
    if request.user.is_authenticated:
        booking = Registration.objects.active().filter(event=event, visitor=request.user).first()
    context = {"event": event, "seats_left": event.seats_left, "booking": booking}
    return render(request, "events/detail.html", context)
