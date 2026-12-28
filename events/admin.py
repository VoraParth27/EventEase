from django import forms
from django.contrib import admin

from notifications import services as notices
from registrations.services import cancel_all

from .models import Event, EventStatus, ReviewStatus
from .services import approve_events, reject_events, set_featured


class EventAdminForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        rejected = cleaned.get("approval_status") == ReviewStatus.REJECTED
        if rejected and cleaned.get("status") == EventStatus.PUBLISHED:
            cleaned["status"] = EventStatus.DRAFT
        return cleaned


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    form = EventAdminForm
    list_display = ("title", "organizer", "start_date", "status", "approval_status", "is_featured")
    list_filter = ("approval_status", "status", "is_featured", "event_type", "category")
    search_fields = ("title", "organizer__organization_name")
    list_select_related = ("organizer",)
    autocomplete_fields = ("organizer", "category", "venue")
    readonly_fields = ("slug", "created_at", "updated_at")
    date_hierarchy = "start_date"
    actions = ("approve", "reject", "feature", "unfeature")

    def save_model(self, request, obj, form, change):
        old = Event.objects.select_related("venue").get(pk=obj.pk) if change else None
        super().save_model(request, obj, form, change)
        if obj.status == EventStatus.CANCELLED:
            # Cancelling here must do what the organizer's Cancel button does.
            cancel_all(obj.registrations.all())
        if old is None:
            return
        if obj.status == EventStatus.CANCELLED and old.status != EventStatus.CANCELLED:
            notices.event_cancelled_by_admin(obj)
            return
        decided = (ReviewStatus.APPROVED, ReviewStatus.REJECTED)
        if obj.approval_status != old.approval_status and obj.approval_status in decided:
            notices.events_reviewed([obj], approved=obj.approval_status == ReviewStatus.APPROVED)
        notices.event_changed(obj, notices.event_details(old))

    @admin.action(description="Approve selected events", permissions=["change"])
    def approve(self, request, queryset):
        self.message_user(request, f"Approved: {approve_events(queryset, request.user)}")

    @admin.action(description="Reject selected events", permissions=["change"])
    def reject(self, request, queryset):
        self.message_user(request, f"Rejected: {reject_events(queryset, request.user)}")

    @admin.action(description="Feature on the homepage", permissions=["change"])
    def feature(self, request, queryset):
        self.message_user(request, f"Featured: {set_featured(queryset, True, request.user)}")

    @admin.action(description="Remove from featured", permissions=["change"])
    def unfeature(self, request, queryset):
        self.message_user(request, f"Removed: {set_featured(queryset, False, request.user)}")
