from decimal import Decimal
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models

from hiring.models import PAYMENT_METHOD_CHOICES, ServiceRequest
from worker.models import WorkerBio

PAYMENT_STATUS_CHOICES = [
    ('pending', 'Pending'),
    ('paid', 'Paid'),
    ('disputed', 'Disputed'),
]

DUE_TYPE_CHOICES = [
    ('team_full_cash', 'Team Full Cash (100%)'),
    ('freelancer_commission', 'Freelancer Commission (15%)'),
]

DUE_STATUS_CHOICES = [
    ('unpaid', 'Unpaid'),
    ('settled', 'Settled'),
]

PAYOUT_TYPE_CHOICES = [
    ('monthly_salary', 'Team Monthly Salary'),
    ('freelancer_payout', 'Freelancer Online Payout (85%)'),
]

PAYOUT_STATUS_CHOICES = [
    ('pending', 'Pending'),
    ('paid', 'Paid'),
]


class Payment(models.Model):
    service_request = models.OneToOneField(
        ServiceRequest,
        on_delete=models.CASCADE,
        related_name='payment',
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    commission_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('15.00'),
        help_text="15.00% for Freelancers; 0.00% for salaried Team Members.",
    )
    commission_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    worker_earning = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    method = models.CharField(max_length=10, choices=PAYMENT_METHOD_CHOICES)
    status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default='pending',
    )

    worker_cash_confirmed = models.BooleanField(default=False)
    client_cash_confirmed = models.BooleanField(default=False)
    transaction_ref = models.CharField(max_length=120, blank=True, null=True)

    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='payment_amount_positive',
            ),
            models.CheckConstraint(
                condition=models.Q(commission_rate__gte=0, commission_amount__gte=0, worker_earning__gte=0),
                name='payment_splits_non_negative',
            ),
        ]

    def __str__(self):
        return f"Payment #{self.id} for Request #{self.service_request_id} ({self.method} - {self.status})"


class WorkerDue(models.Model):
    payment = models.OneToOneField(
        Payment,
        on_delete=models.CASCADE,
        related_name='worker_due',
    )
    worker = models.ForeignKey(
        WorkerBio,
        on_delete=models.CASCADE,
        related_name='cash_dues',
    )
    settled_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='settled_dues',
        help_text="Finance Admin who verified cash deposit.",
    )
    amount_due = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    due_type = models.CharField(max_length=30, choices=DUE_TYPE_CHOICES)
    status = models.CharField(
        max_length=20,
        choices=DUE_STATUS_CHOICES,
        default='unpaid',
    )
    settled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_due__gt=0),
                name='worker_due_amount_positive',
            ),
        ]

    def __str__(self):
        return f"Due #{self.id} - {self.worker.client_profile.user.username}: {self.amount_due} ({self.status})"


class Payout(models.Model):
    worker = models.ForeignKey(
        WorkerBio,
        on_delete=models.CASCADE,
        related_name='payouts',
    )
    processed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='processed_payouts',
        help_text="Finance Admin who processed this payout.",
    )
    payout_type = models.CharField(max_length=30, choices=PAYOUT_TYPE_CHOICES)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    period_month = models.CharField(
        max_length=7,
        blank=True,
        null=True,
        help_text="Format: YYYY-MM (used for Team monthly salaries).",
    )
    status = models.CharField(
        max_length=20,
        choices=PAYOUT_STATUS_CHOICES,
        default='pending',
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='payout_amount_positive',
            ),
            models.UniqueConstraint(
                fields=['worker', 'period_month'],
                condition=models.Q(payout_type='monthly_salary'),
                name='unique_monthly_salary_per_worker_and_month',
            ),
        ]

    def __str__(self):
        return f"Payout #{self.id} ({self.payout_type}) - {self.worker.client_profile.user.username}: {self.amount} ({self.status})"
