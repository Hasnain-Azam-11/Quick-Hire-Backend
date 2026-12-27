from decimal import Decimal
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from Client.models import ClientProfile
from admin_panel.models import PRICE_UNIT_CHOICES, ServiceCategory
from worker.models import WorkerBio

TIER_CHOICES = [
    ('pro', 'QuickHire Pro (Team)'),
    ('freelancer', 'Freelancer (Economy)'),
]

PAYMENT_METHOD_CHOICES = [
    ('online', 'Online'),
    ('cash', 'Cash on Completion'),
]

REQUEST_STATUS_CHOICES = [
    ('waiting_client_fallback', 'Waiting Client Fallback'),
    ('open_for_bids', 'Open for Bids'),
    ('assigned', 'Assigned'),
    ('in_progress', 'In Progress'),
    ('completed', 'Completed'),
    ('cancelled', 'Cancelled'),
]

OFFER_STATUS_CHOICES = [
    ('pending', 'Pending'),
    ('accepted', 'Accepted'),
    ('rejected', 'Rejected'),
    ('withdrawn', 'Withdrawn'),
]


class ServiceRequest(models.Model):
    client = models.ForeignKey(
        ClientProfile,
        on_delete=models.CASCADE,
        related_name='service_requests',
    )
    category = models.ForeignKey(
        ServiceCategory,
        on_delete=models.PROTECT,
        related_name='service_requests',
    )
    assigned_worker = models.ForeignKey(
        WorkerBio,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_requests',
    )
    assigned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='dispatched_requests',
        help_text="NULL if auto-assigned or client-selected; set to Dispatcher/Super Admin on manual override.",
    )

    tier = models.CharField(max_length=20, choices=TIER_CHOICES)
    description = models.TextField()
    city = models.CharField(max_length=100)
    area = models.CharField(max_length=100)
    address = models.TextField(help_text="Full street address revealed only after assignment.")
    scheduled_date = models.DateField()
    scheduled_time = models.TimeField()
    payment_method = models.CharField(
        max_length=10,
        choices=PAYMENT_METHOD_CHOICES,
        default='cash',
    )

    offered_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Client's opening fare offer (Freelancer tier).",
    )
    agreed_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Locked final price (fixed Pro price or accepted Freelancer offer).",
    )
    price_unit = models.CharField(
        max_length=10,
        choices=PRICE_UNIT_CHOICES,
        default='flat',
    )

    status = models.CharField(
        max_length=30,
        choices=REQUEST_STATUS_CHOICES,
        default='open_for_bids',
    )
    allow_freelancer_fallback = models.BooleanField(default=False)
    timeout_alert_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp after which an unassigned request alerts the Dispatcher.",
    )

    assigned_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(offered_price__isnull=True) | models.Q(offered_price__gt=0),
                name='request_offered_price_positive',
            ),
            models.CheckConstraint(
                condition=models.Q(agreed_price__isnull=True) | models.Q(agreed_price__gt=0),
                name='request_agreed_price_positive',
            ),
        ]

    def __str__(self):
        return f"Request #{self.id} ({self.tier} - {self.category.name}) - {self.status}"


class Offer(models.Model):
    service_request = models.ForeignKey(
        ServiceRequest,
        on_delete=models.CASCADE,
        related_name='offers',
    )
    worker = models.ForeignKey(
        WorkerBio,
        on_delete=models.CASCADE,
        related_name='offers',
    )
    proposed_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    message = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=OFFER_STATUS_CHOICES,
        default='pending',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['service_request', 'worker'],
                condition=models.Q(status='pending'),
                name='unique_pending_offer_per_request_and_worker',
            ),
            models.CheckConstraint(
                condition=models.Q(proposed_price__gt=0),
                name='offer_proposed_price_positive',
            ),
        ]

    def __str__(self):
        return f"Offer #{self.id} on Request #{self.service_request_id} ({self.proposed_price} - {self.status})"


class Review(models.Model):
    service_request = models.OneToOneField(
        ServiceRequest,
        on_delete=models.CASCADE,
        related_name='review',
    )
    client = models.ForeignKey(
        ClientProfile,
        on_delete=models.CASCADE,
        related_name='reviews_given',
    )
    worker = models.ForeignKey(
        WorkerBio,
        on_delete=models.CASCADE,
        related_name='reviews_received',
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name='review_rating_between_1_and_5',
            ),
        ]

    def __str__(self):
        return f"Review #{self.id} ({self.rating}/5) for Request #{self.service_request_id}"
