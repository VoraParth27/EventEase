"""Writes the in-app notifications.

Each function is called by the code that makes the change, inside the same
transaction, so a notice exists only if the change was saved.
"""
from datetime import timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import formats, timezone

from accounts.models import Role, User
from registrations.models import BookingStatus, Registration

from .models import Notification, NotificationType as Kind


def _when(value) -> str:
    return formats.date_format(timezone.localtime(value), "D, j M Y, g:i A")


def _where(event) -> str:
    return "Online" if event.event_type == "online" else f"{event.venue.name}, {event.venue.city}"


def _name(user) -> str:
    return user.get_full_name() or user.username


def _tickets(count: int) -> str:
    return f"{count} ticket{'s' if count != 1 else ''}"


def _note(recipient_id: int, kind: str, title: str, message: str, link="", key="") -> Notification:
    return Notification(
        recipient_id=recipient_id,
        notification_type=kind,
        title=title[:200],
        message=message,
        link=link,
        dedupe_key=key,
    )


def _save(notes: list) -> None:
    Notification.objects.bulk_create(notes)


def _booking_link(registration) -> str:
    return reverse("registrations:detail", args=[registration.registration_number])


def _admin_ids() -> list:
    return list(User.objects.filter(role=Role.ADMIN, is_active=True).values_list("pk", flat=True))


# --- Bookings ----------------------------------------------------------------
def booking_made(registration) -> None:
    event = registration.event
    count = _tickets(registration.number_of_tickets)
    unpaid = registration.booking_status == BookingStatus.RESERVED
    state = "Reserved, not paid yet." if unpaid else "Confirmed."
    link = _booking_link(registration)
    notes = [
        _note(
            registration.visitor_id, Kind.BOOKING, f"Booking saved: {event.title}",
            f"Booking {registration.registration_number} for {count}. {state} "
            f"Starts {_when(event.start_date)}.",
            link,
        ),
        _note(
            registration.visitor_id, Kind.TICKET, f"Your {count} for {event.title}",
            "Open the booking to show each QR code or download the PDF.",
            link,
        ),
    ]
    if event.organizer.user.notify_bookings:
        notes.append(_note(
            event.organizer.user_id, Kind.BOOKING, f"New booking: {event.title}",
            f"{_name(registration.visitor)} booked {count}. "
            f"Reference {registration.registration_number}.",
            f"{reverse('registrations:organizer_list')}?event={event.pk}",
        ))
    _save(notes)


def bookings_cancelled(registrations) -> None:
    """Tell each visitor. Call with the bookings that are being cancelled."""
    notes = []
    for registration in registrations.select_related("event"):
        event = registration.event
        if event.status == "cancelled":
            title = f"Event cancelled: {event.title}"
            text = "The event was cancelled."
        else:
            title = f"Booking cancelled: {event.title}"
            text = "Your booking was cancelled."
        notes.append(_note(
            registration.visitor_id, Kind.CANCELLATION, title,
            f"{text} Booking {registration.registration_number} and its tickets cannot be used.",
            _booking_link(registration),
        ))
    _save(notes)


def visitor_cancelled(registration) -> None:
    """Tell the organizer that places are free again."""
    event = registration.event
    if not event.organizer.user.notify_bookings:
        return
    _save([_note(
        event.organizer.user_id, Kind.CANCELLATION, f"Booking cancelled: {event.title}",
        f"{_name(registration.visitor)} cancelled {_tickets(registration.number_of_tickets)}. "
        f"Reference {registration.registration_number}.",
        f"{reverse('registrations:organizer_list')}?event={event.pk}",
    )])


# --- Events ------------------------------------------------------------------
def event_details(event) -> dict:
    """The details that booked visitors need to hear about when they change."""
    return {
        "name": event.title,
        "start time": event.start_date.replace(second=0, microsecond=0),
        "end time": event.end_date.replace(second=0, microsecond=0),
        "format": event.event_type,
        "venue": event.venue_id,
    }


