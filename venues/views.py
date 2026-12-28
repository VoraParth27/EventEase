from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from events.queries import listed_venues, venue_events

from .models import Venue


@require_GET
def venue_list(request):
    # Organizers see the same list inside their dashboard.
    user = request.user
    inside_dashboard = user.is_authenticated and user.is_organizer
    template = "venues/reference.html" if inside_dashboard else "venues/list.html"
    page = Paginator(listed_venues(), 12).get_page(request.GET.get("page"))
    return render(request, template, {"page": page})


@require_GET
def venue_detail(request, pk):
    venue = get_object_or_404(Venue, pk=pk)
    page = Paginator(venue_events(venue), 9).get_page(request.GET.get("page"))
    return render(request, "venues/detail.html", {"venue": venue, "page": page})
