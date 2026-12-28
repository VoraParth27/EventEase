"""Shared pieces of the administrator's list and detail pages.

Views describe rows as plain data and one template draws them, so every list
stacks the same way on a phone.
"""
from django.core.paginator import Paginator
from django.shortcuts import render

from accounts.models import Role
from accounts.permissions import role_required

PER_PAGE = 20

# Every administrator view carries this. Menus only hide links; this is the check.
admin_only = role_required(Role.ADMIN)


def cell(label: str, text, url: str = "", sub: str = "", badge: str = "") -> dict:
    return {"label": label, "text": text, "url": url, "sub": sub, "badge": badge}


def action(label: str, url: str, post: bool = False, style: str = "outline-primary", about="") -> dict:
    """`about` names the row for screen readers, as every row has the same buttons."""
    return {"label": label, "url": url, "post": post, "style": style, "about": about}


def select(name: str, label: str, choices, request) -> dict:
    """A filter drop-down. Unknown values are treated as "all"."""
    value = request.GET.get(name, "")
    if value not in [key for key, _ in choices]:
        value = ""
    return {"name": name, "label": label, "choices": choices, "value": value}


def search_text(request) -> str:
    return request.GET.get("q", "").strip()[:100]


def render_list(request, queryset, make_row, **context):
    page = Paginator(queryset, PER_PAGE).get_page(request.GET.get("page"))
    rows = [make_row(item) for item in page]
    context.update(
        page=page,
        rows=rows,
        has_actions=any(row["actions"] for row in rows),
        query=search_text(request),
        filtered=bool(search_text(request) or any(f["value"] for f in context.get("filters", []))),
    )
    return render(request, "administration/list.html", context)


def confirm(request, *, heading, subject, warning, button, back):
    """The page shown before anything destructive. The same URL takes the POST."""
    return render(request, "administration/confirm.html", {
        "heading": heading, "subject": subject, "warning": warning,
        "button": button, "back": back,
    })
