from django.contrib import admin

from .models import CheckIn


@admin.register(CheckIn)
class CheckInAdmin(admin.ModelAdmin):
    """Entries are a record of what happened at the door, so they are never edited."""

    list_display = ("ticket", "event", "checked_in_by", "checkin_time", "status")
    list_filter = ("status",)
    search_fields = ("ticket__ticket_number", "event__title")
    list_select_related = ("ticket", "event", "checked_in_by")
    date_hierarchy = "checkin_time"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
