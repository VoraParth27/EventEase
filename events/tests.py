"""Phase 3: event rules, organizer management, approval and public visibility."""
import io
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import Role, User
from organizers.models import ApprovalStatus

from .factories import (
    PASSWORD,
    make_category,
    make_event,
    make_organizer,
    make_public_event,
    make_venue,
)
from .models import Event, EventStatus, EventType, ReviewStatus
from .services import approve_events, reject_events


def local(value):
    """The text a datetime-local input would send."""
    return timezone.localtime(value).strftime("%Y-%m-%dT%H:%M")


def png(name="banner.png", colour="navy"):
    buffer = io.BytesIO()
    Image.new("RGB", (32, 18), colour).save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class TempMediaMixin:
    def use_temp_media(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        return Path(media)


class OrganizerTestCase(TempMediaMixin, TestCase):
    def setUp(self):
        self.media = self.use_temp_media()
        self.organizer = make_organizer()
        self.category = make_category()
        self.venue = make_venue(capacity=200)
        self.client.force_login(self.organizer.user)

    def data(self, **changes):
        now = timezone.now()
        values = {
            "title": "Launch Party",
            "category": self.category.pk,
            "event_type": EventType.IN_PERSON,
            "venue": self.venue.pk,
            "description": "Come along.",
            "start_date": local(now + timedelta(days=20)),
            "end_date": local(now + timedelta(days=20, hours=2)),
            "registration_start": local(now),
            "registration_end": local(now + timedelta(days=19)),
            "capacity": 150,
            "ticket_price": "99.50",
        }
        values.update(changes)
        return values

    def form_data_for(self, event, **changes):
        return self.data(
            title=event.title,
            description=event.description,
            start_date=local(event.start_date),
            end_date=local(event.end_date),
            registration_start=local(event.registration_start),
            registration_end=local(event.registration_end),
            capacity=event.capacity,
            ticket_price=event.ticket_price,
            **changes,
        )

    def post(self, name, *args, data=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse(f"events:{name}", args=args), data or {})


class CreateAndEditTests(OrganizerTestCase):
    def test_create_saves_a_private_draft_owned_by_the_organizer(self):
        other = make_organizer("other")
        response = self.post(
            "create",
            data=self.data(
                organizer=other.pk,
                status=EventStatus.PUBLISHED,
                approval_status=ReviewStatus.APPROVED,
                is_featured="on",
                banner=png(),
            ),
        )
        event = Event.objects.get()
        self.assertRedirects(response, reverse("events:manage", args=[event.pk]))
        self.assertEqual(event.organizer, self.organizer)
        self.assertEqual(event.status, EventStatus.DRAFT)
        self.assertEqual(event.approval_status, ReviewStatus.NOT_SUBMITTED)
        self.assertFalse(event.is_featured)
        self.assertEqual(event.ticket_price, Decimal("99.50"))
        self.assertEqual(event.slug, "launch-party")
        self.assertRegex(event.banner.name, r"^events/[0-9a-f]{32}\.png$")

    def test_slugs_stay_unique_and_keep_other_scripts(self):
        self.post("create", data=self.data())
        self.post("create", data=self.data())
        self.post("create", data=self.data(title="નવરાત્રિ મહોત્સવ"))
        slugs = set(Event.objects.values_list("slug", flat=True))
        self.assertIn("launch-party-2", slugs)
        self.assertEqual(len(slugs), 3)
        self.assertNotIn("event", slugs)

    def test_invalid_values_are_reported_on_the_right_field(self):
        now = timezone.now()
        cases = [
            ("end_date", {"end_date": local(now + timedelta(days=19))}),
            ("start_date", {"start_date": local(now - timedelta(days=1))}),
            ("registration_end", {"registration_end": local(now - timedelta(days=1))}),
            ("registration_end", {"registration_end": local(now + timedelta(days=30))}),
            ("venue", {"venue": ""}),
            ("capacity", {"capacity": 201}),
            ("capacity", {"capacity": 0}),
            ("ticket_price", {"ticket_price": "-1"}),
            ("title", {"title": ""}),
            ("category", {"category": ""}),
        ]
        for field, change in cases:
            with self.subTest(change=change):
                response = self.post("create", data=self.data(**change))
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
                # Database constraint names must never reach the person.
                self.assertNotContains(response, "Constraint")
        self.assertEqual(Event.objects.count(), 0)

    def test_online_event_needs_no_venue_and_drops_one_picked_by_mistake(self):
        self.post("create", data=self.data(event_type=EventType.ONLINE, capacity=5000))
        self.assertIsNone(Event.objects.get().venue)

    def test_inactive_category_cannot_be_chosen_for_a_new_event(self):
        hidden = make_category("Old", is_active=False)
        response = self.post("create", data=self.data(category=hidden.pk))
        self.assertIn("category", response.context["form"].errors)

    def test_organizer_without_profile_is_sent_to_add_one(self):
        user = User.objects.create_user("bare", "bare@example.com", PASSWORD, role=Role.ORGANIZER)
        self.client.force_login(user)
        response = self.client.get(reverse("events:create"))
        self.assertRedirects(response, reverse("organizers:organization"))

    def test_edit_form_keeps_existing_times(self):
        event = make_event(self.organizer, category=self.category, venue=self.venue)
        response = self.client.get(reverse("events:edit", args=[event.pk]))
        self.assertContains(response, f'value="{local(event.start_date)}"')

    def test_changing_reviewed_content_sends_event_back_to_review(self):
        event = make_public_event(self.organizer, category=self.category, venue=self.venue)
        data = self.form_data_for(event)
        data["title"] = "A very different title"
        self.post("edit", event.pk, data=data)
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.PENDING)
        self.assertEqual(event.status, EventStatus.PUBLISHED)
        self.assertEqual(event.slug, "sample-night")
        self.assertFalse(Event.objects.public().exists())

    def test_changing_price_or_capacity_keeps_approval(self):
        event = make_public_event(self.organizer, category=self.category, venue=self.venue)
        data = self.form_data_for(event)
        data.update(ticket_price="10", capacity=90)
        response = self.post("edit", event.pk, data=data)
        self.assertEqual(response.status_code, 302)
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.APPROVED)
        self.assertEqual(event.capacity, 90)

    def test_replacing_a_banner_removes_the_old_file(self):
        self.post("create", data=self.data(banner=png()))
        event = Event.objects.get()
        old = self.media / event.banner.name
        self.post("edit", event.pk, data=self.form_data_for(event, banner=png(colour="red")))
        self.assertFalse(old.exists())
        event.refresh_from_db()
        self.assertTrue((self.media / event.banner.name).exists())

    def test_cancelled_and_finished_events_cannot_be_edited(self):
        past = timezone.now() - timedelta(days=5)
        events = [
            make_event(self.organizer, status=EventStatus.CANCELLED),
            make_public_event(
                self.organizer,
                start_date=past,
                end_date=past + timedelta(hours=1),
                registration_start=past - timedelta(days=5),
                registration_end=past - timedelta(days=1),
            ),
        ]
        for event in events:
            response = self.client.get(reverse("events:edit", args=[event.pk]))
            self.assertRedirects(response, reverse("events:manage", args=[event.pk]))


