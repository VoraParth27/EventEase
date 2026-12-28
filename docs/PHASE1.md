# Phase 1 guide

## 1. Requirements

- Python 3.11 or newer (tested on 3.13)
- pip and venv (included with Python)
- Git
- An internet connection for installing packages and loading the Inter font
- The packages in `requirements.txt`: Django 5.2.20 and Pillow 13.0.0

To run the finished project, follow the installation steps in [README.md](../README.md).

## 2 and 4. How the project was created

You do **not** need to run these if you have this folder. They record how it was built.

```bash
mkdir eventease
cd eventease
python -m venv .venv          # then activate it (see README)
python -m pip install Django==5.2.20 Pillow==13.0.0
django-admin startproject config .

python manage.py startapp core
python manage.py startapp accounts
python manage.py startapp events
python manage.py startapp categories
python manage.py startapp venues
python manage.py startapp organizers
python manage.py startapp registrations
python manage.py startapp tickets
python manage.py startapp checkin
python manage.py startapp notifications
python manage.py startapp administration

# Create the shared folders (PowerShell: use New-Item -ItemType Directory)
mkdir -p templates/includes templates/core static/css static/js static/images static/vendor
mkdir -p media/events media/profiles media/tickets docs
# Bootstrap 5.3.9 and Bootstrap Icons 1.13.2 files were then copied into static/vendor/

# Write accounts/models.py and set AUTH_USER_MODEL BEFORE this step
python manage.py makemigrations accounts
python manage.py migrate
```

## 3. Folder structure

```text
eventease/
├── manage.py
├── requirements.txt
├── README.md
├── .env.example
├── .gitignore
├── config/                 settings.py, env.py, urls.py, wsgi.py, asgi.py
├── core/                   homepage view, URL and tests
├── accounts/               User model, validators, admin, migration, tests
├── events/  categories/  venues/  organizers/
├── registrations/  tickets/  checkin/
├── notifications/  administration/
│                           (scaffolds: filled in during their phase)
├── templates/
│   ├── base.html
│   ├── core/home.html
│   └── includes/           brand, navbar, messages, empty_state, footer
├── static/
│   ├── css/eventease.css
│   ├── js/main.js
│   ├── images/             logo-mark.svg, hero-ticket.svg
│   └── vendor/             Bootstrap and Bootstrap Icons
├── media/                  events/, profiles/, tickets/
└── docs/PHASE1.md
```

`forms.py` is added to an app when it gets its first form (starting in Phase 2).

## 5 to 12. Where each part lives

| Item | File |
|---|---|
| Settings | `config/settings.py` |
| SQLite configuration | `DATABASES` in `config/settings.py` |
| Custom user model | `accounts/models.py`, `accounts/migrations/0001_initial.py` |
| URL routing | `config/urls.py` and each app's `urls.py` |
| Base template | `templates/base.html` and `templates/includes/` |
| Homepage | `core/views.py`, `templates/core/home.html` |
| Design system | `static/css/eventease.css` |
| Static and media settings | end of `config/settings.py`; media URLs in `config/urls.py` |

## 13. Migration commands

```bash
python manage.py migrate
python manage.py makemigrations --check   # should report "No changes detected"
```

## 14. Testing

```bash
python manage.py test
python manage.py check
```

Manual check: run the server, open the homepage, press F12, turn on the device toolbar and view it at
360, 390, 768, 1024 and 1440 px. There should be no sideways scrolling. Below 992 px the menu
collapses into a button.

## 15. Expected output

- `migrate` applies the admin, auth, accounts, contenttypes and sessions migrations.
- `test` ends with `OK`.
- `check` reports `System check identified no issues`.
- `http://127.0.0.1:8000/` shows the navy hero, empty states for events and categories, the
  "Why choose EventEase" cards, the organizer panel and the footer.
- The search box and organizer sign-up button are disabled on purpose until their phases.
