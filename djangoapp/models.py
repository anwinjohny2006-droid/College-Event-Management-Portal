"""
Database design
===============

    auth_user 1 ──< Registration >── 1 Event >── 1 Category
                         │
                         └── 1 ── 1 Payment

* Category   – Gaming, Sports, ... (admin can add more)
* Event      – one row per event on a given date (created by an admin)
* Registration – a student's entry for an event (+ uploaded photo)
* Payment    – the (simulated) payment made for a registration

Constraints used: PRIMARY KEY, FOREIGN KEY, UNIQUE, NOT NULL, CHECK.
"""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone


# ------------------------------------------------------------------
# CATEGORY
# ------------------------------------------------------------------
class Category(models.Model):
    name = models.CharField(max_length=50, unique=True)
    icon = models.CharField(max_length=8, default='🎯', help_text='An emoji shown on the cards')
    description = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name_plural = 'categories'
        ordering = ['name']

    def __str__(self):
        return self.name


# ------------------------------------------------------------------
# EVENT
# ------------------------------------------------------------------
class Event(models.Model):
    title = models.CharField(max_length=100)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='events')
    description = models.TextField(blank=True)
    venue = models.CharField(max_length=120)
    event_date = models.DateField()
    start_time = models.TimeField()
    registration_deadline = models.DateField()
    fee = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Registration fee in rupees. Use 0 for a free event.',
    )
    capacity = models.PositiveIntegerField(default=50, help_text='Maximum number of participants')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='events_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['event_date', 'start_time']
        constraints = [
            models.UniqueConstraint(fields=['title', 'event_date'], name='unique_event_title_per_date'),
            models.CheckConstraint(condition=Q(fee__gte=0), name='event_fee_not_negative'),
            models.CheckConstraint(condition=Q(capacity__gt=0), name='event_capacity_positive'),
            models.CheckConstraint(
                condition=Q(registration_deadline__lte=F('event_date')),
                name='deadline_on_or_before_event_date',
            ),
        ]

    def __str__(self):
        return f'{self.title} ({self.event_date:%d %b %Y})'

    def get_absolute_url(self):
        return reverse('event_detail', args=[self.pk])

    def clean(self):
        if self.registration_deadline and self.event_date and self.registration_deadline > self.event_date:
            raise ValidationError({'registration_deadline': 'Deadline cannot be after the event date.'})

    # ---- helpers -------------------------------------------------
    @property
    def is_free(self):
        return self.fee == 0

    @property
    def is_past(self):
        return self.event_date < timezone.localdate()

    @property
    def seats_taken(self):
        if hasattr(self, 'taken'):          # pre-computed by .annotate(taken=...) to avoid extra queries
            return self.taken
        return self.registrations.exclude(status=Registration.CANCELLED).count()

    @property
    def seats_left(self):
        return max(self.capacity - self.seats_taken, 0)

    @property
    def registration_open(self):
        today = timezone.localdate()
        return today <= self.registration_deadline and today <= self.event_date and self.seats_left > 0

    @property
    def closed_reason(self):
        today = timezone.localdate()
        if self.event_date < today:
            return 'Event over'
        if today > self.registration_deadline:
            return 'Registration closed'
        if self.seats_left <= 0:
            return 'Sold out'
        return ''


# ------------------------------------------------------------------
# REGISTRATION
# ------------------------------------------------------------------
def photo_path(instance, filename):
    ext = filename.rsplit('.', 1)[-1].lower()
    return f'participant_photos/{uuid.uuid4().hex}.{ext}'


class Registration(models.Model):
    PENDING, CONFIRMED, CANCELLED = 'PENDING', 'CONFIRMED', 'CANCELLED'
    STATUS_CHOICES = [
        (PENDING, 'Payment pending'),
        (CONFIRMED, 'Confirmed'),
        (CANCELLED, 'Cancelled'),
    ]
    GENDER_CHOICES = [('Male', 'Male'), ('Female', 'Female'), ('Other', 'Other')]
    DEPARTMENT_CHOICES = [
        ('CSE', 'Computer Science'),
        ('STAT', 'Statistics'),
        ('DS', 'Data Science'),
        ('COMMERCE', 'B.Com'),
        ('LAW', 'Law'),
        ('OTHER', 'Other'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='registrations')
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='registrations')
    name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(
        max_length=10,
        validators=[RegexValidator(r'^[0-9]{10}$', 'Phone number must be exactly 10 digits.')],
    )
    department = models.CharField(max_length=20, choices=DEPARTMENT_CHOICES)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES)
    photo = models.FileField(
        upload_to=photo_path,
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp'])],
        help_text='Passport-size photo / ID photo (JPG, PNG or WEBP, max 2 MB)',
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-registered_at']
        constraints = [
            # a student can register for a particular event only once
            models.UniqueConstraint(fields=['user', 'event'], name='one_registration_per_user_per_event'),
        ]

    def __str__(self):
        return f'{self.name} → {self.event.title}'

    @property
    def is_confirmed(self):
        return self.status == self.CONFIRMED


# ------------------------------------------------------------------
# PROFILE  (photo uploaded at sign-up; shown on the student dashboard)
# ------------------------------------------------------------------
def profile_photo_path(instance, filename):
    ext = filename.rsplit('.', 1)[-1].lower()
    return f'profile_photos/{uuid.uuid4().hex}.{ext}'


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    photo = models.FileField(
        upload_to=profile_photo_path,
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp'])],
    )

    def __str__(self):
        return f'Profile of {self.user.username}'


# ------------------------------------------------------------------
# PAYMENT
# ------------------------------------------------------------------
class Payment(models.Model):
    UPI, CARD, NETBANKING, FREE = 'UPI', 'CARD', 'NETBANKING', 'FREE'
    METHOD_CHOICES = [
        (UPI, 'UPI'),
        (CARD, 'Debit / Credit Card'),
        (NETBANKING, 'Net Banking'),
        (FREE, 'Free event (no payment)'),
    ]
    PAID, REFUNDED = 'PAID', 'REFUNDED'
    STATUS_CHOICES = [(PAID, 'Paid'), (REFUNDED, 'Refunded')]

    registration = models.OneToOneField(Registration, on_delete=models.CASCADE, related_name='payment')
    amount = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal('0.00'))])
    method = models.CharField(max_length=12, choices=METHOD_CHOICES)
    reference = models.CharField(max_length=60, blank=True, help_text='UPI id / card last 4 / bank')
    transaction_id = models.CharField(max_length=30, unique=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PAID)
    paid_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-paid_at']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gte=0), name='payment_amount_not_negative'),
        ]

    def __str__(self):
        return f'{self.receipt_no} – ₹{self.amount}'

    @property
    def receipt_no(self):
        return f'RCP-{self.paid_at:%Y}-{self.pk:05d}'

    @staticmethod
    def new_transaction_id():
        return 'TXN' + uuid.uuid4().hex[:12].upper()
