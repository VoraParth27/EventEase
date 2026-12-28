from django.urls import path

from . import views

app_name = "checkin"

urlpatterns = [
    path("", views.home, name="home"),
    path("<int:pk>/", views.door, name="door"),
    path("<int:pk>/lookup/", views.lookup, name="lookup"),
    path("<int:pk>/ticket/<str:number>/", views.ticket, name="ticket"),
]
