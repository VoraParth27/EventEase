from django.urls import path

from . import public_views, views

app_name = "events"

# Organizer pages live under manage/. "details/" keeps event addresses from ever
# clashing with them, and <str:> allows titles in any script.
urlpatterns = [
    path("", public_views.explore, name="explore"),
    path("details/<str:slug>/", public_views.detail, name="detail"),
    path("manage/", views.event_list, name="list"),
    path("manage/new/", views.event_create, name="create"),
    path("manage/<int:pk>/", views.event_manage, name="manage"),
    path("manage/<int:pk>/edit/", views.event_edit, name="edit"),
    path("manage/<int:pk>/submit/", views.event_submit, name="submit"),
    path("manage/<int:pk>/publish/", views.event_publish, name="publish"),
    path("manage/<int:pk>/cancel/", views.event_cancel, name="cancel"),
    path("manage/<int:pk>/delete/", views.event_delete, name="delete"),
]
