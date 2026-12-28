"""Server-side access rules. Hiding a menu link is never the protection."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.views.decorators.cache import never_cache

from .models import Role

DASHBOARD_ROUTES = {
    Role.VISITOR: "accounts:visitor_dashboard",
    Role.ORGANIZER: "organizers:dashboard",
    Role.ADMIN: "administration:dashboard",
}


def dashboard_url(user) -> str:
    return reverse(DASHBOARD_ROUTES[user.role])


def role_required(*roles):
    """Anonymous users go to the login page; signed-in users with another role get 403."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)

        # never_cache stops the back button showing private pages after logout.
        return never_cache(login_required(wrapper))

    return decorator
