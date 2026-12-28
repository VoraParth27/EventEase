from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import AdminLoginForm
from .models import User

admin.site.login_form = AdminLoginForm


@admin.register(User)
class EventEaseUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_active", "created_at")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "email", "first_name", "last_name", "phone")
    readonly_fields = ("last_login", "date_joined", "created_at", "updated_at")
    fieldsets = UserAdmin.fieldsets + (
        ("EventEase", {"fields": ("role", "phone", "profile_image", "created_at", "updated_at")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("EventEase", {"fields": ("email", "role")}),
    )
