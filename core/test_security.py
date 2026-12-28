"""Phase 10: who can reach what, rate limits, headers, uploads and error pages."""
import io
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.utils import timezone
from PIL import Image

from accounts.backends import PER_ACCOUNT, PER_ADDRESS
from accounts.models import User
from events.factories import PASSWORD, make_organizer, make_public_event
from events.models import Event
from registrations.services import book

from .models import Attempt, ContactMessage

# The only pages a signed-out person may open.
PUBLIC = {
    "core:home", "core:about", "core:contact", "events:explore", "events:detail",
    "categories:list", "categories:detail", "venues:list", "venues:detail",
    "organizers:list", "organizers:public", "accounts:register", "accounts:register_organizer",
    "accounts:login", "accounts:logout", "accounts:password_reset",
    "accounts:password_reset_done", "accounts:password_reset_confirm",
    "accounts:password_reset_complete",
}


def all_routes(patterns=None, namespace=""):
    """(name, pattern) for every route in the project, except Django admin's."""
    for item in patterns if patterns is not None else get_resolver().url_patterns:
        if isinstance(item, URLResolver):
            if item.namespace != "admin":
                yield from all_routes(item.url_patterns, item.namespace or namespace)
        elif isinstance(item, URLPattern) and item.name:
            yield f"{namespace}:{item.name}", item.pattern


def sample_url(name, pattern, pk=1, text="x") -> str:
    values = {"pk": pk, "decision": "approve", "name": "approve", "number": text, "slug": text,
              "uidb64": text, "token": text}
    return reverse(name, kwargs={key: values[key] for key in pattern.converters})


class SignedOutTests(TestCase):
    def test_every_other_page_needs_a_login(self):
        routes = list(all_routes())
        self.assertGreater(len(routes), 70)
        login = reverse("accounts:login")
        for name, pattern in routes:
            if name in PUBLIC:
                continue
            url = sample_url(name, pattern)
            for method in (self.client.get, self.client.post):
                response = method(url)
                self.assertEqual(response.status_code, 302, f"{name} {url}")
                self.assertTrue(response["Location"].startswith(login), f"{name} {url}")

    def test_the_public_list_is_current(self):
        self.assertLessEqual(PUBLIC, {name for name, _ in all_routes()})


class OtherPeoplesRecordsTests(TestCase):
    """Knowing an address is not enough: another person's record is "not found"."""

    def setUp(self):
        self.owner = make_organizer("owner")
        self.event = make_public_event(self.owner)
        self.visitor = User.objects.create_user("vi", "vi@example.com", PASSWORD)
        self.booking = book(self.visitor, self.event.pk, 1, self.event.ticket_price)
        self.ticket = self.booking.tickets.get()
        self.note = self.visitor.notifications.first()

    def assert_hidden(self, user, routes):
        self.client.force_login(user)
        for name, args in routes:
            url = reverse(name, args=args)
            for method in (self.client.get, self.client.post):
                status = method(url).status_code
                # 405: the address only takes the other method, and shows nothing either way.
                self.assertIn(status, (404, 405), f"{name} {status}")

    def test_another_organizer(self):
        rival = make_organizer("rival")
        pk, number = self.event.pk, self.ticket.ticket_number
        self.assert_hidden(rival.user, [
            ("events:manage", [pk]), ("events:edit", [pk]), ("events:submit", [pk]),
            ("events:publish", [pk]), ("events:cancel", [pk]), ("events:delete", [pk]),
            ("checkin:door", [pk]), ("checkin:lookup", [pk]), ("checkin:ticket", [pk, number]),
        ])
        self.assertTrue(Event.objects.filter(pk=pk, status="published").exists())

    def test_another_visitor(self):
        other = User.objects.create_user("other", "other@example.com", PASSWORD)
        number = self.booking.registration_number
        self.assert_hidden(other, [
            ("registrations:detail", [number]), ("registrations:cancel", [number]),
            ("tickets:detail", [self.ticket.ticket_number]),
            ("tickets:pdf", [self.ticket.ticket_number]), ("tickets:booking_pdf", [number]),
            ("notifications:open", [self.note.pk]), ("notifications:read", [self.note.pk]),
        ])
        self.booking.refresh_from_db()
        self.assertIsNone(self.booking.cancelled_at)


