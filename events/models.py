from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone
from django.utils.formats import date_format

from accounts.models import Role
from accounts.uploads import event_banner_path
from accounts.validators import image_extension_validator, validate_image_size
from core.slugs import unique_slug
from organizers.models import ApprovalStatus
from registrations.models import Registration


class EventType(models.TextChoices):
    IN_PERSON = "in_person", "In person"
    ONLINE = "online", "Online"
    HYBRID = "hybrid", "Hybrid"


class EventStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    CANCELLED = "cancelled", "Cancelled"


class ReviewStatus(models.TextChoices):
    NOT_SUBMITTED = "not_submitted", "Not submitted"
    PENDING = "pending", "Pending review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class EventQuerySet(models.QuerySet):
    def public(self):
        """The only events visitors may see. Every public page starts here."""
        return self.filter(
            status=EventStatus.PUBLISHED,
            approval_status=ReviewStatus.APPROVED,
            organizer__approval_status=ApprovalStatus.APPROVED,
            organizer__user__is_active=True,
            organizer__user__role=Role.ORGANIZER,
        )

    def upcoming(self):
        """Events that have not finished yet, soonest first."""
        return self.filter(end_date__gte=timezone.now()).order_by("start_date", "pk")


class Event(models.Model):
    organizer = models.ForeignKey(
        "organizers.OrganizerProfile", on_delete=models.PROTECT, related_name="events"
    )
    category = models.ForeignKey(
        "categories.Category", on_delete=models.PROTECT, related_name="events"
    )
    venue = models.ForeignKey(
        "venues.Venue",
        on_delete=models.PROTECT,
        related_name="events",
        blank=True,
        null=True,
        help_text="Not needed for online events.",
    )
    title = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True, allow_unicode=True)
    description = models.TextField(max_length=5000)
    banner = models.ImageField(
        upload_to=event_banner_path,
        blank=True,
        validators=[image_extension_validator, validate_image_size],
    )
    event_type = models.CharField(
        max_length=10, choices=EventType.choices, default=EventType.IN_PERSON
    )
    start_date = models.DateTimeField("starts")
    end_date = models.DateTimeField("ends")
    registration_start = models.DateTimeField("registration opens")
    registration_end = models.DateTimeField("registration closes")
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    ticket_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Enter 0 for a free event.",
    )
    status = models.CharField(max_length=10, choices=EventStatus.choices, default=EventStatus.DRAFT)
    approval_status = models.CharField(
        max_length=15, choices=ReviewStatus.choices, default=ReviewStatus.NOT_SUBMITTED
    )
    is_featured = models.BooleanField("featured on the homepage", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gt=models.F("start_date")),
                name="events_end_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(registration_end__gt=models.F("registration_start")),
                name="events_registration_window_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(capacity__gte=1), name="events_capacity_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(ticket_price__gte=0), name="events_price_not_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=EventStatus.values), name="events_status_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(approval_status__in=ReviewStatus.values),
                name="events_review_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "approval_status", "start_date"], name="events_public_list_idx"
            ),
            models.Index(fields=["organizer", "created_at"], name="events_organizer_idx"),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        # The slug is set once, so a later title change does not break links.
        if not self.slug:
            self.slug = unique_slug(self, self.title, fallback="event", keep_marks=True)
        super().save(*args, **kwargs)

    def clean(self):
        """Rules that involve more than one field. Used by every ModelForm."""
        errors = {}
        dates = ("start_date", "end_date", "registration_start", "registration_end")
        silly = [name for name in dates
                 if getattr(self, name) and not 2000 <= getattr(self, name).year <= 2100]
        if silly:
            # Extreme years overflow when converted to UTC, so stop here.
            raise ValidationError({name: "Enter a year between 2000 and 2100." for name in silly})
        if self.start_date and self.end_date and self.end_date <= self.start_date:
            errors["end_date"] = "The event must end after it starts."
        if self.registration_start and self.registration_end:
            if self.registration_end <= self.registration_start:
                errors["registration_end"] = "Registration must close after it opens."
            elif self.end_date and self.registration_end > self.end_date:
                errors["registration_end"] = "Registration cannot close after the event ends."
        if self.event_type != EventType.ONLINE:
            if not self.venue_id:
                errors["venue"] = "Choose a venue for an in-person or hybrid event."
            elif (
                self.event_type == EventType.IN_PERSON
                and self.capacity
                and self.capacity > self.venue.capacity
            ):
                errors["capacity"] = f"This venue holds at most {self.venue.capacity} people."
        if self.pk and self.capacity and self.capacity < self.seats_booked:
            errors["capacity"] = f"{self.seats_booked} places are already booked."
        if self.status == EventStatus.PUBLISHED and self.approval_status in (
            ReviewStatus.NOT_SUBMITTED,
            ReviewStatus.REJECTED,
        ):
            errors[
                "__all__"
            ] = "An event cannot be published unless it is approved or being re-reviewed."
        if errors:
            raise ValidationError(errors)

    # --- Seats -----------------------------------------------------------------
    @property
    def seats_booked(self) -> int:
        active = Registration.objects.active().filter(event_id=self.pk)
        return active.aggregate(total=Sum("number_of_tickets"))["total"] or 0

    @property
    def seats_left(self) -> int:
        return max(self.capacity - self.seats_booked, 0)

    @property
    def has_bookings(self) -> bool:
        """Any booking at all, including cancelled ones (they are history)."""
        return Registration.objects.filter(event_id=self.pk).exists()

    @property
    def registration_state(self) -> str:
        """Where the registration window stands: upcoming, open or closed."""
        now = timezone.now()
        if self.is_over or now > self.registration_end:
            return "closed"
        if now < self.registration_start:
            return "upcoming"
        return "open"

    @property
    def availability(self) -> tuple[str, str]:
        """Label and colour saying whether people can register now. Cards use it."""
        state = self.registration_state
        if state == "upcoming":
            opens = date_format(timezone.localtime(self.registration_start), "j M")
            return f"Registration opens {opens}", "info"
        if state == "closed":
            return "Registration closed", "neutral"
        # Lists count seats in their own query (see queries.public_cards).
        taken = getattr(self, "seats_taken", None)
        left = max(self.capacity - (self.seats_booked if taken is None else taken), 0)
        if not left:
            return "Sold out", "danger"
        if left <= 10:
            return f"Only {left} place{'' if left == 1 else 's'} left", "warning"
        return f"{left} places left", "success"

    # --- What the organizer may do now ---------------------------------------
    @property
    def is_over(self) -> bool:
        return self.end_date < timezone.now()

    @property
    def is_editable(self) -> bool:
        return self.status != EventStatus.CANCELLED and not self.is_over

    @property
    def can_submit(self) -> bool:
        return (
            self.status == EventStatus.DRAFT
            and self.approval_status in (ReviewStatus.NOT_SUBMITTED, ReviewStatus.REJECTED)
            and self.start_date > timezone.now()
        )

    @property
    def can_publish(self) -> bool:
        return (
            self.status == EventStatus.DRAFT
            and self.approval_status == ReviewStatus.APPROVED
            and not self.is_over
        )

    @property
    def can_cancel(self) -> bool:
        return self.is_editable and (
            self.status == EventStatus.PUBLISHED
            or self.approval_status in (ReviewStatus.PENDING, ReviewStatus.APPROVED)
            # e.g. rejected after people booked: they still need a clear answer
            or Registration.objects.active().filter(event_id=self.pk).exists()
        )

    @property
    def can_delete(self) -> bool:
        # A published event must be cancelled first, so it never just disappears.
        # An event with booking history is kept.
        return self.status != EventStatus.PUBLISHED and not self.has_bookings

    @property
    def state(self) -> tuple[str, str]:
        """One label and colour that summarise both status fields."""
        if self.status == EventStatus.CANCELLED:
            return "Cancelled", "danger"
        if self.status == EventStatus.PUBLISHED:
            if self.is_over:
                return "Completed", "neutral"
            if self.approval_status == ReviewStatus.PENDING:
                return "Awaiting re-approval", "warning"
            return "Published", "success"
        return {
            ReviewStatus.PENDING: ("Pending review", "warning"),
            ReviewStatus.APPROVED: ("Approved, not published", "info"),
            ReviewStatus.REJECTED: ("Rejected", "danger"),
        }.get(self.approval_status, ("Draft", "neutral"))
