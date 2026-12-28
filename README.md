# EventEase

An event discovery, booking and management system built with Django and SQLite, for three kinds of
user: visitors, organizers and administrators.

All ten development phases are complete. It takes **no payments**: a paid booking is saved as
"Reserved, unpaid".

## Features

| Who | Can |
|---|---|
| Anyone | Browse, search and filter events; browse categories, venues and organizers; send a message |
| Visitor | Register, book tickets, show or download QR tickets, cancel, get notifications |
| Organizer | Manage events, see registrations and tickets, check people in by camera or search, view analytics |
| Administrator | Approve organizers and events; manage users, categories, venues and bookings; send notifications; charts, CSV reports, settings and an audit log |

## Technology

Python 3.11+, Django 5.2 LTS, SQLite, Pillow, qrcode, fpdf2 with uharfbuzz (PDF tickets), Bootstrap 5.3,
Bootstrap Icons and jsQR (stored in `static/vendor/`), Inter from Google Fonts. For a real server:
waitress.

## Installation

Run these inside the `eventease` folder. They create a virtual environment (`.venv`) and install the
packages into it.

**Windows (PowerShell)**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If PowerShell blocks the activate script, run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` first.

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

**Then, on every system**, create a secret key and paste it after `DJANGO_SECRET_KEY=` in `.env`:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

## Database

```bash
python manage.py migrate
```

The custom user model (`accounts.User`) is already in the first migration. Do not change
`AUTH_USER_MODEL` afterwards.

## Sample data

```bash
python manage.py seed_data
```

This adds 1 administrator, 5 organizers, 15 visitors, 10 categories, 10 venues, 20 events, and their
bookings, tickets, check-ins and notifications. It **prints a password** for the sample accounts; write
it down.

| Log in as | To see |
|---|---|
| `demo_admin` | the administration pages |
| `demo_organizer1` | an organizer's events, check-in and analytics |
| `demo_visitor01` | bookings and tickets |

Options: `--password "..."` to choose it, `--reset-password` to replace it. For development only: it
refuses to run unless `DJANGO_DEBUG=True`. See [docs/PHASE10.md](docs/PHASE10.md).

## Superuser

```bash
python manage.py createsuperuser
```

A superuser automatically gets the administrator role. You need one for Django admin.

## Development server

```bash
python manage.py runserver
```

- Site: http://127.0.0.1:8000/
- Administration pages: http://127.0.0.1:8000/manage/
- Django admin: http://127.0.0.1:8000/admin/ (creating accounts, changing roles, reading contact messages)

Emails, such as password reset links, are printed in the terminal running the server. For real email,
set the `DJANGO_EMAIL_...` values from `.env.example`.

## Testing

```bash
python manage.py test
python manage.py check
```

Tests use a temporary `test_db.sqlite3` file. If a run was interrupted and Django asks whether to delete
it, answer `yes`.

## Daily reminders

```bash
python manage.py send_reminders
```

Run it once a day; see [docs/PHASE8.md](docs/PHASE8.md) to schedule it.

## Camera check-in

Browsers allow the camera only on `http://127.0.0.1` or an https site. Check-in opens 24 hours before
an event; change this under **Settings** in the administration pages.

## Putting it online

Follow [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), and read [docs/SECURITY.md](docs/SECURITY.md) first.
Do not use `runserver` on a public site.

## Project layout

| Folder | Holds |
|---|---|
| `config/` | settings, main URL list, WSGI entry point |
| `core/` | homepage, contact, shared form and limit code, `seed_data` |
| `accounts/` | custom user, login, registration, profile, access rules |
| `events/` | events, their approval steps, search |
| `categories/`, `venues/` | the lists events choose from |
| `organizers/` | organizer profiles, dashboard, analytics |
| `registrations/` | bookings and capacity rules |
| `tickets/` | tickets, QR codes, PDF |
| `checkin/` | door rules and camera scanning |
| `notifications/` | in-app messages and reminders |
| `administration/` | `/manage/` pages, charts, reports, settings, audit log |
| `templates/`, `static/` | pages, styles, scripts |
| `media/` | uploaded pictures (not in Git) |
| `docs/` | notes on each phase, deployment and security |

Each app keeps its `models.py`, `views.py`, `urls.py`, `forms.py`, `services.py` and tests together
where it needs them.

## GitHub

Create an empty repository on GitHub, then:

```bash
git init
git add .
git status          # check that .env, db.sqlite3, .venv and media pictures are NOT listed
git commit -m "EventEase"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/eventease.git
git push -u origin main
```

Never commit `.env`, secret keys, passwords, the database, uploaded files or the virtual environment.

## Upgrading from an earlier download

1. Stop the server.
2. Extract the new zip over your existing folder and replace files when asked. Your `.env`,
   database and uploads are not in the zip, so they are kept.
3. With the virtual environment active, run `python -m pip install -r requirements.txt`,
   `python manage.py migrate`, then `python manage.py test`.

## Known limits

- No payments, and no way to mark a reservation as paid. "Revenue" is the value of unpaid bookings.
- Email addresses are not verified, and there is no two-step login.
- To change the number of tickets, cancel the booking and book again.
- Notifications appear only inside EventEase (no email, SMS or push) and update when a page loads.
- Reminders are created only when `send_reminders` runs.
- A check-in cannot be undone, and check-in needs a connection to the server.
- There are no separate door-staff accounts: the organizer or an administrator does check-in.
- A PDF already downloaded does not change if the booking is cancelled.
- PDF tickets leave emoji and some scripts (for example Tamil, Arabic and Chinese) blank.
- Creating accounts, changing roles and reading contact messages use Django admin.
- Changing a venue's details does not notify people booked for events there.
- Title search ignores capital letters for English letters only (a SQLite limit).

See [docs/SECURITY.md](docs/SECURITY.md) for security limits.
