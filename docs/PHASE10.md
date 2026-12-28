# Phase 10: testing, security, sample data and deployment

## What changed

| Area | Files |
|---|---|
| Login limit | `accounts/backends.py`, `core/throttle.py`, `core/models.py` (migration `core/0002`) |
| Security headers, error page, logging | `core/middleware.py`, `templates/500.html`, `config/settings.py` |
| Upload and date checks | `accounts/validators.py`, `events/models.py` |
| Sample data | `core/management/commands/seed_data.py` |
| Tests | `core/test_security.py`, `core/test_site.py`, `core/test_seed.py`, `core/test_runner.py` |
| Deployment | `requirements-prod.txt`, `docs/DEPLOYMENT.md`, `docs/SECURITY.md` |

## Sample data

```bash
python manage.py seed_data
```

| Sample | Count |
|---|---|
| Administrator | `demo_admin` |
| Organizers | `demo_organizer1` to `demo_organizer5` (the fifth is waiting for approval) |
| Visitors | `demo_visitor01` to `demo_visitor15` |
| Categories, venues | 10 and 10 |
| Events | 20: upcoming, featured, past, pending, draft, rejected and cancelled |

Bookings, tickets, check-ins and notifications come with them. All names, places and addresses are
made up (the cities are real).

**Password:** one is generated and printed once. To choose it, add `--password "..."`. To replace a
forgotten one, add `--reset-password`. No password is stored in the project.

Running the command again adds nothing that is already there. It refuses to run unless
`DJANGO_DEBUG=True`. Dates are relative to the day you first run it, so the sample events move into
the past over time.

"Evening Ragas Live" starts a few hours after you run it, so you can try check-in at once.

## Tests

```bash
python manage.py test
```

Besides the tests for each feature, Phase 10 adds:

- every page and form reached by following links as each kind of user;
- hostile and oversized input to every route and to one form field at a time;
- every private page refused to signed-out visitors, and other people's records hidden.

The tests use a quick password hasher so they finish sooner. The real site is not affected.