class WorkflowTests(OrganizerTestCase):
    def test_draft_submit_approve_publish_cancel_delete(self):
        event = make_event(self.organizer)
        self.post("publish", event.pk)  # too early
        event.refresh_from_db()
        self.assertEqual(event.status, EventStatus.DRAFT)

        self.post("submit", event.pk)
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.PENDING)

        self.assertEqual(approve_events(Event.objects.all()), 1)
        self.assertFalse(Event.objects.public().exists())  # approved is not yet public

        self.post("publish", event.pk)
        self.assertTrue(Event.objects.public().exists())

        self.post("delete", event.pk)  # published events cannot be deleted
        self.assertTrue(Event.objects.exists())

        self.client.get(reverse("events:cancel", args=[event.pk]))  # only asks
        event.refresh_from_db()
        self.assertEqual(event.status, EventStatus.PUBLISHED)
        self.post("cancel", event.pk)
        self.assertFalse(Event.objects.public().exists())

        self.client.get(reverse("events:delete", args=[event.pk]))  # only asks
        self.assertTrue(Event.objects.exists())
        self.assertRedirects(self.post("delete", event.pk), reverse("events:list"))
        self.assertFalse(Event.objects.exists())

    def test_rejected_event_can_be_resubmitted(self):
        event = make_event(self.organizer, approval_status=ReviewStatus.PENDING)
        reject_events(Event.objects.all())
        event.refresh_from_db()
        self.assertEqual(event.state[0], "Rejected")
        self.post("submit", event.pk)
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.PENDING)

    def test_approval_ignores_events_not_waiting_for_review(self):
        make_event(self.organizer)
        make_event(
            self.organizer, status=EventStatus.CANCELLED, approval_status=ReviewStatus.PENDING
        )
        self.assertEqual(approve_events(Event.objects.all()), 0)

    def test_unapproved_organizer_can_draft_but_not_submit_or_publish(self):
        self.organizer.approval_status = ApprovalStatus.PENDING
        self.organizer.save()
        draft = make_event(self.organizer)
        approved = make_event(self.organizer, approval_status=ReviewStatus.APPROVED)
        self.post("submit", draft.pk)
        self.post("publish", approved.pk)
        draft.refresh_from_db()
        approved.refresh_from_db()
        self.assertEqual(draft.approval_status, ReviewStatus.NOT_SUBMITTED)
        self.assertEqual(approved.status, EventStatus.DRAFT)

    def test_status_changes_require_post_and_csrf(self):
        event = make_event(self.organizer)
        for name in ("submit", "publish"):
            url = reverse(f"events:{name}", args=[event.pk])
            self.assertEqual(self.client.get(url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.organizer.user)
        for name in ("submit", "publish", "cancel", "delete"):
            url = reverse(f"events:{name}", args=[event.pk])
            self.assertEqual(strict.post(url).status_code, 403)


class PermissionTests(OrganizerTestCase):
    PAGES = ("manage", "edit", "submit", "publish", "cancel", "delete")

    def test_another_organizers_event_is_not_found(self):
        theirs = make_event(make_organizer("other"))
        for name in self.PAGES:
            with self.subTest(page=name):
                response = self.post(name, theirs.pk, data=self.data(title="Taken over"))
                self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual((theirs.title, theirs.status), ("Sample Night", EventStatus.DRAFT))
        self.assertNotContains(self.client.get(reverse("events:list")), "Sample Night")

    def test_visitors_get_403_and_anonymous_users_the_login_page(self):
        event = make_event(self.organizer)
        urls = [reverse("events:list"), reverse("events:create")]
        urls += [reverse(f"events:{name}", args=[event.pk]) for name in ("manage", "edit")]
        self.client.force_login(User.objects.create_user("vi", "vi@example.com", PASSWORD))
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        for url in urls:
            self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_dashboard_counts_only_own_events(self):
        make_public_event(self.organizer)
        make_event(self.organizer, approval_status=ReviewStatus.PENDING)
        make_public_event(make_organizer("other"))
        response = self.client.get(reverse("organizers:dashboard"))
        self.assertEqual(
            response.context["stats"], {"total": 2, "published": 1, "pending": 1, "upcoming": 1}
        )


class PublicVisibilityTests(TestCase):
    def setUp(self):
        self.organizer = make_organizer()

    def test_only_published_approved_events_of_active_approved_organizers_show(self):
        make_public_event(self.organizer, title="Visible one")
        make_event(self.organizer, title="Hidden draft")
        make_public_event(self.organizer, title="Hidden pending",
                          approval_status=ReviewStatus.PENDING)
        make_public_event(self.organizer, title="Hidden cancelled", status=EventStatus.CANCELLED)
        make_public_event(make_organizer("new", ApprovalStatus.PENDING), title="Hidden organizer")
        gone = make_organizer("gone")
        make_public_event(gone, title="Hidden inactive")
        gone.user.is_active = False
        gone.user.save()
        for url in (reverse("core:home"), reverse("organizers:public", args=[self.organizer.pk])):
            response = self.client.get(url)
            self.assertContains(response, "Visible one")
            self.assertNotContains(response, "Hidden")

    def test_featured_and_upcoming_sections_and_category_counts(self):
        now = timezone.now()
        make_public_event(self.organizer, title="Starred", is_featured=True)
        make_public_event(
            self.organizer,
            title="Long gone",
            start_date=now - timedelta(days=3),
            end_date=now - timedelta(days=2),
            registration_start=now - timedelta(days=9),
            registration_end=now - timedelta(days=4),
        )
        make_category("Empty one")
        make_category("Switched off", is_active=False)
        response = self.client.get(reverse("core:home"))
        self.assertEqual([e.title for e in response.context["featured_events"]], ["Starred"])
        self.assertEqual([e.title for e in response.context["upcoming_events"]], ["Starred"])
        counts = {c.name: c.event_count for c in response.context["categories"]}
        self.assertEqual(counts, {"Music": 1, "Empty one": 0})
        self.assertContains(response, "₹250.00")

    def test_organizer_page_is_hidden_until_approved(self):
        pending = make_organizer("new", ApprovalStatus.PENDING)
        response = self.client.get(reverse("organizers:public", args=[pending.pk]))
        self.assertEqual(response.status_code, 404)

    def test_user_text_is_escaped(self):
        make_public_event(self.organizer, title="<script>alert(1)</script>")
        self.assertNotContains(self.client.get(reverse("core:home")), "<script>alert(1)")


class DatabaseRuleTests(TestCase):
    def setUp(self):
        self.organizer = make_organizer()

    def test_database_refuses_impossible_values(self):
        event = make_event(self.organizer)
        bad = [
            {"end_date": event.start_date},
            {"registration_end": event.registration_start},
            {"capacity": 0},
            {"ticket_price": Decimal("-1")},
            {"status": "live"},
        ]
        for change in bad:
            with self.subTest(change=change):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Event.objects.filter(pk=event.pk).update(**change)

    def test_category_and_venue_in_use_cannot_be_deleted(self):
        event = make_event(self.organizer)
        for record in (event.category, event.venue):
            with self.assertRaises(ProtectedError):
                record.delete()


class AdministratorReviewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("root", "root@example.com", PASSWORD)
        self.organizer = make_organizer()
        self.client.force_login(self.admin)

    def test_pending_events_show_on_the_overview(self):
        make_event(self.organizer, approval_status=ReviewStatus.PENDING)
        response = self.client.get(reverse("administration:dashboard"))
        self.assertEqual(response.context["pending_event_count"], 1)
        self.assertContains(response, "Sample Night")

    def test_approve_feature_and_reject_actions(self):
        event = make_event(self.organizer, approval_status=ReviewStatus.PENDING)
        url = reverse("admin:events_event_changelist")
        for action in ("approve", "feature"):
            self.client.post(url, {"action": action, "_selected_action": [event.pk]})
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.APPROVED)
        self.assertTrue(event.is_featured)
        self.client.post(url, {"action": "reject", "_selected_action": [event.pk]})
        event.refresh_from_db()
        self.assertEqual(event.approval_status, ReviewStatus.REJECTED)

    def test_rejecting_a_published_event_in_the_change_form_unpublishes_it(self):
        event = make_public_event(self.organizer, approval_status=ReviewStatus.PENDING)
        data = {
            "organizer": self.organizer.pk,
            "category": event.category.pk,
            "venue": event.venue.pk,
            "title": event.title,
            "description": event.description,
            "event_type": event.event_type,
            "capacity": event.capacity,
            "ticket_price": event.ticket_price,
            "status": EventStatus.PUBLISHED,
            "approval_status": ReviewStatus.REJECTED,
        }
        for field in ("start_date", "end_date", "registration_start", "registration_end"):
            moment = timezone.localtime(getattr(event, field))
            data[f"{field}_0"] = moment.strftime("%Y-%m-%d")
            data[f"{field}_1"] = moment.strftime("%H:%M:%S")
        response = self.client.post(
            reverse("admin:events_event_change", args=[event.pk]), data
        )
        self.assertEqual(response.status_code, 302)
        event.refresh_from_db()
        self.assertEqual(event.status, EventStatus.DRAFT)
        self.assertEqual(event.approval_status, ReviewStatus.REJECTED)

    def test_admin_pages_for_categories_and_venues_load(self):
        for name in ("categories_category", "venues_venue", "events_event"):
            for page in ("changelist", "add"):
                with self.subTest(page=f"{name}_{page}"):
                    url = reverse(f"admin:{name}_{page}")
                    self.assertEqual(self.client.get(url).status_code, 200)
