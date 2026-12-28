# Phase 5: booking

## What changed

| Area | Files |
|---|---|
| Model and migration | `registrations/models.py`, `registrations/migrations/0001_initial.py` |
| Booking and cancellation rules | `registrations/services.py` |
| Pages | `registrations/views.py`, `forms.py`, `urls.py`, `templates/registrations/` |
| Event rules that depend on bookings | `events/models.py`, `events/services.py`, `events/views.py` |
| Dashboards and event page | `accounts/`, `organizers/`, `administration/`, `templates/` |
| Test database is now a file | `config/settings.py` |
| Tests | `registrations/tests.py` |

## Rules

- Only visitor accounts can book, and only while the event is public and registration is open.
- 1 to 10 tickets per booking; one active booking per visitor for each event.
- Free events: **Confirmed**. Paid events: **Reserved, unpaid**.
- A booking can be cancelled by its owner until the event starts. Its places are released.
- Cancelling an event cancels all its bookings.
- Capacity cannot be reduced below the places already booked.
- An event with any booking history cannot be deleted.
- Administrators can view and cancel bookings in Django admin, but not edit or delete them.

## Preventing overbooking

Each booking checks the seats and saves inside one transaction that takes SQLite's write lock at the
start (`transaction_mode = IMMEDIATE`), so requests queue instead of reading the same count.
`SimultaneousBookingTests` starts 20 threads for 5 places and expects exactly 5 bookings.
