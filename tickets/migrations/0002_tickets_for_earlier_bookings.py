"""Bookings made before tickets existed get their tickets now."""
from django.db import migrations
from django.utils import timezone


def issue_missing_tickets(apps, schema_editor):
    Registration = apps.get_model("registrations", "Registration")
    Ticket = apps.get_model("tickets", "Ticket")
    active = Registration.objects.exclude(booking_status="cancelled")
    # Earlier versions left bookings active if an event was cancelled in Django admin.
    active.filter(event__status="cancelled").update(
        booking_status="cancelled", cancelled_at=timezone.now()
    )
    for registration in active.iterator():
        missing = registration.number_of_tickets - Ticket.objects.filter(
            registration=registration
        ).count()
        # Numbers and QR codes come from the model field defaults.
        Ticket.objects.bulk_create(
            [Ticket(registration=registration) for _ in range(max(missing, 0))]
        )


class Migration(migrations.Migration):
    dependencies = [
        ("tickets", "0001_initial"),
        ("registrations", "0001_initial"),
        ("events", "0001_initial"),
    ]

    operations = [migrations.RunPython(issue_missing_tickets, migrations.RunPython.noop)]
