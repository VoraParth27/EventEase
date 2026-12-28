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

    def test_list_is_paginated_and_limited_to_organizers_and_admins(self):
        for number in range(13):
            make_venue(f"Hall {number:02}")
        url = reverse("venues:list")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(User.objects.create_user("vi", "vi@example.com", PASSWORD))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(make_organizer().user)
        self.assertEqual(len(self.client.get(url).context["page"]), 12)
        self.assertEqual(len(self.client.get(url + "?page=2").context["page"]), 1)
        self.assertEqual(self.client.get(url + "?page=abc").status_code, 200)
