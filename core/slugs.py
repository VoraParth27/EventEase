import re
import unicodedata

from django.utils.text import slugify


def _slugify_keeping_marks(text: str) -> str:
    """Like slugify(allow_unicode=True), but keeps vowel signs.

    Django's version drops combining marks, which mangles Gujarati, Hindi and
    other scripts that write vowels that way.
    """
    text = unicodedata.normalize("NFKC", text).lower()
    kept = "".join(
        char
        for char in text
        if char.isalnum()
        or char.isspace()
        or char in "-_"
        or unicodedata.category(char).startswith("M")
    )
    slug = re.sub(r"[-\s]+", "-", kept).strip("-_")
    return slug if any(char.isalnum() for char in slug) else ""


def unique_slug(instance, text: str, fallback: str, keep_marks: bool = False) -> str:
    """A URL slug that no other row of the same model uses.

    Use keep_marks only for slugs that are never edited in a form: Django's slug
    validator does not accept combining marks.
    """
    field = instance._meta.get_field("slug")
    make = _slugify_keeping_marks if keep_marks else (lambda t: slugify(t, allow_unicode=True))
    base = make(text)[: field.max_length - 8] or fallback
    others = type(instance)._default_manager.exclude(pk=instance.pk)
    slug, number = base, 2
    while others.filter(slug=slug).exists():
        slug, number = f"{base}-{number}", number + 1
    return slug
