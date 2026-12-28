"""Announcements, platform settings and the audit log."""
from django.contrib import messages
from django.contrib.admin.models import LogEntry
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import formats, timezone
from django.views.decorators.http import require_http_methods

from notifications import services as notices

from ..audit import record
from ..forms import AnnouncementForm, SettingsForm
from ..listing import admin_only, cell, render_list, search_text
from ..models import AuditLog, PlatformSettings


@admin_only
@require_http_methods(["GET", "POST"])
def announce(request):
    """Write, check how many people will get it, then send."""
    step = request.POST.get("step", "")
    form = AnnouncementForm(request.POST if request.method == "POST" else None)
    preview = None
    if request.method == "POST" and step != "edit" and form.is_valid():
        data = form.cleaned_data
        if step == "send":
            with transaction.atomic():
                count = notices.announce(data["recipients"], data["title"], data["message"])
                record(request.user, "Sent notification", data["title"], f"{count} recipient(s)")
            messages.success(request, f"Sent to {count} {'person' if count == 1 else 'people'}.")
            return redirect("administration:announce")
        preview = {
            "count": len(data["recipients"]),
            "title": data["title"],
            "message": data["message"],
        }
    return render(request, "administration/announce.html", {"form": form, "preview": preview})


@admin_only
@require_http_methods(["GET", "POST"])
def settings_page(request):
    form = SettingsForm(request.POST or None, instance=PlatformSettings.load())
    if request.method == "POST" and form.is_valid():
        if form.changed_data:
            with transaction.atomic():
                form.save()
                changes = ", ".join(
                    f"{form.fields[name].label}: {form.cleaned_data[name] or 'empty'}"
                    for name in form.changed_data
                )
                record(request.user, "Changed platform settings", details=changes)
        messages.success(request, "Settings saved.")
        return redirect("administration:settings")
    return render(request, "administration/form.html", {
        "title": "Platform settings",
        "intro": "These apply to the whole site as soon as you save.",
        "form": form,
        "button": "Save settings",
    })


@admin_only
def audit_log(request):
    """Our own log, plus Django admin's history for changes made there."""
    django_admin = request.GET.get("source") == "django"
    tabs = [
        ("EventEase", reverse("administration:audit"), not django_admin),
        ("Django admin", reverse("administration:audit") + "?source=django", django_admin),
    ]
    query = search_text(request)
    if django_admin:
        queryset = LogEntry.objects.select_related("user", "content_type").order_by(
            "-action_time", "-pk"
        )
        if query:
            queryset = queryset.filter(
                Q(user__username__icontains=query) | Q(object_repr__icontains=query)
            )
    else:
        queryset = AuditLog.objects.all()
        if query:
            queryset = queryset.filter(
                Q(actor_name__icontains=query) | Q(action__icontains=query)
                | Q(target__icontains=query)
            )

    def when(value):
        return formats.date_format(timezone.localtime(value), "j M Y, g:i A")

    def row(entry):
        if django_admin:
            verb = {1: "Added", 2: "Changed", 3: "Deleted"}.get(entry.action_flag, "Changed")
            kind = entry.content_type.name if entry.content_type else "record"
            cells = [
                cell("Time", when(entry.action_time)),
                cell("Who", entry.user.username),
                cell("Action", f"{verb} {kind}"),
                cell("Target", entry.object_repr, sub=entry.get_change_message()),
            ]
        else:
            cells = [
                cell("Time", when(entry.created_at)),
                cell("Who", entry.actor_name),
                cell("Action", entry.action),
                cell("Target", entry.target, sub=entry.details),
            ]
        return {"cells": cells, "actions": []}

    return render_list(
        request, queryset, row,
        title="Audit log", headers=["Time", "Who", "Action", "Target"],
        tabs=tabs, source="django" if django_admin else "",
        search_label="Person, action or target",
        intro="A record of changes. Entries cannot be edited here.",
        empty=("bi-journal-text", "No entries", "Changes are listed here as they happen."),
    )
