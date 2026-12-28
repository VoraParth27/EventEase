# Phase 8: notifications

## What changed

| Area | Files |
|---|---|
| Model and migration | `notifications/models.py`, `notifications/migrations/0001_initial.py` |
| Writing notices | `notifications/services.py` |
| Where they are triggered | `registrations/services.py`, `events/`, `organizers/` |
| Pages and bell | `notifications/views.py`, `urls.py`, `context_processors.py`, `templates/` |
| Reminder command | `notifications/management/commands/send_reminders.py` |
| Tests | `notifications/tests.py` |

## Who is told what

| When | Visitor | Organizer | Administrators |
|---|---|---|---|
| Booking made | booking, and tickets ready | new booking | |
| Visitor cancels | booking cancelled | booking cancelled | |
| Event cancelled | each booked visitor | if an administrator did it | |
| Administrator cancels a booking | booking cancelled | | |
| Start, end, venue, format or name changes | each booked visitor | | |
| Event submitted, or edited so it needs review | | | to review |
| Event approved or rejected | | yes | |
| Organizer signs up | | | to approve |
| Organizer approved or rejected | | yes | |
| Event starts soon (command below) | reminder | | |

Notices are saved in the same transaction as the change. They appear inside EventEase only: nothing is
emailed or pushed, and the count updates when a page loads. Changing a venue's own address in Django
admin does not create notices.

## Reminders

```bash
python manage.py send_reminders
```

This reminds each booked visitor about published events starting in the next 48 hours (`--hours` changes
this). Each booking is reminded once, so it is safe to run again. A rescheduled event is reminded again.
Run it once a day.

**Windows Task Scheduler**: choose *Create Basic Task*, trigger *Daily*, action *Start a program*, then:

| Field | Value |
|---|---|
| Program/script | full path to `eventease\.venv\Scripts\python.exe` |
| Add arguments | `manage.py send_reminders` |
| Start in | full path to the `eventease` folder |

**Linux (cron)**

```
0 9 * * * /path/to/eventease/.venv/bin/python /path/to/eventease/manage.py send_reminders
```
