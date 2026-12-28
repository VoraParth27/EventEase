from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction

from accounts.forms import RegistrationForm
from accounts.models import Role
from core.forms import BootstrapFormMixin, ImageInput
from notifications import services as notices

from .models import OrganizerProfile


class NotificationPreferencesForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ["notify_bookings"]
        help_texts = {
            "notify_bookings": "Approvals and messages from administrators are always sent.",
        }


class OrganizerProfileForm(BootstrapFormMixin, forms.ModelForm):
    """Fields an organizer may edit. approval_status is deliberately not here."""

    website = forms.URLField(required=False, assume_scheme="https")

    class Meta:
        model = OrganizerProfile
        fields = [
            "organization_name",
            "description",
            "website",
            "contact_email",
            "contact_phone",
            "logo",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "contact_phone": forms.TextInput(attrs={"type": "tel"}),
            "logo": ImageInput(),
        }
        help_texts = {"logo": "JPG, PNG or WEBP, up to 2 MB."}


class OrganizerRegistrationForm(RegistrationForm):
    """Creates the user account and its organizer profile together."""

    role = Role.ORGANIZER

    organization_name = forms.CharField(max_length=150)
    contact_email = forms.EmailField(help_text="Shown to people interested in your events.")
    contact_phone = forms.CharField(
        max_length=16,
        validators=OrganizerProfile._meta.get_field("contact_phone").validators,
        widget=forms.TextInput(attrs={"type": "tel"}),
    )

    @transaction.atomic
    def save(self, commit: bool = True):
        if not commit:
            raise ValueError("Organizer registration must be saved in one step.")
        user = super().save()
        profile = OrganizerProfile.objects.create(
            user=user,
            organization_name=self.cleaned_data["organization_name"],
            contact_email=self.cleaned_data["contact_email"],
            contact_phone=self.cleaned_data["contact_phone"],
        )
        notices.organizer_waiting(profile)
        return user
