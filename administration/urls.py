from django.urls import path

from .views import content, overview, people, records, reports, system

app_name = "administration"

urlpatterns = [
    path("", overview.dashboard, name="dashboard"),
    path("users/", people.users, name="users"),
    path("users/<int:pk>/active/", people.user_active, name="user_active"),
    path("organizers/", people.organizer_list, name="organizers"),
    path("organizers/<int:pk>/", people.organizer_detail, name="organizer_detail"),
    path(
        "organizers/<int:pk>/<slug:decision>/",
        people.organizer_decide,
        name="organizer_decide",
    ),
    path("events/", content.event_list, name="events"),
    path("events/<int:pk>/", content.event_detail, name="event_detail"),
    path("events/<int:pk>/<slug:name>/", content.event_action, name="event_action"),
    path("categories/", content.category_list, name="categories"),
    path("categories/new/", content.category_edit, name="category_add"),
    path("categories/<int:pk>/", content.category_edit, name="category_edit"),
    path("categories/<int:pk>/toggle/", content.category_toggle, name="category_toggle"),
    path("categories/<int:pk>/delete/", content.category_delete, name="category_delete"),
    path("venues/", content.venue_list, name="venues"),
    path("venues/new/", content.venue_edit, name="venue_add"),
    path("venues/<int:pk>/", content.venue_edit, name="venue_edit"),
    path("venues/<int:pk>/delete/", content.venue_delete, name="venue_delete"),
    path("registrations/", records.registration_list, name="registrations"),
    path(
        "registrations/<int:pk>/cancel/",
        records.registration_cancel,
        name="registration_cancel",
    ),
    path("tickets/", records.ticket_list, name="tickets"),
    path("check-ins/", records.checkin_list, name="checkins"),
    path("send-notification/", system.announce, name="announce"),
    path("reports/", reports.reports, name="reports"),
    path("settings/", system.settings_page, name="settings"),
    path("audit-log/", system.audit_log, name="audit"),
]
