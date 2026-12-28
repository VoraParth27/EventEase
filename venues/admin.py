from django.contrib import admin

from .models import Venue


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "state", "capacity")
    list_filter = ("state", "city")
    search_fields = ("name", "city", "address")
    readonly_fields = ("created_at",)