class LoginLimitTests(TestCase):
    def setUp(self):
        User.objects.create_user("asha", "asha@example.com", PASSWORD)
        User.objects.create_user("ben", "ben@example.com", PASSWORD)
        self.url = reverse("accounts:login")

    def attempt(self, username="asha", password="wrong", address="10.0.0.1", **extra):
        client = self.client_class()
        response = client.post(
            self.url, {"username": username, "password": password},
            REMOTE_ADDR=address, **extra,
        )
        return response, "_auth_user_id" in client.session

    def fail(self, times, **kwargs):
        for _ in range(times):
            self.attempt(**kwargs)

    def test_locks_after_repeated_failures_even_with_the_right_password(self):
        self.fail(PER_ACCOUNT)
        response, signed_in = self.attempt(password=PASSWORD)
        self.assertFalse(signed_in)
        self.assertContains(response, "Too many attempts")

    def test_one_short_of_the_limit_still_works_and_resets_the_count(self):
        self.fail(PER_ACCOUNT - 1)
        self.assertTrue(self.attempt(password=PASSWORD)[1])
        self.fail(PER_ACCOUNT - 1)
        self.assertTrue(self.attempt(password=PASSWORD)[1])

    def test_capital_letters_do_not_reset_the_count(self):
        for name in ("asha", "Asha", "ASHA", "aSha", "asHa"):
            self.attempt(username=name)
        self.assertFalse(self.attempt(password=PASSWORD)[1])

    def test_other_addresses_and_accounts_are_not_locked(self):
        self.fail(PER_ACCOUNT)
        self.assertTrue(self.attempt(password=PASSWORD, address="10.0.0.2")[1])
        self.assertTrue(self.attempt(username="ben", password=PASSWORD)[1])

    def test_one_address_trying_many_accounts_is_stopped(self):
        for number in range(PER_ADDRESS):
            self.attempt(username=f"guess{number}")
        self.assertFalse(self.attempt(username="ben", password=PASSWORD)[1])

    def test_lock_ends_after_the_waiting_time(self):
        self.fail(PER_ACCOUNT + 3)
        Attempt.objects.update(created_at=timezone.now() - timedelta(minutes=16))
        self.assertTrue(self.attempt(password=PASSWORD)[1])

    def test_django_admin_login_is_limited_too(self):
        User.objects.create_superuser("root", "root@example.com", PASSWORD)
        url = reverse("admin:login")
        for _ in range(PER_ACCOUNT):
            self.client.post(url, {"username": "root", "password": "wrong"})
        response = self.client.post(url, {"username": "root", "password": PASSWORD})
        self.assertContains(response, "Too many attempts")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_usernames_and_addresses_are_not_stored_as_text(self):
        self.attempt()
        for key in Attempt.objects.values_list("key", flat=True):
            self.assertNotIn("asha", key)
            self.assertNotIn("10.0.0.1", key)

    def test_forwarded_address_is_ignored_without_a_proxy(self):
        for number in range(PER_ACCOUNT):
            self.attempt(HTTP_X_REAL_IP=f"1.1.1.{number}")
        self.assertFalse(self.attempt(password=PASSWORD, HTTP_X_REAL_IP="9.9.9.9")[1])

    @override_settings(BEHIND_PROXY=True)
    def test_forwarded_address_is_used_behind_a_proxy(self):
        self.fail(PER_ACCOUNT, HTTP_X_REAL_IP="1.1.1.1")
        self.assertTrue(self.attempt(password=PASSWORD, HTTP_X_REAL_IP="2.2.2.2")[1])


class FormLimitTests(TestCase):
    def test_contact_form(self):
        data = {"name": "A", "email": "a@example.com", "subject": "Hi", "message": "Hello there"}
        for _ in range(7):
            response = self.client.post(reverse("core:contact"), data)
        self.assertEqual(ContactMessage.objects.count(), 5)
        self.assertContains(response, "try again in an hour")

    def test_password_reset(self):
        User.objects.create_user("asha", "asha@example.com", PASSWORD)
        url = reverse("accounts:password_reset")
        for _ in range(7):
            response = self.client.post(url, {"email": "asha@example.com"})
        from django.core import mail
        self.assertEqual(len(mail.outbox), 5)
        self.assertContains(response, "Too many reset requests")


class HeaderTests(TestCase):
    def test_every_response_has_the_protective_headers(self):
        for url in (reverse("core:home"), reverse("accounts:login"), "/admin/login/", "/nowhere/"):
            response = self.client.get(url)
            policy = response["Content-Security-Policy"]
            self.assertIn("script-src 'self'", policy, url)
            self.assertIn("frame-ancestors 'none'", policy, url)
            self.assertEqual(response["X-Frame-Options"], "DENY", url)
            self.assertEqual(response["X-Content-Type-Options"], "nosniff", url)
            self.assertIn("camera=(self)", response["Permissions-Policy"], url)

    def test_server_error_page_needs_nothing_from_the_database(self):
        with self.assertNumQueries(0):
            self.assertIn("Something went wrong", render_to_string("500.html"))


class UploadTests(TestCase):
    def upload(self, image_format, name):
        buffer = io.BytesIO()
        Image.new("RGB", (20, 20), "navy").save(buffer, image_format)
        user = User.objects.create_user("asha", "asha@example.com", PASSWORD)
        self.client.force_login(user)
        response = self.client.post(reverse("accounts:profile"), {
            "first_name": "A", "last_name": "B", "email": "asha@example.com",
            "profile_image": SimpleUploadedFile(name, buffer.getvalue()),
        })
        user.refresh_from_db()
        return response, user

    def test_a_renamed_file_of_another_kind_is_refused(self):
        response, user = self.upload("TIFF", "photo.jpg")
        self.assertContains(response, "Upload a JPG, PNG or WEBP picture.")
        self.assertFalse(user.profile_image)

    @override_settings(MEDIA_ROOT="/nonexistent-but-unused")
    def test_a_gif_is_refused(self):
        response, user = self.upload("GIF", "photo.png")
        self.assertContains(response, "Upload a JPG, PNG or WEBP picture.")
