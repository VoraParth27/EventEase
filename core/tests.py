from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import Client, TestCase
from django.urls import reverse

from .models import ContactMessage


class HomePageTests(TestCase):
    def test_home_renders_with_shared_layout(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertTemplateUsed(response, "core/home.html")
        for section_id in ("featured", "upcoming", "categories", "why", "organize"):
            self.assertContains(response, f'id="{section_id}"')

    def test_home_shows_empty_states_instead_of_sample_data(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "No featured events yet")
        self.assertContains(response, "No upcoming events yet")
        self.assertContains(response, "No categories yet")

    def test_home_rejects_post(self):
        self.assertEqual(self.client.post(reverse("core:home")).status_code, 405)

    def test_static_assets_exist(self):
        for asset in (
            "css/eventease.css",
            "js/main.js",
            "images/logo-mark.svg",
            "images/hero-ticket.svg",
            "vendor/bootstrap/bootstrap.min.css",
            "vendor/bootstrap/bootstrap.bundle.min.js",
            "vendor/bootstrap-icons/bootstrap-icons.min.css",
        ):
            with self.subTest(asset=asset):
                self.assertIsNotNone(finders.find(asset))

    def test_unknown_page_is_404(self):
        self.assertEqual(self.client.get("/no-such-page/").status_code, 404)


class AboutAndContactTests(TestCase):
    data = {
        "name": "Asha", "email": "asha@example.com",
        "subject": "Question", "message": "How do I list an event?",
    }

    def test_pages_load(self):
        for name in ("core:about", "core:contact"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_message_is_saved_once_and_confirmed(self):
        response = self.client.post(reverse("core:contact"), self.data, follow=True)
        self.assertRedirects(response, reverse("core:contact"))
        self.assertContains(response, "Your message has been received")
        self.assertEqual(ContactMessage.objects.get().subject, "Question")

    def test_invalid_and_automated_submissions_are_not_saved(self):
        cases = [
            {**self.data, "email": "nope"},
            {**self.data, "message": ""},
            {**self.data, "message": "x" * 3001},
            {**self.data, "website": "http://spam.example.com"},
        ]
        for data in cases:
            response = self.client.post(reverse("core:contact"), data)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(ContactMessage.objects.exists())

    def test_csrf_is_required(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse("core:contact"), self.data).status_code, 403)

    def test_signed_in_users_get_their_details_filled_in(self):
        user = get_user_model().objects.create_user(
            "asha", "asha@example.com", "A-long-test-passphrase-42",
            first_name="Asha", last_name="Patel",
        )
        self.client.force_login(user)
        form = self.client.get(reverse("core:contact")).context["form"]
        self.assertEqual(form.initial, {"name": "Asha Patel", "email": "asha@example.com"})

    def test_only_administrators_can_read_messages(self):
        ContactMessage.objects.create(**self.data)
        url = reverse("admin:core_contactmessage_changelist")
        self.assertEqual(self.client.get(url).status_code, 302)
        boss = get_user_model().objects.create_superuser(
            "boss", "boss@example.com", "A-long-test-passphrase-42"
        )
        self.client.force_login(boss)
        self.assertContains(self.client.get(url), "Question")
