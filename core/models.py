from django.db import models


class ContactMessage(models.Model):
    """A message sent through the Contact page. Read by administrators."""

    name = models.CharField(max_length=100)
    email = models.EmailField()
    subject = models.CharField(max_length=150)
    message = models.TextField(max_length=3000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"{self.subject} ({self.name})"


class Attempt(models.Model):
    """One try at something that is rate limited. Old rows are deleted."""

    scope = models.CharField(max_length=20)
    # A keyed hash, so usernames and network addresses are not stored as text.
    key = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["scope", "key", "created_at"], name="core_attempt_idx")]

    def __str__(self) -> str:
        return f"{self.scope} at {self.created_at:%Y-%m-%d %H:%M}"
