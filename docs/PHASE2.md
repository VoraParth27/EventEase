# Phase 2: accounts and dashboards

## What changed

| Area | Files |
|---|---|
| Sign-up, login, profile and password views | `accounts/views.py`, `accounts/urls.py`, `accounts/forms.py` |
| Role checks and role-based redirect | `accounts/permissions.py` |
| Image uploads (random names, old file removed) | `accounts/uploads.py`, `accounts/validators.py` |
| Organizer profile model and pages | `organizers/` |
| Administrator overview | `administration/views.py` |
| Shared form styling and image input | `core/forms.py`, `core/templates/widgets/` |
| Templates | `templates/accounts/`, `templates/organizers/`, `templates/administration/`, `dashboard_base.html`, `auth_base.html`, `403.html` |
| Migrations | `accounts/0002`, `organizers/0001` |
| Tests | `accounts/test_auth.py` |

## Access rules

| Page | Visitor | Organizer | Administrator | Signed out |
|---|---|---|---|---|
| `/accounts/my/` | Yes | 403 | 403 | Login page |
| `/organizers/dashboard/`, `/organizers/organization/` | 403 | Yes | 403 | Login page |
| `/manage/` | 403 | 403 | Yes | Login page |
| Profile and change password | Yes | Yes | Yes | Login page |

The role is set by the server from the sign-up page used. A `role` value sent with the form is ignored.

## Manual check

1. Sign up as a visitor, add a profile image, log out and log in again.
2. Sign up as an organizer. The dashboard shows "waiting for administrator approval".
3. Log in as a superuser, approve the organizer from `/manage/`, and reload the organizer dashboard.
4. Use "Forgot your password?" and open the link printed in the server terminal.
