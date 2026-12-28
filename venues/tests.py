from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from events.factories import PASSWORD, make_organizer, make_venue


class VenueTests(TestCase):
    def test_same_name_in_same_city_is_refused(self):
        make_venue("Town Hall")
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_venue("TOWN HALL")

    def test_list_is_public_and_paginated(self):
        for number in range(13):
            make_venue(f"Hall {number:02}")
        url = reverse("venues:list")
        self.assertTemplateUsed(self.client.get(url), "venues/list.html")
        self.client.force_login(User.objects.create_user("vi", "vi@example.com", PASSWORD))
        self.assertTemplateUsed(self.client.get(url), "venues/list.html")
        self.client.force_login(make_organizer().user)
        self.assertTemplateUsed(self.client.get(url), "venues/reference.html")
        self.assertEqual(len(self.client.get(url).context["page"]), 12)
        self.assertEqual(len(self.client.get(url + "?page=2").context["page"]), 1)
        self.assertEqual(self.client.get(url + "?page=abc").status_code, 200)
