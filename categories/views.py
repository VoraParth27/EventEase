from django.shortcuts import render

from events.queries import active_categories


def category_list(request):
    # Organizers see the same list inside their dashboard.
    user = request.user
    inside_dashboard = user.is_authenticated and user.is_organizer
    template = "categories/reference.html" if inside_dashboard else "categories/list.html"
    return render(request, template, {"categories": active_categories()})
