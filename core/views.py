from datetime import timedelta

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from administration.models import PlatformSettings
from events.queries import active_categories, public_cards

from . import throttle
from .forms import ContactForm


@require_GET
def home(request: HttpRequest) -> HttpResponse:
    """Public homepage, built from what is in the database."""
    events = public_cards()
    context = {
        "featured_events": events.filter(is_featured=True)[:3],
        "upcoming_events": events[:6],
        "categories": active_categories()[:6],
    }
    return render(request, "core/home.html", context)


@require_GET
def about(request: HttpRequest) -> HttpResponse:
    return render(request, "core/about.html")


@require_http_methods(["GET", "POST"])
def contact(request: HttpRequest) -> HttpResponse:
    initial = {}
    if request.user.is_authenticated:
        initial = {"name": request.user.get_full_name(), "email": request.user.email}
    form = ContactForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        if throttle.take(timedelta(hours=1), ("contact", (throttle.client_ip(request),), 5)):
            form.save()
            messages.success(request, "Thank you. Your message has been received.")
            return redirect("core:contact")
        form.add_error(None, "You have sent several messages. Please try again in an hour.")
    context = {"form": form, "platform": PlatformSettings.load()}
    return render(request, "core/contact.html", context)
