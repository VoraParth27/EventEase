from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from events.factories import make_category, make_organizer


class CategoryTests(TestCase):
    def test_name_is_unique_ignoring_case_and_slug_is_generated(self):
        self.assertEqual(make_category("Food & Drink").slug, "food-drink")
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_category("food & drink")

    def test_public_page_lists_only_active_categories(self):
        make_category("Shown")
        make_category("Secret", is_active=False)
        response = self.client.get(reverse("categories:list"))
        self.assertContains(response, "Shown")
        self.assertNotContains(response, "Secret")
        self.assertTemplateUsed(response, "categories/list.html")

    def test_organizer_sees_it_inside_the_dashboard(self):
        self.client.force_login(make_organizer().user)
        response = self.client.get(reverse("categories:list"))
        self.assertTemplateUsed(response, "categories/reference.html")
