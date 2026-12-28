from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from events.queries import active_categories, public_cards

from .models import Category


def category_list(request):
    # Organizers see the same list inside their dashboard.
    user = request.user
    inside_dashboard = user.is_authenticated and user.is_organizer
    template = "categories/reference.html" if inside_dashboard else "categories/list.html"
    return render(request, template, {"categories": active_categories()})


@require_GET
def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug, is_active=True)
    events = public_cards().filter(category=category)
    page = Paginator(events, 9).get_page(request.GET.get("page"))
    return render(request, "categories/detail.html", {"category": category, "page": page})
