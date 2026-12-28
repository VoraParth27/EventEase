# Phase 3: categories, venues and event management

## What changed

| Area | Files |
|---|---|
| Models and migrations | `categories/`, `venues/`, `events/models.py`, each app's `migrations/0001_initial.py` |
| Status rules | `events/services.py` |
| Organizer event pages | `events/views.py`, `events/forms.py`, `events/urls.py`, `templates/events/` |
| Public queries | `events/queries.py` |
| Category, venue and organizer pages | `categories/views.py`, `venues/views.py`, `organizers/views.py` |
| Homepage and dashboards | `core/views.py`, `administration/views.py`, templates |
| Tests | `events/tests.py`, `events/factories.py`, `categories/tests.py`, `venues/tests.py` |

## Event life cycle

```text
Draft --submit--> Pending review --approve--> Approved --publish--> Published
                        |                                             |
                        +--reject--> Rejected (edit and resubmit)     +--cancel--> Cancelled
```

The public sees an event only when it is **published** and **approved**, its organizer is approved and
active, and it has not ended.

## Rules

- Changing the title, description or banner of an approved event sends it back to review. It is hidden
  until approved again. Changing dates, venue, capacity or price does **not**.
- An organizer who is not yet approved can save drafts but cannot submit or publish.
- A published event must be cancelled before it can be deleted. Cancelling cannot be undone.
- Capacity of an in-person event cannot exceed the venue's capacity.
- Online events have no venue.
- A category or venue used by an event cannot be deleted. Switch a category to inactive instead.
- Each organizer sees and changes only their own events; other ids return "not found".

## Settings

`DJANGO_CURRENCY_SYMBOL` sets the symbol before ticket prices (default `₹`).
