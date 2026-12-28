"""Shared form styling."""
from django import forms

from .models import ContactMessage


class ImageInput(forms.ClearableFileInput):
    """File input with a preview of the current image."""

    template_name = "widgets/image_input.html"

    def __init__(self):
        super().__init__(attrs={"accept": "image/jpeg,image/png,image/webp"})


class BootstrapFormMixin:
    """Add Bootstrap classes to every widget. Errors are styled through aria-invalid."""

    # Field names shown two to a row on wider screens.
    half_width: tuple[str, ...] = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = css


class ContactForm(BootstrapFormMixin, forms.ModelForm):
    # Hidden from people; automated spam scripts tend to fill it in.
    website = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = ContactMessage
        fields = ["name", "email", "subject", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 6})}

    def clean_website(self) -> str:
        if self.cleaned_data["website"]:
            raise forms.ValidationError("Your message could not be sent.")
        return ""

    def clean(self):
        cleaned = super().clean()
        # A hidden field's own error is never shown, so repeat it for the whole form.
        if "website" in self.errors:
            raise forms.ValidationError("Your message could not be sent.")
        return cleaned
