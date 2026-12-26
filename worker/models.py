from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from Client.models import ClientProfile
from admin_panel.models import ServiceCategory

GENDER_CHOICES = [
    ('M', 'Male'),
    ('F', 'Female'),
    ('O', 'Other'),
]

WORKER_TYPE_CHOICES = [
    ('team', 'Team Member (Salaried)'),
    ('freelancer', 'Freelancer (Task-Based)'),
]

VERIFICATION_STATUS_CHOICES = [
    ('pending', 'Pending'),
    ('approved', 'Approved'),
    ('rejected', 'Rejected'),
]


class WorkerBio(models.Model):
    client_profile = models.OneToOneField(
        ClientProfile,
        on_delete=models.CASCADE,
        related_name='worker_bio',
    )
    category = models.ForeignKey(
        ServiceCategory,
        on_delete=models.PROTECT,
        related_name='workers',
        null=True,
        blank=True,
    )
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_workers',
        help_text="Super Admin who approved this worker.",
    )

    cnic = models.CharField(
        max_length=15,
        unique=True,
        help_text="Format: 12345-1234567-1",
    )
    age = models.PositiveIntegerField(
        validators=[MinValueValidator(18), MaxValueValidator(100)],
        help_text="Age must be between 18 and 100",
    )
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, blank=True)
    city = models.CharField(max_length=100, default='')
    area = models.CharField(max_length=100, blank=True, default='')
    years_of_experience = models.PositiveIntegerField(
        default=0,
        help_text="Total years of experience",
    )
    bio = models.TextField(blank=True, help_text="Short description about yourself")

    worker_type = models.CharField(
        max_length=20,
        choices=WORKER_TYPE_CHOICES,
        default='freelancer',
    )
    verification_status = models.CharField(
        max_length=20,
        choices=VERIFICATION_STATUS_CHOICES,
        default='pending',
    )
    is_verified = models.BooleanField(default=False)
    is_available = models.BooleanField(
        default=True,
        help_text="Online / On Leave toggle used by the Auto-Assign engine.",
    )
    monthly_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Fixed monthly salary (Team Members only).",
    )
    average_rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.client_profile.user.username} ({self.worker_type} - {self.verification_status})"
