"""Phase 2: registration, login, permissions, profile and password flows."""
import io
import re
import shutil
import tempfile
from pathlib import Path

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from organizers.models import ApprovalStatus, OrganizerProfile

from .models import Role, User

PASSWORD = "A-long-test-passphrase-42"
NEW_PASSWORD = "Another-strong-phrase-77"
HOME_FOR = {
    Role.VISITOR: "accounts:visitor_dashboard",
    Role.ORGANIZER: "organizers:dashboard",
    Role.ADMIN: "administration:dashboard",
}


def make_user(username="asha", role=Role.VISITOR, **extra):
    return User.objects.create_user(
        username, f"{username}@example.com", PASSWORD, role=role, **extra
    )


def signup_data(**changes):
    data = {
        "first_name": "Asha",
        "last_name": "Patel",
        "username": "asha",
        "email": "asha@example.com",
        "phone": "",
        "password1": PASSWORD,
        "password2": PASSWORD,
    }
    data.update(changes)
    return data


ORG_FIELDS = {
    "organization_name": "Sample Events",
    "contact_email": "hello@example.com",
    "contact_phone": "+910000000000",
}


class RegistrationTests(TestCase):
    def test_pages_load(self):
        for name in ("register", "register_organizer", "login", "password_reset"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(f"accounts:{name}")).status_code, 200)

    def test_visitor_registration_logs_in_and_opens_visitor_dashboard(self):
        response = self.client.post(reverse("accounts:register"), signup_data())
        self.assertRedirects(response, reverse("accounts:visitor_dashboard"))
        user = User.objects.get()
        self.assertEqual(user.role, Role.VISITOR)
        self.assertNotEqual(user.password, PASSWORD)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_extra_post_fields_cannot_grant_admin_rights(self):
        data = signup_data(role=Role.ADMIN, is_staff="on", is_superuser="on")
        self.client.post(reverse("accounts:register"), data)
        user = User.objects.get()
        self.assertEqual(user.role, Role.VISITOR)
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_organizer_registration_creates_pending_profile(self):
        data = signup_data(**ORG_FIELDS, approval_status=ApprovalStatus.APPROVED)
        response = self.client.post(reverse("accounts:register_organizer"), data)
        self.assertRedirects(response, reverse("organizers:dashboard"))
        profile = OrganizerProfile.objects.get()
        self.assertEqual(profile.user.role, Role.ORGANIZER)
        self.assertEqual(profile.approval_status, ApprovalStatus.PENDING)

    def test_invalid_organizer_form_creates_nothing(self):
        data = signup_data(**{**ORG_FIELDS, "contact_phone": "abc"})
        response = self.client.post(reverse("accounts:register_organizer"), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("contact_phone", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(OrganizerProfile.objects.count(), 0)

    def test_invalid_input_shows_errors(self):
        make_user("taken")
        cases = {
            "email": signup_data(email="TAKEN@example.com"),
            "username": signup_data(username="Taken"),
            "password2": signup_data(password2="different-phrase-123"),
            "first_name": signup_data(first_name=""),
            "phone": signup_data(phone="12 34"),
        }
        cases["weak"] = signup_data(password1="12345678", password2="12345678")
        for field, data in cases.items():
            with self.subTest(case=field):
                response = self.client.post(reverse("accounts:register"), data)
                self.assertEqual(response.status_code, 200)
                expected = "password2" if field == "weak" else field
                self.assertIn(expected, response.context["form"].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_signed_in_user_is_sent_to_dashboard(self):
        self.client.force_login(make_user())
        for name in ("register", "register_organizer", "login"):
            response = self.client.get(reverse(f"accounts:{name}"))
            self.assertRedirects(response, reverse("accounts:visitor_dashboard"))


class LoginLogoutTests(TestCase):
    def login(self, username, query=""):
        return self.client.post(
            reverse("accounts:login") + query, {"username": username, "password": PASSWORD}
        )

    def test_each_role_lands_on_its_own_dashboard(self):
        for role, route in HOME_FOR.items():
            with self.subTest(role=role):
                make_user(f"u_{role}", role=role)
                self.assertRedirects(self.login(f"u_{role}"), reverse(route))
                self.client.logout()

    def test_safe_next_is_followed_and_external_next_is_ignored(self):
        make_user()
        profile = reverse("accounts:profile")
        self.assertRedirects(self.login("asha", f"?next={profile}"), profile)
        self.client.logout()
        response = self.login("asha", "?next=https://evil.example.com/")
        self.assertRedirects(response, reverse("accounts:visitor_dashboard"))

    def test_wrong_password_and_inactive_account_are_refused(self):
        make_user()
        make_user("gone", is_active=False)
        response = self.client.post(
            reverse("accounts:login"), {"username": "asha", "password": "nope"}
        )
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertTrue(self.login("gone").context["form"].non_field_errors())
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.client.post(reverse("accounts:logout")), reverse("core:home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_forms_are_protected_against_csrf(self):
        client = Client(enforce_csrf_checks=True)
        for name in ("register", "register_organizer", "login", "password_reset"):
            with self.subTest(page=name):
                self.assertEqual(client.post(reverse(f"accounts:{name}"), {}).status_code, 403)


class PermissionTests(TestCase):
    def test_anonymous_users_are_sent_to_login(self):
        private = list(HOME_FOR.values()) + [
            "accounts:dashboard",
            "accounts:profile",
            "accounts:password_change",
            "organizers:organization",
        ]
        for route in private:
            with self.subTest(route=route):
                url = reverse(route)
                self.assertRedirects(
                    self.client.get(url), f"{reverse('accounts:login')}?next={url}"
                )

    def test_role_matrix(self):
        allowed = {
            "accounts:visitor_dashboard": Role.VISITOR,
            "organizers:dashboard": Role.ORGANIZER,
            "organizers:organization": Role.ORGANIZER,
            "administration:dashboard": Role.ADMIN,
        }
        for role in Role.values:
            self.client.force_login(make_user(f"u_{role}", role=role))
            for route, owner in allowed.items():
                with self.subTest(role=role, route=route):
                    status = self.client.get(reverse(route)).status_code
                    self.assertEqual(status, 200 if role == owner else 403)

    def test_admin_dashboard_shows_real_counts(self):
        make_user("v1")
        make_user("v2")
        organizer = make_user("org", role=Role.ORGANIZER)
        OrganizerProfile.objects.create(user=organizer, **ORG_FIELDS)
        self.client.force_login(make_user("boss", role=Role.ADMIN))
        response = self.client.get(reverse("administration:dashboard"))
        self.assertEqual(
            response.context["stats"], {"total_users": 4, "visitors": 2, "organizers": 1}
        )
        self.assertEqual(response.context["pending_count"], 1)
        self.assertContains(response, "Sample Events")


def png(name="face.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), "navy").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class ProfileTests(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media)
        settings_override = override_settings(MEDIA_ROOT=media)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.media = Path(media)
        self.user = make_user(first_name="Asha", last_name="Patel")
        self.client.force_login(self.user)

    def post(self, **changes):
        data = {"first_name": "Asha", "last_name": "Patel", "email": "asha@example.com", "phone": ""}
        data.update(changes)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("accounts:profile"), data)

    def test_update_details_but_not_role_or_username(self):
        response = self.post(first_name="Asmi", role=Role.ADMIN, username="hacker")
        self.assertRedirects(response, reverse("accounts:profile"))
        self.user.refresh_from_db()
        self.assertEqual(
            (self.user.first_name, self.user.username, self.user.role),
            ("Asmi", "asha", Role.VISITOR),
        )

    def test_cannot_take_another_users_email(self):
        make_user("ravi")
        response = self.post(email="RAVI@example.com")
        self.assertIn("email", response.context["form"].errors)

    def test_upload_gets_random_name_and_replacing_deletes_the_old_file(self):
        self.post(profile_image=png("my private photo.png"))
        self.user.refresh_from_db()
        first = self.media / self.user.profile_image.name
        self.assertRegex(self.user.profile_image.name, r"^profiles/[0-9a-f]{32}\.png$")
        self.assertTrue(first.exists())
        self.post(profile_image=png())
        self.user.refresh_from_db()
        self.assertFalse(first.exists())
        second = self.media / self.user.profile_image.name
        self.post(**{"profile_image-clear": "on"})
        self.user.refresh_from_db()
        self.assertFalse(self.user.profile_image)
        self.assertFalse(second.exists())

    def test_bad_uploads_are_rejected(self):
        bad = {
            "not an image": SimpleUploadedFile("x.png", b"<?php echo 1; ?>"),
            "wrong extension": png("x.gif"),
            "too large": SimpleUploadedFile("big.png", png().read() + b"0" * (2 * 1024 * 1024)),
        }
        for case, upload in bad.items():
            with self.subTest(case=case):
                response = self.post(profile_image=upload)
                self.assertIn("profile_image", response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertFalse(self.user.profile_image)

    def test_missing_image_file_does_not_break_saving(self):
        User.objects.filter(pk=self.user.pk).update(profile_image="profiles/gone.png")
        self.assertRedirects(self.post(first_name="Asmi"), reverse("accounts:profile"))

    def test_organizer_edits_only_own_record_and_cannot_self_approve(self):
        other = make_user("other", role=Role.ORGANIZER)
        theirs = OrganizerProfile.objects.create(user=other, **ORG_FIELDS)
        me = make_user("me", role=Role.ORGANIZER)
        self.client.force_login(me)
        response = self.client.post(
            reverse("organizers:organization"),
            {
                **ORG_FIELDS,
                "organization_name": "Mine",
                "website": "example.com",
                "approval_status": ApprovalStatus.APPROVED,
                "id": theirs.pk,
                "user": other.pk,
            },
        )
        self.assertRedirects(response, reverse("organizers:organization"))
        mine = me.organizer_profile
        self.assertEqual(mine.approval_status, ApprovalStatus.PENDING)
        self.assertEqual(mine.website, "https://example.com")
        theirs.refresh_from_db()
        self.assertEqual(theirs.organization_name, "Sample Events")


class PasswordTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_reset_flow_from_email_to_new_password(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": self.user.email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
        form_url = self.client.get(link).url
        response = self.client.post(
            form_url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}
        )
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        # The link cannot be used a second time.
        self.assertContains(self.client.get(link), "no longer works")

    def test_unknown_email_gets_the_same_answer_and_no_mail(self):
        response = self.client.post(
            reverse("accounts:password_reset"), {"email": "nobody@example.com"}
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_change_password_keeps_the_user_logged_in(self):
        self.client.force_login(self.user)
        url = reverse("accounts:password_change")
        data = {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}
        wrong = self.client.post(url, {**data, "old_password": "wrong"})
        self.assertIn("old_password", wrong.context["form"].errors)
        response = self.client.post(url, {**data, "old_password": PASSWORD}, follow=True)
        self.assertContains(response, "Your password was changed.")
        self.assertTrue(response.context["user"].is_authenticated)


class OrganizerApprovalTests(TestCase):
    def test_administrator_can_approve_and_reject_in_django_admin(self):
        profile = OrganizerProfile.objects.create(
            user=make_user("org", role=Role.ORGANIZER), **ORG_FIELDS
        )
        self.client.force_login(
            User.objects.create_superuser("root", "root@example.com", PASSWORD)
        )
        url = reverse("admin:organizers_organizerprofile_changelist")
        for action, status in (("approve", "approved"), ("reject", "rejected")):
            self.client.post(url, {"action": action, "_selected_action": [profile.pk]})
            profile.refresh_from_db()
            self.assertEqual(profile.approval_status, status)
        change = reverse("admin:organizers_organizerprofile_change", args=[profile.pk])
        self.assertEqual(self.client.get(change).status_code, 200)


class ImageWidgetTests(TestCase):
    def test_profile_shows_preview_and_remove_option_not_the_file_path(self):
        user = make_user()
        User.objects.filter(pk=user.pk).update(profile_image="profiles/abc.png")
        self.client.force_login(user)
        response = self.client.get(reverse("accounts:profile"))
        self.assertContains(response, 'alt="Current image"')
        self.assertContains(response, 'name="profile_image-clear"')
        self.assertNotContains(response, "Currently:")
