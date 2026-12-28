"""Login with a limit on repeated failures. Used by the site and by Django admin."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied

from core import throttle

LOCK_WINDOW = timedelta(minutes=15)
# One account from one address. Not per account alone, or anyone could lock you out.
PER_ACCOUNT = 5
# One address trying many accounts. Higher, as an office or college shares one.
PER_ADDRESS = 30


class ThrottledModelBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        if request is None or username is None or password is None:
            return super().authenticate(request, username=username, password=password, **kwargs)

        name, address = username.lower(), throttle.client_ip(request)
        # Counted before the password is checked, so a burst cannot slip through.
        tries = throttle.take(
            LOCK_WINDOW,
            ("login", (name, address), PER_ACCOUNT),
            ("login-address", (address,), PER_ADDRESS),
        )
        if tries is None:
            request.login_locked = True
            raise PermissionDenied

        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None:
            throttle.clear("login", name, address)
            tries[1].delete()
        return user
