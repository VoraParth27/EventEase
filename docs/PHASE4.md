# Phase 4: discovery and event details

## What changed

| Area | Files |
|---|---|
| Explore and detail views | `events/public_views.py`, `events/urls.py` |
| Filtering and sorting | `events/search.py`, `EventSearchForm` in `events/forms.py` |
| Templates | `templates/events/explore.html`, `detail.html`, event card, category grid, navigation |
| About and Contact | `core/views.py`, `core/models.py`, `core/forms.py`, `core/admin.py`, `templates/core/` |
| Web addresses for non-English titles | `core/slugs.py` |
| Migration | `core/0001_initial.py` |
| Tests | `events/test_discovery.py`, `core/tests.py` |

## Behaviour

- `/events/` lists published, approved events that have not ended.
- **On date** includes events running at any time that day, in the site's time zone.
- The city filter does not include online events.
- **Newest listed** sorts by when the event was created.
- An event's page is `/events/details/<name>/`. It stays readable after the event ends; drafts,
  pending, rejected and cancelled events return "not found".
- The **Register** button is disabled until booking is built in Phase 5.
- Events created before this phase keep their old web address.
