# Phase 7: check-in

## What changed

| Area | Files |
|---|---|
| Model and migrations | `checkin/models.py`, `checkin/migrations/`, `tickets/migrations/0003_*` |
| Door rules | `checkin/services.py` |
| Pages | `checkin/views.py`, `checkin/urls.py`, `templates/checkin/` |
| Camera scanning | `static/js/scanner.js`, `static/vendor/jsqr/` (jsQR 1.4.0, Apache-2.0) |
| No cancelling after entry | `registrations/models.py` |
| Settings | `DJANGO_CHECKIN_OPENS_HOURS_BEFORE` |
| Tests | `checkin/tests.py` |

## Rules

- An organizer works the door for their own events; an administrator for any event.
- Check-in is open from 24 hours before the start until the event ends. Change the number with
  `DJANGO_CHECKIN_OPENS_HOURS_BEFORE` in `.env`.
- The event must be published. An event waiting for re-approval after an edit stays open.
- A ticket gets in once. The rule is checked inside a write transaction and enforced by the database.
- An unpaid ticket is admitted only after staff tick the confirmation box. The entry is recorded as
  **Admitted, unpaid**.
- Scanning or looking up a ticket never admits anyone; staff press **Admit**.
- Once a ticket on a booking has been used, the visitor can no longer cancel that booking.

## Using the camera

Press **Start camera** on the door page. Browsers allow camera access only on `https://` or on the
computer running the server (`http://127.0.0.1:8000`). A phone opening the server by its network
address over plain http cannot use its camera; use the lookup box, or serve the site over https.

The camera restarts by itself after each admission. The ticket just handled is ignored while it stays
in view. A USB barcode scanner that types like a keyboard also works with the lookup box.

The QR value is sent by POST, so it does not appear in the address bar or in request logs.