def event_changed(event, before: dict) -> None:
    after = event_details(event)
    changed = [label for label, value in after.items() if before[label] != value]
    if not changed or event.status == "cancelled" or event.is_over:
        return
    message = (
        f"Changed: {', '.join(changed)}. Now starts {_when(event.start_date)}, "
        f"ends {_when(event.end_date)}. {_where(event)}."
    )
    _save([
        _note(
            registration.visitor_id, Kind.EVENT_UPDATE, f"Event updated: {event.title}",
            message, _booking_link(registration),
        )
        for registration in Registration.objects.active().filter(event=event)
    ])


def event_submitted(event) -> None:
    _save([
        _note(
            admin_id, Kind.APPROVAL, f"Event to review: {event.title}",
            f"{event.organizer.organization_name} is waiting for approval.",
            reverse("administration:event_detail", args=[event.pk]),
        )
        for admin_id in _admin_ids()
    ])


def events_reviewed(events, approved: bool) -> None:
    notes = []
    for event in events:
        if approved:
            title = f"Event approved: {event.title}"
            text = (
                "It is visible to visitors again."
                if event.status == "published"
                else "You can now publish it."
            )
        else:
            title = f"Event not approved: {event.title}"
            text = "It is back in draft. Edit it and submit it again."
        notes.append(_note(
            event.organizer.user_id, Kind.APPROVAL, title, text,
            reverse("events:manage", args=[event.pk]),
        ))
    _save(notes)


def event_cancelled_by_admin(event) -> None:
    _save([_note(
        event.organizer.user_id, Kind.CANCELLATION, f"Event cancelled: {event.title}",
        "An administrator cancelled your event. Its bookings were cancelled too.",
        reverse("events:manage", args=[event.pk]),
    )])


# --- Organizer accounts ------------------------------------------------------
def organizer_waiting(profile) -> None:
    _save([
        _note(
            admin_id, Kind.APPROVAL, f"Organizer to approve: {profile.organization_name}",
            "A new organizer account is waiting for approval.",
            reverse("administration:organizer_detail", args=[profile.pk]),
        )
        for admin_id in _admin_ids()
    ])


def organizers_reviewed(profiles, approved: bool) -> None:
    if approved:
        title = "Your organizer account is approved"
        text = "You can now submit events for review."
    else:
        title = "Your organizer account was not approved"
        text = "Check your organization details, or contact us."
    _save([
        _note(profile.user_id, Kind.APPROVAL, title, text, reverse("organizers:dashboard"))
        for profile in profiles
    ])


# --- Announcements -----------------------------------------------------------
def announce(recipient_ids, title: str, message: str) -> int:
    """A message written by an administrator."""
    notes = [_note(pk, Kind.ANNOUNCEMENT, title, message) for pk in recipient_ids]
    _save(notes)
    return len(notes)


# --- Reminders ---------------------------------------------------------------
@transaction.atomic
def send_reminders(hours: int = 48) -> int:
    """One reminder per booking for events starting soon. Safe to run repeatedly."""
    now = timezone.now()
    bookings = (
        Registration.objects.active()
        .filter(
            event__status="published",
            event__start_date__gt=now,
            event__start_date__lte=now + timedelta(hours=hours),
            visitor__is_active=True,
        )
        .select_related("event", "event__venue")
    )
    # A rescheduled event gets a new key, so its visitors are reminded again.
    due = {
        f"reminder:{booking.pk}:{int(booking.event.start_date.timestamp())}": booking
        for booking in bookings
    }
    sent = set(
        Notification.objects.filter(dedupe_key__startswith="reminder:").values_list(
            "dedupe_key", flat=True
        )
    )
    notes = []
    for key, booking in due.items():
        if key in sent:
            continue
        event = booking.event
        unpaid = (
            " Your booking is not paid yet."
            if booking.booking_status == BookingStatus.RESERVED
            else ""
        )
        notes.append(_note(
            booking.visitor_id, Kind.REMINDER, f"Reminder: {event.title}",
            f"Starts {_when(event.start_date)}. {_where(event)}. "
            f"You have {_tickets(booking.number_of_tickets)}.{unpaid}",
            _booking_link(booking), key,
        ))
    _save(notes)
    return len(notes)
