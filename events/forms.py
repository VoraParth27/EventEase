from datetime import date

from django import forms
from django.db.models import Q
from django.utils import timezone

from categories.models import Category
from core.forms import BootstrapFormMixin, ImageInput
from venues.models import Venue

from .models import Event, EventType
from .search import city_choices

DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _datetime_input():
    return forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DATETIME_FORMAT)


def _to_minute(value):
    return value.replace(second=0, microsecond=0)


class EventForm(BootstrapFormMixin, forms.ModelForm):
    """Organizer's event form. Owner and status fields are deliberately absent."""

    half_width = (
        "category",
        "event_type",
        "start_date",
        "end_date",
        "registration_start",
        "registration_end",
        "capacity",
        "ticket_price",
    )

    class Meta:
        model = Event
        fields = [
            "title",
            "category",
            "event_type",
            "venue",
            "description",
            "banner",
            "start_date",
            "end_date",
            "registration_start",
            "registration_end",
            "capacity",
            "ticket_price",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 6}),
            "banner": ImageInput(),
            "start_date": _datetime_input(),
            "end_date": _datetime_input(),
            "registration_start": _datetime_input(),
            "registration_end": _datetime_input(),
        }
        help_texts = {"banner": "JPG, PNG or WEBP, up to 2 MB. A wide picture works best."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        event = self.instance
        # Remembered before validation, which writes the new values onto the instance.
        self._original = (
            (event.title, event.description.replace("\r\n", "\n"), event.start_date)
            if event.pk
            else None
        )
        current = Q(pk=event.category_id) if event.category_id else Q(pk__in=[])
        self.fields["category"].queryset = Category.objects.filter(Q(is_active=True) | current)
        self.fields["venue"].queryset = Venue.objects.all()
        self.fields["start_date"].help_text = f"Times are in {timezone.get_current_timezone_name()}."

    def clean_description(self) -> str:
        return self.cleaned_data["description"].replace("\r\n", "\n")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("event_type") == EventType.ONLINE:
            cleaned["venue"] = None
        start = cleaned.get("start_date")
        if start:
            moved = self._original is None or _to_minute(start) != _to_minute(self._original[2])
            if moved and start <= timezone.now():
                self.add_error("start_date", "Choose a start time in the future.")
        return cleaned

    @property
    def content_changed(self) -> bool:
        """True when what an administrator reviewed (words or picture) has changed."""
        if self._original is None:
            return False
        title, description, _start = self._original
        return (
            self.cleaned_data["title"] != title
            or self.cleaned_data["description"] != description
            or "banner" in self.changed_data
        )


class EventSearchForm(BootstrapFormMixin, forms.Form):
    """Filters on the public explore page. Submitted with GET."""

    SORT_CHOICES = [("upcoming", "Soonest first"), ("newest", "Newest listed")]

    q = forms.CharField(label="Search by title", required=False, max_length=100)
    category = forms.ModelChoiceField(
        queryset=Category.objects.none(),
        to_field_name="slug",
        required=False,
        empty_label="All categories",
    )
    city = forms.ChoiceField(required=False)
    type = forms.ChoiceField(
        label="Event type", required=False, choices=[("", "All types"), *EventType.choices]
    )
    date = forms.DateField(
        label="On date", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    sort = forms.ChoiceField(label="Sort by", required=False, choices=SORT_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(is_active=True)
        self.fields["city"].choices = [("", "All cities"), *city_choices()]
        self.fields["q"].widget.attrs.update(type="search", placeholder="Event title")

    def clean_date(self):
        chosen = self.cleaned_data["date"]
        # Dates at the edge of the calendar overflow when a day is added.
        if chosen and not date(2000, 1, 1) <= chosen <= date(2100, 12, 31):
            raise forms.ValidationError("Choose a date between 2000 and 2100.")
        return chosen
