"""Django's test runner, with quick password hashing.

The real hasher is slow on purpose, which only makes a test run slow. Nothing
outside "manage.py test" is affected.
"""
from django.test.runner import DiscoverRunner
from django.test.utils import override_settings


class FastPasswordRunner(DiscoverRunner):
    def run_tests(self, test_labels, **kwargs):
        with override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]):
            return super().run_tests(test_labels, **kwargs)
