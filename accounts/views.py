from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.messages.views import SuccessMessageMixin
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from core import throttle
from organizers.forms import OrganizerRegistrationForm
from registrations.models import Registration

from .forms import (
    LoginForm,
    ProfileForm,
    RegistrationForm,
    StyledPasswordChangeForm,
    StyledPasswordResetForm,
    StyledSetPasswordForm,
)
from .models import Role, User
from .permissions import dashboard_url, role_required
from .uploads import delete_replaced_file


def _register(request, form_class, template: str, welcome: str):
    if request.user.is_authenticated:
        return redirect(dashboard_url(request.user))
    form = form_class(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = form.save()
        except IntegrityError:
            # Someone took the username or email between validation and saving.
            form.add_error(None, "That username or email was just taken. Please try another.")
        else:
            login(request, user)
            messages.success(request, welcome)
            return redirect(dashboard_url(user))
    return render(request, template, {"form": form})


@sensitive_post_parameters()
@never_cache
@require_http_methods(["GET", "POST"])
def register_visitor(request):
    return _register(
        request,
        RegistrationForm,
        "accounts/register_visitor.html",
        "Welcome to EventEase. Your account is ready.",
    )


@sensitive_post_parameters()
@never_cache
@require_http_methods(["GET", "POST"])
def register_organizer(request):
    return _register(
        request,
        OrganizerRegistrationForm,
        "accounts/register_organizer.html",
        "Your organizer account was created and is waiting for approval.",
    )


class LoginView(auth_views.LoginView):
    """Uses a safe ?next= address when given, otherwise the dashboard for the role."""

    authentication_form = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        if not form.cleaned_data.get("remember_me"):
            # Session ends when the browser closes unless "Remember me" was ticked.
            self.request.session.set_expiry(0)
        return response

    def get_default_redirect_url(self):
        return dashboard_url(self.request.user)


@login_required
def dashboard(request):
    return redirect(dashboard_url(request.user))


@role_required(Role.VISITOR)
def visitor_dashboard(request):
    upcoming = (
        Registration.objects.active()
        .filter(visitor=request.user, event__end_date__gte=timezone.now())
        .exclude(event__status="cancelled")
        .select_related("event")
        .order_by("event__start_date", "pk")
    )
    context = {"upcoming": upcoming[:5], "upcoming_count": upcoming.count()}
    return render(request, "accounts/visitor_dashboard.html", context)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def profile(request):
    # A separate copy: an invalid form must not change request.user on this page.
    account = User.objects.get(pk=request.user.pk)
    old_image = account.profile_image.name
    form = ProfileForm(request.POST or None, request.FILES or None, instance=account)
    if request.method == "POST" and form.is_valid():
        form.save()
        delete_replaced_file(old_image, account.profile_image)
        messages.success(request, "Your profile was updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


class PasswordChangeView(SuccessMessageMixin, auth_views.PasswordChangeView):
    form_class = StyledPasswordChangeForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")
    success_message = "Your password was changed."


class PasswordResetView(auth_views.PasswordResetView):
    form_class = StyledPasswordResetForm
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def form_valid(self, form):
        # Stops the form being used to fill somebody's inbox.
        address = (throttle.client_ip(self.request),)
        if not throttle.take(timedelta(hours=1), ("password-reset", address, 5)):
            form.add_error(None, "Too many reset requests. Please try again in an hour.")
            return self.form_invalid(form)
        return super().form_valid(form)


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    form_class = StyledSetPasswordForm
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")
