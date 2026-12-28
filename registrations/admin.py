from django.contrib import admin
from django.db import transaction

from administration.audit import record

from .models import Registration
from .services import cancel_all


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    """Bookings are viewed here, never edited: editing could oversell an event."""

    list_display = (
        "registration_number", "event", "visitor", "number_of_tickets",
        "total_amount", "booking_status", "created_at",
    )
    list_filter = ("booking_status",)
    search_fields = ("registration_number", "visitor__username", "visitor__email", "event__title")
    list_select_related = ("event", "visitor")
    date_hierarchy = "created_at"
    actions = ("cancel_selected",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_cancel_permission(self, request):
        return request.user.has_perm("registrations.change_registration")

    @admin.action(description="Cancel selected bookings", permissions=["cancel"])
    def cancel_selected(self, request, queryset):
        with transaction.atomic():
            numbers = list(queryset.active().values_list("registration_number", flat=True))
            count = cancel_all(queryset)
            for number in numbers:
                record(request.user, "Cancelled booking", number)
        self.message_user(request, f"Cancelled: {count}")
