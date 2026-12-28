from django import forms
from django.contrib import admin

from notifications import services as notices

from . import services
from .models import ApprovalStatus, OrganizerProfile


class OrganizerAdminForm(forms.ModelForm):
    website = forms.URLField(required=False, assume_scheme="https")

    class Meta:
        model = OrganizerProfile
        fields = "__all__"


@admin.register(OrganizerProfile)
class OrganizerProfileAdmin(admin.ModelAdmin):
    form = OrganizerAdminForm
    list_display = ("organization_name", "user", "contact_email", "approval_status", "created_at")
    list_filter = ("approval_status",)
    search_fields = ("organization_name", "contact_email", "user__username")
    autocomplete_fields = ("user",)
    readonly_fields = ("created_at",)
    actions = ("approve", "reject")

    def save_model(self, request, obj, form, change):
        old = OrganizerProfile.objects.get(pk=obj.pk).approval_status if change else None
        super().save_model(request, obj, form, change)
        if change and obj.approval_status != old and obj.approval_status != ApprovalStatus.PENDING:
            notices.organizers_reviewed([obj], obj.approval_status == ApprovalStatus.APPROVED)

    @admin.action(description="Approve selected organizers", permissions=["change"])
    def approve(self, request, queryset):
        updated = services.decide(queryset, ApprovalStatus.APPROVED, request.user)
        self.message_user(request, f"Approved: {updated}")

    @admin.action(description="Reject selected organizers", permissions=["change"])
    def reject(self, request, queryset):
        updated = services.decide(queryset, ApprovalStatus.REJECTED, request.user)
        self.message_user(request, f"Rejected: {updated}")
