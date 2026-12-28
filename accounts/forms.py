from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)

from core.forms import BootstrapFormMixin, ImageInput

from .models import Role

User = get_user_model()


class UniqueEmailMixin:
    def clean_email(self) -> str:
        email = self.cleaned_data["email"]
        others = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if others.exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class RegistrationForm(BootstrapFormMixin, UniqueEmailMixin, UserCreationForm):
    """Public sign-up. The role is fixed by the form class, never read from the request."""

    role = Role.VISITOR
    half_width = ("first_name", "last_name")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["first_name", "last_name", "username", "email", "phone"]
        widgets = {"phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["phone"].help_text = "Optional."
        # Without this, Django would focus the username field and skip the name fields.
        self.fields["username"].widget.attrs.pop("autofocus", None)

    def save(self, commit: bool = True):
        self.instance.role = self.role
        return super().save(commit)


class LockedMessageMixin:
    """Say why, when the login limit (not the password) is the problem."""

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            if getattr(self.request, "login_locked", False):
                raise forms.ValidationError(
                    "Too many attempts. Wait 15 minutes and try again.", code="locked"
                ) from None
            raise


class LoginForm(BootstrapFormMixin, LockedMessageMixin, AuthenticationForm):
    remember_me = forms.BooleanField(
        required=False,
        label="Remember me",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # "new-password" tells browsers this is not a login credential, so they
        # do not offer to save it or fill saved passwords on this form.
        self.fields["username"].widget.attrs["autocomplete"] = "off"
        self.fields["password"].widget.attrs["autocomplete"] = "new-password"


class AdminLoginForm(LockedMessageMixin, AdminAuthenticationForm):
    """The same message on Django admin's login page."""


class ProfileForm(BootstrapFormMixin, UniqueEmailMixin, forms.ModelForm):
    half_width = ("first_name", "last_name")

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone", "profile_image"]
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel"}),
            "profile_image": ImageInput(),
        }
        help_texts = {"profile_image": "JPG, PNG or WEBP, up to 2 MB."}


class StyledPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    pass


class StyledPasswordResetForm(BootstrapFormMixin, PasswordResetForm):
    pass


class StyledSetPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass
