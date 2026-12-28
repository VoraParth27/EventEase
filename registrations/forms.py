from django import forms

from administration.models import PlatformSettings
from core.forms import BootstrapFormMixin

from .models import MAX_TICKETS_PER_BOOKING


class QuantityForm(BootstrapFormMixin, forms.Form):
    """Step 1: how many tickets."""

    quantity = forms.TypedChoiceField(label="Number of tickets", coerce=int)

    def __init__(self, *args, seats_left: int, **kwargs):
        super().__init__(*args, **kwargs)
        limit = min(seats_left, PlatformSettings.load().max_tickets_per_booking)
        self.fields["quantity"].choices = [(n, str(n)) for n in range(1, limit + 1)]


class ConfirmForm(forms.Form):
    """Step 2. The total is what the person was shown, to catch a price change."""

    quantity = forms.IntegerField(min_value=1, max_value=MAX_TICKETS_PER_BOOKING)
    expected_total = forms.DecimalField(min_value=0, max_digits=12, decimal_places=2)
