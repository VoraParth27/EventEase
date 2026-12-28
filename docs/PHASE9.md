# Phase 9: administration, analytics, reports and audit log

## What changed

| Area | Files |
|---|---|
| Administrator pages | `administration/views/`, `urls.py`, `forms.py`, `listing.py`, `templates/administration/` |
| Audit log and settings | `administration/models.py`, `audit.py` |
| Charts | `administration/charts.py`, `templates/includes/charts.html`, `column_chart.html` |
| Organizer analytics and settings | `organizers/views.py`, `templates/organizers/` |
| Decisions shared with Django admin | `events/services.py`, `organizers/services.py`, `accounts/services.py` |
| Migrations | `accounts/0003`, `administration/0001`, `notifications/0002` |
| Tests | `administration/tests.py` |

## Who can use what

Every page under `/manage/` checks on the server that the signed-in account has the Administrator role.
Visitors and organizers get "403 Forbidden"; people who are not signed in are sent to the login page.
This does not depend on Django's staff permissions, so give the Administrator role only to people you
trust with the whole platform.

## Rules

| Action | Rule |
|---|---|
| Deactivate an account | Not your own. Only a superuser can change another administrator's account. |
| Reject an organizer or event | Asks for confirmation first. |
| Cancel an event | Cancels its bookings and tickets and tells the visitors and the organizer. |
| Cancel a booking | Not after the event has ended or once one of its tickets has been used. |
| Delete a category or venue | Only if no event uses it. A category can be deactivated instead. |
| Lower a venue's capacity | Not below an upcoming in-person event planned there. |
| Send a notification | Shows the number of people first. It cannot be recalled. |

## Charts and figures

The charts cover the last 12 months and count bookings that have not been cancelled, by the month they
were made. **Revenue** is the value of those bookings. Nothing has been paid, because EventEase takes
no payments. Point at a bar to see its value, or open **Show as table**.

Organizer analytics include only that organizer's own events.

## Platform settings

| Setting | Effect |
|---|---|
| Support email and phone | Shown on the contact page |
| Most tickets per booking | 1 to 10, for new bookings |
| Check-in opens (hours before start) | Empty uses `DJANGO_CHECKIN_OPENS_HOURS_BEFORE` (24) |
| Remind visitors (hours before start) | Used by `send_reminders` unless `--hours` is given |

## Reports

Registrations made, events starting, or check-ins, for up to one year. The page shows the first 20 rows;
the CSV file has all of them. Text that a spreadsheet would run as a formula gets a leading `'`.
Report files contain names and email addresses, so store and share them carefully.

## Audit log

The **EventEase** tab records approvals, rejections, cancellations, featured events, category and venue
changes, account activation, announcements, settings changes, report downloads, and organizers
submitting, publishing, cancelling or deleting events. Entries cannot be edited or deleted in the app.

Edits made on Django admin's own forms are listed on the **Django admin** tab. Ordinary actions such as
booking, check-in and profile edits are not in the audit log.
