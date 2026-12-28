"""Phase 10: walk the whole site as each kind of user, then send it nonsense."""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from django.core.management import call_command
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import Resolver404, resolve, reverse

from accounts.models import User
from categories.models import Category
from events.models import Event
from organizers.models import OrganizerProfile
from venues.models import Venue

from .test_security import all_routes, sample_url

PASSWORD = "A-long-test-passphrase-42"
SKIP = re.compile(r"^/(static|media|admin)/")


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.forms = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag == "form":
            self.forms.append((attrs.get("method", "get").lower(), attrs.get("action", "")))


def parse(response) -> _Links:
    parser = _Links()
    parser.feed(response.content.decode())
    return parser


class Seeded(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_data", password=PASSWORD, verbosity=0, stdout=_Null())
        cls.accounts = [None] + [
            User.objects.get(username=name)
            for name in ("demo_visitor01", "demo_organizer1", "demo_organizer5", "demo_admin")
        ]

    def sign_in(self, user):
        self.client.logout()
        if user:
            self.client.force_login(user)


class _Null:
    def write(self, text):
        pass


class CrawlTests(Seeded):
    def test_no_link_or_form_leads_nowhere(self):
        for user in self.accounts:
            self.sign_in(user)
            queue, seen, shapes = ["/"], set(), {}
            while queue:
                url = queue.pop()
                if url in seen:
                    continue
                seen.add(url)
                path = urlsplit(url).path
                # A few of each kind of page is enough; hundreds of tickets look alike.
                shape = re.sub(r"EE-\w+|TKT-\w+|\d+", "N", path)
                shapes[shape] = shapes.get(shape, 0) + 1
                if shapes[shape] > 12:
                    continue
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200, f"{user}: {url}")
                if not response["Content-Type"].startswith("text/html"):
                    continue
                page = parse(response)
                for link in page.links:
                    parts = urlsplit(urljoin(url, link))
                    if parts.scheme or parts.netloc or SKIP.match(parts.path):
                        continue
                    queue.append(parts.path + (f"?{parts.query}" if parts.query else ""))
                for _method, action in page.forms:
                    target = urlsplit(urljoin(url, action)).path
                    try:
                        resolve(target)
                    except Resolver404:
                        self.fail(f"{user}: form on {url} posts to {target}")
            self.assertGreater(len(seen), 5, user)


class NonsenseTests(Seeded):
    """Wrong or hostile input must give an ordinary page, never a server error."""

    VALUES = ["", "x", "-1", "0", "9" * 30, "' OR 1=1 --", "<script>", "\x00", "%", "2026-13-45",
              "0001-01-01", "9999-12-31", "NaN", "Infinity", "é" * 3000]
    KEYS = ["q", "page", "category", "city", "type", "date", "sort", "event", "status", "state",
            "review", "role", "show", "kind", "start", "end", "download", "quantity", "next",
            "source"]

    def routes(self, pk):
        for name, pattern in all_routes():
            if name != "accounts:logout":
                yield name, sample_url(name, pattern, pk=pk)

    def check(self, response, context):
        self.assertLess(response.status_code, 500, context)

    def test_query_strings(self):
        event = Event.objects.public().first()
        for user in self.accounts:
            self.sign_in(user)
            for name, url in self.routes(event.pk):
                for value in self.VALUES:
                    data = dict.fromkeys(self.KEYS, value)
                    self.check(self.client.get(url, data), f"{user} {name} {value[:20]!r}")

    def test_form_posts(self):
        event = Event.objects.public().first()
        fields = self.KEYS + [
            "title", "description", "venue", "event_type", "start_date", "end_date", "capacity",
            "ticket_price", "registration_start", "registration_end", "name", "email", "username",
            "password", "password1", "password2", "first_name", "last_name", "phone", "message",
            "subject", "audience", "person", "step", "expected_total", "unpaid_confirmed",
            "max_tickets_per_booking", "reminder_hours", "checkin_opens_hours",
        ]
        for value in ["", "x", "-1", "9" * 30, "9999-12-31T23:59", "\x00", "NaN"]:
            for user in self.accounts:
                for name, url in self.routes(event.pk):
                    self.sign_in(user)
                    data = dict.fromkeys(fields, value)
                    self.check(self.client.post(url, data), f"{user} {name} {value[:20]!r}")

    def test_very_large_record_numbers(self):
        for user in self.accounts:
            self.sign_in(user)
            for name, url in self.routes(10**30):
                self.check(self.client.get(url), f"{user} {name}")
                self.sign_in(user)
                self.check(self.client.post(url), f"{user} {name}")


