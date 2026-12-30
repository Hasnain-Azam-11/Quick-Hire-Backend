from decimal import Decimal
import re

from django.utils import timezone
from rest_framework import serializers

from admin_panel.models import ServiceCategory
from worker.utils import normalize_city
from .models import Offer, PAYMENT_METHOD_CHOICES, Review, ServiceRequest, TIER_CHOICES

PHONE_NUMBER_LEAK_REGEX = re.compile(
    r'(?<!\d)(?:\+?92|0092|0)[\s().-]*3(?:[\s().-]*\d){9}(?!\d)'
)


def reject_phone_numbers(value):
    """Rejects embedded Pakistani phone numbers in free-text fields (BR-1)."""
    if value and PHONE_NUMBER_LEAK_REGEX.search(value):
        raise serializers.ValidationError("Phone numbers are not allowed in this field.")
    return value


class ServiceCategoryPublicSerializer(serializers.ModelSerializer):
    """Public read-only representation of active service categories & Pro fixed prices."""

    class Meta:
        model = ServiceCategory
        fields = ['id', 'name', 'slug', 'description', 'pro_fixed_price', 'price_unit']
        read_only_fields = fields


class ServiceRequestCreateSerializer(serializers.Serializer):
    """Validates input for POST /hiring/requests/ (both Pro & Freelancer tiers)."""

    category = serializers.PrimaryKeyRelatedField(
        queryset=ServiceCategory.objects.filter(is_active=True),
    )
    tier = serializers.ChoiceField(choices=TIER_CHOICES)
    description = serializers.CharField()
    city = serializers.CharField(max_length=100)
    area = serializers.CharField(max_length=100)
    address = serializers.CharField()
    scheduled_date = serializers.DateField()
    scheduled_time = serializers.TimeField()
    payment_method = serializers.ChoiceField(choices=PAYMENT_METHOD_CHOICES, default='cash')
    offered_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
        default=None,
    )

    def validate_city(self, value):
        try:
            return normalize_city(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_description(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Description cannot be blank.")
        return reject_phone_numbers(cleaned)

    def validate_area(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Area cannot be blank.")
        return reject_phone_numbers(cleaned)

    def validate_address(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Address cannot be blank.")
        return reject_phone_numbers(cleaned)

    def validate_scheduled_date(self, value):
        if value < timezone.localdate():
            raise serializers.ValidationError("Scheduled date cannot be in the past.")
        return value

    def validate(self, attrs):
        if attrs['tier'] == 'freelancer' and attrs.get('offered_price') is None:
            raise serializers.ValidationError({
                'offered_price': "Offered price is required for Freelancer requests."
            })
        if attrs['tier'] == 'pro':
            attrs['offered_price'] = None
        return attrs


class ServiceRequestDetailSerializer(serializers.ModelSerializer):
    """Contact-masked representation of a ServiceRequest (NO phone numbers or CNIC)."""

    category_name = serializers.CharField(source='category.name', read_only=True)
    client_name = serializers.SerializerMethodField()
    worker_name = serializers.SerializerMethodField()
    worker_photo = serializers.ImageField(
        source='assigned_worker.client_profile.profile_picture',
        read_only=True,
        default=None,
    )
    worker_rating = serializers.DecimalField(
        source='assigned_worker.average_rating',
        max_digits=3,
        decimal_places=2,
        read_only=True,
        default=None,
    )
    worker_type = serializers.CharField(
        source='assigned_worker.worker_type',
        read_only=True,
        default=None,
    )

    class Meta:
        model = ServiceRequest
        fields = [
            'id', 'client', 'client_name', 'category', 'category_name',
            'assigned_worker', 'worker_name', 'worker_photo', 'worker_rating', 'worker_type',
            'tier', 'description', 'city', 'area', 'address',
            'scheduled_date', 'scheduled_time', 'payment_method',
            'offered_price', 'agreed_price', 'price_unit',
            'status', 'allow_freelancer_fallback', 'timeout_alert_at',
            'assigned_at', 'completed_at', 'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_client_name(self, obj):
        user = obj.client.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username

    def get_worker_name(self, obj):
        if not obj.assigned_worker:
            return None
        user = obj.assigned_worker.client_profile.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username


class FallbackDecisionSerializer(serializers.Serializer):
    """Validates input for POST /hiring/requests/<id>/fallback/."""

    allow_freelancer = serializers.BooleanField(required=True)
    offered_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
        default=None,
    )


class OpenServiceRequestSerializer(serializers.ModelSerializer):
    """
    Privacy-masked view of 'open_for_bids' requests for verified Freelancers.
    Hides full street address and all client identity/contact details until assignment.
    """

    category_name = serializers.CharField(source='category.name', read_only=True)
    has_pending_offer = serializers.BooleanField(read_only=True)

    class Meta:
        model = ServiceRequest
        fields = [
            'id',
            'category',
            'category_name',
            'tier',
            'description',
            'city',
            'area',
            'scheduled_date',
            'scheduled_time',
            'payment_method',
            'offered_price',
            'price_unit',
            'status',
            'allow_freelancer_fallback',
            'has_pending_offer',
            'created_at',
        ]
        read_only_fields = fields


class OfferCreateSerializer(serializers.Serializer):
    """Validates input for POST /hiring/requests/<id>/offers/."""

    proposed_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
        default=None,
    )
    message = serializers.CharField(
        required=False,
        allow_blank=True,
        default='',
    )

    def validate_message(self, value):
        return reject_phone_numbers(value.strip())


class OfferAnonymousSerializer(serializers.ModelSerializer):
    """
    Anonymous Offer representation for Clients (BR-1).
    Exposes ONLY price, message, status, and worker rating/experience —
    NO worker ID, name, phone number, CNIC, email, or photo.
    """

    worker_rating = serializers.DecimalField(
        source='worker.average_rating',
        max_digits=3,
        decimal_places=2,
        read_only=True,
    )
    worker_experience = serializers.IntegerField(
        source='worker.years_of_experience',
        read_only=True,
    )

    class Meta:
        model = Offer
        fields = [
            'id',
            'service_request',
            'proposed_price',
            'message',
            'status',
            'worker_rating',
            'worker_experience',
            'created_at',
        ]
        read_only_fields = fields


class ReviewCreateSerializer(serializers.Serializer):
    """Validates input for POST /hiring/requests/<id>/review/."""

    rating = serializers.IntegerField(min_value=1, max_value=5, required=True)
    comment = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_comment(self, value):
        return value.strip()


class ReviewSerializer(serializers.ModelSerializer):
    """Read-only representation of a submitted Review."""

    class Meta:
        model = Review
        fields = [
            'id',
            'service_request',
            'worker',
            'rating',
            'comment',
            'created_at',
        ]
        read_only_fields = fields
