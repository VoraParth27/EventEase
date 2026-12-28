from django.urls import path

from . import views

app_name = "registrations"

urlpatterns = [
    path("", views.my_bookings, name="list"),
    path("manage/", views.organizer_list, name="organizer_list"),
    path("book/<int:pk>/", views.book, name="book"),
    path("<str:number>/", views.booking_detail, name="detail"),
    path("<str:number>/cancel/", views.booking_cancel, name="cancel"),
]
