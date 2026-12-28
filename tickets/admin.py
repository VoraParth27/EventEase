from django.contrib import admin

from .models import Ticket


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    """Tickets are viewed here. They change only when their booking does."""

    list_display = ("ticket_number", "event", "registration", "ticket_status", "generated_at")
    list_filter = ("ticket_status",)
    search_fields = ("ticket_number", "registration__registration_number")
    list_select_related = ("registration", "registration__event")
    # The QR code value is left out: whoever has it has the ticket.
    fields = ("ticket_number", "registration", "ticket_status", "generated_at")

    @admin.display(description="Event")
    def event(self, ticket):
        return ticket.registration.event.title

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
