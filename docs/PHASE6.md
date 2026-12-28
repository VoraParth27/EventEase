# Phase 6: tickets and QR codes

## What changed

| Area | Files |
|---|---|
| Model and migrations | `tickets/models.py`, `tickets/migrations/` |
| Creating and cancelling tickets | `tickets/services.py`, `registrations/services.py` |
| QR codes and PDF | `tickets/qr.py`, `tickets/pdf.py`, `tickets/fonts/` |
| Pages | `tickets/views.py`, `tickets/urls.py`, `templates/tickets/`, `templates/registrations/` |
| Django admin | `tickets/admin.py`, `events/admin.py` |
| Print layout | `static/css/eventease.css`, `static/js/main.js` |
| New packages | `requirements.txt` |
| Tests | `tickets/tests.py` |

## Rules

- A booking gets one ticket per place, saved in the same transaction as the booking.
- Cancelling a booking or its event cancels the tickets. This includes cancelling an event in
  Django admin, which before this phase left its bookings active.
- A ticket is **Valid**, **Expired** (the event has ended) or **Cancelled**. Only a valid ticket
  shows a QR code or can be downloaded or printed from its page.
- Unpaid reservations get tickets too, marked **UNPAID** on screen and in the PDF.
- Visitors see only their own tickets. Organizers see ticket records for their own events, without
  QR codes. Administrators can view records in Django admin.
- The second migration creates tickets for bookings made before this phase.

## The QR code

It holds `EVENTEASE:` followed by a long random value: no name, email or booking reference. The image
is drawn when a page or PDF is requested and is not saved in `media/`, because anyone with a file's
address could open it.

## PDF text

The PDF uses the Noto Sans fonts in `tickets/fonts/` (licence: `OFL.txt`) with HarfBuzz shaping. It
prints Latin, Greek, Cyrillic, Gujarati and Devanagari text. Other scripts and emoji are left blank.

Two things in `tickets/` look unusual and are deliberate. Both have a test.

- The Devanagari letters were removed from the main `NotoSans` font. Otherwise Hindi next to English
  is printed with its vowels out of place.
- `TicketPDF` works around a bug in fpdf2 2.9.0 that dropped the first words of some mixed-language
  lines. Check whether it is still needed before upgrading fpdf2.
