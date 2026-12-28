"""Root URL configuration. Each app owns its own urls.py."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "EventEase Admin"
admin.site.site_title = "EventEase Admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("events/", include("events.urls")),
    path("categories/", include("categories.urls")),
    path("venues/", include("venues.urls")),
    path("organizers/", include("organizers.urls")),
    path("registrations/", include("registrations.urls")),
    path("tickets/", include("tickets.urls")),
    path("check-in/", include("checkin.urls")),
    path("notifications/", include("notifications.urls")),
    # "manage/" keeps the platform dashboard apart from Django's own "admin/".
    path("manage/", include("administration.urls")),
]

if settings.DEBUG:
    # Development only. In production the web server must serve /media/.
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
