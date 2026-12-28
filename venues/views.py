from django.core.paginator import Paginator
from django.shortcuts import render

from accounts.models import Role
from accounts.permissions import role_required

from .models import Venue


@role_required(Role.ORGANIZER, Role.ADMIN)
def venue_list(request):
    page = Paginator(Venue.objects.all(), 12).get_page(request.GET.get("page"))
    return render(request, "venues/list.html", {"page": page})
