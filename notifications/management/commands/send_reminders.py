from django.core.management.base import BaseCommand, CommandError

from administration.models import PlatformSettings
from notifications.services import send_reminders


class Command(BaseCommand):
    help = "Create reminders for bookings of events that start soon. Run it once a day."

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours", type=int, default=None,
            help="Remind about events starting within this many hours. "
            "Defaults to the platform setting (48 unless changed).",
        )

    def handle(self, *args, **options):
        hours = options["hours"]
        if hours is None:
            hours = PlatformSettings.load().reminder_hours
        if hours < 1:
            raise CommandError("--hours must be at least 1.")
        count = send_reminders(hours)
        self.stdout.write(f"Reminders created: {count}")
