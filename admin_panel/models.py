from decimal import Decimal
from django.core.validators import MinValueValidator
from django.db import models

PRICE_UNIT_CHOICES = [
    ('hour', 'Per hour'),
    ('day', 'Per day'),
    ('week', 'Per week'),
    ('month', 'Per month'),
    ('flat', 'Flat (event / task / session)'),
]


class ServiceCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    pro_fixed_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Fixed rate set by Super Admin for QuickHire Pro (Team) bookings.",
    )
    price_unit = models.CharField(
        max_length=10,
        choices=PRICE_UNIT_CHOICES,
        default='flat',
    )
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Service Categories'
        constraints = [
            models.CheckConstraint(
                condition=models.Q(pro_fixed_price__gt=0),
                name='category_pro_fixed_price_positive',
            ),
        ]

    def __str__(self):
        return f"{self.name} (Pro: {self.pro_fixed_price}/{self.price_unit})"
