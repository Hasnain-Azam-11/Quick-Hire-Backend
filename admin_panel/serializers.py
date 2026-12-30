from decimal import Decimal
import re

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.text import slugify
from rest_framework import serializers

from finance.models import PAYOUT_TYPE_CHOICES, Payment, Payout, WorkerDue
from hiring.models import ServiceRequest
from worker.models import WORKER_TYPE_CHOICES, WorkerBio
from .models import ServiceCategory
from .permissions import GROUP_DISPATCHER, GROUP_FINANCE, GROUP_SUPER_ADMIN

PERIOD_MONTH_REGEX = re.compile(r'^\d{4}-(0[1-9]|1[0-2])$')

STAFF_ROLE_CHOICES = [
    (GROUP_SUPER_ADMIN, GROUP_SUPER_ADMIN),
    (GROUP_DISPATCHER, GROUP_DISPATCHER),
    (GROUP_FINANCE, GROUP_FINANCE),
]


class AdminServiceCategorySerializer(serializers.ModelSerializer):
    """CRUD serializer for Super Admin management of ServiceCategory & Pro fixed prices."""

    slug = serializers.SlugField(max_length=100, required=False, allow_blank=True)
    pro_fixed_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )

    class Meta:
        model = ServiceCategory
        fields = [
            'id',
            'name',
            'slug',
            'description',
            'pro_fixed_price',
            'price_unit',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Category name cannot be blank.")
        qs = ServiceCategory.objects.filter(name__iexact=cleaned)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A category with this name already exists.")
        return cleaned

    def validate_description(self, value):
        return value.strip()

    def validate(self, attrs):
        raw_slug = attrs.get('slug')
        if raw_slug is not None:
            raw_slug = raw_slug.strip().lower()

        if self.instance is None:
            if not raw_slug:
                raw_slug = slugify(attrs.get('name', ''))
            if not raw_slug:
                raise serializers.ValidationError({'slug': "Could not generate a valid slug from name."})
            attrs['slug'] = raw_slug
        elif 'slug' in attrs:
            if not raw_slug:
                raise serializers.ValidationError({'slug': "Slug cannot be blank."})
            attrs['slug'] = raw_slug

        if 'slug' in attrs:
            qs = ServiceCategory.objects.filter(slug__iexact=attrs['slug'])
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({'slug': "A category with this slug already exists."})

        return attrs


class AdminWorkerDetailSerializer(serializers.ModelSerializer):
    """Full worker representation for Super Admin verification review."""

    username = serializers.CharField(source='client_profile.user.username', read_only=True)
    full_name = serializers.SerializerMethodField()
    email = serializers.EmailField(source='client_profile.user.email', read_only=True)
    phone_number = serializers.CharField(source='client_profile.phone_number', read_only=True)
    category_name = serializers.CharField(source='category.name', read_only=True, default=None)
    approved_by_username = serializers.CharField(
        source='approved_by.username',
        read_only=True,
        default=None,
    )

    class Meta:
        model = WorkerBio
        fields = [
            'id',
            'username',
            'full_name',
            'email',
            'phone_number',
            'cnic',
            'age',
            'gender',
            'city',
            'area',
            'category',
            'category_name',
            'years_of_experience',
            'bio',
            'worker_type',
            'verification_status',
            'is_verified',
            'is_available',
            'monthly_salary',
            'average_rating',
            'approved_by',
            'approved_by_username',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_full_name(self, obj):
        user = obj.client_profile.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username


class WorkerApproveSerializer(serializers.Serializer):
    """Validates Super Admin approval input for POST /admin-panel/workers/<id>/approve/."""

    worker_type = serializers.ChoiceField(choices=WORKER_TYPE_CHOICES, required=True)
    monthly_salary = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
        default=None,
    )

    def validate(self, attrs):
        if attrs['worker_type'] == 'team':
            if attrs.get('monthly_salary') is None:
                raise serializers.ValidationError({
                    'monthly_salary': "Monthly salary is required when approving a Team Member."
                })
        else:
            attrs['monthly_salary'] = None
        return attrs


class StaffCreateSerializer(serializers.Serializer):
    """Validates input for Super Admin creating staff accounts at POST /admin-panel/staff/."""

    username = serializers.CharField(
        max_length=150,
        validators=[UnicodeUsernameValidator()],
    )
    email = serializers.EmailField(max_length=254)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    password = serializers.CharField(write_only=True, min_length=8)
    role = serializers.ChoiceField(choices=STAFF_ROLE_CHOICES)

    def validate_username(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Username cannot be blank.")
        if User.objects.filter(username__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return cleaned

    def validate_email(self, value):
        cleaned = value.strip().lower()
        if User.objects.filter(email__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return cleaned

    def validate_first_name(self, value):
        return value.strip()

    def validate_last_name(self, value):
        return value.strip()

    def validate(self, attrs):
        temp_user = User(
            username=attrs.get('username', ''),
            email=attrs.get('email', ''),
            first_name=attrs.get('first_name', ''),
            last_name=attrs.get('last_name', ''),
        )
        try:
            validate_password(attrs['password'], user=temp_user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': list(exc.messages)})
        return attrs


class StaffUserSerializer(serializers.ModelSerializer):
    """Safe read-only representation of an admin staff user (no password hash)."""

    roles = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'is_staff',
            'is_active',
            'roles',
            'date_joined',
        ]
        read_only_fields = fields

    def get_roles(self, obj):
        return [g.name for g in obj.groups.all()]


class AdminDispatchRequestSerializer(serializers.ModelSerializer):
    """Operational ServiceRequest view for Dispatcher & Super Admin boards."""

    client_name = serializers.SerializerMethodField()
    client_phone = serializers.CharField(source='client.phone_number', read_only=True)
    category_name = serializers.CharField(source='category.name', read_only=True)
    worker_name = serializers.SerializerMethodField()
    worker_phone = serializers.CharField(
        source='assigned_worker.client_profile.phone_number',
        read_only=True,
        default=None,
    )
    worker_type = serializers.CharField(
        source='assigned_worker.worker_type',
        read_only=True,
        default=None,
    )
    assigned_by_username = serializers.CharField(
        source='assigned_by.username',
        read_only=True,
        default=None,
    )

    class Meta:
        model = ServiceRequest
        fields = [
            'id',
            'client',
            'client_name',
            'client_phone',
            'category',
            'category_name',
            'assigned_worker',
            'worker_name',
            'worker_phone',
            'worker_type',
            'assigned_by',
            'assigned_by_username',
            'tier',
            'description',
            'city',
            'area',
            'address',
            'scheduled_date',
            'scheduled_time',
            'payment_method',
            'offered_price',
            'agreed_price',
            'price_unit',
            'status',
            'allow_freelancer_fallback',
            'timeout_alert_at',
            'assigned_at',
            'completed_at',
            'created_at',
            'updated_at',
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


class DispatchAssignSerializer(serializers.Serializer):
    """Validates input for POST /admin-panel/dispatch/requests/<id>/assign/."""

    worker_id = serializers.PrimaryKeyRelatedField(
        queryset=WorkerBio.objects.all(),
        source='worker',
    )
    agreed_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
        default=None,
    )


class AdminFinancePaymentSerializer(serializers.ModelSerializer):
    """Operational Payment ledger view for Finance Admin & Super Admin."""

    category_name = serializers.CharField(source='service_request.category.name', read_only=True)
    tier = serializers.CharField(source='service_request.tier', read_only=True)
    client_name = serializers.SerializerMethodField()
    client_phone = serializers.CharField(source='service_request.client.phone_number', read_only=True)
    worker_name = serializers.SerializerMethodField()
    worker_phone = serializers.CharField(
        source='service_request.assigned_worker.client_profile.phone_number',
        read_only=True,
        default=None,
    )

    class Meta:
        model = Payment
        fields = [
            'id',
            'service_request',
            'category_name',
            'tier',
            'client_name',
            'client_phone',
            'worker_name',
            'worker_phone',
            'amount',
            'commission_rate',
            'commission_amount',
            'worker_earning',
            'method',
            'status',
            'worker_cash_confirmed',
            'client_cash_confirmed',
            'transaction_ref',
            'paid_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_client_name(self, obj):
        user = obj.service_request.client.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username

    def get_worker_name(self, obj):
        worker = obj.service_request.assigned_worker
        if not worker:
            return None
        user = worker.client_profile.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username


class AdminWorkerDueSerializer(serializers.ModelSerializer):
    """Operational WorkerDue ledger view for Finance Admin & Super Admin."""

    service_request = serializers.IntegerField(source='payment.service_request_id', read_only=True)
    worker_name = serializers.SerializerMethodField()
    worker_phone = serializers.CharField(source='worker.client_profile.phone_number', read_only=True)
    worker_type = serializers.CharField(source='worker.worker_type', read_only=True)
    settled_by_username = serializers.CharField(
        source='settled_by.username',
        read_only=True,
        default=None,
    )

    class Meta:
        model = WorkerDue
        fields = [
            'id',
            'payment',
            'service_request',
            'worker',
            'worker_name',
            'worker_phone',
            'worker_type',
            'amount_due',
            'due_type',
            'status',
            'settled_by',
            'settled_by_username',
            'settled_at',
            'created_at',
        ]
        read_only_fields = fields

    def get_worker_name(self, obj):
        user = obj.worker.client_profile.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username


class AdminPayoutSerializer(serializers.ModelSerializer):
    """Operational Payout view for Finance Admin & Super Admin."""

    worker_name = serializers.SerializerMethodField()
    worker_phone = serializers.CharField(source='worker.client_profile.phone_number', read_only=True)
    worker_type = serializers.CharField(source='worker.worker_type', read_only=True)
    processed_by_username = serializers.CharField(
        source='processed_by.username',
        read_only=True,
        default=None,
    )

    class Meta:
        model = Payout
        fields = [
            'id',
            'worker',
            'worker_name',
            'worker_phone',
            'worker_type',
            'payout_type',
            'amount',
            'period_month',
            'status',
            'processed_by',
            'processed_by_username',
            'paid_at',
            'created_at',
        ]
        read_only_fields = fields

    def get_worker_name(self, obj):
        user = obj.worker.client_profile.user
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username


class AdminPayoutCreateSerializer(serializers.Serializer):
    """Validates Finance Admin input for POST /admin-panel/finance/payouts/."""

    worker_id = serializers.PrimaryKeyRelatedField(
        queryset=WorkerBio.objects.all(),
        source='worker',
    )
    payout_type = serializers.ChoiceField(choices=PAYOUT_TYPE_CHOICES)
    amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
        default=None,
    )
    period_month = serializers.CharField(
        max_length=7,
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
    )

    def validate(self, attrs):
        payout_type = attrs['payout_type']
        raw_month = attrs.get('period_month')
        cleaned_month = raw_month.strip() if isinstance(raw_month, str) else None
        if cleaned_month == '':
            cleaned_month = None

        if payout_type == 'monthly_salary':
            if not cleaned_month or not PERIOD_MONTH_REGEX.match(cleaned_month):
                raise serializers.ValidationError({
                    'period_month': "A valid period_month in YYYY-MM format is required for monthly salary payouts."
                })
            attrs['period_month'] = cleaned_month
        else:
            if attrs.get('amount') is None:
                raise serializers.ValidationError({
                    'amount': "Amount is required for freelancer payouts."
                })
            attrs['period_month'] = None

        return attrs
