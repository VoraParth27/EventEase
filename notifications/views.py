from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import Role
from accounts.permissions import role_required

signed_in = role_required(Role.VISITOR, Role.ORGANIZER, Role.ADMIN)


def _back(request):
    """The list, on the tab the button was pressed on."""
    url = reverse("notifications:list")
    return redirect(f"{url}?show=unread" if request.POST.get("show") == "unread" else url)


@signed_in
def notification_list(request):
    notes = request.user.notifications.all()
    show = "unread" if request.GET.get("show") == "unread" else "all"
    if show == "unread":
        notes = notes.filter(is_read=False)
    page = Paginator(notes, 15).get_page(request.GET.get("page"))
    return render(request, "notifications/list.html", {"page": page, "show": show})


@signed_in
@require_POST
def open_notification(request, pk):
    # Someone else's notification gives 404.
    note = get_object_or_404(request.user.notifications, pk=pk)
    if not note.is_read:
        note.is_read = True
        note.save(update_fields=["is_read"])
    if note.link and url_has_allowed_host_and_scheme(note.link, allowed_hosts=None):
        return redirect(note.link)
    return _back(request)


@signed_in
@require_POST
def mark_read(request, pk):
    note = get_object_or_404(request.user.notifications, pk=pk)
    note.is_read = True
    note.save(update_fields=["is_read"])
    return _back(request)


@signed_in
@require_POST
def mark_all_read(request):
    count = request.user.notifications.filter(is_read=False).update(is_read=True)
    if count:
        messages.success(request, f"Marked {count} as read.")
    return _back(request)
