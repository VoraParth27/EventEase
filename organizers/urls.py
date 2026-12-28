from django.urls import path

from . import views

app_name = "organizers"

urlpatterns = [
    path("", views.organizer_list, name="list"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("organization/", views.organization, name="organization"),
    path("analytics/", views.analytics, name="analytics"),
    path("settings/", views.settings_page, name="settings"),
    path("<int:pk>/", views.public_profile, name="public"),
]
