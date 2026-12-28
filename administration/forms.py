from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from accounts.models import Role
from categories.models import Category
from core.forms import BootstrapFormMixin, ImageInput
from events.models import Event, EventStatus, EventType
from registrations.models import Registration
from venues.models import Venue

from .models import PlatformSettings


class CategoryForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description", "image", "is_active"]
        labels = {"is_active": "Organizers can choose this category"}
        widgets = {"description": forms.Textarea(attrs={"rows": 3}), "image": ImageInput()}


class VenueForm(BootstrapFormMixin, forms.ModelForm):
    half_width = ("city", "state", "country", "postal_code")

    class Meta:
        model = Venue
        fields = [
            "name", "address", "city", "state", "country", "postal_code",
            "capacity", "description", "image",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 3}), "image": ImageInput()}

    def clean_capacity(self) -> int:
        """Events already planned here must still fit."""
        capacity = self.cleaned_data["capacity"]
        if self.instance.pk:
            event = (
                Event.objects.filter(
                    venue=self.instance,
                    event_type=EventType.IN_PERSON,
                    end_date__gte=timezone.now(),
                    capacity__gt=capacity,
                )
                .exclude(status=EventStatus.CANCELLED)
                .order_by("-capacity")
                .first()
            )
            if event:
                raise forms.ValidationError(
                    f"“{event.title}” is planned here for {event.capacity} people."
                )
        return capacity


class SettingsForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = PlatformSettings
        fields = [
            "support_email", "support_phone", "max_tickets_per_booking",
            "checkin_opens_hours", "reminder_hours",
        ]


class Audience:
    EVERYONE = "everyone"
    VISITORS = "visitors"
    ORGANIZERS = "organizers"
    ADMINS = "admins"
    EVENT = "event"
    ONE = "one"
    CHOICES = [
        (EVERYONE, "Everyone"),
        (VISITORS, "All visitors"),
        (ORGANIZERS, "All organizers"),
        (ADMINS, "All administrators"),
        (EVENT, "Visitors booked for one event"),
        (ONE, "One person"),
    ]


class AnnouncementForm(BootstrapFormMixin, forms.Form):
    audience = forms.ChoiceField(label="Send to", choices=Audience.CHOICES)
    event = forms.ModelChoiceField(
        queryset=Event.objects.none(), required=False,
        help_text="Only for “Visitors booked for one event”.",
    )
    person = forms.CharField(
        label="Username or email", required=False, max_length=254,
        help_text="Only for “One person”.",
    )
    title = forms.CharField(max_length=200)
    message = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 5}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        booked = Registration.objects.active().values("event_id")
        self.fields["event"].queryset = Event.objects.filter(pk__in=booked).order_by("title", "pk")

    def clean(self):
        cleaned = super().clean()
        audience = cleaned.get("audience")
        if not audience:
            return cleaned
        users = get_user_model().objects.filter(is_active=True)
        roles = {
            Audience.VISITORS: Role.VISITOR,
            Audience.ORGANIZERS: Role.ORGANIZER,
            Audience.ADMINS: Role.ADMIN,
        }
        if audience in roles:
            users = users.filter(role=roles[audience])
        elif audience == Audience.EVENT:
            event = cleaned.get("event")
            if not event:
                self.add_error("event", "Choose an event.")
                return cleaned
            users = users.filter(
                pk__in=Registration.objects.active().filter(event=event).values("visitor_id")
            )
        elif audience == Audience.ONE:
            person = cleaned.get("person", "").strip()
            users = users.filter(Q(username__iexact=person) | Q(email__iexact=person))
            if not person or not users.exists():
                self.add_error("person", "No active account has that username or email.")
                return cleaned
        cleaned["recipients"] = list(users.values_list("pk", flat=True))
        if not cleaned["recipients"]:
            raise forms.ValidationError("Nobody matches that choice.")
        return cleaned


class ReportForm(BootstrapFormMixin, forms.Form):
    KINDS = [
        ("registrations", "Registrations made"),
        ("events", "Events starting"),
        ("checkins", "Check-ins"),
    ]
    half_width = ("start", "end")

    kind = forms.ChoiceField(label="Report", choices=KINDS)
    start = forms.DateField(label="From", widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(label="To", widget=forms.DateInput(attrs={"type": "date"}))

    @staticmethod
    def defaults() -> dict:
        today = timezone.localdate()
        return {"kind": "registrations", "start": today - timedelta(days=29), "end": today}

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start"), cleaned.get("end")
        if start and end:
            if end < start:
                self.add_error("end", "The end date is before the start date.")
            elif (end - start).days > 366:
                self.add_error("end", "Choose a period of one year or less.")
        return cleaned