class OneBadFieldTests(Seeded):
    """Each form filled in properly, except for one field at a time."""

    BAD = ["", "x", "-1", "0", "9" * 30, "1e999999", "NaN", "\x00", "0001-01-01T00:00",
           "9999-12-31T23:59", "0001-01-01", "9999-12-31", "é" * 6000]

    def forms(self):
        visitor, organizer, _waiting, admin = self.accounts[1:]
        profile = OrganizerProfile.objects.get(user=organizer)
        event = Event.objects.filter(organizer=profile).upcoming().exclude(
            status="cancelled"
        ).first()
        venue, category = Venue.objects.first(), Category.objects.first()
        person = {"first_name": "A", "last_name": "B", "email": "new@example.com", "phone": ""}
        sign_up = {**person, "username": "newperson", "password1": PASSWORD, "password2": PASSWORD}
        organization = {"organization_name": "New Org", "contact_email": "o@example.com",
                        "contact_phone": "+919999999999"}
        event_data = {
            "title": "Edge", "category": category.pk, "event_type": "in_person", "venue": venue.pk,
            "description": "d", "start_date": "2027-06-01T10:00", "end_date": "2027-06-01T12:00",
            "registration_start": "2027-05-01T10:00", "registration_end": "2027-05-31T10:00",
            "capacity": "200", "ticket_price": "1",
        }
        venue_data = {"name": "V", "address": "a", "city": "c", "state": "s", "country": "India",
                      "postal_code": "1", "capacity": "900"}
        settings_data = {"support_email": "", "support_phone": "", "max_tickets_per_booking": "5",
                         "checkin_opens_hours": "24", "reminder_hours": "48"}
        announce = {"audience": "one", "person": "demo_admin", "title": "t", "message": "m",
                    "step": "preview", "event": ""}
        return [
            (None, reverse("accounts:register"), sign_up),
            (None, reverse("accounts:register_organizer"), {
                **sign_up, **organization, "username": "neworg", "email": "neworg@example.com",
            }),
            (None, reverse("accounts:login"), {"username": "u", "password": "p"}),
            (None, reverse("accounts:password_reset"), {"email": "a@example.com"}),
            (None, reverse("core:contact"), {"name": "n", "email": "a@example.com",
                                             "subject": "s", "message": "m"}),
            (visitor, reverse("accounts:profile"), person),
            (organizer, reverse("organizers:organization"), {**organization, "website": ""}),
            (organizer, reverse("events:create"), event_data),
            (organizer, reverse("events:edit", args=[event.pk]), event_data),
            (admin, reverse("administration:venue_add"), venue_data),
            (admin, reverse("administration:venue_edit", args=[venue.pk]), venue_data),
            (admin, reverse("administration:category_add"), {"name": "N", "description": "d"}),
            (admin, reverse("administration:settings"), settings_data),
            (admin, reverse("administration:announce"), announce),
        ]

    def post_and_undo(self, user, url, data):
        """So that one successful post cannot change what the next one meets."""
        with transaction.atomic():
            self.sign_in(user)
            response = self.client.post(url, data)
            transaction.set_rollback(True)
        return response

    def test_the_starting_data_is_accepted(self):
        """Otherwise the test below would not be exercising what it claims to."""
        for user, url, data in self.forms():
            if url == reverse("accounts:login"):
                continue
            response = self.post_and_undo(user, url, data)
            if response.status_code != 302:
                form = response.context["form"]
                self.assertFalse(form.errors, f"{url}: {form.errors.as_text()}")

    def test_one_bad_field_at_a_time(self):
        for user, url, data in self.forms():
            for name in data:
                for value in self.BAD:
                    response = self.post_and_undo(user, url, {**data, name: value})
                    self.assertLess(response.status_code, 500, f"{url} {name}={value[:20]!r}")
