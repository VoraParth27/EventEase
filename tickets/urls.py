from django.urls import path

from . import views

app_name = "tickets"

urlpatterns = [
    path("manage/", views.organizer_list, name="organizer_list"),
    path("booking/<str:number>/pdf/", views.booking_pdf, name="booking_pdf"),
    path("<str:number>/", views.ticket_detail, name="detail"),
    path("<str:number>/pdf/", views.ticket_pdf, name="pdf"),
]
