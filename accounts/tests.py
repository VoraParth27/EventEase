from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .models import Role
from .validators import validate_image_size

User = get_user_model()
PASSWORD = "A-long-test-passphrase-42"


class UserModelTests(TestCase):
    def make_user(self, username="asha", email="asha@example.com", **extra):
        return User.objects.create_user(username, email, PASSWORD, **extra)

    def test_new_user_is_a_visitor_without_admin_access(self):
        user = self.make_user()
        self.assertEqual(user.role, Role.VISITOR)
        self.assertTrue(user.is_visitor)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_password_is_hashed(self):
        user = self.make_user()
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))

    def test_superuser_is_an_administrator(self):
        user = User.objects.create_superuser("root", "root@example.com", PASSWORD)
        self.assertTrue(user.is_platform_admin)

    def test_email_is_unique_ignoring_case(self):
        self.make_user()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_user("other", "ASHA@example.com")

    def test_database_rejects_unknown_role(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_user(role="root")

    def test_email_is_required_and_phone_is_validated(self):
        user = User(username="blank", phone="12-ab")
        user.set_password(PASSWORD)
        with self.assertRaises(ValidationError) as caught:
            user.full_clean()
        self.assertIn("email", caught.exception.message_dict)
        self.assertIn("phone", caught.exception.message_dict)

    def test_oversized_image_is_rejected(self):
        big = SimpleUploadedFile("big.png", b"0" * (2 * 1024 * 1024 + 1))
        with self.assertRaises(ValidationError):
            validate_image_size(big)


class UserAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("root", "root@example.com", PASSWORD)

    def test_admin_pages_load(self):
        self.client.force_login(self.admin)
        for url in (
            reverse("admin:accounts_user_changelist"),
            reverse("admin:accounts_user_add"),
            reverse("admin:accounts_user_change", args=[self.admin.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_can_add_a_user(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("admin:accounts_user_add"),
            {
                "username": "neworg",
                "email": "neworg@example.com",
                "role": Role.ORGANIZER,
                "usable_password": "true",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.get(username="neworg").is_organizer)

    def test_ordinary_user_cannot_open_admin(self):
        self.client.force_login(User.objects.create_user("vi", "vi@example.com", PASSWORD))
        response = self.client.get(reverse("admin:accounts_user_changelist"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response.url)
