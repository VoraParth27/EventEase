"""Upload locations and clean-up for user-supplied images."""
from pathlib import Path
from uuid import uuid4

from django.db import transaction


def _random_name(folder: str, filename: str) -> str:
    # The original name is discarded: it may be unsafe, private or guessable.
    return f"{folder}/{uuid4().hex}{Path(filename).suffix.lower()}"


def profile_image_path(instance, filename: str) -> str:
    return _random_name("profiles", filename)


def organizer_logo_path(instance, filename: str) -> str:
    return _random_name("profiles/logos", filename)


def category_image_path(instance, filename: str) -> str:
    return _random_name("categories", filename)


def venue_image_path(instance, filename: str) -> str:
    return _random_name("venues", filename)


def event_banner_path(instance, filename: str) -> str:
    return _random_name("events", filename)


def delete_file_on_commit(field_file) -> None:
    """Delete a record's file once the record's deletion has been committed."""
    if field_file.name:
        storage, name = field_file.storage, field_file.name
        transaction.on_commit(lambda: storage.delete(name))


def delete_replaced_file(old_name: str, new_file) -> None:
    """Delete the previous file once the database change has been committed."""
    if old_name and old_name != (new_file.name or ""):
        storage = new_file.storage
        transaction.on_commit(lambda: storage.delete(old_name))
